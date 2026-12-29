"""Property tests: the League pages' season numbers answer for any season, or refuse in
words, and the teams' totals add up (issue #2177)."""

from __future__ import annotations

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from ontheclock.domain.enums import Position, RosterSlot
from ontheclock.luck.compute import Standing, luck_of
from ontheclock.powerrank.rank import rank_through
from ontheclock.story.builtin import chat_of, recap_of
from ontheclock.story.facts import story_of
from ontheclock.transactions.grade import SeasonData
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


records = st.builds(
    Standing,
    wins=st.integers(0, 40),
    losses=st.integers(0, 40),
    ties=st.integers(0, 5),
    points_for=st.one_of(st.none(), st.floats(0.0, 5000.0)),
    points_against=st.one_of(st.none(), st.floats(0.0, 5000.0)),
)


@pytest.mark.timeout(TIME_LIMIT)
@settings(max_examples=examples(100), deadline=CASE_MS)
@given(schedules(), st.data())
def test_the_platforms_standings_are_what_the_table_says(
    schedule: Schedule, data: st.DataObject
) -> None:
    plain = luck_of(schedule)
    if plain is None:
        return
    standings = {t.team: data.draw(records) for t in plain.teams}
    table = luck_of(schedule, standings)
    assert table is not None
    assert sorted(t.team for t in table.teams) == sorted(standings)
    if table.standings_differ:
        for team in table.teams:
            held = standings[team.team]
            assert (team.wins, team.losses, team.ties) == (held.wins, held.losses, held.ties)


@st.composite
def seasons(draw: st.DrawFn) -> tuple[SeasonData, Schedule]:
    """A few finished weeks of a small league: rosters, points and who started."""
    schedule = draw(schedules())
    teams = sorted({t for g in schedule.games for t in (g.home, g.away)})
    weeks = sorted({g.week for g in schedule.games})
    positions = (Position.QB, Position.RB, Position.WR, Position.K)
    mine = {t: [f"{t}-{i}" for i in range(draw(st.integers(0, 4)))] for t in teams}
    everyone = [p for players in mine.values() for p in players]
    of = {p: draw(st.sampled_from(positions)) for p in everyone}
    seats = draw(
        st.lists(st.sampled_from([RosterSlot.QB, RosterSlot.FLEX]), min_size=1, max_size=3)
    )
    data = SeasonData(
        seats=tuple(seats),
        positions=of,
        rosters={w: {t: frozenset(p) for t, p in mine.items()} for w in weeks},
        points={w: {p: draw(score) for p in everyone if draw(st.booleans())} for w in weeks},
        replacement={w: {} for w in weeks},
        starters={w: {t: frozenset(p[: len(seats)]) for t, p in mine.items()} for w in weeks},
    )
    return data, schedule


@pytest.mark.timeout(TIME_LIMIT)
@settings(max_examples=examples(60), deadline=CASE_MS)
@given(seasons(), st.integers(1, 18))
def test_the_week_story_tells_any_finished_week_or_says_nothing(
    drawn: tuple[SeasonData, Schedule], through: int
) -> None:
    data, schedule = drawn
    book = story_of(data, schedule, {}, {}, season=2026, finished_through=through)
    for week, facts in book.weeks.items():
        assert week <= through
        recap_of(facts)
        chat_of(facts)
