"""The front end of the Badger 2040 W: display, buttons, power and the flow of screens.

main.py calls main() when the board starts. Nothing here knows the rules of
the game: it turns button presses into actions for game, draws a run with
render into the display, and keeps the run and the best depth reached in
a file, so that a run is carried on after the board has turned itself off.

The run in progress is kept in the file SAVE_NAME and the best depth
reached in any run in BEST_NAME, a file of its own. Both are written to
a temporary file first that is renamed over the real one once it is
complete, so that a power cut while writing leaves the old file and
not half of the new one.

Nothing here can be tried without the board, so
tools/check_badger_micropython.py plays this module in a unix build of
MicroPython through tools/badger_board.py, which stands in for the pins,
the clock and the power cut.
"""

import os
import random
import time

import framebuf
import micropython
from machine import SPI, Pin

import game
import render
import uc8151

# Pin numbers, from the source of the Pimoroni badger2040 module for this board.
BUTTON_DOWN = 11
BUTTON_A = 12
BUTTON_B = 13
BUTTON_C = 14
BUTTON_UP = 15
# Driving this pin low cuts the power the board takes from its battery,
# and it has to be driven high when the board starts, or the board turns
# off at once on battery. On USB power the pin changes nothing.
ENABLE_3V3 = 10

# How the landscape frame is turned into the portrait buffer of the
# display driver, as (flip left to right, flip top to bottom). No flip
# follows from the driver scanning the panel as the Pimoroni library
# does, and it was checked on a badge, with the A, B and C buttons
# below the screen. An earlier test seemed to need the left to right
# flip, but the badge then ran an older build; (True, False) shows the
# picture mirrored. If the picture comes out wrong, change this and
# nothing else: upside down is (True, True), mirrored left to right is
# (True, False) and top to bottom is (False, True). Only the picture is
# affected: the buttons stay where they are on the badge.
FLIPS = (False, False)

# The action of each button, as (pin number, action), in the order they
# are read. A, B and C lie in a row below the screen, A on the left and
# C on the right, and UP and DOWN are the two buttons on the right edge
# of the badge. So A and B move left and right, the way they lie, and C
# acts. The buttons stay as they are whatever FLIPS says: they are where
# they are on the badge, and a picture turned the other way does not
# move them.
BUTTONS = (
    (BUTTON_A, game.LEFT),
    (BUTTON_B, game.RIGHT),
    (BUTTON_C, game.ACTION),
    (BUTTON_UP, game.UP),
    (BUTTON_DOWN, game.DOWN),
)

# The buttons are read every POLL_MS milliseconds. A reading counts only
# once it has stayed the same for DEBOUNCE_POLLS readings, which rides
# over the bounce of the contacts when a button is pressed and when it
# is let go.
POLL_MS = 10
DEBOUNCE_POLLS = 2

# After this long without a button press the run is saved and the power
# is cut.
IDLE_MS = 2 * 60 * 1000

# The refresh speed of the display driver, from 0 to 6, in its mode
# without flicker. One refresh at speed 4 drives every pixel that
# changes for about 320 milliseconds, and the faster speeds drive them
# for less, which may leave them grey. 4 is a guess that has not been seen
# on a display: if the game feels slow, try 5 here.
SPEED = 4

# The levels of grey the splash screens are shown in. The driver takes
# 32, 16, 8 or 4, and 8 is what the pictures were drawn for, see
# tools/convert_assets.py.
GREYS = 8

SAVE_NAME = "save.json"
BEST_NAME = "best.txt"
# What is added to the name of a file while it is being written.
TEMPORARY_ENDING = ".tmp"


@micropython.viper
def rotate(source: ptr8, target: ptr8, flip_x: int, flip_y: int):
    """Copy the landscape one-bit frame in source into target, turned for the display.

    Both are in the MONO_HLSB layout: source is 296 by 128, the frame the
    game is drawn into, and target is 128 by 296, the buffer the display
    driver sends. A pixel at (x, y) of the landscape frame goes to (y, x)
    of the portrait one, so a byte of source, which holds eight pixels
    of a row, ends up as one bit in each of eight bytes of target.
    """
    for i in range(4736):
        target[i] = 0
    for y in range(128):
        # The row of the landscape frame becomes a column of the portrait
        # buffer, or the one at the other end when the picture is flipped
        # top to bottom.
        column = 127 - y if flip_y else y
        byte = column >> 3
        shift = 7 - (column & 7)
        for group in range(37):
            value = source[y * 37 + group]
            for bit in range(8):
                row = 295 - group * 8 - bit if flip_x else group * 8 + bit
                target[row * 16 + byte] |= ((value >> (7 - bit)) & 1) << shift


@micropython.viper
def rotate_row(row: ptr8, text: ptr8, target: ptr8, y: int, flip_x: int, flip_y: int):
    """Copy one landscape row of a splash screen into target, the greyscale portrait buffer.

    row holds the row of the picture as it comes from its file, one byte
    per pixel, and text the text that goes where the picture ends, 100
    pixels wide with one bit per pixel, set where a pixel is black. A
    pixel at (x, y) of the landscape screen goes to (y, x) of the
    portrait one, as in rotate.
    """
    pixel_y = 127 - y if flip_y else y
    for x in range(196):
        pixel_x = 295 - x if flip_x else x
        target[pixel_x * 128 + pixel_y] = row[x]
    for x in range(100):
        pixel_x = 295 - 196 - x if flip_x else 196 + x
        index = y * 100 + x
        black = (text[index >> 3] >> (7 - (index & 7))) & 1
        target[pixel_x * 128 + pixel_y] = 255 - black * 255


class Display:
    """The e-paper display and the buffers drawn into, made once when the board starts.

    The buffers are kept for as long as the board has power instead of
    being made for each frame. The largest is 37888 bytes, and after a
    long run the heap is too fragmented to find a free block of that
    size, although most of it is free.
    """

    def __init__(self, portrait):
        # One buffer serves two layouts. A splash screen is shown in
        # greyscale, with one byte per pixel in the order the driver takes
        # for its greyscale update, and the dungeon is drawn with one bit
        # per pixel, in the first 4736 bytes of the same buffer, which is
        # what the driver is given to send. Making the greyscale buffer
        # only for the splash screens would ask for a second block of
        # 37888 bytes, which may not be free at the end of a long run.
        # It is made before this module is imported, see main.py.
        self.portrait = portrait
        self.bits = memoryview(self.portrait)[: render.WIDTH * render.HEIGHT // 8]
        # The display hangs on the first SPI bus of the board, at the pins
        # the demo of the display driver uses.
        spi = SPI(
            0, baudrate=12000000, phase=0, polarity=0, sck=Pin(18), mosi=Pin(19), miso=Pin(16)
        )
        # The panel is scanned the way the Pimoroni library scans it, with
        # mirror_y, into whose frame the rotation turns the game's frames.
        # Black pixels are driven towards black for two frames on every
        # refresh, as without that the mode without flicker lets them
        # fade towards grey with each move. The driver warns that this
        # may harm the panel in the long run, which is why it is off by
        # default; on a badge the contrast was clearly better with it.
        self.driver = uc8151.UC8151(
            spi,
            cs=17,
            dc=20,
            rst=21,
            busy=26,
            speed=SPEED,
            no_flickering=True,
            mirror_y=True,
            dangerous_reaffirm_black=True,
        )
        # The text of a splash screen is drawn into a greyscale frame of
        # the whole landscape screen, the way tools/play.py draws it. The
        # frame lies over the portrait buffer, as that is the only
        # greyscale buffer there is. The text is black or white only, so
        # it is kept as one bit per pixel, 1600 bytes instead of the
        # 12800 of a greyscale copy, before the picture is rotated into
        # the portrait buffer over it.
        self.landscape_grey = framebuf.FrameBuffer(
            self.portrait, render.WIDTH, render.HEIGHT, framebuf.GS8
        )
        self.text = bytearray(render.SPLASH_COLUMN_WIDTH * render.HEIGHT // 8)
        # One row of the file of a splash screen's picture at a time, as
        # the whole picture would be another block of 37888 bytes.
        self.row = bytearray(render.WIDTH)
        # The frame the dungeon is drawn into, in the layout render draws.
        self.frame = bytearray(render.WIDTH * render.HEIGHT // 8)
        self.landscape = framebuf.FrameBuffer(
            self.frame, render.WIDTH, render.HEIGHT, framebuf.MONO_HLSB
        )

    def show_frame(self, state):
        """Draw the state of the game and refresh the display with it.

        The refresh returns once the display has finished, so the picture
        is complete when the power is cut later.
        """
        render.draw(self.landscape, state)
        rotate(self.frame, self.bits, FLIPS[0], FLIPS[1])
        self.driver.update(fb=self.bits)

    def show_splash(self, screen, depth, best):
        """Show a splash screen: its picture from the file src/<screen>.gs8 and its text.

        The display driver builds the greys out of several refreshes, so
        this takes a few seconds.
        """
        # The driver needs a second one-bit image of the display's size
        # to build the greys. It is given the dungeon frame, which is
        # that size and idle here: a splash screen draws nothing into
        # it, and the next dungeon frame overwrites all of it.
        # render.splash only darkens the pixels of the letters, so the
        # frame has to be made white first: it holds whatever the dungeon
        # frames left in the buffer.
        self.landscape_grey.fill(255)
        render.splash(self.landscape_grey, screen, depth, best)
        width = render.SPLASH_COLUMN_WIDTH
        for index in range(len(self.text)):
            self.text[index] = 0
        for y in range(render.HEIGHT):
            start = y * render.WIDTH + render.SPLASH_COLUMN_X
            for x in range(width):
                if self.portrait[start + x] == render.SPLASH_BLACK:
                    index = y * width + x
                    self.text[index >> 3] |= 1 << (7 - (index & 7))
        with open(screen + ".gs8", "rb") as file:
            # The four bytes before the pixels are the width and the height.
            file.seek(4)
            for y in range(render.HEIGHT):
                file.readinto(self.row)
                rotate_row(self.row, self.text, self.portrait, y, FLIPS[0], FLIPS[1])
        self.driver.update_greyscale(self.portrait, GREYS, self.frame)


class Buttons:
    """The five buttons of the badge, read by polling."""

    def __init__(self):
        self.pins = [Pin(number, Pin.IN, Pin.PULL_DOWN) for number, action in BUTTONS]
        # The buttons read as pressed at the previous poll, the reading
        # of the last poll, and how many polls the reading has lasted.
        self.pressed = 0
        self.reading = 0
        self.steady = 0

    def read(self):
        """Return the buttons whose pin reads high, as one bit each, in the order of BUTTONS."""
        reading = 0
        for number, pin in enumerate(self.pins):
            if pin.value():
                reading |= 1 << number
        return reading

    def poll(self):
        """Read the buttons once and return the reading, or None until it has lasted DEBOUNCE_POLLS polls.

        A reading counts only once it has lasted that long, so the bounce
        of the contacts is never taken for a press or for a release.
        """
        reading = self.read()
        if reading == self.reading:
            self.steady += 1
        else:
            self.reading = reading
            self.steady = 0
        return reading if self.steady >= DEBOUNCE_POLLS else None

    def action(self):
        """Return the action of the button pressed since the last call, or None.

        A button that is held down gives one action and none more until
        it is let go: one press is one turn, unless the front end asks
        held for the button it keeps down, see there. Two buttons pressed
        within the same few polls give the action of the one that comes
        first in BUTTONS only.
        """
        reading = self.poll()
        if reading is None:
            return None
        pressed = reading & ~self.pressed
        self.pressed = reading
        for number, (_, action) in enumerate(BUTTONS):
            if pressed & (1 << number):
                return action
        return None

    def held(self, action):
        """Tell whether the button of an action is still held down, after one more poll.

        No button is read during the refresh of the display, so this poll
        is what shows that the button was not let go meanwhile: a reading
        that has just changed is not steady, and does not count.
        """
        for number, (_, button_action) in enumerate(BUTTONS):
            if button_action == action:
                reading = self.poll()
                return reading is not None and reading & (1 << number) != 0


def write(name, text):
    """Write text to the file in two steps: the temporary file first, then a rename over the real file.

    The rename is the only step that changes the real file, and it cannot
    be left half done, so a power cut while writing costs nothing older
    than the temporary file.
    """
    temporary = name + TEMPORARY_ENDING
    with open(temporary, "w") as file:
        file.write(text)
    os.rename(temporary, name)


def save(state):
    """Write the run, when it is one in progress, to its file."""
    if state is not None and state.status == game.PLAYING:
        write(SAVE_NAME, state.save())


def forget_run():
    """Remove the file of the run, which ends the run for the board.

    The next start of the board then shows the title screen instead of
    a run that has ended.
    """
    if SAVE_NAME in os.listdir():
        os.remove(SAVE_NAME)


def save_best(best):
    write(BEST_NAME, "%d\n" % best)


def load():
    """Return the best depth and the run to carry on, which is None without a saved run."""
    best = 0
    if BEST_NAME in os.listdir():
        with open(BEST_NAME) as file:
            best = int(file.readline())
    if SAVE_NAME not in os.listdir():
        return best, None
    with open(SAVE_NAME) as file:
        text = file.read()
    return best, game.Game.load(text) if text else None


class Badge:
    """The badge running the game: its display, buttons and power, the run being played and the best depth.

    It is made once at the start of the board, so that the buffers of the
    display live as long as the board has power.
    """

    def __init__(self, portrait):
        # Driven high first of all, or the board turns off on battery
        # before it has shown anything.
        self.power = Pin(ENABLE_3V3, Pin.OUT)
        self.power.on()
        self.display = Display(portrait)
        self.buttons = Buttons()
        self.best, self.state = load()

    def wait(self, held=None):
        """Wait for a button press and return its action.

        held is the action of the move just played, when the next action
        is a move of the run: if that button is still held down, its
        action is returned at once, so a button held down walks one step
        per refresh of the display. Nothing else repeats, as a turn that
        is waited for should be waited for once, and a splash screen
        takes a press of its own: see run.

        When no button is pressed for IDLE_MS, the run is saved, if there
        is one, and ENABLE_3V3 is driven low. On battery the board turns
        off there and then, with the run saved and the last picture on
        the display, which the refreshes of the display driver have
        finished. On USB power the board stays on: this then waits for a
        press and drives the pin high again before it goes on, as a USB
        cable pulled out later would otherwise cut the power in the
        middle of a run. The press that ends the wait does nothing but
        that, and the run is not saved again while waiting, since it has
        not changed.
        """
        if held is not None and self.buttons.held(held):
            return held
        idle_since = time.ticks_ms()
        while True:
            action = self.buttons.action()
            if action is not None:
                return action
            if time.ticks_diff(time.ticks_ms(), idle_since) >= IDLE_MS:
                save(self.state)
                self.power.off()
                while self.buttons.action() is None:
                    time.sleep_ms(POLL_MS)
                self.power.on()
                idle_since = time.ticks_ms()
            time.sleep_ms(POLL_MS)

    def run(self):
        """Play runs for as long as the board has power.

        A saved run is carried on, and without one the title screen is
        shown and a button press starts a new run. A run that ends shows
        the death or the victory screen, and a press on it leads back to
        the title screen.
        """
        while True:
            if self.state is None:
                self.display.show_splash("title", 1, self.best)
                self.wait()
                # A new seed every time: with a fixed one, every new run
                # would be the same dungeon.
                self.state = game.Game(random.getrandbits(30))
            # The button of the last move, for wait to repeat while it is
            # held down. A new run takes a press of its own first: the
            # press on the title screen may still be held down.
            held = None
            while self.state.status == game.PLAYING:
                self.display.show_frame(self.state)
                depth = self.state.depth
                action = self.wait(held)
                self.state.step(action)
                held = action if action != game.ACTION else None
                if self.state.depth != depth:
                    # The run is saved when the player reaches a new level, as
                    # well as when the badge is left alone: a reset or a pulled
                    # USB cable loses no more than one level, and the flash is
                    # written only a few times in a run.
                    save(self.state)
            if self.state.status != game.PLAYING:
                self.best = max(self.best, self.state.deepest)
                save_best(self.best)
                forget_run()
                screen = "victory" if self.state.status == game.WON else "death"
                self.display.show_splash(screen, self.state.deepest, self.best)
                self.wait()
                self.state = None


def main(portrait):
    """Start the game on the board, drawing into portrait.

    portrait is the greyscale buffer of the display, made by the caller
    before this module was imported: it is the largest block the board
    ever asks for, and the heap is too broken up after the compiling of
    the modules to hold it.
    """
    Badge(portrait).run()
