"""Property tests: playoff odds for any season are chances, and add up to the places there
are (issue #2177)."""

from __future__ import annotations

import numpy as np
import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from ontheclock.backtest.season import SeasonFormat, round_robin
from ontheclock.domain.models import MAX_PLAYOFF_TEAMS
from ontheclock.playoffodds.weekly import SeasonGames, chances_ahead, odds_after
from tests.fuzz.season_strategies import CASE_MS, TIME_LIMIT
from tests.fuzz.strategies import examples

SIMS = 40


@st.composite
def seasons(draw: st.DrawFn) -> tuple[SeasonGames, int]:
    teams = draw(st.one_of(st.integers(3, 8), st.integers(3, 32)))
    regular = draw(st.integers(1, 17))
    playoff_teams = draw(st.integers(2, min(teams, MAX_PLAYOFF_TEAMS)))
    rounds = int(np.ceil(np.log2(playoff_teams)))
    round_weeks = draw(st.sampled_from([(), (1,) * (rounds - 1) + (2,), (2,) * rounds]))
    divisions: tuple[int | None, ...] = ()
    if draw(st.booleans()):
        divisions = tuple(
            draw(st.lists(st.sampled_from([1, 2, None]), min_size=teams, max_size=teams))
        )
    fmt = SeasonFormat(
        regular_weeks=regular,
        playoff_teams=playoff_teams,
        round_weeks=round_weeks,
        reseed=draw(st.booleans()),
        median_game=draw(st.booleans()),
        divisions=divisions,
    )
    week = draw(st.integers(1, fmt.weeks))
    rng = np.random.default_rng(draw(st.integers(0, 2**32 - 1)))
    level = draw(st.sampled_from([0.0, 1.0, 110.0, 1e6]))
    points = rng.uniform(0.0, level, size=(teams, fmt.weeks))
    points[:, week:] = np.nan  # not played: never read
    opponent = round_robin(teams, regular, rng).copy()
    for w in draw(st.lists(st.integers(0, regular - 1), max_size=4, unique=True)):
        opponent[w] = draw(st.sampled_from([-1, -2]))  # nobody plays, or not known yet
    return SeasonGames(points, opponent, fmt), week


@pytest.mark.timeout(TIME_LIMIT)
@settings(max_examples=examples(150), deadline=CASE_MS)
@given(seasons())
def test_each_team_has_a_chance_and_they_add_up_to_the_places(
    drawn: tuple[SeasonGames, int],
) -> None:
    games, week = drawn
    found = odds_after(games, week, sims=SIMS)
    assert len(found) == games.teams
    for team in found:
        assert 0.0 <= team.playoffs <= 1.0
        assert 0.0 <= team.title <= 1.0
        assert team.title <= team.playoffs + 1e-9
    rounding = games.teams * 1e-4
    assert sum(t.playoffs for t in found) == pytest.approx(games.fmt.playoff_teams, abs=rounding)
    assert sum(t.title for t in found) == pytest.approx(1.0, abs=rounding)


@pytest.mark.timeout(TIME_LIMIT)
@settings(max_examples=examples(150), deadline=CASE_MS)
@given(seasons())
def test_the_games_ahead_have_two_sides_that_sum_to_one(drawn: tuple[SeasonGames, int]) -> None:
    games, week = drawn
    found = {(g.week, g.team): g for g in chances_ahead(games, week)}
    for game in found.values():
        assert 0.0 <= game.chance <= 1.0
        other = found[(game.week, game.opponent)]
        assert other.opponent == game.team
        assert game.chance + other.chance == pytest.approx(1.0, abs=1e-9)
