"""Game-install discovery (thbot/sprites.py): works on any computer, with or without the game installed."""
import os
import tempfile
import unittest
from unittest import mock

from thbot import sprites


def _touch(*parts):
    os.makedirs(os.path.dirname(os.path.join(*parts)), exist_ok=True)
    with open(os.path.join(*parts), "wb") as f:
        f.write(b"PK\x05\x06" + b"\x00" * 18)          # an empty zip archive


class DiscoveryTest(unittest.TestCase):
    def setUp(self):
        self.td = tempfile.TemporaryDirectory()
        self.root = self.td.name
        self.env = mock.patch.dict(os.environ, {"LOCALAPPDATA": os.path.join(self.root, "local"),
                                                "ProgramFiles": os.path.join(self.root, "pf"),
                                                "ProgramFiles(x86)": os.path.join(self.root, "pf86")})
        self.env.start()
        for k in ("THBOT_HAUL_JAR", "THBOT_GAME_DIR"):
            os.environ.pop(k, None)
        self.steam = mock.patch.object(sprites, "_steam_libraries", return_value=[os.path.join(self.root, "steam")])
        self.steam.start()
        self.dev = mock.patch.object(sprites, "_dev_paths", return_value=[])
        self.dev.start()
        sprites.set_game_dir(None)

    def tearDown(self):
        sprites.set_game_dir(None)
        self.dev.stop()
        self.steam.stop()
        self.env.stop()
        self.td.cleanup()

    def test_nothing_installed(self):
        self.assertIsNone(sprites.find_jar())
        self.assertIsNone(sprites.find_game_file(sprites.BOOT_JAR))

    def test_standard_per_user_install(self):
        game = os.path.join(self.root, "local", "Puzzle Pirates")
        _touch(game, "app", "rsrc", "bundles", "media", sprites.JAR_NAME)
        _touch(game, "app", "code", sprites.BOOT_JAR)
        sprites.refresh()
        self.assertTrue(sprites.find_jar().startswith(game))
        self.assertTrue(sprites.find_game_file(sprites.BOOT_JAR).startswith(game))

    def test_steam_library(self):
        game = os.path.join(self.root, "steam", "steamapps", "common", "Puzzle Pirates")
        _touch(game, "rsrc", "bundles", "media", sprites.JAR_NAME)
        sprites.refresh()
        self.assertTrue(sprites.find_jar().startswith(game))

    def test_chosen_folder_wins_and_unusual_layout_is_searched(self):
        _touch(self.root, "local", "Puzzle Pirates", "app", "rsrc", "bundles", "media", sprites.JAR_NAME)
        chosen = os.path.join(self.root, "Games", "My Pirates")
        _touch(chosen, "client", "data", sprites.JAR_NAME)
        sprites.set_game_dir(chosen)
        self.assertEqual(sprites.find_jar(), os.path.join(chosen, "client", "data", sprites.JAR_NAME))

    def test_environment_override(self):
        jar = os.path.join(self.root, "copy", sprites.JAR_NAME)
        _touch(jar)
        with mock.patch.dict(os.environ, {"THBOT_HAUL_JAR": jar}):
            sprites.refresh()
            self.assertEqual(sprites.find_jar(), jar)


if __name__ == "__main__":
    unittest.main()
