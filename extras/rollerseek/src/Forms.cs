using System;
using System.Drawing;
using System.IO;
using System.Windows.Forms;

namespace RollerSeek
{
    internal static class Dpi
    {
        /// Fonts follow the system DPI by themselves; this makes a 100%-scale pixel layout follow too.
        public static void Apply(Form f)
        {
            using (var g = Graphics.FromHwnd(IntPtr.Zero)) f.Scale(new SizeF(g.DpiX / 96f, g.DpiY / 96f));
        }
    }

    internal sealed class SettingsForm : Form
    {
        public SettingsForm(Settings s)
        {
            Text = "RollerSeek settings";
            Font = SystemFonts.MessageBoxFont;
            AutoScaleMode = AutoScaleMode.None;
            ClientSize = new Size(320, 316);
            FormBorderStyle = FormBorderStyle.FixedDialog;
            MaximizeBox = MinimizeBox = false;
            StartPosition = FormStartPosition.CenterScreen;
            var mod = new ComboBox { Left = 150, Top = 14, Width = 150, DropDownStyle = ComboBoxStyle.DropDownList };
            mod.Items.AddRange(Settings.ModNames);
            mod.SelectedIndex = s.Modifier;
            var sec = new NumericUpDown { Left = 150, Top = 46, Width = 150, DecimalPlaces = 1, Minimum = 0.5m, Maximum = 300, Value = (decimal)s.Seconds };
            var vmod = new ComboBox { Left = 150, Top = 78, Width = 150, DropDownStyle = ComboBoxStyle.DropDownList };
            vmod.Items.Add("Off");
            vmod.Items.AddRange(Settings.ModNames);
            vmod.SelectedIndex = s.VolumeModifier + 1;
            var vstep = new NumericUpDown { Left = 150, Top = 110, Width = 150, Minimum = 1, Maximum = 25, Value = s.VolumeStep };
            var popup = new CheckBox { Left = 18, Top = 144, Width = 280, Text = "Show Spotify volume popup", Checked = s.Popup };
            var sysPopup = new CheckBox { Left = 18, Top = 170, Width = 280, Text = "Show Windows volume popup (roller alone)", Checked = s.SystemPopup };
            var screen = new ComboBox { Left = 150, Top = 200, Width = 150, DropDownStyle = ComboBoxStyle.DropDownList };
            var screens = Screen.AllScreens;
            screen.Items.Add("Screen with mouse");
            screen.SelectedIndex = 0;
            for (int i = 0; i < screens.Length; i++)
            {
                var b = screens[i].Bounds;
                screen.Items.Add("Screen " + (i + 1) + " (" + b.Width + "x" + b.Height + (screens[i].Primary ? ", main" : "") + ")");
                if (screens[i].DeviceName == s.PopupScreen) screen.SelectedIndex = i + 1;
            }
            if (s.PopupScreen.Length > 0 && screen.SelectedIndex == 0) screen.SelectedIndex = screen.Items.Add("Saved screen (not connected)");
            var auto = new CheckBox { Left = 18, Top = 236, Width = 280, Text = "Start with Windows", Checked = Settings.AutoStart };
            var ok = new Button { Left = 144, Top = 276, Width = 75, Height = 26, Text = "OK", DialogResult = DialogResult.OK };
            var cancel = new Button { Left = 225, Top = 276, Width = 75, Height = 26, Text = "Cancel", DialogResult = DialogResult.Cancel };
            ok.Click += (a, b) =>
            {
                if (vmod.SelectedIndex == mod.SelectedIndex + 1)
                {
                    MessageBox.Show(this, "Choose two different modifier keys.", "RollerSeek");
                    DialogResult = DialogResult.None;
                    return;
                }
                s.VolumeModifier = vmod.SelectedIndex - 1;
                s.VolumeStep = (int)vstep.Value;
                s.Popup = popup.Checked;
                s.SystemPopup = sysPopup.Checked;
                // A screen that is unplugged right now keeps its setting rather than being forgotten.
                if (screen.SelectedIndex == 0) s.PopupScreen = "";
                else if (screen.SelectedIndex - 1 < screens.Length) s.PopupScreen = screens[screen.SelectedIndex - 1].DeviceName;
                s.Modifier = mod.SelectedIndex;
                s.Seconds = (double)sec.Value;
                try { if (auto.Checked != Settings.AutoStart) Settings.AutoStart = auto.Checked; }
                catch (Exception e) { MessageBox.Show(this, "Could not change startup: " + e.Message, "RollerSeek"); }
            };
            Controls.AddRange(new Control[] {
                new Label { Left = 16, Top = 17, Width = 130, Text = "Seek key" },
                new Label { Left = 16, Top = 81, Width = 130, Text = "Spotify volume key" },
                new Label { Left = 16, Top = 113, Width = 130, Text = "Volume % per notch" },
                new Label { Left = 16, Top = 49, Width = 130, Text = "Seconds per notch" },
                new Label { Left = 16, Top = 203, Width = 130, Text = "Popups show on" }, mod, sec, vmod, vstep, popup, sysPopup, screen, auto, ok, cancel });
            Dpi.Apply(this);
            AcceptButton = ok;
            CancelButton = cancel;
        }
    }

    /// Shows volume events only, never other keys. Must not register raw keyboard input:
    /// Windows stops calling a low-level keyboard hook in a process that does.
    internal sealed class DiagForm : Form
    {
        private readonly TextBox box = new TextBox { Multiline = true, ReadOnly = true, Dock = DockStyle.Fill, ScrollBars = ScrollBars.Vertical, Font = new Font("Consolas", 9) };
        private readonly string path = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "RollerSeek-diag.log");

        public DiagForm()
        {
            Text = "RollerSeek diagnostics";
            AutoScaleMode = AutoScaleMode.None;
            ClientSize = new Size(780, 380);
            Controls.Add(box);
            Dpi.Apply(this);
            box.Text = "Turn the roller, then hold the modifier and turn it. Only volume events are recorded.\r\nLog: " + path + "\r\n";
        }

        public void Log(string m)
        {
            string line = DateTime.Now.ToString("HH:mm:ss.fff") + "  " + m + "\r\n";
            try
            {
                BeginInvoke((Action)(() =>
                {
                    box.AppendText(line);
                    try { File.AppendAllText(path, line); } catch (IOException) { }
                }));
            }
            catch (InvalidOperationException) { } // window closing
        }
    }
}
