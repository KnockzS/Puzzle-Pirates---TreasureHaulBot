"""Replay fixtures from public expert recordings (data/expert)."""
import json
import os
import unittest

from thbot.engine import VARIANTS, Board
from thbot.solver import Solver, params_for

DATA = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data", "expert")


class ExpertReplayTest(unittest.TestCase):
    def test_vampire_spawning_move_matches_expert(self):
        with open(os.path.join(DATA, "vampire_ucqDOO69Jx4.json"), encoding="utf-8") as f:
            d = json.load(f)
        b = Board.parse("\n".join(d["frames"][0]["board"]))
        b.charge = 20                      # throttle met (the expert's move did spawn a chest)
        dec = Solver(VARIANTS["vampire"].rules, params_for("chests", 2)).decide(b, 1000)
        self.assertEqual(divmod(dec.action, 8), tuple(d["expert_moves"][0]["pair_top"]))

    def test_vampire_last_piece_matches_expert(self):
        with open(os.path.join(DATA, "vampire_ucqDOO69Jx4.json"), encoding="utf-8") as f:
            ev = json.load(f)["events"][0]
        b = Board.parse("\n".join(ev["frames"][ev["expert_move"]["board_index"]]["board"]))
        b.charge = 0
        dec = Solver(VARIANTS["vampire"].rules, params_for("chests", 2)).decide(b, 1000)
        self.assertEqual(divmod(dec.action, 8), tuple(ev["expert_move"]["pair_top"]))


class AtlantisExpertTest(unittest.TestCase):
    """General strategy on the chest boards of a full expert Atlantis replay [VIDEO bNcmyfXYPoY]."""

    def test_general_extracts_on_expert_chest_boards(self):
        from thbot.chestplan import extract_cost
        from thbot.engine import EMPTY, LIVE_TM, W, UnknownRefill, apply
        from tools.expert_replay import to_board
        with open(os.path.join(DATA, "atlantis_bNcmyfXYPoY.json"), encoding="utf-8") as f:
            recs = json.load(f)["chest_boards"]
        self.assertEqual(len(recs), 85)

        def work(b):
            return sum(1 for ch in b.chests for x in (ch.c, ch.c + 1) for r in range(ch.r) if b.g[r * W + x] != EMPTY) \
                + sum(ch.r for ch in b.chests)
        rules = VARIANTS["atlantis"].rules
        progress = 0
        for rec in recs:
            b = to_board(rec["board"])
            d = Solver(rules, params_for("general", 1), LIVE_TM).decide(b, 200)
            nb = b.copy()
            st = apply(nb, d.action, rules, UnknownRefill())
            e1 = extract_cost(nb, unk_pen=1.0) if nb.chests else 0.0
            progress += bool(st.hauled or work(nb) < work(b) or e1 < extract_cost(b, unk_pen=1.0))
        # measured in 0.4 development: General 73, chest-first 0.3.0 70, coin objective 66 of 85
        self.assertGreaterEqual(progress, 68)

    def test_vampire_extracts_on_current_lair_boards(self):
        """Vampire strategy on the chest boards of two current-art lair recordings [VIDEO DVLWiHJgZRg, SfTsyytIeN4]."""
        from thbot.chestplan import extract_cost
        from thbot.engine import EMPTY, LIVE_TM, W, UnknownRefill, apply
        from tools.expert_replay import to_board
        recs = {}
        for name in ("lair_DVLWiHJgZRg.json", "lair_SfTsyytIeN4.json"):
            with open(os.path.join(DATA, name), encoding="utf-8") as f:
                recs[name] = json.load(f)["chest_boards"]
        self.assertEqual({k: len(v) for k, v in recs.items()},
                         {"lair_DVLWiHJgZRg.json": 12, "lair_SfTsyytIeN4.json": 57})

        def work(b):
            return sum(1 for ch in b.chests for x in (ch.c, ch.c + 1) for r in range(ch.r) if b.g[r * W + x] != EMPTY) \
                + sum(ch.r for ch in b.chests)
        rules = VARIANTS["vampire"].rules
        progress = {}
        for name, boards in recs.items():
            progress[name] = 0
            for rec in boards:
                b = to_board(rec["board"])
                b.charge = 0
                d = Solver(rules, params_for("chests", rules.max_chests), LIVE_TM).decide(b, 200)
                nb = b.copy()
                st = apply(nb, d.action, rules, UnknownRefill())
                e1 = extract_cost(nb, unk_pen=1.0) if nb.chests else 0.0
                progress[name] += bool(st.hauled or work(nb) < work(b) or e1 < extract_cost(b, unk_pen=1.0))
        # measured in 0.4 development: Vampire 9 and 48, General 8 and 47, coin objective 5 and 43. The experts made
        # one-move progress on only 1 and 7: they play setups, so this guards against regressions, not quality.
        self.assertGreaterEqual(progress["lair_DVLWiHJgZRg.json"], 8)
        self.assertGreaterEqual(progress["lair_SfTsyytIeN4.json"], 45)


class RescueTest(unittest.TestCase):
    def test_one_sided_last_piece_two_move_setup(self):
        # chest at rows 1-2, cols 2-3: col 3 is empty above it, col 2 keeps a '1' at row 0. The only run
        # window is cols 0-2 of row 0, which needs the '1' two rows down in column 0 brought up.
        b = Board.parse("211.0320\n03##2031\n10##1202\n02130123\n23013210\n31201032\n10322301\n02130123")
        b.charge = 0
        rules = VARIANTS["vampire"].rules
        dec = Solver(rules, params_for("chests", 2)).decide(b, 1000)
        self.assertEqual(dec.action, 8)                     # swap (1,0)/(2,0) first
        from thbot.engine import UnknownRefill, apply
        nb = b.copy()
        apply(nb, 8, rules, UnknownRefill())
        st = apply(nb, 0, rules, UnknownRefill())
        self.assertEqual(st.hauled, 1)


if __name__ == "__main__":
    unittest.main()
