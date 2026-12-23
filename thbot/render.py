"""Synthetic panel renderer from the real sprites (tests and the simulated game; a model, not evidence)."""
from __future__ import annotations

import numpy as np

from .engine import CHEST, EMPTY, UNKNOWN, Board
from .sprites import CELL, ArtSet, composite


def render(board: Board, art: ArtSet, cursor_top=None, noise: float = 0.0, rng=None,
           frames=None, chest_set: int = 0) -> np.ndarray:
    """Return a 600x450x3 float32 RGB panel. frames: optional {cell: frame index} for pieces."""
    img = art.bg.copy()
    ox, oy = art.origin
    g = board.g
    for i, v in enumerate(g):
        if v in (EMPTY, CHEST, UNKNOWN):
            continue
        r, c = divmod(i, 8)
        fr = art.pieces[v]
        spr = fr[(frames or {}).get(i, 0) % len(fr)]
        y, x = oy + r * CELL, ox + c * CELL
        img[y:y + CELL, x:x + CELL] = composite(spr, img[y:y + CELL, x:x + CELL])
    strip = art.chests[min(chest_set, len(art.chests) - 1)]
    for ch in board.chests:
        spr = strip[ch.kind % strip.shape[0]]
        y, x = oy + ch.r * CELL, ox + ch.c * CELL
        img[y:y + 2 * CELL, x:x + 2 * CELL] = composite(spr, img[y:y + 2 * CELL, x:x + 2 * CELL])
    if cursor_top is not None:
        r, c = divmod(cursor_top, 8)
        cur = art.cursor
        h, w = cur.shape[:2]
        y = oy + r * CELL + CELL - h // 2
        x = ox + c * CELL + CELL // 2 - w // 2
        y0, x0 = max(y, 0), max(x, 0)
        sub = cur[y0 - y:, x0 - x:]
        hh = min(sub.shape[0], img.shape[0] - y0)
        ww = min(sub.shape[1], img.shape[1] - x0)
        img[y0:y0 + hh, x0:x0 + ww] = composite(sub[:hh, :ww], img[y0:y0 + hh, x0:x0 + ww])
    if noise:
        rng = rng or np.random.default_rng(0)
        img = img + rng.normal(0, noise, img.shape).astype(np.float32)
    return np.clip(img, 0, 255).astype(np.float32)


def in_client(panel: np.ndarray, client_w: int = 800, client_h: int = 600, fill=(40, 40, 40)) -> np.ndarray:
    """Place a panel at the client origin of an otherwise plain client image."""
    out = np.empty((client_h, client_w, 3), np.float32)
    out[:] = fill
    out[:panel.shape[0], :panel.shape[1]] = panel
    return out
