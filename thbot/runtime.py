"""Live loop: capture -> recognise -> wait for a stable board -> solve -> (verify target) -> click.

The loop is written against two small interfaces so the same code runs live and offline:
  grab()            -> (client RGB float32 image | None, info dict)
  clicker.hover/click(x, y) in client coordinates (inputs.Clicker, inputs.DryClicker, sim.SimClicker)
"""
from __future__ import annotations

import ctypes
import json
import os
import secrets
import threading
import time
from dataclasses import asdict, dataclass

from .engine import CHEST, EMPTY, LIVE_TM, UNKNOWN, VARIANTS, Board, UnknownRefill, apply, find_matches, legal_actions
from .inputs import InputRefused, NotReady
from .recognize import Recognizer
from .solver import Solver, params_for
from .sprites import CELL

_THREAD_VARS = ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS", "NUMEXPR_NUM_THREADS",
                "OPENCV_FOR_THREADS_NUM")

# performance presets (GUI): search depth/beam and the per-move thinking budget, per strategy. The Vampire
# strategy gains from a wider beam even with the extra thinking time charged [SIM 0.4 dev, seeds 200-223:
# beam 16 / 300 ms 9.54 chests and 21/24 Frenetic vs beam 8 / 150 ms 8.08 and 15/24]
PERFORMANCE = {
    "Maximum": dict(depth=3, beam=8, deadline_ms=150, chests=dict(beam=16, deadline_ms=300)),
    "Balanced": dict(depth=3, beam=5, deadline_ms=80, chests=dict(beam=10, deadline_ms=160)),
    "Light": dict(depth=2, beam=4, deadline_ms=40),
}


def limit_threads(n: int = 1) -> None:
    """Call before numpy/cv2 are imported (entry point): several clients may run side by side."""
    for var in _THREAD_VARS:
        os.environ.setdefault(var, str(n))


def cpu_busy_pct(seconds: float = 0.5):
    """System-wide CPU busy share over `seconds` (GetSystemTimes), or None."""
    def times():
        idle, kern, user = ctypes.c_ulonglong(), ctypes.c_ulonglong(), ctypes.c_ulonglong()
        if not ctypes.windll.kernel32.GetSystemTimes(ctypes.byref(idle), ctypes.byref(kern), ctypes.byref(user)):
            return None
        return idle.value, kern.value + user.value
    a = times()
    time.sleep(seconds)
    b = times()
    if a is None or b is None or b[1] <= a[1]:
        return None
    return round(100.0 * (1.0 - (b[0] - a[0]) / (b[1] - a[1])), 1)


def pair_point(origin, i: int, row_shift: int = 0) -> tuple:
    """Client point that targets the vertical pair whose top cell is i.

    The game targets the pair whose LOWER cell is under the pointer [LIVE v0.2.0, both art sets: a
    point 34 px into row r selected rows r-1..r (Atlantis want 26 -> 18; vampire 13 -> 5, 12 -> 4,
    36 -> 28), and 34 px into row r+1 selected rows r..r+1 (found 26, found 36)]. So the point sits 34 px
    into the lower cell. The first moves of a session still verify it and correct row_shift."""
    ox, oy = origin
    r, c = divmod(i, 8)
    return ox + c * CELL + 22, oy + (r + 1 + row_shift) * CELL + 34


def settled(grid, chests) -> bool:
    """The game has nothing left to animate: no pending match, no piece that would float into an empty cell
    above it, no empty cell waiting for a refill, no chest free to rise. A stable read can catch a swap
    before its clear starts (>= 0.1 s in recordings bNcmyfXYPoY and ucqDOO69Jx4) or a pause between cascade
    waves; deciding on such a board wastes the move. This check is what lets two equal reads suffice."""
    if find_matches(grid):
        return False
    for c in range(8):
        gap = False
        for r in range(8):
            v = grid[r * 8 + c]
            if v == CHEST:
                gap = False
            elif v == EMPTY:
                gap = True
            elif gap:
                return False                  # a piece below an empty cell floats up
        if gap:
            return False                      # empty at the bottom: refill pending
    for ch in chests:
        if ch.r == 0:
            return False
        a = (ch.r - 1) * 8 + ch.c
        if grid[a] == EMPTY and grid[a + 1] == EMPTY:
            return False
    return True


def chest_changes(before, after) -> tuple:
    """(hauled, spawned) between two reads: a chest only rises in its own columns, so each earlier chest
    is the highest later chest in its columns at or above its row; unmatched earlier ones were hauled."""
    left = sorted(after, key=lambda ch: ch.r)
    hauled = 0
    for ch in sorted(before, key=lambda ch: ch.r):
        m = next((x for x in left if x.c == ch.c and x.r <= ch.r), None)
        if m is None:
            hauled += 1
        else:
            left.remove(m)
    return hauled, len(left)


def variant_setup(variant: str, chest_sea: bool = False):
    """Art variant -> (rules, objective, max chests): the strategy follows the encounter.
    Vampire strategy: vampire/werewolf lairs score chests only [WIKI].
    General strategy: ordinary art serves wrecks/flotillas/blockades (no chests: coin rate) and the chest
    seas (Atlantis, Haunted). Once a chest has been seen the General objective extracts chests while coins
    keep their duty value, for the rest of the session (YPPedia: in Atlantis "focus on hauling up the
    treasure chests" [WIKI]; the v0.2.0 live test played chests as a side issue under the coin
    objective and stalled)."""
    if variant in ("vampire", "werewolf"):
        v = VARIANTS["vampire"]
        return v.rules, "chests", 2
    v = VARIANTS["atlantis"]
    return v.rules, ("general" if chest_sea else "haul"), 1


@dataclass
class Config:
    performance: str = "Maximum"
    stable_reads: int = 2           # identical consecutive reads of a settled board (see settled()) before acting
    poll_s: float = 0.02            # while waiting for animations
    unsettled_reads: int = 20       # ...accept an unchanged board that looks unsettled after this many reads
    notready_s: float = 0.08        # retry delay while the game is not ready for input (not in front, mouse in use)
    idle_poll_s: float = 0.25       # while no board is visible
    change_timeout_s: float = 2.0   # a click that changes nothing within this is a failed move
    settle_timeout_s: float = 6.0   # ...but once the board has visibly changed, wait this long for it to settle
                                    # (long cascades and Atlantis overlays kept cells unclear > 2 s: 5 false
                                    # no_change events in the v0.2.0 live test)
    aim_polls: int = 2              # every move: fresh pointer motion onto the target (after the board settled),
                                    # then up to this many quick looks for the game's cursor
    aim_retries: int = 2            # ...and if it visibly shows another pair, nudge (fresh motion) and look again
                                    # this many times; never click while it visibly targets another pair. The
                                    # game acts on ITS cursor, which follows mouse motion it has seen: live, clicks
                                    # landed on the previous pair after a stationary pointer (vampire move 4,
                                    # Atlantis move 6). Not seen at all = click (the result is checked).
    verify_moves: int = 1           # cursor-checked moves per session (pointer -> pair mapping; pair_point is
                                    # measured, so one check suffices and misclick detection corrects later drift)
    hover_settle_s: float = 0.03    # live: the game redrew its cursor within 1-2 looks of 50 ms
    unclear_accept_s: float = 4.0   # cells that stay unclear, unchanged, this long with no cursor seen over them
    relocate_s: float = 3.0         # a board unclear this long while idle: locate panel and art again (the art can
                                    # change without a closed puzzle in between; a stale art reads mostly unclear)
    unclear_max: int = 8            # (at most this many) are played around as unknown pieces instead of waiting
                                    # forever: the solver never swaps an unknown cell and the result check
                                    # ignores it (live overlays and effects changed within ~2 s)
    max_failed: int = 4             # consecutive failed moves before pausing
    max_moves: int = 0              # 0 = unlimited (offline harness uses a limit)
    max_seconds: float = 0.0        # 0 = unlimited
    evidence: str = "anomaly"       # "none" | "anomaly" | "calibration" (adds the two below)
    seq_moves: int = 12             # calibration: every frame of the first N moves (animation timing)
    snapshot_s: float = 30.0        # calibration: a full client picture this often (ratings, context)
    duty_check_s: float = 0.5       # how often to look for a Duty Report panel


class RunLog:
    """runs/<timestamp>_<hex>/events.jsonl (one JSON object per line, flushed)."""

    def __init__(self, root: str | None):
        self.dir = None
        self._f = None
        if root:
            self.dir = os.path.join(root, time.strftime("%Y%m%d-%H%M%S") + "_" + secrets.token_hex(3))
            os.makedirs(self.dir, exist_ok=True)
            self._f = open(os.path.join(self.dir, "events.jsonl"), "a", encoding="utf-8")
        self.frames_saved = self.jpgs_saved = self.pngs_saved = 0

    def event(self, kind: str, **data):
        if self._f is None:
            return
        data = {"t": round(time.time(), 3), "ev": kind, **data}
        self._f.write(json.dumps(data, default=str) + "\n")
        self._f.flush()

    def frame(self, name: str, img, cap: int = 25):
        """Save an anomaly frame (PNG) for offline analysis, at most `cap` per run."""
        if self.dir is None or self.frames_saved >= cap or img is None:
            return
        from PIL import Image
        import numpy as np
        Image.fromarray(np.clip(img, 0, 255).astype("uint8")).save(os.path.join(self.dir, f"{name}.png"))
        self.frames_saved += 1

    def jpg(self, name: str, img, cap: int = 2500, quality: int = 85):
        """Save a calibration picture (JPEG), at most `cap` per run."""
        if self.dir is None or img is None or self.jpgs_saved >= cap:
            return
        from PIL import Image
        import numpy as np
        Image.fromarray(np.clip(img, 0, 255).astype("uint8")).save(os.path.join(self.dir, f"{name}.jpg"),
                                                                    quality=quality)
        self.jpgs_saved += 1

    def png(self, name: str, img, cap: int = 60):
        """Save rating evidence (Duty Report frames) losslessly, separately capped."""
        if self.dir is None or img is None or self.pngs_saved >= cap:
            return
        from PIL import Image
        import numpy as np
        Image.fromarray(np.clip(img, 0, 255).astype("uint8")).save(os.path.join(self.dir, f"{name}.png"))
        self.pngs_saved += 1

    def close(self):
        if self._f:
            self._f.close()
            self._f = None


@dataclass
class Stats:
    state: str = "idle"
    detail: str = ""
    variant: str = ""
    moves: int = 0
    hauled: int = 0
    spawned: int = 0
    coins: int = 0
    failed: int = 0
    solve_ms: float = 0.0
    move_s: float = 0.0
    started: float = 0.0


class Runtime:
    def __init__(self, grab, clicker, cfg: Config = None, recognizer: Recognizer = None,
                 log: RunLog = None, stop: threading.Event = None, on_status=None,
                 sleep=time.sleep, clock=time.perf_counter):
        self.grab = grab
        self.clicker = clicker
        self.cfg = cfg or Config()
        self.rec = recognizer or Recognizer()
        self.log = log or RunLog(None)
        self.stop = stop or threading.Event()
        self.on_status = on_status or (lambda s: None)
        self.sleep, self.clock = sleep, clock
        self.stats = Stats()
        self.row_shift = 0
        self._solvers = {}
        self._cur_off = None          # cursor top-left minus its pair's top-left (measured)
        self._verified = 0
        self._charge = 0
        self._last_pair = None        # cells the in-game cursor may cover (our last target)
        self._stuck = set()           # cells accepted as persistently unclear (played around as unknown)
        self._duty_on = False         # a Duty Report panel is on screen (send nothing)
        self._duty_t = -1e9           # last duty check
        self._duty_n = 0
        self._duty_since = 0.0
        self._snap_t = -1e9
        self._noboard_t = None
        self._noboard_saved = -1e9
        self._chest_sea = False       # a chest seen on ordinary art: chest-first objective (sticky)
        self._prev_action = None      # the pair the last click really moved

    # ---- helpers ------------------------------------------------------------------------------
    def _status(self, state, detail=""):
        s = self.stats
        if state != s.state or detail != s.detail:
            if state == "waiting" and detail != s.detail:
                self.log.event("wait", why=detail)        # one line per change: interruptions and recoveries
            s.state, s.detail = state, detail
            self.on_status(s)

    def _solver(self, variant):
        key = (variant, self._chest_sea)
        if key not in self._solvers:
            rules, objective, mc = variant_setup(variant, self._chest_sea)
            p = params_for(objective, mc)
            perf = PERFORMANCE.get(self.cfg.performance, PERFORMANCE["Maximum"])
            perf = dict(perf, **perf.get(objective, {}))
            p.depth, p.beam = perf["depth"], perf["beam"]
            # the solver charges actions at the measured live pace, as in the benchmarks (tools/simbench.py)
            self._solvers[key] = (Solver(rules, p, LIVE_TM), perf["deadline_ms"], rules)
        return self._solvers[key]

    def _acceptable(self, rd) -> bool:
        """Unknown cells are tolerated only under a cursor (it may hide a piece): ours, or the game's where
        the cursor finder sees it (live, the game's cursor sat one pair off ours and the bot waited forever
        on the cell it covered: a v0.2.0 Vampire run)."""
        if rd.unknown == 0:
            return True
        allowed = set(self._last_pair or ())
        allowed.update(self._stuck)
        cur = getattr(rd, "cursor", None)
        if cur and cur[0] is not None:
            allowed.update((cur[0], cur[0] + 8))
        return all(i in allowed for i, v in enumerate(rd.grid) if v == UNKNOWN)

    def _key(self, rd):
        return tuple(rd.grid), tuple((c.r, c.c) for c in rd.chests), rd.variant

    def _cursor_hint(self):
        if self._last_pair is None or self._cur_off is None:
            return None
        r, c = divmod(self._last_pair[0], 8)
        return c * CELL + self._cur_off[0], r * CELL + self._cur_off[1]

    def _learn_cursor(self, rd):
        if rd is not None and rd.cursor and rd.cursor[0] is not None:
            r, c = divmod(rd.cursor[0], 8)
            self._cur_off = (rd.cursor[1][0] - c * CELL, rd.cursor[1][1] - r * CELL)

    def _read(self):
        img, info = self.grab()
        if img is None:
            return None, None, info
        hint = self._cursor_hint()
        rd = self.rec.read(img, hint)
        if rd is not None and 0 < rd.unknown <= 8 and hint is not None:
            rd = self.rec.read(img)            # cursor elsewhere than assumed: let the finder look
        self._learn_cursor(rd)
        if rd is None:
            # the board may have moved (window resized/scrolled): relocate from scratch next time
            self.rec.variant = None
        return img, rd, info

    def _evidence(self, img, force_duty: bool = False):
        """Per captured frame: Duty Report watch (rating evidence, and no input while it is up) and
        the periodic calibration snapshots. Cheap: time-gated."""
        if img is None:
            return
        now = self.clock()
        if force_duty or now - self._duty_t >= self.cfg.duty_check_s:
            self._duty_t = now
            from .duty import MIN_SCORE, duty_score
            sc = duty_score(img)
            on = sc is not None and sc >= MIN_SCORE
            if on and not self._duty_on:
                self._duty_n += 1
                self._duty_since = now
                self.log.event("duty_report", n=self._duty_n, score=round(sc, 3), moves=self.stats.moves)
                if self.cfg.evidence != "none":
                    self.log.png(f"duty_{self._duty_n:03d}_open", img)
            elif self._duty_on and on and self.cfg.evidence != "none" and now - self._duty_since > 1.5 \
                    and not getattr(self, "_duty_full_saved", False):
                self.log.png(f"duty_{self._duty_n:03d}_full", img)      # the panel fully drawn
                self._duty_full_saved = True
            elif self._duty_on and not on:
                self.log.event("duty_closed", n=self._duty_n, open_s=round(now - self._duty_since, 2))
                self._duty_full_saved = False
            self._duty_on = on
        if self.cfg.evidence == "calibration" and now - self._snap_t >= self.cfg.snapshot_s:
            self._snap_t = now
            self.log.jpg(f"snap_{int(now - self.stats.started):05d}s", img, quality=80)

    def wait_stable(self, timeout_s=None, differs_from=None, trace=None, ref=None, on_frame=None):
        """Poll until `stable_reads` identical acceptable reads (optionally different from a key).
        Returns (img, read) or (img, None) on timeout/stop/no board."""
        t0 = self.clock()
        prev, same = None, 0
        img = None
        unclear_since = None
        changed = False
        uprev, ut0 = None, 0.0
        relocate_t = None
        while not self.stop.is_set():
            img, rd, info = self._read()
            if img is not None:
                self._evidence(img)
                if on_frame is not None:
                    on_frame(img, int((self.clock() - t0) * 1000))
            if trace is not None:
                ms = int((self.clock() - t0) * 1000)
                if rd is None:
                    trace.append((ms, -1, -1))
                else:
                    ch = sum(1 for a, b in zip(ref, rd.grid) if a != b and a != UNKNOWN and b != UNKNOWN) \
                        if ref else -1
                    trace.append((ms, ch, rd.unknown))
            if rd is None:
                if timeout_s is None:
                    if self._duty_on:
                        self._status("waiting", "Duty Report on screen")
                    else:
                        self._status("waiting", (info or {}).get("why", "no Treasure Haul board visible"))
                        now = self.clock()
                        self._noboard_t = self._noboard_t or now
                        if img is not None and now - self._noboard_t > 5.0 and now - self._noboard_saved > 60.0:
                            self._noboard_saved = now
                            self.log.frame("noboard", img, cap=25)
                    self.sleep(self.cfg.idle_poll_s)
                    continue
                return img, None
            self._noboard_t = None
            if self._stuck:
                self._stuck = {i for i in self._stuck if rd.grid[i] == UNKNOWN}
            k = self._key(rd)
            if differs_from is not None and not changed and ref is not None:
                changed = any(a != b and a != UNKNOWN and b != UNKNOWN for a, b in zip(ref, rd.grid))
            if self._acceptable(rd) and (differs_from is None or k != differs_from):
                relocate_t = None
                same = same + 1 if k == prev else 1
                prev = k
                # a settled board after `stable_reads` equal reads; an "unsettled" one only after it has not
                # changed for a while (a misread empty cell must not stall play)
                if same >= self.cfg.stable_reads and (same >= self.cfg.unsettled_reads or settled(rd.grid, rd.chests)):
                    return img, rd
            else:
                prev, same = None, 0
                if not self._acceptable(rd):
                    now = self.clock()
                    if k != uprev:
                        uprev, ut0 = k, now
                    elif (now - ut0 >= self.cfg.unclear_accept_s and rd.unknown <= self.cfg.unclear_max
                          and (differs_from is None or k != differs_from)):
                        # unchanged unclear cells (an overlay the cursor finder does not know, a stuck
                        # effect): play around them until they read clearly again
                        self._stuck = {i for i, v in enumerate(rd.grid) if v == UNKNOWN}
                        self.log.event("accept_unclear", cells=sorted(self._stuck))
                        return img, rd
                if timeout_s is None and not self._acceptable(rd):
                    now = self.clock()
                    relocate_t = relocate_t or now
                    if now - relocate_t > self.cfg.relocate_s:
                        relocate_t = now
                        self.rec.variant = None
                        self.log.event("relocate", unknown=rd.unknown)
                    unclear_since = unclear_since or now
                    if now - unclear_since > 3.0:
                        self._status("waiting", f"{rd.unknown} board cells unclear")
                        self.log.frame("unclear", img, cap=25)
                        unclear_since = now + 30.0      # at most one frame per ~30 s
            if timeout_s is not None and self.clock() - t0 > timeout_s:
                if not (changed and self.clock() - t0 < self.cfg.settle_timeout_s):
                    return img, None
            self.sleep(self.cfg.poll_s)
        return img, None

    def _verify_target(self, rd, i) -> bool:
        """Hover, wait for the game to redraw its cursor, and correct the row mapping if the cursor sits
        one row off in the right column. A cursor that has not moved from where it was before the hover is
        not evidence (stale frame). True if confirmed or not checkable (the click then proceeds; the log
        shows it)."""
        finder = self.rec.cursor_finder()

        def look(img):
            f = finder.find(img, rd.origin)
            return f if (f is not None and f[1] <= 400.0) else None
        img0, _ = self.grab()
        f0 = look(img0) if img0 is not None else None
        pre = f0[0] if f0 else None
        for _attempt in range(3):
            x, y = pair_point(rd.origin, i, self.row_shift)
            t0 = self.clock()
            self.clicker.hover(x, y)
            found, last, polls = None, None, 0
            while polls < 4:
                polls += 1
                self.sleep(self.cfg.hover_settle_s)
                img, _ = self.grab()
                if img is None:
                    return False
                f = look(img)
                g = f[0] if f else None
                if g == i or (g is not None and g == last and g != pre):
                    found = f
                    break
                last = g
            self.log.event("cursor", want=i, found=found and found[0], pre=pre, row_shift=self.row_shift,
                           polls=polls, ms=int((self.clock() - t0) * 1000),
                           offset=found and [int(found[2][0]), int(found[2][1])])
            if found is None:
                return True
            got = found[0]
            r, c = divmod(got, 8)
            self._cur_off = (found[2][0] - c * CELL, found[2][1] - r * CELL)
            if got == i:
                return True
            if got % 8 == i % 8 and abs(got // 8 - i // 8) <= 1:
                self.row_shift += i // 8 - got // 8
                pre = got
                continue
            self.log.frame(f"cursor_mismatch_{self.stats.moves}", img)
            return True
        return True

    def _aim(self, rd, i):
        """Fresh pointer motion onto the target pair (the board has settled, so the game sees it), then a quick
        look for the game's cursor. True when it shows the target; False when it stays visibly on another pair
        after nudges (do not click: the click would act on that pair); None when it cannot be seen (click; the
        result is checked against the intended move). Costs ~30-60 ms when the cursor is visible, nothing more
        when it is not (live: the finder missed the cursor on several moves and the old 4-look wait cost 0.2 s)."""
        x, y = pair_point(rd.origin, i, self.row_shift)
        self.clicker.hover(x + 2, y)
        self.clicker.hover(x, y)
        if self.cfg.aim_polls <= 0:
            return True
        finder = self.rec.cursor_finder()
        seen = None
        for attempt in range(self.cfg.aim_retries + 1):
            if attempt:
                dx = 3 if attempt % 2 else -3          # fresh motion inside the same cell, then back
                self.clicker.hover(x + dx, y)
                self.sleep(self.cfg.hover_settle_s)
                self.clicker.hover(x, y)
            got = None
            for _ in range(self.cfg.aim_polls):
                self.sleep(self.cfg.hover_settle_s)
                img, _ = self.grab()
                if img is None:
                    return None
                f = finder.find(img, rd.origin)
                got = f[0] if (f is not None and f[1] <= 400.0) else None
                if got == i:
                    if attempt:
                        self.log.event("aim_nudged", want=i, nudges=attempt, n=self.stats.moves)
                    return True
                if got is None:
                    break                       # not visible: nothing to wait for
                seen = got
            if seen is None:
                return None
        self.log.event("aim_miss", want=i, found=seen, n=self.stats.moves)
        return False

    def _misclick(self, board, rd2, action, rules, agree):
        """Which pair did the click really move? Compare the result with the predictions for the pairs a
        stale or offset cursor would hit (the previous pair, one row up or down)."""
        if agree is None or agree >= 0.9:
            return None
        acts = set(legal_actions(board.g, rules))
        best, best_a = agree, None
        for a in (self._prev_action, action - 8, action + 8):
            if a is None or a == action or a not in acts:
                continue
            pred = board.copy()
            apply(pred, a, rules, UnknownRefill())
            known = [(u, v) for u, v in zip(pred.g, rd2.grid) if u != UNKNOWN and v != UNKNOWN]
            ag = sum(u == v for u, v in known) / len(known) if known else 0.0
            if ag > best + 0.1 and ag >= 0.9:
                best, best_a = ag, a
        return best_a

    def _panel_box(self, rd):
        ox, oy = rd.origin
        ax, ay = self.rec.models[rd.variant].art.origin
        return ox - ax, oy - ay

    @staticmethod
    def _crop(img, box):
        x, y = max(box[0], 0), max(box[1], 0)
        return img[y:y + 600, x:x + 450]

    # ---- main loop ------------------------------------------------------------------------------
    def run(self):
        s = self.stats
        s.started = self.clock()
        self.log.event("start", cfg=asdict(self.cfg), sends_input=getattr(self.clicker, "sends_input", None))
        try:
            while not self.stop.is_set():
                if self.cfg.max_moves and s.moves >= self.cfg.max_moves:
                    break
                if self.cfg.max_seconds and self.clock() - s.started >= self.cfg.max_seconds:
                    break
                try:
                    self.step()
                except NotReady as e:
                    self._status("waiting", str(e))
                    if "outside the client area" in str(e):
                        self.rec.variant = None       # the window changed size: locate the board again
                    self.sleep(self.cfg.notready_s)
        except InputRefused as e:
            self._status("stopped", str(e))
            self.log.event("refused", why=str(e))
        finally:
            try:
                self.clicker.release()
            finally:
                self.log.event("end", **asdict(s))
                self.log.close()
        if s.state != "stopped":
            self._status("stopped", "")
        return s

    def step(self):
        s = self.stats
        cfg = self.cfg
        img, rd = self.wait_stable()
        if rd is None:
            return
        if s.variant != rd.variant:
            s.variant = rd.variant
            self.log.event("variant", variant=rd.variant, origin=rd.origin)
        if rd.chests and not self._chest_sea and rd.variant not in ("vampire", "werewolf"):
            self._chest_sea = True
            self.log.event("mode", mode="general", variant=rd.variant, chests=[(c.r, c.c) for c in rd.chests])
        solver, deadline, rules = self._solver(rd.variant)
        board = rd.board(self._charge)
        d = solver.decide(board, deadline)
        s.solve_ms = d.ms
        if d.action is None:
            self._status("waiting", "no legal move")
            self.log.frame(f"nomove_{s.moves}", img)
            self.sleep(cfg.idle_poll_s)
            return
        self._evidence(img, force_duty=self.clock() - self._duty_t > 0.25)
        if self._duty_on:
            self._status("waiting", "Duty Report on screen")
            self.sleep(cfg.idle_poll_s)
            return
        self._status("playing", "")
        t_dec = self.clock()
        if self._verified < cfg.verify_moves:
            self._verify_target(rd, d.action)
            self._verified += 1
        aimed = self._aim(rd, d.action)
        if aimed is False:
            s.failed += 1
            if s.failed >= cfg.max_failed:
                self.rec.variant = None
                self._verified = 0
                s.failed = 0
                self._status("waiting", "the game's cursor does not follow the pointer: relocating the board")
            return
        x, y = pair_point(rd.origin, d.action, self.row_shift)
        before = self._key(rd)
        seq = cfg.evidence == "calibration" and s.moves < cfg.seq_moves
        panel = self._panel_box(rd)
        if seq:
            self.log.jpg(f"seq_{s.moves + 1:03d}_pre", self._crop(img, panel))
        on_frame = (lambda im, ms: self.log.jpg(f"seq_{s.moves + 1:03d}_{ms:05d}", self._crop(im, panel))) \
            if seq else None
        trace = []
        t_click = self.clock()
        self.clicker.click(x, y)
        self._last_pair = (d.action, d.action + 8)
        img2, rd2 = self.wait_stable(timeout_s=cfg.change_timeout_s, differs_from=before, trace=trace,
                                     ref=rd.grid, on_frame=on_frame)
        dt = self.clock() - t_click
        if rd2 is None:
            s.failed += 1
            self.log.event("no_change", action=d.action, board=rd.text(), failed=s.failed,
                           duty=self._duty_on, trace=trace)
            self.log.frame(f"nochange_{s.moves}", img2)
            if s.failed >= cfg.max_failed:
                self.rec.variant = None
                self._verified = 0            # re-verify the target mapping
                s.failed = 0
                self._status("waiting", "moves are not taking effect: relocating the board")
            return
        s.failed = 0
        s.moves += 1
        s.move_s = dt
        # chest bookkeeping from what is seen (spawns and hauls)
        hauled, spawned = chest_changes(rd.chests, rd2.chests)
        s.hauled += hauled
        if spawned:
            s.spawned += spawned
            self._charge = 0
        st = d.immediate
        if st is not None:
            s.coins += st.coins
            if not spawned:
                self._charge += st.coins
        # model agreement: deterministic prediction vs what the game showed (known cells only)
        pred = board.copy()
        apply(pred, d.action, rules, UnknownRefill())
        known = [(a, b) for a, b in zip(pred.g, rd2.grid) if a != UNKNOWN and b != UNKNOWN]
        agree = round(sum(a == b for a, b in known) / len(known), 3) if known else None
        got = self._misclick(board, rd2, d.action, rules, agree)
        if got is not None:
            self.log.event("misclick", want=d.action, got=got, prev=self._prev_action, row_shift=self.row_shift)
            if got in (d.action - 8, d.action + 8):
                self.row_shift += (d.action - got) // 8
                self._verified = 0
        self._prev_action = got if got is not None else d.action
        # overhead split (game animation vs bot waiting): the trace holds (ms after click, changed cells, unknown)
        chg = [ms for ms, n, _u in trace if n > 0]
        prev_n, last_change = None, None
        for ms, n, u in trace:
            if prev_n is not None and n != prev_n:
                last_change = ms
            prev_n = n
        timing = {"aim_ms": round((t_click - t_dec) * 1000), "react_ms": chg[0] if chg else None,
                  "anim_ms": last_change, "wait_ms": round(dt * 1000 - last_change) if last_change else None}
        self.log.event("move", n=s.moves, action=d.action, value=round(d.value, 2), ms=round(d.ms, 1),
                       evaluated=d.evaluated, move_s=round(dt, 3), coins=st.coins if st else None, **timing,
                       mode=getattr(solver, "mode", None), repeats=getattr(solver, "repeats", 0),
                       chests=[(c.r, c.c) for c in rd2.chests], hauled=s.hauled, agree=agree,
                       board=rd.text(), after=rd2.text(), pred=pred.text(), trace=trace)
        self.on_status(s)
