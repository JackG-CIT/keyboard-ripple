using System;
using System.Collections.Generic;
using System.Globalization;
using System.IO;
using System.Runtime.InteropServices;
using System.Threading;

namespace RollerSeek
{
    /// Spotify's own level in the Windows volume mixer, kept separately for each output device.
    /// Talks only to the Windows audio service; never opens the Spotify process.
    internal sealed class SpotifyVolume
    {
        internal struct Target { public string Device, Instance; public int State; public bool Default; public ISimpleVolume Vol; public IDevice Dev; }

        private readonly NotchQueue queue;
        private readonly Dictionary<string, int> saved = new Dictionary<string, int>();
        private readonly HashSet<string> seen = new HashSet<string>(); // session instances already checked
        private readonly string file;
        private int syncRequested, levelRequested;
        private volatile int step = 2;
        public volatile Action<string> Trace;
        public volatile Action<int, int, bool, bool> Report; // Spotify % (-1 = none), system %, muted, show popup

        public SpotifyVolume(NotchQueue q, string savePath)
        {
            queue = q;
            file = savePath;
            try
            {
                foreach (string line in File.ReadAllLines(file))
                {
                    int i = line.LastIndexOf('='), v;
                    if (i > 0 && int.TryParse(line.Substring(i + 1), NumberStyles.None, CultureInfo.InvariantCulture, out v) && v <= 100) saved[line.Substring(0, i)] = v;
                }
            }
            catch (IOException) { }
            catch (UnauthorizedAccessException) { }
        }

        public int Step { set { step = value; } }

        /// Spotify started, stopped, paused or played: check whether a remembered level was lost.
        public void RequestSync() { Interlocked.Exchange(ref syncRequested, 1); queue.Signal.Set(); }

        /// Ask for the current level; it arrives through Report.
        public void RequestLevel(bool popup) { Interlocked.Exchange(ref levelRequested, popup ? 2 : 1); queue.Signal.Set(); }

        private void SendReport(List<Target> targets, bool popup)
        {
            var r = Report;
            if (r == null) return;
            if (targets.Count == 0) { r(-1, -1, false, popup); return; }
            bool muted;
            targets[0].Vol.GetMute(out muted);
            r(Get(targets[0].Vol), SystemLevel(targets[0].Dev), muted, popup);
        }

        private static int SystemLevel(IDevice dev)
        {
            object o; float f;
            var iid = typeof(IEndpointVolume).GUID;
            if (dev.Activate(ref iid, 23, IntPtr.Zero, out o) < 0 || ((IEndpointVolume)o).GetMasterVolumeLevelScalar(out f) < 0) return -1;
            return (int)Math.Round(f * 100);
        }

        /// Returns true if it wants to be called again in a second.
        public bool Pump()
        {
            if (!queue.Empty) ApplyNotches();
            int want = Interlocked.Exchange(ref levelRequested, 0);
            if (want != 0) SendReport(Pick(Find()), want == 2);
            if (Interlocked.Exchange(ref syncRequested, 0) == 0) return false;
            return true; // Spotify opens its audio session slightly after it reports playing
        }

        public void Sync()
        {
            foreach (var t in Find())
            {
                int want;
                // Windows normally remembers the level itself, but a Spotify update changes its path and resets it to 100.
                if (!seen.Add(t.Device + "|" + t.Instance) || !saved.TryGetValue(t.Device, out want)) continue;
                if (Get(t.Vol) == 100 && want != 100) { Set(t.Vol, want); Say("restored " + want + "%"); }
            }
        }

        private void ApplyNotches()
        {
            var targets = Pick(Find());
            var levels = new int[targets.Count];
            for (int i = 0; i < levels.Length; i++) levels[i] = Get(targets[i].Vol);
            int d, n = 0, s = step;
            while (queue.TryPop(out d))
            {
                n++;
                for (int i = 0; i < levels.Length; i++) levels[i] = Next(levels[i], d, s);
            }
            for (int i = 0; i < levels.Length; i++)
            {
                Set(targets[i].Vol, levels[i]);
                seen.Add(targets[i].Device + "|" + targets[i].Instance);
                int old;
                if (!saved.TryGetValue(targets[i].Device, out old) || old != levels[i]) { saved[targets[i].Device] = levels[i]; dirty = true; }
                Say(n + " notch(es) -> " + levels[i] + "%");
            }
            SendReport(targets, true);
            if (levels.Length == 0) Say(n + " notch(es) ignored: Spotify has no audio session");
        }

        private bool dirty;
        public bool Dirty { get { return dirty; } }
        public void Save()
        {
            dirty = false;
            var lines = new List<string>();
            foreach (var kv in saved) lines.Add(kv.Key + "=" + kv.Value.ToString(CultureInfo.InvariantCulture));
            try { Directory.CreateDirectory(Path.GetDirectoryName(file)); File.WriteAllLines(file, lines); }
            catch (IOException) { }
            catch (UnauthorizedAccessException) { }
        }

        internal static int Next(int level, int dir, int step) { return Math.Max(0, Math.Min(100, level + dir * step)); }

        /// Whatever Spotify is playing through; if it is paused, the default output.
        private static List<Target> Pick(List<Target> all)
        {
            var active = all.FindAll(t => t.State == 1);
            return active.Count > 0 ? active : all.FindAll(t => t.Default);
        }

        private static int Get(ISimpleVolume v) { float f; Check(v.GetMasterVolume(out f)); return (int)Math.Round(f * 100); }
        private static void Set(ISimpleVolume v, int pct) { var g = Guid.Empty; Check(v.SetMasterVolume(pct / 100f, ref g)); }
        private static void Check(int hr) { if (hr < 0) Marshal.ThrowExceptionForHR(hr); }
        private void Say(string m) { var a = Trace; if (a != null) a(m); }

        internal static List<Target> Find()
        {
            var list = new List<Target>();
            var en = (IDeviceEnumerator)new DeviceEnumerator();
            IDevice def; string defId = "";
            if (en.GetDefaultAudioEndpoint(0, 1, out def) >= 0) def.GetId(out defId);
            IDeviceCollection devs; int n;
            Check(en.EnumAudioEndpoints(0, 1, out devs)); // render, active
            devs.GetCount(out n);
            for (int i = 0; i < n; i++)
            {
                IDevice dev; string id; object o; ISessionEnumerator se; int m;
                if (devs.Item(i, out dev) < 0 || dev.GetId(out id) < 0) continue;
                var iid = typeof(ISessionManager2).GUID;
                if (dev.Activate(ref iid, 23, IntPtr.Zero, out o) < 0) continue; // device just vanished
                if (((ISessionManager2)o).GetSessionEnumerator(out se) < 0) continue;
                se.GetCount(out m);
                for (int j = 0; j < m; j++)
                {
                    object so; string sid, inst; int state;
                    if (se.GetSession(j, out so) < 0) continue;
                    var c = (ISessionControl2)so;
                    if (c.GetSessionIdentifier(out sid) < 0 || sid == null || sid.IndexOf(@"\Spotify.exe", StringComparison.OrdinalIgnoreCase) < 0) continue;
                    if (c.GetState(out state) < 0 || state == 2) continue; // expired
                    c.GetSessionInstanceIdentifier(out inst);
                    list.Add(new Target { Device = id, Instance = inst, State = state, Default = id == defId, Vol = (ISimpleVolume)so, Dev = dev });
                }
            }
            return list;
        }
    }

    [ComImport, Guid("BCDE0395-E52F-467C-8E3D-C4579291692E")]
    internal class DeviceEnumerator { }
    [ComImport, Guid("A95664D2-9614-4F35-A746-DE8DB63617E6"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
    internal interface IDeviceEnumerator
    {
        [PreserveSig] int EnumAudioEndpoints(int flow, int mask, out IDeviceCollection c);
        [PreserveSig] int GetDefaultAudioEndpoint(int flow, int role, out IDevice d);
    }
    [ComImport, Guid("0BD7A1BE-7A1A-44DB-8397-CC5392387B5E"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
    internal interface IDeviceCollection
    {
        [PreserveSig] int GetCount(out int n);
        [PreserveSig] int Item(int i, out IDevice d);
    }
    [ComImport, Guid("D666063F-1587-4E43-81F1-B948E807363F"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
    internal interface IDevice
    {
        [PreserveSig] int Activate(ref Guid iid, int ctx, IntPtr p, [MarshalAs(UnmanagedType.IUnknown)] out object o);
        [PreserveSig] int OpenPropertyStore(int access, out IntPtr s);
        [PreserveSig] int GetId([MarshalAs(UnmanagedType.LPWStr)] out string id);
    }
    [ComImport, Guid("77AA99A0-1BD6-484F-8BC7-2C654C9A9B6F"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
    internal interface ISessionManager2
    {
        [PreserveSig] int NotUsed1();
        [PreserveSig] int NotUsed2();
        [PreserveSig] int GetSessionEnumerator(out ISessionEnumerator e);
    }
    [ComImport, Guid("E2F5BB11-0570-40CA-ACDD-3AA01277DEE8"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
    internal interface ISessionEnumerator
    {
        [PreserveSig] int GetCount(out int n);
        [PreserveSig] int GetSession(int i, [MarshalAs(UnmanagedType.IUnknown)] out object s);
    }
    [ComImport, Guid("BFB7FF88-7239-4FC9-8FA2-07C950BE9C6D"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
    internal interface ISessionControl2
    {
        [PreserveSig] int GetState(out int s);
        [PreserveSig] int N1(); [PreserveSig] int N2(); [PreserveSig] int N3(); [PreserveSig] int N4();
        [PreserveSig] int N5(); [PreserveSig] int N6(); [PreserveSig] int N7(); [PreserveSig] int N8();
        [PreserveSig] int GetSessionIdentifier([MarshalAs(UnmanagedType.LPWStr)] out string s);
        [PreserveSig] int GetSessionInstanceIdentifier([MarshalAs(UnmanagedType.LPWStr)] out string s);
    }
    [ComImport, Guid("87CE5498-68D6-44E5-9215-6DA47EF883D8"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
    internal interface ISimpleVolume
    {
        [PreserveSig] int SetMasterVolume(float v, ref Guid ctx);
        [PreserveSig] int GetMasterVolume(out float v);
        [PreserveSig] int SetMute([MarshalAs(UnmanagedType.Bool)] bool m, ref Guid ctx);
        [PreserveSig] int GetMute([MarshalAs(UnmanagedType.Bool)] out bool m);
    }
    [ComImport, Guid("5CDF2C82-841E-4546-9722-0CF74078229A"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
    internal interface IEndpointVolume
    {
        [PreserveSig] int N1(); [PreserveSig] int N2(); [PreserveSig] int N3();
        [PreserveSig] int N4(); [PreserveSig] int N5(); [PreserveSig] int N6();
        [PreserveSig] int GetMasterVolumeLevelScalar(out float v);
    }
}
