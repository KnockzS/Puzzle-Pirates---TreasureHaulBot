"""Extraction cost: an estimate of the moves still needed to haul the chests on a board.

Why: a chest rises only when both cells above it are empty, the pieces above it are fixed stacks (never
refilled), and each stack piece leaves through a row run (needing matching coins in the neighbouring
columns at its row), a vertical triple inside its stack, or a gem blast [WIKI][VIDEO ucqDOO69Jx4 80-84 s,
116-119 s; VIDEO bNcmyfXYPoY]. Setup swaps that bring a matching coin one row closer score nothing in a
coin-based evaluation, so a shallow search never plans them; the live Atlantis session with v0.2.0 stalled
on exactly such a chest for 10 moves. This estimate counts those setup swaps, so the search can see them.

Cost of clearing one stack piece (moves), the cheapest of:
- a row run: for a 3-cell window through the piece's row, the sum over the other two cells of the vertical
  distance to the nearest coin of the piece's colour in that column (setup swaps); an empty stack cell or a
  chest cell cannot take part (this is what makes one-sided stacks expensive). A window cell in the other
  stack, or in another chest's stack, uses (and removes) that stack's piece; coins used by earlier planned
  clears are gone (the column closes up);
- moving the piece up or down inside its own stack first (|dt| swaps), then a row run;
- a vertical triple inside its stack;
- a clickable gem: it fires once and clears every stack piece in its pattern (1 move).
A row run across both stacks of a chest clears a piece from each.

Cost of a chest: the whole extraction is planned on an abstract copy of its two stacks (pieces float up
when one below them goes): every first removal (the `wide` cheapest for stacks over `exact` pieces) is
tried and finished greedily; the cheapest total counts. A chest with a piece that can never leave without a
gem (every window needs a stack column without its colour) costs `dead`.
Consistency matters [SIM traces, 0.3 development]: an estimate that priced only the next layer, re-used gems, or
left the other stack's piece in place after a joint run rated hopeless states as nearly done, and the search
then idled there.
"""
from __future__ import annotations

from .engine import CHEST, EMPTY, GEMS, H, PATTERN, UNKNOWN, W

INF = 99.0


def _clickable_gems(g):
    """Gems that can be fired now (a vertical pair with a coin or an unknown piece)."""
    out = []
    n = len(g)
    for i, v in enumerate(g):
        if v not in GEMS:
            continue
        up = g[i - W] if i >= W else None
        dn = g[i + W] if i + W < n else None
        if (up is not None and (up < 4 or up == UNKNOWN)) or (dn is not None and (dn < 4 or dn == UNKNOWN)):
            out.append(i)
    return out


class _Ctx:
    """Board-level data shared by all stack evaluations of one board."""

    __slots__ = ("g", "unk_pen", "chest_cells", "gems", "stack_cols", "memo")

    def __init__(self, b, unk_pen):
        g = b.g
        self.g = g
        self.unk_pen = unk_pen
        self.chest_cells = set()
        self.stack_cols = set()
        for ch in b.chests:
            self.chest_cells.update(ch.cells())
            self.stack_cols.update((ch.c, ch.c + 1))
        self.gems = [(gi, frozenset(PATTERN[g[gi]][gi])) for gi in _clickable_gems(g)]
        self.memo = {}

    def free_cost_used(self, y, t, col, used):
        """free_cost after the coins in `used` (cell indices) were cleared: the column closes up.
        Returns (moves, index of the coin that would be brought) or (INF, None)."""
        g = self.g
        cells = [r * W + y for r in range(H) if (r * W + y) not in used]
        if t >= len(cells):
            return INF, None
        v = g[cells[t]]
        if v == col:
            return 0.0, cells[t]
        if v == CHEST or v == EMPTY or v in GEMS:
            return INF, None
        best, at = INF, None
        r, d = t - 1, 1
        while r >= 0:
            u = g[cells[r]]
            if u == col:
                best, at = float(d), cells[r]
                break
            if u == CHEST or u == EMPTY or u in GEMS:
                break
            r -= 1
            d += 1
        r, d = t + 1, 1
        while r < len(cells) and d < best:
            u = g[cells[r]]
            if u == col:
                best, at = float(d), cells[r]
                break
            if u == UNKNOWN:
                if d + self.unk_pen < best:
                    best, at = d + self.unk_pen, None
                break
            if u == CHEST or u == EMPTY or u in GEMS:
                break
            r += 1
            d += 1
        return best, at


def _cell(ctx, stacks, y, t, col, used=None):
    """(moves, consumed free cell) to have colour `col` at (t, y): inside a stack only by permuting it,
    else from its column (minus the coins `used` by earlier planned clears)."""
    if y < 0 or y >= W:
        return INF, None
    st = stacks.get(y)
    if st is not None:
        if t >= len(st):
            return INF, None              # empty there: breaks every row run through this column
        best, at = INF, None
        for rr, v in enumerate(st):
            if v == col:
                d = abs(rr - t)
                if d < best:
                    best, at = float(d), rr
        return best, (("s", y, at) if at is not None else None)   # that stack piece leaves with the run
    if (t * W + y) in ctx.chest_cells or y in ctx.stack_cols:
        return INF, None
    if used:
        return ctx.free_cost_used(y, t, col, used)
    key = (y, t, col)
    m = ctx.memo.get(key)
    if m is None:
        m = ctx.free_cost_used(y, t, col, ())
        ctx.memo[key] = m
    return m


def _fireable(st, j):
    """A stack gem fires only in a pair with a coin (or an unknown piece) directly above or below it; nothing
    refills a column above a chest, so a gem alone there stays until another gem's pattern takes it."""
    return any(0 <= k < len(st) and (st[k] < 4 or st[k] == UNKNOWN) for k in (j - 1, j + 1))


def _piece_cost(ctx, stacks, x, j, col, used=None, max_shift=2):
    """(moves, consumed free cells) to clear the piece of colour `col` at row j of the stack in column x."""
    if col in GEMS:
        return (1.0, ()) if not GEM_FIRE or _fireable(stacks[x], j) else (INF, ())
    best, cons = INF, ()
    st = stacks[x]
    k = len(st)
    rows = [rr for rr, v in enumerate(st) if v == col]
    if len(rows) >= 3:
        for a in range(len(rows) - 2):
            c3 = float(rows[a + 2] - rows[a] - 2)
            if c3 < best:
                best, cons = max(1.0, c3), ()
    for t in range(max(0, j - max_shift), min(k, j + max_shift + 1)):
        move = abs(t - j)
        if move >= best:
            continue
        for a in (-2, -1, 0):
            s = float(move)
            ok = True
            got = []
            for y in (x + a, x + a + 1, x + a + 2):
                if y == x:
                    continue
                cc, cell = _cell(ctx, stacks, y, t, col, used)
                s += cc
                if s >= best:
                    ok = False
                    break
                if cell is not None:
                    got.append(cell)
            if ok:
                best, cons = max(1.0, s), tuple(got)
    return best, cons


def _outer(ctx, stacks, c, t, col, used):
    a = _cell(ctx, stacks, c - 1, t, col, used)
    b = _cell(ctx, stacks, c + 2, t, col, used)
    return a if a[0] <= b[0] else b


def _options(ctx, stacks, c, used=None):
    """(cost, new_s0, new_s1, consumed free cells, consumed pieces of other chests' stacks as (column, index))
    for every way to clear one piece (or one per stack in a joint run)."""
    s0, s1 = stacks[c], stacks[c + 1]
    out = []
    for x, s in ((c, s0), (c + 1, s1)):
        for j, v in enumerate(s):
            cost, cons = _piece_cost(ctx, stacks, x, j, v, used)
            if cost >= INF:
                continue
            rm = {c: set(), c + 1: set()}
            rm[x].add(j)
            free = []
            foreign = []
            for k in cons:
                if isinstance(k, tuple):
                    if k[1] in rm:
                        rm[k[1]].add(k[2])
                    else:
                        foreign.append((k[1], k[2]))   # another chest's stack piece leaves with the run
                else:
                    free.append(k)
            n0 = [u for jj, u in enumerate(s0) if jj not in rm[c]]
            n1 = [u for jj, u in enumerate(s1) if jj not in rm[c + 1]]
            out.append((cost, n0, n1, tuple(free), tuple(foreign)))
    # a clickable gem fires once and clears every stack piece in its pattern
    for gi, pat in ctx.gems:
        if used and gi in used:
            continue
        n0 = [v for j, v in enumerate(s0) if (j * W + c) not in pat]
        n1 = [v for j, v in enumerate(s1) if (j * W + c + 1) not in pat]
        if len(n0) < len(s0) or len(n1) < len(s1):
            out.append((1.0, n0, n1, (gi,), ()))
    # joint runs (after permuting each stack): one run across both columns clears a piece from each
    for col in set(s0) & set(s1):
        if col in GEMS:
            continue
        for t in range(min(len(s0), len(s1))):
            a, i0 = min((abs(rr - t), rr) for rr, v in enumerate(s0) if v == col)
            b, i1 = min((abs(rr - t), rr) for rr, v in enumerate(s1) if v == col)
            oc, cell = _outer(ctx, stacks, c, t, col, used)
            if oc < INF:
                out.append((max(1.0, a + b + oc), s0[:i0] + s0[i0 + 1:], s1[:i1] + s1[i1 + 1:],
                            (cell,) if isinstance(cell, int) else (),
                            ((cell[1], cell[2]),) if isinstance(cell, tuple) else ()))
    return out


def _take(st, foreign):
    """Remove other chests' stack pieces used by a run (the stack closes up)."""
    if not foreign:
        return
    by = {}
    for y, rr in foreign:
        by.setdefault(y, set()).add(rr)
    for y, rows in by.items():
        st[y] = [v for k, v in enumerate(st[y]) if k not in rows]


def _dead(ctx, stacks, c):
    """Some piece can never leave without a gem: every row window through it needs a stack column that
    does not hold its colour (or lies off the board / under a chest), and its own stack does not hold
    it three times. Typical: an edge chest whose inner stack emptied first, or holds other colours."""
    for x in (c, c + 1):
        st = stacks[x]
        for j, col in enumerate(st):
            if col in GEMS:
                if GEM_FIRE and not _fireable(st, j):
                    return True
                continue
            if st.count(col) >= 3:
                continue
            ok = False
            for a in (-2, -1, 0):
                good = True
                for y in (x + a, x + a + 1, x + a + 2):
                    if y == x:
                        continue
                    if y < 0 or y >= W:
                        good = False
                        break
                    sy = stacks.get(y)
                    if sy is not None:
                        if col not in sy:
                            good = False
                            break
                    elif (j * W + y) in ctx.chest_cells or y in ctx.stack_cols:
                        good = False
                        break
                if good:
                    ok = True
                    break
            if not ok:
                return True
    return False


def _greedy(ctx, stacks, c, stall, used, budget=14, dead=30.0):
    total = 0.0
    st = dict(stacks)
    used = set(used)
    while (st[c] or st[c + 1]) and budget > 0:
        budget -= 1
        opts = _options(ctx, st, c, used)
        if not opts:
            return total + (dead if _dead(ctx, st, c) else _wait(stall, len(st[c]) + len(st[c + 1])))
        cost, n0, n1, cons, foreign = min(opts, key=lambda o: (o[0], -min(len(o[1]), len(o[2]))))
        total += min(cost, stall)
        st[c], st[c + 1] = n0, n1
        _take(st, foreign)
        used.update(cons)
    return total


def _wait(stall, n):
    """Pieces with no clearing swap in reach: wait for refills. With WAIT_FLOOR the plan's dead end costs what
    the same board costs on its own (>= 20): priced at 6 a piece inside a plan but 20 once the easy pieces
    were gone, the obvious first removal looked 13 moves worse, and the search idled 39 moves in front of it
    [SIM 0.5 dev, vampire seed 210, two stacked chests]."""
    return max(stall * 0.5 * n, 20.0) if WAIT_FLOOR else stall * 0.5 * n


def _gem_rescue(ctx, stacks, c, stall, dead, used=frozenset(), depth=2):
    """A chest with a piece that no run can clear is still extractable when a clickable gem's pattern removes
    what blocks it: fire the gem (1 move), then plan the rest. The structural check alone rated 105 of the
    strong lair player's chest states dead, 94 of them with a clickable gem on the board, and the player hauled
    26 chests out of such states [VIDEO SfTsyytIeN4]."""
    if depth <= 0 or not ctx.gems:
        return dead
    s0, s1 = stacks[c], stacks[c + 1]
    best = dead
    for gi, pat in ctx.gems:
        if gi in used:
            continue
        n0 = [v for j, v in enumerate(s0) if (j * W + c) not in pat]
        n1 = [v for j, v in enumerate(s1) if (j * W + c + 1) not in pat]
        if len(n0) == len(s0) and len(n1) == len(s1):
            continue
        st = dict(stacks)
        st[c], st[c + 1] = n0, n1
        u = set(used) | {gi}
        if not (n0 or n1):
            v = 1.0
        elif _dead(ctx, st, c):
            v = 1.0 + _gem_rescue(ctx, st, c, stall, dead, u, depth - 1)
        else:
            v = 1.0 + _greedy(ctx, st, c, stall, u, dead=dead)
        best = min(best, v)
    return best


def chest_cost(ctx, stacks, c, kappa=2.0, stall=12.0, exact=6, dead=30.0, wide=3, gem_rescue=True):
    """Moves to empty both stacks of the chest in columns c, c+1: every first removal (the `wide`
    cheapest when there are more than `exact` pieces) finished greedily; the cheapest total counts."""
    s0, s1 = stacks[c], stacks[c + 1]
    n = len(s0) + len(s1)
    if n == 0:
        return 0.0
    if _dead(ctx, stacks, c):
        return _gem_rescue(ctx, stacks, c, stall, dead) if gem_rescue else dead
    opts = _options(ctx, stacks, c)
    if not opts:
        # nothing to do but wait for refills. TOP_FLOOR (0.4): gem-dependent (>= 20); without it, the price the
        # plans give the same dead end (see _wait)
        return max(stall * 0.5 * n, 20.0) if TOP_FLOOR else _wait(stall, n)
    if n > exact:
        opts = sorted(opts, key=lambda o: o[0])[:wide]
    best = INF
    for cost, n0, n1, cons, foreign in opts:
        if cost >= best:
            continue
        st = dict(stacks)
        st[c], st[c + 1] = n0, n1
        _take(st, foreign)
        tot = min(cost, stall) + _greedy(ctx, st, c, stall, cons)
        if tot < best:
            best = tot
    return best


_CACHE = {}
CACHE_MAX = 20000      # entries (~470 bytes each), cleared when full. 200000 grew a long session by ~90 MB;
                       # 20000 gave the same speed and the same move on 300 of 300 lair boards [0.5 dev]


def _key(b, ch, stacks):
    g = b.g
    lo, hi = max(0, ch.c - 2), min(W, ch.c + 4)
    return (ch.c, tuple(stacks[ch.c]), tuple(stacks[ch.c + 1]),
            bytes(g[r * W + y] for r in range(H) for y in range(lo, hi)),
            bytes(sorted(_clickable_gems(g))), bytes(g[i] for i in _clickable_gems(g)))


GEM_RESCUE = True      # module switch for comparisons (False = the 0.4 estimate)
GEM_FIRE = True        # a stack gem costs 1 move only if it can be fired (False = 0.5.0: always 1 move)
WAIT_FLOOR = False     # a plan's dead end costs >= 20 like the same board on its own (see _wait)
TOP_FLOOR = True       # a board with no clearing swap in reach costs >= 20 (False: 6 a piece, as inside plans)
STACKED = True         # a chest under another chest costs the upper's extraction plus its own remainder
STACK_HOPE = False     # ...and is hopeless when the upper chest is (it cannot rise before the upper is hauled)


def chest_costs(b, kappa=2.0, unk_pen=3.0, stall=12.0):
    """Estimated moves to haul each chest, in b.chests order; None for a chest under another chest's column
    (it cannot rise until the upper one is gone). Cached by the chest's neighbourhood (columns c-2..c+3,
    which hold every cell its runs can use, the other chest's cells and stacks included)."""
    if not b.chests:
        return []
    ctx = _Ctx(b, unk_pen)
    g = b.g
    stacks = {}
    blocked = set()
    for ch in sorted(b.chests, key=lambda o: -o.r):      # an upper chest's stack wins a shared column
        for x in (ch.c, ch.c + 1):
            st = [g[rr * W + x] for rr in range(ch.r) if g[rr * W + x] != EMPTY]
            if CHEST in st:
                blocked.add(id(ch))
            stacks[x] = [v for v in st if v != CHEST]
    costs = []
    up_cost = {}
    for ch in sorted(b.chests, key=lambda o: o.r):        # upper chests first: a lower one needs their cost
        if id(ch) in blocked:
            up_cost[id(ch)] = _stacked_cost(b, ctx, ch, stacks, up_cost, kappa, stall) if STACKED else None
    for ch in b.chests:
        if id(ch) in blocked:
            costs.append(up_cost.get(id(ch)))
            continue
        k = (_key(b, ch, stacks), kappa, unk_pen, stall, GEM_RESCUE, WAIT_FLOOR, TOP_FLOOR, GEM_FIRE)
        v = _CACHE.get(k)
        if v is None:
            if len(_CACHE) > CACHE_MAX:
                _CACHE.clear()
            v = _CACHE[k] = chest_cost(ctx, stacks, ch.c, kappa, stall, gem_rescue=GEM_RESCUE)
        costs.append(v)
    return costs


def _stacked_cost(b, ctx, ch, stacks, done, kappa, stall):
    """A chest under another chest (same or overlapping columns) rises once the upper one is hauled, carrying
    only the pieces between them: its cost is the upper chest's plus the extraction of that remainder. Right
    under it, it is hauled in the same move. The strong lair player stacks chests on purpose: 19 of 51 two-chest
    states were stacked, and several hauled both chests in one move [VIDEO SfTsyytIeN4 31.6 s, 49.0 s, 655.4 s].
    None when the upper chest is itself blocked or not costed."""
    g = b.g
    uppers = [o for o in b.chests if o is not ch and o.r < ch.r and abs(o.c - ch.c) <= 1]
    if len(uppers) != 1:
        return None
    up = uppers[0]
    k_up = (_key(b, up, stacks), kappa, ctx.unk_pen, stall, GEM_RESCUE, WAIT_FLOOR, TOP_FLOOR, GEM_FIRE)
    e_up = _CACHE.get(k_up)
    if e_up is None:
        e_up = chest_cost(ctx, stacks, up.c, kappa, stall, gem_rescue=GEM_RESCUE)
    if e_up >= 30.0:
        return None
    st = dict(stacks)
    for x in (ch.c, ch.c + 1):
        lo = up.r + 2 if x in (up.c, up.c + 1) else 0     # shared column: only the pieces between the chests
        st[x] = [g[rr * W + x] for rr in range(lo, ch.r) if g[rr * W + x] not in (EMPTY, CHEST)]
    rest = chest_cost(ctx, st, ch.c, kappa, stall, gem_rescue=GEM_RESCUE) if (st[ch.c] or st[ch.c + 1]) else 0.0
    return Stacked(e_up + rest, rest)


class Stacked(float):
    """Cost of a stacked chest: time to haul (the upper chest's extraction plus its own remainder), with
    `rest`, the remainder alone: only the remainder can make it hopeless (the wait is shared with the upper)."""

    def __new__(cls, total, rest):
        o = float.__new__(cls, total)
        o.rest = rest
        return o


def hopeless(e, hard_e):
    """A chest that holds a slot with no extraction in sight (gem-dependent, or stacked under a hopeless one)."""
    if e is None:
        return True
    rest = getattr(e, "rest", None)
    if rest is None:
        return e >= hard_e
    return rest >= hard_e or (STACK_HOPE and float(e) - rest >= hard_e)


def extract_cost(b, kappa=2.0, unk_pen=3.0, stall=12.0, second=0.6):
    """Estimated moves to haul the chests (the easiest chest counts fully, the others by `second`)."""
    if not b.chests:
        return 0.0
    costs = chest_costs(b, kappa, unk_pen, stall)
    done = [x for x in costs if x is not None]
    base = min(done) if done else stall
    tot = sorted(x if x is not None else base + stall * 0.5 + kappa * ch.r for ch, x in zip(b.chests, costs))
    return tot[0] + second * sum(tot[1:])


def _vcost(g, y, t, col, unk_pen):
    """Swaps to bring a coin of colour `col` to (t, y) along its column (INF across chests, gaps, gems)."""
    v = g[t * W + y]
    if v == col:
        return 0.0
    if v == CHEST or v == EMPTY or v in GEMS:
        return INF
    best = INF
    r = t - 1
    while r >= 0:
        u = g[r * W + y]
        if u == col:
            best = float(t - r)
            break
        if u == CHEST or u == EMPTY or u in GEMS:
            break
        r -= 1
    r = t + 1
    while r < H and r - t < best:
        u = g[r * W + y]
        if u == col:
            best = float(r - t)
            break
        if u == UNKNOWN:
            best = min(best, r - t + unk_pen)
            break
        if u == CHEST or u == EMPTY or u in GEMS:
            break
        r += 1
    return best


def spawn_cost(b, cols=(2, 3, 4), unk_pen=1.0, cap=8.0):
    """Moves to set up a spawn in the central columns: two stacked row runs over the same 2x2 square
    (the chest enters in the columns of the cleared 2x2 [VIDEO bNcmyfXYPoY 14.6 s: one swap made '222'
    over '333' at columns 4-5 and the chest entered there]). Central chests can never become
    gem-dependent; edge chests usually are at spawn [SIM 0.3 dev]."""
    g = b.g
    taken = set()
    for ch in b.chests:
        taken.update((ch.c - 1, ch.c, ch.c + 1, ch.c + 2))
    best = cap
    rows = {}
    for c in cols:
        if c in taken or c + 1 in taken:
            continue
        for rr in range(H):
            key = (c, rr)
            m = INF
            for a in (c - 1, c):
                if a < 0 or a + 2 >= W:
                    continue
                for col in range(4):
                    s = 0.0
                    for y in (a, a + 1, a + 2):
                        s += _vcost(g, y, rr, col, unk_pen)
                        if s >= m:
                            break
                    if s < m:
                        m = s
            rows[key] = max(m, 0.5)
        for r in range(H - 1):
            tot = rows[(c, r)] + rows[(c, r + 1)]
            if tot < best:
                best = tot
    return best
