# Third-party notices

TreasureHaulBot's own source code and documentation are under the MIT License (see [LICENSE](LICENSE)). This file
lists what the project uses from others, what the portable program bundles, and what is deliberately not included.

## Not included: Puzzle Pirates game media

Puzzle Pirates and its artwork, sprites, fonts, sounds and other media belong to their respective owners. None of
them are part of this repository or of the portable program:

- the program reads the Treasure Haul sprites at run time from the player's own installation of the game (the file
  `yohoho-puzzle-duty-haul.jar`), opened read-only as a zip archive and never copied or redistributed;
- the Duty Report detector renders its title mask at run time from the game's own font (in `yohoho-boot.jar` of the
  player's installation); no image taken from the game is shipped;
- `assets/game_sprites/` (a developer's local copy of a game file), `runs/` and `captures/` (screen pictures) are
  excluded by `.gitignore` and must not be committed;
- tests that need the game's art are skipped on a computer without the game.

"Puzzle Pirates" is used only to say which game the program works with. TreasureHaulBot is unofficial and not
affiliated with or endorsed by the game's makers or operators.

## Public recordings and wiki used as evidence

[MECHANICS.md](MECHANICS.md), the code comments and the fixtures in `data/expert/` cite public YouTube recordings of the
game by video id (for example `[VIDEO bNcmyfXYPoY]`) and the community wiki YPPedia (`[WIKI]`). The recordings were
watched and analysed in a web browser; only derived facts were kept (boards transcribed as text, move sequences,
counts, timings and short paraphrases). No video, audio or frames are included, and players are not named.

## Not included: older third-party bot

Rule notes labelled `[LEGACY]` in MECHANICS.md were taken while reading the source of an older third-party Treasure
Haul bot. That program, its source and its licensing code are not part of this repository, and no code from it is
used. (A greedy benchmark baseline ported from it during development was removed before this release and replaced
by the original `solver.Greedy`.)

## Code adapted from an earlier project

`thbot/inputs.py`, `thbot/capture.py`, `thbot/winapi.py` and `thbot/tkui.py`, and the approach of the Duty Report
detector, were adapted from an earlier, unpublished Puzzle Pirates automation project by the same original author.
They are contributed here under this project's MIT License.

## Python dependencies (installed from PyPI, bundled in the portable program)

| Component | Version | Licence | Use |
|---|---|---|---|
| CPython | 3.12 | Python Software Foundation License 2.0 | interpreter and standard library (bundled runtime) |
| Tcl/Tk (with tkinter) | 8.6 | Tcl/Tk license (BSD-style) | launcher window |
| NumPy | 2.5.5 | BSD-3-Clause (its wheels bundle OpenBLAS, BSD-3-Clause, and compiler runtime libraries under their own permissive or runtime-exception licences; see NumPy's licence file) | image arrays, FFT template matching |
| Pillow | 13.0.0 | MIT-CMU (HPND); its wheels bundle image libraries such as libjpeg-turbo, libpng, zlib, FreeType, libtiff, OpenJPEG and Little CMS under their own licences (see Pillow's licence file) | reading PNG sprites, rendering the title mask |
| python-mss | 10.2.0 | MIT | screen capture |
| Microsoft Visual C++ runtime (`vcruntime140.dll`, as shipped with CPython) | | Microsoft redistributable terms | runtime of the Python build |

The portable folder carries the licence texts of these components in `licenses\`, collected from the installed
packages at build time by `packaging/build_exe.py` (NumPy's files keep their place in the package in their names;
Python's Tcl/Tk distribution ships Tk's `license.terms`, whose terms are the same as Tcl's).

## Build tools (not distributed as part of the program's code)

| Component | Version | Licence |
|---|---|---|
| PyInstaller | 6.22.3 | GPL-2.0-or-later with the PyInstaller bootloader exception, which permits distributing bundled programs under any licence |
| pyinstaller-hooks-contrib | 2026.11 | GPL-2.0-or-later / Apache-2.0 (runtime hooks) |

The executable `TreasureHaulBot.exe` is PyInstaller's bootloader with the program attached; the bootloader
exception covers its distribution. PyInstaller's licence text is included in `licenses\`.
