"""Simulated game table for offline end-to-end runs: the engine's random game rendered with the real
sprites, exposed through the same grab()/hover()/click() interfaces as the live window.

A model of the game, not evidence about it: rules and timing come from engine.VARIANTS / TimeModel.
"""
from __future__ import annotations

import numpy as np

from .engine import VARIANTS, Game, legal_actions
from .render import in_client, render
from .sprites import CELL, default_jar


class SimTable:
    sends_input = False

    def __init__(self, variant: str = "vampire", seed: int = 0, art: str | None = None,
                 noise: float = 3.0, lag_frames: int = 1, client=(800, 600), panel_at=(0, 0),
                 live_cursor: bool = False, cursor_delay: int = 2, drop_motion: float = 0.0):
        """live_cursor: the game's own cursor model seen live with v0.2.0. A click acts on the pair the
        game's cursor shows, not on the click point; the cursor follows pointer motion only after
        `cursor_delay` frames, and a motion is lost with probability `drop_motion` (then the cursor stays
        on the old pair until the pointer moves again)."""
        self.game = Game(VARIANTS[variant], seed)
        self.live_cursor = live_cursor
        self.cursor_delay = cursor_delay
        self.drop_motion = drop_motion
        self._pending = None          # (pair, frames left) for a motion the game has not drawn yet
        self.stale_clicks = 0         # clicks whose point targeted another pair than the game's cursor
        self.art = default_jar().art(art or ("vampire" if variant == "vampire" else "ordinary"))
        self.noise = noise
        self.lag_frames = lag_frames
        self.client = client
        self.panel_at = panel_at
        self.rng = np.random.default_rng(seed)
        self.cursor_top = None
        self._lag = 0
        self._frame = None
        self._frame_key = None
        self.clicks = self.ignored = 0

    # ---- frame source ---------------------------------------------------------------------------
    def _render(self):
        b = self.game.board
        key = (tuple(b.g), tuple((c.r, c.c, c.kind) for c in b.chests), self.cursor_top)
        if key != self._frame_key:
            panel = render(b, self.art, self.cursor_top, self.noise, self.rng)
            px, py = self.panel_at
            out = in_client(np.zeros((1, 1, 3), np.float32), *self.client)
            out[py:py + panel.shape[0], px:px + panel.shape[1]] = panel
            self._frame, self._frame_key = out, key
        return self._frame

    def grab(self):
        if self.game.done():
            return None, {"why": "round over"}
        if self._pending is not None:
            p, k = self._pending
            self._pending = (p, k - 1) if k > 1 else None
            if k <= 1:
                self.cursor_top = p
        if self._lag > 0:            # the swap/clear animation: the old picture for a few frames
            self._lag -= 1
            return self._frame, {}
        return self._render(), {}

    # ---- pointer --------------------------------------------------------------------------------
    def pair_at(self, x, y):
        ox, oy = self.art.origin
        ox, oy = ox + self.panel_at[0], oy + self.panel_at[1]
        c = int((x - ox) // CELL)
        r = int((y - oy) // CELL) - 1           # the pair whose lower cell is under the pointer [LIVE]
        if not (0 <= c < 8):
            return None
        return min(max(r, 0), 6) * 8 + c

    def hover(self, x, y):
        p = self.pair_at(x, y)
        if not self.live_cursor:
            self.cursor_top = p
            return
        if self.rng.random() < self.drop_motion:
            return                                  # motion lost: the game's cursor stays where it was
        self._pending = (p, self.cursor_delay)

    def click(self, x, y):
        i = self.pair_at(x, y)
        if self.live_cursor:
            if i != self.cursor_top:
                self.stale_clicks += 1
            i = self.cursor_top                     # the game acts on its own cursor
        self.cursor_top = i
        self.clicks += 1
        if self._frame is None:
            self._render()
        if i is None or i not in legal_actions(self.game.board.g, self.game.rules):
            self.ignored += 1
            return
        self.game.step(i)
        self._lag = self.lag_frames

    def release(self):
        pass
