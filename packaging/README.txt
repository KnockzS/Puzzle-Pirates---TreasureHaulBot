TreasureHaulBot - Treasure Haul solver for Puzzle Pirates (ordinary hauls, Atlantis/Haunted, Vampire lairs)

1. Start Puzzle Pirates (classic 800 x 600 window) and open a Treasure Haul.
2. Run TreasureHaulBot.exe and press START (choose the window if several clients run).
3. Click into the game window: play begins when the puzzle is in front.

STOP, the stop shortcut (Ctrl+Alt+X) or closing the launcher ends play. While you move the mouse the bot
holds off and takes over again once the mouse has been still for a moment; no need to press START again.
Clicking another window, a Duty Report or a closed puzzle makes the bot wait; it resumes by itself.
The strategy follows the encounter: chests only in Vampire lairs; coins plus chest extraction elsewhere.

Game files: the puzzle pictures are read from your own Puzzle Pirates installation (found automatically;
otherwise choose the game folder under Advanced settings > Game folder). No game files are included.
Network: the bot never connects to the internet. Nothing is downloaded or sent.
Your files: settings.json and the session logs (runs\, Advanced settings > Open session logs) are written
next to the program. Logs may contain pictures of the game window; they stay on your computer.

Check: TreasureHaulBot.exe --selftest result.json (no window, no input; plays a simulated table when the game
is installed). Licence: LICENSE.txt (MIT); bundled components: THIRD_PARTY_NOTICES.md and licenses\.
Automation may be against the game's rules: check them before using the bot on a live account.
