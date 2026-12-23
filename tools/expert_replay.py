"""Replay reconstruction from in-browser frame samples of a public recording (tools/expert_reader.js).

Input: one sample per line, "t board64" (board chars 0123RE#. and ? for unclear cells), or a JSON file that
wraps such text in a string field (as saved from a browser console). Output: stable states, the move that explains each transition (checked with the
rules engine), chest spawn/haul events and timing, as JSON for fixtures and model checks.

python tools/expert_replay.py samples.txt [--spoils t0:t1] [--max-chests 1] --out replay.json
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from collections import Counter

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from thbot.engine import (CHEST, CODE, GEMS, UNKNOWN, W, Board, Chest, Rules, Step, UnknownRefill,  # noqa: E402
                          apply, find_matches, gem_blast, legal_actions, resolve, spawn_square)

UNK = UnknownRefill()
CH = "0123RE#."


def load_samples(path):
    text = open(path, encoding="utf-8").read()
    if text.lstrip().startswith("["):
        text = "".join(x.get("text", "") for x in json.loads(text))
    text = text.strip().strip('"').replace("\\n", "\n")
    out = []
    for ln in text.splitlines():
        p = ln.strip().split()
        if len(p) >= 2 and len(p[-1]) == 64:
            try:
                out.append((float(p[0]), p[-1]))
            except ValueError:
                pass
    return out


def segments(samples, min_n=2, max_unk=2):
    """Stable states: runs of consecutive samples that never disagree on a cell both read clearly.
    The consensus board takes each cell's most common clear reading."""
    segs = []
    cur = None
    for t, b in samples:
        if cur is not None:
            conflict = sum(1 for i in range(64) if b[i] != "?" and cur["votes"][i] and
                           cur["votes"][i].most_common(1)[0][0] != b[i])
            if conflict == 0:
                for i in range(64):
                    if b[i] != "?":
                        cur["votes"][i][b[i]] += 1
                cur["t1"] = t
                cur["n"] += 1
                continue
            segs.append(cur)
        cur = {"t0": t, "t1": t, "n": 1, "votes": [Counter({b[i]: 1}) if b[i] != "?" else Counter() for i in range(64)]}
    if cur is not None:
        segs.append(cur)
    out = []
    for s in segs:
        board = "".join(v.most_common(1)[0][0] if v else "?" for v in s["votes"])
        if s["n"] >= min_n and board.count("?") <= max_unk:
            if out and out[-1]["b"] == board:
                out[-1]["t1"] = s["t1"]
                out[-1]["n"] += s["n"]
                continue
            out.append({"t0": s["t0"], "t1": s["t1"], "n": s["n"], "b": board})
    return out


def to_board(s):
    g = [CODE[ch] if ch != "?" else UNKNOWN for ch in s]
    b = Board(g)
    seen = set()
    for i, v in enumerate(g):
        if v == CHEST and i not in seen:
            r, c = divmod(i, W)
            if c + 1 < W and r + 1 < 8 and all(g[k] == CHEST for k in (i, i + 1, i + W, i + W + 1)):
                ch = Chest(r, c)
                b.chests.append(ch)
                seen.update(ch.cells())
    return b


def chests_of(s):
    return [(ch.r, ch.c) for ch in to_board(s).chests]


def above_of(s):
    """Pieces in the stacks above the chests plus the chests' heights (extraction work left)."""
    b = to_board(s)
    return sum(1 for ch in b.chests for x in (ch.c, ch.c + 1) for r in range(ch.r) if s[r * W + x] != ".") + \
        sum(ch.r for ch in b.chests)


def first_wave(b, a, rules):
    """Cells removed by the first clear of action a (the swap's own matches or the gem blast)."""
    g = b.g[:]
    x, y = g[a], g[a + W]
    if x in GEMS or y in GEMS:
        return sorted(gem_blast(g, a if x in GEMS else a + W, rules))
    if x >= 4 or y >= 4 or x == y:
        return []
    g[a], g[a + W] = y, x
    return find_matches(g)


def _r0(rules):
    return Rules(max_chests=rules.max_chests, chest_charge=0, gem_rate=0.0)


def _agree(pred_g, nxt):
    known = agree = 0
    for i in range(64):
        v = pred_g[i]
        if v == UNKNOWN or nxt[i] == "?":
            continue
        known += 1
        if CH[v] == nxt[i]:
            agree += 1
    return (agree / known if known else 0.0), known


def _pending(b, rules):
    """The board after its pending matches clear (a stable read can show a swap before its clear starts)."""
    m = find_matches(b.g)
    if not m:
        return None
    nb = b.copy()
    st = Step()
    resolve(nb, m, _r0(rules), UNK, st)
    return nb, st, m


def candidates(pb, rules, two=False):
    """(label, predicted board, [actions], step of the first action, first-wave cells): a full move; a swap
    shown before its clear; the pending clear of a swap shown earlier (no new move), alone or followed by a
    move; and optionally two moves (a click before the board settled)."""
    r0 = _r0(rules)
    out = []
    pend = _pending(pb, rules)
    if pend is not None:
        out.append(("resolve", pend[0], [], pend[1], pend[2]))
        starts = [(pend[0], "resolve+")]
    else:
        starts = [(pb, "")]
    for start, tag in starts:
        for a in legal_actions(start.g, rules):
            if start.g[a] == UNKNOWN or start.g[a + W] == UNKNOWN:
                continue
            nb = start.copy()
            st = apply(nb, a, r0, UNK)
            if not st.valid:
                continue
            fw = first_wave(start, a, rules)
            out.append((tag + "move", nb, [a], st, fw))
            if not tag and st.coins and start.g[a] < 4 and start.g[a + W] < 4:
                sw = start.copy()
                sw.g[a], sw.g[a + W] = sw.g[a + W], sw.g[a]
                out.append(("swap_shown", sw, [a], st, fw))
            if two:
                for b2 in legal_actions(nb.g, rules):
                    if nb.g[b2] == UNKNOWN or nb.g[b2 + W] == UNKNOWN:
                        continue
                    n2 = nb.copy()
                    s2 = apply(n2, b2, r0, UNK)
                    if s2.valid:
                        out.append((tag + "move2", n2, [a, b2], st, fw))
    return out


def explain(prev, nxt, rules, two=False, min_known=24):
    """Best explanation of prev -> nxt: (label, actions, agreement, known, step, first-wave cells)."""
    pb = to_board(prev)
    best = None
    for label, nb, acts, st, fw in candidates(pb, rules, two):
        sc, kn = _agree(nb.g, nxt)
        if kn < min_known:
            continue
        key = (round(sc, 3), -len(acts) if sc > 0.97 else 0, kn)
        if best is None or key > best[0]:
            best = (key, label, acts, sc, kn, st, fw)
    return None if best is None else best[1:]


def analyse(samples, rules):
    st = segments(samples)
    moves = []
    for k in range(len(st) - 1):
        a, b = st[k], st[k + 1]
        diff = sum(1 for i in range(64) if a["b"][i] != b["b"][i] and "?" not in (a["b"][i], b["b"][i]))
        if diff == 0:
            continue
        rec = {"k": k, "t_prev_end": round(a["t1"], 2), "t_next_start": round(b["t0"], 2), "diff": diff,
               "board": a["b"], "chests_before": chests_of(a["b"]), "chests_after": chests_of(b["b"]),
               "work_before": above_of(a["b"]), "work_after": above_of(b["b"])}
        ex = explain(a["b"], b["b"], rules)
        if ex is None or ex[2] < 0.9:
            ex2 = explain(a["b"], b["b"], rules, two=True)
            if ex2 is not None and (ex is None or ex2[2] >= ex[2] + 0.05):
                ex = ex2
        if ex:
            label, acts, score, known, step, fw = ex
            idle = 0
            if acts and label in ("move", "move2", "swap_shown"):
                idle = int(step.coins == 0)
            elif acts and label.startswith("resolve+"):
                idle = int(step.coins == 0)
            rec.update({"label": label, "acts": acts, "pairs": [list(divmod(x, W)) for x in acts],
                        "agree": round(score, 3), "known": known, "nmoves": len(acts), "idle_moves": idle,
                        "coins": step.coins, "waves": step.waves,
                        "fw_square": list(spawn_square(fw)) if fw and spawn_square(fw) else None})
        moves.append(rec)
    return st, moves


def report(moves, spoils=None, max_chests=1):
    """Expert behaviour summary: chest cycle, move mix, spawn rule evidence."""
    def in_sp(t):
        return bool(spoils) and spoils[0] <= t <= spoils[1]
    n_moves = sum(m.get("nmoves", 0) for m in moves)
    idle = sum(m.get("idle_moves", 0) for m in moves)
    chests, live = [], {}
    holes = {"spoils": [0, 0], "throttled": [0, 0]}     # [first-wave 2x2 with a free slot, of which spawned]
    spawn_cols = Counter()
    unexplained = []
    for m in moves:
        nm = m.get("nmoves", 0)
        before, after = [tuple(x) for x in m["chests_before"]], [tuple(x) for x in m["chests_after"]]
        t = m["t_next_start"]
        for rec in live.values():
            rec["moves"] += nm
            rec["idle"] += m.get("idle_moves", 0)
        rem = list(after)
        for bc in before:
            mt = next((x for x in rem if x[1] == bc[1] and x[0] <= bc[0]), None)
            if mt is None:
                rec = live.pop(bc[1], None)
                if rec:
                    rec["haul_t"] = t
                    chests.append(rec)
            else:
                rem.remove(mt)
        sq = m.get("fw_square")
        if len(before) < max_chests and sq is not None:
            k = "spoils" if in_sp(t) else "throttled"
            holes[k][0] += 1
            if rem:
                holes[k][1] += 1
        for nc in rem:
            spawn_cols[nc[1]] += 1
            live[nc[1]] = {"spawn_t": m["t_prev_end"], "col": nc[1], "moves": 0, "idle": 0,
                           "fw": sq is not None, "spoils": in_sp(t)}
            if sq is None:
                unexplained.append(m["t_prev_end"])
    # coin flow (lower bound: cascades from unseen refills are not counted) and moves that left the chest
    # work unchanged while a chest was on the board (the General-strategy "unrelated clear" measure)
    span = (moves[0]["t_prev_end"], moves[-1]["t_next_start"]) if moves else (0, 0)
    coins = sum(m.get("coins", 0) for m in moves)
    with_chest = [m for m in moves if m["chests_before"]]
    unrel = [m for m in with_chest if m.get("nmoves") and len(m["chests_after"]) >= len(m["chests_before"])
             and m["work_after"] >= m["work_before"]]
    unrel_clear = [m for m in unrel if m.get("coins")]
    life = [c["haul_t"] - c["spawn_t"] for c in chests]
    gaps = [round(b["spawn_t"] - a["haul_t"], 2) for a, b in zip(chests, chests[1:])]
    minutes = max(span[1] - span[0], 1e-9) / 60
    return {"span_s": [round(span[0], 1), round(span[1], 1)], "moves": n_moves,
            "moves_per_min": round(n_moves / minutes, 1), "coins_per_min_lb": round(coins / minutes, 1),
            "coins_per_move_lb": round(coins / max(n_moves, 1), 2),
            "transitions_with_chest": len(with_chest),
            "with_chest_no_progress_share": round(len(unrel) / max(len(with_chest), 1), 3),
            "with_chest_unrelated_clear_share": round(len(unrel_clear) / max(len(with_chest), 1), 3),
            "chests_per_min": round(len(chests) / minutes, 2),
            "idle_moves": idle, "idle_share": round(idle / max(n_moves, 1), 3),
            "chests_hauled": len(chests), "chest_life_s": _stats(life),
            "chest_moves": _stats([c["moves"] for c in chests]),
            "chest_idle_share": round(sum(c["idle"] for c in chests) / max(1, sum(c["moves"] for c in chests)), 3),
            "haul_to_next_spawn_s": _stats([g for g in gaps if g >= 0]),
            "spawn_cols": dict(sorted(spawn_cols.items())),
            "first_wave_holes_with_free_slot": holes,
            "spawns_without_first_wave_hole": unexplained,
            "chests": chests}


def _stats(xs):
    xs = sorted(xs)
    if not xs:
        return None
    return {"n": len(xs), "mean": round(sum(xs) / len(xs), 2), "median": round(xs[len(xs) // 2], 2),
            "min": round(xs[0], 2), "max": round(xs[-1], 2)}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("samples")
    ap.add_argument("--max-chests", type=int, default=1)
    ap.add_argument("--spoils", help="t0:t1 window where Atlantean Spoils removes the throttle")
    ap.add_argument("--out")
    a = ap.parse_args()
    smp = load_samples(a.samples)
    rules = Rules(max_chests=a.max_chests, chest_charge=1)
    st, moves = analyse(smp, rules)
    print(f"{len(smp)} samples, {len(st)} stable states, {len(moves)} transitions")
    sp = tuple(map(float, a.spoils.split(":"))) if a.spoils else None
    rep = report(moves, sp, a.max_chests)
    print(json.dumps({k: v for k, v in rep.items() if k != "chests"}, indent=1))
    if a.out:
        with open(a.out, "w", encoding="utf-8") as f:
            json.dump({"stable": st, "moves": moves, "report": rep}, f, indent=0)


if __name__ == "__main__":
    main()
