import pytest

import bot
import game
import level
import tiles
from game import ACTION, DOWN, HEART, LOST, RIGHT, SHIELD, SWORD, UP, Game

SEED = 11


def play(game, turns):
    for turn in range(turns):
        game.step(bot.choose_action(game))
    return game


def test_save_and_load_give_the_identical_game():
    original = play(Game(SEED), 400)
    assert original.depth > 1
    loaded = Game.load(original.save())
    assert loaded.save() == original.save()
    assert loaded.level.cells == original.level.cells

    # The random state is part of the save, so the same actions after a
    # load must lead to the same game as without one, fights included.
    for turn in range(60):
        if original.status != game.PLAYING:
            break
        action = bot.choose_action(original)
        original.step(action)
        loaded.step(action)
        assert loaded.save() == original.save()
        assert loaded.message == original.message


def test_a_pickup_does_not_change_the_message_of_a_later_turn():
    played = Game(SEED)
    player_x, player_y = played.player
    played.monsters = []
    played.powerup = [player_x, player_y + 1, HEART]
    played.step(DOWN)
    assert played.message == "found heart"
    loaded = Game.load(played.save())

    # The hit comes in the turn after the pickup, so it must not be
    # joined to the pickup, whether or not the game was loaded in between.
    for run in (played, loaded):
        run.monsters = [[game.GOBLIN, 5, player_x + 1, player_y + 1]]
        run.step(ACTION)
    assert loaded.message == played.message
    assert played.message in ("Snot hits 1", "Snot hits 2", "Snot hits 3")


def test_sidebar_lines_fit_the_badge_screen():
    for seed in range(6):
        played = play(Game(seed), 300)
        for line in played.sidebar():
            assert len(line) <= game.SIDEBAR_WIDTH
        assert len(played.sidebar()) == game.SIDEBAR_LINES
        # Two digits must fit beside the word, as a long run holds many.
        played.potions = 12
        assert played.sidebar()[2] == "pots 12"
        for line in played.sidebar():
            assert len(line) <= game.SIDEBAR_WIDTH
        # Every tile the game names must have a picture to draw.
        for index in range(len(played.revealed)):
            name = played.tile_name(index % played.level.width, index // played.level.width)
            assert name is None or name in tiles.TILES


@pytest.mark.parametrize(
    "kind, attribute, increase",
    [(SWORD, "attack", game.SWORD_ATTACK), (SHIELD, "defence", game.SHIELD_DEFENCE)],
)
def test_picking_up_a_powerup_applies_it(kind, attribute, increase):
    played = Game(SEED)
    x, y = played.player
    direction_x, direction_y = game.DIRECTIONS[DOWN]
    played.powerup = [x + direction_x, y + direction_y, kind]
    # A monster's attack would overwrite the message of the same turn.
    played.monsters = []
    assert played.level.cells[(y + direction_y) * played.level.width + x + direction_x] != level.WALL

    before = getattr(played, attribute)
    played.step(DOWN)
    assert getattr(played, attribute) == before + increase
    assert played.powerup == []
    assert played.message == "found " + game.POWERUPS[kind]


def test_picking_up_a_heart():
    played = Game(SEED)
    played.hp = played.hp - 2
    hit_points = played.hp
    x, y = played.player
    played.monsters = []
    played.powerup = [x, y + 1, HEART]
    assert played.level.cells[(y + 1) * played.level.width + x] != level.WALL
    played.step(DOWN)
    assert played.max_hit_points == game.START_HIT_POINTS + game.HEART_HIT_POINTS
    assert played.hp == hit_points + game.HEART_HIT_POINTS


def test_one_powerup_on_every_level_but_the_last():
    powerups_by_depth = {}
    for seed in range(6):
        played = Game(seed)
        # Each level is counted on the turn the player arrives on it,
        # before the scripted player, which goes for the powerup first,
        # has had a chance to pick it up.
        for turn in range(3000):
            if played.status != game.PLAYING:
                break
            if played.depth not in powerups_by_depth:
                powerups_by_depth[played.depth] = len(played.powerup)
            play(played, 1)
    for depth in range(1, game.LAST_DEPTH):
        assert powerups_by_depth[depth] == 3
    assert powerups_by_depth[game.LAST_DEPTH] == 0


def test_tile_names():
    played = Game(SEED)
    x, y = played.player
    assert played.tile_name(x, y) == "player"
    assert played.tile_name(x, y + 1) in ("floor", "wall")
    assert played.tile_name(0, 0) is None or played.tile_name(0, 0) == "wall"

    # A monster the player cannot see is not drawn, wherever it stands.
    played.player = list(played.level.player_start)
    for monster in played.monsters:
        if not played.is_visible(monster[2], monster[3]):
            played.revealed[monster[3] * played.level.width + monster[2]] = 1
            name = played.tile_name(monster[2], monster[3])
            assert name != game.MONSTERS[monster[0]][0]


def test_shield_never_makes_a_monster_harmless():
    played = Game(SEED)
    played.defence = 99
    played.hp = 10
    played.monsters = [[game.RAT, 3, played.player[0], played.player[1] + 1]]
    played.step(ACTION)
    assert played.hp == 9


def test_nothing_changes_after_death():
    played = Game(SEED)
    played.hp = 1
    played.monsters = [[game.RAT, 3, played.player[0], played.player[1] + 1]]
    played.step(ACTION)
    assert played.status == LOST
    saved = played.save()
    played.step(UP)
    played.step(ACTION)
    assert played.save() == saved


def test_a_monster_next_to_the_player_attacks_it():
    played = Game(SEED)
    played.monsters = [[game.RAT, 3, played.player[0], played.player[1] + 1]]
    played.step(ACTION)
    # A rat deals one or two, so the hit points only tell that it hit once.
    assert played.hp in (game.START_HIT_POINTS - 1, game.START_HIT_POINTS - 2, game.START_HIT_POINTS - 3)
    assert played.message in ("Nibs hits 1", "Nibs hits 2", "Nibs hits 3")
    assert len(game.wrap(played.message, 7, 6)) <= 2


def test_a_kill_is_not_erased_by_an_attack_in_the_same_turn():
    played = Game(SEED)
    player_x, player_y = played.player
    played.monsters = [[game.RAT, 1, player_x, player_y + 1], [game.GOBLIN, 5, player_x + 1, player_y]]
    played.step(DOWN)
    assert played.monsters == [[game.GOBLIN, 5, player_x + 1, player_y]]
    assert played.hp < game.START_HIT_POINTS
    assert "Nibs dies" in played.message
    assert "-" in played.message or "Snot" in played.message
    assert len(game.wrap(played.message, 7, 6)) <= 2


def test_a_pickup_is_not_erased_by_an_attack_in_the_same_turn():
    played = Game(SEED)
    player_x, player_y = played.player
    played.powerup = [player_x, player_y + 1, SWORD]
    # Next to the cell the player moves to, not diagonally behind a corner.
    played.monsters = [[game.GOBLIN, 5, player_x + 1, player_y + 1]]
    played.step(DOWN)
    assert played.attack == game.START_ATTACK + 1
    # The damage taken is written as a negative number, never as the
    # monster's name beside a number, which could be the player's own hit.
    assert played.message in ("sword -1", "sword -2", "sword -3")
    assert len(game.wrap(played.message, 7, 6)) <= 2


def test_the_bot_can_win_a_run():
    outcomes = [bot.play(Game(seed), 8000).status for seed in range(10)]
    assert game.WON in outcomes


def corridor_game():
    """Return a game whose player stands in a corridor, and the cell's x and y."""
    played = Game(SEED)
    width = played.level.width
    for index in range(len(played.level.cells)):
        played.level.cells[index] = level.WALL
        played.level.room_index[index] = level.NO_ROOM
    played.level.cells[12 * width + 20] = level.FLOOR
    played.level.cells[12 * width + 21] = level.WALL
    played.level.cells[13 * width + 20] = level.WALL
    played.level.cells[13 * width + 21] = level.FLOOR
    played.player = [20, 12]
    played.monsters = [[game.RAT, 3, 21, 13]]
    played.potions_on_floor = []
    played.powerup = []
    return played, 20, 12


def test_nothing_is_seen_or_attacked_across_a_closed_corner():
    played, player_x, player_y = corridor_game()
    # The rat is diagonally next to the player, with rock on both cells
    # between them: the corner is closed.
    assert not played.is_visible(player_x + 1, player_y + 1)
    played.step(ACTION)
    assert played.hp == game.START_HIT_POINTS

    # Opening one side of the corner opens the view through it, and the
    # rat then closes in instead of hitting from around the corner.
    played.level.cells[(player_y + 1) * played.level.width + player_x] = level.FLOOR
    assert played.is_visible(player_x + 1, player_y + 1)
    played.step(ACTION)
    assert played.hp == game.START_HIT_POINTS


def test_the_boss_guards_the_amulet():
    for seed in range(100):
        played = Game(seed)
        played.depth = game.LAST_DEPTH
        played.level_seed = seed + 1
        played._enter_level()
        amulet_x, amulet_y = played.level.exit_position
        bosses = [monster for monster in played.monsters if monster[0] == played.boss]
        # The boss stands next to the Amulet, alone on its cell, and
        # every level has exactly one, so the Amulet is always won by
        # fighting, never by walking.
        assert len(bosses) == 1
        boss = bosses[0]
        assert max(abs(boss[2] - amulet_x), abs(boss[3] - amulet_y)) == 1
        assert sum(1 for m in played.monsters if m[2] == boss[2] and m[3] == boss[3]) == 1
        assert played.level.cells[boss[3] * played.level.width + boss[2]] == level.FLOOR

    played, player_x, player_y = corridor_game()
    played.level.has_amulet = True
    played.level.exit_position = (player_x, player_y + 1)
    played.boss = game.DRAGON
    played.monsters = [[game.DRAGON, 16, player_x + 5, player_y]]
    played.level.cells[(player_y + 1) * played.level.width + player_x] = level.FLOOR
    # The corridor's wall below the Amulet has never been seen.
    below_amulet = (player_y + 2) * played.level.width + player_x
    assert played.revealed[below_amulet] == 0
    played.step(DOWN)
    assert played.status == game.PLAYING
    # The player may stand on the Amulet, and the turn passes, as the
    # boss may be in a dead end that only the Amulet's cell leads to.
    assert played.player == [player_x, player_y + 1]
    # The step is shown like any other: the cells next to the Amulet are
    # seen, though the Amulet is not taken.
    assert played.revealed[below_amulet] == 1
    assert played.message == "Spicy guards"
    assert len(game.wrap(played.message, 7, 6)) <= 2

    # With the boss gone, the player has to leave the Amulet's cell and
    # step on it again, as standing there was worth nothing while the
    # boss lived.
    played.monsters = []
    played.level.cells[(player_y - 1) * played.level.width + player_x] = level.FLOOR
    played.step(UP)
    played.step(DOWN)
    assert played.status == game.WON

    # Killing the boss from the Amulet's own cell takes the Amulet.
    played.status = game.PLAYING
    played.monsters = [[game.DRAGON, 1, player_x + 1, player_y + 1]]
    played.level.cells[(player_y + 1) * played.level.width + player_x + 1] = level.FLOOR
    played.step(RIGHT)
    assert played.monsters == []
    assert played.status == game.WON


def test_a_win_cannot_be_undone_by_a_monsters_last_blow():
    played, player_x, player_y = corridor_game()
    played.level.has_amulet = True
    played.level.exit_position = (player_x, player_y + 1)
    played.boss = game.DRAGON
    played.hp = 1
    played.player = [player_x, player_y + 1]
    played.level.cells[(player_y + 1) * played.level.width + player_x + 1] = level.FLOOR
    played.level.cells[(player_y + 2) * played.level.width + player_x] = level.FLOOR
    # The boss dies of one blow and an orc stands next to the player.
    played.monsters = [[game.DRAGON, 1, player_x + 1, player_y + 1], [game.ORC, 11, player_x, player_y + 2]]
    played.step(RIGHT)
    assert played.status == game.WON
    assert played.hp == 1


def test_the_boss_gets_a_cell_even_when_the_level_is_crowded():
    base_monsters = game.BASE_MONSTERS
    game.BASE_MONSTERS = 60
    for seed in range(30):
        played = Game(seed)
        played.depth = game.LAST_DEPTH
        played.level_seed = seed + 1
        played._enter_level()
        boss = [monster for monster in played.monsters if monster[0] == played.boss]
        assert len(boss) == 1
        amulet_x, amulet_y = played.level.exit_position
        assert max(abs(boss[0][2] - amulet_x), abs(boss[0][3] - amulet_y)) == 1
    game.BASE_MONSTERS = base_monsters


def test_entering_a_room_reveals_it_with_its_walls():
    for seed in range(5):
        played = Game(seed)
        # Walk until the player stands in a room other than the one they
        # started in, which is revealed before the first turn.
        start_room = played.level.room_index[
            played.player[1] * played.level.width + played.player[0]
        ]
        room_number = start_room
        for turn in range(300):
            if played.status != game.PLAYING:
                break
            played.step(bot.choose_action(played))
            room_number = played.level.room_index[
                played.player[1] * played.level.width + played.player[0]
            ]
            if room_number != level.NO_ROOM and room_number != start_room:
                break
        assert room_number != level.NO_ROOM and room_number != start_room
        room_x, room_y, room_width, room_height = played.level.rooms[room_number]
        for y in range(room_y - 1, room_y + room_height + 1):
            for x in range(room_x - 1, room_x + room_width + 1):
                assert played.revealed[y * played.level.width + x], (x, y)


def test_the_walls_and_corners_of_the_players_room_are_visible():
    played = Game(SEED)
    player_x, player_y = played.player
    room_number = played.level.room_index[player_y * played.level.width + player_x]
    assert room_number != level.NO_ROOM
    room_x, room_y, room_width, room_height = played.level.rooms[room_number]
    # The far corner of the ring around the room: too far from the player
    # for the rule on the cells next to them, and never a floor cell of
    # the room, so before the ring was seen it was out of sight.
    corner_x, corner_y = room_x + room_width, room_y + room_height
    assert max(abs(corner_x - player_x), abs(corner_y - player_y)) > 1
    assert played.level.room_index[corner_y * played.level.width + corner_x] != room_number
    assert played.is_visible(corner_x, corner_y)
    assert played.is_visible(room_x - 1, room_y - 1)
    # A cell of rock on the far side of the room is seen like the corner.
    wall_x = room_x + room_width
    assert played.level.cells[player_y * played.level.width + wall_x] == level.WALL
    assert played.is_visible(wall_x, player_y)
    # The same cells are out of sight from a corridor.
    index = next(
        index
        for index in range(len(played.level.cells))
        if played.level.room_index[index] == level.NO_ROOM
        and played.level.cells[index] != level.WALL
    )
    played.player = [index % played.level.width, index // played.level.width]
    assert not played.is_visible(corner_x, corner_y)
    assert not played.is_visible(wall_x, player_y)


def test_a_wall_diagonally_next_to_the_player_is_seen_behind_a_closed_corner():
    # A room with rock at the corner of its ring, and the player on the
    # floor cell of the room next to that corner: the two cells between
    # are walls, so the corner is a closed one.
    played = Game(SEED)
    width = played.level.width
    room_x, room_y, _, _ = next(
        room
        for room in played.level.rooms
        if played.level.cells[(room[1] - 1) * width + room[0] - 1] == level.WALL
    )
    corner = (room_y - 1) * width + room_x - 1
    played.player = [room_x, room_y]
    assert played.is_visible(room_x - 1, room_y - 1)
    played._reveal()
    assert played.revealed[corner]

    # In a corridor that turns at the player's cell, the rock across the
    # closed corner is seen too, while the floor behind it is not. All
    # the cells of this corridor but the two below are rock.
    played, player_x, player_y = corridor_game()
    assert played.is_visible(player_x - 1, player_y - 1)
    assert played.is_visible(player_x + 1, player_y - 1)
    assert played.level.cells[(player_y + 1) * width + player_x + 1] == level.FLOOR
    assert not played.is_visible(player_x + 1, player_y + 1)
    played._reveal()
    assert not played.revealed[(player_y + 1) * width + player_x + 1]
