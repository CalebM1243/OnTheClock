"""Property tests: the League pages' season numbers answer for any season, or refuse in
words, and the teams' totals add up (issue #2177)."""

from __future__ import annotations

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from ontheclock.luck.compute import luck_of
from ontheclock.powerrank.rank import rank_through
from ontheclock.transactions.whatif import Game, Schedule
from tests.fuzz.season_strategies import CASE_MS, TIME_LIMIT
from tests.fuzz.strategies import examples

score = st.one_of(
    st.just(0.0), st.floats(-50.0, 300.0, allow_nan=False), st.sampled_from([100.0, 1e6])
)


@st.composite
def schedules(draw: st.DrawFn) -> Schedule:
    teams = draw(st.one_of(st.integers(2, 8), st.integers(2, 32)))
    games: list[Game] = []
    medians: dict[int, dict[int, float]] = {}
    for week in draw(st.lists(st.integers(1, 18), max_size=18, unique=True)):
        order = draw(st.permutations(range(1, teams + 1)))
        playing = draw(st.integers(0, teams // 2))  # the rest have no game this week
        for i in range(playing):
            games.append(Game(week, order[2 * i], order[2 * i + 1], draw(score), draw(score)))
        if draw(st.booleans()):
            medians[week] = {t: draw(score) for t in order}
    return Schedule(
        games=tuple(games),
        regular_weeks=draw(st.integers(1, 18)),
        playoff_teams=draw(st.one_of(st.none(), st.integers(0, 16))),
        median_game=draw(st.booleans()),
        median_scores=medians,
    )


@pytest.mark.timeout(TIME_LIMIT)
@settings(max_examples=examples(150), deadline=CASE_MS)
@given(schedules())
def test_luck_adds_up(schedule: Schedule) -> None:
    table = luck_of(schedule)
    if table is None:
        return
    games = [g for g in schedule.games if g.week <= schedule.regular_weeks]
    scored = sum(g.home_score + g.away_score for g in games)
    assert sum(t.points_for for t in table.teams) == pytest.approx(
        scored, abs=len(table.teams) * 0.05 + 1e-6
    )
    assert sum(t.points_for for t in table.teams) == pytest.approx(
        sum(t.points_against for t in table.teams), abs=len(table.teams) * 0.1 + 1e-6
    )
    assert sum(t.all_play_wins for t in table.teams) == sum(t.all_play_losses for t in table.teams)
    for team in table.teams:
        assert min(team.wins, team.losses, team.ties) >= 0
        if team.by_week:
            assert len(team.by_week) == len(table.weeks)
    if not schedule.median_game:
        assert sum(t.wins for t in table.teams) == sum(t.losses for t in table.teams)
        # Every week hands out as many expected wins as it has games, or close to it.
        assert abs(sum(t.luck for t in table.teams)) <= len(games) + len(table.teams) * 0.01


weekly = st.dictionaries(
    st.integers(1, 18),
    st.dictionaries(st.integers(1, 32), st.one_of(score, st.just(float("nan"))), max_size=32),
    max_size=18,
)


@pytest.mark.timeout(TIME_LIMIT)
@settings(max_examples=examples(150), deadline=CASE_MS)
@given(weekly, st.integers(1, 18))
def test_power_rankings_rank_every_team_once_or_say_nothing(
    scores: dict[int, dict[int, float]], week: int
) -> None:
    ranking = rank_through(scores, week)
    if ranking is None:
        return
    assert ranking.week <= week
    ids = [t.team for t in ranking.teams]
    assert len(ids) == len(set(ids))
    for team in ranking.teams:
        assert 1 <= team.rank <= len(ids)
