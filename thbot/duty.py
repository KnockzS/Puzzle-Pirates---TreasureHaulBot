"""Duty Report panel detection (the periodic report that carries the duty performance ratings).

The panel's white "Duty Report" title is matched as a binary mask in the upper left of an 800x600 client
(numpy FFT correlation, no OpenCV). The mask is not shipped: it is rendered at run time from the game's own
title font, read from the player's Puzzle Pirates installation (yohoho-boot.jar, never redistributed).

Validation on 12 saved Duty Report frames and 400 other frames of the classic client: the rendered mask scored
0.90 on every report and at most 0.47 on 99% of the other frames, so the threshold is 0.75. The panel opens
over the puzzle; the runtime sends nothing while it is on screen and can save the frame as rating evidence.
Without the game's font the detector is off (duty_score returns None); play is still safe because the board
under the panel does not read as a puzzle.
"""
from __future__ import annotations

import io
from functools import lru_cache

import numpy as np

REGION = (80, 30, 300, 470)       # x, y, w, h searched (the title moves with the panel's height)
MIN_SCORE = 0.75
TITLE_TEXT = "Duty Report"
TITLE_FONT = "rsrc/media/yohoho/fonts/delarobb.TTF"   # inside the client's yohoho-boot.jar
TITLE_PX = 18                     # the title's size in the classic client (ink box 89 x 16 px)
TITLE_INK = 130                   # anti-aliased coverage counted as ink (best match to live frames)


def render_title(font_bytes: bytes) -> np.ndarray:
    """Binary mask of the title text, cropped to its ink."""
    from PIL import Image, ImageDraw, ImageFont
    f = ImageFont.truetype(io.BytesIO(font_bytes), TITLE_PX)
    im = Image.new("L", (160, 48), 0)
    ImageDraw.Draw(im).text((10, 8), TITLE_TEXT, font=f, fill=255)
    m = np.asarray(im) > TITLE_INK
    ys, xs = np.nonzero(m)
    return m[ys.min():ys.max() + 1, xs.min():xs.max() + 1].astype(np.float64)


@lru_cache(maxsize=1)
def _title() -> np.ndarray | None:
    """The title mask from the installed game's font, or None when the game files are not found."""
    import zipfile
    from .sprites import find_game_file
    path = find_game_file("yohoho-boot.jar")
    if not path:
        return None
    try:
        with zipfile.ZipFile(path) as z:
            return render_title(z.read(TITLE_FONT))
    except (OSError, KeyError, zipfile.BadZipFile, ValueError):
        return None


def available() -> bool:
    return _title() is not None


def duty_score(img: np.ndarray) -> float | None:
    """Best normalised correlation of the title mask, or None when img is not an 800x600+ client or the
    detector is off (no game font)."""
    if img is None or img.ndim != 3 or img.shape[0] < 600 or img.shape[1] < 800:
        return None
    t = _title()
    if t is None:
        return None
    x, y, w, h = REGION
    m = (img[y:y + h, x:x + w].min(axis=2) > 200).astype(np.float64)
    if not m.any():
        return 0.0
    th, tw = t.shape
    s = m.shape
    corr = np.fft.irfft2(np.fft.rfft2(m, s) * np.conj(np.fft.rfft2(t, s)), s)[:h - th + 1, :w - tw + 1]
    ii = np.pad(m, ((1, 0), (1, 0))).cumsum(0).cumsum(1)          # window sums of m (= m^2)
    win = ii[th:, tw:] - ii[:-th, tw:] - ii[th:, :-tw] + ii[:-th, :-tw]
    den = np.sqrt(np.maximum(win, 1e-9) * float(t.sum()))
    score = np.where(win > 0, corr / den, 0.0)
    return float(score.max())


def duty_report(img: np.ndarray) -> bool | None:
    s = duty_score(img)
    return None if s is None else s >= MIN_SCORE
