"""Treasure Haul rules engine and game simulator.

Board: 8 columns x 8 rows, flat list of 64 ints, index r*8+c, row 0 at the top.
Gravity is UPWARD (pieces float toward row 0, new pieces enter from the bottom).
Labels in MECHANICS.md: [DOC] official docs, [WIKI] YPPedia, [ASSET] client media, [HYP] assumption.
"""
from __future__ import annotations

import random
from dataclasses import dataclass, field

W = H = 8
N = W * H
COINS = (0, 1, 2, 3)
RUBY, EMERALD, CHEST, EMPTY, UNKNOWN = 4, 5, 6, 7, 8
GEMS = (RUBY, EMERALD)
CHAR = "0123RE#.?"          # text format, one char per cell
CODE = {ch: i for i, ch in enumerate(CHAR)}

# Precomputed gem patterns: cells cleared by a gem at index i (the gem's own cell included).
_PLUS = []
_XPAT = []
for _i in range(N):
    _r, _c = divmod(_i, W)
    _PLUS.append(tuple(sorted({_r * W + k for k in range(W)} | {k * W + _c for k in range(H)})))
    _x = set()
    for _dr, _dc in ((1, 1), (1, -1), (-1, 1), (-1, -1)):
        rr, cc = _r, _c
        while 0 <= rr < H and 0 <= cc < W:
            _x.add(rr * W + cc)
            rr += _dr
            cc += _dc
    _XPAT.append(tuple(sorted(_x)))
PATTERN = {RUBY: _PLUS, EMERALD: _XPAT}


@dataclass
class Rules:
    """Rule switches for unverified mechanics (defaults = current best hypothesis)."""
    max_chests: int = 2            # Vampire lair: up to two at once [WIKI]; ordinary chest seas: assume 1
    # Chest spawn [VIDEO ucqDOO69Jx4 80.4 s and 114.5 s]: a clear wave that removes a 2x2 square lets a
    # chest enter from the bottom of that square's two columns (leftmost square) and float up.
    # Throttle: at least `chest_charge` coins cleared since the previous spawn [HYP, player guides], and a
    # chance per eligible hole (Atlantis 0.4 without Atlantean Spoils, ~1 with it [VIDEO bNcmyfXYPoY]).
    chest_charge: int = 0          # 0 = chests disabled
    chest_rate: float = 1.0        # chance that an eligible 2x2 clear spawns (1 = deterministic)
    gem_rate: float = 0.025        # chance that a refilled piece is a gem. [VIDEO bNcmyfXYPoY: ~81 new gems for
                                   # 2335 (lower bound) to ~3500 cleared coins, 1.9 gems on the board on average
                                   # vs 0.4 in the simulator at the old 0.012; big clears made no extra gems.]
    refill_nomatch: float = 1.0    # chance that a refilled coin is drawn again when it would complete a run.
                                   # [VIDEO bNcmyfXYPoY, pWjURAiU15Q: 78-80% of expert clears match the
                                   # known-cells prediction (>= 0.9 agreement) and one-wave clears end in ~0.3 s,
                                   # so at most ~20% cascade through new pieces; uniform refills (0.0) gave 63%,
                                   # 1.0 gives 18% (later waves can still match after pieces shift).]
    gem_click: bool = True         # a gem in the target pair fires when clicked [DOC]
    gems_hit_chests: bool = False  # gem lines pass over chests without destroying them [HYP]


@dataclass
class Chest:
    r: int
    c: int
    kind: int = 0

    def cells(self):
        b = self.r * W + self.c
        return (b, b + 1, b + W, b + W + 1)


@dataclass
class Board:
    g: list
    chests: list = field(default_factory=list)
    charge: int = 0                # coins cleared since the last chest spawn (tracked, not visible)

    def copy(self) -> "Board":
        return Board(self.g[:], [Chest(ch.r, ch.c, ch.kind) for ch in self.chests], self.charge)

    # ---- text format: 8 lines of 8 chars; chests as '#' blocks (2x2, anchored top-left) ----
    @classmethod
    def parse(cls, text: str) -> "Board":
        rows = [ln.strip() for ln in text.strip().splitlines() if ln.strip()]
        assert len(rows) == H and all(len(r) == W for r in rows), "need 8 rows of 8"
        g = [CODE[ch] for row in rows for ch in row]
        chests, seen = [], set()
        for i, v in enumerate(g):
            if v == CHEST and i not in seen:
                r, c = divmod(i, W)
                ch = Chest(r, c)
                assert c + 1 < W and r + 1 < H and all(g[k] == CHEST for k in ch.cells()), f"bad chest at {r},{c}"
                seen.update(ch.cells())
                chests.append(ch)
        return cls(g, chests)

    def text(self) -> str:
        return "\n".join("".join(CHAR[v] for v in self.g[r * W:(r + 1) * W]) for r in range(H))

    def key(self):
        return tuple(self.g)


# ------------------------------------------------------------------------------------------------
# Core mechanics
# ------------------------------------------------------------------------------------------------

def find_matches(g) -> list:
    """Indices of coins in horizontal/vertical runs of >= 3 identical coins. Gems never match [HYP]."""
    out = []
    for r in range(H):
        b = r * W
        c = 0
        while c < W - 2:
            v = g[b + c]
            if v < 4 and g[b + c + 1] == v and g[b + c + 2] == v:
                e = c + 3
                while e < W and g[b + e] == v:
                    e += 1
                out.extend(range(b + c, b + e))
                c = e
            else:
                c += 1
    for c in range(W):
        r = 0
        while r < H - 2:
            i = r * W + c
            v = g[i]
            if v < 4 and g[i + W] == v and g[i + 2 * W] == v:
                e = r + 3
                while e < H and g[e * W + c] == v:
                    e += 1
                out.extend(range(i, e * W + c, W))
                r = e
            else:
                r += 1
    return out


def has_match_at(g, i) -> bool:
    """True if cell i is part of a 3-run (fast local check)."""
    v = g[i]
    if v >= 4:
        return False
    r, c = divmod(i, W)
    n = 1
    k = c - 1
    while k >= 0 and g[r * W + k] == v:
        n += 1
        k -= 1
    k = c + 1
    while k < W and g[r * W + k] == v:
        n += 1
        k += 1
    if n >= 3:
        return True
    n = 1
    k = r - 1
    while k >= 0 and g[k * W + c] == v:
        n += 1
        k -= 1
    k = r + 1
    while k < H and g[k * W + c] == v:
        n += 1
        k += 1
    return n >= 3


def gem_blast(g, start: int, rules: Rules) -> set:
    """Cells cleared by firing the gem at `start`, chaining through other gems [DOC]."""
    cleared = set()
    todo = [start]
    fired = set()
    while todo:
        i = todo.pop()
        if i in fired:
            continue
        fired.add(i)
        for k in PATTERN[g[i]][i]:
            v = g[k]
            if v == CHEST and not rules.gems_hit_chests:
                continue
            if v == EMPTY:
                continue
            cleared.add(k)
            if v in GEMS and k not in fired:
                todo.append(k)
    return cleared


def settle(b: Board) -> int:
    """Upward gravity with rigid 2x2 chests. Returns the number of chests hauled (reached row 0)."""
    g = b.g
    hauled = 0
    while True:
        changed = False
        for c in range(W):
            w = 0
            for r in range(H):
                i = r * W + c
                v = g[i]
                if v == CHEST:
                    w = r + 1
                elif v != EMPTY:
                    if r != w:
                        g[w * W + c] = v
                        g[i] = EMPTY
                        changed = True
                    w += 1
        if b.chests:
            for ch in sorted(b.chests, key=lambda x: x.r):
                if ch.r == 0:
                    for k in ch.cells():
                        g[k] = EMPTY
                    b.chests.remove(ch)
                    hauled += 1
                    changed = True
                else:
                    a = (ch.r - 1) * W + ch.c
                    if g[a] == EMPTY and g[a + 1] == EMPTY:
                        g[a] = g[a + 1] = CHEST
                        d = (ch.r + 1) * W + ch.c
                        g[d] = g[d + 1] = EMPTY
                        ch.r -= 1
                        changed = True
        if not changed:
            return hauled


def open_bottom(g) -> list:
    """Per column, number of empty cells reachable from the bottom (these get refilled)."""
    out = []
    for c in range(W):
        k = 0
        r = H - 1
        while r >= 0 and g[r * W + c] == EMPTY:
            k += 1
            r -= 1
        out.append(k)
    return out


@dataclass
class Step:
    """Result of one player action."""
    valid: bool = True
    coins: int = 0        # coins cleared (matches and gem blasts)
    gems: int = 0         # gems fired
    waves: int = 0        # clear waves (1 = no cascade)
    hauled: int = 0       # chests hauled to the top
    spawned: int = 0      # chests spawned during refills


class Refill:
    """Source of new pieces from the bottom. Deterministic search uses UnknownRefill."""

    def fill(self, b: Board, rules: Rules, step: Step):  # pragma: no cover - interface
        raise NotImplementedError


class UnknownRefill(Refill):
    random_spawn = False

    def fill(self, b, rules, step):
        g = b.g
        for c, k in enumerate(open_bottom(g)):
            for r in range(H - k, H):
                g[r * W + c] = UNKNOWN


class RandomRefill(Refill):
    random_spawn = True

    def __init__(self, rng: random.Random, ncolors: int = 4):
        self.rng = rng
        self.ncolors = ncolors

    def piece(self, rules):
        rng = self.rng
        if rules.gem_rate and rng.random() < rules.gem_rate:
            return RUBY if rng.random() < 0.5 else EMERALD
        return rng.randrange(self.ncolors)

    def fill(self, b, rules, step):
        g = b.g
        ob = open_bottom(g)
        q = rules.refill_nomatch
        for c, k in enumerate(ob):
            for r in range(H - k, H):
                i = r * W + c
                g[i] = self.piece(rules)
                # the last-filled cell of any new run sees the others, so a sequential check finds every one
                if q and g[i] < 4 and has_match_at(g, i) and self.rng.random() < q:
                    for _ in range(8):
                        g[i] = self.rng.randrange(self.ncolors)
                        if not has_match_at(g, i):
                            break


def spawn_square(removed, g=None):
    """Leftmost (then highest) 2x2 square fully inside the removed set, as (r, c), or None."""
    rs = set(removed)
    best = None
    for i in rs:
        r, c = divmod(i, W)
        if c < W - 1 and r < H - 1 and (i + 1) in rs and (i + W) in rs and (i + W + 1) in rs:
            # the last square in row-major order (lowest, then rightmost) [LIVE v0.2.0 vampire move 1:
            # squares at (0,1), (0,2), (4,2); the chest entered in columns 2-3, not the leftmost 1-2; one case, HYP]
            if best is None or (r, c) > best:
                best = (r, c)
    return best


def try_spawn(b: Board, removed, rules: Rules, refill: Refill, step: Step):
    """Chest spawn after a clear wave (call after settle, before refill)."""
    if not rules.chest_charge or len(b.chests) >= rules.max_chests or b.charge < rules.chest_charge:
        return
    sq = spawn_square(removed)
    if sq is None:
        return
    if rules.chest_rate < 1.0 and getattr(refill, "random_spawn", False):
        if refill.rng.random() >= rules.chest_rate:
            return
    c = sq[1]
    g = b.g
    ob = open_bottom(g)
    if ob[c] < 2 or ob[c + 1] < 2:
        return
    kind = refill.rng.randrange(3) if getattr(refill, "random_spawn", False) else 0
    ch = Chest(H - 2, c, kind)
    for k in ch.cells():
        g[k] = CHEST
    b.chests.append(ch)
    b.charge = 0
    step.spawned += 1
    step.hauled += settle(b)


def resolve(b: Board, removed, rules: Rules, refill: Refill, step: Step):
    """Clear `removed`, then settle/spawn/refill/cascade until stable. Mutates b and step."""
    g = b.g
    while removed:
        step.waves += 1
        n = 0
        for i in removed:
            if g[i] < 4:
                n += 1
            g[i] = EMPTY
        step.coins += n
        b.charge += n
        step.hauled += settle(b)
        try_spawn(b, removed, rules, refill, step)
        refill.fill(b, rules, step)
        removed = find_matches(g)
    return step


def legal_actions(g, rules: Rules = None):
    """Actions as (top_index) of the target pair (top cell r, bottom r+1, same column).
    Swap: both coins and different. Gem fire: pair contains exactly one gem (the other a coin/unknown)."""
    acts = []
    for i in range(N - W):
        a, bb = g[i], g[i + W]
        if a < 4 and bb < 4:
            if a != bb:
                acts.append(i)
        elif (a in GEMS) != (bb in GEMS) and (a in GEMS or bb in GEMS):
            other = bb if a in GEMS else a
            if other < 4 or other == UNKNOWN:
                acts.append(i)
    return acts


def apply(b: Board, i: int, rules: Rules, refill: Refill) -> Step:
    """Apply the action on target pair (i, i+8). Mutates b."""
    g = b.g
    a, bb = g[i], g[i + W]
    step = Step()
    if a in GEMS or bb in GEMS:
        gi = i if a in GEMS else i + W
        if not rules.gem_click:
            step.valid = False
            return step
        cleared = gem_blast(g, gi, rules)
        step.gems = sum(1 for k in cleared if g[k] in GEMS)
        resolve(b, list(cleared), rules, refill, step)
        return step
    if a >= 4 or bb >= 4 or a == bb:
        step.valid = False
        return step
    g[i], g[i + W] = bb, a
    removed = find_matches(g)
    if removed:
        resolve(b, removed, rules, refill, step)
    return step


def gen_board(rng: random.Random, rules: Rules = None, ncolors: int = 4, chests=()) -> Board:
    """Random 8x8 board with no initial matches (and optional chests given as (r, c))."""
    rules = rules or Rules()
    g = [EMPTY] * N
    b = Board(g)
    for r, c in chests:
        ch = Chest(r, c)
        for k in ch.cells():
            g[k] = CHEST
        b.chests.append(ch)
    for i in range(N):
        if g[i] != EMPTY:
            continue
        for _ in range(50):
            g[i] = rng.randrange(ncolors)
            if not has_match_at(g, i):
                break
    return b


# ------------------------------------------------------------------------------------------------
# Game simulator with a time model
# ------------------------------------------------------------------------------------------------

@dataclass
class TimeModel:
    """Seconds per action. Measured on [VIDEO ucqDOO69Jx4 80.2-84.0 s] (frame-by-frame, 30 fps): swap
    animation ~0.17 s, cascade waves every 0.20-0.27 s, haul ~0.2 s. think = the bot's capture, three
    stable reads and solve. Live sessions refine these (runs/ move traces)."""
    think: float = 0.15      # capture + stable reads + recognition + solve (bot)
    act: float = 0.17        # click + swap animation
    wave: float = 0.25       # one clear wave (clear animation + pieces floating up)
    haul: float = 0.2        # chest hauled animation
    idle_swap: float = 0.17  # swap with no match (swap animation only)
    clear: float = 0.0       # fixed extra time of any clearing move (coins flying off, text overlays)

    def cost(self, st: Step) -> float:
        if not st.valid:
            return self.think
        t = self.think + self.act
        t += self.clear + self.wave * st.waves if st.waves else self.idle_swap
        t += self.haul * st.hauled
        return t


# The bot's own loop measured live (Atlantis, ordinary art, v0.2.0, 17 moves): an idle swap took 0.41 s,
# a clearing move 1.07 s + 0.24 s per predicted wave (stable reads, coins flying off, "Ching!" overlays).
LIVE_TM = TimeModel(think=0.15, act=0.15, idle_swap=0.11, clear=0.53, wave=0.24, haul=0.3)
# Game animation only, from an expert recording [VIDEO ucqDOO69Jx4] (no bot overhead).
VIDEO_TM = TimeModel()
# Projection for the streamlined runtime of 0.4 [HYP until a live session measures it]: two 20 ms
# reads of a settled board instead of three 30 ms reads, no fixed wait for overlays once the board is
# settled, and an immediate click when the game's cursor is not visible. Animation as recorded: an expert's
# idle swap shows within 0.1-0.2 s and a one-wave clear within ~0.3-0.7 s [VIDEO bNcmyfXYPoY].
STREAM_TM = TimeModel(think=0.12, act=0.12, idle_swap=0.11, clear=0.30, wave=0.24, haul=0.3)


@dataclass
class Variant:
    name: str
    rules: Rules
    duration: float          # seconds of play per session / benchmark episode
    objective: str           # "chests" (Vampire strategy), "general" (General with chests), "haul" (no chests)


VARIANTS = {
    # Plain wrecks, flotillas, blockades: no chests [WIKI]. Episode length for benchmarking only.
    "ordinary": Variant("ordinary", Rules(max_chests=0), 180.0, "haul"),
    # Atlantis / Haunted Seas: chests appear sporadically [WIKI]; 1 at a time [VIDEO bNcmyfXYPoY: never 2].
    # Throttle [VIDEO bNcmyfXYPoY, 11 min, 39 hauls]: without Atlantean Spoils 8 of 20 clear waves with a 2x2
    # hole and a free slot spawned, and neither coins (36 spawned, 102 did not) nor time since the last
    # chest separates them: a chance per hole. With Spoils ("chests spawn predictably when a 2x2 hole is
    # made", video description) 18 of 20 spawned. The old 40-coin charge is `--rule chest_charge=40
    # --rule chest_rate=1` (kept as a robustness alternative).
    "atlantis": Variant("atlantis", Rules(max_chests=1, chest_charge=1, chest_rate=0.4), 180.0, "general"),
    "atlantis_spoils": Variant("atlantis_spoils", Rules(max_chests=1, chest_charge=1, chest_rate=1.0), 180.0,
                               "general"),
    # Vampire lair: up to 2 chests [WIKI], scored on chests only [WIKI]; ~2 min rounds [VIDEO]; throttle [HYP].
    "vampire": Variant("vampire", Rules(max_chests=2, chest_charge=15), 120.0, "chests"),
}


class Game:
    """Full random game for offline evaluation of policies."""

    def __init__(self, variant: Variant, seed: int, time_model: TimeModel = None):
        self.v = variant
        self.rules = variant.rules
        self.rng = random.Random(seed)
        self.refill = RandomRefill(self.rng)
        self.board = gen_board(self.rng, self.rules)
        self.tm = time_model or TimeModel()
        self.t = 0.0
        self.coins = self.hauled = self.moves = self.gems = self.spawned = 0
        self.max_wave = 0
        self.chest_life = []      # seconds from spawn to haul
        self.chest_moves = []     # moves from spawn to haul
        self._born = {}
        self.chest_log = []       # per chest: [spawn column, spawn t, haul t or None, spawn move, haul move]
        self._log = {}
        self.t_chest = 0.0        # seconds with a chest on the board
        self.t_unrelated = 0.0    # ... spent on moves that neither raised, hauled nor thinned a chest's stacks
        self.n_chest_moves = 0    # moves made while a chest was on the board
        self.n_unrel_clears = 0   # ... of which clearing moves that left the chest work unchanged (General
                                  # strategy check; expert Atlantis: 0.20 of transitions [VIDEO bNcmyfXYPoY])
        self._register()

    def _above(self):
        g = self.board.g
        return sum(1 for ch in self.board.chests for x in (ch.c, ch.c + 1) for r in range(ch.r)
                   if g[r * W + x] != EMPTY) + sum(ch.r for ch in self.board.chests)

    def _register(self):
        for ch in self.board.chests:
            if id(ch) not in self._born:
                self._born[id(ch)] = (self.t, self.moves)
                rec = [ch.c, round(self.t, 2), None, self.moves, None]
                self.chest_log.append(rec)
                self._log[id(ch)] = rec

    def step(self, i: int) -> Step:
        before = {id(ch) for ch in self.board.chests}
        had = bool(before)
        work = self._above() if had else 0
        st = apply(self.board, i, self.rules, self.refill)
        dt = self.tm.cost(st)
        self.t += dt
        if had:
            self.t_chest += dt
            self.n_chest_moves += 1
            if not st.hauled and self._above() >= work:
                self.t_unrelated += dt
                if st.coins:
                    self.n_unrel_clears += 1
        self.moves += 1
        self.coins += st.coins
        self.hauled += st.hauled
        self.gems += st.gems
        self.spawned += st.spawned
        self.max_wave = max(self.max_wave, st.waves)
        now = {id(ch) for ch in self.board.chests}
        for k in before - now:
            t0, m0 = self._born.pop(k, (self.t, self.moves))
            self.chest_life.append(self.t - t0)
            self.chest_moves.append(self.moves - m0)
            rec = self._log.pop(k, None)
            if rec is not None:
                rec[2], rec[4] = round(self.t, 2), self.moves
        self._register()
        return st

    def done(self) -> bool:
        return self.t >= self.v.duration

    def summary(self) -> dict:
        return {"t": round(self.t, 2), "moves": self.moves, "coins": self.coins, "hauled": self.hauled,
                "spawned": self.spawned, "gems": self.gems, "max_wave": self.max_wave,
                "coins_per_min": round(60 * self.coins / max(self.t, 1e-9), 1),
                "chests_per_min": round(60 * self.hauled / max(self.t, 1e-9), 2),
                "unrelated_share": round(self.t_unrelated / self.t_chest, 3) if self.t_chest else None,
                "unrel_clear_share": round(self.n_unrel_clears / self.n_chest_moves, 3) if self.n_chest_moves else None,
                "chest_life": round(sum(self.chest_life) / len(self.chest_life), 1) if self.chest_life else None,
                "chest_moves": round(sum(self.chest_moves) / len(self.chest_moves), 1) if self.chest_moves else None,
                # chests still on the board at the end that have been there over 40 s (stuck / deadlocked)
                "stuck_end": sum(1 for ch in self.board.chests
                                 if self.t - self._born.get(id(ch), (self.t, 0))[0] > 40.0)}
