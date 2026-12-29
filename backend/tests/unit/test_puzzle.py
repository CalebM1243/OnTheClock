"""Who is it? (issue #2880): one player a day, the same for everyone."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta, timezone
from typing import Any

import pytest
from fastapi.testclient import TestClient

from ontheclock.api.puzzle import build
from ontheclock.config import Settings
from ontheclock.main import create_app
from ontheclock.seasons_past import leaders, puzzle

NOON = datetime(2027, 3, 14, 17, tzinfo=UTC)


def test_the_day_turns_over_at_midnight_in_central_time_wherever_asked() -> None:
    before = datetime(2027, 3, 14, 5, 59, tzinfo=UTC)  # 13 March, 11:59 PM
    after = before + timedelta(minutes=2)
    assert puzzle.day_number(after) == puzzle.day_number(before) + 1
    tokyo = after.astimezone(timezone(timedelta(hours=9)))
    assert puzzle.day_number(tokyo) == puzzle.day_number(after)


def test_nobody_comes_twice_in_200_days() -> None:
    ids = [puzzle.answer_of(day).player_id for day in range(1, 1000)]
    assert len(puzzle.order()) == len(set(puzzle.order())) >= 200
    for start in range(len(ids) - 200):
        assert len(set(ids[start : start + 200])) == 200


def test_every_answer_has_two_seasons_among_the_best_24() -> None:
    held = puzzle.candidates()
    for player_id in puzzle.order():
        one = held[player_id]
        assert one.top >= puzzle.TWICE
        assert one.position in puzzle.POSITIONS


def test_a_players_points_are_those_of_the_season_leaders_page() -> None:
    totals = leaders.totals(puzzle.SCORING)
    for player_id in puzzle.order()[:20]:
        ranked = leaders.of_player(player_id, puzzle.SCORING, "total")
        assert [(p.season, p.points) for p in reversed(ranked)] == totals[player_id]


def test_the_players_are_made_without_ranking_every_season_again_for_each_of_them(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # It took over a second, for the first person after every start of the server.
    ranked: list[int] = []
    of_season = leaders.of_season

    def counted(year: int, *rest: Any) -> list[leaders.Placed]:
        ranked.append(year)
        return of_season(year, *rest)

    def never(*_: Any) -> list[leaders.Placed]:
        raise AssertionError("ranks a player's seasons one by one")

    monkeypatch.setattr(leaders, "of_season", counted)
    monkeypatch.setattr(leaders, "of_player", never)
    puzzle.candidates.cache_clear()
    puzzle.candidates()
    assert len(ranked) == len(set(ranked)) * len(puzzle.POSITIONS)


def test_clubs_that_moved_are_one_club() -> None:
    for one in puzzle.candidates().values():
        assert not {"STL", "SD", "OAK"} & set(one.clubs)


@pytest.mark.parametrize(
    ("position", "stats", "line"),
    [
        (
            "RB",
            {"rush_att": 370, "rush_yd": 1880, "rush_td": 25, "rec_td": 2},
            "370 carries, 1,880 yards, 27 touchdowns",
        ),
        (
            "WR",
            {"rec": 123, "rec_yd": 1700, "rec_td": 11},
            "123 catches, 1,700 yards, 11 touchdowns",
        ),
        (
            "QB",
            {"pass_yd": 5000, "pass_td": 40, "pass_int": 9},
            "5,000 passing yards, 40 touchdown passes, 9 interceptions",
        ),
    ],
)
def test_the_first_clue_has_no_name_or_year(
    position: str, stats: dict[str, float], line: str
) -> None:
    assert puzzle.clue_line(position, stats) == line


def test_an_earlier_day_can_be_asked_for_and_a_later_one_cannot() -> None:
    today = build(None, NOON)
    assert today.day == today.today
    assert today.date.isoformat() == "2027-03-14"
    assert build(3, NOON).answer == build(3, NOON + timedelta(days=30)).answer
    assert build(today.today + 5, NOON).answer == today.answer
    assert today.answer.player_id in {p.player_id for p in today.players}


def test_the_route_answers_an_earlier_day_and_refuses_day_zero() -> None:
    with TestClient(create_app(Settings(environment="test"))) as api:
        found = api.get("/api/v1/puzzle", params={"day": 2})
        assert api.get("/api/v1/puzzle", params={"day": 0}).status_code == 422
    assert found.status_code == 200, found.text
    assert found.json()["answer"]["playerId"] == puzzle.answer_of(2).player_id
