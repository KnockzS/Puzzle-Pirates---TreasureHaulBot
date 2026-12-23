# Treasure Haul mechanics: what the model assumes and why

Labels: [WIKI] YPPedia (Treasure_Haul, Vampirate_expedition). [VIDEO id t] public recording (YouTube video id and
time), frames read in a web browser; nothing was downloaded. [ASSET] the client's media files, read from a local
installation of the game. [LEGACY] notes taken while reading an older third-party Treasure Haul bot (not included in
this repository; no code from it is used). [LIVE v0.2.0] the project's own supervised sessions on the real client.
[SIM] simulator measurement (conditional on the [HYP] rules). [HYP] an assumption that is still unverified; each one
is a switch in `engine.Rules` / `TimeModel`.

## Board and moves
- 8x8 board with 4 coin types plus 2 gems. A 45 px cell; 6 piece strips per art set [ASSET].
- The cursor is a vertical 2-cell target. A click swaps the pair, or fires a gem in the pair [WIKI][LEGACY: overlay is 45x90].
- Coins match in runs of 3+ horizontally or vertically, and cascades follow [WIKI].
- Gravity is upward: pieces float toward row 0 and new pieces enter at the bottom [WIKI][VIDEO ucqDOO69Jx4 80–84 s].
- Gems:
  - The ruby (piece4) clears its row and column; the emerald (piece5, a diamond in vampire/werewolf art) clears both diagonals [WIKI].
  - Gems chain [WIKI]. Gem lines pass over chests without breaking them [HYP].
  - New gems appear on about 2.5% of refills [VIDEO bNcmyfXYPoY: ~81 new gems for 2335 (lower bound) to ~3500
    cleared coins; the expert's board held 1.9 gems on average (88% of states had one) vs 0.4 in our simulator
    at the old 1.2%]. Big clears (4-runs, L/T shapes) made no extra gems (1 of 31 four-runs). Experts use
    gems for extraction: a ruby in a chest column empties that whole stack (123–129 s: row 6 to hauled in 4 s).
- Refills rarely complete a run on arrival [VIDEO bNcmyfXYPoY: 78–80% of expert clears agree ≥0.9 with the
  prediction from known cells, so at most ~20% cascade through new pieces; uniform random refills cascade on 63%
  of simulated clears]. The model redraws a refill that would complete a run (`Rules.refill_nomatch` = 1.0, giving
  18%); 0.0 restores uniform refills. This cut simulated ordinary coins/min from 915 to 717 [SIM].
- Swapping two identical coins is not a move [HYP]. Swaps that make no match are allowed and cost a swap animation [HYP].

## Chests
- 2x2 chests come in 3 kinds per art set [ASSET: chest2x2, chest_haunted2x2, chest_vampirate2x2, chest_werewolf2x2].
- A chest rises only when both cells directly above it are empty, and is hauled when it reaches row 0 [WIKI][VIDEO].
- Cells above a chest are not refilled, so the pieces above it are a fixed stack in each column [VIDEO 82.9–84.0 s].
- Spawn [VIDEO 80.4 s, 114.5 s]: a clear wave that removes a 2x2 square lets a chest enter at the bottom of
  that square's two columns, and it floats up. Guides say a 3x3 clear in the middle helps. With several squares
  in one wave the model takes the last in row-major order (lowest, then rightmost) [LIVE v0.2.0 vampire
  move 1: squares at (0,1), (0,2), (4,2) in a cascade wave; the chest entered in columns 2–3, not 1–2. One case:
  HYP]. Cascade waves spawn too, not only the swap's own clear [LIVE: same move, wave 2].
  The 2x2 trigger is our model [HYP].
- Spawn test on a full expert replay [VIDEO bNcmyfXYPoY, Atlantis, 11 min, 641 moves, 39 hauls; tools/expert_replay.py,
  a shown swap merged with its clear, a spawn counted when it shows within 2 s]:
  - With Atlantean Spoils (117–470 s; the description says chests then "spawn predictably when a 2x2 hole is
    made"): 18 of 20 clear waves with a 2x2 hole and a free slot spawned a chest.
  - Without Spoils: 8 of 20. Neither coins since the last spawn (36 spawned, 98 and 102 did not) nor time
    since the last spawn or haul separates them: the model is a chance of 0.4 per hole (`chest_rate`).
  - The spawn column matched the engine's choice (last square, row-major) in 13 of 15 checkable cases.
  - 10 of 28 Spoils spawns had no 2x2 hole in the waves we can see: cascades through unseen refills.
  - A rule "two adjacent columns lose ≥2 cells each" predicts no better than the 2x2 square.
- Throttle: Atlantis = chance 0.4 per hole (above) [VIDEO]; vampire lair ≥15 coins since the previous spawn [HYP].
  The old Atlantis charge (≥40 coins) stays available as a robustness alternative (`--rule chest_charge=40`).
- Up to 2 chests at once in the vampire lair [WIKI; current lair art: 2 chests in 4 of 69 states of
  VIDEO ucqDOO69Jx4 and once in DVLWiHJgZRg 86.7–88.1 s]; 1 in Atlantis/Haunted [HYP]. A player's tips
  [VIDEO DVLWiHJgZRg description]: a ready second chest takes the first available hole, so with a chest at the side
  clear a square next to it to place the second chest in other columns; after a haul with many clears the next
  chest is ready at once (haul to next spawn median 0.7 s, n=5, in that recording), consistent with a coin charge. Wrecks, flotillas and blockades have none [WIKI].
- A Restart/Dismiss button exists for stuck boards [guides]. It is not used yet.

## Scoring
- Vampire lair: chests only. Frenetic 8+, Swift 6–8, Brisk 5–6, Steady 3–5, Lethargic 2–3, Asleep 0–1 [WIKI].
  Rounds last about 2 minutes [VIDEO]. Experts reach 8–13 chests [VIDEO q7LAbMudik4, SfTsyytIeN4 9.4 avg, aDlhzAWi7YU 13].
- Expert reference, lair: older art [VIDEO aDlhzAWi7YU "13!"] 6.15 chests/min, chest life 7.05 s and 5.75 moves,
  60 moves/min, unrelated-clear share 0.20 (0.41 gems on the board and never two chests: pacing only). Current art
  [VIDEO DVLWiHJgZRg, a self-described average player, 0–130 s; fixture data/expert/lair_DVLWiHJgZRg.json]
  4.03 chests/min, chest life median 9.0 s and 4 moves, 38 moves/min, unrelated-clear share 0.17.
  Strong player, current art [VIDEO SfTsyytIeN4 "9.4 avg", 5 rounds of ~120 s; fixture data/expert/lair_SfTsyytIeN4.json]:
  10, 11, 10, 11 and 6 hauls seen (mean 9.6), 75–97 moves seen per round (about 8.5 moves per chest), chest life
  median 9.5 s and 5 moves, two chests on the board in ~15% of states, spawn columns 2–4 in 46 of 54, haul to next
  spawn median 1.8 s, unrelated-clear share 0.21. The expert makes FEWER moves per round than our bot at LIVE_TM
  (106): the gap is decisions per chest, not pace.
- Ordinary hauls (wrecks, flotillas, blockades): the rate and value of treasure (coins) matters; combos matter
  little [WIKI]. No chests. The official docs give no formula.
- Expert reference, ordinary haul at Incredible duty [VIDEO _ahHoHKN0UM, "Incredible duty performance ... No
  Chests", ordinary art, 360x476 capture read by colour]: 104 moves in 128 s (48.7 moves/min), at least 5.8 coins
  per move (cells seen clearing between stable boards; hidden cascades not counted), 17% idle setup swaps, model
  agreement 0.92. A pace reference only: the duty formula stays unknown.
- Chest seas (Atlantis, Haunted): players are "strongly encouraged to focus on hauling up the treasure chests",
  which can hold more PoE than all the regular coins [WIKI Treasure_Haul]. Chests carry 1–3 padlocks (3 = best)
  [WIKI Atlantis]. 2026-04-20 release: chests come more often during a haul bounty when the golden citadel is
  skipped, so the spawn rate is not a constant. The 2026-03-24 Atlantis rework changed maps/infamy/sharing, not
  the puzzle. Our objective there is chest-first, with coins as a secondary flow (refills bring gems and the
  spawn charge). Coins/min is not the success measure.
- Duty performance for chest seas is not documented [HYP]. The General strategy therefore keeps coins at full
  value and extracts chests by the goal estimate; both chests/min and coins/min are reported.
- Expert reference, Atlantis [VIDEO bNcmyfXYPoY, real client]: 3.68 chests/min, chest life 9.3 s (median 9.6)
  and 8.0 moves (median 7), 47% of moves are setup swaps, 60 moves/min, ≥220 coins/min (lower bound: unseen
  cascades not counted), haul to next spawn 6.3 s mean (median 4.3). Spawn columns 1–6, mostly 2–4.

## Geometry (recognition)
- The puzzle panel is 450x600 at the client origin in the classic 800x600 client [ASSET bg size][VIDEO scale 1.80].
- Board origin: ordinary (44,205); vampire and werewolf (44,185) [ASSET frame lines; VIDEO measured].
- Cursor sprites: 53x98 ordinary, 59x122 vampire, 65x108 werewolf [ASSET]. Where they sit relative to the pair
  is measured live by `CursorFinder` on the first moves.
- Click point for the pair with top cell (r,c): (ox+45c+22, oy+45(r+1)+34), 34 px into the LOWER cell. The game
  targets the pair whose lower cell is under the pointer [LIVE v0.2.0, both art sets: 34 px into row r
  selected rows r-1..r (Atlantis want 26 found 18; vampire 13 -> 5, 12 -> 4, 36 -> 28), and 34 px into row r+1
  selected rows r..r+1]. The runtime still verifies it on the first moves.
- The game acts on its own cursor, not on the click point, and that cursor follows pointer motion it has seen.
  After a move's animation a stationary pointer can leave it on the previous pair [LIVE v0.2.0, second vampire
  lair test, move 4: frames show the cursor on pair 36 (the previous move) through three clicks
  aimed at pair 20; pair 36 held two identical coins, so nothing changed; the fourth click worked. Same pattern:
  Atlantis move 6 and its last 8 clicks]. A click on a stale pair with different coins swaps that pair back:
  the "same two pieces back and forth" seen during the test. The runtime now hovers, confirms the cursor on the target
  with the cursor finder (nudging the pointer by 3 px for fresh motion), never clicks while the cursor shows
  another pair, and checks each result against the predictions for the stale and the offset pairs.

## Expert extraction pattern [VIDEO ucqDOO69Jx4; fixture data/expert/vampire_ucqDOO69Jx4.json]
Frames were classified at 30 fps in the browser (piece colours, 0 unknown cells on stable frames).
- Event 1 (80.2–84.0 s): one swap made stacked triples (row 2 '111', row 3 '222'). That cleared a 2x2 and the chest
  entered at rows 6–7 under it. The spawning move's own cascade lifted it 2 rows, and three more moves made row-0
  runs across both chest columns. **4 moves and 3.8 s from spawn to haul.** Our solver plays the same spawning
  move once the throttle is met (tests/test_expert.py).
- Event 2 (116.2–119.0 s): the chest reached rows 1–2 with one stack empty and a single piece left on the other.
  The expert made **one outer-side setup swap** ((0,4)/(1,4)), which made a row-0 run with the two columns outside
  the chest; the chest was hauled about 3 s after first sight. The solver plays the same move.
- Measured timing [VIDEO, 30 fps]: swap animation ~0.17 s, cascade waves every 0.20–0.27 s, haul ~0.2 s, a full
  cascade after a move 1.0–1.4 s, expert move intervals 0.8–1.5 s. This set the TimeModel defaults of the 0.3
  development line (think 0.15, act 0.17, wave 0.25, haul 0.2). Click acceptance during cascades is still open.
- Defects to avoid: chests at the board edge, chests overlapping in columns, and stacks emptied unevenly. These
  leave "dead" pieces with no 3-cell row segment and no colour triple in their stack.
- [SIM] With an empty stack on one side, the last 1–2 pieces can only go through the outer window (or gems).
  The beam search rarely plans the idle setup swaps this needs: traced chests stalled 10–20 moves at row 1.
  The rescue planner (solver `rescue`) searches outer-side swaps exhaustively for them.

## Chest seas: live and expert evidence (v0.2.0 live test, 0.3 development)
- [LIVE v0.2.0, Atlantis test] Atlantis uses the ordinary art (variant "ordinary").
  Chests were recognised and tracked (spawn at rows 6–7, col 3; rose to rows 1–2). Timing: idle swap 0.41 s,
  clearing move ≈ 1.07 s + 0.24 s per wave, median move 1.82 s (LIVE_TM in engine.py). "Ching!" text, sparkles
  and flying coins kept 5–15 cells unclear for more than 2 s after long cascades. A click 0.4 s after the
  previous one re-swapped the previous pair (stale game cursor).
- [LIVE] Root cause of the stall: ordinary art was played with the coin objective, where a chest was worth 40
  and only 60% while on the board. One-move chest raises were available on moves 4, 5 and 7, and v0.2.0 cleared
  coins instead. From move 8 the chest sat at rows 1–2 under one piece; the moves that free it are setup swaps,
  which score nothing in a coin evaluation. Fixture: data/live/atlantis_v020.json (tests/test_live.py).
- [VIDEO bNcmyfXYPoY, "Atlantis Rework Treasure Haul 37 Chests", published 2026-05-02, 0.5 s scan + 15 fps
  frames] About 37 chests in ~640 s, one every ~17 s. A chest typically lives 5–10 s from spawn to haul, with
  occasional 15–20 s stalls (one-sided last piece). The next spawn comes 4–9 s after a haul. Spawns are almost all in
  columns 2–5 and one chest at a time. At 13.7–15.0 s an idle setup swap, then a swap that made stacked
  triples ('222' over '333'), cleared a 2x2 and the chest entered under it (columns 4–5). It was hauled ~5 s and
  ~5 moves later. The expert does not clear unrelated coins while a chest is extractable.
- Geometry [SIM, follows from the rules above]: a chest in columns 2–4 always has free columns on both sides,
  so every stack piece has a row window. In columns 0–1 or 5–6 the outer stack can only leave through runs that
  include the inner stack, so it needs the inner stack to hold its colours (or a gem). Such chests are usually
  gem-dependent at spawn (10 of 15 traced cases). This matches the YPPedia tip to clear toward the middle so
  chests spawn centrally.

## Vampire lair: live sessions and simulation findings (v0.2.0 live tests, 0.3 development)
- [LIVE v0.2.0, two vampire lair tests] The bot waited correctly through the
  224 s swordfight phase. In the haul, the solver's choices were sound on every logged board (it found the chest
  raise; tests/test_live.py LiveVampireTest), but execution failed:
  (1) the click point selected the pair one row above (moves 2 and 3; row 0 targets are clamped, so move 1
  worked); (2) the game's cursor stayed on the previous pair, so clicks repeated that pair (move 4, 3 clicks);
  (3) in the first test the game's cursor hid cell 4 above our target pair, and only cells under our own pair were
  tolerated as unclear, so the stable board was never accepted and the run ended on "board cells unclear".
  When the right pair was hit, the model predicted the result exactly (agreement 1.0). The bot did not
  oscillate in the solver sense; the repeated swapping was execution against a stale game cursor.
- [SIM, vampire seeds 0–11, live timing] The v0.3 objective spent 71% of round time with every chest
  gem-dependent. 34 of 59 spawns left a dead state. 16 of those were foreseen: the whole-board value counted a
  dead second chest at 60% of a flat 30 and still banked it, so filling the last slot with a dead chest looked
  26 moves better. 18 came blind from cascades of unknown refills (85% of blind spawns were dead).
- [SIM] Typical deadlock: two chests side by side (or an edge chest) whose outer stacks can only clear through
  the other stack's colours. With both slots dead, no spawn can come, and only gems free the board.
- [SIM] An estimator defect: a run through another chest's stack used that stack's piece but left it in place,
  so the plan reused it; a dead chest was rated 3 moves, and the search alternated two idle swaps for 90 s.

## Vampire lair: strong player vs solver, move by move (0.5 development)
Same phase/effect classification on the strong player's replay [VIDEO SfTsyytIeN4, 443 moves, 51 hauls] and on
simulated 0.4 play (seeds 200–215, LIVE_TM):
- Moves per chest: player 8.7; 0.4 10.4. No-chest moves per chest: player 2.0, 0.4 3.2. Pieces removed per move on
  chest boards (hauls included): player 1.21, 0.4 1.14. The gap was the no-chest phase and the second chest, not
  the removal rate.
- Spawning: on 59 single-move no-chest boards the player spawned at once 14 times, the 0.4 solver 8: its state
  value charged a fresh chest's full stacks (~10 pieces) at once, so a live spawn looked worse than no chest.
- Stacking on purpose: 19 of 51 two-chest states had the chests in the same columns, and several pairs were hauled
  in one move (31.6 s, 49.0 s, 655.4 s). Two-chest column distances: 0: 11, 1: 8, 2: 15, 3: 14, 4: 3.
- "Gem-dependent" is not dead: 94 of the 105 chest states our structural check called dead had a clickable gem;
  the player hauled 26 chests out of such states. Chests our estimate rates 30 were hauled in 11.3 moves (player,
  63 states) and 11.0 moves (0.4 simulation, 147 of 233 states; the other 86 never).
- Estimate calibration (player's moves until that chest was hauled): rated 0–2: 3.7; 3–5: 4.8; 6–8: 5.5;
  9–11: 7.3; 12–17: 8.6–8.8; 18–20: 8.8. A board where no piece has a clearing swap in reach was priced at least
  20 on its own but 6 a piece at the end of a plan; the same pricing (6 a piece) fits the player better (states
  rated ≥ 18 but hauled within 6 moves: 17 → 11).
- Gaps: a stack column with empty cells under a piece (they cannot refill while the chest blocks the column) in
  28% of the player's chest states (other lairs 20% and 50%; simulation 35%), so gapped chests are real.
- [VIDEO -jwdjQLdGHk 80 s, older lair art] three chests stacked in columns 2–3. No current-art recording shows
  more than two (SfTsyytIeN4: 0 of 354 states), so the model keeps two.

## Bot overhead against game animation
- [LIVE v0.2.0, Atlantis test, 17 moves] The game reacted to a click after 262 ms (median); the last
  visible change of a move came at 1243 ms; v0.2.0 then waited 291 ms more (median, mean 349) before deciding.
  A move took 1.82 s median against the expert's ~1.0 s (60 moves/min).
- The streamlined runtime (0.4) needs two stable reads (~40 ms) instead of fixed settle delays, aims with fewer
  polls and yields to the operator's hand instead of pausing. Each move now logs aim_ms, react_ms, anim_ms and
  wait_ms (tools/runstats.py) so the overhead can be measured on the first supervised run.
- `STREAM_TM` (engine.py) projects the streamlined pace (think 0.12, act 0.12, idle swap 0.11, clear 0.30,
  wave 0.24) [HYP until measured live]; LIVE_TM stays the conservative default for benchmarks.

## Open questions (for recordings or a supervised live check)
1. The exact spawn trigger and throttle, and whether a second chest needs its own 2x2 clear.
2. Whether clicks are accepted during clear/float animations. This matters a lot for throughput (TimeModel).
3. Whether gems destroy or skip chests.
4. Cursor placement relative to the pointer: measured live (see Geometry). Open: why the game's cursor sometimes
   ignores pointer motion after a move (event coalescing during animation is the working hypothesis).
