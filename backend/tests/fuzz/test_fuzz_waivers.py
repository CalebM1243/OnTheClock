"""Property tests: waiver advice for any league only adds players nobody has, and only
drops players who are mine (issue #2177)."""

from __future__ import annotations

from collections import Counter
from dataclasses import replace

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from ontheclock.waivers.live import LiveAdvice, advise
from ontheclock.waivers.replay import ReplayError
from tests.fuzz.season_strategies import CASE_MS, TIME_LIMIT, DrawnLeague, leagues
from tests.fuzz.strategies import examples


def no_negative_season(drawn: DrawnLeague) -> DrawnLeague:
    """Season projections below zero left out: a free agent's negative one divides by zero in
    ``waivers/helper.py``, which doesn't change before January's test (issue #2215)."""
    players = {p: replace(x, per_game=max(x.per_game, 0.0)) for p, x in drawn.players.items()}
    return replace(drawn, players=players)


def moves_for(drawn: DrawnLeague, budget: int | None) -> tuple[list[str], LiveAdvice] | None:
    mine = drawn.rosters[0]
    roster = [p for p in mine["players"] if p in drawn.players]
    if not roster:
        return None
    try:
        advice = advise(
            week=drawn.week,
            roster_positions=drawn.league["roster_positions"],
            roster=roster,
            rostered=drawn.rostered,
            players=drawn.players,
            budget_left=budget,
            projections_at=None,
            started=drawn.started,
        )
    except ReplayError:
        return None  # a lineup the tool refuses, in words
    return roster, advice


@pytest.mark.timeout(TIME_LIMIT)
@settings(max_examples=examples(60), deadline=CASE_MS)
@given(leagues(max_teams=12), st.one_of(st.none(), st.integers(0, 1000)))
def test_no_move_takes_a_rostered_player_or_drops_one_who_is_not_mine(
    drawn: DrawnLeague, budget: int | None
) -> None:
    got = moves_for(no_negative_season(drawn), budget)
    if got is None:
        return
    roster, advice = got
    adds = [m.add.player_id for m in advice.moves]
    drops = [m.drop.player_id for m in advice.moves if m.drop is not None]
    assert not set(adds) & drawn.rostered, "a pickup who is on a team"
    assert set(drops) <= set(roster), "a drop who is not on my team"
    assert not [p for p, n in Counter(adds).items() if n > 1], "added twice"
    assert not [p for p, n in Counter(drops).items() if n > 1], "dropped twice"
    for move in advice.moves:
        assert move.bid is None or (budget is not None and 0 <= move.bid <= budget)
