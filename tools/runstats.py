"""Summarise live session logs (runs/<id>/events.jsonl): the evidence a supervised session yields.

python tools/runstats.py runs/<session folder> [more run dirs...]

Reports, per session:
- moves, chests hauled and spawned as seen, failed (no-change) clicks;
- seconds per move (calibrates engine.TimeModel), solve time;
- model agreement (deterministic prediction vs the board the game showed: checks gravity, spawn and gem rules);
- cursor checks (the pointer -> target pair mapping) and the variants seen.
"""
import collections
import json
import statistics
import sys
from pathlib import Path


def summarise(run: Path) -> dict:
    ev = [json.loads(line) for line in (run / "events.jsonl").read_text(encoding="utf-8").splitlines() if line.strip()]
    moves = [e for e in ev if e["ev"] == "move"]
    end = next((e for e in reversed(ev) if e["ev"] == "end"), {})
    cur = [e for e in ev if e["ev"] == "cursor"]

    def stat(xs):
        xs = [x for x in xs if x is not None]
        return {"mean": round(statistics.mean(xs), 3), "median": round(statistics.median(xs), 3),
                "n": len(xs)} if xs else None
    return {
        "run": run.name,
        "variants": sorted({e["variant"] for e in ev if e["ev"] == "variant"}),
        "moves": len(moves), "hauled": end.get("hauled"), "spawned": end.get("spawned"),
        "no_change": sum(1 for e in ev if e["ev"] == "no_change"),
        "accept_unclear": sum(1 for e in ev if e["ev"] == "accept_unclear"),
        "move_s": stat([m.get("move_s") for m in moves]),
        "solve_ms": stat([m.get("ms") for m in moves]),
        # bot overhead vs game animation (streamlined runtime, 0.4): aim = decision to click,
        # react = click to first visible change, anim = click to the last change, wait = last change to acceptance
        "aim_ms": stat([m.get("aim_ms") for m in moves]),
        "react_ms": stat([m.get("react_ms") for m in moves]),
        "anim_ms": stat([m.get("anim_ms") for m in moves]),
        "wait_ms": stat([m.get("wait_ms") for m in moves]),
        "model_agree": stat([m.get("agree") for m in moves]),
        "cursor_checks": len(cur), "cursor_ok": sum(1 for c in cur if c.get("found") == c.get("want")),
        "row_shift": cur[-1].get("row_shift") if cur else None,
        "aim_miss": sum(1 for e in ev if e["ev"] == "aim_miss"),
        "aim_nudged": sum(1 for e in ev if e["ev"] == "aim_nudged"),
        "misclick": [(e.get("want"), e.get("got")) for e in ev if e["ev"] == "misclick"],
        "repeated_boards": sum(1 for e in ev if e["ev"] == "move" and (e.get("repeats") or 0) > 0),
        "fish_moves": sum(1 for e in ev if e["ev"] == "move" and e.get("mode") == "fish"),
        "chest_mode": [e.get("mode") for e in ev if e["ev"] == "mode"],
        "chest": _chest_stats(moves),
        "stopped": [e.get("why") for e in ev if e["ev"] == "refused"],
        "waits": dict(collections.Counter(e.get("why") for e in ev if e["ev"] == "wait")),
        "back_and_forth": sum(1 for a, b, c in zip(moves, moves[1:], moves[2:])
                              if a.get("action") == c.get("action") and a.get("board") == c.get("board")),
        "duty_reports": [(round(e["t"] - ev[0]["t"]), e.get("moves")) for e in ev if e["ev"] == "duty_report"],
        "segments": _segments(ev),
    }


def _segments(ev, gap_s=8.0):
    """Puzzle appearances (an encounter, or one lair round): runs of moves without a gap over `gap_s`.
    Per segment: variant, moves, seconds of play, chests hauled, chests/min, moves per chest, and for lairs
    whether the round reached Frenetic (8+)."""
    out, cur, variant, prev_h = [], None, None, 0
    for e in ev:
        if e["ev"] == "variant":
            variant = e.get("variant")
        if e["ev"] != "move":
            continue
        if cur is None or e["t"] - cur["t1"] > gap_s:
            if cur:
                out.append(cur)
            cur = {"variant": variant, "t0": e["t"] - (e.get("move_s") or 0.0), "t1": e["t"], "moves": 0, "h0": prev_h,
                   "coins": 0}
        cur["t1"] = e["t"]
        cur["moves"] += 1
        cur["coins"] += e.get("coins") or 0
        prev_h = e.get("hauled") or 0
        cur["h1"] = prev_h
    if cur:
        out.append(cur)
    res = []
    for c in out:
        secs = max(c["t1"] - c["t0"], 1e-6)
        h = c.get("h1", c["h0"]) - c["h0"]
        row = {"variant": c["variant"], "start": round(c["t0"] - ev[0]["t"]), "secs": round(secs), "moves": c["moves"],
               "hauled": h, "chests_min": round(60 * h / secs, 2), "coins_min": round(60 * c["coins"] / secs),
               "moves_per_chest": round(c["moves"] / h, 1) if h else None}
        if c["variant"] in ("vampire", "werewolf"):
            row["frenetic"] = h >= 8
        res.append(row)
    return res


def _chest_stats(moves):
    """Moves made with a chest on the board, and how many of them did nothing for it (no haul, no piece
    removed from above a chest, no chest raised): the failure the live Atlantis test with v0.2.0 showed."""
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
    from thbot.engine import EMPTY, W, Board

    def work(txt):
        b = Board.parse(txt.replace(" ", "\n"))
        return (sum(1 for ch in b.chests for x in (ch.c, ch.c + 1) for r in range(ch.r) if b.g[r * W + x] != EMPTY)
                + sum(ch.r for ch in b.chests), len(b.chests))
    n = unrelated = secs = useless_s = 0
    for m in moves:
        if not m.get("board") or not m.get("after"):
            continue
        w0, c0 = work(m["board"])
        if not c0:
            continue
        w1, c1 = work(m["after"])
        n += 1
        secs += m.get("move_s") or 0.0
        if c1 >= c0 and w1 >= w0:
            unrelated += 1
            useless_s += m.get("move_s") or 0.0
    return {"moves_with_chest": n, "no_progress_moves": unrelated,
            "no_progress_time_share": round(useless_s / secs, 3) if secs else None}


if __name__ == "__main__":
    for arg in sys.argv[1:]:
        print(json.dumps(summarise(Path(arg)), indent=1))
