using System;
using System.Reflection;
using System.Runtime.CompilerServices;
using System.Runtime.InteropServices;
using System.Threading;

namespace RollerSeek
{
    /// Ordered, lock-free single-producer/single-consumer queue of notches (+1 / -1).
    /// Order is kept (rather than a net sum) so clamping at track edges is exact per notch.
    internal sealed class NotchQueue
    {
        private readonly sbyte[] buf = new sbyte[8192];
        private int head, tail; // the consumer owns head, the producer owns tail
        public readonly AutoResetEvent Signal = new AutoResetEvent(false);

        public bool Push(int dir)
        {
            int t = tail, next = (t + 1) & 8191;
            if (next == Volatile.Read(ref head)) return false;
            buf[t] = (sbyte)dir;
            Volatile.Write(ref tail, next);
            Signal.Set();
            return true;
        }
        public bool TryPop(out int dir)
        {
            int h = head;
            if (h == Volatile.Read(ref tail)) { dir = 0; return false; }
            dir = buf[h];
            Volatile.Write(ref head, (h + 1) & 8191);
            return true;
        }
        public bool Empty { get { return Volatile.Read(ref head) == Volatile.Read(ref tail); } }
    }

    /// Decides what happens to each key event. No allocation, no locks, no I/O.
    internal sealed class RollerFilter
    {
        private readonly NotchQueue queue, volumeQueue, lightQueue;
        private readonly Func<int, bool> isDown;
        private bool swallowedUp, swallowedDown, swallowedMute;
        public const int PrivacyPress = 2; // queued on the light queue beside +1 / -1
        public volatile int ModifierVk = 0xA2;       // Left Ctrl: seek
        public volatile int VolumeModifierVk = 0xA0; // Left Shift: Spotify volume (0 = off)
        /// Told about roller turns (+1 / -1) and presses (0) that go to Windows, so the system level can be shown.
        public volatile NotchQueue SystemQueue;

        public RollerFilter(NotchQueue seekQ, NotchQueue volumeQ, NotchQueue lightQ, Func<int, bool> isDownFn) { queue = seekQ; volumeQueue = volumeQ; lightQueue = lightQ; isDown = isDownFn; }

        /// Roller press: hides typing when both modifiers are held, otherwise it stays mute.
        private bool OnMute(bool keyDown)
        {
            bool was = swallowedMute;
            if (!keyDown) { swallowedMute = false; return was; }
            if (was) return true; // key repeat must not toggle again
            int vm = VolumeModifierVk;
            swallowedMute = vm != 0 && isDown(ModifierVk) && isDown(vm);
            if (swallowedMute) lightQueue.Push(PrivacyPress);
            else { var sq = SystemQueue; if (sq != null) sq.Push(0); }
            return swallowedMute;
        }

        /// Returns true if the event must be swallowed.
        public bool OnKey(int vk, bool keyDown)
        {
            if (vk == Native.VK_VOLUME_MUTE) return OnMute(keyDown);
            if (vk != Native.VK_VOLUME_UP && vk != Native.VK_VOLUME_DOWN) return false;
            bool up = vk == Native.VK_VOLUME_UP;
            if (keyDown)
            {
                int vm = VolumeModifierVk;
                bool seek = isDown(ModifierVk), vol = vm != 0 && isDown(vm);
                NotchQueue to = seek && vol ? lightQueue : seek ? queue : vol ? volumeQueue : null; // both held: lighting
                bool take = to != null;
                if (up) swallowedUp = take; else swallowedDown = take;
                if (take) to.Push(up ? 1 : -1);
                else { var sq = SystemQueue; if (sq != null) sq.Push(up ? 1 : -1); }
                return take;
            }
            // A release is swallowed only if its own press was, so Windows never sees half a key press.
            bool swallow = up ? swallowedUp : swallowedDown;
            if (up) swallowedUp = false; else swallowedDown = false;
            return swallow;
        }
    }

    /// Owns the low-level keyboard hook on a dedicated high-priority thread.
    /// WH_KEYBOARD_LL runs in our own process; no DLL is loaded into any other process.
    internal sealed unsafe class KeyboardHook
    {
        private readonly RollerFilter filter;
        private readonly Native.HookProc proc; // field keeps the delegate alive
        private Thread thread;
        private uint threadId;
        private IntPtr hook;
        public volatile Action<int, bool, bool> Trace; // vk, down, swallowed (diagnostics only)
        public string Error;

        public KeyboardHook(RollerFilter f) { filter = f; proc = Callback; }
        public bool Running { get { return thread != null; } }

        public bool Start()
        {
            if (thread != null) return true;
            Error = null;
            using (var ready = new ManualResetEvent(false))
            {
                thread = new Thread(() => Run(ready)) { IsBackground = true, Priority = ThreadPriority.Highest, Name = "hook" };
                thread.Start();
                ready.WaitOne();
            }
            if (Error == null) return true;
            thread.Join();
            thread = null;
            return false;
        }
        public void Stop()
        {
            if (thread == null) return;
            Native.PostThreadMessageW(threadId, Native.WM_QUIT, IntPtr.Zero, IntPtr.Zero);
            thread.Join(2000);
            thread = null;
        }

        private void Run(ManualResetEvent ready)
        {
            Native.MSG m;
            threadId = Native.GetCurrentThreadId();
            Native.PeekMessageW(out m, IntPtr.Zero, 0, 0, 0); // create the queue before Stop() can post to it

            // Compile everything the callback touches before the first real key arrives.
            const BindingFlags all = BindingFlags.Instance | BindingFlags.NonPublic | BindingFlags.Public | BindingFlags.DeclaredOnly;
            foreach (var t in new[] { typeof(RollerFilter), typeof(NotchQueue) })
                foreach (var mi in t.GetMethods(all)) RuntimeHelpers.PrepareMethod(mi.MethodHandle);
            RuntimeHelpers.PrepareDelegate(proc);
            Marshal.Prelink(typeof(Native).GetMethod("GetAsyncKeyState"));
            Marshal.Prelink(typeof(Native).GetMethod("CallNextHookEx"));

            hook = Install();
            if (hook == IntPtr.Zero) Error = "Keyboard hook failed, error " + Marshal.GetLastWin32Error();
            bool failed = Error != null;
            ready.Set();
            if (failed) return;

            // Windows can silently drop a hook (e.g. after a system stall), so refresh it once a minute.
            Native.SetCoalescableTimer(IntPtr.Zero, IntPtr.Zero, 60000, IntPtr.Zero, 5000);
            while (Native.GetMessageW(out m, IntPtr.Zero, 0, 0) > 0)
            {
                if (m.message != Native.WM_TIMER) continue;
                IntPtr fresh = Install();
                if (fresh == IntPtr.Zero) continue;
                Native.UnhookWindowsHookEx(hook);
                hook = fresh;
            }
            Native.UnhookWindowsHookEx(hook);
            hook = IntPtr.Zero;
        }

        private IntPtr Install()
        {
            return Native.SetWindowsHookExW(Native.WH_KEYBOARD_LL, proc, Native.GetModuleHandleW(null), 0);
        }

        private IntPtr Callback(int code, IntPtr wParam, IntPtr lParam)
        {
            if (code == 0)
            {
                int vk = (int)((Native.KBDLLHOOKSTRUCT*)lParam)->vkCode;
                if (vk >= Native.VK_VOLUME_MUTE && vk <= Native.VK_VOLUME_UP)
                {
                    int msg = (int)wParam;
                    bool down = msg == Native.WM_KEYDOWN || msg == Native.WM_SYSKEYDOWN;
                    bool swallow = filter.OnKey(vk, down);
                    var t = Trace;
                    if (t != null) t(vk, down, swallow);
                    if (swallow) return (IntPtr)1;
                }
            }
            return Native.CallNextHookEx(IntPtr.Zero, code, wParam, lParam);
        }
    }
}
