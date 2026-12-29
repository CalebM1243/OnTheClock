"""A platform-free season as grading input: replacement level, moves and the schedule."""

from __future__ import annotations

from typing import Any

import pytest

from ontheclock.domain.enums import Position
from ontheclock.inseason.seasons import (
    LeagueKindCode,
    LeagueSeason,
    TeamRecord,
    TeamWeek,
    Transaction,
    TransactionStatus,
    TransactionType,
    Week,
)
from ontheclock.luck.compute import luck_of
from ontheclock.transactions.grade import MoveKind, Side
from ontheclock.transactions.season import (
    MIN_BENCH_SAMPLES,
    replacement_level,
    season_input,
    sleeper_schedule,
)

RB = Position.RB
Teams = list[tuple[set[str], dict[str, float]]]


def _season(weeks: list[Week], **settings: float) -> LeagueSeason:
    return LeagueSeason(
        league_hash="h",
        season="2026",
        kind=LeagueKindCode.REDRAFT,
        teams=2,
        roster_positions=("RB", "BN"),
        scoring={},
        settings=settings,
        rosters=(TeamRecord(roster_id=1), TeamRecord(roster_id=2)),
        weeks=tuple(weeks),
    )


def _tx(
    kind: TransactionType, adds: dict[str, int], drops: dict[str, int], **more: Any
) -> Transaction:
    fields: dict[str, Any] = {
        "type": kind,
        "status": TransactionStatus.COMPLETE,
        "week": 2,
        "adds": adds,
        "drops": drops,
    }
    return Transaction(**(fields | more))


def _moves(*txs: Transaction) -> list[Any]:
    week = Week(week=1, teams=(TeamWeek(roster_id=1, starters=("a",), players=("a",)),),
                transactions=txs)  # fmt: skip
    return season_input(_season([week]), {"a": RB})[1]


# ------------------------------------------------------------------ replacement level


def test_replacement_is_the_lower_quartile_of_bench_points() -> None:
    teams: Teams = [
        ({"s1"}, {"s1": 30.0, "b1": 2.0, "b2": 4.0}),
        ({"s2"}, {"s2": 25.0, "b3": 6.0, "b4": 8.0}),
    ]
    positions = {p: RB for p in ("s1", "s2", "b1", "b2", "b3", "b4")}
    # Bench 2, 4, 6, 8 (the starters left out): inclusive lower quartile 2 + 0.75 x 2.
    assert replacement_level(teams, positions) == {RB: 3.5}


def test_replacement_needs_enough_bench_samples() -> None:
    assert MIN_BENCH_SAMPLES == 4
    positions = {f"b{i}": RB for i in range(4)}
    three: Teams = [(set(), {"b0": 2.0, "b1": 4.0, "b2": 6.0})]
    assert replacement_level(three, positions) == {}
    four: Teams = [(set(), {"b0": 2.0, "b1": 4.0, "b2": 6.0, "b3": 8.0})]
    assert replacement_level(four, positions) == {RB: 3.5}


def test_replacement_skips_zeros_and_unknown_positions_and_never_goes_negative() -> None:
    positions = {f"b{i}": RB for i in range(6)}
    # The zeros (did not play) and the unmapped player don't count: three samples left.
    sparse: Teams = [(set(), {"b0": 0.0, "b1": 0.0, "b2": 5.0, "b3": 6.0, "b4": 7.0, "idp": 9.0})]
    assert replacement_level(sparse, positions) == {}
    negative: Teams = [(set(), {"b0": -8.0, "b1": -6.0, "b2": -4.0, "b3": -2.0})]
    assert replacement_level(negative, positions) == {RB: 0.0}


# ------------------------------------------------------------------------ moves


def test_a_trade_becomes_two_sides() -> None:
    trade = _tx(TransactionType.TRADE, {"a": 1, "b": 2}, {"a": 2, "b": 1})
    (move,) = _moves(trade)
    assert (move.kind, move.week) == (MoveKind.TRADE, 2)
    assert move.sides == (
        Side(1, frozenset({"a"}), frozenset({"b"})),
        Side(2, frozenset({"b"}), frozenset({"a"})),
    )


def test_a_waiver_and_a_free_agent_become_one_side() -> None:
    claim = _tx(TransactionType.WAIVER, {"a": 1}, {"b": 1})
    add = _tx(TransactionType.FREE_AGENT, {}, {"c": 2})
    waiver, free = _moves(claim, add)
    assert (waiver.kind, waiver.sides) == (
        MoveKind.WAIVER,
        (Side(1, frozenset({"a"}), frozenset({"b"})),),
    )
    assert (free.kind, free.sides) == (
        MoveKind.FREE_AGENT,
        (Side(2, frozenset(), frozenset({"c"})),),
    )


@pytest.mark.parametrize(
    "tx",
    [
        _tx(TransactionType.WAIVER, {"a": 1}, {}, status=TransactionStatus.FAILED),
        _tx(TransactionType.COMMISSIONER, {"a": 1}, {}),
        _tx(TransactionType.WAIVER, {}, {}),  # nothing moved
        _tx(TransactionType.TRADE, {"a": 1}, {"b": 1}),  # a trade with one team
        _tx(TransactionType.TRADE, {"a": 1, "b": 2, "c": 3}, {}),  # three teams
        _tx(TransactionType.WAIVER, {"a": 1}, {"b": 2}),  # a claim across two teams
    ],
    ids=["failed", "commissioner", "empty", "one-team trade", "three-team trade", "two-team claim"],
)
def test_moves_that_cannot_be_graded_are_left_out(tx: Transaction) -> None:
    assert _moves(tx) == []


# ----------------------------------------------------------------- season input


def test_season_input_skips_unplayed_weeks_and_empty_starting_slots() -> None:
    played = Week(
        week=1,
        teams=(
            TeamWeek(roster_id=1, starters=("a", "0"), players=("a", "b"),
                     player_points={"a": 10.0, "b": 3.0}),
            TeamWeek(roster_id=2, starters=("0",), players=("c",), player_points={"c": 1.0}),
        ),
    )  # fmt: skip
    unplayed = Week(week=2, teams=(TeamWeek(roster_id=1, starters=("0", "0"), players=("a",)),))
    data, _ = season_input(_season([played, unplayed]), {"a": RB, "b": RB})
    assert data.weeks == [1]
    # Team 2 started nobody: it hasn't played, so it is not in the week.
    assert data.rosters[1] == {1: frozenset({"a", "b"})}
    assert data.starters[1] == {1: frozenset({"a"})}
    assert data.points[1] == {"a": 10.0, "b": 3.0}
    assert data.replacement[1] == {}  # one bench sample only


# --------------------------------------------------------------------- schedule


def _games_season(**settings: float) -> LeagueSeason:
    week = Week(
        week=1,
        teams=(
            TeamWeek(roster_id=1, matchup_id=1, points=10.0, starters=("a",)),
            TeamWeek(roster_id=2, matchup_id=1, points=12.0, starters=("b",)),
        ),
    )
    return _season([week], **settings)


@pytest.mark.parametrize(
    ("settings", "regular", "playoff_teams"),
    [
        ({"playoff_week_start": 15, "playoff_teams": 6}, 14, 6),
        ({"playoff_week_start": 2, "playoff_teams": 1}, 1, 1),
        ({"playoff_week_start": 1, "playoff_teams": 0}, 14, None),  # unset: the default
        ({}, 14, None),
        ({"playoff_week_start": 0, "playoff_teams": 6}, 18, 6),  # no playoffs
    ],
)
def test_the_sleeper_schedule_splits_off_the_playoffs(
    settings: dict[str, float], regular: int, playoff_teams: int | None
) -> None:
    schedule = sleeper_schedule(_games_season(**settings))
    assert (schedule.regular_weeks, schedule.playoff_teams) == (regular, playoff_teams)
    assert [(g.week, g.home, g.away, g.home_score, g.away_score) for g in schedule.games] == [
        (1, 1, 2, 10.0, 12.0)
    ]


def test_a_league_without_playoffs_counts_every_week() -> None:
    """A real median league with ``playoff_week_start`` 0 had played 15 weeks; only 14
    were counted, so no team's record or points matched Sleeper's."""
    weeks = [
        Week(
            week=number,
            teams=(
                TeamWeek(roster_id=1, matchup_id=1, points=10.0, starters=("a",)),
                TeamWeek(roster_id=2, matchup_id=1, points=12.0, starters=("b",)),
            ),
        )
        for number in range(1, 16)
    ]
    schedule = sleeper_schedule(_season(weeks, playoff_week_start=0))
    table = luck_of(schedule)
    assert table is not None
    assert table.weeks == tuple(range(1, 16))
    assert {t.team: (t.wins, t.points_for) for t in table.teams} == {1: (0, 150.0), 2: (15, 180.0)}


def _scored(number: int, points: tuple[float, float, float, float]) -> Week:
    return Week(
        week=number,
        teams=tuple(
            TeamWeek(
                roster_id=team,
                matchup_id=(team + 1) // 2,
                points=points[team - 1],
                starters=(f"p{team}",) if points[team - 1] else (),
            )
            for team in range(1, 5)
        ),
    )


def test_a_game_of_two_empty_teams_is_a_tie_as_in_sleepers_standings() -> None:
    weeks = [_scored(1, (90.0, 80.0, 70.0, 60.0)), _scored(2, (90.0, 80.0, 0.0, 0.0))]
    table = luck_of(sleeper_schedule(_season(weeks, playoff_week_start=15)))
    assert table is not None
    records = {t.team: (t.wins, t.losses, t.ties) for t in table.teams}
    assert records == {1: (2, 0, 0), 2: (0, 2, 0), 3: (1, 0, 1), 4: (0, 1, 1)}
    unplayed = [*weeks, _scored(3, (0.0, 0.0, 0.0, 0.0))]
    assert {g.week for g in sleeper_schedule(_season(unplayed)).games} == {1, 2}


def test_a_zero_in_the_last_week_leaves_the_median_game_in() -> None:
    weeks = [_scored(1, (90.0, 80.0, 70.0, 0.0))]
    schedule = sleeper_schedule(_season(weeks, playoff_week_start=15, league_average_match=1))
    table = luck_of(schedule)
    assert table is not None
    records = {t.team: (t.wins, t.losses, t.ties) for t in table.teams}
    assert records == {1: (2, 0, 0), 2: (1, 1, 0), 3: (1, 1, 0), 4: (0, 2, 0)}


def test_weeks_before_the_league_began_are_not_the_leagues() -> None:
    """Sleeper scores some leagues' weeks before ``start_week`` and counts none of them."""
    weeks = [
        Week(
            week=n,
            teams=(TeamWeek(roster_id=1, starters=("a",), players=("a",), points=90.0,
                            player_points={"a": 90.0}),),
        )
        for n in (7, 8, 9)
    ]  # fmt: skip
    data, _ = season_input(_season(weeks, start_week=8), {"a": RB})
    assert data.weeks == [8, 9]
    assert data.first_week == 8
    assert season_input(_season(weeks), {"a": RB})[0].weeks == [7, 8, 9]


def test_a_starter_who_is_not_on_the_team_is_not_counted_for_it() -> None:
    """A real week listed one team's starter on another's roster: Sleeper gave the first
    nothing for him, so the other's points for him are not the first's."""
    teams = (
        TeamWeek(roster_id=1, starters=("a", "gone"), players=("a",), points=10.0,
                 player_points={"a": 10.0}),
        TeamWeek(roster_id=2, starters=("gone",), players=("gone",), points=8.4,
                 player_points={"gone": 8.4}),
    )  # fmt: skip
    data, _ = season_input(_season([Week(week=1, teams=teams)]), {"a": RB, "gone": RB})
    assert data.starters[1] == {1: {"a"}, 2: {"gone"}}
