using System;
using System.Runtime.InteropServices;

namespace RollerSeek
{
    /// Reads the Windows master volume of the default output. Only reads; Windows itself handles the keys.
    internal static class SystemVolume
    {
        internal struct Reading { public int Level; public bool Muted; public string Device; }

        private static readonly PropertyKey FriendlyName = new PropertyKey { Fmtid = new Guid("a45c254e-df1c-4efd-8020-67d146a850e0"), Pid = 14 };

        /// Level is -1 when there is no output device.
        public static Reading Read()
        {
            var r = new Reading { Level = -1, Device = "" };
            var en = (IDeviceEnumerator)new DeviceEnumerator();
            IDevice dev; object o; float f; bool m;
            if (en.GetDefaultAudioEndpoint(0, 1, out dev) < 0 || dev == null) return r; // render, multimedia
            var iid = typeof(IEndpointVolumeFull).GUID;
            if (dev.Activate(ref iid, 23, IntPtr.Zero, out o) < 0) return r;
            var v = (IEndpointVolumeFull)o;
            if (v.GetMasterVolumeLevelScalar(out f) < 0) return r;
            r.Level = (int)Math.Round(f * 100);
            r.Muted = v.GetMute(out m) >= 0 && m;
            r.Device = Short(Name(dev));
            return r;
        }

        /// "Headphones (Pebble V3)" -> "Pebble V3": the part people recognise.
        internal static string Short(string name)
        {
            if (string.IsNullOrEmpty(name)) return "";
            int a = name.IndexOf('('), b = name.LastIndexOf(')');
            return a >= 0 && b > a + 1 ? name.Substring(a + 1, b - a - 1).Trim() : name.Trim();
        }

        private static string Name(IDevice dev)
        {
            IntPtr p;
            if (dev.OpenPropertyStore(0, out p) < 0 || p == IntPtr.Zero) return "";
            try
            {
                var store = (IPropertyStore)Marshal.GetObjectForIUnknown(p);
                var key = FriendlyName;
                var pv = new PropVariant();
                if (store.GetValue(ref key, out pv) < 0) return "";
                try { return pv.Vt == 31 ? Marshal.PtrToStringUni(pv.P) ?? "" : ""; } // VT_LPWSTR
                finally { PropVariantClear(ref pv); }
            }
            finally { Marshal.Release(p); }
        }

        [DllImport("ole32.dll")] private static extern int PropVariantClear(ref PropVariant pv);
    }

    [StructLayout(LayoutKind.Sequential)]
    internal struct PropertyKey { public Guid Fmtid; public int Pid; }

    [StructLayout(LayoutKind.Sequential)]
    internal struct PropVariant { public ushort Vt, R1, R2, R3; public IntPtr P, P2; }

    [ComImport, Guid("886d8eeb-8cf2-4446-8d02-cdba1dbdcf99"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
    internal interface IPropertyStore
    {
        [PreserveSig] int GetCount(out int n);
        [PreserveSig] int GetAt(int i, out PropertyKey k);
        [PreserveSig] int GetValue(ref PropertyKey k, out PropVariant v);
    }

    /// IAudioEndpointVolume with its full method order up to GetMute.
    [ComImport, Guid("5CDF2C82-841E-4546-9722-0CF74078229A"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
    internal interface IEndpointVolumeFull
    {
        [PreserveSig] int RegisterControlChangeNotify(IntPtr n);
        [PreserveSig] int UnregisterControlChangeNotify(IntPtr n);
        [PreserveSig] int GetChannelCount(out int n);
        [PreserveSig] int SetMasterVolumeLevel(float db, ref Guid ctx);
        [PreserveSig] int SetMasterVolumeLevelScalar(float v, ref Guid ctx);
        [PreserveSig] int GetMasterVolumeLevel(out float db);
        [PreserveSig] int GetMasterVolumeLevelScalar(out float v);
        [PreserveSig] int SetChannelVolumeLevel(int ch, float db, ref Guid ctx);
        [PreserveSig] int SetChannelVolumeLevelScalar(int ch, float v, ref Guid ctx);
        [PreserveSig] int GetChannelVolumeLevel(int ch, out float db);
        [PreserveSig] int GetChannelVolumeLevelScalar(int ch, out float v);
        [PreserveSig] int SetMute([MarshalAs(UnmanagedType.Bool)] bool m, ref Guid ctx);
        [PreserveSig] int GetMute([MarshalAs(UnmanagedType.Bool)] out bool m);
    }
}
