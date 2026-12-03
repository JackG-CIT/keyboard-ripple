using System;
using System.Drawing;
using System.Drawing.Drawing2D;
using System.Threading;
using System.Windows.Forms;

namespace RollerSeek
{
    internal static class Program
    {
        [STAThread]
        private static int Main(string[] args)
        {
            string cmd = args.Length > 0 ? args[0] : "";
            bool first;
            using (var mutex = new Mutex(true, @"Local\RollerSeek.Instance", out first))
            using (var exit = new EventWaitHandle(false, EventResetMode.AutoReset, @"Local\RollerSeek.Exit"))
            using (var show = new EventWaitHandle(false, EventResetMode.AutoReset, @"Local\RollerSeek.Show"))
            {
                if (!first) { (cmd == "--exit" ? exit : show).Set(); return 0; }
                if (cmd == "--exit") return 0;
                exit.Reset(); show.Reset();
                Application.EnableVisualStyles();
                Application.SetCompatibleTextRenderingDefault(false);
                using (var app = new App(exit, show, cmd == "--diag")) Application.Run(app);
                GC.KeepAlive(mutex);
            }
            return 0;
        }
    }

    internal sealed class App : ApplicationContext
    {
        private readonly Settings settings = Settings.Load();
        private readonly NotchQueue queue = new NotchQueue(), volumeQueue = new NotchQueue(), lightQueue = new NotchQueue(), systemQueue = new NotchQueue();
        private readonly SpotifyVolume volume;
        private readonly SpotifyPlayer player;
        private readonly Osd osd = new Osd();
        private int lastHover;
        private readonly KeyboardHook hook;
        private readonly RollerFilter filter;
        private readonly SeekEngine engine;
        private readonly NotifyIcon tray;
        private readonly MenuItem enabledItem;
        private readonly Control ui = new Control();
        private readonly Icon iconOn, iconOff;
        private readonly RegisteredWaitHandle waitExit, waitShow;
        private SettingsForm settingsForm;
        private volatile DiagForm diagForm;
        private volatile bool stopping;

        public App(WaitHandle exit, WaitHandle show, bool diag)
        {
            if (ui.Handle == IntPtr.Zero) throw new InvalidOperationException(); // forces handle creation
            filter = new RollerFilter(queue, volumeQueue, lightQueue, vk => (Native.GetAsyncKeyState(vk) & 0x8000) != 0);
            hook = new KeyboardHook(filter);
            volume = new SpotifyVolume(volumeQueue, System.IO.Path.Combine(Settings.Dir, "volumes.ini"));
            player = new SpotifyPlayer(queue.Signal) { Changed = volume.RequestSync };
            engine = new SeekEngine(player, queue, () => DateTime.UtcNow.Ticks);
            new Thread(Worker) { IsBackground = true, Name = "seek", Priority = ThreadPriority.AboveNormal }.Start();
            volume.RequestSync();
            new Thread(LightWorker) { IsBackground = true, Name = "light", Priority = ThreadPriority.AboveNormal }.Start();
            new Thread(VolumeWorker) { IsBackground = true, Name = "volume", Priority = ThreadPriority.AboveNormal }.Start();
            new Thread(SystemWorker) { IsBackground = true, Name = "system volume", Priority = ThreadPriority.AboveNormal }.Start();

            iconOn = MakeIcon(Color.FromArgb(30, 215, 96));
            iconOff = MakeIcon(Color.Gray);
            enabledItem = new MenuItem("Enabled", (a, b) => { settings.Enabled = !settings.Enabled; Persist(); Apply(); });
            tray = new NotifyIcon
            {
                ContextMenu = new ContextMenu(new[] {
                    enabledItem,
                    new MenuItem("Settings...", (a, b) => ShowSettings()),
                    new MenuItem("Diagnostics...", (a, b) => ShowDiag()),
                    new MenuItem("-"),
                    new MenuItem("Exit", (a, b) => ExitThread()) })
            };
            tray.MouseClick += (a, b) => { if (b.Button == MouseButtons.Left) volume.RequestLevel(true); };
            tray.MouseMove += (a, b) =>
            {
                int t = Environment.TickCount;
                if (t - lastHover < 500) return;
                lastHover = t;
                volume.RequestLevel(false); // refresh the tooltip while hovering; nothing is polled otherwise
            };
            volume.Report = (sp, sys, muted, popup) => Post(() => OnLevel(sp, sys, muted, popup));
            tray.DoubleClick += (a, b) => ShowSettings();
            Apply();
            tray.Visible = true;
            if (diag) ShowDiag();
            waitExit = ThreadPool.RegisterWaitForSingleObject(exit, (a, b) => Post(ExitThread), null, -1, true);
            waitShow = ThreadPool.RegisterWaitForSingleObject(show, (a, b) => Post(ShowSettings), null, -1, false);
        }

        private void Post(Action a) { try { ui.BeginInvoke(a); } catch (InvalidOperationException) { } }

        private void OnLevel(int spotify, int system, bool muted, bool popup)
        {
            if (stopping) return;
            tray.Text = spotify < 0 ? "RollerSeek: Spotify not playing"
                : "RollerSeek: Spotify " + (muted ? "muted" : spotify + "%") + ", system " + system + "%";
            if (popup && settings.Popup && !Osd.ExclusiveFullscreen) osd.ShowLevel(spotify, system, muted);
        }

        private void OnSystem(SystemVolume.Reading r)
        {
            if (stopping || !settings.SystemPopup || Osd.ExclusiveFullscreen) return;
            osd.ShowSystem(r.Level, r.Muted, r.Device);
        }

        /// Plain roller: Windows changes the volume itself; read the result and show it.
        private void SystemWorker()
        {
            var last = new SystemVolume.Reading { Level = -2 };
            bool settle = false;
            while (!stopping)
            {
                bool got = systemQueue.Signal.WaitOne(settle ? 250 : -1);
                if (stopping) break;
                int d;
                while (systemQueue.TryPop(out d)) { }
                if (got) Thread.Sleep(40); // the key reaches Windows after the hook returns
                try
                {
                    var r = SystemVolume.Read();
                    // A last look once the roller stops, in case Windows applied the final notch late.
                    if (got || r.Level != last.Level || r.Muted != last.Muted || r.Device != last.Device) Post(() => OnSystem(r));
                    last = r;
                    var t = volume.Trace;
                    if (t != null && got) t("system " + (r.Muted ? "muted" : r.Level + "%") + " on " + r.Device);
                }
                catch (Exception e) { var t = volume.Trace; if (t != null) t("system volume error: " + e.Message); }
                settle = got;
            }
        }

        private void Worker()
        {
            int wait = 0; // pump once at startup so Spotify is already connected at the first notch
            while (!stopping)
            {
                if (wait != 0) queue.Signal.WaitOne(wait);
                try { wait = engine.Pump(); }
                catch (Exception e) { var t = engine.Trace; if (t != null) t("error: " + e.Message); wait = -1; }
                // At boot the media service may not be ready yet; keep trying so nothing depends on a notch.
                if (wait == -1 && !player.Connected) wait = 5000;
            }
        }

        /// Both modifiers + roller: tell Razer Ripple, through its named semaphores, to change its brightness.
        private void LightWorker()
        {
            while (!stopping)
            {
                lightQueue.Signal.WaitOne();
                int d, up = 0, down = 0, privacy = 0;
                while (lightQueue.TryPop(out d)) if (d == RollerFilter.PrivacyPress) privacy++; else if (d > 0) up++; else down++;
                if (up + down + privacy == 0) continue;
                bool ok = Release(@"Local\RazerRippleBrightUp", up) & Release(@"Local\RazerRippleBrightDown", down) & Release(@"Local\RazerRipplePrivacy", privacy);
                var t = volume.Trace;
                if (t != null) t(ok ? "lighting +" + up + " -" + down + (privacy > 0 ? ", hide typing toggled" : "") : "lighting ignored: Razer Ripple is not running");
            }
        }

        private static bool Release(string name, int n)
        {
            if (n == 0) return true;
            try
            {
                using (var s = Semaphore.OpenExisting(name)) s.Release(n);
                return true;
            }
            catch (WaitHandleCannotBeOpenedException) { return false; }
            catch (UnauthorizedAccessException) { return false; }
            catch (SemaphoreFullException) { return true; }
        }

        private void VolumeWorker()
        {
            bool sync = false;
            while (!stopping)
            {
                // Sleep until a notch, or one quiet second when a sync or save is due.
                bool signalled = volumeQueue.Signal.WaitOne(sync || volume.Dirty ? 1000 : -1);
                try
                {
                    sync |= volume.Pump();
                    if (signalled) continue;
                    if (sync) { sync = false; volume.Sync(); }
                    if (volume.Dirty) volume.Save();
                }
                catch (Exception e) { sync = false; var t = volume.Trace; if (t != null) t("error: " + e.Message); }
            }
        }

        private void Apply()
        {
            filter.ModifierVk = Settings.ModVks[settings.Modifier];
            engine.StepSeconds = settings.Seconds;
            filter.VolumeModifierVk = settings.VolumeModifier < 0 ? 0 : Settings.ModVks[settings.VolumeModifier];
            volume.Step = settings.VolumeStep;
            filter.SystemQueue = settings.SystemPopup ? systemQueue : null;
            osd.ScreenName = settings.PopupScreen;
            string error = null;
            // Disabled means the hook is fully removed, not merely idle.
            if (settings.Enabled) { if (!hook.Start()) error = hook.Error; } else hook.Stop();
            enabledItem.Checked = settings.Enabled;
            tray.Icon = hook.Running ? iconOn : iconOff;
            tray.Text = error ?? "RollerSeek: " + (settings.Enabled ? Settings.ModNames[settings.Modifier] + " + roller = " + settings.Seconds + " s" : "disabled");
        }

        private void Persist()
        {
            try { settings.Save(); }
            catch (Exception e) { MessageBox.Show("Could not save settings: " + e.Message, "RollerSeek"); }
        }

        private void ShowSettings()
        {
            if (settingsForm != null) { settingsForm.Activate(); return; }
            using (settingsForm = new SettingsForm(settings))
                if (settingsForm.ShowDialog() == DialogResult.OK) { Persist(); Apply(); }
            settingsForm = null;
        }

        private void ShowDiag()
        {
            if (diagForm != null) { diagForm.Activate(); return; }
            diagForm = new DiagForm();
            diagForm.FormClosed += (a, b) => { hook.Trace = null; engine.Trace = null; volume.Trace = null; diagForm = null; };
            diagForm.Show();
            hook.Trace = (vk, down, sw) => Log("HOOK  " + (vk == Native.VK_VOLUME_UP ? "VolumeUp   " : vk == Native.VK_VOLUME_MUTE ? "VolumeMute " : "VolumeDown ")
                + (down ? "press    " : "release  ") + (sw ? "swallowed (Spotify)" : "passed (volume)"));
            engine.Trace = m => Log("SEEK  " + m);
            volume.Trace = m => Log("SPVOL " + m);
        }

        private void Log(string m) { var f = diagForm; if (f != null) f.Log(m); }

        protected override void ExitThreadCore()
        {
            stopping = true;
            queue.Signal.Set();
            hook.Stop();
            volumeQueue.Signal.Set();
            lightQueue.Signal.Set();
            systemQueue.Signal.Set();
            if (volume.Dirty) volume.Save();
            waitExit.Unregister(null);
            waitShow.Unregister(null);
            tray.Visible = false;
            tray.Dispose();
            osd.Dispose();
            base.ExitThreadCore();
        }

        private static Icon MakeIcon(Color c)
        {
            using (var bmp = new Bitmap(32, 32))
            {
                using (var g = Graphics.FromImage(bmp))
                using (var b = new SolidBrush(c))
                {
                    g.SmoothingMode = SmoothingMode.AntiAlias;
                    g.FillEllipse(b, 0, 0, 31, 31);
                    g.FillPolygon(Brushes.Black, new[] { new Point(7, 9), new Point(16, 16), new Point(7, 23) });
                    g.FillPolygon(Brushes.Black, new[] { new Point(16, 9), new Point(25, 16), new Point(16, 23) });
                }
                return Icon.FromHandle(bmp.GetHicon()); // two icons for the process lifetime
            }
        }
    }
}
