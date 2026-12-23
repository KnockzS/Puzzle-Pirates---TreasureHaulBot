"""Move search for Treasure Haul.

Objectives
- "chests" (Vampire lair, scored on chests only [WIKI]): haul as many chests as possible per session.
- "haul"   (ordinary, Atlantis, Haunted Seas): treasure rate = coins cleared per second, plus chests.

Search: every legal action (vertical swap or gem fire) is resolved deterministically with unknown
refills; the best follow-up matching action is added with a discount (finds setup swaps).
Every action is charged rho * its expected duration (average-reward criterion), so slow cascades
and idle setup swaps are compared with fast plain matches on a per-second basis.
"""
from __future__ import annotations

import collections
import random
import time
from dataclasses import dataclass, field

from .chestplan import chest_costs, extract_cost, hopeless, spawn_cost
from .engine import (CHEST, EMPTY, GEMS, H, RUBY, UNKNOWN, W, Board, Rules, Step, TimeModel,
                     UnknownRefill, apply, legal_actions)

_UNK = UnknownRefill()
_CENTER = [0.55, 0.75, 0.9, 1.0, 1.0, 0.9, 0.75, 0.55]   # chest-spawn desirability by column


@dataclass
class Params:
    objective: str = "chests"
    max_chests: int = 2
    # rewards
    coin: float = 1.0              # per coin cleared (haul objective)
    coin_chest_mode: float = 0.3   # per coin while a chest slot is free (spawn charge, x centrality)
    coin_flow: float = 0.15        # per coin always in chest mode (keeps refills and gems coming)
    haul: float = 60.0             # per chest hauled
    chest_base: float = 0.6        # fraction of `haul` credited while a chest is on the board
    above: float = 2.5             # per piece remaining above a chest (both columns summed)
    height: float = 1.5            # per row of chest height (max of its two columns)
    overlap: float = 30.0          # two chests sharing a column
    stuck: float = 6.0             # piece above a chest that no run can clear (x4 if no gem reaches it)
    gem_keep: float = 1.0          # option value of a gem on the board (chests objective)
    idle: float = 0.3              # extra charge for an action that clears nothing
    gem_keep_haul: float = 0.0
    refill_bonus: float = 0.12     # expected random cascade value per refilled cell (haul objective)
    follow: float = 0.85           # discount per extra ply of lookahead
    rho: float = 3.0               # value per second charged against action duration
    depth: int = 3
    spawn_depth: int = 0           # search depth while no chest is on the board (0 = depth): the evaluation is
                                   # cheap then, and spawn setups (two stacked runs) take 2-4 moves [VIDEO]
    beam: int = 8
    local_beam: int = 0            # [closed in 0.2 dev: +0.9 on seeds 0-15, -0.1 on 16-47] extra beam slots for moves near a chest's stacks (extraction setups)
    # goal-directed chest mode (thbot/chestplan.py): chests on the board are valued by the estimated moves
    # still needed to haul them, so setup swaps count; time is charged at the chest-cycle rate
    goal: int = 0
    spm: float = 1.0               # seconds per estimated extraction move
    kappa: float = 2.0             # estimated moves per further layer of a stack
    unk_pen: float = 1.0           # extra moves when a needed colour must come from unknown refills (1.0: least
                                   # bias against real refills; 3.0 made every clear look 6 moves worse [SIM])
    w_pieces: float = 1.0          # progress credit per piece removed from above a chest (the estimate is
                                   # optimistic, so without it a real removal can look worse than idling)
    piece_credit: int = 0          # 3: as 2, each piece counted once (stacked chests own the pieces between);
                                   # 2: credit a spawn with the pieces above the new chest (cancels the state
                                   # charge once); 1: give that credit per piece actually removed (transition reward) instead
                                   # of charging every piece above a chest in the state value: the state term
                                   # also charged a fresh chest ~12 moves for its full stacks, so spawning a
                                   # live chest (estimate 14-17) rated worse than no chest on the expert's boards
                                   # [VIDEO SfTsyytIeN4: 11 spawns the expert took, 0 the solver took]
    bank: float = 20.0             # goal mode, in moves: a chest on the board is worth this many moves of a
                                   # fresh chest's extraction (typical fresh estimate 17-25 [SIM 0.3 dev])
    s0: float = 6.0                # goal mode, in moves: expected wait for a spawn while a chest slot is empty
    edge: tuple = (10.0, 6.0, 1.0, 0.0, 1.0, 6.0, 10.0)
                                   # goal mode, in moves, by chest column while its outer stack holds pieces:
                                   # edge chests stall (life 33-46 s vs 11-20 s central, 16 seeds), because the
                                   # outer stack can only leave through runs with the inner one
    cycle_pen: float = 6.0         # per earlier visit, for an idle line that returns to a board already played
                                   # from (longer cycles than the immediate undo the old guard caught)
    spawn_risk: float = 0.0        # goal mode, moves: expected cost of a chest spawned blind by a cascade of unknown
                                   # refills while a slot is open and the charge is met (85% of those were dead
                                   # [SIM 0.3 dev, vampire seeds 0-11]); 0 = off. Closed experiment: 9.5
                                   # gave 5.41 hauls vs 5.88 without (seeds 100-131, live timing)
    risk_k0: float = 5.0           # P(blind spawn) = clip((unknown cells - k0) * slope, 0, cap) [SIM, same runs:
    risk_slope: float = 0.018      # 0.05 at 6-8 unknown cells, 0.20 at 12-14, 0.33 at 18-20]
    risk_cap: float = 0.5
    charge_need: int = 15          # the variant's chest_charge (set by the solver from its rules)
    dead_slot: float = 14.0        # goal mode: a gem-dependent or stacked chest costs s0 + this (worse than empty)
    second: float = 0.6            # goal mode: weight of the other live chests' extraction estimates
    fish_rho: float = 0.8          # no live chest and no free slot (deadlock until a gem comes): time is worth
    fish_coin: float = 0.6         # little, and every coin cleared is a refill that may bring a gem
    fish_free: int = 0             # 1: fish also when a slot is free but every chest on the board is gem-dependent
                                   # [closed in 0.4 dev: 8.08 and 16/24 Frenetic vs 8.79 and 20/24 without, seeds 200-223]
    coin_hard: float = 0.3         # extra credit per coin while the chest is gem-dependent (estimate >= hard_e)
    w_spawn: float = 0.0           # closed experiment: central-spawn setup estimate (354 us a call, scores 2.0 on
                                   # almost every board: no signal beyond what the 3-move search already sees)
    hard_e: float = 18.0
    dead_cost: float = 30.0        # moves charged for a gem-dependent chest
    stag_cap: float = 4.0
    stall_fish: int = 0            # this many decisions without extraction progress: play fish mode (0 = off)
    stagnate: float = 1.0          # estimated moves added per decision the chest configuration stays the same
                                   # (real-time search learning: waiting must not look free)
    rescue: int = 1                # last-piece rescue planner for one-sided chests (0 = off)
    rescue_depth: int = 3
    extract_eval: int = 0          # [closed in 0.3 dev: no gain alone or with rescue] 1: structural extraction terms (balance, one-sided stacks, sealed sides,
                                   # adjacency) instead of the per-piece dead check [SIM stuck-chest study]
    onesided: float = 6.0          # per piece left in one stack while the other stack is empty
    sealed: float = 3.0            # multiplier when that piece has no outer run window and no colour triple
    adjacent: float = 10.0         # two chests two columns apart (each loses a free side column)
    dead_check: int = 0            # 0: any 3-cell row segment counts as clearable; 1: needs swappable cells
                                   # [closed in 0.2 dev: 1 scored 3.34-3.44 vs 3.81 on seeds 16-47]


def params_for(objective: str, max_chests: int = 2) -> Params:
    """Two strategies on one engine:
    * Vampire, "chests": the lair is scored on chests only [WIKI]; coins are only a means (spawn charge,
      refills, gems).
    * General, "general" (Atlantis / Haunted Seas, ordinary art once a chest is seen): duty performance is
      the rate and value of treasure [WIKI], and chests carry most of the booty [WIKI], so coins keep their
      full value while chests are extracted by the same goal-directed estimate; "haul" is the same strategy
      where no chest can come (wrecks, flotillas, blockades).
    "chestsea" is the chest-first objective of 0.3.0 (coins at 0.3), kept for comparison."""
    if objective == "chests":
        # beam 16 at a 300 ms budget: 9.54 chests and 21/24 Frenetic vs 8.08 and 15/24 at beam 8 / 150 ms,
        # with the extra thinking time charged [SIM 0.4 dev, seeds 200-223]; depth 4 at 500 ms was worse.
        # 0.5: spawn credit (the strong player spawns at once as often as this, 0.4 half as often) and the stall
        # breaker: 10.15 chests and 35/40 Frenetic vs 8.43 and 30/40 for 0.4 [SIM 0.5 dev, seeds 200-239]
        return Params(objective="chests", max_chests=max_chests, goal=1, rho=2.5, rescue=0, haul=90.0, beam=16,
                      piece_credit=2, stall_fish=8)
    if objective == "general":
        # 0.5: spawn credit, as in the lair: Atlantis 9.25 chests vs 8.04 (2% fewer coins) [SIM 0.5 dev, 200-223]
        return Params(objective="general", max_chests=max_chests, goal=1, rescue=0, coin=0.6, coin_flow=0.3,
                      haul=90.0, rho=2.5, coin_chest_mode=0.3, gem_keep=1.0, piece_credit=2)
    if objective == "chestsea":
        return Params(objective="chests", max_chests=max_chests, goal=1, rho=2.5, rescue=0, coin_flow=0.3,
                      haul=90.0)
    return Params(objective="haul", max_chests=max_chests, haul=40.0, above=1.5, height=1.0,
                  stuck=2.0, rho=4.0)


# chest worth by the number of free (swappable) columns within two columns on its left/right side:
# the fixed stacks above a chest clear through row runs that need free neighbours [VIDEO 83.0 s]
_FLEX = {(2, 2): 1.0, (2, 1): 0.85, (1, 2): 0.85, (1, 1): 0.55, (2, 0): 0.45, (0, 2): 0.45,
         (1, 0): 0.3, (0, 1): 0.3, (0, 0): 0.15}


def _flex(c, chest_cols) -> float:
    left = sum(1 for x in (c - 1, c - 2) if 0 <= x < W and x not in chest_cols)
    right = sum(1 for x in (c + 2, c + 3) if 0 <= x < W and x not in chest_cols)
    return _FLEX[(left, right)]


def _seg_len(g, r, x) -> int:
    """Length of the run of matchable cells (coins/gems/unknown) in row r through column x."""
    b = r * W
    n = 1
    k = x - 1
    while k >= 0 and g[b + k] not in (EMPTY, CHEST):
        n += 1
        k -= 1
    k = x + 1
    while k < W and g[b + k] not in (EMPTY, CHEST):
        n += 1
        k += 1
    return n


def _mutable(g, r, x) -> bool:
    """A coin that a vertical swap can replace: it has a piece directly above or below it."""
    if g[r * W + x] >= 4:
        return False
    return (r > 0 and g[(r - 1) * W + x] < 6) or (r < H - 1 and g[(r + 1) * W + x] < 6)


def _row_run_possible(g, r, x) -> bool:
    """Some 3-window in row r through column x could become a run of g[r][x]'s colour: every other cell
    already has that colour or can be swapped (fixed single pieces above chests cannot)."""
    col = g[r * W + x]
    for x0 in range(max(x - 2, 0), min(x, W - 3) + 1):
        ok = True
        for k in range(x0, x0 + 3):
            if k == x:
                continue
            v = g[r * W + k]
            if v == col:
                continue
            if v in (EMPTY, CHEST) or not _mutable(g, r, k):
                ok = False
                break
        if ok:
            return True
    return False


def _gem_reaches(g, gems, r, x) -> bool:
    for gi, gv in gems:
        gr, gc = divmod(gi, W)
        if gv == RUBY:
            if gr == r or gc == x:
                return True
        elif abs(gr - r) == abs(gc - x):
            return True
    return False


def _free_col(g, x, chest_cols, row) -> bool:
    """Column x can supply run cells at `row`: on the board, not a chest stack, not empty there."""
    return 0 <= x < W and x not in chest_cols and g[row * W + x] < 6


def _chest_value_struct(b: Board, p: Params) -> float:
    """Extraction-structure evaluation. A chest rises only when BOTH of its stacks have a free cell above
    it, and an empty stack cell breaks every row run on that side: experts clear row 0 across both
    columns [VIDEO ucqDOO69Jx4 81.7-84.0 s]. Deadlocks seen in simulation were one-sided stacks, sides
    sealed by the edge or another chest, and chests side by side [SIM seeds 0, 1, 4, 6]."""
    g = b.g
    v = 0.0
    chest_cols = {x for ch in b.chests for x in (ch.c, ch.c + 1)}
    for ch in b.chests:
        r, c = ch.r, ch.c
        v += p.chest_base * p.haul * _flex(c, chest_cols)
        a0 = sum(1 for rr in range(r) if g[rr * W + c] != EMPTY)
        a1 = sum(1 for rr in range(r) if g[rr * W + c + 1] != EMPTY)
        v -= p.above * (a0 + a1) + p.height * max(a0, a1)
        if a0 and a1:
            v -= 0.5 * p.above * abs(a0 - a1)
        elif a0 or a1:
            # one-sided: the remaining stack clears only through the outer window or a colour triple
            x, step = (c, -1) if a0 else (c + 1, 1)
            n = a0 or a1
            cnt = [0] * 9
            for rr in range(n):
                cnt[g[rr * W + x]] += 1
            pen = 0.0
            for rr in range(n):
                gv = g[rr * W + x]
                if gv >= 4:
                    continue
                outer = _free_col(g, x + step, chest_cols, rr) and _free_col(g, x + 2 * step, chest_cols, rr)
                pen += p.onesided * (1.0 if (outer or cnt[gv] >= 3) else p.sealed)
            v -= pen
        if a0 or a1:
            # both outer sides sealed (edge or another chest): row runs through the stacks are impossible
            left = c - 1 >= 0 and (c - 1) not in chest_cols
            right = c + 2 < W and (c + 2) not in chest_cols
            if not left and not right:
                v -= p.onesided * p.sealed * (a0 + a1) * 0.5
    if len(b.chests) == 2:
        d = abs(b.chests[0].c - b.chests[1].c)
        if d <= 1:
            v -= p.overlap
        elif d == 2:
            v -= p.adjacent
    return v


def _chest_value(b: Board, p: Params) -> float:
    """Static evaluation of chests on the board: banked part of the haul value minus remaining work."""
    if p.extract_eval:
        return _chest_value_struct(b, p)
    g = b.g
    v = 0.0
    gems = None
    cols = {x for ch in b.chests for x in (ch.c, ch.c + 1)}
    for ch in b.chests:
        r, c = ch.r, ch.c
        v += p.chest_base * p.haul * _flex(c, cols)
        a0 = a1 = 0
        for rr in range(r):
            if g[rr * W + c] != EMPTY:
                a0 += 1
            if g[rr * W + c + 1] != EMPTY:
                a1 += 1
        v -= p.above * (a0 + a1) + p.height * max(a0, a1) + 0.5 * p.above * abs(a0 - a1)
        if a0 + a1 == 0:
            continue
        # pieces that no run can ever clear: no 3-cell row segment through them and fewer than three
        # of their colour in their column stack (stacks above a chest never refill)
        for x, ax in ((c, a0), (c + 1, a1)):
            if ax == 0:
                continue
            cnt = [0] * 9
            for rr in range(r):
                cnt[g[rr * W + x]] += 1
            for rr in range(r):
                gv = g[rr * W + x]
                if gv >= 4:          # gems fire on click; empty/unknown are not blockers
                    continue
                if cnt[gv] >= 3 or (p.dead_check == 0 and _seg_len(g, rr, x) >= 3) or \
                        (p.dead_check == 1 and _row_run_possible(g, rr, x)):
                    continue
                if gems is None:
                    gems = [(k, gk) for k, gk in enumerate(g) if gk in GEMS]
                v -= p.stuck * (1.0 if _gem_reaches(g, gems, rr, x) else 4.0)
    if len(b.chests) == 2:
        a, b2 = b.chests
        d = abs(a.c - b2.c)
        if d <= 1:
            v -= p.overlap          # one chest under the other: the lower one cannot rise until the upper
                                    # is hauled, and the shared stacks often deadlock [SIM seed 5]
    return v


def _bkey(b: Board) -> bytes:
    return bytes(b.g) + bytes(v for ch in b.chests for v in (ch.r, ch.c))


def chest_signature(b: Board):
    """Extraction progress: chest positions and how many pieces remain above each (setup swaps and
    permutations inside a stack do not count as progress)."""
    g = b.g
    return tuple((ch.r, ch.c, sum(1 for x in (ch.c, ch.c + 1) for r in range(ch.r) if g[r * W + x] != EMPTY))
                 for ch in sorted(b.chests, key=lambda o: (o.r, o.c)))


def _pieces_removed(b: Board, nb: Board) -> int:
    """Pieces that left the stacks above the chests of `b` in the move to `nb` (a chest spawned in the move
    does not count; a hauled chest's last pieces do)."""
    g, ng = b.g, nb.g
    left = 0
    for ch in b.chests:
        n0 = sum(1 for x in (ch.c, ch.c + 1) for r in range(ch.r) if g[r * W + x] != EMPTY)
        m = [o for o in nb.chests if o.c == ch.c and o.r <= ch.r]
        n1 = sum(1 for x in (ch.c, ch.c + 1) for r in range(m[0].r) if ng[r * W + x] not in (EMPTY, CHEST)) if m else 0
        if n1 < n0:
            left += n0 - n1
    return left


def _pieces_above(b: Board) -> int:
    g = b.g
    return sum(1 for ch in b.chests for x in (ch.c, ch.c + 1) for r in range(ch.r) if g[r * W + x] != EMPTY)


def _own_pieces(b: Board, ch) -> int:
    """Pieces above `ch` up to the next chest above it in each column (an upper chest's stack is its own)."""
    g = b.g
    n = 0
    for x in (ch.c, ch.c + 1):
        for r in range(ch.r - 1, -1, -1):
            v = g[r * W + x]
            if v == CHEST:
                break
            if v != EMPTY:
                n += 1
    return n


def _new_chests(b: Board, nb: Board):
    """Chests of `nb` that were not on `b` (old chests keep their column and never sink)."""
    left = collections.Counter(o.c for o in b.chests)
    new = []
    for ch in sorted(nb.chests, key=lambda o: o.r):
        if left[ch.c]:
            left[ch.c] -= 1
        else:
            new.append(ch)
    return new


def _edge(b: Board, p: Params) -> float:
    g = b.g
    t = 0.0
    for ch in b.chests:
        w = p.edge[ch.c] if ch.c < len(p.edge) else 0.0
        if not w:
            continue
        x = ch.c if ch.c < (W - 2) / 2 else ch.c + 1
        k = sum(1 for r in range(ch.r) if g[r * W + x] != EMPTY)
        t += w * min(1.0, k / 3.0)
    return t


def evaluate(b: Board, p: Params, stale=None) -> float:
    if p.goal:
        # value in moves to the next hauls: each chest banks `bank` moves, each empty slot waits `s0`
        n = len(b.chests)
        est = (max(0, p.max_chests - n)) * p.s0
        if p.spawn_risk and n < p.max_chests:
            unk = b.g.count(UNKNOWN)
            # the unseen cascade clears coins too: count about half the refills toward the charge
            if unk > p.risk_k0 and b.charge + unk // 2 >= p.charge_need:
                est += p.spawn_risk * min(p.risk_cap, (unk - p.risk_k0) * p.risk_slope)
        if p.w_spawn and n < p.max_chests:
            est += p.w_spawn * spawn_cost(b, unk_pen=p.unk_pen)
        if n:
            # slot model, per chest. A live chest banks `bank` moves and costs its own extraction estimate.
            # A gem-dependent chest (estimate >= hard_e) or one stacked under another chest is no asset: it
            # holds a slot that a live chest could use until a gem frees it, so it costs more than an empty
            # slot and earns no bank. The old whole-board sum (live + dead_cost, with the second chest at 60%)
            # made filling the last slot with a dead chest look 26 moves better [SIM 0.3 dev: 16 of 59
            # vampire spawns were foreseen into a dead state, and 71% of round time had no live chest].
            live = []
            dead = 0
            for e in chest_costs(b, p.kappa, p.unk_pen):
                if hopeless(e, p.hard_e):
                    dead += 1
                else:
                    live.append(float(e))
            live.sort()
            est += dead * (p.s0 + p.dead_slot) - len(live) * p.bank
            if live:
                est += live[0] + p.second * sum(live[1:])
            if p.piece_credit == 3:
                est += p.w_pieces * sum(_own_pieces(b, ch) for ch in b.chests)
            elif p.piece_credit != 1:
                est += p.w_pieces * _pieces_above(b)
            est += _edge(b, p)
            if stale is not None and stale[1] and chest_signature(b) == stale[0]:
                # capped: an unbounded charge made any progress look better than waiting, even into a
                # gem-only (dead) chest [SIM 0.3 dev, seeds 8-15]
                est += p.stagnate * min(stale[1], p.stag_cap)
        v = -p.rho * p.spm * est
    else:
        v = _chest_value(b, p) if b.chests else 0.0
    keep = p.gem_keep_haul if p.objective == "haul" else p.gem_keep
    if keep:
        g = b.g
        for i in range(len(g)):
            if g[i] in GEMS:
                v += keep * (1.3 if (g[i] == RUBY and i < 2 * W) else 1.0)
    return v


def reward(st: Step, before: Board, p: Params, tm: TimeModel, cleared_cols=None) -> float:
    if p.objective == "chests":
        r = p.haul * st.hauled + p.coin_flow * st.coins
        if len(before.chests) < p.max_chests and st.coins:
            r += p.coin_chest_mode * st.coins * (cleared_cols if cleared_cols is not None else 0.8)
    elif p.objective == "general":
        # General strategy: while a chest is on the board, extraction comes first and coins are a side flow
        # (`coin_flow`); with no chest to extract, coins carry their duty value (`coin`). Central clears
        # while a slot is free are worth a little more (chests spawn where 2x2 holes open [VIDEO]).
        r = (p.coin_flow if before.chests else p.coin) * st.coins + p.haul * st.hauled
        if len(before.chests) < p.max_chests and st.coins:
            r += p.coin_chest_mode * st.coins * (cleared_cols if cleared_cols is not None else 0.8)
    else:
        r = p.coin * st.coins + p.haul * st.hauled + p.refill_bonus * st.coins
    return r - p.rho * tm.cost(st)


def _cleared_centrality(before: Board, after: Board) -> float:
    """Mean column centrality of the cells that changed to refill (proxy for where chests spawn)."""
    tot = n = 0
    ag = after.g
    for i, v in enumerate(ag):
        if v == UNKNOWN and before.g[i] != UNKNOWN:
            tot += _CENTER[i % W]
            n += 1
    return tot / n if n else 0.8


def matching_actions(g) -> list:
    """Actions that clear something right away: gem fires and swaps that create a 3-run."""
    out = []
    for i in range(len(g) - W):
        a, b = g[i], g[i + W]
        if a in GEMS or b in GEMS:
            if (a in GEMS) != (b in GEMS):
                out.append(i)
            continue
        if a >= 4 or b >= 4 or a == b:
            continue
        g[i], g[i + W] = b, a
        if _local(g, i) or _local(g, i + W):
            out.append(i)
        g[i], g[i + W] = a, b
    return out


def _local(g, i) -> bool:
    v = g[i]
    r, c = divmod(i, W)
    b = r * W
    n = 1
    k = c - 1
    while k >= 0 and g[b + k] == v:
        n += 1
        k -= 1
    k = c + 1
    while k < W and g[b + k] == v:
        n += 1
        k += 1
    if n >= 3:
        return True
    n = 1
    k = i - W
    while k >= 0 and g[k] == v:
        n += 1
        k -= W
    k = i + W
    while k < len(g) and g[k] == v:
        n += 1
        k += W
    return n >= 3


@dataclass
class Decision:
    action: int | None
    value: float = 0.0
    immediate: Step | None = None
    evaluated: int = 0
    ms: float = 0.0
    ranked: list = field(default_factory=list)


class Solver:
    def __init__(self, rules: Rules, params: Params, time_model: TimeModel = None, seed: int = 0):
        self.rules = rules
        self.p = params
        if rules.chest_charge:
            params.charge_need = rules.chest_charge
        self.tm = time_model or TimeModel()
        self._undo = None
        self._rng = random.Random(seed)
        self._sig = None
        self._same = 0
        self._hist = collections.deque(maxlen=24)   # recent root boards (cycle detection)

    def _q1(self, b: Board, i: int):
        nb = b.copy()
        st = apply(nb, i, self.rules, _UNK)
        if not st.valid:
            return None
        p = self.p
        cen = _cleared_centrality(b, nb) if (p.objective != "haul" and st.coins) else None
        r = reward(st, b, p, self.tm, cen)
        if p.piece_credit == 1 and p.goal and b.chests and (st.coins or st.gems):
            r += p.rho * p.spm * p.w_pieces * _pieces_removed(b, nb)
        elif p.piece_credit == 2 and p.goal and st.spawned:
            # a new chest's full stacks are not a step back: cancel their charge in the state value once
            old = {o.c for o in b.chests}
            g = nb.g
            r += p.rho * p.spm * p.w_pieces * sum(1 for ch in nb.chests if ch.c not in old
                                                  for x in (ch.c, ch.c + 1) for rr in range(ch.r)
                                                  if g[rr * W + x] not in (EMPTY, CHEST))
        elif p.piece_credit == 3 and p.goal and st.spawned:
            # the same, with each piece counted once (a chest stacked under another owns only the pieces between)
            r += p.rho * p.spm * p.w_pieces * sum(_own_pieces(nb, ch) for ch in _new_chests(b, nb))
        return nb, st, r

    def decide(self, b: Board, deadline_ms: float = 250.0) -> Decision:
        p = self.p
        # gem-dependent chest (every extraction plan ends with a piece only a gem can clear): only refills
        # bring gems, so idle swaps make no progress at all; clears are credited per coin while it lasts
        # [SIM 0.3 dev: 803 of 1442 s spent idling on such plateaus]
        if p.goal and p.objective != "haul" and b.chests and (self.deadlocked(b) or self._stalled(b)):
            old = p.coin_flow, p.rho
            p.coin_flow, p.rho = max(old[0], p.fish_coin), p.fish_rho
            self.mode = "fish"
            try:
                return self._decide(b, deadline_ms)
            finally:
                p.coin_flow, p.rho = old
        self.mode = "extract" if b.chests else "spawn"
        return self._decide(b, deadline_ms)

    def _stalled(self, b: Board) -> bool:
        """`stall_fish` decisions in a row with no extraction progress (same chests, same piece counts): idle
        setups are not getting anywhere, so clear coins for refills that change the neighbouring columns
        [SIM 0.5 dev, vampire seed 210: 39 idle swaps in a row in front of two stacked chests]."""
        p = self.p
        if not p.stall_fish:
            return False
        same = self._same + 1 if chest_signature(b) == self._sig else 0
        return same >= p.stall_fish

    def deadlocked(self, b: Board) -> bool:
        """Every chest gem-dependent (or stacked) and no slot free for a new one (with `fish_free`, also
        with a free slot: clears bring the gems and the charge either way)."""
        p = self.p
        if len(b.chests) < p.max_chests and not p.fish_free:
            return False
        return all(hopeless(e, p.hard_e) for e in chest_costs(b, p.kappa, p.unk_pen))

    def _decide(self, b: Board, deadline_ms: float = 250.0) -> Decision:
        t0 = time.perf_counter()
        p = self.p
        acts = legal_actions(b.g, self.rules)
        if not acts:
            return Decision(None)
        if p.rescue and b.chests and p.objective == "chests":
            r = self._rescue(b, acts, t0, deadline_ms / 1000.0)
            if r is not None:
                return r
        key0 = _bkey(b)
        visits = collections.Counter(self._hist)
        self._hist.append(key0)
        self.repeats = visits[key0]           # how often this exact board was already decided on
        stale = None
        if p.goal:
            sig = chest_signature(b) if b.chests else None
            self._same = self._same + 1 if (sig is not None and sig == self._sig) else 0
            self._sig = sig
            stale = (sig, self._same)
        base = evaluate(b, p, stale)
        budget = deadline_ms / 1000.0
        # level 1: every legal action
        level = []
        n = 0
        for i in acts:
            if i == self._undo:
                continue          # never undo the previous idle swap (oscillation)
            if level and not (n & 7) and time.perf_counter() - t0 > 2 * budget:
                break             # hard cap: a slow machine or a pathological board must not freeze play
            res = self._q1(b, i)
            n += 1
            if res is None:
                continue
            nb, st, r = res
            idle = not (st.coins or st.hauled)
            cum = r - (p.idle if idle else 0.0)
            if idle and visits:
                cum -= p.cycle_pen * visits[_bkey(nb)]   # back to a board already played from: a cycle
            level.append((cum + evaluate(nb, p, stale), cum, i, nb, i if idle else None, st))
        if not level:
            return Decision(None)
        best_first = {x[2]: x[0] for x in level}
        imm = {x[2]: x[5] for x in level}
        # deeper levels: beam over the best nodes; a first action is worth its best descendant
        disc = 1.0
        max_depth = p.spawn_depth if (p.spawn_depth and not b.chests) else p.depth
        for depth in range(2, max_depth + 1):
            if time.perf_counter() - t0 > budget:
                break
            disc *= p.follow
            level.sort(key=lambda x: -x[0])
            beam, seen = [], set()
            for node in level:
                k = node[3].key()
                if k in seen:
                    continue
                seen.add(k)
                beam.append(node)
                if len(beam) >= p.beam:
                    break
            if p.local_beam and depth == 2 and b.chests:
                # setups for row runs across a chest's stacks score nothing at once: keep a few
                near = _near_chest_mask(b)
                extra = 0
                for node in level:
                    if extra >= p.local_beam:
                        break
                    if not near[node[2]]:
                        continue
                    k = node[3].key()
                    if k in seen:
                        continue
                    seen.add(k)
                    beam.append(node)
                    extra += 1
            nxt = []
            for _, cum, first, nb, undo, _st in beam:
                if time.perf_counter() - t0 > budget:
                    break
                for j in legal_actions(nb.g, self.rules):
                    if j == undo:
                        continue
                    if not (n & 7) and time.perf_counter() - t0 > budget:
                        break       # a node costs ~50 evaluations (up to ~1 ms each with the chest estimate)
                    res = self._q1(nb, j)
                    n += 1
                    if res is None:
                        continue
                    nb2, st2, r2 = res
                    idle = not (st2.coins or st2.hauled)
                    c2 = cum + disc * (r2 - (p.idle if idle else 0.0))
                    if idle and visits:
                        c2 -= disc * p.cycle_pen * visits[_bkey(nb2)]
                    v = c2 + evaluate(nb2, p, stale)
                    nxt.append((v, c2, first, nb2, j if idle else None, st2))
                    if v > best_first[first]:
                        best_first[first] = v
            level = nxt
            if not level:
                break
        ranked = sorted(best_first.items(), key=lambda kv: -kv[1])
        i, q = ranked[0]
        st = imm[i]
        idle = not (st.coins or st.hauled)
        if idle and q - base <= 0:
            # nothing worthwhile within the horizon: shake the board where it can help most
            i = self._shake(b, [a for a, s_ in imm.items() if not (s_.coins or s_.hauled)]) or i
            st = imm.get(i, st)
            idle = not (st.coins or st.hauled)
        self._undo = i if idle else None
        ms = (time.perf_counter() - t0) * 1000
        return Decision(i, q - base, st, n, ms, [(a, round(v - base, 2)) for a, v in ranked[:5]])

    def _rescue(self, b: Board, acts, t0, budget):
        """Last-piece endgame. A chest whose one stack is empty and the other holds <= 2 pieces can only
        rise through runs on the outer side (or gems): the general search rarely plans the idle setup
        swaps that needs [SIM trace: 10-20 moves stalled per chest]. Exhaustive search over outer-side
        swaps (rows 0-3, up to 3 columns out) and gem shots for the shortest sequence that raises or
        hauls the chest; play its first move."""
        p = self.p
        targets = []
        for ch in b.chests:
            a0 = sum(1 for rr in range(ch.r) if b.g[rr * W + ch.c] != EMPTY)
            a1 = sum(1 for rr in range(ch.r) if b.g[rr * W + ch.c + 1] != EMPTY)
            if (a0 == 0) != (a1 == 0) and max(a0, a1) <= 2:
                targets.append((max(a0, a1), ch))
        if not targets:
            return None
        targets.sort(key=lambda t: t[0])
        best = None
        for _, ch in targets:
            x, step = (ch.c, -1) if b.g[ch.c] != EMPTY else (ch.c + 1, 1)
            cols = {x + step * k for k in (1, 2, 3)} | {x}
            region = [i for i in acts if (i % W) in cols and i // W <= 3]
            gems = [i for i in acts if b.g[i] in GEMS or b.g[i + W] in GEMS]
            first = list(dict.fromkeys(region + gems))

            def rose(nb, st):
                if st.hauled:
                    return True
                m = [o for o in nb.chests if o.c == ch.c]
                return bool(m) and m[0].r < ch.r

            frontier = [(b, None, 0.0)]
            found = None
            for depth in range(1, p.rescue_depth + 1):
                nxt = []
                for node, f, cost in frontier:
                    cand = first if depth == 1 else [i for i in legal_actions(node.g, self.rules)
                                                     if ((i % W) in cols and i // W <= 3)
                                                     or node.g[i] in GEMS or node.g[i + W] in GEMS]
                    for i in cand:
                        if time.perf_counter() - t0 > budget * 0.8:
                            break
                        nb = node.copy()
                        st = apply(nb, i, self.rules, _UNK)
                        if not st.valid:
                            continue
                        c2 = cost + self.tm.cost(st)
                        fi = i if f is None else f
                        if rose(nb, st):
                            if found is None or c2 < found[1]:
                                found = (fi, c2, depth, st if f is None else None)
                            continue
                        nxt.append((nb, fi, c2))
                if found is not None:
                    break
                # keep the frontier small: distinct boards only
                seen, frontier = set(), []
                for nd in nxt:
                    k = nd[0].key()
                    if k not in seen:
                        seen.add(k)
                        frontier.append(nd)
            if found and (best is None or found[1] < best[1]):
                best = found
        if best is None:
            return None
        i = best[0]
        nb = b.copy()
        st = apply(nb, i, self.rules, _UNK)
        self._undo = i if not (st.coins or st.hauled) else None   # setup swap: never swap it straight back
        ms = (time.perf_counter() - t0) * 1000
        return Decision(i, p.haul * 0.4 / best[2], st, 0, ms, [(i, round(best[1], 2))])

    def _shake(self, b: Board, idle_acts):
        """Pick the idle swap that creates the most same-colour neighbour pairs (randomised ties), avoiding
        boards already played from: the pair count alone cycled through the same 4 boards for 88 s with a
        gem-dependent chest on the board [SIM 0.4 dev, vampire seed 5029, 0 hauls]."""
        g = b.g
        visits = collections.Counter(self._hist)
        tail = bytes(v for ch in b.chests for v in (ch.r, ch.c))
        best, bi = None, None
        for i in idle_acts:
            a, c2 = g[i], g[i + W]
            g[i], g[i + W] = c2, a
            sc = (-visits[bytes(g) + tail],
                  _pairs_around(g, i) + _pairs_around(g, i + W) + self._rng.random() * 0.5)
            g[i], g[i + W] = a, c2
            if best is None or sc > best:
                best, bi = sc, i
        return bi


def _near_chest_mask(b: Board) -> list:
    """Pair tops in a chest's columns or the column on either side, at or above the chest's top row."""
    m = [False] * (W * H)
    for ch in b.chests:
        for c in range(max(ch.c - 1, 0), min(ch.c + 3, W)):
            for r in range(0, min(ch.r, H - 1)):
                m[r * W + c] = True
    return m


def _pairs_around(g, i) -> int:
    v = g[i]
    if v >= 4:
        return 0
    r, c = divmod(i, W)
    n = 0
    for dr, dc in ((0, 1), (0, -1), (1, 0), (-1, 0), (0, 2), (0, -2), (2, 0), (-2, 0)):
        rr, cc = r + dr, c + dc
        if 0 <= rr < H and 0 <= cc < W and g[rr * W + cc] == v:
            n += 1
    return n


class Greedy:
    """Benchmark baseline: the move that clears the most coins right away (refills unknown), preferring the
    higher pair on ties; else a random legal move. No lookahead, no chest planning."""

    def __init__(self, rules: Rules, rng):
        self.rules = rules
        self.rng = rng

    def decide(self, b: Board, deadline_ms: float = 0) -> Decision:
        acts = legal_actions(b.g, self.rules)
        if not acts:
            return Decision(None)
        best, best_key = None, None
        for i in acts:
            nb = b.copy()
            st = apply(nb, i, self.rules, UnknownRefill())
            if not st.valid:
                continue
            key = (st.coins + st.hauled * 10, -(i // W))
            if best_key is None or key > best_key:
                best, best_key = i, key
        if best is None or best_key[0] == 0:
            return Decision(self.rng.choice(acts))
        return Decision(best)
