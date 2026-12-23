"""Offline simulation benchmark: policies x variants over seeded random games (single process).

python tools/simbench.py --variant vampire --policy search,greedy --seeds 1000:1010
"""
import argparse
import json
import os
import random
import statistics
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from thbot.engine import LIVE_TM, STREAM_TM, VARIANTS, VIDEO_TM, Game, TimeModel  # noqa: E402
from thbot.solver import Greedy, Solver, params_for  # noqa: E402


def make_policy(name, variant, seed, overrides, tm=None, objective=None):
    v = VARIANTS[variant]
    if name == "greedy":
        return Greedy(v.rules, random.Random(seed))
    p = params_for(objective or v.objective, v.rules.max_chests)
    if name == "search1":
        p.depth = 1
    for k, val in overrides.items():
        setattr(p, k, type(getattr(p, k))(val))
    return Solver(v.rules, p, tm)


def run(variant, policy, seed, overrides, deadline_ms, tm=None, objective=None, rules=None):
    v = VARIANTS[variant]
    if rules:
        import dataclasses
        v = dataclasses.replace(v, rules=dataclasses.replace(v.rules, **rules))
    g = Game(v, seed, tm)
    pol = make_policy(policy, variant, seed, overrides, tm, objective)
    pol.rules = v.rules
    ms = []
    while not g.done():
        d = pol.decide(g.board, deadline_ms)
        ms.append(d.ms)
        if d.action is None:
            g.t += 1.0
            continue
        g.step(d.action)
    s = g.summary()
    s["solve_ms_mean"] = round(statistics.mean(ms), 1) if ms else 0
    s["solve_ms_max"] = round(max(ms), 1) if ms else 0
    return s


def _m(res, k, fmt=".1f"):
    xs = [r[k] for r in res if r.get(k) is not None]
    return format(statistics.mean(xs), fmt) if xs else "-"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--variant", default="vampire")
    ap.add_argument("--policy", default="search,greedy")
    ap.add_argument("--seeds", default="1000:1010")
    ap.add_argument("--deadline", type=float, default=250.0)
    ap.add_argument("--set", action="append", default=[], help="param=value override")
    ap.add_argument("--time", action="append", default=[], help="TimeModel field=seconds (game and solver)")
    ap.add_argument("--tm", default="live", choices=["live", "stream", "video"],
                    help="timing preset: live = measured v0.2.0 bot (default), stream = projected streamlined runtime, video = expert")
    ap.add_argument("--objective", help="override the variant's objective (e.g. haul = v0.2.0 on Atlantis)")
    ap.add_argument("--rule", action="append", default=[], help="Rules field=value (e.g. chest_charge=15)")
    ap.add_argument("--cp", action="append", default=[], help="thbot.chestplan switch NAME=0|1 (e.g. WAIT_FLOOR=1)")
    ap.add_argument("--out")
    a = ap.parse_args()
    lo, hi = map(int, a.seeds.split(":"))
    overrides = dict(kv.split("=", 1) for kv in a.set)
    import dataclasses
    tm = {"live": LIVE_TM, "stream": STREAM_TM, "video": VIDEO_TM}[a.tm]
    if a.time:
        tm = dataclasses.replace(tm, **{k: float(v) for k, v in (kv.split("=", 1) for kv in a.time)})
    rules = {k: int(v) if v.isdigit() else float(v) for k, v in (kv.split("=", 1) for kv in a.rule)}
    from thbot import chestplan
    for kv in a.cp:
        k, v = kv.split("=", 1)
        assert hasattr(chestplan, k), k
        setattr(chestplan, k, bool(int(v)))
    rows = []
    for pol in a.policy.split(","):
        t0 = time.time()
        res = [run(a.variant, pol, s, overrides, a.deadline, tm, a.objective, rules) for s in range(lo, hi)]
        rows.extend({"policy": pol, "seed": s, **r} for s, r in zip(range(lo, hi), res))
        h = [r["hauled"] for r in res]
        cpm = [r["coins_per_min"] for r in res]
        print(f"{a.variant:9s} {pol:8s} n={len(res)} hauled mean {statistics.mean(h):.2f} median {statistics.median(h):g} "
              f"min {min(h)} max {max(h)} >=8: {sum(x >= 8 for x in h)}/{len(h)} | coins/min "
              f"{statistics.mean(cpm):.0f} | moves {statistics.mean(r['moves'] for r in res):.0f} | "
              f"chests/min {_m(res, 'chests_per_min', '.2f')} unrel {_m(res, 'unrelated_share', '.2f')} "
              f"unrel-clears {_m(res, 'unrel_clear_share', '.2f')} | "
              f"life s {_m(res, 'chest_life')} mv {_m(res, 'chest_moves')} | stuck {sum(r['stuck_end'] for r in res)} | "
              f"spawned {statistics.mean(r['spawned'] for r in res):.1f} | solve ms mean "
              f"{statistics.mean(r['solve_ms_mean'] for r in res):.1f} max {max(r['solve_ms_max'] for r in res):.0f}"
              f" | wall {time.time() - t0:.0f}s tm={a.tm} {a.objective or ''} {overrides or ''} {a.time or ''} {a.rule or ''} {a.cp or ''}",
              flush=True)
    if a.out:
        with open(a.out, "w") as f:
            for r in rows:
                f.write(json.dumps(r) + "\n")


if __name__ == "__main__":
    main()
