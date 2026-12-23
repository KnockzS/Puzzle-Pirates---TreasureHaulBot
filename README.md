# TreasureHaulBot

TreasureHaulBot is an unofficial solver and auto-player for the **Treasure Haul** duty puzzle in the game Puzzle
Pirates. It reads the puzzle from the screen, plans moves with a beam search over a rules model of the puzzle, and
clicks the chosen swaps in the game window. It plays two different strategies on one shared engine and picks the
right one automatically:

| Encounter | Strategy | What it optimises |
|---|---|---|
| Ordinary hauls (wrecks, flotillas, blockades) | General (`haul`) | coins per minute (duty performance) |
| Atlantis and Haunted Seas chest seas | General (`general`) | chests extracted, without giving up the coin flow |
| Vampire (and Werewolf-art) lairs | Vampire (`chests`) | chests per round only; "Frenetic" means 8 or more |

The project also contains the research tooling behind those strategies: a simulator, an offline benchmark, readers
that reconstruct moves from public gameplay recordings, and regression fixtures. [DEVELOPMENT_HISTORY.md](DEVELOPMENT_HISTORY.md)
explains how the strategies were developed and what was measured.

## Status (0.5.0)

- **Offline validated.** Strategies, simulator, recognition and the runtime loop pass the test suite and the
  offline benchmarks. On 40 simulated lair rounds never used for tuning, 0.5 reached Frenetic in 85% of rounds at
  the pace measured on the real client (70% for 0.4) and 92.5% at a projected faster pace. These are
  **simulation results** under partly unverified rules; see [DEVELOPMENT_HISTORY.md](DEVELOPMENT_HISTORY.md).
- **Limited live evidence.** The real-client evidence comes from short supervised sessions with earlier versions
  (0.2.0 in Atlantis and two Vampire lairs, 0.4.0 idle only). Version 0.5.0 has not been run against the real game.
  Expect to supervise it, and read the session logs if something looks wrong.
- Nothing is "fully validated" yet; the open items are listed in [CHANGELOG.md](CHANGELOG.md) and
  [DEVELOPMENT_HISTORY.md](DEVELOPMENT_HISTORY.md#current-limitations).

## Quick start

Windows 10 or 11 and an installed copy of Puzzle Pirates (classic 800 x 600 window) are required.

1. Download or build the portable folder `TreasureHaulBot` and run `TreasureHaulBot.exe` (see
   [INSTALLATION.md](INSTALLATION.md)).
2. Open a Treasure Haul in the game and press **START**. Choose the window if several clients run.
3. Click into the game window: play begins when the puzzle is in front.

STOP, the stop shortcut (Ctrl+Alt+X by default) or closing the launcher ends play. While you move the mouse the bot
holds off and takes over again once the mouse has been still for 0.35 s.

From source (Python 3.12 on Windows):

```powershell
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
.venv\Scripts\python -m thbot.app
```

Tests: `python -m unittest discover -s tests -t .` (about a minute; tests that need the game's art are skipped
on a computer without the game). Building the portable folder is described in [BUILD.md](BUILD.md).

## Game files, privacy and network

- **No game media is included.** The program reads the Treasure Haul sprites and the title font from the player's
  own Puzzle Pirates installation at run time (opened read-only as zip files, never copied). It finds the standard
  per-user install, Program Files and Steam libraries automatically; otherwise choose the game folder under
  *Advanced settings > Game folder*.
- **No network access.** The bot contains no networking code: no telemetry, update checks, crash uploads or remote
  configuration, and the portable build leaves out Python's SSL modules. The only network traffic on the computer
  is the game client's own connection to its servers, which the bot does not touch.
- **Local files only.** Settings (`settings.json`) and session logs (`runs\`) are written next to the program
  (or under `%LOCALAPPDATA%\TreasureHaulBot` when that folder is not writable). Session logs can contain pictures of
  the game window, including your pirate's name; they stay on your computer unless you share them.

## Safety guards

Only `thbot/inputs.py` may send input (a test enforces this). Before every click it checks that play was armed by
START, the game window still has its title and is in front, no menu or window move is in progress, no modifier
key is held, the point is inside the game's client area and the window under the point is the game. If the mouse
was moved by hand, nothing is sent until it has been still for 0.35 s. There is no input while no puzzle is shown
or while a Duty Report is open.

## Fair use

Automation may be against the rules of the game you play. Check the game's terms before using the bot on a live
account; you are responsible for how you use it. The project contains no mechanism to hide automation from the
game operator and will not accept one.

## Repository layout

| Path | Contents |
|---|---|
| `thbot/` | the program: rules engine, solver, extraction estimate, recognition, runtime loop, launcher, input guard |
| `tests/` | unit and regression tests (`unittest`) |
| `data/expert/`, `data/live/` | regression fixtures: boards read from public recordings, boards from the project's live tests |
| `tools/` | offline benchmark, session-log summary, recording reader and replay reconstruction, privacy scan |
| `packaging/` | PyInstaller spec and build script for the portable folder |

Documentation: [ARCHITECTURE.md](ARCHITECTURE.md) (how the code fits together), [MECHANICS.md](MECHANICS.md) (the
puzzle rules the model assumes, with evidence labels), [DEVELOPMENT_HISTORY.md](DEVELOPMENT_HISTORY.md),
[BUILD.md](BUILD.md), [INSTALLATION.md](INSTALLATION.md), [CONTRIBUTING.md](CONTRIBUTING.md),
[CHANGELOG.md](CHANGELOG.md), [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).

## License

MIT, see [LICENSE](LICENSE). Third-party components and what is deliberately not included are listed in
[THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md). Puzzle Pirates is a trademark of its owners; this project is not
affiliated with or endorsed by the game's makers or operators.
