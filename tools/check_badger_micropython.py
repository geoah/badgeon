#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.14"
# dependencies = []
# ///
"""Check the board's front end inside a real MicroPython interpreter, on fake hardware.

src/badger.py needs the badge: its pins, its display and its power cut,
so tools/badger_board.py stands in for them in a unix build of MicroPython
and plays the front end there. This script runs it, once per scenario,
and checks what comes out against frames drawn here on the desktop:

- The dungeon frames and the splash screens, turned for the portrait
  display in every flip, are the ones a reader of the landscape frames
  would draw. The dungeon frames come from the level of
  tools/render_frames.py, which is the same on every interpreter, and
  the splash screens from the files of their pictures and the text
  that render draws into them, as tools/play.py shows them.
- The screens run in the right order, from the title through the dungeon
  to the death screen and back; a run is saved when the badge is left
  alone and carried on at the next start, on the battery and on USB
  power, and the best depth is kept.

The front end is also started once in a heap of the board's size, with
nothing but a few lines of code around it, as on the board. The scripts
that check it are too large to fit in that heap next to the front end,
so they run in a larger one; the start in the small heap is what shows
that the front end fits in the heap of the board, and it reports the
fewest bytes that were free then.

    uv run tools/check_badger_micropython.py [path to the unix micropython]

The interpreter defaults to micropython on the path. A unix build runs
programs, where mpy-cross only compiles; the README says how to build it.
"""

import ast
import pathlib
import shutil
import subprocess
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "tools"))

import framebuf
import game
import render
import render_frames

# The unix build shrinks its heap to the size of the board's with these
# two arguments, which say 180 KB in its own notation. The scripts that
# check the front end need more room for their own code, so they run in
# a heap of CHECK_HEAP_SIZE instead.
BOARD_HEAP_OPTIONS = ("-X", "heapsize=180k")
CHECK_HEAP_SIZE = "400k"

# The least number of bytes that has to stay free in the heap of the
# board's size while the front end runs. A run needs room to be loaded
# and saved, on top of the buffers made when the board starts, which
# include the scratch frame the greys of a splash screen are built in.
LEAST_FREE_HEAP = 8192

# The flips the board turns its pictures with. src/badger.py imports
# MicroPython-only modules, so it cannot be imported here; reading the
# value from its source keeps the two from drifting apart.
BOARD_FLIPS = next(
    ast.literal_eval(node.value)
    for node in ast.parse((ROOT / "src" / "badger.py").read_text()).body
    if isinstance(node, ast.Assign) and getattr(node.targets[0], "id", None) == "FLIPS"
)

# The splashes shown in the scenarios of the starts, as (screen, depth,
# best), in the order of the scenarios. They are shown with BOARD_FLIPS.
SCENARIO_SPLASHES = {
    "title": (("title", 1, 0),),
    "resume": (),
    "usb": (),
    "stairs": (),
    "death": (("death", 1, 1), ("title", 1, 1)),
}
SCENARIOS = ("title", "resume", "usb", "stairs", "death")

# The starts of the board in a heap of the board's size, run from the
# command line: the hardware stand-ins, a clock with the presses given,
# and either main() of the front end or main.py, the file the board runs.
# The power cut is the end of each: the fewest bytes free are printed
# then, and whether the power pin was driven high before the front end
# was imported. The presses are (start, end, pin of the button) in
# milliseconds.
BOOT = """
import gc
import sys
class Pin:
    OUT, IN, PULL_DOWN = 1, 0, 2
    def __init__(self, number, mode=-1, pull=-1, value=None):
        global latch_first
        self.number, self.mode = number, mode
        # Whether the power pin was made an output with the value high
        # while the front end was not imported yet.
        if number == 10 and mode == Pin.OUT and value == 1 and "badger" not in sys.modules:
            latch_first = 1
    def value(self):
        return 1 if self.number == 26 else is_pressed(self.number)
    def on(self):
        pass
    def off(self):
        if self.number == 10:
            raise PowerCut
class SPI:
    def __init__(self, *arguments, **keywords):
        pass
    def write(self, data):
        return len(data)
class Machine:
    Pin, SPI = Pin, SPI
sys.modules["machine"] = Machine
sys.path.insert(0, %(source)s)
class PowerCut(Exception):
    pass
presses = %(presses)s
def is_pressed(pin):
    for start, end, number in presses:
        if number == pin and start <= clock.now < end:
            return 1
    return 0
class Clock:
    now = 0
    def ticks_ms(self):
        return self.now
    def ticks_diff(self, later, earlier):
        return later - earlier
    def sleep_ms(self, milliseconds):
        global least
        self.now += milliseconds
        if self.now %% 2560 == 0:
            gc.collect()
            least = min(least, gc.mem_free())
# The clock stands in for the time module, as src/main.py imports the
# front end itself, with no chance to give it the clock afterwards.
clock = Clock()
sys.modules["time"] = clock
least = gc.mem_free()
latch_first = 0
try:
    %(start)s
except PowerCut:
    print(least, latch_first)
"""

# The starts of the board in the small heap, by name: the presses and
# what runs the front end. One press on A starts a run from the title
# screen, which is then saved when the badge is left alone. For the
# death start, write_dying_save puts a run one blow from death on the
# board first: the press on C waits, which ends the run, and the press
# on B goes on from the death screen to the title screen. A death screen
# and a new run on the board, with the save of a game, are the most the
# heap has to hold. The start through main file runs src/main.py itself,
# the file the board runs, which has to drive the power pin high before
# it imports the front end.
START = "portrait = bytearray(128 * 296); import badger; badger.main(portrait)"
BOOTS = {
    # The starts through main() make the greyscale buffer of the display
    # first, as main.py does, before the front end is imported.
    "run": {"presses": "((100, 140, 12),)", "start": START},
    "death": {"presses": "((100, 140, 13), (3000, 3040, 14))", "start": START},
    "main file": {"presses": "((100, 140, 12),)", "start": "import main"},
}


def checksum(data: bytes) -> int:
    """Return a 32-bit hash of the bytes, which depends on their order."""
    total = 5381
    for byte in data:
        total = (total * 33 + byte) & 0xFFFFFFFF
    return total


def turned(x: int, y: int, flip_x: bool, flip_y: bool) -> tuple[int, int]:
    """Return the column and the row of the portrait display where the landscape pixel (x, y) stands."""
    column = 127 - y if flip_y else y
    row = 295 - x if flip_x else x
    return column, row


def expected_splash(
    screen: str, depth: int, best: int, flip_x: bool = False, flip_y: bool = False
) -> bytes:
    """Return the pixels of a splash screen as the display takes them, drawn here from its file and its text."""
    # The four bytes before the pixels are the width and the height.
    pixels = bytearray((ROOT / "src" / f"{screen}.gs8").read_bytes()[4:])
    landscape = framebuf.FrameBuffer(pixels, render.WIDTH, render.HEIGHT, framebuf.GS8)
    render.splash(landscape, screen, depth, best)
    portrait = bytearray(128 * 296)
    for y in range(render.HEIGHT):
        for x in range(render.WIDTH):
            column, row = turned(x, y, flip_x, flip_y)
            portrait[row * 128 + column] = landscape.pixel(x, y)
    return bytes(portrait)


def expected_frame(state: game.Game, flip_x: bool = False, flip_y: bool = False) -> bytes:
    """Return the pixels of a dungeon frame as the display takes them, drawn here with the stand-in for framebuf.

    The portrait frame is written through framebuf as well, so that
    nothing here knows how it lays out its bits: a pixel of the
    landscape frame has to stand at the column of its row and the row
    of its column.
    """
    landscape = framebuf.FrameBuffer(
        bytearray(render.WIDTH * render.HEIGHT // 8), render.WIDTH, render.HEIGHT, framebuf.MONO_HLSB
    )
    render.draw(landscape, state)
    portrait = bytearray(128 * 296 // 8)
    target = framebuf.FrameBuffer(portrait, 128, 296, framebuf.MONO_HLSB)
    for y in range(render.HEIGHT):
        for x in range(render.WIDTH):
            column, row = turned(x, y, flip_x, flip_y)
            target.pixel(column, row, landscape.pixel(x, y))
    return bytes(portrait)


def expected_frames() -> dict[str, bytes]:
    """Return every frame the frames scenario shows, by its name as that scenario prints it."""
    frames = {}
    for flip_x, flip_y in ((False, False), (True, False), (False, True), (True, True)):
        for screen, depth, best in (("title", 1, 0), ("death", 1, 1), ("victory", 8, 8)):
            name = f"splash {screen} {depth} {best} {int(flip_x)} {int(flip_y)}"
            frames[name] = expected_splash(screen, depth, best, flip_x, flip_y)

    state = render_frames.fixed_game()
    for flip_x, flip_y in ((False, False), (True, False), (False, True), (True, True)):
        name = f"frame start {int(flip_x)} {int(flip_y)}"
        frames[name] = expected_frame(state, flip_x, flip_y)
    # The first seventy actions bring the player into a fight, and the
    # rest of the walk takes it around the level.
    for name, actions in (("walk", render_frames.WALK[:70]), ("end", render_frames.WALK[70:])):
        for action in actions:
            state.step(action)
        frames[f"frame {name} 0 0"] = expected_frame(state)
    return frames


def run_board(interpreter: str, scenario: str, directory: pathlib.Path) -> str:
    """Run one scenario of the board in the unix build, from the repository root, and return what it printed."""
    completed = subprocess.run(
        [
            interpreter,
            "-X",
            f"heapsize={CHECK_HEAP_SIZE}",
            "tools/badger_board.py",
            scenario,
            str(directory),
        ],
        capture_output=True,
        text=True,
        check=False,
        cwd=ROOT,
    )
    # Unlike an exception in Python, a failure in MicroPython leaves
    # nothing that subprocess would raise for, so its message is passed on.
    if completed.returncode != 0:
        raise SystemExit(f"MicroPython failed in the {scenario} scenario:\n{completed.stderr.strip()}")
    return completed.stdout


def write_dying_save(directory: pathlib.Path) -> None:
    """Put a run one blow from death on the board, in the file of the run."""
    # The level of render_frames is the same on every interpreter, so
    # the board loads the very run that is written here.
    dying = render_frames.fixed_game()
    dying.hp = 1
    monster = dying.monsters[0]
    monster[2], monster[3] = dying.player[0] + 1, dying.player[1]
    (directory / "save.json").write_text(dying.save())


def check_boot(interpreter: str, directory: pathlib.Path) -> int:
    """Start the board once per entry of BOOTS in a heap of the board's size.

    Returns the fewest bytes that stayed free in any of the starts.
    """
    least = 2**30
    for name, boot in BOOTS.items():
        if name == "death":
            write_dying_save(directory)
        code = BOOT % {"source": repr(str(ROOT / "src")), **boot}
        completed = subprocess.run(
            [interpreter, *BOARD_HEAP_OPTIONS, "-c", code],
            capture_output=True,
            text=True,
            check=False,
            cwd=directory,
        )
        # Unlike an exception in Python, a failure in MicroPython may
        # leave nothing that subprocess would raise for, so its output
        # is passed on.
        numbers = completed.stdout.split()
        if completed.returncode != 0 or len(numbers) != 2:
            raise SystemExit(
                f"the {name} start of the board failed in a heap of the board's size:\n"
                + completed.stderr.strip()
                + completed.stdout.strip()
            )
        free, latch = int(numbers[0]), int(numbers[1])
        if free < LEAST_FREE_HEAP:
            raise SystemExit(
                f"only {free} bytes stayed free in the {name} start of the board, "
                "in the heap of the board's size"
            )
        if name == "main file" and latch != 1:
            raise SystemExit("src/main.py does not drive the power pin high before importing the front end")
        least = min(least, free)
    return least


def check_frames(output: str) -> None:
    """Check the frames the frames scenario printed against the ones drawn here."""
    shown = {}
    for line in output.splitlines():
        name, _, hexadecimal = line.partition("\t")
        if name != "heap":
            shown[name] = bytes.fromhex(hexadecimal)
    expected = expected_frames()
    if set(shown) != set(expected):
        raise SystemExit(
            f"MicroPython showed {len(shown)} frames and this script expects {len(expected)}"
        )
    for name, data in expected.items():
        if shown[name] == data:
            continue
        other = shown[name]
        index = next(number for number in range(len(data)) if data[number] != other[number])
        if len(data) == 128 * 296 // 8:
            column = index // 16
            row = (index % 16) * 8
        else:
            column = index % 128
            row = index // 128
        raise SystemExit(f"{name}: first difference at column {column}, row {row}")
    print(f"{len(expected)} frames and splash screens identical in MicroPython and on the desktop")


def check_start(scenario: str, output: str) -> None:
    """Check what a start of the board printed: the splash screens shown, and that it ended with the power cut."""
    lines = output.splitlines()
    if "start %s checked" % scenario not in lines:
        raise SystemExit(f"the {scenario} start did not end in its check:\n{output}")
    splashes = [int(line.split()[2]) for line in lines if line.startswith("splash ")]
    expected = [
        checksum(expected_splash(*screen, *BOARD_FLIPS)) for screen in SCENARIO_SPLASHES[scenario]
    ]
    if splashes != expected:
        raise SystemExit(
            f"the {scenario} start shows the splash screens {splashes}, not {expected}"
        )
    if lines[0] != "on 0":
        raise SystemExit(f"the power pin is not driven high first of all in the {scenario} start")
    heap = next(line for line in lines if line.startswith("heap\t")).split("\t")
    print(
        f"the {scenario} start checked: splash screens shown {len(splashes)}, "
        f"{heap[1]} bytes free before it and {heap[3]} after, never under {heap[2]} during it"
    )


def main() -> None:
    interpreter = sys.argv[1] if len(sys.argv) > 1 else "micropython"

    # The start in the small heap and the scenarios keep a save of the game
    # each in a directory of their own, with the files the board has in its
    # root: the scenarios carry the same run from one to the next, and the
    # first of them needs a board without a save.
    directory = pathlib.Path(tempfile.mkdtemp(prefix="badgeon-check-"))
    boot_directory = pathlib.Path(tempfile.mkdtemp(prefix="badgeon-boot-"))
    try:
        for files in (directory, boot_directory):
            for screen in render.SPLASH_SCREENS:
                shutil.copy(ROOT / "src" / f"{screen}.gs8", files / f"{screen}.gs8")

        least = check_boot(interpreter, boot_directory)
        print(
            "the board starts in a heap of the board's size, with a run, with a death and "
            f"through main.py, never below {least} bytes free"
        )

        check_frames(run_board(interpreter, "frames", directory))
        for scenario in SCENARIOS:
            check_start(scenario, run_board(interpreter, scenario, directory))
        print("the screens run from the title through the stairs to the death screen and back, on the battery and on USB power")
    finally:
        shutil.rmtree(directory)
        shutil.rmtree(boot_directory)


main()
