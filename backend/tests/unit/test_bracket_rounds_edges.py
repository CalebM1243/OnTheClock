"""The edges of drawing a playoff bracket (issue #2437): a round with an odd number of
games, and a later round with fewer games before it than it needs."""

from __future__ import annotations

from ontheclock.playoffodds.bracket import Game
from ontheclock.playoffodds.rounds import _arranged, _later

SEEDS = {1: 1, 2: 2}


def test_a_round_of_one_game_after_another_of_one_is_still_drawn() -> None:
    final = (Game(1, None),)
    every: list[tuple[Game, ...]] = [(Game(1, 2, 1),), final]
    assert _arranged(every, SEEDS, reseed=False)[-1] == final


def test_a_later_round_with_one_game_before_it_waits_on_one_side() -> None:
    assert _later((Game(1, 2, 1),), reseed=False, rested=False) == (Game(1, None),)
    assert _later((), reseed=False, rested=False) == (Game(None, None),)
