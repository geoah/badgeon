#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.14"
# dependencies = []
# ///
"""Play many runs with the scripted player and print how they ended.

The balance of the game is judged against these numbers, by how often the
player, which knows where everything lies but fights recklessly, wins:

    uv run tools/simulate.py [runs]
"""

import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent / "src"))
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))

import bot
from game import LOST, PLAYING, WON, Game

MAXIMUM_TURNS = 5000


def main():
    runs = int(sys.argv[1]) if len(sys.argv) > 1 else 100
    outcomes = [0, 0, 0]
    deaths_by_depth = {}
    turns_in_wins = 0
    for seed in range(1, runs + 1):
        game = bot.play(Game(seed), MAXIMUM_TURNS)
        outcomes[game.status] += 1
        if game.status == LOST:
            deaths_by_depth[game.depth] = deaths_by_depth.get(game.depth, 0) + 1
        elif game.status == WON:
            turns_in_wins += game.turns
    wins = outcomes[WON]
    print(f"of {runs} runs: {wins} won, {outcomes[LOST]} died, {outcomes[PLAYING]} unfinished")
    print(f"deaths by depth: {sorted(deaths_by_depth.items())}")
    print(f"average turns in the wins: {turns_in_wins / max(1, wins):.0f}")


main()
