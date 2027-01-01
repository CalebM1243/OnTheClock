"""ESPN leagues whose regular-season matchups last two weeks (issue #1263)."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

import pytest
from fastapi import HTTPException
from pydantic import ValidationError

from ontheclock.api.playoff_odds import espn_report
from ontheclock.api.story import TWO_WEEK_RECAP, choose
from ontheclock.api.transactions import _grade
from ontheclock.transactions.espn import (
    EspnHistorySnapshot,
    espn_by_record,
    espn_schedule,
    league_last_week,
)

SPANS = {"1": [1, 2], "2": [3, 4]}
WEEK = {1: 50.0, 2: 45.0, 3: 40.0, 4: 35.0}
GAMES = [(1, 1, 2, 100.0, 90.0), (1, 3, 4, 80.0, 70.0),
         (2, 1, 3, 100.0, 80.0), (2, 2, 4, 90.0, 70.0)]  # fmt: skip


def _snapshot(
    weeks: dict[int, dict[int, float]],
    games: list[tuple[int, int, int, float, float]],
    **more: Any,
) -> EspnHistorySnapshot:
    def side(team: int, points: float) -> dict[str, Any]:
        starter, bench = team * 10 + 1, team * 10 + 2
        return {"id": team, "players": [starter, bench], "starters": [starter],
                "points": {str(starter): points, str(bench): 1.0}}  # fmt: skip

    return EspnHistorySnapshot.model_validate({
        "season": 2025, "lineupSlotCounts": {"2": 1, "20": 1},
        "weeks": [{"week": w, "teams": [side(t, p) for t, p in scores.items()]}
                  for w, scores in weeks.items()],
        "moves": [], "regularWeeks": 2, "playoffTeams": 2,
        "players": [{"id": t * 10 + n, "fullName": f"P{t}{n}", "defaultPositionId": 2}
                    for t in (1, 2, 3, 4) for n in (1, 2)],
        "games": [{"week": w, "home": h, "away": a, "homeScore": hs, "awayScore": as_}
                  for w, h, a, hs, as_ in games],
        "matchupWeeks": SPANS,
        **more,
    })  # fmt: skip


async def test_lineup_regret_covers_the_whole_regular_season() -> None:
    graded = await _grade(
        _snapshot({w: WEEK for w in (1, 2, 3, 4)}, GAMES), datetime.now(UTC), None
    )
    assert graded.card.regret is not None
    assert graded.card.regret.weeks == 4
    one = next(t for t in graded.card.regret.teams if t.team == 1)
    assert {w.week: w.opponent for w in one.weeks} == {1: 2, 2: 2, 3: 3, 4: 3}


async def test_there_is_no_week_recap_and_the_answer_says_why() -> None:
    graded = await _grade(
        _snapshot({w: WEEK for w in (1, 2, 3, 4)}, GAMES), datetime.now(UTC), None
    )
    assert graded.card.story is None
    with pytest.raises(HTTPException) as said:
        choose(graded.card, None)
    assert (said.value.status_code, said.value.detail) == (409, TWO_WEEK_RECAP)
    # The page shows the sentence by its start (clients/src/league/season-over.ts).
    assert TWO_WEEK_RECAP.startswith("The recap covers one week")


async def test_a_bench_costs_a_matchup_once_and_only_over_all_its_weeks() -> None:
    # Team 1's bench man scores 30 in each week of matchup 1: with him it wins that
    # matchup (starters 10 a week against 25), and the loss is counted once.
    snapshot = _snapshot(
        {w: {1: 10.0, 2: 25.0, 3: 5.0, 4: 5.0} for w in (1, 2, 3, 4)},
        [(1, 1, 2, 20.0, 50.0), (2, 1, 3, 20.0, 10.0)],
    )
    weeks = [
        week.model_copy(
            update={
                "teams": [
                    team.model_copy(update={"points": {**team.points, "12": 30.0}})
                    if team.id == 1
                    else team
                    for team in week.teams
                ]
            }
        )
        for week in snapshot.weeks
    ]
    graded = await _grade(snapshot.model_copy(update={"weeks": weeks}), datetime.now(UTC), None)
    assert graded.card.regret is not None
    one = next(t for t in graded.card.regret.teams if t.team == 1)
    assert [w.week for w in one.weeks if w.lost_win] == [1]


async def test_a_trade_moves_the_matchup_that_holds_its_weeks() -> None:
    # Team 1 traded its man (team 2's after) before week 3: weeks 3 and 4 are matchup 2.
    def week(one: int, two: int) -> dict[str, Any]:
        def side(team: int, player: int, points: float) -> dict[str, Any]:
            return {"id": team, "players": [player], "starters": [player],
                    "points": {str(player): points}}  # fmt: skip

        return {"teams": [side(1, one, 30.0 if one == 21 else 10.0),
                          side(2, two, 30.0 if two == 21 else 10.0)]}  # fmt: skip

    history = _snapshot({1: WEEK}, [(1, 1, 2, 20.0, 60.0), (2, 1, 2, 60.0, 20.0)]).model_dump(
        by_alias=True
    )
    history["weeks"] = [
        {"week": n, **week(*men)}
        for n, men in ((1, (11, 21)), (2, (11, 21)), (3, (21, 11)), (4, (21, 11)))
    ]
    history["moves"] = [
        {"kind": "trade", "week": 3, "sides": [{"team": 1, "gets": [21], "gives": [11]},
                                               {"team": 2, "gets": [11], "gives": [21]}]}
    ]  # fmt: skip
    graded = await _grade(EspnHistorySnapshot.model_validate(history), datetime.now(UTC), None)
    what = graded.card.whatif
    assert what is not None
    cells = {(c.team, c.week): c.effects for c in what.cells}
    assert set(cells) == {(1, 2), (2, 2)}
    assert cells[(1, 2)] == (0.0, -40.0)


def test_a_matchup_half_played_is_not_a_result() -> None:
    games = [*GAMES, (3, 1, 4, 40.0, 30.0)]
    snapshot = _snapshot({w: WEEK for w in range(1, 6)}, games, matchupWeeks=SPANS | {"3": [5, 6]})
    assert {g.week for g in espn_schedule(snapshot).games} == {1, 2}


async def test_power_rankings_mark_week_five_onward_as_playoffs() -> None:
    graded = await _grade(
        _snapshot({w: WEEK for w in (1, 2, 3, 4)}, GAMES), datetime.now(UTC), None
    )
    assert graded.weeks.regular_weeks == 4


@pytest.mark.parametrize(
    "spans",
    [
        {"1": [1, 2], "2": [2, 3]},
        {"1": [1, 19]},
        {"1": []},
        {str(n): [n] for n in range(1, 30)},
    ],
)
def test_a_calendar_that_makes_no_sense_is_refused(spans: dict[str, list[int]]) -> None:
    with pytest.raises(ValidationError):
        _snapshot({1: WEEK}, [], matchupWeeks=spans)


def test_playoff_odds_give_no_numbers_for_two_week_matchups_and_say_so() -> None:
    snapshot = _snapshot({w: WEEK for w in (1, 2)}, GAMES[:2])
    report = espn_report(snapshot, datetime.now(UTC))
    assert report is not None
    assert report.weeks == ()
    assert report.teams == ()
    # Two-week playoff rounds alone leave the odds as they are.
    long_playoffs = _snapshot({1: WEEK}, GAMES[:2], matchupWeeks={"1": [1], "2": [2], "3": [3, 4]})
    kept = espn_report(long_playoffs, datetime.now(UTC))
    assert kept is not None
    assert kept.weeks == (1,)


def test_a_median_score_covers_every_week_of_the_matchup() -> None:
    # Teams 3 and 4 have a bye in matchup 1; team 1's listed score beats its starters' sum.
    snapshot = _snapshot({w: WEEK for w in (1, 2)}, [(1, 1, 2, 101.0, 89.0)], medianGame=True)
    scores = espn_schedule(snapshot).median_scores[1]
    assert (scores[3], scores[4]) == (80.0, 70.0)
    assert (scores[1], scores[2]) == (101.0, 89.0)


@pytest.mark.parametrize(
    ("divisions", "by_record"), [((0, 0), True), ((0, 1), False), ((None, None), False)]
)
def test_the_record_alone_decides_only_when_all_teams_share_a_division(
    divisions: tuple[int | None, int | None], by_record: bool
) -> None:
    teams = [
        {"id": i, "name": f"T{i}"} | ({} if d is None else {"division": d})
        for i, d in enumerate(divisions, 1)
    ]
    assert espn_by_record(_snapshot({1: WEEK}, [], teams=teams)) is by_record


def test_the_league_ends_after_the_last_week_of_the_last_regular_matchup() -> None:
    assert league_last_week(_snapshot({1: WEEK}, [])) == 5


def _bench_wins(missing: int | None = None) -> EspnHistorySnapshot:
    """Team 1's bench man would win it matchup 1; ``missing``: a week without its rival."""
    snapshot = _snapshot(
        {w: {1: 10.0, 2: 25.0, 3: 5.0, 4: 5.0} for w in (1, 2, 3, 4)},
        [(1, 1, 2, 20.0, 50.0), (2, 1, 3, 20.0, 10.0)],
    )
    weeks = []
    for week in snapshot.weeks:
        teams = [
            t.model_copy(update={"points": {**t.points, "12": 30.0}}) if t.id == 1 else t
            for t in week.teams
            if not (t.id == 2 and week.week == missing)
        ]
        weeks.append(week.model_copy(update={"teams": teams}))
    return snapshot.model_copy(update={"weeks": weeks})


async def test_the_top_blunders_call_a_matchup_lost_only_once() -> None:
    graded = await _grade(_bench_wins(), datetime.now(UTC), None)
    assert graded.card.regret is not None
    lost = [b.week for b in graded.card.regret.blunders if b.team == 1 and b.lost_win]
    assert lost == [1]


async def test_a_matchup_with_a_week_missing_is_not_judged() -> None:
    graded = await _grade(_bench_wins(missing=2), datetime.now(UTC), None)
    assert graded.card.regret is not None
    one = next(t for t in graded.card.regret.teams if t.team == 1)
    assert not any(w.lost_win for w in one.weeks if w.week in (1, 2))


async def test_a_trade_is_not_undone_in_a_week_before_it_was_made() -> None:
    # Both in matchup 2: team 1 swaps 11 for 21 before week 3, then 31 for 41 before week 4.
    points = {11: 10.0, 21: 30.0, 31: 50.0, 41: 10.0}
    rosters = [(11, 21, 31, 41), (11, 21, 31, 41), (21, 11, 31, 41), (41, 11, 21, 31)]
    history = _snapshot({1: WEEK}, [(1, 1, 2, 20.0, 60.0), (2, 1, 2, 60.0, 20.0)]).model_dump(
        by_alias=True
    )
    history["weeks"] = [
        {"week": n, "teams": [
            {"id": team, "players": [man], "starters": [man], "points": {str(man): points[man]}}
            for team, man in enumerate(men, start=1)
        ]}
        for n, men in enumerate(rosters, start=1)
    ]  # fmt: skip
    history["moves"] = [
        {"kind": "trade", "week": 3, "sides": [{"team": 1, "gets": [21], "gives": [11]},
                                               {"team": 2, "gets": [11], "gives": [21]}]},
        {"kind": "trade", "week": 4, "sides": [{"team": 1, "gets": [41], "gives": [31]},
                                               {"team": 4, "gets": [31], "gives": [41]}]},
    ]  # fmt: skip
    graded = await _grade(EspnHistorySnapshot.model_validate(history), datetime.now(UTC), None)
    what = graded.card.whatif
    assert what is not None
    cell = next(c for c in what.cells if (c.team, c.week) == (1, 2))
    assert cell.effects[1] == -20.0
    assert cell.effects[2] == 40.0
