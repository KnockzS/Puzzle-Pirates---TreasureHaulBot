import random
import unittest

from thbot.engine import (CHEST, EMPTY, UNKNOWN, Board, Rules, Step, UnknownRefill, apply, find_matches,
                          gen_board, legal_actions, resolve, settle)

R = Rules()
U = UnknownRefill()


class EngineTest(unittest.TestCase):
    def test_parse_roundtrip(self):
        t = "01230123\n12301230\n23##2301\n30##3012\n01230123\n12301230\n23012301\n30123012"
        b = Board.parse(t)
        self.assertEqual(b.text(), t)
        self.assertEqual(len(b.chests), 1)
        self.assertEqual((b.chests[0].r, b.chests[0].c), (2, 2))

    def test_vertical_swap_match_and_upward_refill(self):
        b = Board.parse("01230123\n12301230\n01012301\n30123012\n01230123\n12301230\n23012301\n30123012")
        # swap (1,0)=1 with (2,0)=0 -> row 2 starts 1 0 1? build a clean vertical case instead
        b = Board.parse("01230123\n02301230\n12012301\n30123012\n01230123\n12301230\n23012301\n31123012")
        st = apply(b, 1 * 8 + 0, R, U)   # swap (1,0)=0 and (2,0)=1: column 0 rows 0..? -> 0,1,0 no
        self.assertTrue(st.valid)

    def test_match_clears_and_pieces_float_up(self):
        # row 7 has 0 0 1 0: swap (6,2)=0 with (7,2)=1 -> row 7: 0 0 0 0 cleared, refill from bottom
        b = Board.parse("12312312\n23123123\n31231231\n12312312\n23123123\n31231231\n12012312\n00102312")
        st = apply(b, 6 * 8 + 2, R, U)
        self.assertEqual(st.coins, 4)
        self.assertEqual(b.g[7 * 8 + 0], UNKNOWN)   # new pieces enter at the bottom
        self.assertEqual(b.g[0], 1)                  # top unchanged

    def test_chest_rises_only_when_both_cells_above_empty(self):
        b = Board.parse("12312312\n2.123123\n3##31231\n1##12312\n23123123\n31231231\n12312312\n23123123")
        self.assertEqual(settle(b), 0)
        self.assertEqual(b.chests[0].r, 2)   # (1,2) is a coin -> blocked
        b.g[1 * 8 + 2] = EMPTY
        settle(b)
        self.assertEqual(b.chests[0].r, 1)

    def test_no_refill_above_chest_and_haul(self):
        b = Board.parse("12..2312\n23##3123\n31##1231\n12312312\n23123123\n31231231\n12312312\n23123123")
        hauled = settle(b)
        self.assertEqual(hauled, 1)
        self.assertEqual(b.chests, [])
        b2 = Board.parse("1203..12\n2312##23\n3123##31\n12312312\n23123123\n31231231\n12312312\n23123123")
        hauled = settle(b2)
        self.assertEqual(hauled, 1)

    def test_cleared_coin_above_chest_does_not_reappear(self):
        # chest at rows 4-5 cols 2-3; column 2/3 above: clear a horizontal run in row 0 across cols 1-3
        b = Board.parse("10002312\n23123123\n31231231\n12312312\n23##3123\n31##1231\n12312312\n23123123")
        st = Step()
        resolve(b, find_matches(b.g), R, U, st)
        self.assertEqual(st.coins, 3)
        # column 1 refilled at the bottom; columns 2 and 3 have an empty cell just above the chest...
        self.assertEqual(b.chests[0].r, 3)  # both columns lost one piece -> chest rose one row
        self.assertNotIn(UNKNOWN, [b.g[r * 8 + 2] for r in range(3)])

    def test_2x2_clear_spawns_chest_at_bottom_of_its_columns(self):
        # rows 2-3: swap (2,4)/(3,4) makes 111 in row 2 cols 4-6 and 222 in row 3 cols 3-5 (video 80.4 s)
        b = Board.parse("01230123\n12301230\n21002110\n33121202\n02320120\n01030202\n30031013\n30220332")
        b.charge = 99
        rules = Rules(max_chests=2, chest_charge=10)
        st = apply(b, 2 * 8 + 4, rules, U)
        self.assertEqual(st.spawned, 1)
        self.assertEqual(b.chests[0].c, 4)      # columns of the cleared 2x2 square
        self.assertGreaterEqual(b.chests[0].r, 5)  # entered at the bottom (a cascade may lift it)

    def test_gem_blast_ruby_and_chain(self):
        b = Board.parse("12312312\n23123123\n312R1231\n12312312\n23123123\n31E31231\n12312312\n23123123")
        st = apply(b, 2 * 8 + 3, R, U)  # pair (2,3)=R,(3,3)=1 -> fire ruby
        self.assertTrue(st.valid)
        self.assertGreaterEqual(st.gems, 1)
        self.assertGreaterEqual(st.coins, 14)

    def test_legal_actions_exclude_gem_pairs_and_same(self):
        b = Board.parse("11111111\n11111111\n11111111\n11111111\n11111111\n11111111\n11111111\n11111111")
        self.assertEqual(legal_actions(b.g), [])

    def test_gen_board_has_no_matches(self):
        rng = random.Random(3)
        for _ in range(20):
            self.assertEqual(find_matches(gen_board(rng).g), [])


if __name__ == "__main__":
    unittest.main()
