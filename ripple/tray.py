"""Small Windows tray icon (no extra packages). Menu choices are put on a queue."""
import ctypes
import threading
from ctypes import wintypes as W

LRESULT = ctypes.c_ssize_t
WNDPROC = ctypes.WINFUNCTYPE(LRESULT, W.HWND, W.UINT, W.WPARAM, W.LPARAM)
CALLBACK = 0x8001


class WNDCLASS(ctypes.Structure):
    _fields_ = [("style", W.UINT), ("proc", WNDPROC), ("a", ctypes.c_int), ("b", ctypes.c_int),
                ("inst", W.HINSTANCE), ("icon", W.HANDLE), ("cursor", W.HANDLE),
                ("bg", W.HANDLE), ("menu", W.LPCWSTR), ("name", W.LPCWSTR)]


class NOTIFYICONDATA(ctypes.Structure):
    _fields_ = [("cbSize", W.DWORD), ("hWnd", W.HWND), ("uID", W.UINT), ("uFlags", W.UINT),
                ("uCallbackMessage", W.UINT), ("hIcon", W.HANDLE), ("szTip", W.WCHAR * 128),
                ("dwState", W.DWORD), ("dwStateMask", W.DWORD), ("szInfo", W.WCHAR * 256),
                ("uVersion", W.UINT), ("szInfoTitle", W.WCHAR * 64), ("dwInfoFlags", W.DWORD),
                ("guidItem", ctypes.c_byte * 16), ("hBalloonIcon", W.HANDLE)]


class Tray(threading.Thread):
    def __init__(self, items, queue, checked):
        """items: [(id, text)] or None for a separator; checked() -> id of the ticked item."""
        super().__init__(daemon=True)
        self.items, self.queue, self.checked = items, queue, checked
        self.hwnd = None
        self.added = False

    def run(self):
        u, sh = ctypes.WinDLL("user32"), ctypes.WinDLL("shell32")
        u.DefWindowProcW.argtypes = [W.HWND, W.UINT, W.WPARAM, W.LPARAM]
        u.DefWindowProcW.restype = LRESULT
        u.CreateWindowExW.argtypes = [W.DWORD, W.LPCWSTR, W.LPCWSTR, W.DWORD] + [ctypes.c_int] * 4 + \
            [W.HWND, W.HANDLE, W.HINSTANCE, ctypes.c_void_p]
        u.CreateWindowExW.restype = W.HWND
        u.CreatePopupMenu.restype = W.HANDLE
        u.AppendMenuW.argtypes = [W.HANDLE, W.UINT, ctypes.c_size_t, W.LPCWSTR]
        u.TrackPopupMenu.argtypes = [W.HANDLE, W.UINT] + [ctypes.c_int] * 3 + [W.HWND, ctypes.c_void_p]
        u.DestroyMenu.argtypes = [W.HANDLE]
        u.LoadIconW.argtypes = [W.HINSTANCE, ctypes.c_void_p]
        u.LoadIconW.restype = W.HANDLE
        u.SetForegroundWindow.argtypes = [W.HWND]
        u.DestroyWindow.argtypes = [W.HWND]
        u.PostMessageW.argtypes = [W.HWND, W.UINT, W.WPARAM, W.LPARAM]
        sh.Shell_NotifyIconW.argtypes = [W.DWORD, ctypes.POINTER(NOTIFYICONDATA)]
        taskbar_created = u.RegisterWindowMessageW("TaskbarCreated")
        nid = NOTIFYICONDATA()

        def add():
            nid.cbSize = ctypes.sizeof(nid)
            nid.hWnd, nid.uID, nid.uFlags, nid.uCallbackMessage = self.hwnd, 1, 7, CALLBACK
            nid.hIcon = u.LoadIconW(None, 32512)
            nid.szTip = "Razer Ripple"
            self.added = bool(sh.Shell_NotifyIconW(0, ctypes.byref(nid)))

        def menu():
            h = u.CreatePopupMenu()
            for i, item in enumerate(self.items, 1):
                if item is None:
                    u.AppendMenuW(h, 0x800, 0, None)
                else:
                    u.AppendMenuW(h, 8 if item[0] == self.checked() else 0, i, item[1])
            p = W.POINT()
            u.GetCursorPos(ctypes.byref(p))
            u.SetForegroundWindow(self.hwnd)
            n = u.TrackPopupMenu(h, 0x100, p.x, p.y, 0, self.hwnd, None)
            u.DestroyMenu(h)
            if n:
                self.queue.put(self.items[n - 1][0])

        def proc(hwnd, msg, wp, lp):
            if msg == CALLBACK:
                if lp & 0xFFFF == 0x205:
                    menu()
                elif lp & 0xFFFF == 0x203:
                    self.queue.put("show")
                return 0
            if msg == taskbar_created:
                add()
            elif msg == 0x10:                     # WM_CLOSE
                sh.Shell_NotifyIconW(2, ctypes.byref(nid))
                u.DestroyWindow(hwnd)
                return 0
            elif msg == 2:
                u.PostQuitMessage(0)
            return u.DefWindowProcW(hwnd, msg, wp, lp)

        self._proc = WNDPROC(proc)
        wc = WNDCLASS()
        wc.proc, wc.name = self._proc, "RazerRippleTray"
        u.RegisterClassW(ctypes.byref(wc))
        self.hwnd = u.CreateWindowExW(0, wc.name, "RazerRippleTray", 0, 0, 0, 0, 0, None, None, None, None)
        add()
        msg = W.MSG()
        while u.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
            u.TranslateMessage(ctypes.byref(msg))
            u.DispatchMessageW(ctypes.byref(msg))

    def close(self):
        if self.hwnd:
            u = ctypes.WinDLL("user32")
            u.PostMessageW.argtypes = [W.HWND, W.UINT, W.WPARAM, W.LPARAM]
            u.PostMessageW(self.hwnd, 0x10, 0, 0)
            self.join(2)
