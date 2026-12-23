"""The ONLY module that may send input (a test enforces it). Left clicks on one named window.

Before the button-down:
  * the stop flag is clear and the clicker is armed;
  * the window exists, keeps its title, is the foreground window and is not in a menu/move loop;
  * no modifier key is held (the operator's hotkeys);
  * the point is inside the client area as it is now;
  * the window under the point is the game window.
Operator mouse use is a short yield, not a pause (no stop or re-START because the mouse
moved; play continues by itself): if the pointer moved by hand since our last placement, nothing is
sent (NotReady) until it has been still for `hand_quiet_s`; then the bot takes the pointer back by itself.
A button is never left down.
"""
from __future__ import annotations

import ctypes
import time
from ctypes import wintypes


class InputRefused(RuntimeError):
    pass


class NotReady(InputRefused):
    """Temporary: the game is not in front, in a menu, a modifier is held or a window covers the point.
    Nothing was sent; the runtime waits and decides again."""


user32 = ctypes.WinDLL("user32", use_last_error=True)
user32.WindowFromPoint.argtypes = [wintypes.POINT]
user32.WindowFromPoint.restype = wintypes.HWND
user32.GetAncestor.argtypes = [wintypes.HWND, wintypes.UINT]
user32.GetAncestor.restype = wintypes.HWND
INPUT_MOUSE, MOUSEEVENTF_LEFTDOWN, MOUSEEVENTF_LEFTUP = 0, 0x0002, 0x0004
VK_SHIFT, VK_CONTROL, VK_MENU, VK_LWIN, VK_RWIN = 0x10, 0x11, 0x12, 0x5B, 0x5C
GA_ROOT = 2


class MOUSEINPUT(ctypes.Structure):
    _fields_ = [("dx", wintypes.LONG), ("dy", wintypes.LONG), ("mouseData", wintypes.DWORD),
                ("dwFlags", wintypes.DWORD), ("time", wintypes.DWORD), ("dwExtraInfo", ctypes.c_void_p)]


class _KI(ctypes.Structure):
    _fields_ = [("wVk", wintypes.WORD), ("wScan", wintypes.WORD), ("dwFlags", wintypes.DWORD),
                ("time", wintypes.DWORD), ("dwExtraInfo", ctypes.c_void_p)]


class _U(ctypes.Union):
    _fields_ = [("mi", MOUSEINPUT), ("ki", _KI)]


class INPUT(ctypes.Structure):
    _fields_ = [("type", wintypes.DWORD), ("u", _U)]


def _button(down: bool) -> None:
    inp = INPUT(type=INPUT_MOUSE)
    inp.u.mi = MOUSEINPUT(0, 0, 0, MOUSEEVENTF_LEFTDOWN if down else MOUSEEVENTF_LEFTUP, 0, None)
    if user32.SendInput(1, ctypes.byref(inp), ctypes.sizeof(INPUT)) != 1:
        raise InputRefused("SendInput failed")


def cursor_pos() -> tuple:
    pt = wintypes.POINT()
    user32.GetCursorPos(ctypes.byref(pt))
    return pt.x, pt.y


def _client_rect(hwnd) -> tuple:
    rc = wintypes.RECT()
    user32.GetClientRect(hwnd, ctypes.byref(rc))
    pt = wintypes.POINT(0, 0)
    user32.ClientToScreen(hwnd, ctypes.byref(pt))
    return pt.x, pt.y, rc.right - rc.left, rc.bottom - rc.top


def _title(hwnd) -> str:
    n = user32.GetWindowTextLengthW(hwnd)
    buf = ctypes.create_unicode_buffer(n + 1)
    user32.GetWindowTextW(hwnd, buf, n + 1)
    return buf.value


def _modifier_held() -> bool:
    return any(user32.GetAsyncKeyState(vk) & 0x8000 for vk in (VK_SHIFT, VK_CONTROL, VK_MENU, VK_LWIN, VK_RWIN))


class _GTI(ctypes.Structure):
    _fields_ = [("cbSize", wintypes.DWORD), ("flags", wintypes.DWORD), ("hwndActive", wintypes.HWND),
                ("hwndFocus", wintypes.HWND), ("hwndCapture", wintypes.HWND), ("hwndMenuOwner", wintypes.HWND),
                ("hwndMoveSize", wintypes.HWND), ("hwndCaret", wintypes.HWND), ("rcCaret", wintypes.RECT)]


def _modal(hwnd) -> bool:
    tid = user32.GetWindowThreadProcessId(hwnd, None)
    info = _GTI()
    info.cbSize = ctypes.sizeof(_GTI)
    if not tid or not user32.GetGUIThreadInfo(tid, ctypes.byref(info)):
        return False
    return bool(info.flags & (0x2 | 0x4 | 0x8 | 0x10))


class Clicker:
    sends_input = True

    def __init__(self, hwnd: int, title: str, armed: bool = False, stop_requested=None,
                 press_s: float = 0.025, settle_s: float = 0.012, hand_quiet_s: float = 0.35):
        if not armed:
            raise PermissionError("Clicker must be armed explicitly (START)")
        self.hwnd, self.title = hwnd, title
        self.stop_requested = stop_requested or (lambda: False)
        self.press_s, self.settle_s = press_s, settle_s
        self.hand_quiet_s = hand_quiet_s
        self.placed = None          # screen point where we last put the pointer
        self._hand = None           # (pointer position, time) while the operator is using the mouse
        self.sent = 0
        self.yields = 0

    def _yield_to_hand(self) -> None:
        """NotReady while the operator moves the mouse; adopt the pointer once it has been still."""
        if self.placed is None:
            return
        now = time.perf_counter()
        pos = cursor_pos()
        if self._hand is None:
            if pos == self.placed:
                return
            self._hand = (pos, now)
            self.yields += 1
            raise NotReady("the mouse is in use")
        if pos != self._hand[0]:
            self._hand = (pos, now)
            raise NotReady("the mouse is in use")
        if now - self._hand[1] < self.hand_quiet_s:
            raise NotReady("the mouse is in use")
        self._hand = None
        self.placed = None          # still long enough: take the pointer back

    def _check(self, x: int, y: int) -> tuple:
        if self.stop_requested():
            raise InputRefused("stop requested")
        if not user32.IsWindow(self.hwnd) or _title(self.hwnd) != self.title:
            raise InputRefused("the game window is gone or changed")
        if user32.GetForegroundWindow() != self.hwnd:
            raise NotReady("the game window is not in front")
        if _modal(self.hwnd):
            raise NotReady("the game window is in a menu or being moved")
        if _modifier_held():
            raise NotReady("a modifier key is held")
        left, top, w, h = _client_rect(self.hwnd)
        if not (0 <= x < w and 0 <= y < h):
            raise NotReady(f"point ({x},{y}) outside the client area {w}x{h}")
        return left + x, top + y

    def hover(self, x: int, y: int) -> None:
        """Put the pointer on client point (x, y) (moves the in-game target, sends no click)."""
        sx, sy = self._check(int(x), int(y))
        self._yield_to_hand()
        user32.SetCursorPos(sx, sy)
        self.placed = (sx, sy)

    def click(self, x: int, y: int) -> None:
        sx, sy = self._check(int(x), int(y))
        self._yield_to_hand()
        if cursor_pos() != (sx, sy):
            user32.SetCursorPos(sx, sy)
            self.placed = (sx, sy)
            time.sleep(self.settle_s)
        # last-moment checks
        self._check(int(x), int(y))
        if cursor_pos() != (sx, sy):
            raise NotReady("the mouse is in use")
        top = user32.GetAncestor(user32.WindowFromPoint(wintypes.POINT(sx, sy)), GA_ROOT)
        if top != self.hwnd:
            raise NotReady("another window covers the board")
        down = False
        try:
            down = True
            _button(True)
            time.sleep(self.press_s)
        finally:
            if down:
                _button(False)
        self.placed = (sx, sy)
        self.sent += 1

    def release(self) -> None:
        """Nothing is ever held between calls; kept for the runtime's finally blocks."""


class DryClicker:
    """Same interface, sends nothing (offline runs and dry runs)."""
    sends_input = False

    def __init__(self, *a, **k):
        self.log = []
        self.sent = 0

    def hover(self, x, y):
        self.log.append(("hover", int(x), int(y)))

    def click(self, x, y):
        self.log.append(("click", int(x), int(y)))
        self.sent += 1

    def release(self):
        pass
