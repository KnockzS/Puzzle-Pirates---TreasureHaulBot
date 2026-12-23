"""Game sprites, read from the player's own Puzzle Pirates installation. The client's media JAR is opened as a
zip: it is never executed, copied or redistributed.

Where the game is looked for (first match wins):
  1. THBOT_HAUL_JAR (the JAR file itself) or THBOT_GAME_DIR (a game folder) in the environment;
  2. the folder chosen in the launcher (Advanced settings > Game folder), see set_game_dir();
  3. the standard per-user install, %LOCALAPPDATA%\\Puzzle Pirates;
  4. Program Files folders and Steam libraries (steamapps\\common\\Puzzle Pirates);
  5. for developers: assets/game_sprites/ in the source tree, or next to the program.
Inside a game folder a file is found at its usual place (app\\rsrc\\bundles\\media for the puzzle art,
app\\code for the boot JAR with the fonts) or by a short, bounded search.
"""
from __future__ import annotations

import io
import os
import sys
import zipfile
from dataclasses import dataclass
from functools import lru_cache

import numpy as np
from PIL import Image

JAR_NAME = "yohoho-puzzle-duty-haul.jar"
BOOT_JAR = "yohoho-boot.jar"
GAME_FOLDER = "Puzzle Pirates"
PREFIX = "media/yohoho/puzzle/duty/haul/"
CELL = 45

# Usual places of the game files inside a game folder.
_KNOWN = {JAR_NAME: (("app", "rsrc", "bundles", "media"), ("rsrc", "bundles", "media")),
          BOOT_JAR: (("app", "code"), ("code",))}
_SEARCH_DEPTH = 6
_SEARCH_DIRS = 4000
_game_dir = None

# Variant art sets. Board origin is the top-left of cell (0,0) inside the 450x600 puzzle panel, which
# sits at the client origin. Ordinary from the frame lines (+20 px vs vampire); vampire measured on
# video ucqDOO69Jx4 (panel scale 1.80, origin (44,185)); werewolf frame lines equal vampire's.
VARIANT_ART = {
    "ordinary": {"suffix": "", "bg": "background.png", "chests": ["chest2x2.png", "chest_haunted2x2.png"],
                 "origin": (44, 205), "cursor": "cursor.png"},
    "vampire": {"suffix": "_vampirate", "bg": "background_vampirate.png", "chests": ["chest_vampirate2x2.png"],
                "origin": (44, 185), "cursor": "cursor_vampirate.png"},
    "werewolf": {"suffix": "_werewolf", "bg": "background_werewolf.png", "chests": ["chest_werewolf2x2.png"],
                 "origin": (44, 185), "cursor": "cursor_werewolf.png"},
}


def set_game_dir(path: str | None) -> None:
    """Use this game folder first (the launcher's Game folder setting); None or "" for automatic."""
    global _game_dir
    _game_dir = path or None
    refresh()


def refresh() -> None:
    """Forget earlier lookups (after the game was installed or the folder setting changed)."""
    _locate.cache_clear()


def _steam_libraries() -> list:
    """Steam library folders (read-only registry and libraryfolders.vdf lookup), or []."""
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam") as k:
            steam = os.path.normpath(winreg.QueryValueEx(k, "SteamPath")[0])
    except (OSError, ImportError):
        return []
    out = [steam]
    try:
        with open(os.path.join(steam, "steamapps", "libraryfolders.vdf"), encoding="utf-8", errors="replace") as f:
            for line in f:
                parts = line.strip().split('"')            # e.g.  "path"   "E:\\SteamLibrary"
                if len(parts) >= 4 and parts[1] == "path":
                    out.append(os.path.normpath(parts[3].replace("\\\\", "\\")))
    except OSError:
        pass
    return out


def game_dirs() -> list:
    """Candidate game folders, in the order they are tried."""
    out = []
    for p in (os.environ.get("THBOT_GAME_DIR"), _game_dir):
        if p:
            out.append(p)
    local = os.environ.get("LOCALAPPDATA")
    if local:
        out.append(os.path.join(local, GAME_FOLDER))
    for var in ("ProgramFiles(x86)", "ProgramFiles"):
        base = os.environ.get(var)
        if base:
            out.append(os.path.join(base, GAME_FOLDER))
            out.append(os.path.join(base, "Three Rings Design", GAME_FOLDER))
    out += [os.path.join(lib, "steamapps", "common", GAME_FOLDER) for lib in _steam_libraries()]
    return out


def find_in_dir(folder: str, name: str, search: bool = True) -> str | None:
    """Path of game file `name` under `folder`: its usual place first, then a short bounded search."""
    if not folder or not os.path.isdir(folder):
        return None
    for rel in _KNOWN.get(name, ()):
        p = os.path.join(folder, *rel, name)
        if os.path.isfile(p):
            return p
    if not search:
        return None
    base = os.path.normpath(folder).rstrip("\\/").count(os.sep)
    seen = 0
    for d, subs, files in os.walk(folder):
        if name in files:
            return os.path.join(d, name)
        seen += 1
        if seen >= _SEARCH_DIRS:
            break
        if os.path.normpath(d).count(os.sep) - base >= _SEARCH_DEPTH:
            subs[:] = []
    return None


def _dev_paths(name: str) -> list:
    here = os.path.dirname(os.path.abspath(__file__))
    out = [os.path.join(os.path.dirname(here), "assets", "game_sprites", name)]
    if getattr(sys, "frozen", False):
        out.append(os.path.join(os.path.dirname(sys.executable), name))
    return out


@lru_cache(maxsize=8)
def _locate(name: str) -> str | None:
    if name == JAR_NAME:
        env = os.environ.get("THBOT_HAUL_JAR")
        if env and os.path.isfile(env):
            return env
    for d in game_dirs():
        p = find_in_dir(d, name)
        if p:
            return p
    if name != JAR_NAME:                     # an unusual layout: look a few levels above the puzzle art
        up = _locate(JAR_NAME)
        for _ in range(5 if up else 0):
            up = os.path.dirname(up)
            p = find_in_dir(up, name, search=False)
            if p:
                return p
    for p in _dev_paths(name):
        if os.path.isfile(p):
            return p
    return None


def find_game_file(name: str) -> str | None:
    """A file of the player's game installation (e.g. BOOT_JAR), or None."""
    return _locate(name)


def find_jar() -> str | None:
    """The Treasure Haul media JAR of the player's installation, or None."""
    return _locate(JAR_NAME)


@dataclass
class ArtSet:
    name: str
    origin: tuple
    bg: np.ndarray            # 600x450x3 float32 RGB
    pieces: list              # 6 arrays (frames, 45, 45, 4) float32 RGBA
    chests: list              # list of (kinds, 90, 90, 4) arrays
    cursor: np.ndarray        # RGBA


class SpriteJar:
    def __init__(self, path=None):
        self.path = path or find_jar()
        if not self.path:
            raise FileNotFoundError("Puzzle Pirates game files not found: install the game, or choose its folder "
                                    "in Advanced settings > Game folder")
        self.zf = zipfile.ZipFile(self.path)

    def rgba(self, name) -> np.ndarray:
        with self.zf.open(PREFIX + name) as f:
            return np.asarray(Image.open(io.BytesIO(f.read())).convert("RGBA"), dtype=np.float32)

    def art(self, variant: str) -> ArtSet:
        spec = VARIANT_ART[variant]
        bg = self.rgba(spec["bg"])[..., :3]
        pieces = []
        for p in range(6):
            strip = self.rgba(f"piece{p}{spec['suffix']}.png")
            n = strip.shape[1] // CELL
            pieces.append(np.stack([strip[:, k * CELL:(k + 1) * CELL] for k in range(n)]))
        chests = []
        for name in spec["chests"]:
            strip = self.rgba(name)
            n = strip.shape[1] // (2 * CELL)
            chests.append(np.stack([strip[:, k * 2 * CELL:(k + 1) * 2 * CELL] for k in range(n)]))
        return ArtSet(variant, spec["origin"], bg, pieces, chests, self.rgba(spec["cursor"]))


@lru_cache(maxsize=1)
def default_jar() -> SpriteJar:
    return SpriteJar()


def composite(fg_rgba: np.ndarray, bg_rgb: np.ndarray) -> np.ndarray:
    a = fg_rgba[..., 3:4] / 255.0
    return fg_rgba[..., :3] * a + bg_rgb * (1.0 - a)
