"""Run the level generator inside a real MicroPython interpreter.

CPython accepts syntax that MicroPython rejects, and MicroPython evaluates
type annotations where CPython only stores them, so compiling with
mpy-cross is not enough to be sure the board code runs. This script
generates levels in a MicroPython interpreter and checks each one: every
floor and stairs cell can be reached from the player's start, and the room
numbers of the cells match the room rectangles.

It needs a MicroPython interpreter that runs programs, such as a build of
the unix port (mpy-cross only compiles). Run it from the repository root:

    micropython -X heapsize=180k tools/check_level_micropython.py [seeds]

The heap size option is the unix port's way to shrink the heap to the
size of the board's, which shows whether a level fits in it.
"""

import gc
import sys

sys.path.insert(0, "src")

from level import FLOOR, STAIRS, LAST_DEPTH, NO_ROOM, generate_level

seeds = int(sys.argv[1]) if len(sys.argv) > 1 else 1000
minimum_free = 2**30

for seed in range(seeds):
    for depth in range(1, LAST_DEPTH + 1):
        # The level of the previous iteration stays alive until the
        # assignment below replaces it, so the figure reported at the end
        # is the heap with two levels in it at once.
        gc.collect()
        level = generate_level(depth, seed)
        minimum_free = min(minimum_free, gc.mem_free())

        reached = bytearray(level.width * level.height)
        pending = [level.player_start]
        reached[level.player_start[1] * level.width + level.player_start[0]] = 1
        while pending:
            x, y = pending.pop()
            for neighbour_x, neighbour_y in ((x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)):
                if not (0 <= neighbour_x < level.width and 0 <= neighbour_y < level.height):
                    continue
                index = neighbour_y * level.width + neighbour_x
                if not reached[index] and level.cells[index] in (FLOOR, STAIRS):
                    reached[index] = 1
                    pending.append((neighbour_x, neighbour_y))

        # Every walkable cell must be reached, not only the exit and the
        # rooms: a floor cell nothing can reach would be a corridor dug off
        # the chain.
        for index, cell in enumerate(level.cells):
            if cell in (FLOOR, STAIRS) and not reached[index]:
                raise SystemExit(f"cell {index} unreachable on depth {depth} of seed {seed}")

        # room_index must describe exactly the room rectangles, so the
        # game can reveal a whole room from the number of one cell.
        expected = bytearray(bytes([NO_ROOM]) * (level.width * level.height))
        for number, room in enumerate(level.rooms):
            for row in range(room[1], room[1] + room[3]):
                for column in range(room[0], room[0] + room[2]):
                    expected[row * level.width + column] = number
        if level.room_index != expected:
            raise SystemExit(f"room_index wrong on depth {depth} of seed {seed}")

print(f"{seeds * LAST_DEPTH} levels connected, heap never below {minimum_free} bytes free")
