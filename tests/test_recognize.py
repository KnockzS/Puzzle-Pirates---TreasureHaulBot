import importlib.util
import random
import unittest

import numpy as np

from thbot.engine import CHEST, EMPTY, EMERALD, RUBY, UNKNOWN, gen_board
from thbot.render import in_client, render
from thbot.sprites import find_jar

HAVE_JAR = find_jar() is not None


def sample_board(rng, chests=((4, 3),), gaps=True):
    b = gen_board(rng, chests=chests)
    g = b.g
    for _ in range(3):
        g[rng.randrange(64)] = rng.choice((RUBY, EMERALD))
    for ch in b.chests:
        for k in ch.cells():
            g[k] = CHEST
    if gaps:   # empty cells just above the first chest in its right column (no refill above chests)
        ch = b.chests[0]
        g[(ch.r - 1) * 8 + ch.c + 1] = EMPTY
    return b


@unittest.skipUnless(HAVE_JAR, "Treasure Haul media JAR not installed")
class RecognizeTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from thbot.recognize import Recognizer
        cls.rec = Recognizer()

    def check(self, variant, noise=0.0, cursor=None, blur=False, seeds=range(5)):
        art = self.rec.models[variant].art
        for s in seeds:
            rng = random.Random(s)
            b = sample_board(rng)
            b.chests[0].kind = s % 3
            panel = render(b, art, cursor_top=cursor, noise=noise, rng=np.random.default_rng(s))
            if blur:
                import cv2
                panel = cv2.GaussianBlur(panel, (5, 5), 1.2)
            img = in_client(panel)
            self.rec.variant = None
            self.assertEqual(self.rec.locate(img), variant)
            rd = self.rec.read(img)
            covered = {cursor, cursor + 8} if cursor is not None else set()
            got = [t if (i in covered and a == UNKNOWN) else a for i, (a, t) in enumerate(zip(rd.grid, b.g))]
            self.assertEqual(got, b.g, f"{variant} seed {s}\n{rd.text()}\nvs\n{b.text()}")
            self.assertEqual([(c.r, c.c) for c in rd.chests], [(c.r, c.c) for c in b.chests])

    def test_clean_all_variants(self):
        for v in ("ordinary", "vampire", "werewolf"):
            self.check(v)

    def test_noise_and_cursor(self):
        for v in ("ordinary", "vampire"):
            self.check(v, noise=6.0, cursor=3 * 8 + 2)

    @unittest.skipUnless(importlib.util.find_spec("cv2"), "OpenCV (optional, test only) is not installed")
    def test_blur(self):
        self.check("vampire", blur=True, seeds=range(3))

    def test_no_board(self):
        self.rec.variant = None
        img = np.full((600, 800, 3), 90, np.float32)
        self.assertIsNone(self.rec.locate(img))


if __name__ == "__main__":
    unittest.main()
