"""Minimal read-only Win32 helpers (ctypes): window discovery, geometry, DPI, hotkeys, clipboard text.

Nothing here sends input or messages to other processes' windows.
"""
from __future__ import annotations

import ctypes
import ctypes.wintypes as w
from dataclasses import asdict, dataclass

user32 = ctypes.WinDLL("user32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
try:
    shcore = ctypes.WinDLL("shcore")
except OSError:  # pragma: no cover
    shcore = None

# Per-monitor-v2 awareness so window rects are physical pixels, matching the screen grab.
try:
    user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
except (AttributeError, OSError):  # pragma: no cover
    pass

user32.GetWindowDpiAwarenessContext.restype = ctypes.c_void_p
user32.GetAwarenessFromDpiAwarenessContext.argtypes = [ctypes.c_void_p]
user32.MonitorFromWindow.restype = ctypes.c_void_p
user32.MonitorFromWindow.argtypes = [w.HWND, w.DWORD]
user32.GetClipboardData.restype = ctypes.c_void_p
user32.GetClipboardSequenceNumber.restype = w.DWORD
kernel32.GlobalLock.restype = ctypes.c_void_p
kernel32.GlobalLock.argtypes = [ctypes.c_void_p]
kernel32.GlobalUnlock.argtypes = [ctypes.c_void_p]

WM_HOTKEY = 0x0312
WM_QUIT = 0x0012
PM_REMOVE = 0x0001
QS_ALLINPUT = 0x04FF
MOD = {"alt": 0x1, "ctrl": 0x2, "shift": 0x4, "win": 0x8}
MOD_NOREPEAT = 0x4000


@dataclass
class WindowInfo:
    hwnd: int
    title: str
    class_name: str
    pid: int
    client_x: int  # client area origin, screen physical pixels
    client_y: int
    client_w: int
    client_h: int
    window_dpi: int  # GetDpiForWindow (96 for DPI-unaware windows)
    monitor_dpi: int  # effective DPI of the monitor holding the window
    awareness: int  # target window: 0 unaware, 1 system, 2 per-monitor, -1 unknown
    minimized: bool
    foreground: bool

    def to_dict(self):
        d = asdict(self)
        d["monitor_scale"] = round(self.monitor_dpi / 96, 3)
        return d


def _text(hwnd, getter_len, getter):
    n = getter_len(hwnd) if getter_len else 256
    buf = ctypes.create_unicode_buffer(n + 1)
    getter(hwnd, buf, n + 1)
    return buf.value


def window_info(hwnd: int) -> WindowInfo | None:
    if not user32.IsWindow(hwnd):
        return None
    r = w.RECT()
    user32.GetClientRect(hwnd, ctypes.byref(r))
    pt = w.POINT(0, 0)
    user32.ClientToScreen(hwnd, ctypes.byref(pt))
    pid = w.DWORD()
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    mdpi = 96
    if shcore is not None:
        mon = user32.MonitorFromWindow(hwnd, 2)  # MONITOR_DEFAULTTONEAREST
        x, y = ctypes.c_uint(), ctypes.c_uint()
        if shcore.GetDpiForMonitor(ctypes.c_void_p(mon), 0, ctypes.byref(x), ctypes.byref(y)) == 0:
            mdpi = x.value
    try:
        aw = user32.GetAwarenessFromDpiAwarenessContext(user32.GetWindowDpiAwarenessContext(hwnd))
    except (AttributeError, OSError):  # pragma: no cover
        aw = -1
    return WindowInfo(
        hwnd=int(hwnd),
        title=_text(hwnd, user32.GetWindowTextLengthW, user32.GetWindowTextW),
        class_name=_text(hwnd, None, user32.GetClassNameW),
        pid=pid.value,
        client_x=pt.x, client_y=pt.y, client_w=r.right - r.left, client_h=r.bottom - r.top,
        window_dpi=user32.GetDpiForWindow(hwnd), monitor_dpi=mdpi, awareness=aw,
        minimized=bool(user32.IsIconic(hwnd)),
        foreground=user32.GetForegroundWindow() == hwnd,
    )


def list_windows(title_prefix: str) -> list[WindowInfo]:
    """Visible top-level windows whose title starts with title_prefix."""
    found = []

    @ctypes.WINFUNCTYPE(w.BOOL, w.HWND, w.LPARAM)
    def cb(hwnd, _):
        if user32.IsWindowVisible(hwnd):
            title = _text(hwnd, user32.GetWindowTextLengthW, user32.GetWindowTextW)
            if title.startswith(title_prefix):
                info = window_info(hwnd)
                if info:
                    found.append(info)
        return True

    user32.EnumWindows(cb, 0)
    return sorted(found, key=lambda i: i.hwnd)


def parse_hotkey(spec: str) -> tuple[int, int]:
    """'ctrl+alt+s' -> (modifiers, virtual key). Supports letters, digits, F1-F11."""
    parts = [p.strip().lower() for p in spec.split("+") if p.strip()]
    if not parts:
        raise ValueError("empty hotkey")
    mods = 0
    for p in parts[:-1]:
        if p not in MOD:
            raise ValueError(f"unknown modifier {p!r} in {spec!r}")
        mods |= MOD[p]
    key = parts[-1]
    if len(key) == 1 and key.isalnum():
        vk = ord(key.upper())
    elif key.startswith("f") and key[1:].isdigit() and 1 <= int(key[1:]) <= 11:  # F12 is reserved by Windows
        vk = 0x70 + int(key[1:]) - 1
    else:
        raise ValueError(f"unsupported key {key!r} in {spec!r}")
    if mods == 0:
        raise ValueError(f"hotkey {spec!r} needs a modifier so it never collides with game keys")
    return mods, vk


def register_hotkey(hid: int, spec: str) -> bool:
    mods, vk = parse_hotkey(spec)
    return bool(user32.RegisterHotKey(None, hid, mods | MOD_NOREPEAT, vk))


def unregister_hotkey(hid: int) -> None:
    user32.UnregisterHotKey(None, hid)


def wait_messages(timeout_ms: int) -> list[tuple[int, int]]:
    """Wait up to timeout_ms for thread messages; return [(msg, wparam)] (hotkey ids arrive as WM_HOTKEY)."""
    user32.MsgWaitForMultipleObjects(0, None, False, max(0, int(timeout_ms)), QS_ALLINPUT)
    msg = w.MSG()
    out = []
    while user32.PeekMessageW(ctypes.byref(msg), None, 0, 0, PM_REMOVE):
        out.append((msg.message, int(msg.wParam)))
    return out


def current_thread_id() -> int:
    return kernel32.GetCurrentThreadId()


def clipboard_sequence() -> int:
    """Windows increments this on every clipboard write, even when the new text is identical."""
    return int(user32.GetClipboardSequenceNumber())


def read_clipboard_text() -> str | None:
    if not user32.OpenClipboard(None):
        return None
    try:
        h = user32.GetClipboardData(13)  # CF_UNICODETEXT
        if not h:
            return None
        p = kernel32.GlobalLock(h)
        if not p:
            return None
        try:
            return ctypes.wstring_at(p)
        finally:
            kernel32.GlobalUnlock(h)
    finally:
        user32.CloseClipboard()


class _PMC(ctypes.Structure):
    _fields_ = [("cb", w.DWORD), ("PageFaultCount", w.DWORD)] + [
        (n, ctypes.c_size_t) for n in ("PeakWorkingSetSize", "WorkingSetSize", "QuotaPeakPagedPoolUsage",
                                       "QuotaPagedPoolUsage", "QuotaPeakNonPagedPoolUsage",
                                       "QuotaNonPagedPoolUsage", "PagefileUsage", "PeakPagefileUsage")]


def peak_working_set_mb() -> float:
    pmc = _PMC()
    pmc.cb = ctypes.sizeof(pmc)
    k = ctypes.WinDLL("psapi")
    k.GetProcessMemoryInfo(ctypes.c_void_p(kernel32.GetCurrentProcess()), ctypes.byref(pmc), pmc.cb)
    return round(pmc.PeakWorkingSetSize / 2 ** 20, 1)


def memory_mb() -> tuple[float, float]:
    """(current, peak) working set of this process in MB."""
    pmc = _PMC()
    pmc.cb = ctypes.sizeof(pmc)
    k = ctypes.WinDLL("psapi")
    k.GetProcessMemoryInfo(ctypes.c_void_p(kernel32.GetCurrentProcess()), ctypes.byref(pmc), pmc.cb)
    return round(pmc.WorkingSetSize / 2 ** 20, 1), round(pmc.PeakWorkingSetSize / 2 ** 20, 1)


def beep(freq: int, ms: int = 60) -> None:
    try:
        kernel32.Beep(freq, ms)
    except OSError:  # pragma: no cover
        pass
