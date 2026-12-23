import ast
import os
import threading
import unittest

from thbot.engine import Chest
from thbot.recognize import Recognizer
from thbot.runtime import Config, Runtime, chest_changes, pair_point
from thbot.sim import SimTable
from thbot.sprites import BOOT_JAR, find_game_file, find_jar

# Tests that render or read the game's art need the player's Puzzle Pirates installation (never bundled).
HAVE_GAME = find_jar() is not None
needs_game = unittest.skipUnless(HAVE_GAME, "Puzzle Pirates game files not found")

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
INPUT_NAMES = {"SendInput", "mouse_event", "keybd_event", "SetCursorPos", "PostMessageW", "SendMessageW",
               "PostMessageA", "SendMessageA", "pyautogui", "pynput", "Robot"}
_REC = None


def rec():
    global _REC
    if _REC is None:
        _REC = Recognizer()
    _REC.variant = None
    return _REC


class SafetyTest(unittest.TestCase):
    def test_only_inputs_module_sends_input(self):
        offenders = []
        for d, _, files in os.walk(os.path.join(ROOT, "thbot")):
            for f in files:
                if not f.endswith(".py") or f == "inputs.py":
                    continue
                with open(os.path.join(d, f), encoding="utf-8") as fh:
                    tree = ast.parse(fh.read())
                for node in ast.walk(tree):
                    name = getattr(node, "attr", None) or getattr(node, "id", None)
                    if name in INPUT_NAMES:
                        offenders.append((f, name))
                    if isinstance(node, (ast.Import, ast.ImportFrom)):
                        for a in node.names:
                            if a.name.split(".")[0] in INPUT_NAMES:
                                offenders.append((f, a.name))
        self.assertEqual(offenders, [])

    def test_clicker_refuses_unarmed(self):
        from thbot.inputs import Clicker
        with self.assertRaises(PermissionError):
            Clicker(1, "Puzzle Pirates", armed=False)

    @needs_game
    def test_stop_event_ends_run(self):
        table = SimTable("vampire", seed=4)
        stop = threading.Event()
        stop.set()
        s = Runtime(table.grab, table, Config(), rec(), stop=stop, sleep=lambda s: None).run()
        self.assertEqual((s.moves, table.clicks), (0, 0))


class PipelineTest(unittest.TestCase):
    @needs_game
    def test_plays_simulated_tables(self):
        for variant, art in (("vampire", "vampire"), ("atlantis", "ordinary")):
            with self.subTest(variant=variant):
                table = SimTable(variant, seed=3, art=art, noise=4.0, lag_frames=2)
                r = rec()
                s = Runtime(table.grab, table, Config(max_moves=25), r, sleep=lambda s: None).run()
                self.assertEqual((s.moves, table.ignored, s.failed), (25, 0, 0))
                self.assertEqual(s.variant, art)
                self.assertEqual((s.spawned, s.hauled), (table.game.spawned, table.game.hauled))
                img, _ = table.grab()
                self.assertEqual(r.read(img).grid, table.game.board.g)

    @needs_game
    def test_calibration_evidence(self):
        import json
        import tempfile
        from thbot.runtime import RunLog
        with tempfile.TemporaryDirectory() as td:
            table = SimTable("vampire", seed=5, noise=3.0, lag_frames=2)
            log = RunLog(td)
            s = Runtime(table.grab, table, Config(max_moves=4, evidence="calibration", seq_moves=2), rec(), log,
                        sleep=lambda x: None).run()
            self.assertEqual(s.moves, 4)
            files = os.listdir(log.dir)
            self.assertTrue(any(f.startswith("seq_001_pre") for f in files))
            self.assertTrue(any(f.startswith("seq_002_") for f in files))
            self.assertFalse(any(f.startswith("seq_003_") for f in files))
            self.assertTrue(any(f.startswith("snap_") for f in files))
            with open(os.path.join(log.dir, "events.jsonl"), encoding="utf-8") as fh:
                moves = [json.loads(x) for x in fh if '"ev": "move"' in x]
            self.assertEqual(len(moves), 4)
            self.assertTrue(all(m["trace"] and m["after"] and m["pred"] for m in moves))
            self.assertTrue(any(c > 0 for m in moves for _, c, _ in m["trace"]))

    def test_duty_report_detector(self):
        import numpy as np
        from unittest import mock
        from thbot import duty
        t = (np.random.default_rng(0).random((16, 89)) > 0.6).astype(np.float64)   # stand-in title mask
        with mock.patch.object(duty, "_title", return_value=t):
            img = np.full((600, 800, 3), 50, np.float32)
            self.assertLess(duty.duty_score(img), duty.MIN_SCORE)
            img[120:120 + t.shape[0], 150:150 + t.shape[1]] = (t * 255)[..., None]
            self.assertGreater(duty.duty_score(img), 0.95)
            self.assertIsNone(duty.duty_score(np.zeros((300, 400, 3), np.float32)))
        with mock.patch.object(duty, "_title", return_value=None):          # no game font: detector off
            self.assertIsNone(duty.duty_score(np.full((600, 800, 3), 50, np.float32)))

    @unittest.skipUnless(find_game_file(BOOT_JAR), "Puzzle Pirates font file (yohoho-boot.jar) not found")
    def test_duty_title_from_game_font(self):
        from thbot import duty
        duty._title.cache_clear()
        self.assertEqual(duty._title().shape, (16, 89))      # the title's ink box in the classic client

    def test_pair_point_targets_pair_under_measured_cursor_model(self):
        for i in range(56):
            x, y = pair_point((44, 185), i)
            r, c = divmod(i, 8)
            self.assertEqual((x - 44) // 45, c)
            self.assertEqual((y - 185) // 45 - 1, r)          # the pair whose lower cell is under the pointer
            self.assertLess(y, 185 + 8 * 45)

    def test_chest_changes_haul_and_spawn_same_move(self):
        self.assertEqual(chest_changes([Chest(1, 3)], [Chest(6, 3)]), (1, 1))
        self.assertEqual(chest_changes([Chest(4, 2), Chest(3, 5)], [Chest(2, 2)]), (1, 0))
        self.assertEqual(chest_changes([], [Chest(6, 1), Chest(6, 4)]), (0, 2))


class ChestSeaAndSettleTest(unittest.TestCase):
    """Fixes from the live Atlantis test with v0.2.0."""

    def test_variant_setup_modes(self):
        from thbot.runtime import variant_setup
        self.assertEqual(variant_setup("ordinary")[1], "haul")
        self.assertEqual(variant_setup("ordinary", True)[1], "general")
        self.assertEqual(variant_setup("vampire", True)[1], "chests")

    @needs_game
    def test_art_change_without_a_closed_puzzle_relocates(self):
        """A recognizer still locked on lair art reads an ordinary board as mostly unclear cells (not as no
        board): play must relocate by itself instead of waiting forever [offline harness, 0.5 dev]."""
        r = rec()
        self.assertIsNotNone(r.read(SimTable("vampire", seed=4).grab()[0]))
        self.assertEqual(r.variant, "vampire")
        table = SimTable("atlantis", seed=3, art="ordinary", noise=3.0, lag_frames=1)
        t = [0.0]
        rt = None

        def sleep(s):
            t[0] += s
            if t[0] > 60.0:
                rt.stop.set()
        rt = Runtime(table.grab, table, Config(max_moves=3), r, sleep=sleep, clock=lambda: t[0])
        s = rt.run()
        self.assertEqual(s.moves, 3)
        self.assertEqual(r.variant, "ordinary")
        self.assertLess(t[0], 10.0)

    @needs_game
    def test_chest_on_ordinary_art_switches_to_chest_objective(self):
        table = SimTable("atlantis", seed=3, art="ordinary", noise=3.0, lag_frames=1)
        rt = Runtime(table.grab, table, Config(max_moves=60), rec(), sleep=lambda s: None)
        rt.run()
        self.assertGreater(table.game.spawned, 0)
        self.assertTrue(rt._chest_sea)
        solver = rt._solvers[("ordinary", True)][0]
        self.assertEqual((solver.p.objective, solver.p.goal), ("general", 1))

    def _scripted(self, grids):
        from types import SimpleNamespace as NS
        from thbot.engine import UNKNOWN
        t = [0.0]
        rt = Runtime(lambda: (None, {}), None, Config(), rec(),
                     sleep=lambda s: t.__setitem__(0, t[0] + 0.1), clock=lambda: t[0])
        it = iter(grids)

        def read():
            g = next(it, grids[-1])
            return None, NS(grid=g, chests=[], variant="ordinary", unknown=sum(v == UNKNOWN for v in g)), {}
        rt._read = read
        return rt, t

    @needs_game
    def test_slow_cascade_is_not_a_failed_move(self):
        from thbot.engine import UNKNOWN
        g0, g1 = [0] * 64, [1] * 64
        unclear = list(g1)
        unclear[5] = UNKNOWN                      # overlay text over one cell for 3 s
        rt, t = self._scripted([unclear] * 30 + [g1] * 5)
        img, rd = rt.wait_stable(timeout_s=2.0, differs_from=(tuple(g0), (), "ordinary"), ref=g0)
        self.assertIsNotNone(rd)
        self.assertEqual(rd.grid, g1)

    @needs_game
    def test_persistent_unclear_cell_is_played_around(self):
        """An unclear cell that never changes and has no cursor over it must not stall play forever."""
        from thbot.engine import UNKNOWN
        g = [(i // 8 + 2 * (i % 8)) % 4 for i in range(64)]      # no runs: a settled board
        g[30] = UNKNOWN
        rt, t = self._scripted([g] * 200)
        img, rd = rt.wait_stable()
        self.assertIsNotNone(rd)
        self.assertGreaterEqual(t[0], rt.cfg.unclear_accept_s)
        self.assertLess(t[0], rt.cfg.unclear_accept_s + 1.0)
        t0 = t[0]
        img, rd = rt.wait_stable()                   # the same cell next time: no new wait
        self.assertIsNotNone(rd)
        self.assertLess(t[0] - t0, 0.5)
        g2 = list(g)
        g2[30] = 0
        rt2, _ = self._scripted([g2] * 5)
        rt2._stuck = {30}
        rt2.wait_stable()
        self.assertEqual(rt2._stuck, set())          # it read clearly once: no longer excused

    @needs_game
    def test_unchanged_board_still_fails_at_change_timeout(self):
        g0 = [0] * 64
        rt, t = self._scripted([g0] * 100)
        img, rd = rt.wait_stable(timeout_s=2.0, differs_from=(tuple(g0), (), "ordinary"), ref=g0)
        self.assertIsNone(rd)
        self.assertLess(t[0], 3.0)


class LiveCursorTest(unittest.TestCase):
    """Vampire live test with v0.2.0: the game acts on its own cursor, which lags pointer motion and
    sometimes misses it; the bot clicked a stale pair (no change, or the previous pair swapped back)."""

    @needs_game
    def test_never_clicks_a_stale_pair(self):
        for variant, art in (("vampire", "vampire"), ("atlantis", "ordinary")):
            with self.subTest(variant=variant):
                table = SimTable(variant, seed=7, art=art, noise=3.0, lag_frames=2,
                                 live_cursor=True, cursor_delay=2, drop_motion=0.35)
                s = Runtime(table.grab, table, Config(max_moves=25), rec(), sleep=lambda x: None).run()
                self.assertEqual(s.moves, 25)
                self.assertEqual((table.stale_clicks, table.ignored), (0, 0))


class UnclearUnderGameCursorTest(unittest.TestCase):
    """A v0.2.0 Vampire live run: the game's cursor sat on pair 4 (one row above our target 12) and hid
    cell 4; only cells under our own pair were tolerated, so the stable board was never accepted and the run
    ended on "board cells unclear"."""

    @needs_game
    def test_cell_under_the_seen_game_cursor_is_tolerated(self):
        from thbot.engine import UNKNOWN
        from thbot.recognize import Read
        table = SimTable("vampire", seed=0)
        rt = Runtime(table.grab, table, Config(), rec(), sleep=lambda x: None)
        rt._last_pair = (12, 20)
        grid = [0, 1, 2, 3] * 16
        grid[4] = UNKNOWN
        rd = Read("vampire", grid, [], None, [], 1, (44, 185), cursor=(4, (0, 0)))
        self.assertTrue(rt._acceptable(rd))
        rd.cursor = None                       # not seen: still refused (it may be motion)
        self.assertFalse(rt._acceptable(rd))
        grid[30] = UNKNOWN                     # an unclear cell elsewhere: refused
        rd2 = Read("vampire", grid, [], None, [], 2, (44, 185), cursor=(4, (0, 0)))
        self.assertFalse(rt._acceptable(rd2))


class StreamlinedRuntimeTest(unittest.TestCase):
    """hand movement is a short yield (no pause, no re-START); boards are acted on only
    once settled."""

    def test_hand_movement_yields_then_resumes(self):
        from unittest import mock
        import thbot.inputs as inputs
        c = inputs.Clicker(1, "Puzzle Pirates", armed=True, hand_quiet_s=0.05)
        c.placed = (100, 100)
        with mock.patch.object(inputs, "cursor_pos", return_value=(140, 120)):
            with self.assertRaises(inputs.NotReady):
                c._yield_to_hand()                 # moved by hand: nothing is sent
            with self.assertRaises(inputs.NotReady):
                c._yield_to_hand()                 # still within the quiet time
            import time
            time.sleep(0.06)
            c._yield_to_hand()                     # still long enough: the bot takes the pointer back
        self.assertIsNone(c.placed)
        self.assertFalse(hasattr(inputs, "OperatorMoved"))

    def test_settled(self):
        from thbot.engine import Board
        from thbot.runtime import settled
        b = Board.parse("01230123\n12301230\n23012301\n30123012\n01230123\n12301230\n23012301\n30123012")
        self.assertTrue(settled(b.g, b.chests))
        m = Board.parse("00030123\n12301230\n23012301\n30123012\n01230123\n12301230\n23012301\n30123012")
        self.assertFalse(settled(m.g, m.chests))   # pending match
        e = Board.parse("0.230123\n12301230\n23012301\n30123012\n01230123\n12301230\n23012301\n30123012")
        self.assertFalse(settled(e.g, e.chests))   # a piece below an empty cell floats up
        ch = Board.parse("0123.123\n1230..30\n2301##01\n3012##12\n01230123\n12301230\n23012301\n30123012")
        self.assertFalse(settled(ch.g, ch.chests))  # chest free to rise
        ok = Board.parse("01230123\n1230.230\n2301##01\n3012##12\n01230123\n12301230\n23012301\n30123012")
        self.assertTrue(settled(ok.g, ok.chests))  # one empty above a chest stays empty: settled


if __name__ == "__main__":
    unittest.main()
