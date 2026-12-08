"""Render a fixed set of frames, in MicroPython as well as in CPython.

tools/check_render_micropython.py imports this to get the frames drawn
with the stand-in framebuf on CPython, and runs this same file in a unix
build of MicroPython, where it prints the frames in hexadecimal, one per
line, drawn there with the real framebuf. The two must be identical.

The frames come from one game on a level built here without the random
module, walked through a fixed list of actions. A generated level would
not do: the random module of MicroPython is not the one of CPython, so
the same seed makes two different levels and the frames would have
nothing in common to compare. The level has a room in every corner of
the map joined by corridors, and the walk goes around all four and back
through the middle, so the frames cover rooms, corridors, a fight, the
items, every edge of the map, where the view stops following the player,
and the text of each splash screen. Nothing here may use syntax
MicroPython rejects or annotations, as it runs on both.
"""

import gc
import sys

sys.path.insert(0, "src")
sys.path.insert(0, "tools")

import framebuf

import game
import level
import render

WALK = (
    # Down into the corridor row, then right: the first steps attack a rat
    # that stands in the way, and the rest reach the top right room.
    (game.DOWN,)
    + (game.RIGHT,) * 40
    # Down the corridor on the right to the bottom right room.
    + (game.DOWN,) * 18
    # Left along the bottom to the bottom left room.
    + (game.LEFT,) * 39
    # Up the corridor on the left to the corridor row again.
    + (game.UP,) * 18
    # Right to the corridor into the middle, down into the middle room.
    + (game.RIGHT,) * 19
    + (game.DOWN,) * 8
    # Left onto a potion, then right past the stairs onto a second potion
    # and the sword.
    + (game.LEFT,)
    + (game.RIGHT,) * 4
    # Drink a potion, or wait when there is nothing to drink.
    + (game.ACTION,)
)
FRAME_EVERY_ACTIONS = 6

# The hexadecimal form of a frame is written in pieces of this many bytes.
CHUNK_BYTES = 4096

MINIMUM_FREE_HEAP = 2**30


def fixed_level():
    """Return a level with a room in each corner, one in the middle and corridors between.

    The level is the same on every interpreter, as nothing in it is random.
    """
    cells = bytearray([level.WALL] * (level.MAP_WIDTH * level.MAP_HEIGHT))

    def carve(x, y, width, height):
        for row in range(y, y + height):
            for column in range(x, x + width):
                cells[row * level.MAP_WIDTH + column] = level.FLOOR

    # Rooms of seven by four in the corners and eight by four in the
    # middle, all at least one cell away from the edge of the map.
    rooms = ((1, 1, 7, 4), (40, 1, 7, 4), (1, 19, 7, 4), (40, 19, 7, 4), (20, 10, 8, 4))
    for room in rooms:
        carve(*room)
    # The corridors run along the middle row of the corner rooms and the
    # middle column of the rooms on the left and on the right, so the
    # walk can go from a room straight into a corridor.
    carve(8, 3, 32, 1)
    carve(8, 21, 32, 1)
    carve(4, 4, 1, 17)
    carve(43, 4, 1, 17)
    carve(23, 3, 1, 19)
    stairs_x, stairs_y = 24, 11
    cells[stairs_y * level.MAP_WIDTH + stairs_x] = level.STAIRS

    room_index = bytearray([level.NO_ROOM] * len(cells))
    for number, room in enumerate(rooms):
        for row in range(room[1], room[1] + room[3]):
            for column in range(room[0], room[0] + room[2]):
                room_index[row * level.MAP_WIDTH + column] = number

    return level.Level(
        1,
        cells,
        [tuple(room) for room in rooms],
        room_index,
        (5, 2),
        (stairs_x, stairs_y),
    )


def fixed_game():
    """Return a game on the fixed level, with a rat in the way and things to pick up."""
    state = game.Game(1)
    # The game made a random level of its own, which is replaced whole:
    # the cells, where the player and the monsters stand, and what has
    # been seen, all belong to the level.
    state.level = fixed_level()
    state.player = [5, 2]
    state.revealed = bytearray(level.MAP_WIDTH * level.MAP_HEIGHT)
    # The game's own way of making a monster is used, as a monster
    # holds more than its kind and where it stands.
    state.monsters = [
        state._new_monster(6, 3, game.RAT),
        state._new_monster(26, 12, game.GOBLIN),
    ]
    # The walk is long and the monsters chase, so the player gets more hit
    # points than a game starts with, to reach the end of the walk alive.
    state.max_hit_points = 40
    state.hp = 40
    state.potions_on_floor = [[22, 11], [25, 11]]
    state.powerup = [26, 11, game.SWORD]
    return state


def camera(state):
    left = max(
        0,
        min(
            state.player[0] - render.VIEW_WIDTH // 2,
            state.level.width - render.VIEW_WIDTH,
        ),
    )
    top = max(
        0,
        min(
            state.player[1] - render.VIEW_HEIGHT // 2,
            state.level.height - render.VIEW_HEIGHT,
        ),
    )
    return left, top


def remembered_cell_on_screen(state, left, top):
    """Tell whether a cell the player has seen but cannot see now is in the view."""
    for map_y in range(top, top + render.VIEW_HEIGHT):
        for map_x in range(left, left + render.VIEW_WIDTH):
            index = map_y * state.level.width + map_x
            if state.revealed[index] and not state.is_visible(map_x, map_y):
                return True
    return False


# The sidebar is the column of bytes from the divider to the right edge
# of every row. The frame is black on white there, with the text, so
# some of its pixels are black, but far from most.
SIDEBAR_FIRST_BYTE = render.DIVIDER_X // 8
MOST_BLACK_SHARE = 5
BITS_SET = tuple(sum((value >> bit) & 1 for bit in range(8)) for value in range(256))


def check_sidebar(frame):
    black = 0
    for start in range(0, len(frame), render.WIDTH // 8):
        for byte in frame[start + SIDEBAR_FIRST_BYTE : start + render.WIDTH // 8]:
            black += BITS_SET[byte]
    share_black = 100 * black // (8 * (render.WIDTH - render.DIVIDER_X) * render.HEIGHT)
    # The check that compares the two framebuf implementations cannot
    # see a frame that is wrong in both, such as a sidebar a black fog
    # hid the text of, so the frame itself is looked at here.
    if not 0 < share_black < 100 // MOST_BLACK_SHARE:
        raise SystemExit(
            "the sidebar of a frame is %d%% black, with no text visible" % share_black
        )


def frames():
    """Yield each frame once, as its name and the buffer holding its bytes.

    Frames are yielded one at a time rather than returned in a list,
    because a list of them is several hundred kilobytes, which does not
    fit next to a game in the heap of the board. For the same reason no
    frame is a copy: the caller still holds the previous frame while the
    next one is made, so each is the buffer itself, which is filled again
    for the next frame. A caller must be done with a frame before asking
    for the next one, and copy it if it has to keep it.
    """
    # The splash screens go first, while the heap is still untouched
    # by a game: their greyscale buffer of 37888 bytes has to be one
    # block, and after a game the unix build could not find one that
    # size although it reported 140 KB free.
    splash_buffer = bytearray(render.WIDTH * render.HEIGHT)
    splash_fb = framebuf.FrameBuffer(
        splash_buffer, render.WIDTH, render.HEIGHT, framebuf.GS8
    )
    for screen in render.SPLASH_SCREENS:
        with open("src/%s.gs8" % screen, "rb") as file:
            # The four bytes before the pixels are the width and the height.
            file.seek(4)
            file.readinto(splash_buffer)
        render.splash(splash_fb, screen, 3, 5)
        yield "splash %s" % screen, splash_buffer
    del splash_buffer, splash_fb
    gc.collect()

    frame_buffer = bytearray(render.WIDTH * render.HEIGHT // 8)
    fb = framebuf.FrameBuffer(
        frame_buffer, render.WIDTH, render.HEIGHT, framebuf.MONO_HLSB
    )

    cameras = set()
    seven_character_lines = 0
    remembered_frames = 0
    state = fixed_game()
    last_turn = state.turns
    render.draw(fb, state)
    check_sidebar(frame_buffer)
    yield "game start", frame_buffer
    for number, action in enumerate(WALK):
        state.step(action)
        # Walking into a wall takes no turn, and a frame for every action
        # against the same wall would be the same frame again.
        if number % FRAME_EVERY_ACTIONS or state.turns == last_turn:
            continue
        last_turn = state.turns
        render.draw(fb, state)
        left, top = camera(state)
        cameras.add(
            (
                left in (0, state.level.width - render.VIEW_WIDTH),
                top in (0, state.level.height - render.VIEW_HEIGHT),
            )
        )
        if any(len(line) == game.SIDEBAR_WIDTH for line in state.sidebar()):
            seven_character_lines += 1
        if remembered_cell_on_screen(state, left, top):
            remembered_frames += 1
        check_sidebar(frame_buffer)
        yield "game action %d, turn %d" % (number, state.turns), frame_buffer

    if state.status != game.PLAYING:
        raise SystemExit("the walk ends the run on turn %d" % state.turns)
    if cameras != {(False, False), (False, True), (True, False), (True, True)}:
        raise SystemExit("the frames do not cover the middle and every edge of the map")
    if not seven_character_lines:
        raise SystemExit("no frame has a line of seven characters in the sidebar")
    if not remembered_frames:
        raise SystemExit("no frame shows a cell the player remembers but cannot see")


if __name__ == "__main__":
    for name, data in frames():
        print("%s\t" % name, end="")
        # The hexadecimal form is written in pieces: a splash frame is
        # 37888 bytes, and its whole hexadecimal form next to the frame
        # itself would not fit in a heap of 180 KB.
        for start in range(0, len(data), CHUNK_BYTES):
            print(data[start : start + CHUNK_BYTES].hex(), end="")
        print()
        gc.collect()
        MINIMUM_FREE_HEAP = min(MINIMUM_FREE_HEAP, gc.mem_free())
    print("heap\t%d" % MINIMUM_FREE_HEAP)
