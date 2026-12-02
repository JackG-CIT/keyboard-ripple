using System;
using System.Threading;

namespace RollerSeek
{
    internal struct Snapshot
    {
        public long Pos, Start, End;        // 100 ns ticks
        public long UpdatedUtc;             // when Pos was true
        public bool Playing, CanSeek;
        public double Rate;
        public int TrackGen;                // changes whenever the track changes
        public long TrackChangedUtc;
    }

    internal interface IPlayer
    {
        bool Read(out Snapshot s);
        bool Seek(long pos);
    }

    /// Turns ordered notches into absolute seeks. Spotify's reported position lags a seek by ~200 ms,
    /// so after a seek we trust our own target for a while; otherwise fast notches would be lost.
    internal sealed class SeekEngine
    {
        private const long Ms = TimeSpan.TicksPerMillisecond;
        private const long TrustOwn = 1500 * Ms;        // ignore the reported position this long after a seek
        private const long MinGap = 40 * Ms;            // coalesce seeks closer together than this
        public const long EndMargin = 1000 * Ms;        // seeking to the exact end would skip the track

        private readonly IPlayer player;
        private readonly NotchQueue queue;
        private readonly Func<long> now;
        private long stepTicks = 5 * TimeSpan.TicksPerSecond;

        private bool haveOwn, lastPlaying;
        private long ownPos, ownAt, trustUntil, lastSeekAt;
        private int gen = -1;
        public volatile Action<string> Trace;

        public SeekEngine(IPlayer p, NotchQueue q, Func<long> clock) { player = p; queue = q; now = clock; }
        public double StepSeconds { set { Interlocked.Exchange(ref stepTicks, (long)Math.Round(value * TimeSpan.TicksPerSecond)); } }

        /// Handles state changes and pending notches. Returns ms until it wants to run again, or -1.
        public int Pump()
        {
            Snapshot s;
            bool ok = player.Read(out s);
            long t = now();
            if (ok) Track(ref s, t);
            if (queue.Empty) return -1;

            int d;
            if (!ok || !s.CanSeek || s.End <= s.Start)
            {
                int n = 0;
                while (queue.TryPop(out d)) n++;
                Say(n + " notch(es) ignored: " + (ok ? "track is not seekable" : "Spotify is not available"));
                return -1;
            }
            // New track, but the timeline still describes the old one: hold the notches briefly.
            if (s.UpdatedUtc < s.TrackChangedUtc && t - s.TrackChangedUtc < 600 * Ms) return 30;
            if (lastSeekAt != 0 && t >= lastSeekAt && t - lastSeekAt < MinGap) return (int)((MinGap - (t - lastSeekAt)) / Ms) + 1;

            long from = Clamp(Estimate(ref s, t), s.Start, s.End), pos = from, step = Interlocked.Read(ref stepTicks);
            long max = Math.Max(s.Start, s.End - EndMargin);
            int count = 0;
            while (queue.TryPop(out d))
            {
                count++;
                // Inside the end margin a forward notch holds still rather than jumping backward.
                pos = d > 0 ? Math.Max(pos, Math.Min(pos + step, max)) : Math.Max(s.Start, pos - step);
            }
            if (pos == from) { Say(count + " notch(es): no net movement or already at track edge"); return -1; }
            bool done = player.Seek(pos) || player.Seek(pos);
            long after = now();
            lastSeekAt = after;
            if (done) { haveOwn = true; ownPos = pos; ownAt = after; trustUntil = after + TrustOwn; }
            Say(count + " notch(es): " + Fmt(from) + " -> " + Fmt(pos) + (done ? "" : "  FAILED"));
            return queue.Empty ? -1 : 1;
        }

        private void Track(ref Snapshot s, long t)
        {
            if (s.TrackGen != gen) { gen = s.TrackGen; haveOwn = false; trustUntil = 0; lastPlaying = s.Playing; return; }
            if (s.Playing == lastPlaying) return;
            // Play/pause: work out where we are under the old state, then continue under the new one.
            long est = Estimate(ref s, t);
            haveOwn = true; ownPos = est; ownAt = t; lastPlaying = s.Playing;
        }

        private long Estimate(ref Snapshot s, long t)
        {
            bool useOwn = haveOwn && (t < trustUntil || s.UpdatedUtc <= ownAt);
            if (!useOwn) haveOwn = false;
            long pos = useOwn ? ownPos : s.Pos, at = useOwn ? ownAt : s.UpdatedUtc;
            if (lastPlaying && t > at) pos += (long)((t - at) * (s.Rate > 0 ? s.Rate : 1));
            return pos;
        }

        private static long Clamp(long v, long lo, long hi) { return v < lo ? lo : v > hi ? hi : v; }
        private static string Fmt(long t) { return new TimeSpan(t).ToString(@"m\:ss\.fff"); }
        private void Say(string m) { var a = Trace; if (a != null) a(m); }
    }
}
