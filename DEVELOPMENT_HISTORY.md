# Development history

This document records how TreasureHaulBot developed from a first solver to the 0.5.0 release: what was built, what
was measured, what failed, and why the code looks the way it does. It is written for a developer who wants to
continue the work without access to the original development environment.

**Simulated and real-client results are kept apart throughout.** Unless a line says *live*, a number comes from the
offline simulator under the rules in [MECHANICS.md](MECHANICS.md), several of which are still assumptions ([HYP]).
Simulated numbers must never be compared directly with live numbers.

The project was developed with AI coding assistance (Claude Code). The original commit history is not part of this
repository; the milestones below are reconstructed from it and from the development notes.

## Contents
1. [Method](#method)
2. [Milestones by version](#milestones-by-version)
3. [Expert gameplay research](#expert-gameplay-research)
4. [Simulator](#simulator)
5. [Recognition and runtime](#recognition-and-runtime)
6. [Benchmark methodology](#benchmark-methodology)
7. [Failed and closed experiments](#failed-and-closed-experiments)
8. [Architectural decisions](#architectural-decisions)
9. [Real-client evidence](#real-client-evidence)
10. [Current limitations](#current-limitations)

## Method

The project started as a mathematical solver on a hand-written rules model. From 0.4 on it followed an
**expert-informed, offline-first** method:

- Learn from several strong public recordings: board states, decisions, transitions, outcomes and recurring
  patterns. The boards are read frame by frame in a web browser (`tools/expert_reader.js`) and the moves are
  reconstructed and explained with the engine (`tools/expert_replay.py`). Only derived statistics are kept.
- Compare the experts with the solver, keep the simplest model that explains them, and use search and simulation to
  beat them where possible. No neural networks or machine learning unless clearly needed (they never were).
- Evaluate on the real objective (chests per round, Frenetic share, coins per minute), never on agreement with the
  experts' moves alone, and on seeds or recordings that were not used for tuning.
- Two strategies on one shared engine, each with its own expert research and its own benchmark. A gain in one must
  not degrade the other.

## Milestones by version

### 0.1: the first solver and the full pipeline

Built in one pass: the rules engine (8x8 board, vertical swaps, upward gravity, 2x2 chests, gems), a beam-search
solver with an average-reward time charge and chest extraction heuristics, sprite-template recognition with
cursor-aware templates, a guarded click runtime with stability gating and run logs, a rendered simulated table for
offline end-to-end runs, the Tk launcher with a self-test, and a PyInstaller build without OpenCV.

First simulated benchmarks (seeds 16–47, the original time model with 0.45 s cascade waves), against a simple
greedy baseline ported from an older third-party bot (that port is not part of this release; see
[THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)):

| Variant | Solver | Greedy baseline |
|---|---|---|
| Vampire lair, 120 s | 3.81 chests (0–8; 2 of 32 rounds at 8+) | about 1 chest |
| Vampire, faster timing (waves 0.2 s) | 7.41 chests (14 of 32 at 8+) | not run |
| Atlantis, 180 s (seeds 16–31) | 4.12 chests, 672 coins/min | 1.50 chests, 494 coins/min |
| Ordinary, 180 s (seeds 16–31) | 802 coins/min | 622 coins/min |

The timing sensitivity (3.81 → 7.41 chests from animation speed alone) was the first sign that the real pace would
decide much of the outcome. A known failure mode was already visible: two chests sharing a column can deadlock.

### 0.2.0: the live validation build

Added what a first supervised session needs: per-move animation timelines, the board after each move and the model's
prediction, frame sequences of the first moves and periodic client pictures ("calibration" evidence), Duty Report
detection (no input while the report is open), and a cursor check that waits for the game to redraw. Recognition on
noisy synthetic renders with a random cursor: 0 wrong out of 7,680 cells; with cursor-aware templates, 90 boards
gave 0 wrong and 0 unknown. A steady-state read takes about 2 ms; locating the panel about 140 ms once.

Then the first **live** tests (see [Real-client evidence](#real-client-evidence)): one Atlantis session and two Vampire
lairs. They exposed two different problems: a strategy problem (Atlantis: the coin objective stalled on a chest)
and an execution problem (Vampire: clicks hit the wrong pair).

### Vampire solver pass (between 0.2 and 0.3)

- The first expert fixtures: two extraction events reconstructed frame by frame from a public lair recording
  (ucqDOO69Jx4). The solver plays the same moves as the expert in both (`tests/test_expert.py`).
- The time model was set from measured animation timing (swap ~0.17 s, waves 0.20–0.27 s, haul ~0.2 s).
- A last-piece **rescue** planner: an exhaustive search of outer-side setup swaps for chests with one empty stack and
  1–2 pieces left (the expert's second event). Holdout 16–47 at the measured timing: 4.72 → 5.06 chests per round,
  chest life 42.7 s / 49 moves → 31.3 s / 36 moves.

### 0.3.0: chest-first goal mode

The live Atlantis stall showed the root cause: on ordinary art the coin objective valued a chest at 40 and only 60%
while it was on the board, so one-move chest raises were skipped and the setup swaps that free a chest scored
nothing. 0.3 introduced **goal mode**:

- the value is minus the time to the next hauls: each chest banks a reward, each empty slot waits for a spawn;
- `chestplan.extract_cost` estimates the moves to haul a chest (setup swaps, permutations inside a stack, joint
  runs, single-use gems) on an abstract rollout of the two stacks above it;
- gem-dependent chests cost a flat amount, and the solver fishes for refills (which bring gems) when stuck.

Simulated holdout 16–47 (32 rounds, before the model recalibration of 0.4):

| | Measured live pace (LIVE_TM) | Video pace |
|---|---|---|
| Atlantis, chest-first | **9.12 chests (3.03/min)**, chest life 20.9 s, 650 coins/min | 12.62 chests |
| Atlantis, v0.2.0 coin objective | 4.41 chests (1.46/min), chest life 38.7 s, 686 coins/min | 6.44 chests |
| Vampire, chest-first | 4.31 chests, Frenetic 4/32 | 6.31, Frenetic 12/32 |
| Ordinary | 909 coins/min | 1232 (unchanged code path) |

Runtime work from the live lair tests also landed here: the measured cursor geometry (the game targets the pair
whose *lower* cell is under the pointer), hover-and-confirm aiming against the game's lagging cursor, and the
`live_cursor` model in the simulated table so the fix could be tested offline.

### 0.4.0: expert-informed method, two strategies, streamlined runtime

- **Model recalibration on expert replays.** A full Atlantis replay (bNcmyfXYPoY, 641 moves, 39 hauls) and two
  current-art lair recordings were reconstructed. Findings that changed the rules model: new gems on about 2.5% of
  refills (the old 1.2% left 0.4 gems on the board against the expert's 1.9); Atlantis spawns at a chance of about
  0.4 per 2x2 hole without Atlantean Spoils and almost always with it; refills rarely complete a run on arrival
  (`refill_nomatch`). The last change alone cut simulated ordinary coins/min from 915 to 717, so every earlier
  simulated number is on a different scale.
- **Two strategies.** General (`general`) for Atlantis and Haunted Seas, and for ordinary art once a chest shows:
  coins keep their duty value while chests are extracted by the goal estimate. Vampire (`chests`) for lairs:
  chests only. The 0.3 chest-first objective stays as `chestsea` for comparison.
- **Vampire search budget.** Beam 16 at a 300 ms budget, with the extra thinking time charged in the benchmark:
  9.54 chests and 21/24 Frenetic against 8.08 and 15/24 at beam 8 / 150 ms (dev seeds 200–223). Depth 4 at 500 ms and
  beam 24 at 400 ms were worse: the time charge outweighs the deeper search.
- **Shake cycle fix.** The idle fallback chose by neighbour pairs alone and cycled through the same 4 boards for 88 s
  with 0 hauls (seed 5029); it now avoids boards already played from.
- **Streamlined runtime.** Moving the mouse became a 0.35 s yield instead of a pause that needed a new START; boards
  are acted on after two identical settled reads instead of fixed delays; aiming uses fewer polls; cells that stay
  unclear without a cursor over them are played around after 4 s; each move logs aim, react, animation and wait
  times for calibration.

Simulated results under the recalibrated model, measured pace (LIVE_TM), dev seeds:

| Strategy | Variant | Chests | Frenetic | Coins/min | Notes |
|---|---|---|---|---|---|
| General | Atlantis | 7.96 | – | 526 | chest life 8.7 s, unrelated clears 0.22 |
| chest-first (0.3) | Atlantis | 7.62 | – | 550 | within noise of General |
| coin objective (0.2) | Atlantis | 5.17 | – | 550 | unrelated clears 0.75, chest life 27.7 s |
| haul | ordinary | – | – | 717 | |
| Vampire (beam 8) | lair | 7.80 | 25/40 | – | the 0.4 beam-16 change came after this row |

Independent holdout 5000:5040 for 0.4: Vampire 7.92 chests, **28/40 Frenetic (70%)** at LIVE_TM, 12.2 moves per chest;
10.20 and 35/40 (87.5%) at the projected stream pace. General: Atlantis 8.08 chests and 543 coins/min (the coin
objective: 5.04 and 557); ordinary 718 coins/min. The rounds that stayed low ended with both chest slots on
gem-dependent chests.

### 0.5.0: closing the gap to the strong lair player

The 0.4 lair play was classified move by move in the same way as a strong player's replay (SfTsyytIeN4, 443 moves,
51 hauls; simulated 0.4 play on seeds 200–215):

- moves per chest: player 8.7, 0.4 10.4; moves with no chest on the board, per chest: player 2.0, 0.4 3.2;
- pieces removed per move on chest boards: player 1.21, 0.4 1.14. **The gap was the no-chest phase and the second
  chest, not the removal rate;**
- on 59 single-move boards without a chest the player spawned a chest at once 14 times, the solver 8: its value
  charged a fresh chest's full stacks at once, so a live spawn looked worse than no chest;
- the player stacks chests on purpose (19 of 51 two-chest states) and hauls pairs in one move;
- "gem-dependent" is not dead: 94 of the 105 chest states the structural check called dead had a clickable gem, and
  the player hauled 26 chests out of such states.

Changes adopted:

- **Spawn credit** (`piece_credit=2`, both strategies): a spawn is credited with the pieces above the new chest. On
  the player's boards the solver now spawns at once 15 times (player 14).
- **Gem-aware estimate:** a gem-dependent chest is costed through a clickable gem whose pattern removes its blocker.
- **Stacked chests:** a chest under another costs the upper chest's extraction plus its own remainder.
- **Stall breaker** (`stall_fish=8`, Vampire): after 8 decisions without extraction progress the solver fishes for
  refills. It fixed a 39-move idle loop in front of two stacked chests.
- **Estimator cache cap:** 20,000 entries instead of 200,000 (a long session grew by about 90 MB; 20,000 chose the
  same move on 300 of 300 lair boards at the same speed).
- **Stack gems:** a gem in a chest's stack costs one move only if a coin sits directly above or below it. A gem alone
  on a chest can never fire (nothing refills there); the old estimate held the General strategy 110 moves in front
  of such a chest (Atlantis with Spoils, seed 7011).
- **Runtime:** a recognizer still locked on lair art read an ordinary board as unclear cells and waited forever; an
  idle board that stays unclear for 3 s now relocates panel and art (about 40 ms).

Dev seeds 200:240, Vampire, LIVE_TM plus 0.30 s thinking:

| Configuration | Mean chests | Frenetic | Rounds ≤ 6 | Bottom quartile | Moves per chest |
|---|---|---|---|---|---|
| 0.4 | 8.43 | 30/40 | 6 | 5.60 | 11.18 |
| + gem-aware and stacked estimates (24 seeds) | 9.54 | 19/24 | 2 | 6.83 | 10.11 |
| + spawn credit | 9.85 | 35/40 | 3 | 7.00 | 9.98 |
| + stall breaker | 10.15 | 35/40 | 3 | 7.00 | 9.36 |
| + cache cap, rerun | 10.25 | 36/40 | 4 | 7.00 | 9.27 |
| + stack-gem fix (as released) | 10.15 | 35/40 | 5 | 6.70 | 9.35 |

**Independent holdout 7000:7040** (never used before; run before the stack-gem fix, which leaves 34 of 40 dev lair
rounds identical):

| Vampire, 40 rounds | Pace | Mean | Median | Frenetic (8+) | Rounds ≤ 6 | Bottom quartile | Moves per chest |
|---|---|---|---|---|---|---|---|
| 0.4 | LIVE_TM + 0.30 s thinking | 8.20 | 8 | 28/40 (70%) | 7 | 5.50 | 11.3 |
| **0.5** | LIVE_TM + 0.30 s thinking | **9.62** | 10 | **34/40 (85%)** | 5 | 6.00 | 10.0 |
| 0.4 | STREAM_TM (projected) | 9.60 | 10 | 33/40 (82.5%) | 5 | 6.00 | 10.9 |
| **0.5** | STREAM_TM (projected) | **11.57** | 12 | **37/40 (92.5%)** | 3 | 7.60 | 9.5 |

Paired per seed: +1.43 ± 0.62 chests at LIVE_TM (28 wins, 9 losses) and +1.98 ± 0.61 at STREAM_TM. The strong player
needs about 8.7 moves per chest.

Robustness to the unverified rules and pace (24 rounds each, LIVE_TM): a slower pace (clears 0.65 s, clicks 0.20 s)
0.4 7.83 (14/24) → 0.5 8.25 (18/24); lair spawn charge 20 coins 7.88 (13/24) → 10.29 (20/24); charge 10 coins
7.96 (15/24) → 10.38 (20/24). Frenetic is pace-sensitive (75% slow, 85% measured, 92.5% projected).

| General, holdout 7000:7024 | Chests | Chests/min | Coins/min | Unrelated clears | Chest life |
|---|---|---|---|---|---|
| Atlantis, 0.4 | 8.12 | 2.70 | 552 | 0.31 | 10.4 s |
| **Atlantis, 0.5** | **9.58** | **3.18** | 523 | **0.16** | 8.2 s |
| Ordinary, 0.4 and 0.5 (same code path) | – | – | 714 | – | – |

Atlantis paired: +1.46 ± 0.60 chests, −30 ± 12 coins/min (−5%). With Atlantean Spoils (a chest at every 2x2 hole):
0.4 13.42 chests / 513 coins/min → 0.5 13.50 / 464 (paired +0.08 ± 0.72 chests, −50 ± 8 coins/min). So the General
spawn credit trades 5–10% of coins for chests: clearly worth it without Spoils, unclear with them. The stack-gem fix
was then checked on fresh seeds 9000:9024: Atlantis +0.25 ± 0.30 chests, Spoils +0.33 ± 0.19 (worst round 7 → 11),
coins unchanged.

Resources (offline, full pipeline on the simulated table): solve time mean / max Vampire 164 / 325 ms, Atlantis
76 / 208 ms, ordinary 12 ms; memory 85–112 MB; at most 66% of one core while playing a lair (an upper bound: the
simulated table plays about 2.5x faster than the real client).

### Release preparation (0.5.0 public release)

- The Duty Report title mask, previously a small image cut from a game screenshot, is now rendered at run time from
  the game's own font. On 12 saved Duty Report frames and 400 other frames the rendered mask scored 0.90 on every
  report and at most 0.47 on 99% of the others (threshold 0.75; the cut mask had scored about 1.0 and 0.45).
- Game-install discovery (standard install, Program Files, Steam libraries, a chosen folder) and a *Game folder*
  setting replace a single hard-wired install location.
- The self-test runs without the game (packaging and solver checks) and adds the art pipeline when the game is found.
- The greedy baseline ported from a third-party bot was replaced by an original one-move greedy policy.
- Tests that need the game's art skip cleanly on a computer without the game.

## Expert gameplay research

All recordings are public YouTube videos of the real client, read in a web browser; nothing was downloaded. Each
fixture names its video id; players are not identified.

| Recording | Content | Key numbers |
|---|---|---|
| bNcmyfXYPoY | Atlantis, 37 chests, full 11 min replay (`data/expert/atlantis_bNcmyfXYPoY.json`) | 3.68 chests/min (4.93 with Spoils, ~2.0 without), chest life 9.3 s / 8 moves, 60 moves/min, unrelated-clear share 0.20, 47% setup swaps |
| pWjURAiU15Q | Atlantis, 39 chests, independent check (0–395 s) | 5.43 chests/min with Spoils, life 7.6 s / 5.9 moves, unrelated 0.21 |
| SfTsyytIeN4 | lair, current art, strong player ("9.4 avg"), 5 rounds (`data/expert/lair_SfTsyytIeN4.json`) | 10/11/10/11/6 hauls (mean 9.6), 75–97 moves per round, ~8.5 moves per chest, two chests in ~15% of states |
| DVLWiHJgZRg | lair tips, current art, a self-described average player (`data/expert/lair_DVLWiHJgZRg.json`) | 4.03 chests/min, life median 9 s / 4 moves, 38 moves/min, next spawn 0.7 s after a haul |
| aDlhzAWi7YU | lair "13!", older art | pacing only: 6.15 chests/min, 60 moves/min |
| ucqDOO69Jx4 | vampire lair, "thought process breakdown" (`data/expert/vampire_ucqDOO69Jx4.json`) | two extraction events frame by frame; measured animation timing |
| _ahHoHKN0UM | ordinary haul at Incredible duty, no chests | 48.7 moves/min, at least 5.8 coins per move, 17% setup swaps |
| -jwdjQLdGHk | lair, older art | three chests stacked in one column pair (older version; current art shows at most two) |

Recurring expert patterns that shaped the strategies:

- Experts keep a chest on the board almost all the time and spawn the next one quickly after a haul.
- About half of their moves are setup swaps; they clear unrelated coins on only about 20% of moves while a chest is
  up.
- Chests in columns 2–4 have free columns on both sides; edge chests are usually gem-dependent at spawn. Experts
  steer spawns to the middle.
- Strong lair players run two chests at once (~15% of states; 0.4 managed 0.3%) and stack them on purpose.
- The strong lair player makes *fewer* moves per round than the bot at the measured pace (75–97 against 106): the
  gap was decision quality, not speed.

## Simulator

`engine.Game` plays full random rounds under `Rules` and a `TimeModel`; `sim.SimTable` renders the same game with
the real sprites (read from a local installation) for end-to-end runtime tests, including the lagging, motion-driven
game cursor seen live. Key steps:

- 0.1: rules from documentation and frame-by-frame observation; chest spawn when a clear wave removes a 2x2 square
  (the chest enters at the bottom of those columns and floats up).
- 0.3: `LIVE_TM` from the first live session (idle swap 0.41 s, clearing move about 1.07 s plus 0.24 s per wave);
  `VIDEO_TM` from recordings.
- 0.4: recalibration on expert replays (gem rate, Atlantis spawn chance, refills that rarely complete a run, an
  Atlantean Spoils variant); `STREAM_TM` projects the streamlined runtime's pace and stays [HYP] until measured live.
- Every unverified rule is a switch (`--rule` in the benchmark), so results can be checked under alternatives.

## Recognition and runtime

- Recognition compares each cell with every sprite composited over that cell's own background crop, on block means
  of the cell's centre; uncertain cells are unknown. The panel and art set are located once per encounter and again
  when the board stays unclear.
- The live lair tests showed that the game acts on **its own cursor**, which follows mouse motion it has seen; after
  an animation a stationary pointer can leave it on the previous pair. The runtime therefore moves the pointer onto
  the target, confirms with the cursor finder that the game shows that pair (nudging by 3 px for fresh motion),
  never clicks while another pair is shown, and checks every result against the predictions for the intended, stale
  and offset pairs.
- 0.4 removed every pause that needed a new START: mouse use is a short yield, losing focus makes the bot wait,
  and play resumes by itself after Duty Reports, transitions and a closed or reopened puzzle.
- Evidence capture defaults to "problems only" (at most 25 pictures per session); "calibration" adds the frames of
  the first 12 moves, a picture every 30 s and every Duty Report.

## Benchmark methodology

- `tools/simbench.py` plays seeded rounds: 120 s lair rounds and 180 s Atlantis and ordinary rounds.
- **Seed discipline.** Dev seeds 200:240 (Vampire) and 200:224 (General) are for tuning. Holdouts are used once for
  an independent check: 5000:5040 (used several times by now), 7000:7040 (0.5 against 0.4), 9000:9024 (the
  stack-gem fix). Take a fresh range (for example 11000:11040) for the next independent check, and never tune on a
  holdout.
- **Paired comparisons.** A 24–40 round mean has about ±0.5 chests of noise, so changes are compared per seed
  (paired difference ± standard error, wins and losses).
- **Pace.** Results are reported at the pace measured on the real client (LIVE_TM, plus the Vampire strategy's
  extra thinking time) and at the projected stream pace (STREAM_TM), separately.
- **The low end matters.** Lair results report the median, Frenetic share, rounds at 6 chests or fewer and the
  bottom-quartile mean, not just the mean.
- Search budgets are wall-clock limited, so results vary slightly with machine load; run one benchmark process at a
  time.

Example: `python tools/simbench.py --variant vampire --policy search --seeds 200:240 --deadline 300 --time think=0.30`
(General: `--variant atlantis|ordinary --seeds 200:224 --deadline 150`).

## Failed and closed experiments

Each one was measured and rejected; most remain as switches so they can be re-checked with new evidence.

| Experiment | Result |
|---|---|
| `local_beam` (extra beam slots near chests), 0.1 | +0.9 chests on seeds 0–15, −0.1 on 16–47: an early lesson in overfitting to tuning seeds |
| swappability-aware dead check, overlap handling, 0.1 | no gain on independent seeds |
| `extract_eval` (structural deadlock-prevention terms), 0.3 | no gain alone or with the rescue planner: targeted recovery beat penalty-based prevention |
| `stuck=0`, `above=4`, `chest_base=0.3`, 0.3 | tuning seeds 3.31 → 3.62 / 3.38 / 2.88: not adopted |
| `w_spawn` (central-spawn setup estimate), 0.3 | too slow, no signal |
| `stag_cap=4`, `w_pieces=2.5`, `bank=40`, 0.3 | no gain |
| Vampire `s0` 3/10, `bank` 30, `hard_e` 24/29, `spawn_depth` 4, `fish_free`, 0.4 | no gain or worse (for example `hard_e` at beam 16: 8.29 and 7.88 against 8.79) |
| deeper or wider search: depth 4 at 500 ms (7.08), beam 24 at 400 ms (8.29, 15/24), 0.4 | worse at the measured pace: beam 16 at 300 ms is the optimum |
| General at beam 16 / 300 ms, 0.4 | Atlantis +0.54 ± 0.68 chests but 8% fewer coins; ordinary 653 against 717 coins/min |
| dead-chest charge 4 instead of 14, 0.5 | worse at the low end |
| pricing a board with no clearing swap at 6 a piece (`TOP_FLOOR=0`), 0.5 | fits the strong player better but 7 against 3 rounds at ≤ 6 chests |
| spawn credit per removed piece (`piece_credit=1`) or counting stacked pieces once (`=3`), 0.5 | more unrelated clears / 9.70 and 32/40 |
| `WAIT_FLOOR` (a plan's dead end costs at least 20), 0.5 | no gain |
| gem lift (count gems that would rise into a rescuing row), 0.5 | −0.40 ± 0.23 chests paired, 31/40 against 36/40 |
| pausing on mouse movement, 0.2 | replaced by the 0.35 s yield (no new START needed) |

## Architectural decisions

- **One engine, many consumers.** Simulator, solver, benchmark and live loop share `engine.py`; the live loop logs
  the engine's prediction for each move, so model errors are measurable (`model agreement`).
- **Average-reward search over a time model** rather than a per-move score, because duty performance and chests per
  round are rates.
- **Goal mode with a separate extraction estimate** (`chestplan.py`) because a shallow search cannot see the setup
  swaps that free a chest.
- **Two strategies selected by the encounter**, each benchmarked separately, so a lair improvement cannot quietly
  cost coins in ordinary hauls (and vice versa).
- **Closed experiments stay as switches** with their measured result in a comment, which keeps the reasoning next to
  the code and makes re-checks cheap.
- **Recognition never guesses.** Unknown cells are excluded from swaps and result checks.
- **One module sends input**, behind guards, and a test enforces it.
- **No game media in the repository.** Art and fonts are read from the player's installation at run time.

## Real-client evidence

All live evidence comes from short supervised sessions:

- **v0.2.0, Atlantis (17 moves).** Chests were recognised and tracked; the coin objective made progress on 2 of 16
  chest moves and stalled with a chest at rows 1–2 under one piece. Measured pace: idle swap 0.41 s, clearing move
  about 1.07 s plus 0.24 s per cascade wave, median move 1.82 s (the expert: about 1.0 s). The game reacted to a click
  after 262 ms (median); v0.2.0 then waited 291 ms after the last visible change. Five false "no change" events came
  from overlays and long cascades, and one click hit a stale game cursor. This session defined `LIVE_TM` and led to
  goal mode.
- **v0.2.0, two Vampire lairs.** The bot waited correctly through the 224 s swordfight. In the haul the solver's
  choices were sound on every logged board (the model predicted results exactly when the right pair was hit), but
  execution failed: the click point selected the pair one row above, the game's cursor stayed on the previous pair,
  and a cell hidden under the game's cursor kept the board from being accepted. This led to the measured cursor
  geometry and hover-confirm aiming.
- **v0.4.0, one session with no puzzle open.** The bot waited and sent no input; idle use 0.3–3.7% of one core and
  78–82 MB.
- **v0.5.0 has not been run against the real game.**

No duty-performance rating has been recorded with the bot yet.

## Current limitations

- **Live validation.** 0.5 is offline validated only. The first supervised sessions should measure the real pace
  (aim, reaction, animation and wait times per move, `tools/runstats.py`), then feed a new time model into the
  benchmark and re-check on fresh seeds.
- **Vampire target.** The design target, Frenetic in at least 90% of rounds at the measured pace, is not met in
  simulation (85%; 92.5% at the projected pace). The low tail is mutual deadlocks after cascade spawns (holdout seed
  7013: 0 hauls, two chests each blocking the other for 115 moves) and second chests born gem-dependent (38% of second
  spawns against 18% of first ones). Ideas: steer gems by clearing above them (gems fire when swapped, so they can
  only float into place), avoid cascades that can spawn beside a one-sided chest, and the lair's Restart button.
- **Unverified rules ([HYP]).** The lair spawn charge (15 coins) and whether readiness has a time component; whether
  a second chest needs its own 2x2 clear; whether clicks are accepted during animations; whether gems destroy or skip
  chests.
- **General trade-off.** The spawn credit costs 5–10% of coins in Atlantis; whether that lowers the duty rating is
  unknown (revert: `piece_credit=0` in `params_for("general")`).
- **Restart button.** Not used: its location and effect in the lair are unknown.
- **Window size.** Only the classic 800 x 600 client layout is supported.
