# Architecture

TreasureHaulBot is a single Python package, `thbot`, plus offline tools. One rules engine serves the simulator,
the solver, the benchmark and the live loop, so a rule change is measured offline before it is played.

```
             screen (game client area)                     player's game install (read-only)
                       |                                             |
          capture.Grabber (mss) ----------------------> sprites.SpriteJar (puzzle art)
                       |                                duty (title font -> Duty Report mask)
                       v                                             |
        recognize.Recognizer: panel + art set, 64 cells, chests, gems, cursor  <--+
                       |
                       v
  runtime.Runtime: stable read -> decide -> aim -> click -> wait for change -> check result
           |                 |                                  |
           |        solver.Solver (beam search)          inputs.Clicker (the only input sender)
           |                 |
           |        chestplan (moves to haul each chest)
           |                 |
           +-----------> engine (rules: swaps, gravity, matches, gems, chests, spawn)
                             |
                sim.SimTable / engine.Game (offline: same interfaces, rendered or abstract)
```

## Modules

| Module | Role |
|---|---|
| `engine.py` | Rules model: 8x8 board, vertical swaps, **upward** gravity, matches of 3+, gem blasts (ruby: row and column; emerald: diagonals), 2x2 chests that rise when both cells above them are empty and are hauled at row 0, chest spawn when a clear wave removes a 2x2 square. `Rules` holds every unverified rule as a switch ([HYP] in MECHANICS.md). `TimeModel` gives the duration of each kind of action (`LIVE_TM` measured on the real client, `STREAM_TM` projected, `VIDEO_TM` from recordings). `Game` is a full random game for offline evaluation. |
| `solver.py` | `Solver.decide(board)` runs a depth-3 beam search. Every legal action is resolved deterministically with unknown refills, and each action is charged `rho x` its expected duration (an average-reward criterion), so slow cascades and setup swaps compete fairly with quick matches. `params_for(objective)` defines the strategies: `haul` (coins), `general` (coins plus chest extraction), `chests` (Vampire, chests only) and `chestsea` (the 0.3 chest-first objective, kept for comparison). `Greedy` is a one-move baseline for benchmarks. |
| `chestplan.py` | The extraction estimate behind the chest objectives: the number of moves needed to haul each chest, from the fixed stacks above it (setup swaps, permutations inside a stack, joint runs through neighbour columns, clickable gems). Chests whose remaining pieces have no clearing path are "dead" or gem-dependent. The solver's value is a slot model: a live chest banks its haul, an empty slot waits for a spawn, and a dead or stacked chest costs more than an empty slot. |
| `recognize.py` | Locates the 450x600 puzzle panel in the client, identifies the art set (ordinary, vampire, werewolf), and classifies each cell against sprite templates composited over that cell's own background. Uncertain cells become `UNKNOWN` (never guessed). `CursorFinder` sees which pair the game's own cursor targets. |
| `sprites.py` | Finds the player's Puzzle Pirates installation (environment, launcher setting, `%LOCALAPPDATA%`, Program Files, Steam libraries) and reads the Treasure Haul sprites from its media JAR as a zip. |
| `duty.py` | Duty Report detection: the panel title is matched as a binary mask rendered at run time from the game's own font. |
| `runtime.py` | The live loop (`Runtime.run`). Waits for a settled board (two identical reads), decides, moves the pointer onto the target and confirms the game's cursor shows that pair, clicks, waits for the board to change and settle, then checks which pair really moved against the model's predictions. Recovers by itself from unreadable boards, transitions, failed swaps, a stale game cursor, cycles, deadlocks, Duty Reports and a closed or reopened puzzle. `RunLog` writes `runs/<time>_<id>/events.jsonl` and evidence pictures. |
| `inputs.py` | `Clicker`, the only code that sends input, with the guards listed in the README. `DryClicker` records instead of clicking. |
| `capture.py`, `winapi.py` | Read-only screen capture of the game window and Win32 helpers (window discovery, geometry, DPI, hotkeys). |
| `sim.py`, `render.py` | `SimTable`: a rendered simulated table with the same `grab()` / click interface as the real window. `live_cursor=True` models the game's lagging, motion-driven cursor seen live. |
| `app.py`, `tkui.py` | The Tk launcher (START/STOP, performance, advanced settings, game folder) and `--selftest`. |

## Strategy selection

`runtime.variant_setup(variant, chest_sea)` picks the strategy from what is on screen:

- vampire or werewolf art: the **Vampire** strategy (`chests`, beam 16, 300 ms thinking budget);
- ordinary art: the **General** strategy without chests (`haul`, beam 8, 150 ms);
- ordinary art once a chest has been seen (Atlantis, Haunted Seas): the **General** strategy with chests
  (`general`), kept for the rest of the encounter.

The performance setting scales the search (Maximum, Balanced, Light).

## Why these design choices

- **One engine for everything.** The solver plans on the same rules the simulator plays, and the live loop checks
  each move against the engine's prediction (`model agreement` in the logs). A mismatch shows up as a measurable
  failure, not as a silent drift.
- **Average-reward time charge.** Coins per second and chests per round depend on animation time. Charging each
  action its duration lets one search compare a 1-second cascade with an idle setup swap.
- **Goal mode for chests.** A coin-based evaluation never plans the setup swaps that free a chest (the first live
  Atlantis test stalled on exactly that). `chestplan` turns "how far is this chest from being hauled" into moves,
  which the search can trade against coins.
- **Unknown, never guessed.** Recognition marks uncertain cells unknown; the solver never swaps an unknown cell and
  the result check ignores it.
- **Evidence-driven waits.** The loop acts on a settled board and a confirmed cursor, not on fixed delays.
- **Offline first.** Every change is measured on simulated rounds with paired seeds before it is adopted; seed
  ranges used for tuning are kept apart from holdouts.

## Data and tools

- `data/expert/*.json`: boards, moves and statistics reconstructed from public recordings (video id and time in
  each file). `tests/test_expert.py` checks the solver against the experts' moves.
- `data/live/*.json`: boards from the project's own supervised live tests with v0.2.0 (`tests/test_live.py`).
- `tools/simbench.py`: offline benchmark (policies x variants x seeds, time models, rule alternatives).
- `tools/runstats.py`: summary of a live session log (timing split, failed clicks, model agreement, chests).
- `tools/expert_reader.js`, `tools/expert_templates.py`, `tools/expert_replay.py`: read the board from a public
  recording in a web browser, then reconstruct and explain the moves with the engine.
- `tools/privacy_scan.py`: checks a source tree or a portable build (including the compressed program archive) for
  user-profile paths, e-mail addresses and a private list of identifiers before publishing.
