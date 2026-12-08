"""A scripted player for the game, used to check that runs can be won.

It plays with knowledge of the whole level, which a person does not have,
so it is not a model of how a person plays: it is the smallest thing
that walks to the exit, fights what blocks it and drinks when hurt. It
wins about half of its runs, and a careful person, who keeps away from
monsters when hurt instead of walking up to them, should do better.

It is written to the same rules as the board code, because the MicroPython
check in tools/check_game_micropython.py plays a few hundred turns with it.
"""

from game import ACTION, DIRECTIONS, POTION_HEALING, PLAYING
import level
from level import FLOOR, STAIRS

# The player drinks a potion before fighting when hurt down to this share
# of its hit points.
FIGHT_HEALING_SHARE = 2


def distances(game, start_x, start_y, avoided=()):
    """Return the walking distance from a cell to every cell, -1 when unreachable.

    Cells in avoided are not walked through; they are given -1 as well.
    """
    width = game.level.width
    height = game.level.height
    result = [-1] * (width * height)
    result[start_y * width + start_x] = 0
    pending = [(start_x, start_y)]
    while pending:
        # Taking the first cell put on the list walks the cells in the
        # order of their distance, which is what makes the distances the
        # shortest way's; taking the last one measures a way around.
        x, y = pending.pop(0)
        distance = result[y * width + x] + 1
        for direction_x, direction_y in DIRECTIONS:
            neighbour_x = x + direction_x
            neighbour_y = y + direction_y
            if not (0 <= neighbour_x < width and 0 <= neighbour_y < height):
                continue
            index = neighbour_y * width + neighbour_x
            if (
                result[index] < 0
                and index not in avoided
                and game.level.cells[index] in (FLOOR, STAIRS)
            ):
                result[index] = distance
                pending.append((neighbour_x, neighbour_y))
    return result


def direction_towards(game, walking_distances):
    """Return the action that walks the player one cell along the shortest way to the goal the distances were measured from."""
    player_x, player_y = game.player
    here = walking_distances[player_y * game.level.width + player_x]
    for action in range(4):
        direction_x, direction_y = DIRECTIONS[action]
        index = (player_y + direction_y) * game.level.width + player_x + direction_x
        if walking_distances[index] == here - 1:
            return action
    raise RuntimeError("no way from the player to the target")


def choose_action(game):
    """Return the action the scripted player takes in the state of the game."""
    player_x, player_y = game.player
    width = game.level.width
    if game.level.cells[player_y * width + player_x] == STAIRS:
        return ACTION
    neighbours = []
    # Only the four cells a step away count, since those are the only ones
    # the player can attack.
    for monster in game.monsters:
        if abs(monster[2] - player_x) + abs(monster[3] - player_y) == 1:
            neighbours.append(monster)
    visible = [monster for monster in game.monsters if game.is_visible(monster[2], monster[3])]

    if neighbours:
        if game.potions > 0 and game.hp <= game.max_hit_points // FIGHT_HEALING_SHARE:
            return ACTION
        target = min(neighbours, key=lambda monster: monster[1])
        for action in range(4):
            direction_x, direction_y = DIRECTIONS[action]
            if target[2] == player_x + direction_x and target[3] == player_y + direction_y:
                return action

    # Drinking takes a turn that a monster in sight would use to attack,
    # so the player only drinks with no monster around and only when the
    # whole potion will be used.
    if game.potions > 0 and not visible and game.hp <= game.max_hit_points - POTION_HEALING:
        return ACTION

    # The player goes for the level's powerup first, then for a potion
    # when hurt, and only then for the exit. The player knows where they
    # all are, which a person does not, but a person who searches the
    # level finds most of them, so this stands in for searching.
    goals = []
    if game.powerup:
        goals.append(game.powerup)
    if game.hp <= game.max_hit_points - POTION_HEALING:
        goals += game.potions_on_floor
    walking_distances = None
    for goal in goals:
        distances_to_goal = distances(game, goal[0], goal[1], avoided_cells(game))
        if distances_to_goal[player_y * width + player_x] >= 0:
            walking_distances = distances_to_goal
            break
    if walking_distances is None:
        goal = game.level.exit_position
        # The Amulet cannot be taken while the boss lives, so the boss
        # is the way to it: the player walks up to it and fights.
        if game.level.has_amulet and game.boss_alive():
            for monster in game.monsters:
                if monster[0] == game.boss:
                    goal = (monster[2], monster[3])
        walking_distances = distances(game, goal[0], goal[1], avoided_cells(game))
        if walking_distances[player_y * width + player_x] < 0:
            # With every way to the goal passing next to a monster, the
            # player walks that way after all rather than give up.
            walking_distances = distances(game, goal[0], goal[1])
    return direction_towards(game, walking_distances)


def avoided_cells(game):
    """Return the cells a weak player keeps away from, those next to a visible monster.

    A player without a potion who is hurt down to half its hit points or
    less cannot afford to be attacked first, so it walks around monsters
    when another way exists.
    """
    if game.potions > 0 or game.hp > game.max_hit_points // FIGHT_HEALING_SHARE:
        return ()
    width = game.level.width
    avoided = []
    for monster in game.monsters:
        if game.is_visible(monster[2], monster[3]):
            for x in range(monster[2] - 1, monster[2] + 2):
                for y in range(monster[3] - 1, monster[3] + 2):
                    avoided.append(y * width + x)
    return avoided


def play(game, max_turns):
    """Play the game until it ends or max_turns turns pass; return the game."""
    for turn in range(max_turns):
        if game.status != PLAYING:
            break
        game.step(choose_action(game))
    return game
