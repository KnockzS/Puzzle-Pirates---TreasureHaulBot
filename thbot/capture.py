"""Read-only screen capture of the game window's client area (mss), and window discovery."""
from __future__ import annotations

import numpy as np

from . import winapi

TITLE_PREFIX = "Puzzle Pirates"


def list_game_windows():
    return winapi.list_windows(TITLE_PREFIX)


class Grabber:
    def __init__(self):
        import mss
        self._mss = mss.mss()

    def grab_client(self, hwnd: int):
        """Return (RGB float32 client image, WindowInfo) or (None, info/None)."""
        info = winapi.window_info(hwnd)
        if info is None or info.minimized or info.client_w <= 0 or info.client_h <= 0:
            return None, info
        shot = self._mss.grab({"left": info.client_x, "top": info.client_y,
                               "width": info.client_w, "height": info.client_h})
        a = np.frombuffer(shot.bgra, np.uint8).reshape(shot.height, shot.width, 4)
        return a[..., [2, 1, 0]].astype(np.float32), info

    def close(self):
        try:
            self._mss.close()
        except Exception:
            pass
