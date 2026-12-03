using System;
using System.Globalization;
using System.IO;
using Microsoft.Win32;

namespace RollerSeek
{
    internal sealed class Settings
    {
        public static readonly string[] ModNames = { "Left Ctrl", "Right Ctrl", "Left Shift", "Right Shift", "Left Alt", "Right Alt" };
        public static readonly int[] ModVks = { 0xA2, 0xA3, 0xA0, 0xA1, 0xA4, 0xA5 };
        public int Modifier;             // index into ModNames
        public double Seconds = 5;
        public int VolumeModifier = 2;   // index into ModNames, -1 = off
        public int VolumeStep = 2;       // percent per notch
        public bool Popup = true;
        public bool SystemPopup = true;  // popup for the plain roller (Windows volume)
        public string PopupScreen = "";  // Screen.DeviceName, "" = screen with the mouse
        public bool Enabled = true;

        public static readonly string Dir = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.ApplicationData), "RollerSeek");
        private static readonly string FilePath = Path.Combine(Dir, "settings.ini");
        private const string RunKey = @"Software\Microsoft\Windows\CurrentVersion\Run";

        public static Settings Load() { return Load(FilePath); }
        public static Settings Load(string path)
        {
            var s = new Settings();
            try
            {
                foreach (string line in File.ReadAllLines(path))
                {
                    int i = line.IndexOf('=');
                    if (i < 0) continue;
                    string k = line.Substring(0, i).Trim(), v = line.Substring(i + 1).Trim();
                    double d;
                    int n;
                    if (k == "modifier") { int m = Array.IndexOf(ModNames, v); if (m >= 0) s.Modifier = m; }
                    else if (k == "seconds" && double.TryParse(v, NumberStyles.Float, CultureInfo.InvariantCulture, out d) && d >= 0.5 && d <= 300) s.Seconds = d;
                    else if (k == "volumemodifier") { int m = Array.IndexOf(ModNames, v); if (m >= 0 || v == "Off") s.VolumeModifier = m; }
                    else if (k == "volumestep" && int.TryParse(v, NumberStyles.None, CultureInfo.InvariantCulture, out n) && n >= 1 && n <= 25) s.VolumeStep = n;
                    else if (k == "popup") s.Popup = v != "0";
                    else if (k == "systempopup") s.SystemPopup = v != "0";
                    else if (k == "popupscreen") s.PopupScreen = v;
                    else if (k == "enabled") s.Enabled = v != "0";
                }
            }
            catch (IOException) { }
            catch (UnauthorizedAccessException) { }
            return s;
        }
        public void Save() { Directory.CreateDirectory(Dir); Save(FilePath); }
        public void Save(string path)
        {
            File.WriteAllText(path, "modifier=" + ModNames[Modifier] + "\r\nseconds=" +
                Seconds.ToString(CultureInfo.InvariantCulture) + "\r\nvolumemodifier=" +
                (VolumeModifier < 0 ? "Off" : ModNames[VolumeModifier]) + "\r\nvolumestep=" +
                VolumeStep.ToString(CultureInfo.InvariantCulture) + "\r\npopup=" + (Popup ? "1" : "0") +
                "\r\nsystempopup=" + (SystemPopup ? "1" : "0") + "\r\npopupscreen=" + PopupScreen + "\r\nenabled=" + (Enabled ? "1" : "0") + "\r\n");
        }

        public static bool AutoStart
        {
            get { using (var k = Registry.CurrentUser.OpenSubKey(RunKey)) return k != null && k.GetValue("RollerSeek") != null; }
            set
            {
                using (var k = Registry.CurrentUser.CreateSubKey(RunKey))
                    if (value) k.SetValue("RollerSeek", "\"" + System.Windows.Forms.Application.ExecutablePath + "\"");
                    else k.DeleteValue("RollerSeek", false);
            }
        }
    }
}
