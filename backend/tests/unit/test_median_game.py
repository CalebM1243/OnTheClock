"""The League page counts Sleeper's weekly median game (issue #539)."""

from __future__ import annotations

from collections.abc import Sequence

import numpy as np

from ontheclock.api.transactions import LuckOut, WhatIfOut
from ontheclock.inseason.seasons import (
    LeagueKindCode,
    LeagueSeason,
    TeamRecord,
    TeamWeek,
    Week,
)
from ontheclock.luck.compute import LuckTable, luck_of
from ontheclock.playoffodds.weekly import _wins
from ontheclock.transactions.season import sleeper_schedule
from ontheclock.transactions.whatif import (
    Schedule,
    WhatIfBye,
    WhatIfMedian,
    _median,
    schedule_of_weeks,
)

Rows = list[tuple[int, int | None, float | None]]


def _schedule(*weeks: Rows, median: bool = True) -> Schedule:
    return schedule_of_weeks(
        dict(enumerate(weeks, 1)), regular_weeks=14, playoff_teams=2, median_game=median
    )


def _table(schedule: Schedule) -> LuckTable:
    table = luck_of(schedule)
    assert table is not None
    return table


def _records(table: LuckTable) -> dict[int, tuple[int, int, int]]:
    return {t.team: (t.wins, t.losses, t.ties) for t in table.teams}


def _pairs(scores: Sequence[float]) -> Rows:
    return [(i + 1, i // 2 + 1, s) for i, s in enumerate(scores)]


FOUR = [120.0, 110.0, 90.0, 80.0]


def test_two_above_and_two_below_the_median() -> None:
    table = _table(_schedule(_pairs([120.0, 110.0, 90.0, 80.0])))
    # Head to head 1 beats 2 and 3 beats 4; the median (100) adds a win to 1 and 2.
    assert _records(table) == {1: (2, 0, 0), 2: (1, 1, 0), 3: (1, 1, 0), 4: (0, 2, 0)}
    assert table.median_game


def test_a_score_equal_to_the_median_and_an_odd_number_of_teams() -> None:
    rows: Rows = [(1, 1, 120.0), (2, 1, 100.0), (3, None, 80.0)]
    schedule = _schedule(rows)
    assert _records(_table(schedule)) == {1: (2, 0, 0), 2: (0, 1, 1), 3: (0, 1, 0)}
    games = list(schedule.games)
    assert _median(schedule, games) == WhatIfMedian((1,), (WhatIfBye(1, 3, 80.0),))


def test_luck_is_the_same_with_and_without_the_median() -> None:
    third: Rows = [(1, 1, 100.0), (3, 1, 100.0), (2, 2, 101.0), (4, 2, 99.0)]
    weeks = [_pairs(FOUR), _pairs([70.5, 99.25, 99.25, 140.0]), third]
    off = _table(_schedule(*weeks, median=False))
    on = _table(_schedule(*weeks))
    assert not off.median_game
    for before, after in zip(off.teams, on.teams, strict=True):
        assert (after.team, after.luck, after.by_week) == (before.team, before.luck, before.by_week)
        assert (after.all_play_wins, after.all_play_losses) == (
            before.all_play_wins,
            before.all_play_losses,
        )
        assert after.wins + after.losses + after.ties == 2 * len(weeks)
        gained = (after.wins + after.ties / 2) - (before.wins + before.ties / 2)
        assert round(after.expected_wins - before.expected_wins, 2) == gained


def test_a_week_with_a_missing_score_has_no_median() -> None:
    full = _pairs(FOUR)
    part = _pairs([120.0, 110.0, 90.0, 0.0])
    none: Rows = [*full[:3], (4, 2, None)]
    absent = full[:3]
    schedule = _schedule(full, none, absent, part)
    assert list(schedule.median_scores) == [1]
    assert _records(_table(schedule))[1] == (5, 0, 0)  # 4 games and one median win


def test_the_records_agree_with_the_playoff_odds() -> None:
    rng = np.random.default_rng(539)
    teams, weeks = 7, 9
    points = rng.integers(90, 100, size=(teams, weeks)).astype(float)  # many level scores
    rows: list[Rows] = []
    opponent = np.full((weeks, teams), -1, dtype=np.int64)
    for week in range(weeks):
        order = rng.permutation(teams)
        matchup: list[int | None] = [None] * teams
        for game, (a, b) in enumerate(order[: teams - 1].reshape(-1, 2)):
            matchup[a] = matchup[b] = game + 1
            opponent[week, a], opponent[week, b] = b, a
        rows.append([(t + 1, matchup[t], float(points[t, week])) for t in range(teams)])
    odds = _wins(points[None], opponent[None], True)[0]
    records = {t.team: t.wins + t.ties / 2 for t in _table(_schedule(*rows)).teams}
    assert records == {t + 1: odds[t] for t in range(teams)}


def test_a_zero_counts_once_a_later_week_has_been_played() -> None:
    zero = _pairs([120.0, 110.0, 90.0, 0.0])
    unplayed = _pairs([0.0, 0.0, 0.0, 0.0])
    assert list(_schedule(zero, _pairs(FOUR), unplayed).median_scores) == [1, 2]
    assert list(_schedule(zero, unplayed).median_scores) == []  # it may still be going


def test_a_median_league_starts_at_its_start_week() -> None:
    late = {"league_average_match": 1.0, "start_week": 2.0}
    assert sleeper_schedule(_season(late)).games == ()


def _season(settings: dict[str, float]) -> LeagueSeason:
    teams = tuple(
        TeamWeek(roster_id=team, matchup_id=matchup, points=points)
        for team, matchup, points in _pairs([120.0, 110.0, 90.0, 80.0])
    )
    return LeagueSeason(
        league_hash="x",
        season="2025",
        kind=LeagueKindCode.REDRAFT,
        teams=4,
        roster_positions=("QB",),
        scoring={},
        settings=settings,
        rosters=tuple(TeamRecord(roster_id=i) for i in range(1, 5)),
        weeks=(Week(week=1, teams=teams),),
    )


def test_the_setting_comes_from_the_league() -> None:
    assert sleeper_schedule(_season({"league_average_match": 1.0})).median_game
    for settings in ({}, {"league_average_match": 0.0}):
        schedule = sleeper_schedule(_season(settings))
        assert not schedule.median_game
        assert schedule.median_scores == {}


def test_a_league_without_the_median_gets_the_answer_it_got_before() -> None:
    table = _table(_schedule(_pairs([120.0, 110.0, 90.0, 80.0]), median=False))
    assert "medianGame" not in LuckOut.of(table).model_dump(by_alias=True)
    on = _table(_schedule(_pairs([120.0, 110.0, 90.0, 80.0])))
    assert LuckOut.of(on).model_dump(by_alias=True)["medianGame"] is True
    plain = WhatIfOut(teams=[], trades=[], games=[], cells=[], regular_weeks=14, playoff_teams=None)
    assert "median" not in plain.model_dump()


def test_a_league_with_playoffs_switched_off_has_no_playoff_places() -> None:
    # Sleeper keeps playoff_teams when a commissioner sets the start week to 0.
    off = _season({"playoff_week_start": 0, "playoff_teams": 8})
    assert sleeper_schedule(off).playoff_teams is None
    on = _season({"playoff_week_start": 15, "playoff_teams": 4})
    assert sleeper_schedule(on).playoff_teams == 4
