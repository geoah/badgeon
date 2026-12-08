import random

import pytest

import level
from level import FLOOR, STAIRS, LAST_DEPTH, generate_level

# Twice the 1000 seeds the ticket asks for, since a level is cheap to
# generate and the test still runs in a few seconds.
SEEDS = 2000


def reachable_cells(cells, width, height, start):
    """Flood fill from start over floor and stairs, returning the cells reached."""
    reached = bytearray(width * height)
    pending = [start]
    reached[start[1] * width + start[0]] = 1
    while pending:
        x, y = pending.pop()
        for neighbour in ((x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)):
            neighbour_x, neighbour_y = neighbour
            if not (0 <= neighbour_x < width and 0 <= neighbour_y < height):
                continue
            index = neighbour_y * width + neighbour_x
            walkable = cells[index] in (FLOOR, STAIRS)
            if not reached[index] and walkable:
                reached[index] = 1
                pending.append(neighbour)
    return reached


def test_every_level_is_fully_connected():
    for seed in range(SEEDS):
        for depth in range(1, LAST_DEPTH + 1):
            generated = generate_level(depth, seed)
            reached = reachable_cells(
                generated.cells, generated.width, generated.height, generated.player_start
            )

            where = f"on depth {depth} of seed {seed}"

            exit_index = generated.exit_position[1] * generated.width + generated.exit_position[0]
            assert reached[exit_index], f"exit unreachable {where}"

            # Every walkable cell, not only the exit and the rooms: a floor
            # cell nothing can reach would be a corridor dug off the chain.
            for index, cell in enumerate(generated.cells):
                if cell in (FLOOR, STAIRS):
                    assert reached[index], f"cell {index} unreachable {where}"

            # room_index must describe exactly the room rectangles, so the
            # game can reveal a whole room from the number of one cell.
            expected = bytearray(bytes([level.NO_ROOM]) * (generated.width * generated.height))
            for number, (x, y, width, height) in enumerate(generated.rooms):
                for row in range(y, y + height):
                    for column in range(x, x + width):
                        expected[row * generated.width + column] = number
            assert generated.room_index == expected, f"room_index wrong {where}"


def test_stairs_and_amulet_by_depth():
    stairs_level = generate_level(LAST_DEPTH - 1, 5)
    assert not stairs_level.has_amulet
    assert stairs_level.cells[
        stairs_level.exit_position[1] * stairs_level.width + stairs_level.exit_position[0]
    ] == STAIRS

    amulet_level = generate_level(LAST_DEPTH, 5)
    assert amulet_level.has_amulet
    assert amulet_level.cells[
        amulet_level.exit_position[1] * amulet_level.width + amulet_level.exit_position[0]
    ] == FLOOR


def test_rooms_fit_the_view():
    for seed in range(200):
        for depth in range(1, LAST_DEPTH + 1):
            for x, y, width, height in generate_level(depth, seed).rooms:
                assert width + 2 <= 15 and height + 2 <= 8


def test_free_cells_are_distinct_free_floor():
    generated = generate_level(4, 11)
    taken = generated.free_cells(400, reserved=[generated.player_start])
    assert len(taken) == 400
    assert len(set(taken)) == 400
    assert generated.player_start not in taken
    assert generated.exit_position not in taken
    for x, y in taken:
        assert generated.cells[y * generated.width + x] == FLOOR

    # Asking for more than a level holds returns everything that is free.
    everything = generated.free_cells(100000)
    assert len(set(everything)) == len(everything)
    assert len(everything) >= 200

    # On the last depth the exit is the Amulet on ordinary floor, which is
    # the one case where the exit would otherwise be offered like any
    # other free cell.
    last_depth = generate_level(LAST_DEPTH, 11)
    everything = last_depth.free_cells(100000)
    assert last_depth.player_start not in everything
    assert last_depth.exit_position not in everything
    assert len(set(everything)) == len(everything)
    assert len(everything) == last_depth.cells.count(FLOOR) - 2


def test_same_seed_reproduces_the_level():
    first = generate_level(2, 77)
    random.seed(123)
    second = generate_level(2, 77)
    assert first.cells == second.cells
    assert first.player_start == second.player_start
    assert first.exit_position == second.exit_position


def test_depth_outside_the_dungeon_is_rejected():
    for depth in (0, LAST_DEPTH + 1):
        with pytest.raises(ValueError):
            generate_level(depth, 1)
