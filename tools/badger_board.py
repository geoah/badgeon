"""Run the board's front end inside a MicroPython interpreter, on fake hardware.

tools/check_badger_micropython.py runs this script there once per scenario
and checks what comes out. src/badger.py needs the badge: its pins, its
display and its power cut. This script gives it stand-ins for those: pins
whose readings come from a script of presses, a clock that only moves
when the front end sleeps, the real display driver on a fake SPI bus,
and a power cut that leaves the front end the way a loss of power would,
by an exception, so that the next start of the board is a fresh call.

The scenarios, given as the first argument, are:

- frames: the dungeon frames and the splash screens turned for the
  display, in every flip, printed in hexadecimal.
- title, resume, usb and death: one start of the badge each, with the
  presses of a player and a check of the run saved. They share a
  directory, the second argument, that holds the files the board has in
  its root and the save of the game.

The heap is shrunk to the size of the board's by the caller, so that
this shows whether the front end fits in it at every start.
"""

import gc
import os
import sys

sys.path.insert(0, "src")
sys.path.insert(0, "tools")

# The names of the buttons with the pins they are on, as the badge has
# them, and what each is expected to do in the game. The front end is
# not asked for either: if its table differed, the run it plays would
# differ from the one expected here.
BUTTON_PINS = {"A": 12, "B": 13, "C": 14, "UP": 15, "DOWN": 11}
POWER_PIN = 10
BUSY_PIN = 26
# The seed the front end is given for a new run, so that the run that
# starts is known and can be played again here.
SEED = 20241208
# How long the refresh of a dungeon frame takes, as long as one at the
# speed of the front end drives the panel, see SPEED in src/badger.py.
REFRESH_MS = 320


class PowerCut(Exception):
    """Raised where the badge would have lost its power, which ends the run of the front end."""


class Clock:
    """The clock of the front end: it stands still until the front end sleeps, when it moves on."""

    def __init__(self):
        self.now = 0
        # The presses to come, as (start, end, name of the button).
        self.presses = []
        # The time at which the battery takes over from USB power, or None.
        self.battery_again_at = None
        # The time at which the save of the game is read, to see what it
        # holds then, and the depth it holds, or None.
        self.look_at_save = None
        self.depth_saved = None

    def look_in_save(self):
        with open("save.json") as file:
            text = file.read()
        self.depth_saved = int(text.split('"depth": ')[1].split(",")[0])

    def press(self, at, name, duration=40):
        self.presses.append((at, at + duration, name))

    def is_pressed(self, pin):
        for start, end, name in self.presses:
            if BUTTON_PINS[name] == pin and start <= self.now < end:
                return True
        return False

    def ticks_ms(self):
        return self.now

    def ticks_diff(self, later, earlier):
        return later - earlier

    def sleep_ms(self, milliseconds):
        self.pass_time(milliseconds)

    def pass_time(self, milliseconds):
        """Let milliseconds pass, as the front end sleeping or the display refreshing does."""
        global on_battery
        self.now += milliseconds
        if self.look_at_save is not None and self.now >= self.look_at_save:
            self.look_at_save = None
            self.look_in_save()
        if self.battery_again_at is not None and self.now >= self.battery_again_at:
            on_battery = True
            self.battery_again_at = None


clock = Clock()

# Whether the board runs on its battery, which loses its power when the
# power pin is driven low. On USB power the pin changes nothing and the
# front end carries on.
on_battery = True
# Everything the hardware did, in order: the power pin driven high or low,
# the dungeon frames shown and the splash screens shown with a hash of
# their pixels.
log = []
# What the display driver sent over its bus, one entry per write: the
# byte of a write of one byte, which is a command or the data of a
# command that takes one byte, or -1 for more bytes than that.
sent = []
# The command that sets up the panel, and what it has to be sent with:
# the resolution of 128 by 296, the waveforms from the registers, black
# and white, the booster on, the panel scanned from the top and shifted
# right, which is how the Pimoroni library scans it, and no soft reset,
# which is a bit of its own. Any other setting would turn or mirror the
# picture.
PANEL_COMMAND = 0x00
PANEL_SETTINGS = 0b10000000 | 0b00100000 | 0b00010000 | 0b00000010 | 0b00000100 | 0b00000001
# Every other command the display driver sends. A command is a write of
# one byte, and the command that sets up the panel is sent either with
# its setting as the next write of one byte, or with nothing at all, as
# the driver skips data of zero; in that case the next write is the next
# command, which is never the setting itself.
COMMANDS = (
    0x01, 0x02, 0x03, 0x04, 0x05, 0x06, 0x07, 0x10, 0x11, 0x12, 0x13,
    0x20, 0x21, 0x22, 0x23, 0x24, 0x30, 0x40, 0x41, 0x42, 0x43, 0x50, 0x60,
    0x61, 0x70, 0x71, 0x80, 0x81, 0x82, 0x90, 0x91, 0x92, 0xA0, 0xA1, 0xA2,
    0xE0, 0xE3, 0xE5,
)


def check_panel_settings():
    """Fail unless the panel was set up as the rotation of the frames is made for, every time the driver set it up."""
    settings = [
        sent[number + 1]
        for number in range(len(sent) - 1)
        if sent[number] == PANEL_COMMAND
    ]
    expect(PANEL_SETTINGS in settings, "the panel is never set up with 0x%02x" % PANEL_SETTINGS)
    for setting in settings:
        expect(
            setting == PANEL_SETTINGS or setting in COMMANDS,
            "the panel is set up with 0x%02x, not 0x%02x" % (setting, PANEL_SETTINGS),
        )


# The fewest bytes free in the heap, garbage collected, seen while the
# front end ran.
least_free = 2**30


def free_heap():
    """Note the fewest bytes free in the heap once the garbage of the moment is collected."""
    global least_free
    gc.collect()
    least_free = min(least_free, gc.mem_free())


class Pin:
    """A stand-in for machine.Pin: the buttons read what the script of presses says, the display is never busy and the power pin is logged."""

    OUT = 1
    IN = 0
    PULL_DOWN = 2

    def __init__(self, number, mode=-1, pull=-1, value=None):
        self.number = number
        self.mode = mode
        if value is not None and (mode != Pin.OUT or number != POWER_PIN):
            raise SystemExit("pin %d is given a value, which only the power pin is" % number)

    def value(self):
        free_heap()
        # The display says it is busy while its pin reads low.
        if self.number == BUSY_PIN:
            return 1
        if self.mode != Pin.IN:
            raise SystemExit("pin %d is read but is not an input" % self.number)
        return 1 if clock.is_pressed(self.number) else 0

    def on(self):
        self.log("on")

    def off(self):
        self.log("off")

    def log(self, what):
        global on_battery
        if self.number == POWER_PIN:
            log.append("%s %d" % (what, clock.now))
            if what == "off" and on_battery:
                raise PowerCut()
        elif self.number not in (17, 20, 21):
            # The pins the display driver drives are the ones of the display.
            raise SystemExit(
                "pin %d is driven %s, which the badge does not expect" % (self.number, what)
            )


class SPI:
    """A stand-in for machine.SPI that keeps what the display driver sends."""

    def __init__(self, identifier, baudrate, phase, polarity, sck, mosi, miso):
        pass

    def write(self, data):
        sent.append(data[0] if len(data) == 1 else -1)
        return len(data)


class Machine:
    """The stand-in for the machine module."""

    Pin = Pin
    SPI = SPI


class Random:
    """A stand-in for the random module that always gives the same seed."""

    def getrandbits(self, bits):
        return SEED


sys.modules["machine"] = Machine

import badger  # noqa: E402
import framebuf  # noqa: E402
import game  # noqa: E402
import render  # noqa: E402
import render_frames  # noqa: E402
import uc8151  # noqa: E402

# The methods of the display driver are wrapped, so that a frame of the
# wrong size is caught and the times it is shown are known.
DRIVER_UPDATE = uc8151.UC8151.update
DRIVER_UPDATE_GREYSCALE = uc8151.UC8151.update_greyscale


def display_update(self, blocking=True, fb=None):
    """Note a dungeon frame: it has to be one bit per pixel of the display, and it takes the time the panel needs for a refresh."""
    if fb is not None:
        if len(fb) != 128 * 296 // 8:
            raise SystemExit("the dungeon frame given to the driver is %d bytes" % len(fb))
        log.append("frame %d" % clock.now)
        # No button is read during the refresh of the display, and the
        # front end asks whether the last button is still held only once
        # it has ended, so the time it takes is what gives a held button
        # its walking speed.
        clock.pass_time(REFRESH_MS)
    return DRIVER_UPDATE(self, blocking, fb)


def display_update_greyscale(self, buffer, greyscale, scratch=None):
    """Note a splash screen: it has to be one byte per pixel of the display, on a scratch buffer the front end made at its start."""
    if len(buffer) != 128 * 296:
        raise SystemExit("the greyscale frame given to the driver is %d bytes" % len(buffer))
    if scratch is None or len(scratch) != 128 * 296 // 8:
        raise SystemExit("the front end gives the driver no scratch buffer for the greys")
    log.append("splash %d %d" % (greyscale, checksum(buffer)))
    return DRIVER_UPDATE_GREYSCALE(self, buffer, greyscale, scratch)


uc8151.UC8151.update = display_update
uc8151.UC8151.update_greyscale = display_update_greyscale
badger.time = clock
badger.random = Random()


def checksum(data):
    """Return a 32-bit hash of the bytes, which depends on their order."""
    total = 5381
    for byte in data:
        total = (total * 33 + byte) & 0xFFFFFFFF
    return total


def print_bytes(name, data):
    """Print a frame in hexadecimal on one line, after its name, in pieces that fit in the heap."""
    print("%s\t" % name, end="")
    for start in range(0, len(data), 4096):
        print(data[start : start + 4096].hex(), end="")
    print()


def check_frames():
    """Show every splash screen and turn dungeon frames, in every flip, and print them."""
    display = badger.Display(bytearray(128 * 296))
    saved_flips = badger.FLIPS
    for flip_x, flip_y in ((False, False), (True, False), (False, True), (True, True)):
        badger.FLIPS = (flip_x, flip_y)
        for screen, depth, best in (("title", 1, 0), ("death", 1, 1), ("victory", 8, 8)):
            display.show_splash(screen, depth, best)
            print_bytes("splash %s %d %d %d %d" % (screen, depth, best, flip_x, flip_y), display.portrait)
    badger.FLIPS = saved_flips
    gc.collect()

    # The level of render_frames is the same on every interpreter, so
    # the frames of its game can be compared with the ones drawn on the
    # desktop, unlike the frames of a generated level.
    state = render_frames.fixed_game()
    portrait = bytearray(128 * 296 // 8)
    for name, flip_x, flip_y in (
        ("start", False, False),
        ("start", True, False),
        ("start", False, True),
        ("start", True, True),
    ):
        render.draw(display.landscape, state)
        badger.rotate(display.frame, portrait, flip_x, flip_y)
        print_bytes("frame %s %d %d" % (name, flip_x, flip_y), portrait)
    # A walk across the level, to turn frames with the view at other
    # places, and a fight.
    for name, actions in (("walk", render_frames.WALK[:70]), ("end", render_frames.WALK[70:])):
        for action in actions:
            state.step(action)
        render.draw(display.landscape, state)
        badger.rotate(display.frame, portrait, False, False)
        print_bytes("frame %s 0 0" % name, portrait)
    check_panel_settings()
    del display
    gc.collect()
    print("heap\t%d" % least_free)


def start_board(on_usb_power):
    """Start the board, on USB power or on the battery: run the front end until the battery would cut its power."""
    global on_battery, least_free
    del log[:]
    del sent[:]
    on_battery = not on_usb_power
    least_free = 2**30
    gc.collect()
    free_before = gc.mem_free()
    try:
        badger.main(bytearray(128 * 296))
    except PowerCut:
        pass
    gc.collect()
    if log[0] != "on 0":
        raise SystemExit("the power pin is not driven high first of all: %s" % log[0])
    check_panel_settings()
    for entry in log:
        print(entry)
    print("heap\t%d\t%d\t%d" % (free_before, least_free, gc.mem_free()))


def write_files(run):
    """Put a run on the board, in its file, with a best depth of 0 in the file of its own."""
    with open("save.json", "w") as file:
        file.write(run)
    with open("best.txt", "w") as file:
        file.write("0\n")


def expect(condition, what):
    if not condition:
        raise SystemExit(what)


def count(kind):
    return len([entry for entry in log if entry.startswith(kind)])


def saved_run():
    """Return the best depth and the run in the save of the game, or None for a run it does not hold."""
    best = 0
    if "best.txt" in os.listdir():
        with open("best.txt") as file:
            best = int(file.readline())
    if "save.json" not in os.listdir():
        return best, None
    with open("save.json") as file:
        text = file.read()
    return best, game.Game.load(text) if text else None


# What each button is expected to do in the game, by its name.
BADGER_ACTIONS = {
    "A": game.LEFT,
    "B": game.RIGHT,
    "C": game.ACTION,
    "UP": game.UP,
    "DOWN": game.DOWN,
}

# What the player presses in each start of the board, and when in
# milliseconds. The badge is left alone after the presses, until it turns
# itself off. In the death start, the first press is the blow that ends
# the run, the next goes on from the death screen and the one after it
# starts a new run from the title screen.
PRESSES = {
    "title": ((100, "A"), (600, "UP"), (1200, "DOWN")),
    # In the resume start the first move is held down across four
    # refreshes, so it has to give four moves, one for each of them.
    "resume": ((400, "B", 1000), (2000, "C")),
    # On USB power, the first press only wakes the front end from waiting
    # after the idle time, and the second one is a move.
    "usb": ((badger.IDLE_MS + 10000, "UP"), (badger.IDLE_MS + 20000, "DOWN")),
    # The run saved stands on the stairs: the press on C goes down them.
    # It is held down across refreshes, which must not make C act again.
    "stairs": ((400, "C", 1000),),
    # In the death start the press that ends the run is held down until
    # long after the death screen is up, which still takes a press of
    # its own to leave.
    "death": ((100, "C", 2400), (3000, "B"), (6000, "DOWN")),
}

# What each start of the board comes to: the presses that are moves in
# the dungeon, the splash screens and the dungeon frames shown, the
# times the power pin is driven low, and the best depth at the end. The
# moves are named by their buttons, and the first press of the title
# start starts the run instead of moving.
OUTCOMES = {
    "title": (("UP", "DOWN"), 1, 3, 1, 0),
    "resume": (("B", "B", "B", "B", "C"), 0, 6, 1, 0),
    # On USB power the badge is left alone once, a press carries the run
    # on and a move is played, and the badge is left alone again.
    "usb": (("DOWN",), 0, 2, 2, 0),
    "stairs": (("C",), 0, 2, 1, 0),
    "death": ((), 2, 2, 1, 1),
}


def check_start(name, on_usb_power):
    """Play one start of the board and check what it did and saved."""
    # The run that is saved before the death start: one blow from death,
    # with a monster next to the player, so that waiting ends the run.
    if name == "death":
        dying = game.Game(SEED)
        dying.hp = 1
        monster = dying.monsters[0]
        monster[2] = dying.player[0] + 1
        monster[3] = dying.player[1]
        write_files(dying.save())
    # For the stairs start, the player is put on the stairs of a run of
    # the seed: the press on C goes down them.
    if name == "stairs":
        on_stairs = game.Game(SEED)
        on_stairs.player = list(on_stairs.level.exit_position)
        write_files(on_stairs.save())
    if name == "title":
        expect("save.json" not in os.listdir(), "there is a save before the first start")
    if name == "resume":
        # The temporary file of a save cut short while being written must
        # not stop the board from starting, and the next save has to replace
        # the temporary file of the run, checked below.
        with open("save.json.tmp", "w") as file:
            file.write("{\"player\": [1")
        with open("best.txt.tmp", "w") as file:
            file.write("9")

    moves, splashes, frames, cuts, best = OUTCOMES[name]
    for press in PRESSES[name]:
        clock.press(*press)
    if name == "stairs":
        # The save is read long before the idle time, when only a save made
        # at the stairs could hold the new level.
        clock.look_at_save = 1000
    if name == "usb":
        # The battery takes over while the front end waits after the
        # first idle time.
        clock.battery_again_at = badger.IDLE_MS + 20000
    before = saved_run()
    start_board(on_usb_power)

    shown = count("splash")
    expect(
        shown == splashes,
        "%d splash screens shown in the %s start, not %d" % (shown, name, splashes),
    )
    shown = count("frame")
    expect(
        shown == frames,
        "%d dungeon frames shown in the %s start, not %d" % (shown, name, frames),
    )
    offs = [int(entry.split()[1]) for entry in log if entry.startswith("off")]
    expect(
        len(offs) == cuts,
        "the power pin is driven low at %s in the %s start, not %d times" % (offs, name, cuts),
    )
    expect(
        offs[0] >= badger.IDLE_MS,
        "the power pin is driven low at %d milliseconds, before the idle time" % offs[0],
    )
    if name == "stairs":
        expect(clock.depth_saved == 2, "the save holds depth %s a second after the stairs, not 2" % clock.depth_saved)
    if name == "usb":
        expect(
            offs[1] >= badger.IDLE_MS + 10000 + badger.IDLE_MS,
            "the power pin is driven low the second time at %d milliseconds, "
            "before the run was carried on and left alone again" % offs[1],
        )
        # After a power cut that cuts nothing, the power pin has to be
        # driven high again before the run goes on, or a USB cable pulled
        # out later would cut the power in the middle of a run.
        ons = [entry for entry in log if entry.startswith("on")]
        expect(len(ons) == len(offs), "the power pin is driven high at %s and low at %s" % (ons, offs))
        expect(
            log.index(ons[-1]) < log.index([entry for entry in log if entry.startswith("frame")][-1]),
            "the power pin is driven high again only after the last frame",
        )
    expect(not [name for name in os.listdir() if name.endswith(badger.TEMPORARY_ENDING) and name.startswith("save")], "the temporary file of the save is left on the board")
    for entry in log:
        if entry.startswith("splash"):
            # The greys the splash screens are shown in.
            expect(entry.split()[1] == "8", "a splash screen is not shown in 8 greys: %s" % entry)

    # The run that was played, played again from what was saved before
    # the start, or from the same seed for a run that starts in this
    # start, has to be the one saved at the end.
    if name in ("title", "death"):
        run = game.Game(SEED)
    else:
        expect(before is not None and before[1] is not None, "the %s start finds no run saved" % name)
        run = before[1]
    for button in moves:
        run.step(BADGER_ACTIONS[button])
    saved = saved_run()
    expect(saved is not None and saved[1] is not None, "the save holds no run after the %s start" % name)
    expect(
        saved[1].save() == run.save(),
        "the run saved is not the one played:\n%s\n%s" % (saved[1].save(), run.save()),
    )
    expect(saved[0] == best, "the best depth saved is %d, not %d" % (saved[0], best))
    print("start %s checked" % name)


def main():
    global clock
    if len(sys.argv) < 3:
        raise SystemExit("give a scenario and a directory for the files of the board")
    scenario = sys.argv[1]
    if scenario != "frames" and scenario not in PRESSES:
        raise SystemExit("unknown scenario %s" % scenario)
    os.chdir(sys.argv[2])
    clock = Clock()
    badger.time = clock
    if scenario == "frames":
        check_frames()
    else:
        check_start(scenario, on_usb_power=(scenario == "usb"))


main()
