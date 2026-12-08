#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.14"
# dependencies = ["pygame-ce>=2.5"]
# ///
"""Show the game in a desktop window, with the pixels the badge shows.

The window draws with src/render.py into the same kind of framebuffer
the badge uses, through the stand-in in tools/framebuf.py, and scales the
frame up. The splash screens are shown from the same files as the badge
reads, with the text column drawn by render.py, so this is where the look
of the game is checked without a badge. It plays like the badge does:
arrows move, space or enter is the action, and a run goes from the title
through the dungeon to the death or victory screen and back to the title.

    uv run tools/play.py

A run in progress is saved after every turn and resumed at the next
start, as on the badge. The save and the best depth reached are kept in
a directory of their own under the desktop's data directory. Escape
quits, and N abandons the run for a new one.

Without opening a window, a frame can be written to a PNG file instead,
for looking at a frame where no window can be seen:

    uv run tools/play.py --screenshot title.png --screen title --best 4
    uv run tools/play.py --screenshot dungeon.png --seed 3 --turns 120
"""

import argparse
import os
import pathlib
import random
import sys

import pygame

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "tools"))

import bot
import framebuf

import game
import render

SCALE = 3
SAVE_NAME = "save.json"
BEST_NAME = "best.txt"
# What is added to the name of a file while it is being written.
TEMPORARY_ENDING = ".tmp"
GAME_NAME = "Badgeon"
TITLE = "title"
DEATH = "death"
VICTORY = "victory"
SCREENS = (TITLE, DEATH, VICTORY)

# A frame becomes a surface of one byte per pixel in the "P" layout of
# pygame, which draws each value in the greyscale palette below: 255 is
# white and 0 black, the same as in the files of the splash screens.
# One bit per pixel is turned into one byte per pixel first, by replacing
# every byte with the row of eight pixels it stands for.
PALETTE = [(value, value, value) for value in range(256)]
PIXEL_ROWS = tuple(
    bytes(255 if byte & (1 << bit) == 0 else 0 for bit in range(7, -1, -1))
    for byte in range(256)
)


def data_directory() -> pathlib.Path:
    """Return the directory of the save and the best score, made if it does not exist yet."""
    directory = (
        pathlib.Path(
            os.environ.get("XDG_DATA_HOME", pathlib.Path.home() / ".local" / "share")
        )
        / "badgeon"
    )
    directory.mkdir(parents=True, exist_ok=True)
    return directory


def read_best() -> int:
    path = data_directory() / BEST_NAME
    return int(path.read_text()) if path.exists() else 0


def write_text(path: pathlib.Path, text: str) -> None:
    """Write text to the file in two steps: the temporary file first, then a rename over the real file.

    The rename is the only step that changes the real file, and it cannot
    be left half done, so a crash or a power cut while writing leaves the
    old file instead of half of the new one.
    """
    temporary = path.with_name(path.name + TEMPORARY_ENDING)
    temporary.write_text(text)
    os.replace(temporary, path)


def write_best(depth: int) -> None:
    write_text(data_directory() / BEST_NAME, f"{depth}\n")


def read_save() -> game.Game | None:
    path = data_directory() / SAVE_NAME
    return game.Game.load(path.read_text()) if path.exists() else None


def write_save(state: game.Game) -> None:
    write_text(data_directory() / SAVE_NAME, state.save())


def forget_save() -> None:
    (data_directory() / SAVE_NAME).unlink(missing_ok=True)


def grey_surface(buffer: bytearray, one_byte_per_pixel: bool) -> pygame.Surface:
    """Return the frame in the buffer as a surface of the screen's size.

    one_byte_per_pixel says whether the buffer already holds one byte
    per pixel, as the greyscale frames of the splash screens do, or one
    bit per pixel.
    """
    data = (
        bytes(buffer)
        if one_byte_per_pixel
        else b"".join(PIXEL_ROWS[byte] for byte in buffer)
    )
    surface = pygame.image.frombuffer(data, (render.WIDTH, render.HEIGHT), "P")
    surface.set_palette(PALETTE)
    return surface


def dungeon_surface(state: game.Game) -> pygame.Surface:
    buffer = bytearray(render.WIDTH * render.HEIGHT // 8)
    fb = framebuf.FrameBuffer(buffer, render.WIDTH, render.HEIGHT, framebuf.MONO_HLSB)
    render.draw(fb, state)
    return grey_surface(buffer, one_byte_per_pixel=False)


def splash_surface(screen: str, depth: int, best: int) -> pygame.Surface:
    buffer = bytearray(render.WIDTH * render.HEIGHT)
    # The four bytes before the pixels of a gs8 file are its width and height.
    buffer[:] = (ROOT / "src" / f"{screen}.gs8").read_bytes()[4:]
    fb = framebuf.FrameBuffer(buffer, render.WIDTH, render.HEIGHT, framebuf.GS8)
    render.splash(fb, screen, depth, best)
    return grey_surface(buffer, one_byte_per_pixel=True)


def show(screen: pygame.Surface, frame: pygame.Surface) -> None:
    # The frame has a pixel format of its own, one byte per pixel, which
    # has to become the window's before it can be scaled into the window.
    pygame.transform.scale(frame.convert(), screen.get_size(), dest_surface=screen)
    pygame.display.flip()


def end_of_run(state: game.Game) -> None:
    write_best(max(read_best(), state.deepest))
    forget_save()


def key_action(key: int) -> int | None:
    """Return the action a key stands for, or None for a key that is none of them."""
    actions = {
        pygame.K_UP: game.UP,
        pygame.K_DOWN: game.DOWN,
        pygame.K_LEFT: game.LEFT,
        pygame.K_RIGHT: game.RIGHT,
        pygame.K_SPACE: game.ACTION,
        pygame.K_RETURN: game.ACTION,
    }
    return actions.get(key)


def waiting_for_a_key() -> bool:
    """Return True for the first key pressed while a splash screen is up, False to quit.

    Any key goes on from a splash screen, as the title says. This waits
    for an event instead of asking for events over and over, so that it
    takes no processor time while nothing happens.
    """
    while True:
        event = pygame.event.wait()
        if event.type == pygame.QUIT:
            return False
        if event.type == pygame.KEYDOWN:
            return event.key != pygame.K_ESCAPE


def new_game(seed: int | None) -> game.Game:
    # Without a seed asked for, the run gets one of its own: a seed a
    # person could choose would let the same dungeon be played again.
    return game.Game(seed if seed is not None else random.randrange(1, 2**30))


def title(window: pygame.Surface, seed: int | None) -> game.Game | None:
    """Show the title screen and wait, then return the game of a new run, or None to quit."""
    show(window, splash_surface(TITLE, 1, read_best()))
    return new_game(seed) if waiting_for_a_key() else None


def play(window: pygame.Surface, state: game.Game) -> str | None:
    """Play one run to its end.

    Returns "title" after the death or victory screen has been shown
    and a key pressed, "new game" when the player gives the run up, and
    None to quit. The run is shown and saved when it changes: when it
    starts and after every turn, as the badge saves it when it is left
    idle. Between turns this waits for an event instead of asking for
    events over and over, so that it takes no processor time while the
    player thinks.
    """
    show(window, dungeon_surface(state))
    write_save(state)
    while True:
        event = pygame.event.wait()
        if event.type == pygame.QUIT:
            return None
        if event.type != pygame.KEYDOWN:
            continue
        if event.key == pygame.K_ESCAPE:
            return None
        if event.key == pygame.K_n:
            return "new game"
        action = key_action(event.key)
        if action is None:
            continue
        # The turn is played, shown and saved before the next event is
        # looked at, so a quit that comes with the key of a move never
        # loses the move.
        state.step(action)
        if state.status == game.PLAYING:
            show(window, dungeon_surface(state))
            write_save(state)
            continue
        end_of_run(state)
        screen = VICTORY if state.status == game.WON else DEATH
        show(window, splash_surface(screen, state.deepest, read_best()))
        return "title" if waiting_for_a_key() else None


def main() -> None:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument(
        "--seed",
        type=int,
        help="start a new game with this seed instead of a saved one",
    )
    parser.add_argument(
        "--screenshot",
        type=pathlib.Path,
        help="write one frame to this PNG file and exit",
    )
    parser.add_argument(
        "--screen",
        choices=("dungeon", *SCREENS),
        default="dungeon",
        help="frame for --screenshot",
    )
    parser.add_argument(
        "--turns",
        type=int,
        default=0,
        help="turns the scripted player takes before the screenshot",
    )
    parser.add_argument(
        "--depth",
        type=int,
        default=1,
        help="depth shown on a death or victory screenshot",
    )
    parser.add_argument(
        "--best", type=int, default=0, help="best depth shown on a splash screenshot"
    )
    arguments = parser.parse_args()

    if arguments.screenshot is not None:
        if arguments.screen == "dungeon":
            state = game.Game(arguments.seed if arguments.seed is not None else 1)
            bot.play(state, arguments.turns)
            frame = dungeon_surface(state)
        else:
            frame = splash_surface(arguments.screen, arguments.depth, arguments.best)
        enlarged = pygame.transform.scale(
            frame, (render.WIDTH * SCALE, render.HEIGHT * SCALE)
        )
        pygame.image.save(enlarged, arguments.screenshot)
        return

    pygame.init()
    pygame.display.set_caption(
        f"{GAME_NAME}: arrows move, space acts, N starts over, Escape quits"
    )
    window = pygame.display.set_mode((render.WIDTH * SCALE, render.HEIGHT * SCALE))

    # A run that was saved plays on from where it was, as on the badge.
    state = read_save() if arguments.seed is None else None
    if state is None or state.status != game.PLAYING:
        state = title(window, arguments.seed)
    while state is not None:
        outcome = play(window, state)
        if outcome == "title":
            state = title(window, None)
        elif outcome == "new game":
            state = new_game(None)
        else:
            state = None


if __name__ == "__main__":
    main()
