"""Board recognition: locate the puzzle panel, detect the art variant, classify the 64 cells.

Each cell is compared with every sprite composited over that cell's own background crop
on 4x4-block means of the central 36x36 pixels (robust to the cursor
bracket, compression and small offsets). Uncertain cells are UNKNOWN, never guessed.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

from .engine import CHEST, EMPTY, UNKNOWN, Chest, Board
from .sprites import CELL, VARIANT_ART, ArtSet, SpriteJar, composite, default_jar

C0, C1, BLK = 5, 41, 4            # central crop and block size -> 9x9 grid
NB = (C1 - C0) // BLK
PANEL_W, PANEL_H = 450, 600
STRIPS = ((0, 36, 215, 535), (414, 450, 215, 535))   # x0, x1, y0, y1 beside the board frame
UNKNOWN_D = 900.0                  # mean squared error above which a cell is unknown...
MARGIN = 1.35                      # ...and the second-best (other label) must be this much worse
OCCLUDED_D, OCCLUDED_MARGIN = 4000.0, 2.0   # partly covered (cursor bracket, text): clear winner only
CURSOR_D = 400.0                   # cursor finder: mean squared error on its opaque pixels to count


def cell_features(img: np.ndarray, ox: int, oy: int, scale: float = 1.0) -> np.ndarray:
    """img: HxWx3 RGB float32 (panel coordinates). Returns (64, NB*NB*3) features."""
    if scale != 1.0:
        raise NotImplementedError("scaled clients are not supported yet")
    reg = img[oy:oy + 8 * CELL, ox:ox + 8 * CELL]
    if reg.shape[0] != 8 * CELL or reg.shape[1] != 8 * CELL:
        raise ValueError("board outside image")
    cells = reg.reshape(8, CELL, 8, CELL, 3).transpose(0, 2, 1, 3, 4)[:, :, C0:C1, C0:C1]
    f = cells.reshape(8, 8, NB, BLK, NB, BLK, 3).mean(axis=(3, 5))
    return f.reshape(64, NB * NB * 3)


def match_sqdiff(img: np.ndarray, tmpl: np.ndarray, mask: np.ndarray | None = None) -> np.ndarray:
    """Sum of squared differences of a (masked) RGB template at every valid position, via FFT
    (numpy only: no OpenCV in the shipped program). Returns (H-h+1, W-w+1)."""
    H, W = img.shape[:2]
    h, w = tmpl.shape[:2]
    if H < h or W < w:
        return np.full((0, 0), np.inf)
    s = (H, W)
    m = np.ones((h, w)) if mask is None else (mask[..., 0] if mask.ndim == 3 else mask).astype(np.float64)
    I = img.astype(np.float64)
    T = tmpl.astype(np.float64)
    Fm = np.conj(np.fft.rfft2(m, s))
    out = np.fft.irfft2(np.fft.rfft2((I * I).sum(-1), s) * Fm, s)
    cross = 0
    for ch in range(3):
        cross = cross + np.fft.rfft2(I[..., ch], s) * np.conj(np.fft.rfft2(m * T[..., ch], s))
    out -= 2.0 * np.fft.irfft2(cross, s)
    out += float((m[..., None] * T * T).sum())
    return out[:H - h + 1, :W - w + 1]


def _feat_one(cell45: np.ndarray) -> np.ndarray:
    c = cell45[C0:C1, C0:C1]
    return c.reshape(NB, BLK, NB, BLK, 3).mean(axis=(1, 3)).reshape(-1)


@dataclass
class Read:
    variant: str
    grid: list
    chests: list
    err: np.ndarray
    labels: list
    unknown: int
    origin: tuple
    chest_kinds: list = field(default_factory=list)
    cursor: tuple | None = None       # (pair top cell, (dx, dy) cursor top-left rel. board origin)

    def board(self, charge: int = 0) -> Board:
        return Board(self.grid[:], [Chest(c.r, c.c, c.kind) for c in self.chests], charge)

    def text(self) -> str:
        return self.board().text()


class ArtModel:
    """Templates for one art variant: per cell (64, K, F) and the label of each template."""

    def __init__(self, art: ArtSet):
        self.art = art
        self.name = art.name
        ox, oy = art.origin
        labels = []        # ("piece", code) | ("chest", set_idx, kind, quadrant) | ("empty",)
        sprites = []       # 45x45 RGBA per template (None for empty)
        for p, frames in enumerate(art.pieces):
            use = range(len(frames)) if p >= 4 else [0]      # gems may sparkle when idle
            for k in use:
                labels.append(("piece", p))
                sprites.append(frames[k])
        for si, strip in enumerate(art.chests):
            for kind in range(strip.shape[0]):
                for q in range(4):
                    dy, dx = divmod(q, 2)
                    labels.append(("chest", si, kind, q))
                    sprites.append(strip[kind, dy * CELL:(dy + 1) * CELL, dx * CELL:(dx + 1) * CELL])
        labels.append(("empty",))
        sprites.append(None)
        self.labels = labels
        self.sprites = sprites
        self._cur_cache = {}
        cur = art.cursor
        self.cursor = cur
        T = np.zeros((64, len(labels), NB * NB * 3), np.float32)
        for i in range(64):
            r, c = divmod(i, 8)
            bg = art.bg[oy + r * CELL: oy + (r + 1) * CELL, ox + c * CELL: ox + (c + 1) * CELL]
            for k, spr in enumerate(sprites):
                T[i, k] = _feat_one(bg if spr is None else composite(spr, bg))
        self.T = T
        self.Tn = (T ** 2).sum(-1)
        # label groups for the margin test
        key = []
        for lb in labels:
            key.append(lb[1] if lb[0] == "piece" else (100 + lb[3] if lb[0] == "chest" else 200))
        self.key = np.array(key)
        self.strips = [art.bg[y0:y1, x0:x1] for (x0, x1, y0, y1) in STRIPS]

    def strip_error(self, img: np.ndarray, px: int = 0, py: int = 0) -> float:
        e = 0.0
        for (x0, x1, y0, y1), s in zip(STRIPS, self.strips):
            reg = img[py + y0:py + y1, px + x0:px + x1]
            if reg.shape != s.shape:
                return 1e9
            e += float(((reg[::3, ::3] - s[::3, ::3]) ** 2).mean())
        return e / len(STRIPS)

    def classify(self, feats: np.ndarray, T=None, Tn=None):
        T = self.T if T is None else T
        Tn = self.Tn if Tn is None else Tn
        n = feats.shape[0]
        # squared distances (n, K) via |f|^2 - 2 f.T + |T|^2
        fn = (feats ** 2).sum(-1)[:, None]
        d = (fn - 2.0 * np.einsum("cf,ckf->ck", feats, T) + Tn) / feats.shape[1]
        best = d.argmin(1)
        bd = d[np.arange(n), best]
        other = np.where(self.key[None, :] == self.key[best][:, None], np.inf, d)
        second = other.min(1)
        return best, bd, second

    def cursor_templates(self, rel):
        """Templates for the cells the target cursor covers. rel = cursor top-left relative to the
        board origin. Returns {cell: (T (K,F), Tn (K,))} for cells whose central crop it touches."""
        rel = (int(rel[0]), int(rel[1]))
        if rel in self._cur_cache:
            return self._cur_cache[rel]
        cur = self.cursor
        ch, cw = cur.shape[:2]
        ox, oy = self.art.origin
        out = {}
        for i in range(64):
            r, c = divmod(i, 8)
            # cursor pixels inside this cell, in cell coordinates
            x0, y0 = rel[0] - c * CELL, rel[1] - r * CELL
            ax0, ay0 = max(x0, 0), max(y0, 0)
            ax1, ay1 = min(x0 + cw, CELL), min(y0 + ch, CELL)
            if ax1 <= ax0 or ay1 <= ay0:
                continue
            patch = cur[ay0 - y0:ay1 - y0, ax0 - x0:ax1 - x0]
            cx0, cy0 = max(ax0, C0), max(ay0, C0)
            cx1, cy1 = min(ax1, C1), min(ay1, C1)
            if cx1 <= cx0 or cy1 <= cy0 or patch[cy0 - ay0:cy1 - ay0, cx0 - ax0:cx1 - ax0, 3].max() < 8:
                continue
            bg = self.art.bg[oy + r * CELL: oy + (r + 1) * CELL, ox + c * CELL: ox + (c + 1) * CELL]
            T = np.zeros((len(self.sprites), NB * NB * 3), np.float32)
            for k, spr in enumerate(self.sprites):
                base = bg.copy() if spr is None else composite(spr, bg)
                base[ay0:ay1, ax0:ax1] = composite(patch, base[ay0:ay1, ax0:ax1])
                T[k] = _feat_one(base)
            out[i] = (T, (T ** 2).sum(-1))
        if len(self._cur_cache) > 64:
            self._cur_cache.clear()
        self._cur_cache[rel] = out
        return out

    def read(self, img: np.ndarray, origin=None, cursor_rel=None) -> Read:
        ox, oy = origin or self.art.origin
        feats = cell_features(img, ox, oy)
        best, bd, second = self.classify(feats)
        if cursor_rel is not None:
            for i, (T, Tn) in self.cursor_templates(cursor_rel).items():
                b1, d1, s1 = self.classify(feats[i:i + 1], T[None], Tn[None])
                best[i], bd[i], second[i] = b1[0], d1[0], s1[0]
        grid = [UNKNOWN] * 64
        quad = {}
        labels = []
        for i in range(64):
            lb = self.labels[best[i]]
            labels.append(lb)
            ok = (bd[i] <= UNKNOWN_D and second[i] >= MARGIN * bd[i]) or \
                 (bd[i] <= OCCLUDED_D and second[i] >= OCCLUDED_MARGIN * bd[i])
            if not ok:
                continue
            if lb[0] == "piece":
                grid[i] = lb[1]
            elif lb[0] == "empty":
                grid[i] = EMPTY
            else:
                quad[i] = lb
        chests = []
        kinds = []
        used = set()
        for i, lb in sorted(quad.items()):
            dy, dx = divmod(lb[3], 2)
            a = i - dy * 8 - dx                      # anchor (top-left) implied by this quadrant
            r, c = divmod(a, 8)
            if a < 0 or a in used or c > 6 or r > 6 or (i % 8) - dx != c:
                continue
            cells = (a, a + 1, a + 8, a + 9)
            if any(k in used for k in cells):
                continue
            hits = sum(1 for q, k in enumerate(cells) if k in quad and quad[k][3] == q)
            # covered quadrants (cursor, popups) may be unclear but never another confident piece
            free = all((k in quad and quad[k][3] == q) or grid[k] == UNKNOWN for q, k in enumerate(cells))
            if hits >= 3 or (hits >= 2 and free):
                for k in cells:
                    grid[k] = CHEST
                    used.add(k)
                chests.append(Chest(r, c, lb[2]))
                kinds.append((lb[1], lb[2]))
        unknown = sum(1 for v in grid if v == UNKNOWN)
        return Read(self.name, grid, chests, bd, labels, unknown, (ox, oy), kinds)


class Recognizer:
    def __init__(self, jar: SpriteJar = None, variants=("ordinary", "vampire", "werewolf")):
        jar = jar or default_jar()
        self.models = {v: ArtModel(jar.art(v)) for v in variants}
        self.panel = (0, 0)          # panel offset inside the client image
        self.variant = None
        self.origin = None
        self._finders = {}

    def locate(self, img: np.ndarray):
        """Find the panel and variant. img: client RGB float32. Returns variant or None."""
        best = (1e9, None, (0, 0))
        for name, m in self.models.items():
            e = m.strip_error(img, 0, 0)
            if e < best[0]:
                best = (e, name, (0, 0))
        if best[0] > 600 and img.shape[0] >= PANEL_H and img.shape[1] >= PANEL_W:
            best = self._search(img) or best
        if best[0] > 600:
            self.variant = None
            return None
        self.variant, self.panel = best[1], best[2]
        self.origin = self._refine(img, self.models[self.variant])
        return self.variant

    def _search(self, img):
        out = None
        # the panel's left strip, matched at half resolution over the client, then verified at full
        g = img[::2, ::2]
        for name, m in self.models.items():
            x0, x1, y0, y1 = STRIPS[0]
            res = match_sqdiff(g, m.strips[0][::2, ::2])
            if res.size == 0:
                continue
            my, mx = np.unravel_index(int(res.argmin()), res.shape)
            px, py = 2 * int(mx) - x0, 2 * int(my) - y0
            if px < 0 or py < 0:
                continue
            e = m.strip_error(img, px, py)
            if out is None or e < out[0]:
                out = (e, name, (px, py))
        return out

    def _refine(self, img, m: ArtModel):
        px, py = self.panel
        ox, oy = m.art.origin
        best = None
        for dy in (-2, -1, 0, 1, 2):
            for dx in (-2, -1, 0, 1, 2):
                try:
                    feats = cell_features(img, px + ox + dx, py + oy + dy)
                except ValueError:
                    continue
                _, bd, _ = m.classify(feats)
                s = float(np.minimum(bd, 3000).sum())
                if best is None or s < best[0]:
                    best = (s, (px + ox + dx, py + oy + dy))
        return best[1] if best else (px + ox, py + oy)

    def read(self, img: np.ndarray, cursor_rel=None) -> Read | None:
        """Read the board. Cells under the target cursor are classified with cursor-composited
        templates: at the given position (where we put it), else where the cursor finder sees it."""
        if self.variant is None and self.locate(img) is None:
            return None
        m = self.models[self.variant]
        rd = m.read(img, self.origin, cursor_rel)
        if 0 < rd.unknown <= 8 and cursor_rel is None:      # a cursor hides <= 6 cells; more is motion
            f = self.cursor_finder().find(img, self.origin)
            if f is not None and f[1] <= CURSOR_D:
                rd2 = m.read(img, self.origin, f[2])
                if rd2.unknown <= rd.unknown:
                    rd2.cursor = (f[0], f[2])
                    rd = rd2
        elif cursor_rel is not None:
            rd.cursor = (None, tuple(cursor_rel))
        return rd

    def cursor_finder(self) -> "CursorFinder":
        if self.variant not in self._finders:
            self._finders[self.variant] = CursorFinder(self.models[self.variant].art)
        return self._finders[self.variant]


class CursorFinder:
    """Locates the 2-cell target cursor (masked template match on its opaque pixels)."""

    def __init__(self, art: ArtSet):
        cur = art.cursor
        self.h, self.w = cur.shape[:2]
        self.tmpl = np.ascontiguousarray(cur[..., :3], np.float32)
        m = (cur[..., 3] >= 200).astype(np.float32)
        self.mask = np.ascontiguousarray(np.repeat(m[..., None], 3, axis=2))
        self.npx = max(float(m.sum()), 1.0)

    def find(self, img: np.ndarray, origin) -> tuple | None:
        """Return (top cell of the targeted pair, mean squared error, (dx, dy) of the cursor's top-left
        relative to the board origin) or None."""
        ox, oy = origin
        pad = 20
        x0, y0 = max(ox - pad, 0), max(oy - pad, 0)
        x1 = min(ox + 8 * CELL + pad, img.shape[1])
        y1 = min(oy + 8 * CELL + pad, img.shape[0])
        reg = np.ascontiguousarray(img[y0:y1, x0:x1], np.float32)
        if reg.shape[0] < self.h or reg.shape[1] < self.w:
            return None
        res = match_sqdiff(reg, self.tmpl, self.mask)
        if res.size == 0:
            return None
        by, bx = (int(v) for v in np.unravel_index(int(res.argmin()), res.shape))
        err = max(float(res[by, bx]), 0.0) / (3 * self.npx)
        cx = x0 + bx + self.w / 2.0 - ox
        cy = y0 + by + self.h / 2.0 - oy
        c = int(cx // CELL)
        r = int(round(cy / CELL)) - 1          # the pair's centre is the boundary between its cells
        if not (0 <= c < 8 and 0 <= r < 7):
            return None
        return r * 8 + c, err, (x0 + bx - ox, y0 + by - oy)


def to_rgb(bgra: np.ndarray) -> np.ndarray:
    """mss BGRA uint8 -> RGB float32."""
    return bgra[..., [2, 1, 0]].astype(np.float32)
