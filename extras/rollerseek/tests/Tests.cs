using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.IO;
using System.Threading;

namespace RollerSeek
{
    /// Simulates Spotify: seeks are accepted at once but the reported timeline lags behind.
    internal sealed class FakePlayer : IPlayer
    {
        public long T = 1000000 * TimeSpan.TicksPerSecond;
        public long Pos, End = 300 * TimeSpan.TicksPerSecond, Updated, TrackChanged;
        public bool Playing, CanSeek = true, Present = true;
        public int Gen, FailNext;
        public List<long> Seeks = new List<long>();
        private long pendingPos = -1, pendingAt;
        public long LagMs = 220;

        public FakePlayer() { Updated = T; }
        public void Advance(double ms)
        {
            T += (long)(ms * TimeSpan.TicksPerMillisecond);
            if (pendingPos >= 0 && T >= pendingAt) { Pos = pendingPos; Updated = pendingAt; pendingPos = -1; }
        }
        public bool Read(out Snapshot s)
        {
            s = new Snapshot { Pos = Pos, End = End, UpdatedUtc = Updated, Playing = Playing, CanSeek = CanSeek, Rate = 1, TrackGen = Gen, TrackChangedUtc = TrackChanged };
            return Present;
        }
        public bool Seek(long p)
        {
            if (FailNext > 0) { FailNext--; return false; }
            Seeks.Add(p); pendingPos = p; pendingAt = T + LagMs * TimeSpan.TicksPerMillisecond;
            return true;
        }
        public double Last { get { return Seeks.Count == 0 ? -1 : Seeks[Seeks.Count - 1] / 1e7; } }
    }

    internal static class Tests
    {
        private static int failed, passed;
        private static void Check(string name, bool ok, object got = null)
        {
            if (ok) passed++; else failed++;
            Console.WriteLine((ok ? "PASS  " : "FAIL  ") + name + (ok || got == null ? "" : "  (got " + got + ")"));
        }
        private sealed class Rig
        {
            public FakePlayer P = new FakePlayer();
            public NotchQueue Q = new NotchQueue();
            public SeekEngine E;
            public Rig(double pos) { P.Pos = (long)(pos * 1e7); E = new SeekEngine(P, Q, () => P.T); E.Pump(); }
            public void Notch(int d, int n = 1) { for (int i = 0; i < n; i++) Q.Push(d); }
            public void Run() { int w, guard = 0; while ((w = E.Pump()) >= 0 && guard++ < 1000) P.Advance(Math.Max(1, w)); }
        }
        private static bool Near(double a, double b, double tol = 0.0005) { return Math.Abs(a - b) <= tol; }

        private static void FilterTests()
        {
            int U = Native.VK_VOLUME_UP, D = Native.VK_VOLUME_DOWN, d;
            var held = new HashSet<int>();
            NotchQueue q = new NotchQueue(), v = new NotchQueue(), l = new NotchQueue();
            var f = new RollerFilter(q, v, l, vk => held.Contains(vk));

            Check("plain roller passes through", !f.OnKey(U, true) && !f.OnKey(U, false) && !f.OnKey(D, true) && !f.OnKey(D, false) && q.Empty);
            var sys = new NotchQueue(); f.SystemQueue = sys;
            Check("plain roller still passes, and is reported for the Windows popup", !f.OnKey(U, true) && !f.OnKey(U, false) && !f.OnKey(D, true) && !f.OnKey(D, false)
                && !f.OnKey(Native.VK_VOLUME_MUTE, true) && !f.OnKey(Native.VK_VOLUME_MUTE, false)
                && sys.TryPop(out d) && d == 1 && sys.TryPop(out d) && d == -1 && sys.TryPop(out d) && d == 0 && sys.Empty && q.Empty);
            held.Add(0xA3);
            Check("Right Ctrl + roller passes through", !f.OnKey(U, true) && !f.OnKey(U, false) && q.Empty);
            held.Clear(); held.Add(0xA2);
            Check("Left Ctrl + up swallowed, press and release", f.OnKey(U, true) && f.OnKey(U, false));
            Check("  queues exactly one forward notch", q.TryPop(out d) && d == 1 && q.Empty);
            Check("Left Ctrl + down swallowed", f.OnKey(D, true) && f.OnKey(D, false) && q.TryPop(out d) && d == -1 && q.Empty);
            bool any = false;
            for (int vk = 1; vk < 255; vk++) if (vk != U && vk != D) any |= f.OnKey(vk, true) | f.OnKey(vk, false);
            Check("every other key passes while Left Ctrl is held", !any && q.Empty);
            f.OnKey(U, true); held.Clear();
            Check("Ctrl released mid-notch: release still swallowed", f.OnKey(U, false));
            q.TryPop(out d);
            f.OnKey(U, true); held.Add(0xA2);
            Check("Ctrl pressed mid-notch: release still passes", !f.OnKey(U, false) && q.Empty);
            while (sys.TryPop(out d)) { }
            held.Clear(); held.Add(0xA2);
            Check("modified roller is not reported as a Windows change", f.OnKey(U, true) && f.OnKey(U, false) && sys.Empty);
            q.TryPop(out d);
            held.Clear(); held.Add(0xA0);
            Check("Left Shift + roller goes to Spotify volume only", f.OnKey(U, true) && f.OnKey(U, false) && f.OnKey(D, true) && f.OnKey(D, false)
                && q.Empty && v.TryPop(out d) && d == 1 && v.TryPop(out d) && d == -1 && v.Empty);
            held.Add(0xA2);
            Check("Ctrl and Shift together: lighting only", f.OnKey(U, true) && f.OnKey(U, false) && v.Empty && q.Empty && l.TryPop(out d) && d == 1 && l.Empty);
            int M = Native.VK_VOLUME_MUTE;
            Check("Ctrl+Shift+roller press hides typing once, even if held", f.OnKey(M, true) && f.OnKey(M, true) && f.OnKey(M, false)
                && l.TryPop(out d) && d == RollerFilter.PrivacyPress && l.Empty && q.Empty && v.Empty);
            held.Clear();
            bool muteOk = !f.OnKey(M, true) && !f.OnKey(M, false);
            held.Add(0xA2); muteOk &= !f.OnKey(M, true) && !f.OnKey(M, false);
            held.Clear(); held.Add(0xA0); muteOk &= !f.OnKey(M, true) && !f.OnKey(M, false);
            Check("roller press alone, with Ctrl, or with Shift is still mute", muteOk && l.Empty);
            held.Clear(); held.Add(0xA1);
            Check("Right Shift + roller passes through", !f.OnKey(U, true) && !f.OnKey(U, false) && q.Empty && v.Empty);
            while (sys.TryPop(out d)) { }
            held.Clear(); held.Add(0xA0); f.VolumeModifierVk = 0;
            Check("volume key off: Left Shift passes through", !f.OnKey(U, true) && !f.OnKey(U, false) && v.Empty);
            Check("  and that turn is a Windows change", sys.TryPop(out d) && d == 1 && sys.Empty);
            Check("device names are shortened", SystemVolume.Short("Headphones (Pebble V3)") == "Pebble V3" && SystemVolume.Short("Speakers (Realtek(R) Audio)") == "Realtek(R) Audio" && SystemVolume.Short("Monitor") == "Monitor");
            Check("volume steps clamp to 0-100", SpotifyVolume.Next(99, 1, 2) == 100 && SpotifyVolume.Next(1, -1, 2) == 0 && SpotifyVolume.Next(50, -1, 2) == 48);
            held.Clear(); held.Add(0xA2);
            f.ModifierVk = 0xA0;
            Check("changed modifier: Left Ctrl no longer intercepts", !f.OnKey(U, true) && !f.OnKey(U, false));
            held.Add(0xA0);
            Check("changed modifier: Left Shift intercepts", f.OnKey(U, true) && f.OnKey(U, false));
        }

        private static void EngineTests()
        {
            var r = new Rig(100); r.Notch(1); r.Run();
            Check("one notch forward = exactly +5 s", Near(r.P.Last, 105), r.P.Last);
            r = new Rig(100); r.Notch(-1); r.Run();
            Check("one notch back = exactly -5 s", Near(r.P.Last, 95), r.P.Last);

            r = new Rig(100);
            for (int i = 0; i < 20; i++) { r.Notch(1); r.E.Pump(); r.P.Advance(15); }
            r.Run();
            Check("20 fast notches = exactly +100 s despite lag", Near(r.P.Last, 200), r.P.Last);
            Check("  and they were coalesced", r.P.Seeks.Count < 20, r.P.Seeks.Count);
            r.P.Advance(250); r.Notch(1); r.Run();
            Check("next notch after timeline catches up continues", Near(r.P.Last, 205), r.P.Last);
            r.P.Advance(5000); r.Notch(-1); r.Run();
            Check("notch long after, paused", Near(r.P.Last, 200), r.P.Last);

            r = new Rig(150); r.Notch(1, 3); r.Notch(-1, 5); r.Run();
            Check("mixed directions accumulate in order", Near(r.P.Last, 140), r.P.Last);

            r = new Rig(100); r.P.Playing = true; r.P.Advance(1); r.E.Pump(); r.P.Advance(2000); r.Notch(1); r.Run();
            Check("playing: elapsed time counted before +5", Near(r.P.Last, 107, 0.01), r.P.Last);
            r = new Rig(100); r.P.Playing = true; r.E.Pump(); r.P.Advance(3000); r.P.Playing = false; r.E.Pump(); r.P.Advance(9000); r.Notch(1); r.Run();
            Check("pause with stale timeline: frozen position used", Near(r.P.Last, 108, 0.01), r.P.Last);
            r = new Rig(100); r.P.Advance(4000); r.P.Playing = true; r.E.Pump(); r.P.Advance(1000); r.Notch(1); r.Run();
            Check("resume with stale timeline: pause time not counted", Near(r.P.Last, 106, 0.01), r.P.Last);

            r = new Rig(3); r.Notch(-1); r.Run();
            Check("back at 3 s clamps to 0", Near(r.P.Last, 0), r.P.Last);
            r = new Rig(0); r.Notch(-1, 4); r.Run();
            Check("back at 0 does nothing", r.P.Seeks.Count == 0);
            r = new Rig(3); r.Notch(-1, 3); r.Notch(1); r.Run();
            Check("overshoot past start is not remembered", Near(r.P.Last, 5), r.P.Last);
            r = new Rig(297); r.Notch(1, 3); r.Run();
            Check("forward near end clamps inside the track", Near(r.P.Last, 299), r.P.Last);
            r = new Rig(299.5); r.Notch(1); r.Run();
            Check("forward inside end margin never moves backward", r.P.Seeks.Count == 0);
            r = new Rig(297); r.Notch(1, 3); r.Notch(-1); r.Run();
            Check("overshoot past end is not remembered", Near(r.P.Last, 294), r.P.Last);

            r = new Rig(100); r.Notch(1); r.Run();
            r.P.Gen++; r.P.TrackChanged = r.P.T; r.Notch(1); r.E.Pump();
            Check("track change: notch held until new timeline", r.P.Seeks.Count == 1);
            r.P.Advance(300); r.P.Pos = 0; r.P.Updated = r.P.T; r.Run();
            Check("track change: notch applies to new track", Near(r.P.Last, 5), r.P.Last);

            r = new Rig(100); r.P.CanSeek = false; r.Notch(1, 3); r.Run();
            Check("unseekable (ad): ignored", r.P.Seeks.Count == 0);
            r.P.CanSeek = true; r.Run();
            Check("  and not replayed later", r.P.Seeks.Count == 0);
            r = new Rig(100); r.P.Present = false; r.Notch(1); r.Run();
            Check("Spotify closed: ignored, no crash", r.P.Seeks.Count == 0);
            r = new Rig(100); r.P.FailNext = 1; r.Notch(1); r.Run();
            Check("failed seek is retried", Near(r.P.Last, 105), r.P.Last);
            r = new Rig(100); r.Notch(1); r.Run(); r.P.Advance(3000); r.P.Pos = 50 * 10000000L; r.P.Updated = r.P.T; r.P.Advance(10); r.Notch(1); r.Run();
            Check("manual seek in Spotify is respected", Near(r.P.Last, 55), r.P.Last);
            r = new Rig(100); r.E.StepSeconds = 2.5; r.Notch(1); r.Run();
            Check("configurable step (2.5 s)", Near(r.P.Last, 102.5), r.P.Last);
        }

        private static void QueueTests()
        {
            var q = new NotchQueue(); const int N = 500000; int sum = 0, count = 0, seq = 0, d; bool order = true;
            var t = new Thread(() =>
            {
                while (count < N) if (q.TryPop(out d)) { order &= d == (seq++ % 3 == 0 ? -1 : 1); sum += d; count++; }
            });
            t.Start();
            for (int i = 0; i < N; i++) while (!q.Push(i % 3 == 0 ? -1 : 1)) Thread.Yield();
            t.Join();
            Check("500k notches across threads: none lost, order kept", count == N && order);

            var f = new RollerFilter(new NotchQueue(), new NotchQueue(), new NotchQueue(), vk => (Native.GetAsyncKeyState(vk) & 0x8000) != 0);
            var sw = Stopwatch.StartNew();
            for (int i = 0; i < 200000; i++) { f.OnKey(Native.VK_VOLUME_UP, true); f.OnKey(Native.VK_VOLUME_UP, false); }
            Console.WriteLine("      filter cost per roller event: " + (sw.Elapsed.TotalMilliseconds * 1000 / 400000).ToString("F3") + " us");
        }

        private static void SettingsTests()
        {
            string p = Path.GetTempFileName();
            new Settings { Modifier = 3, Seconds = 7.5, VolumeModifier = -1, VolumeStep = 5, Popup = false, Enabled = false }.Save(p);
            var s = Settings.Load(p);
            Check("settings round-trip", s.Modifier == 3 && s.Seconds == 7.5 && s.VolumeModifier == -1 && s.VolumeStep == 5 && !s.Popup && !s.Enabled);
            File.WriteAllText(p, "modifier=Banana\nseconds=-4\njunk\nenabled=1");
            s = Settings.Load(p);
            Check("bad settings fall back to defaults", s.Modifier == 0 && s.Seconds == 5 && s.Enabled);
            File.Delete(p);
            s = Settings.Load(p);
            Check("missing settings: Left Ctrl, 5 s", Settings.ModVks[s.Modifier] == 0xA2 && s.Seconds == 5 && Settings.ModVks[s.VolumeModifier] == 0xA0 && s.VolumeStep == 2);
        }

        /// Drives the real filter + engine against the real Spotify, with only the key events simulated
        /// in-process. Only runs while Spotify is paused, and restores the position.
        private static void Live()
        {
            var q = new NotchQueue(); var sp = new SpotifyPlayer(q.Signal); Snapshot s;
            if (!sp.Read(out s)) { Console.WriteLine("SKIP  live: no Spotify session"); return; }
            if (s.Playing) { Console.WriteLine("SKIP  live: Spotify is playing"); return; }
            if (!s.CanSeek) { Check("live: Spotify allows seeking", false); return; }
            long orig = s.Pos;
            long mid = s.End / 2;
            var f = new RollerFilter(q, new NotchQueue(), new NotchQueue(), vk => vk == 0xA2);
            var e = new SeekEngine(sp, q, () => DateTime.UtcNow.Ticks);
            bool stop = false;
            e.Trace = m => Console.WriteLine("      " + m);
            try
            {
                sp.Seek(mid); Thread.Sleep(1000);
                e.Pump();
                var w = new Thread(() => { int wait = -1; while (!stop) { if (wait != 0) q.Signal.WaitOne(wait); wait = e.Pump(); } });
                w.IsBackground = true; w.Start();
                Action<int, int, int, long, string> run = (vk, n, gap, want, name) =>
                {
                    Snapshot x;
                    for (int i = 0; i < n; i++) { f.OnKey(vk, true); f.OnKey(vk, false); Thread.Sleep(gap); }
                    Thread.Sleep(1800);
                    new SpotifyPlayer(new AutoResetEvent(false)).Read(out x);
                    Check("live: " + name, Math.Abs(x.Pos - want) < 20000, new TimeSpan(x.Pos) + " want " + new TimeSpan(want));
                };
                long S = 10000000;
                run(Native.VK_VOLUME_UP, 1, 0, mid + 5 * S, "1 notch forward");
                run(Native.VK_VOLUME_DOWN, 1, 0, mid, "1 notch back");
                run(Native.VK_VOLUME_UP, 8, 25, mid + 40 * S, "8 notches forward, 25 ms apart");
                run(Native.VK_VOLUME_DOWN, 8, 5, mid, "8 notches back, 5 ms apart");
                run(Native.VK_VOLUME_DOWN, 100, 2, s.Start, "100 notches back stops at track start");
                run(Native.VK_VOLUME_UP, 200, 2, s.End - SeekEngine.EndMargin, "200 notches forward stops before track end");
            }
            finally { stop = true; q.Signal.Set(); Thread.Sleep(200); sp.Seek(orig); Thread.Sleep(600); }
            sp.Read(out s);
            Check("live: original position restored", Math.Abs(s.Pos - orig) < 20000, new TimeSpan(s.Pos));
        }

        private static int Main(string[] args)
        {
            if (args.Length > 0 && args[0] == "--volume") // print or set Spotify's mixer level on the default output
            {
                foreach (var t in SpotifyVolume.Find())
                {
                    if (!t.Default) continue;
                    var g = Guid.Empty; float x;
                    if (args.Length > 1) t.Vol.SetMasterVolume(int.Parse(args[1]) / 100f, ref g);
                    t.Vol.GetMasterVolume(out x);
                    Console.WriteLine((int)Math.Round(x * 100));
                }
                return 0;
            }
            FilterTests(); EngineTests(); QueueTests(); SettingsTests();
            if (args.Length > 0 && args[0] == "--live") Live();
            Console.WriteLine(passed + " passed, " + failed + " failed");
            return failed;
        }
    }
}
