"""An ESPN league whose playoff matchups last two weeks has a Week recap in every week
(issue #1931): ESPN's totals are told week by week from what the starters scored."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

import pytest
from fastapi import HTTPException

from ontheclock.api.story import TWO_WEEK_RECAP, WeekStory, choose
from ontheclock.api.transactions import _grade, _Graded
from ontheclock.story.facts import GameFacts, StoryBook
from ontheclock.story.last_week import LastWeek, last_week_of
from ontheclock.transactions.espn import (
    EspnHistorySnapshot,
    espn_input,
    espn_schedule,
    espn_story_schedule,
)
from ontheclock.waivers.matchup import Game, WeekLines

SEMI, FINAL = (15, 16), (17, 18)
SPANS = {**{str(w): [w] for w in range(1, 15)}, "15": list(SEMI), "16": list(FINAL)}
POINTS = {1: 100.0, 2: 90.0, 3: 80.0, 4: 70.0}
"""What each team's one starter scores in a week, unless a test says otherwise."""


def _snapshot(
    last_week: int = 18,
    points: dict[tuple[int, int], float] | None = None,
    totals: dict[tuple[int, int], float] | None = None,
    spans: dict[str, list[int]] = SPANS,
) -> EspnHistorySnapshot:
    """Four teams, 14 weeks and two playoff rounds of two weeks: 1 beats 4 and 2 beats 3,
    then 1 beats 2 in the bracket's final. ``points``: (week, team) -> the starter's score.
    ``totals``: (period, team) -> ESPN's total, where it isn't the sum of those."""
    scored = {(w, t): POINTS[t] + w / 10 for w in range(1, 19) for t in POINTS}
    scored.update(points or {})

    def side(week: int, team: int) -> dict[str, Any]:
        starter, bench = team * 10 + 1, team * 10 + 2
        return {"id": team, "players": [starter, bench], "starters": [starter],
                "points": {str(starter): scored[week, team], str(bench): 1.0}}  # fmt: skip

    def total(period: int, team: int) -> float:
        weeks = spans.get(str(period), [period])
        summed = round(sum(scored[w, team] for w in weeks if w <= last_week), 2)
        return (totals or {}).get((period, team), summed)

    pairs = [(p, 1, 2) for p in range(1, 15)] + [(p, 3, 4) for p in range(1, 15)]
    pairs += [(15, 1, 4), (15, 2, 3), (16, 1, 2), (16, 4, 3)]
    games = [
        {"week": p, "home": h, "away": a, "homeScore": total(p, h), "awayScore": total(p, a)}
        for p, h, a in pairs
        if spans.get(str(p), [p])[0] <= last_week
    ]
    return EspnHistorySnapshot.model_validate({
        "season": 2025, "lineupSlotCounts": {"2": 1, "20": 1},
        "weeks": [{"week": w, "teams": [side(w, t) for t in POINTS]}
                  for w in range(1, last_week + 1)],
        "moves": [], "regularWeeks": 14, "playoffTeams": 4,
        "players": [{"id": t * 10 + n, "fullName": f"P{t}{n}", "defaultPositionId": 2}
                    for t in POINTS for n in (1, 2)],
        "games": games,
        "bracket": [{"week": 15, "home": 1, "away": 4, "winner": "HOME"},
                    {"week": 15, "home": 2, "away": 3, "winner": "HOME"},
                    {"week": 16, "home": 1, "away": 2, "winner": "HOME"}],
        "matchupWeeks": spans,
    })  # fmt: skip


async def _graded(snapshot: EspnHistorySnapshot) -> _Graded:
    return await _grade(snapshot, datetime.now(UTC), None)


async def _book(snapshot: EspnHistorySnapshot) -> StoryBook:
    story = (await _graded(snapshot)).card.story
    assert story is not None
    return story


def _game(book: StoryBook, week: int, a: int, b: int) -> GameFacts:
    (game,) = [g for g in book.weeks[week].games if {g.first.team, g.second.team} == {a, b}]
    return game


async def test_every_week_of_the_season_has_a_recap() -> None:
    graded = await _graded(_snapshot())
    book = graded.card.story
    assert book is not None
    assert book.finished == list(range(1, 19))
    assert choose(graded.card, None).week == 18
    for week in book.finished:
        answer = WeekStory.of(choose(graded.card, week), book, None, None)
        assert answer.week == week


async def test_a_regular_week_is_told_as_one_game() -> None:
    game = _game(await _book(_snapshot()), 3, 1, 2)
    assert (game.half, game.winner, game.first.points) == (None, 1, 100.3)


async def test_the_first_half_of_a_semifinal_has_no_winner() -> None:
    book = await _book(_snapshot(last_week=15))
    game = _game(book, 15, 1, 4)
    assert (game.half, game.winner, game.first.points, game.second.points) == (1, None, 101.5, 71.5)
    nxt = {(g.first, g.second) for g in book.weeks[15].next_games}
    assert (1, 4) in nxt


async def test_the_second_half_of_a_semifinal_is_decided_by_both_weeks() -> None:
    # Team 4 wins the second week by less than it lost the first.
    game = _game(await _book(_snapshot(points={(16, 4): 110.0})), 16, 1, 4)
    assert (game.half, game.winner, game.total_first, game.total_second) == (2, 1, 203.1, 181.5)
    assert (game.first.points, game.second.points) == (101.6, 110.0)
    assert not game.unsure


async def test_the_final_names_the_champion_of_espns_bracket() -> None:
    snapshot = _snapshot()
    game = _game(await _book(snapshot), 18, 1, 2)
    assert snapshot.bracket[-1].winner == "HOME"
    assert game.winner == snapshot.bracket[-1].home
    assert game.half == 2


@pytest.mark.parametrize("off", [0.1, -0.1])
async def test_totals_a_tenth_apart_are_the_same(off: float) -> None:
    exact = round(101.5 + 101.6, 2)
    book = await _book(_snapshot(totals={(15, 1): round(exact + off, 2)}))
    assert not _game(book, 16, 1, 4).unsure


async def test_a_total_corrected_by_hand_decides_and_no_week_is_judged() -> None:
    # ESPN gives the game to team 4, whose starters scored less in both weeks.
    graded = await _graded(_snapshot(totals={(15, 4): 250.0}))
    book = graded.card.story
    assert book is not None
    game = _game(book, 16, 1, 4)
    assert game.unsure
    assert (game.winner, game.total_first, game.total_second) == (4, 250.0, 203.1)
    for week in (15, 16):
        answer = WeekStory.of(choose(graded.card, week), book, None, None)
        (text,) = [
            t
            for t in answer.recap.games
            if {answer.games[t.game].first.team, answer.games[t.game].second.team} == {1, 4}
        ]
        said = f"{text.headline} {text.text}"
        for number in ("101.5", "71.5", "101.6", "71.6"):
            assert number not in said
    assert _game(book, 15, 1, 4).winner is None
    assert not _game(book, 16, 2, 3).unsure


async def test_a_one_week_league_is_told_from_the_same_schedule_as_before() -> None:
    snapshot = _snapshot(spans={})
    data, _, _ = espn_input(snapshot)
    told = espn_story_schedule(snapshot, data)
    assert told is not None
    assert (told.schedule, told.long_matchups, told.official) == (espn_schedule(snapshot), {}, {})
    answer = WeekStory.of(
        choose((await _graded(snapshot)).card, 3), await _book(snapshot), None, None
    )
    assert "unsure" not in answer.model_dump(by_alias=True)["games"][0]


@pytest.mark.parametrize(
    "spans",
    [
        {**{k: v for k, v in SPANS.items() if k != "4"}, "3": [3, 4]},
        {**SPANS, "15": [15, 16, 17], "16": [18]},
    ],
    ids=["a two-week regular matchup", "a three-week playoff one"],
)
async def test_longer_matchups_still_have_no_recap(spans: dict[str, list[int]]) -> None:
    graded = await _graded(_snapshot(spans=spans))
    assert graded.card.story is None
    with pytest.raises(HTTPException) as said:
        choose(graded.card, None)
    assert (said.value.status_code, said.value.detail) == (409, TWO_WEEK_RECAP)
    assert TWO_WEEK_RECAP.startswith("The recap covers one week")


@pytest.mark.parametrize(
    ("totals", "expected"),
    [(None, (203.1, 143.1, True)), ({(15, 4): 250.0}, (203.1, 250.0, False))],
    ids=["from the weeks", "ESPN's own total"],
)
async def test_how_last_week_ended_counts_both_weeks(
    totals: dict[tuple[int, int], float] | None, expected: tuple[float, float, bool]
) -> None:
    card = (await _graded(_snapshot(last_week=16, totals=totals))).card
    assert card.story is not None
    kickoff = datetime(2025, 12, 25, tzinfo=UTC)
    coming = WeekLines({"KC": Game(None, None, True, kickoff)}, kickoff)
    found = last_week_of(
        card.story,
        16,
        1,
        long_matchups=card.long_matchups,
        played=None,
        coming=coming,
        read_at=None,
    )
    assert isinstance(found, LastWeek)
    assert (found.points, found.opponent_points, found.won) == expected
