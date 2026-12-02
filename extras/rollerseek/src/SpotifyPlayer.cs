using System;
using System.Threading;
using Windows.Foundation;
using Windows.Media.Control;
using Manager = Windows.Media.Control.GlobalSystemMediaTransportControlsSessionManager;
using Session = Windows.Media.Control.GlobalSystemMediaTransportControlsSession;

namespace RollerSeek
{
    /// Spotify through the Windows media-controls API. Used from the worker thread only;
    /// WinRT callbacks just set flags and wake the worker.
    internal sealed class SpotifyPlayer : IPlayer
    {
        private readonly AutoResetEvent wake;
        public volatile Action Changed; // Spotify started, stopped, played or paused
        private readonly TypedEventHandler<Session, MediaPropertiesChangedEventArgs> onProps;
        private readonly TypedEventHandler<Session, PlaybackInfoChangedEventArgs> onPlay;
        private Manager manager;
        private Session session;
        private int sessionsDirty = 1, propsDirty = 1, gen;
        private long propsChangedUtc, trackChangedUtc;
        private string trackKey;

        public bool Connected { get { return manager != null; } }

        public SpotifyPlayer(AutoResetEvent wakeWorker)
        {
            wake = wakeWorker;
            onProps = (a, b) =>
            {
                Interlocked.Exchange(ref propsChangedUtc, DateTime.UtcNow.Ticks);
                Volatile.Write(ref propsDirty, 1);
                wake.Set();
                Notify(); // the audio session may only exist by the next track
            };
            onPlay = (a, b) => { wake.Set(); Notify(); };
        }

        private void Notify() { var c = Changed; if (c != null) c(); }

        private static T Wait<T>(IAsyncOperation<T> op, int ms)
        {
            if (op.Status == AsyncStatus.Started)
            {
                var done = new ManualResetEventSlim(false); // not disposed: completion may arrive after a timeout
                op.Completed = (o, st) => done.Set();
                if (!done.Wait(ms)) throw new TimeoutException();
            }
            return op.GetResults(); // throws if the operation failed
        }

        private void Refresh()
        {
            if (manager == null)
            {
                manager = Wait(Manager.RequestAsync(), 3000);
                manager.SessionsChanged += (a, b) => { Volatile.Write(ref sessionsDirty, 1); wake.Set(); Notify(); };
            }
            if (Interlocked.Exchange(ref sessionsDirty, 0) == 0) return;
            Session found = null;
            foreach (var s in manager.GetSessions())
                if (IsSpotify(s.SourceAppUserModelId)) { found = s; break; }
            Detach();
            session = found;
            if (session == null) return;
            session.MediaPropertiesChanged += onProps;
            session.PlaybackInfoChanged += onPlay;
            Interlocked.Exchange(ref propsChangedUtc, 0);
            Volatile.Write(ref propsDirty, 1);
        }

        // Microsoft Store build ("SpotifyAB.SpotifyMusic_...!Spotify") and desktop build ("Spotify.exe").
        internal static bool IsSpotify(string id)
        {
            return id != null && (id.StartsWith("SpotifyAB.SpotifyMusic", StringComparison.OrdinalIgnoreCase)
                || id.Equals("Spotify.exe", StringComparison.OrdinalIgnoreCase)
                || id.Equals("Spotify", StringComparison.OrdinalIgnoreCase));
        }

        private void Detach()
        {
            if (session == null) return;
            try { session.MediaPropertiesChanged -= onProps; session.PlaybackInfoChanged -= onPlay; }
            catch (Exception) { } // the session may already be gone
            session = null;
        }

        public bool Read(out Snapshot s)
        {
            for (int attempt = 0; attempt < 2; attempt++)
            {
                try
                {
                    if (ReadOnce(out s)) return true;
                    break;
                }
                catch (Exception) // Spotify or the media service restarted: reconnect once
                {
                    Detach();
                    manager = null;
                    Volatile.Write(ref sessionsDirty, 1);
                }
            }
            s = new Snapshot();
            return false;
        }

        private bool ReadOnce(out Snapshot s)
        {
            s = new Snapshot();
            Refresh();
            if (session == null) return false;
            if (Interlocked.Exchange(ref propsDirty, 0) == 1)
            {
                try
                {
                    var p = Wait(session.TryGetMediaPropertiesAsync(), 500);
                    string key = p.Title + "\n" + p.Artist + "\n" + p.AlbumTitle;
                    if (key != trackKey)
                    {
                        // The first sight of a session is not a track change (timestamp 0).
                        trackChangedUtc = Interlocked.Read(ref propsChangedUtc);
                        trackKey = key;
                        gen++;
                    }
                }
                catch (Exception) { gen++; } // unknown: drop our own estimate and trust Spotify's
            }
            var t = session.GetTimelineProperties();
            var info = session.GetPlaybackInfo();
            s.Start = Math.Max(t.StartTime.Ticks, t.MinSeekTime.Ticks);
            s.End = t.MaxSeekTime.Ticks > 0 ? Math.Min(t.EndTime.Ticks, t.MaxSeekTime.Ticks) : t.EndTime.Ticks;
            s.Pos = t.Position.Ticks;
            s.UpdatedUtc = t.LastUpdatedTime.UtcTicks;
            s.Playing = info.PlaybackStatus == GlobalSystemMediaTransportControlsSessionPlaybackStatus.Playing;
            s.Rate = info.PlaybackRate ?? 1;
            s.CanSeek = info.Controls.IsPlaybackPositionEnabled;
            s.TrackGen = gen;
            s.TrackChangedUtc = trackChangedUtc;
            return true;
        }

        public bool Seek(long pos)
        {
            try { return session != null && Wait(session.TryChangePlaybackPositionAsync(pos), 1000); }
            catch (Exception) { return false; }
        }
    }
}
