"""Random dungeon generation for the roguelike.

A level is a grid of cells stored in a single bytearray, so a whole level
costs about 1.2 KB. That matters on the board, where the heap is around
180 KB and has to hold the level, the monsters and the save file at once.
A cell at (x, y) is ``cells[y * width + x]`` and holds one of WALL, FLOOR
or STAIRS.

The generator uses the random module's global state rather than its own
generator object, because MicroPython's random module has no Random class.
Every call to generate_level reseeds that state, so a level is always
reproduced by the same depth and seed.
"""

import random

# Cell values. WALL is also the value of the solid rock that has not been
# carved, so a freshly created map is all walls without any work.
WALL = 0
FLOOR = 1
STAIRS = 2

# Value stored in Level.room_index for a cell that is not inside a room.
NO_ROOM = 255

# The level is about three screens wide and three screens high, which leaves
# the player something to explore without making a level too big for a
# session of a few minutes.
MAP_WIDTH = 48
MAP_HEIGHT = 24

# A room is a rectangle of floor carved out of the rock, and the rock around
# it is its walls. The floor plus those walls must fit in the visible area,
# so that a player standing anywhere in a room has the whole room on screen
# once the room is revealed. That is why the largest room floor is 13 by 6
# and not 15 by 8.
MAX_ROOM_WIDTH = 13
MAX_ROOM_HEIGHT = 6
MIN_ROOM_WIDTH = 3
MIN_ROOM_HEIGHT = 2

# Depth 1 is the top of the dungeon and depth LAST_DEPTH holds the Amulet.
FIRST_DEPTH = 1
LAST_DEPTH = 8

# Rooms are placed by trying random positions until the level holds this
# many rooms or the attempts run out. Later rooms are harder to place than
# the first ones, so the count varies per level, which is intended.
ROOM_TARGET = 9
ROOM_ATTEMPTS = 100

# Besides the corridor chain that makes the level connected, this many
# corridors between random rooms add loops, so the player can take another
# way around a monster.
EXTRA_CORRIDORS = 2


class Level:
    """One dungeon level: its cells, its rooms and where things start.

    Attributes:
        width, height: size of the grid in cells.
        depth: the dungeon depth, from FIRST_DEPTH to LAST_DEPTH.
        cells: bytearray of width * height cell values.
        rooms: list of (x, y, width, height) rectangles of room floor.
        room_index: bytearray giving the room number of each cell, or
            NO_ROOM for rock and corridors.
        player_start: (x, y) the player appears at.
        exit_position: (x, y) of the stairs down on depths before the last,
            and of the Amulet on the last depth.
        has_amulet: True on the last depth only.
    """

    def __init__(self, depth, cells, rooms, room_index, player_start, exit_position):
        self.width = MAP_WIDTH
        self.height = MAP_HEIGHT
        self.depth = depth
        self.cells = cells
        self.rooms = rooms
        self.room_index = room_index
        self.player_start = player_start
        self.exit_position = exit_position
        self.has_amulet = depth == LAST_DEPTH

    def free_cells(self, count, reserved=()):
        """Pick up to count distinct floor cells that may hold something.

        The player's cell and the exit (the stairs or the Amulet) are
        never offered, nor are the cells in reserved, which the caller
        uses for whatever it has already placed.

        Fewer than count cells come back only when the level has that little
        free floor left. The cells are drawn from the random module's global
        state, see the module description.
        """
        excluded = set()
        for x, y in reserved:
            excluded.add(y * self.width + x)
        excluded.add(self.player_start[1] * self.width + self.player_start[0])
        excluded.add(self.exit_position[1] * self.width + self.exit_position[0])

        # The candidates are kept as cell offsets rather than (x, y) tuples,
        # because a tuple costs dozens of bytes on the board's heap and a
        # level has several hundred free cells.
        candidates = []
        for index in range(self.width * self.height):
            if self.cells[index] == FLOOR and index not in excluded:
                candidates.append(index)

        chosen = []
        # The cell just drawn is replaced by the last one, which has not
        # been drawn yet, so every remaining cell keeps the same chance
        # without needing random.shuffle, which MicroPython lacks.
        while candidates and len(chosen) < count:
            drawn = random.randrange(len(candidates))
            offset = candidates[drawn]
            chosen.append((offset % self.width, offset // self.width))
            candidates[drawn] = candidates[-1]
            candidates.pop()
        return chosen


def room_centre(room):
    """Return the (x, y) cell at the middle of a room rectangle."""
    return (room[0] + room[2] // 2, room[1] + room[3] // 2)


def _fits(cells, x, y, width, height):
    """Tell whether room floor of this size can be carved at (x, y).

    The rectangle checked is the floor plus one cell of rock all around
    it. That rock is the room's wall, and keeping it uncarved guarantees
    two rooms never share a wall, which would blur where one room ends
    and the next begins.
    """
    for row in range(y - 1, y + height + 1):
        base = row * MAP_WIDTH
        for column in range(x - 1, x + width + 1):
            if cells[base + column] != WALL:
                return False
    return True


def _carve_room(cells, x, y, width, height):
    for row in range(y, y + height):
        base = row * MAP_WIDTH
        for column in range(x, x + width):
            cells[base + column] = FLOOR


def _dig_horizontal(cells, y, first_x, second_x):
    for x in range(min(first_x, second_x), max(first_x, second_x) + 1):
        cells[y * MAP_WIDTH + x] = FLOOR


def _dig_vertical(cells, x, first_y, second_y):
    for y in range(min(first_y, second_y), max(first_y, second_y) + 1):
        cells[y * MAP_WIDTH + x] = FLOOR


def _dig_corridor(cells, start, end):
    """Dig a corridor between two cells, bending at a right angle.

    The bend is on a random side, otherwise every corridor would turn the
    same way and the dungeon would have a visible grain to it.
    """
    start_x, start_y = start
    end_x, end_y = end
    if random.getrandbits(1):
        _dig_horizontal(cells, start_y, start_x, end_x)
        _dig_vertical(cells, end_x, start_y, end_y)
    else:
        _dig_vertical(cells, start_x, start_y, end_y)
        _dig_horizontal(cells, end_y, start_x, end_x)


def _dig_extra_corridors(cells, rooms):
    """Connect pairs of random rooms beyond the chain every level already has."""
    for unused in range(EXTRA_CORRIDORS):
        first = random.randrange(len(rooms))
        second = random.randrange(len(rooms) - 1)
        if second >= first:
            second += 1
        _dig_corridor(cells, room_centre(rooms[first]), room_centre(rooms[second]))


def _farthest_room(rooms, start_room):
    """Return the room whose centre lies farthest from the start room.

    The distance is the Manhattan distance over the grid rather than the
    length of the walk through the corridors, because measuring the walk
    would need a flood fill of the whole level for a choice that hardly
    differs between the two.
    """
    start_x, start_y = room_centre(rooms[start_room])
    farthest = None
    farthest_distance = -1
    for number in range(len(rooms)):
        if number == start_room:
            continue
        room_x, room_y = room_centre(rooms[number])
        distance = abs(room_x - start_x) + abs(room_y - start_y)
        if distance > farthest_distance:
            farthest = number
            farthest_distance = distance
    return farthest


def _random_room_cell(room):
    return (room[0] + random.randrange(room[2]), room[1] + random.randrange(room[3]))


def generate_level(depth, seed):
    """Generate the level at depth (FIRST_DEPTH to LAST_DEPTH) from seed.

    Depths before the last have stairs down; the last has the Amulet at
    exit_position instead, on plain floor.

    Raises ValueError for a depth outside the dungeon.
    """
    if depth < FIRST_DEPTH or depth > LAST_DEPTH:
        raise ValueError("depth must be between %d and %d" % (FIRST_DEPTH, LAST_DEPTH))
    random.seed(seed)

    cells = bytearray(MAP_WIDTH * MAP_HEIGHT)
    rooms = []
    attempts = 0
    while len(rooms) < ROOM_TARGET and attempts < ROOM_ATTEMPTS:
        attempts += 1
        width = random.randint(MIN_ROOM_WIDTH, MAX_ROOM_WIDTH)
        height = random.randint(MIN_ROOM_HEIGHT, MAX_ROOM_HEIGHT)
        x = random.randint(1, MAP_WIDTH - width - 1)
        y = random.randint(1, MAP_HEIGHT - height - 1)
        if _fits(cells, x, y, width, height):
            _carve_room(cells, x, y, width, height)
            rooms.append((x, y, width, height))

    # Two rooms are the least a level needs: one to start in and another
    # to put the exit in. The attempts above only fail to reach that if
    # the room sizes were too big for the map, which is a bug to surface.
    if len(rooms) < 2:
        raise RuntimeError("could not place two rooms")

    # Chaining each room to the previous one connects every room, and
    # therefore every corridor, without a separate check.
    for number in range(1, len(rooms)):
        _dig_corridor(cells, room_centre(rooms[number - 1]), room_centre(rooms[number]))
    _dig_extra_corridors(cells, rooms)

    # Filling with NO_ROOM first, because a zero-filled bytearray would
    # otherwise report rock and corridors as being inside room 0.
    room_index = bytearray(bytes([NO_ROOM]) * (MAP_WIDTH * MAP_HEIGHT))
    for number in range(len(rooms)):
        room = rooms[number]
        for row in range(room[1], room[1] + room[3]):
            base = row * MAP_WIDTH
            for column in range(room[0], room[0] + room[2]):
                room_index[base + column] = number

    start_room = random.randrange(len(rooms))
    player_start = _random_room_cell(rooms[start_room])
    exit_room = _farthest_room(rooms, start_room)
    exit_position = _random_room_cell(rooms[exit_room])
    if depth < LAST_DEPTH:
        cells[exit_position[1] * MAP_WIDTH + exit_position[0]] = STAIRS

    return Level(depth, cells, rooms, room_index, player_start, exit_position)
