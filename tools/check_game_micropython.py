"""Run the game inside a real MicroPython interpreter.

CPython accepts syntax that MicroPython rejects, and MicroPython evaluates
type annotations where CPython only stores them, so compiling with
mpy-cross is not enough to be sure the board code runs. This script
plays a few hundred turns with the scripted player from tools/bot.py,
saves and loads the game every fifty turns and checks each time that the
loaded game is identical to the one that was saved, then identical again
after both have played the same turns on.

It needs a MicroPython interpreter that runs programs, such as a build
of the unix port (mpy-cross only compiles). Run it from the repository
root:

    micropython -X heapsize=180k tools/check_game_micropython.py [turns]

The heap size option is the unix port's way to shrink the heap to the
size of the board's, which shows whether a game fits in it.
"""

import gc
import sys

sys.path.insert(0, "src")
sys.path.insert(0, "tools")

import bot
from game import PLAYING, SIDEBAR_LINES, SIDEBAR_WIDTH, Game

turns = int(sys.argv[1]) if len(sys.argv) > 1 else 300
SAVE_EVERY_TURNS = 50
minimum_free = 2**30

game = Game(7)
for turn in range(turns):
    # The game of the previous turn stays alive while the loaded one is
    # built, so the figure reported at the end covers two games at once.
    gc.collect()
    minimum_free = min(minimum_free, gc.mem_free())

    game.step(bot.choose_action(game))
    for line in game.sidebar():
        if len(line) > SIDEBAR_WIDTH:
            raise SystemExit(f"sidebar line '{line}' is too wide")
    if len(game.sidebar()) != SIDEBAR_LINES:
        raise SystemExit("sidebar has the wrong number of lines")

    if game.status != PLAYING or game.turns % SAVE_EVERY_TURNS == 0:
        before = game.save()
        game = Game.load(before)
        if game.save() != before:
            raise SystemExit(f"loaded game differs from the saved one on turn {game.turns}")
    if game.status != PLAYING:
        break

gc.collect()
print(
    f"{game.turns} turns played on depth {game.depth}, "
    f"save of {len(game.save())} characters, heap never below {minimum_free} bytes free"
)
