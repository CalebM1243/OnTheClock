"""The edges of "should I drop A for B?" (issue #2433): the best drop in a league valued by
the guillotine rule, a name given by its words, and a player with no position. Made-up
teams."""

from __future__ import annotations

from dataclasses import replace

import pytest

from ontheclock.waivers.swap import find, swap
from tests.unit.test_waiver_swap import _full, _named


def test_the_best_drops_gain_in_a_knockout_league_is_after_less_before() -> None:
    ctx = replace(_full(), helper=None)
    answer = swap(ctx, ctx.players["rfree"])
    assert answer.drop is not None
    assert answer.drop.player_id == "q2"  # the second quarterback never starts
    # By hand: rfree (16) starts and r2 (14) takes the flex spot from w2 (11), 5 points
    # this week; in each of the three weeks after, 92% of that (the chance to play).
    by_hand = 5.0 + 3 * 5.0 * 0.92
    assert answer.best_drop_gain == pytest.approx(by_hand)
    assert answer.gain == pytest.approx(by_hand)


def test_a_name_with_the_same_words_is_that_player_before_longer_names() -> None:
    players = _named("Sam Smith", "Sam Smithson")
    assert find(players, "smith sam").name == "Sam Smith"


def test_words_too_short_to_search_by_their_start_still_find_the_whole_name() -> None:
    assert find(_named("Bo Li", "Walt Jones"), "li bo").name == "Bo Li"


def test_a_player_of_a_position_the_league_does_not_value_is_not_priced() -> None:
    ctx = _full()
    positions = {pid: pos for pid, pos in ctx.view.positions.items() if pid != "rfree"}
    without = replace(ctx, view=replace(ctx.view, positions=positions))
    answer = swap(without, without.players["rfree"])
    assert answer.reasons == ("We have no position for Player rfree, so we can't value him.",)
    assert answer.gain is None


def test_a_player_whose_own_position_is_unknown_is_not_priced() -> None:
    ctx = _full()
    answer = swap(ctx, replace(ctx.players["rfree"], position=None))
    assert not answer.allowed
    assert "no position" in answer.reasons[0]
    assert answer.gain is None
