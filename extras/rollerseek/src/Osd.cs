using System;
using System.Drawing;
using System.Drawing.Drawing2D;
using System.Runtime.InteropServices;
using System.Windows.Forms;

namespace RollerSeek
{
    /// Brief volume popup. Click-through and never takes focus.
    internal sealed class Osd : Form
    {
        private readonly Timer hide = new Timer { Interval = 1500 };
        private readonly Font big = new Font("Segoe UI", 16, FontStyle.Bold, GraphicsUnit.Pixel);
        private readonly Font small = new Font("Segoe UI", 13, GraphicsUnit.Pixel);
        private const int BaseW = 300, BaseH = 78; // size at 100% scaling
        private float scale = 1;
        private int level, system;
        private bool muted, systemMode;
        private string device = "";
        /// Screen.DeviceName to show on, e.g. \\.\DISPLAY2; empty or missing = the screen with the mouse.
        public string ScreenName = "";

        [DllImport("shell32.dll")] private static extern int SHQueryUserNotificationState(out int state);
        [DllImport("user32.dll")] private static extern bool SetWindowPos(IntPtr h, IntPtr after, int x, int y, int w, int hh, uint flags);

        public Osd()
        {
            Text = "RollerSeek volume";
            FormBorderStyle = FormBorderStyle.None;
            AutoScaleMode = AutoScaleMode.None;
            ShowInTaskbar = false;
            StartPosition = FormStartPosition.Manual;
            DoubleBuffered = true;
            BackColor = Color.FromArgb(32, 32, 32);
            Opacity = 0.94;
            hide.Tick += (a, b) => { hide.Stop(); Hide(); };
        }

        [DllImport("user32.dll")] private static extern IntPtr MonitorFromPoint(Point p, int flags);
        [DllImport("shcore.dll")] private static extern int GetDpiForMonitor(IntPtr m, int type, out uint x, out uint y);
        [DllImport("dwmapi.dll")] private static extern int DwmSetWindowAttribute(IntPtr h, int attr, ref int v, int size);

        protected override void OnHandleCreated(EventArgs e)
        {
            base.OnHandleCreated(e);
            int round = 2; // DWMWA_WINDOW_CORNER_PREFERENCE = DWMWCP_ROUND; ignored before Windows 11
            DwmSetWindowAttribute(Handle, 33, ref round, 4);
        }

        protected override bool ShowWithoutActivation { get { return true; } }
        protected override CreateParams CreateParams
        {
            get
            {
                var c = base.CreateParams;
                c.ExStyle |= 0x08000000 | 0x80 | 0x20 | 0x8; // NOACTIVATE, TOOLWINDOW, TRANSPARENT, TOPMOST
                return c;
            }
        }

        /// A window on top could disturb a game in exclusive fullscreen, so stay hidden there.
        public static bool ExclusiveFullscreen
        {
            get { int s; return SHQueryUserNotificationState(out s) >= 0 && s == 3; }
        }

        /// spotify is -1 when Spotify has no audio session.
        public void ShowLevel(int spotify, int systemLevel, bool isMuted)
        {
            level = spotify; system = systemLevel; muted = isMuted; systemMode = false;
            Pop();
        }

        /// The Windows volume of the default output, after the roller changed it.
        public void ShowSystem(int systemLevel, bool isMuted, string deviceName)
        {
            level = systemLevel; muted = isMuted; device = deviceName ?? ""; systemMode = true;
            Pop();
        }

        private void Pop()
        {
            hide.Stop();
            if (!Visible)
            {
                var area = Target().WorkingArea;
                var mid = new Point(area.Left + area.Width / 2, area.Top + area.Height / 2);
                uint dx, dy;
                scale = GetDpiForMonitor(MonitorFromPoint(mid, 2), 0, out dx, out dy) >= 0 ? dx / 96f : 1;
                int w = (int)Math.Round(BaseW * scale), h = (int)Math.Round(BaseH * scale);
                Bounds = new Rectangle(area.Left + (area.Width - w) / 2, area.Bottom - h - (int)(70 * scale), w, h);
                Show();
                SetWindowPos(Handle, (IntPtr)(-1), 0, 0, 0, 0, 0x13); // topmost; keep size, position and focus
            }
            Invalidate();
            hide.Start();
        }

        private Screen Target()
        {
            string want = ScreenName;
            if (!string.IsNullOrEmpty(want))
                foreach (var sc in Screen.AllScreens) if (sc.DeviceName == want) return sc;
            return Screen.FromPoint(Cursor.Position);
        }

        protected override void OnPaint(PaintEventArgs e)
        {
            var g = e.Graphics;
            g.ScaleTransform(scale, scale); // text and shapes are rendered at the monitor's real resolution
            g.SmoothingMode = SmoothingMode.AntiAlias;
            var white = new SolidBrush(Color.White);
            var gray = new SolidBrush(Color.FromArgb(170, 170, 170));
            var track = new SolidBrush(Color.FromArgb(75, 75, 75));
            var green = new SolidBrush(systemMode ? Color.FromArgb(76, 160, 255) : Color.FromArgb(30, 215, 96));
            using (white) using (gray) using (track) using (green)
            using (var right = new StringFormat { Alignment = StringAlignment.Far })
            {
                g.DrawString(systemMode ? "Volume" : "Spotify", big, white, 15, 9);
                g.DrawString(level < 0 ? (systemMode ? "no output" : "not playing") : muted ? "muted" : level + "%", big, white, new RectangleF(100, 9, 187, 24), right);
                var bar = new Rectangle(18, 38, 264, 8);
                using (var p = Round(bar, 4)) g.FillPath(track, p);
                if (level > 0)
                    using (var p = Round(new Rectangle(bar.X, bar.Y, Math.Max(8, bar.Width * level / 100), bar.Height), 4))
                        g.FillPath(muted ? gray : green, p);
                if (systemMode) { if (device.Length > 0) g.DrawString(device, small, gray, new RectangleF(15, 52, 272, 18), new StringFormat { Trimming = StringTrimming.EllipsisCharacter, FormatFlags = StringFormatFlags.NoWrap }); }
                else if (system >= 0) g.DrawString("System " + system + "%", small, gray, 15, 52);
            }
        }

        private static GraphicsPath Round(Rectangle r, int radius)
        {
            int d = radius * 2;
            var p = new GraphicsPath();
            p.AddArc(r.X, r.Y, d, d, 180, 90);
            p.AddArc(r.Right - d, r.Y, d, d, 270, 90);
            p.AddArc(r.Right - d, r.Bottom - d, d, d, 0, 90);
            p.AddArc(r.X, r.Bottom - d, d, d, 90, 90);
            p.CloseFigure();
            return p;
        }
    }
}
