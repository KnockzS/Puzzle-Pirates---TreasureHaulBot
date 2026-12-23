# Changelog

Simulated results are labelled *(sim)*; they come from the offline benchmark under partly unverified rules and are
not live performance. Details and sample sizes: [DEVELOPMENT_HISTORY.md](DEVELOPMENT_HISTORY.md).

## 0.5.0: first public release

Solver
- Spawn credit for the Vampire and General strategies: a new chest is credited with the pieces above it, so a live
  spawn no longer looks worse than no chest.
- Gem-aware and stacked-chest extraction estimates; a stack gem counts as one move only if it can be fired.
- Stall breaker for the Vampire strategy (fish for refills after 8 decisions without progress).
- Estimator cache capped at 20,000 entries (a long session no longer grows by about 90 MB).
- Results *(sim, 40 holdout lair rounds at the measured live pace)*: Frenetic 85% (0.4: 70%), mean 9.62 chests
  (0.4: 8.20), about 10 moves per chest (0.4: 11.3). Atlantis *(sim, 24 rounds)*: 9.58 chests (0.4: 8.12) at 5% fewer
  coins; ordinary hauls unchanged.

Runtime
- An idle board that stays unclear for 3 s relocates the panel and art set (the art can change without the puzzle
  closing in between).

Release preparation
- Game-install discovery (standard install, Program Files, Steam libraries) and an *Advanced settings > Game folder*
  setting.
- The Duty Report detector renders its template from the game's own font at run time; no game imagery is shipped.
- The self-test runs without the game (packaging and solver checks) and adds the art pipeline when the game is
  found; game-dependent tests skip cleanly.
- An original one-move greedy baseline replaces a baseline ported from a third-party bot.
- Neutral version resource in the executable; licence texts of bundled components in `licenses\`.

Not yet done: a supervised live session with 0.5.0.

## 0.4.0

- Expert-informed method: rules model recalibrated on reconstructed public recordings (gem rate, Atlantis spawn
  chance, refills); expert fixtures and tests.
- Two strategies on one engine: General (ordinary hauls, Atlantis/Haunted) and Vampire (lairs), chosen
  automatically.
- Vampire search at beam 16 with a 300 ms budget; shake-cycle fix.
- Streamlined runtime: mouse use is a 0.35 s yield (no new START), settled-board check instead of fixed delays,
  quicker aiming, unclear-cell fallback, per-move timing split in the logs.
- *(sim, holdout)* Vampire Frenetic 70% at the measured pace, 87.5% projected; Atlantis 8.08 chests.
- Live: one session with no puzzle open (idle, no input).

## 0.3.0

- Chest-first goal mode and the extraction estimate (`chestplan.py`) after the first live Atlantis test stalled on a
  chest.
- Measured cursor geometry, hover-and-confirm aiming against the game's lagging cursor, simulated live cursor.
- `LIVE_TM` time model from the live session.

## 0.2.0

- Live validation build: calibration evidence (frame sequences, periodic pictures), Duty Report detection, robust
  cursor check.
- Live: one Atlantis session and two Vampire lairs (see DEVELOPMENT_HISTORY.md).

## 0.1

- Rules engine, beam-search solver with an average-reward time charge, sprite-template recognition, guarded
  runtime, simulated table, launcher with self-test, portable build.
