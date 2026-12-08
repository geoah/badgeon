#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.14"
# dependencies = []
# ///
"""Compare the desktop stand-in for framebuf with the real one, frame by frame.

CPython has no framebuf, so tools/framebuf.py imitates the few methods
that src/render.py uses for the desktop window. The window is only worth
having if it shows the badge's pixels exactly, so this script draws the
same frames twice, with the stand-in here and with MicroPython's own
framebuf in a unix build of MicroPython, and refuses the stand-in if any
byte differs. The frames come from tools/render_frames.py, which runs in
both interpreters.

    uv run tools/check_render_micropython.py [path to the unix micropython]

The interpreter defaults to micropython on the path. A unix build runs
programs, where mpy-cross only compiles; the README says how to build it.
The heap is shrunk to the size of the board's, which shows that a frame
and the text of a splash screen fit in it.
"""

import subprocess
import sys

import render_frames

from render import HEIGHT, WIDTH

# The unix build shrinks its heap to the size of the board's with these two
# arguments, which say 180 KB in its own notation.
HEAP_SIZE_OPTIONS = ("-X", "heapsize=180k")


def frames_in_micropython(interpreter: str) -> tuple[dict[str, bytes], int]:
    frames = {}
    completed = subprocess.run(
        [interpreter, *HEAP_SIZE_OPTIONS, "tools/render_frames.py"],
        capture_output=True,
        text=True,
        check=False,
    )
    # Unlike an exception in Python, a failure in MicroPython leaves
    # nothing that subprocess would raise for, so its message is passed on.
    if completed.returncode != 0:
        raise SystemExit("MicroPython failed:\n" + completed.stderr.strip())
    for line in completed.stdout.splitlines():
        name, _, hexadecimal = line.partition("\t")
        # The last line holds the least free heap seen, not a frame.
        if name == "heap":
            return frames, int(hexadecimal)
        frames[name] = bytes.fromhex(hexadecimal)
    raise SystemExit("MicroPython printed no free heap figure")


def main() -> None:
    interpreter = sys.argv[1] if len(sys.argv) > 1 else "micropython"

    desktop = {}
    for name, data in render_frames.frames():
        desktop[name] = bytes(data)
    board, least_free_heap = frames_in_micropython(interpreter)

    differing = [name for name in desktop if desktop[name] != board.get(name)]
    if len(board) != len(desktop):
        raise SystemExit(
            f"MicroPython drew {len(board)} frames and CPython {len(desktop)}"
        )
    for name in differing:
        data = desktop[name]
        other = board[name]
        index = next(
            number for number in range(len(data)) if data[number] != other[number]
        )
        if len(data) != WIDTH * HEIGHT // 8:
            index //= 8
        print(f"{name}: first difference at x {index % WIDTH}, y {index // WIDTH}")
    if differing:
        raise SystemExit(f"{len(differing)} of {len(desktop)} frames differ")

    print(
        f"{len(desktop)} frames identical in CPython and MicroPython, "
        f"heap never below {least_free_heap} bytes free"
    )


main()
