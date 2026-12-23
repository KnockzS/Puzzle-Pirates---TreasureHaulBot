# Installation and first run

## What you need

- Windows 10 or 11 (64-bit).
- Puzzle Pirates installed, using the classic 800 x 600 game window.
- About 70 MB of disk space. No administrator rights and no internet connection are needed.

## Install

1. Unzip `TreasureHaulBot-<version>-win64.zip` to a folder you can write to, for example
   `Documents\TreasureHaulBot`. Avoid `C:\Program Files` (the program keeps its settings and logs next to itself;
   if the folder is not writable it falls back to `%LOCALAPPDATA%\TreasureHaulBot`).
2. Run `TreasureHaulBot.exe`. Windows SmartScreen may warn about an unsigned program; choose *More info* and
   *Run anyway* if you trust the copy you have (or build it yourself, see [BUILD.md](BUILD.md)).

There is no installer and nothing is written to the registry. To uninstall, delete the folder (and
`%LOCALAPPDATA%\TreasureHaulBot` if it exists).

## First run: the game folder

The bot reads the puzzle's pictures from your own Puzzle Pirates installation. It looks in:

- `%LOCALAPPDATA%\Puzzle Pirates` (the standard per-user install);
- `Program Files` and `Program Files (x86)`;
- your Steam libraries (`steamapps\common\Puzzle Pirates`).

Open *Advanced settings*: the *Game folder* line says "Found automatically" or "Not found". If it is not found,
press *Choose...* and select the folder Puzzle Pirates is installed in. The choice is saved in `settings.json`.

## Playing

1. Start Puzzle Pirates and open a Treasure Haul.
2. Press **START** in TreasureHaulBot. If several game windows are open, choose one.
3. Click into the game window. Play begins when the puzzle is in front.

- **STOP**, the stop shortcut (Ctrl+Alt+X, changeable under Advanced settings) or closing the launcher ends play.
- Moving the mouse makes the bot hold off; it continues by itself once the mouse has been still for 0.35 s.
- Switching to another window, a Duty Report or a closed puzzle makes the bot wait; it resumes by itself.
- The strategy follows the encounter: chests only in Vampire lairs, coins plus chests elsewhere.
- *Performance* trades strength for computer load (Maximum, Balanced, Light).

## Settings and logs

| File | Contents |
|---|---|
| `settings.json` | your choices (see `settings.example.json` in the source); includes the title of the game window you chose last, which contains your pirate's name |
| `runs\<time>_<id>\events.jsonl` | a text log of each session (moves, timings, decisions) |
| `runs\<time>_<id>\*.png` | pictures of the game window when something looked wrong (*Problem pictures* setting) |

Logs and pictures can show your pirate's name and crew. They never leave your computer; remove names before
sharing them in a bug report.

## Self-test

`TreasureHaulBot.exe --selftest result.json` checks the installation without showing a window or sending input. It
writes `"ok": true` when everything works; `"game_files_found": false` means the art checks were skipped because the
game was not found.

## Troubleshooting

| Symptom | What to do |
|---|---|
| "Game files not found" | Choose the game folder under Advanced settings > Game folder. |
| "Game not found" | Start Puzzle Pirates; the window title must begin with "Puzzle Pirates". |
| "Game window too small" | Use the classic 800 x 600 window size. |
| The bot waits and never plays | Click into the game window so it is in front; make sure a Treasure Haul puzzle is open and not covered. |
| Wrong moves or repeated failed clicks | Set *Problem pictures* to *Calibration* for one session and look at `runs\` (or run `python tools\runstats.py runs\<session folder>` from the source). |
