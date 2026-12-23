# Building from source

## Requirements

- Windows 10 or 11 (64-bit). The input, capture and window code uses the Win32 API.
- Python 3.12 (64-bit) from python.org. Other 3.x versions may work but are not tested.
- Optional, for the tests that use the game's art and for the self-test's art check: Puzzle Pirates installed.
  Without it those tests are skipped.

## Run from source

```powershell
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
.venv\Scripts\python -m thbot.app
```

## Tests

```powershell
.venv\Scripts\python -m unittest discover -s tests -t .
```

The suite takes about a minute. Tests that render or read the game's art need the player's Puzzle Pirates
installation and are skipped without it. If the game is installed somewhere unusual, point the tests at it:

```powershell
$env:THBOT_GAME_DIR = "E:\Games\Puzzle Pirates"
```

(`THBOT_HAUL_JAR` can name the Treasure Haul media JAR itself. A developer may also keep their own copy in
`assets/game_sprites/`, which `.gitignore` excludes; never commit game files.)

## Portable folder (TreasureHaulBot.exe)

```powershell
python packaging\build_exe.py --dist dist
```

This creates a private build environment in `build\venv`, installs `requirements.txt` and
`packaging\requirements-build.txt` (PyInstaller) into it, builds with `packaging\TreasureHaulBot.spec`, and writes
`dist\TreasureHaulBot\` with:

- `TreasureHaulBot.exe` and `_internal\` (Python runtime, numpy, Pillow, mss, Tcl/Tk);
- `README.txt`, `LICENSE.txt`, `THIRD_PARTY_NOTICES.md` and `licenses\` (licence texts of the bundled components).

It then runs `TreasureHaulBot.exe --selftest build\selftest.json`. `"ok": true` means the packaged program
started, built its window, ran the solver and, when the game was found, played 15 simulated moves through the full
recognition and runtime pipeline. Files a player keeps in an existing output folder (`runs\`, `settings.json`) are
not deleted.

Offline builds: `--system-site-packages` lets the build environment use numpy, Pillow and mss from the Python it
was created with, and `--seed-from <venv>` copies PyInstaller from another environment instead of downloading it.

The game's files are never bundled. Do not add game media to the spec or the repository.

## Release checklist

1. Full test suite passes (with the game installed, so the art tests run).
2. `python packaging\build_exe.py --dist <new folder>` reports `"ok": true`.
3. Build with `--source-date-epoch <seconds>` (or `SOURCE_DATE_EPOCH`) so the executable's header and the file
   times record the release date, not the moment and place of the build.
4. Before publishing: no `settings.json`, `runs\` or `selftest.json` in the portable folder, and session logs or
   screenshots are not attached to issues without removing pirate names. Run the privacy scan with a private list
   of your own names, user name and computer name (kept outside the repository):
   `build\venv\Scripts\python tools\privacy_scan.py dist\TreasureHaulBot --patterns <your list>` and
   `python tools\privacy_scan.py . --patterns <your list>`.
5. Zip the `TreasureHaulBot` folder.
