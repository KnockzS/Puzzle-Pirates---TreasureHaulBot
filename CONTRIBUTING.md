# Contributing

Thanks for helping. The project is small and its rules are few, but they matter.

## Ground rules

1. **No game media in the repository.** Sprites, fonts, sounds, screenshots and extracted game files belong to the
   game's owners. The program reads them from the player's own installation at run time. `assets/game_sprites/`,
   `runs/` and `captures/` are ignored by git; keep it that way.
2. **No personal data.** Session logs and screenshots show pirate names, crews and window titles. Do not commit them
   and remove names before attaching them to an issue. Fixtures are boards as text (`data/live/`, `data/expert/`).
3. **Only `thbot/inputs.py` sends input**, behind its guards (`tests/test_runtime.py` enforces it). Do not add
   input paths, background clicking, or anything meant to hide automation from the game operator.
4. **No network code.** The bot works offline: no telemetry, update checks or uploads.
5. **Respect licences.** Only add code you wrote or code under a licence compatible with MIT, and record
   third-party material in `THIRD_PARTY_NOTICES.md`. Public recordings may be cited by video id and analysed;
   do not add their video, audio or frames.

## Development workflow

```powershell
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
.venv\Scripts\python -m unittest discover -s tests -t .
```

- Install Puzzle Pirates (or set `THBOT_GAME_DIR`) so the art and pipeline tests run instead of being skipped.
- Keep changes small and measured. A strategy change needs a benchmark result, not only passing tests.

## Measuring a strategy change

Two strategies share one engine; a change for one must not degrade the other.

```powershell
# Vampire (lair): chests per round, Frenetic share (8+), low end
python tools\simbench.py --variant vampire --policy search --seeds 200:240 --deadline 300 --time think=0.30
# General: Atlantis chests and coins, ordinary coins per minute
python tools\simbench.py --variant atlantis --policy search --seeds 200:224 --deadline 150
python tools\simbench.py --variant ordinary --policy search --seeds 200:224 --deadline 150
```

- Tune on the dev seeds above. Check the result once on a **fresh** seed range you have not used (for example
  11000:11040) and report paired per-seed differences. Never tune on a holdout. Used holdouts are listed in
  [DEVELOPMENT_HISTORY.md](DEVELOPMENT_HISTORY.md#benchmark-methodology).
- Report the median, the Frenetic share and the low end (rounds at 6 or fewer, bottom quartile), not just the mean.
- Report simulated results and live results separately, and say which time model (`--tm live|stream`) you used.
- Unverified rules are switches (`--rule`, `--cp`); check that a gain survives the plausible alternatives.
- Run one benchmark at a time: search budgets are wall-clock limited, so load changes results.
- Keep a rejected experiment as a switch with its measured result in a comment, and add it to the table of closed
  experiments, so nobody repeats it without new evidence.

## Evidence labels

Rules and parameters cite their evidence in comments and in [MECHANICS.md](MECHANICS.md): [WIKI], [VIDEO id t],
[ASSET], [LIVE version], [SIM], and [HYP] for unverified assumptions. A [HYP] rule stays a switch until a recording
or a live session settles it.

## Code style

Plain Python 3.12, standard library `unittest`, no new heavy dependencies (the portable build deliberately leaves
out OpenCV and Qt). Comments explain why, with the measurement behind a number where there is one.
