"""Property tests: a trade read from either side gives the same answer (issue #2177)."""

from __future__ import annotations

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from ontheclock.trades.analysis import TradeError, analyze_trade
from ontheclock.trades.league import TradeLeague
from ontheclock.trades.sleeper import sleeper_league
from ontheclock.waivers.replay import ReplayError
from tests.fuzz.season_strategies import CASE_MS, ME, TIME_LIMIT, DrawnLeague, leagues
from tests.fuzz.strategies import examples


def league_of(drawn: DrawnLeague) -> TradeLeague:
    return sleeper_league(
        league=drawn.league,
        rosters=drawn.rosters,
        users=drawn.users,
        week=drawn.week,
        players=drawn.players,
        projections_at=None,
        user_id=ME,
    )


@pytest.mark.timeout(TIME_LIMIT)
@settings(max_examples=examples(60), deadline=CASE_MS)
@given(leagues(max_teams=10), st.data())
def test_swapping_the_sides_swaps_the_answer(drawn: DrawnLeague, data: st.DataObject) -> None:
    league = league_of(drawn)
    a, b = data.draw(st.lists(st.sampled_from(league.teams), min_size=2, max_size=2, unique=True))
    gives = [
        data.draw(st.lists(st.sampled_from(t.players), max_size=3, unique=True))
        if t.players
        else []
        for t in (a, b)
    ]
    try:
        one = analyze_trade(league, a.team_id, b.team_id, gives[0], gives[1])
    except (TradeError, ReplayError) as exc:
        with pytest.raises(type(exc)):
            analyze_trade(league, b.team_id, a.team_id, gives[1], gives[0])
        return
    other = analyze_trade(league, b.team_id, a.team_id, gives[1], gives[0])
    assert other.sides == (one.sides[1], one.sides[0])
    assert other.confidence == pytest.approx(one.confidence)
