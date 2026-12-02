"""Copy the monitor the mouse pointer is on to the clipboard. Nothing is saved to disk."""
import ctypes
import threading
import time
from ctypes import wintypes as W

P = ctypes.c_void_p
_I = ctypes.c_int
_busy = threading.Lock()
CF_DIB = 8
SRCCOPY_LAYERED = 0x00CC0020 | 0x40000000      # include see-through windows


class BITMAPINFOHEADER(ctypes.Structure):
    _fields_ = [("size", W.DWORD), ("width", W.LONG), ("height", W.LONG), ("planes", W.WORD),
                ("bits", W.WORD), ("compression", W.DWORD), ("image_size", W.DWORD),
                ("xppm", W.LONG), ("yppm", W.LONG), ("used", W.DWORD), ("important", W.DWORD)]


class MONITORINFO(ctypes.Structure):
    _fields_ = [("size", W.DWORD), ("monitor", W.RECT), ("work", W.RECT), ("flags", W.DWORD)]


def _lib(name, **functions):
    lib = ctypes.WinDLL(name, use_last_error=True)
    for fn, (res, *args) in functions.items():
        f = getattr(lib, fn)
        f.restype, f.argtypes = res, args
    return lib


u = _lib("user32", SetThreadDpiAwarenessContext=(P, P), GetCursorPos=(W.BOOL, P),
         MonitorFromPoint=(P, W.POINT, W.DWORD), GetMonitorInfoW=(W.BOOL, P, P),
         GetDC=(P, P), ReleaseDC=(_I, P, P), OpenClipboard=(W.BOOL, P), EmptyClipboard=(W.BOOL,),
         SetClipboardData=(P, W.UINT, P), CloseClipboard=(W.BOOL,), DestroyWindow=(W.BOOL, P),
         CreateWindowExW=(P, W.DWORD, W.LPCWSTR, W.LPCWSTR, W.DWORD, _I, _I, _I, _I, P, P, P, P))
g = _lib("gdi32", CreateCompatibleDC=(P, P), CreateCompatibleBitmap=(P, P, _I, _I),
         SelectObject=(P, P, P), DeleteObject=(W.BOOL, P), DeleteDC=(W.BOOL, P),
         BitBlt=(W.BOOL, P, _I, _I, _I, _I, P, _I, _I, W.DWORD),
         GetDIBits=(_I, P, P, W.UINT, W.UINT, P, P, W.UINT))
k = _lib("kernel32", GlobalAlloc=(P, W.UINT, ctypes.c_size_t), GlobalLock=(P, P),
         GlobalUnlock=(W.BOOL, P), GlobalFree=(P, P))


def _grab():
    """Global memory holding the picture as a 24-bit DIB (no alpha, so never see-through)."""
    pt, mi = W.POINT(), MONITORINFO(size=ctypes.sizeof(MONITORINFO))
    u.GetCursorPos(ctypes.byref(pt))
    if not u.GetMonitorInfoW(u.MonitorFromPoint(pt, 2), ctypes.byref(mi)):
        raise OSError("no monitor")
    r = mi.monitor
    w, h = r.right - r.left, r.bottom - r.top
    screen = u.GetDC(None)
    mem = bmp = old = None
    try:
        mem = g.CreateCompatibleDC(screen)
        bmp = g.CreateCompatibleBitmap(screen, w, h)
        old = g.SelectObject(mem, bmp)
        if not g.BitBlt(mem, 0, 0, w, h, screen, r.left, r.top, SRCCOPY_LAYERED):
            raise OSError("screen could not be read")
        g.SelectObject(mem, old)               # GetDIBits needs it deselected
        old = None
        size = (w * 3 + 3) // 4 * 4 * h
        head = BITMAPINFOHEADER(40, w, h, 1, 24, 0, size, 0, 0, 0, 0)
        hmem = k.GlobalAlloc(2, 40 + size)
        if not hmem:
            raise MemoryError
        p = k.GlobalLock(hmem)
        ctypes.memmove(p, ctypes.byref(head), 40)
        lines = g.GetDIBits(screen, bmp, 0, h, p + 40, p, 0)
        k.GlobalUnlock(hmem)
        if lines != h:
            k.GlobalFree(hmem)
            raise OSError("picture could not be copied")
        return hmem
    finally:
        if old:
            g.SelectObject(mem, old)
        if bmp:
            g.DeleteObject(bmp)
        if mem:
            g.DeleteDC(mem)
        u.ReleaseDC(None, screen)


def _to_clipboard(hmem):
    owner = u.CreateWindowExW(0, "STATIC", None, 0, 0, 0, 0, 0, P(-3), None, None, None)
    try:
        for _ in range(20):                    # another app may hold it for a moment
            if u.OpenClipboard(owner):
                break
            time.sleep(0.02)
        else:
            raise OSError("clipboard is busy")
        try:
            u.EmptyClipboard()
            if not u.SetClipboardData(CF_DIB, hmem):
                raise OSError("clipboard refused the picture")
        finally:
            u.CloseClipboard()
    except OSError:
        k.GlobalFree(hmem)
        raise
    finally:
        u.DestroyWindow(owner)


def copy_screen():
    u.SetThreadDpiAwarenessContext(P(-4))      # real pixels, whatever the display scaling
    _to_clipboard(_grab())


def copy_screen_async(done):
    """done(ok) is called from the worker thread. A press during a copy is ignored."""
    def work():
        ok = False
        try:
            copy_screen()
            ok = True
        except (OSError, MemoryError):
            pass
        finally:
            _busy.release()
        done(ok)

    if _busy.acquire(blocking=False):
        threading.Thread(target=work, daemon=True).start()
