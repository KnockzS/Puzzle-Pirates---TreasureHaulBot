"""Extraction estimate (thbot/chestplan.py): boards that exposed its errors in simulation (0.3 development)."""
import unittest

from thbot import chestplan as cp
from thbot.engine import Board

HARD = 18.0     # solver's hard_e: at or above it a chest is treated as gem-dependent


def E(txt):
    cp._CACHE.clear()
    return cp.extract_cost(Board.parse(txt), unk_pen=1.0)


class ExtractCostTest(unittest.TestCase):
    def test_no_chest_and_bare_chest(self):
        self.assertEqual(E("01230123\n" * 8), 0.0)
        self.assertEqual(E("##012301\n##123012\n" + "01230123\n" * 6), 0.0)

    def test_a_gem_fires_once(self):
        # one emerald covers (0,1); the rollout used to re-use it for each piece floating into that cell
        b = "23212301\n12.20133\n22.01020\n2##123R3\n3##03221\n02113103\n3220221E\n13112110"
        self.assertGreaterEqual(E(b), HARD)

    def test_run_through_the_other_stack_clears_its_piece(self):
        # col1 [2,1,2,3] / col2 [1,1,0]: every joint run also empties col2's matching piece; col1 then
        # has no partner colours left (it sits next to the edge): gem-dependent
        b = ("12132310\n31123220\n02012113\n13.E1322\n2##33122\n3##30300\n12300120\n12212003")
        self.assertGreaterEqual(E(b), HARD)

    def test_colour_dead_edge_chest(self):
        # chest at the left edge: col0's '3' can only leave with a '3' in col1's stack, which has none
        b = "32211331\n.0030033\n##102211\n##331330\n03301202\n21132132\n32211201\n03133202"
        self.assertGreaterEqual(E(b), HARD)

    def test_one_sided_central_chest_is_cheap(self):
        # live board n16: chest under (0,4) only, free columns on both sides: a few setup swaps
        import json
        import os
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        with open(os.path.join(root, "data", "live", "atlantis_v020.json"), encoding="utf-8") as f:
            fix = json.load(f)
        rec = next(r for r in fix["boards"] if r["n"] == 16)
        self.assertLess(E(rec["board"].replace(" ", "\n")), 8.0)

    def test_other_chests_stack_piece_is_used_once(self):
        # Vampire sim seed 10: chest (3,2) [col2 '2' / col3 '3','3','2'] can clear one '3' through the dead
        # chest's single col5 '3', and that piece is then gone. Reusing it rated the chest 3 moves while
        # nothing could be done, and the bot alternated two idle swaps for 90 s.
        b = "13232310\n30.33##1\n33.22##3\n22##3013\n30##1122\n22110332\n33132001\n11313312"
        cp._CACHE.clear()
        costs = cp.chest_costs(Board.parse(b), unk_pen=1.0)
        self.assertTrue(all(c >= HARD for c in costs), costs)


if __name__ == "__main__":
    unittest.main()


class ShakeCycleTest(unittest.TestCase):
    """Vampire seed 5029 (0.4 development): with nothing worth doing in the horizon, the idle 'shake' chose by
    neighbour pairs alone and cycled through the same 4 boards for 88 s (0 hauls)."""

    def test_shake_avoids_boards_already_played_from(self):
        from thbot.engine import VARIANTS, W
        from thbot.solver import Solver, params_for, _bkey
        b = Board.parse("12.22302\n00.02101\n12.11323\n30.01011\n1##20020\n3##00220\n01213131\n00202332")
        s = Solver(VARIANTS["vampire"].rules, params_for("chests", 2))
        acts = [i for i in range(64 - W) if b.g[i] < 4 and b.g[i + W] < 4 and b.g[i] != b.g[i + W]]
        first = s._shake(b, acts)
        nb = b.copy()
        nb.g[first], nb.g[first + W] = nb.g[first + W], nb.g[first]
        s._hist.extend([_bkey(nb)] * 3)                   # that board was already played from, repeatedly
        self.assertNotEqual(s._shake(b, acts), first)


class GemRescueTest(unittest.TestCase):
    """0.5: a chest the structural check calls gem-dependent is extractable when a clickable gem removes its
    blocker (the strong lair player hauled 26 chests out of such states, SfTsyytIeN4)."""
    # the colour-dead edge chest above, with a ruby at (0,4): it clears row 0, both stacks' top pieces
    B = "3221R331\n.0030033\n##102211\n##331330\n03301202\n21132132\n32211201\n03133202"

    def tearDown(self):
        cp.GEM_RESCUE = True

    def test_ruby_makes_the_chest_live(self):
        cp.GEM_RESCUE = False
        self.assertGreaterEqual(E(self.B), HARD)
        cp.GEM_RESCUE = True
        self.assertLess(E(self.B), HARD)


class StackGemTest(unittest.TestCase):
    """A gem fires only in a pair with a coin. One that sits alone on a chest (row 0 above it, the chest below,
    and nothing refills there) can never be fired; the estimate called it 1 move and the General strategy
    waited 110 moves in front of it (Atlantis with Spoils, seed 7011, 0.5 development)."""
    LONE = "23.E0030\n03##3223\n10##1301\n20032102\n32210011\n01323123\n33033120\n02112032"
    # the same emerald with a coin under it in its stack: fire it (1 move), then the coin is left
    PAIRED = "23.E0030\n03.3322 3\n10##1301\n20##2102\n32210011\n01323123\n33033120\n02112032".replace(" ", "")

    def test_lone_gem_on_a_chest_is_not_one_move(self):
        self.assertGreaterEqual(E(self.LONE), HARD)

    def test_gem_with_a_coin_neighbour_is_still_cheap(self):
        b = Board.parse(self.PAIRED)
        self.assertEqual([(c.r, c.c) for c in b.chests], [(2, 2)])
        self.assertLess(E(self.PAIRED), HARD)


class StackedChestTest(unittest.TestCase):
    B = ("01230123\n12301230\n23##2301\n30##3012\n01200123\n12##1230\n23##2301\n30123012")

    def tearDown(self):
        cp.STACKED = True

    def test_lower_chest_costs_upper_plus_remainder(self):
        cp._CACHE.clear()
        b = Board.parse(self.B)
        up, lo = sorted(b.chests, key=lambda o: o.r)
        costs = dict(zip((id(o) for o in b.chests), cp.chest_costs(b, unk_pen=1.0)))
        e_up, e_lo = costs[id(up)], costs[id(lo)]
        self.assertIsInstance(e_lo, cp.Stacked)
        self.assertGreater(e_lo.rest, 0.0)                      # the row-4 pieces between the chests
        self.assertAlmostEqual(float(e_lo), e_up + e_lo.rest)
        self.assertFalse(cp.hopeless(e_lo, HARD))

    def test_switch_off_restores_blocked_none(self):
        cp.STACKED = False
        cp._CACHE.clear()
        b = Board.parse(self.B)
        self.assertEqual(sum(e is None for e in cp.chest_costs(b, unk_pen=1.0)), 1)
        self.assertTrue(cp.hopeless(None, HARD))
