import pytest

import bot
import game
import level
import tiles
from game import ACTION, DOWN, HEART, LOST, SHIELD, SWORD, UP, Game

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
        action = bot.choose_action(original)
        original.step(action)
        loaded.step(action)
        assert loaded.save() == original.save()


def test_sidebar_lines_fit_the_badge_screen():
    for seed in range(6):
        played = play(Game(seed), 300)
        for line in played.sidebar():
            assert len(line) <= game.SIDEBAR_WIDTH
        assert len(played.sidebar()) == game.SIDEBAR_LINES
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
        while played.status == game.PLAYING:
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
    assert played.hp in (game.START_HIT_POINTS - 1, game.START_HIT_POINTS - 2)
    assert played.message == "Nibs hits 1" or played.message == "Nibs hits 2"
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
    played.monsters = [[game.GOBLIN, 5, player_x + 1, player_y]]
    played.step(DOWN)
    assert played.attack == game.START_ATTACK + 1
    # The damage taken is written as a negative number, never as the
    # monster's name beside a number, which could be the player's own hit.
    assert played.message == "sword -1" or played.message == "sword -2"
    assert len(game.wrap(played.message, 7, 6)) <= 2


def test_the_bot_can_win_a_run():
    outcomes = [bot.play(Game(seed), 8000).status for seed in range(10)]
    assert game.WON in outcomes
