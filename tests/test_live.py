"""Regression fixtures from the live Atlantis test with v0.2.0 (v0.2.0 stalled on a chest while it
cleared coins). The chest-first objective must make extraction progress on these boards."""
import json
import os
import unittest

from thbot.chestplan import extract_cost
from thbot.engine import EMPTY, LIVE_TM, W, Board, UnknownRefill, apply
from thbot.runtime import variant_setup
from thbot.solver import Solver, params_for
from thbot.sprites import find_jar

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FIX = os.path.join(ROOT, "data", "live", "atlantis_v020.json")


def work(b):
    """Pieces above the chests plus chest rows (both fall as extraction progresses)."""
    return sum(1 for ch in b.chests for x in (ch.c, ch.c + 1) for r in range(ch.r) if b.g[r * W + x] != EMPTY) \
        + sum(ch.r for ch in b.chests)


class LiveAtlantisTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with open(FIX, encoding="utf-8") as f:
            cls.boards = json.load(f)["boards"]
        cls.rules, cls.obj, cls.mc = variant_setup("ordinary", chest_sea=True)

    def _after(self, b, a):
        nb = b.copy()
        st = apply(nb, a, self.rules, UnknownRefill())
        return nb, st

    def test_fixture_complete(self):
        self.assertEqual(len(self.boards), 16)
        for rec in self.boards:
            self.assertTrue(Board.parse(rec["board"].replace(" ", "\n")).chests)

    def test_chest_first_makes_progress(self):
        progress, lines = 0, []
        for rec in self.boards:
            b = Board.parse(rec["board"].replace(" ", "\n"))
            d = Solver(self.rules, params_for(self.obj, self.mc), LIVE_TM).decide(b, 200)
            nb, st = self._after(b, d.action)
            e0, e1 = extract_cost(b, unk_pen=1.0), extract_cost(nb, unk_pen=1.0) if nb.chests else 0.0
            ok = st.hauled or work(nb) < work(b) or e1 < e0
            progress += bool(ok)
            lines.append(f"n{rec['n']} a{d.action} E {e0}->{e1} work {work(b)}->{work(nb)}")
        # v0.2.0's own moves made progress on 6 of these 16 boards; the chest-first objective on 15
        self.assertGreaterEqual(progress, 13, "\n".join(lines))

    def test_immediate_raise_is_taken(self):
        """Move 4: a one-move chest raise was available; v0.2.0 cleared 4 unrelated coins instead."""
        rec = next(r for r in self.boards if r["n"] == 4)
        b = Board.parse(rec["board"].replace(" ", "\n"))
        d = Solver(self.rules, params_for(self.obj, self.mc), LIVE_TM).decide(b, 200)
        nb, _ = self._after(b, d.action)
        self.assertLess(work(nb), work(b))
        nb0, _ = self._after(b, rec["v020_action"])
        self.assertEqual(work(nb0), work(b))


if __name__ == "__main__":
    unittest.main()


class LiveVampireTest(unittest.TestCase):
    """Boards from the live Vampire tests with v0.2.0. Execution failed there (clicks hit the pair
    one row above, or the game's stale cursor pair); the solver must still find the chest raise."""

    @classmethod
    def setUpClass(cls):
        with open(os.path.join(ROOT, "data", "live", "vampire_v020.json"), encoding="utf-8") as f:
            cls.boards = json.load(f)["boards"]
        from thbot.engine import VARIANTS
        cls.rules = VARIANTS["vampire"].rules

    def _board(self, k):
        b = Board.parse(self.boards[k]["board"].replace(" ", "\n"))
        b.charge = 15
        return b

    def _decide(self, b):
        return Solver(self.rules, params_for("chests", 2), LIVE_TM).decide(b, 200).action

    def test_chest_raise_taken(self):
        b = self._board(-1)                        # chest at rows 3-4 under 2+2 pieces; move 20 lifts it
        nb = b.copy()
        apply(nb, self._decide(b), self.rules, UnknownRefill())
        self.assertLess(work(nb), work(b))

    def test_setup_enables_raise(self):
        from thbot.engine import legal_actions
        for k in (2, 3):                           # no raise exists yet: the move must create one
            b = self._board(k)
            nb = b.copy()
            apply(nb, self._decide(b), self.rules, UnknownRefill())
            best = min(work(self._after(nb, a)) for a in legal_actions(nb.g, self.rules))
            self.assertLess(best, work(b), f"board {k}")

    def _after(self, b, a):
        nb = b.copy()
        apply(nb, a, self.rules, UnknownRefill())
        return nb


@unittest.skipUnless(find_jar() is not None, "Puzzle Pirates game files not found")
class LiveMisclickTest(unittest.TestCase):
    """Vampire live move 2 (v0.2.0): aimed at pair 13, the game swapped pair 5 (one row above). The
    result must be recognised as that pair, and the row offset corrected."""

    def test_offset_pair_detected(self):
        from thbot.engine import VARIANTS
        from thbot.recognize import Read
        from thbot.runtime import Config, Runtime
        from thbot.sim import SimTable
        with open(os.path.join(ROOT, "data", "live", "vampire_v020.json"), encoding="utf-8") as f:
            rec = next(r for r in json.load(f)["boards"] if r["n"] == 2)
        b = Board.parse(rec["board"].replace(" ", "\n"))
        after = Board.parse(rec["live_after"].replace(" ", "\n"))
        table = SimTable("vampire", seed=0)
        rt = Runtime(table.grab, table, Config(), None, sleep=lambda x: None)
        rd2 = Read("vampire", after.g, after.chests, None, [], 0, (44, 185))
        got = rt._misclick(b, rd2, 13, VARIANTS["vampire"].rules, rec["agree"])
        self.assertEqual(got, 5)
