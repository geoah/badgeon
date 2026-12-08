"""Draw a game state and the text of the splash screens into framebuffers.

The board's front end and the desktop window in tools/play.py both call
this module, so the window shows the badge's pixels exactly. Everything
here works on a framebuf.FrameBuffer given by the caller, which allocates
it once and reuses it: a frame is 4736 bytes, which is too much to
allocate per turn on a heap of about 180 KB.
"""

import framebuf

import tiles

# The screen is landscape here, 15 tiles of 16 pixels wide and 8 high,
# with the sidebar to their right. The board rotates the finished frame
# into the portrait buffer of the display driver.
WIDTH = 296
HEIGHT = 128
TILE_SIZE = tiles.TILE_SIZE
VIEW_WIDTH = 15
VIEW_HEIGHT = 8

# The tiles take 240 pixels and seven characters of text take 56, which
# is one pixel more than the screen has. The column given up is the last
# pixel column of the fifteenth tile column, which is the divider: losing
# the divider instead would make the right edge of the wall tiles touch
# the text, and clipping the text would cut a seventh character short.
DIVIDER_X = VIEW_WIDTH * TILE_SIZE - 1
SIDEBAR_X = VIEW_WIDTH * TILE_SIZE
SIDEBAR_LINE_HEIGHT = 16

# The picture of a splash screen takes the left 196 pixels; the column
# to its right is white in the file, for the text drawn here.
SPLASH_COLUMN_X = 196
SPLASH_COLUMN_WIDTH = WIDTH - SPLASH_COLUMN_X
SPLASH_BLACK = 0
SPLASH_SCREENS = ("title", "death", "victory")

# The tiles wrapped in framebuffers, made the first time each is drawn.
# The blit needs a framebuffer as its source, and one over the bytes of
# tiles.py cannot be made, as MicroPython asks for a writable buffer.
_tile_frames = {}
_light_tile_frames = {}

# The mask of every other row of a tile in the MONO_HLSB layout, where
# a set bit is a black pixel. The even rows keep the even pixel columns
# and the odd rows the odd ones, which leaves the pixels where the column
# and the row are both even or both odd: a checkerboard. The rows start
# with the even mask, as row zero of a tile is even.
ROW_MASKS = (0xAA, 0x55)


def _tile_frame(name, frames, light):
    frame = frames.get(name)
    if frame is None:
        data = bytearray(tiles.TILES[name])
        if light:
            # Masking two bytes of every row is all it takes to make the
            # lighter copy, and it is done once per tile and not for
            # every cell of every frame.
            for row in range(TILE_SIZE):
                mask = ROW_MASKS[row % 2]
                data[row * 2] &= mask
                data[row * 2 + 1] &= mask
        frame = framebuf.FrameBuffer(data, TILE_SIZE, TILE_SIZE, framebuf.MONO_HLSB)
        frames[name] = frame
    return frame


def tile_frame(name):
    """Return the tile as a framebuffer, with all of its black pixels."""
    return _tile_frame(name, _tile_frames, False)


def light_tile_frame(name):
    """Return the lighter copy of a tile, black on a checkerboard of pixels only.

    It is drawn on cells the player has seen but cannot see right now,
    which reads as the same place behind what is in sight.
    """
    return _tile_frame(name, _light_tile_frames, True)


def draw(fb, game):
    """Draw the whole frame for the game into fb, a MONO_HLSB frame of WIDTH by HEIGHT.

    The view follows the player and stops at the edges of the map, so
    the player stands in the middle of the view except there. Cells the
    player has never seen are black, and so is whatever lies outside
    the map. Cells the player has seen but cannot see right now get the
    lighter copy of their tile, and Game.tile_name hides monsters on
    those cells.
    """
    # Only the map area is black where nothing has been seen: the sidebar
    # is drawn in black on white below, which a black background would
    # hide.
    fb.fill(0)
    fb.fill_rect(0, 0, VIEW_WIDTH * TILE_SIZE, HEIGHT, 1)
    level = game.level
    left = max(0, min(game.player[0] - VIEW_WIDTH // 2, level.width - VIEW_WIDTH))
    top = max(0, min(game.player[1] - VIEW_HEIGHT // 2, level.height - VIEW_HEIGHT))
    for row in range(VIEW_HEIGHT):
        map_y = top + row
        for column in range(VIEW_WIDTH):
            map_x = left + column
            name = game.tile_name(map_x, map_y)
            if name is not None:
                if game.is_visible(map_x, map_y):
                    frame = tile_frame(name)
                else:
                    frame = light_tile_frame(name)
                fb.blit(frame, column * TILE_SIZE, row * TILE_SIZE)

    fb.vline(DIVIDER_X, 0, HEIGHT, 1)
    lines = game.sidebar()
    # The lines are centred vertically, leaving as much room above as below.
    top = (HEIGHT - len(lines) * SIDEBAR_LINE_HEIGHT) // 2
    for number, line in enumerate(lines):
        fb.text(line, SIDEBAR_X, top + number * SIDEBAR_LINE_HEIGHT, 1)


def splash(fb, screen, depth, best):
    """Draw the text column of a splash screen into fb, a GS8 frame of WIDTH by HEIGHT.

    fb already holds the picture, so only the text is added. The title
    screen ignores depth and the death and victory screens show how deep
    the run got next to the best run so far.
    """
    if screen == "title":
        lines = ("Badgeon", "", "best %d" % best, "", "press", "any key")
    elif screen == "death":
        lines = ("You", "died", "", "depth %d" % depth, "best %d" % best)
    elif screen == "victory":
        lines = ("You", "win!", "", "depth %d" % depth, "best %d" % best)
    else:
        raise ValueError("unknown splash screen %s" % screen)

    # Each line takes a row of 16 pixels, like a tile. The block of lines
    # is centred vertically in the screen and each line horizontally in the
    # column, which is twelve characters wide.
    top = (HEIGHT - len(lines) * SIDEBAR_LINE_HEIGHT) // 2
    for number, line in enumerate(lines):
        x = SPLASH_COLUMN_X + (SPLASH_COLUMN_WIDTH - len(line) * 8) // 2
        fb.text(line, x, top + number * SIDEBAR_LINE_HEIGHT, SPLASH_BLACK)
