"""The record of the lineup advice: every advised swap graded, made or not (issue #2142)."""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

import pytest
from fastapi.testclient import TestClient

from ontheclock.config import Settings
from ontheclock.lineups.record import Advised, KeptWeek, Man
from ontheclock.lineups.record_grade import grade, totals
from ontheclock.lineups.record_store import RecordStore
from ontheclock.main import create_app
from ontheclock.waivers.matchup import Game, WeekLines
from tests.conftest import FakeSleeperAPI

ET = ZoneInfo("America/New_York")
KICKOFF = datetime(2027, 10, 3, 13, 0, tzinfo=ET)
NOW = KICKOFF + timedelta(days=3)
LEAGUE = "1180000000000000777"


def _man(pid: str) -> Man:
    return Man(pid, f"Player {pid}", "RB", "BUF")


def _swap(start: str, sit: str | None, out: bool = False) -> Advised:
    return Advised(_man(start), None if sit is None else _man(sit), 3.0, out, KICKOFF)


def test_every_swap_counts_right_wrong_level_and_not_made() -> None:
    swaps = [_swap("a", "b"), _swap("c", "d"), _swap("e", "f"), _swap("g", None, out=True)]
    points = {"a": 14.2, "b": 6.1, "c": 2.0, "d": 9.0, "e": 5.0, "f": 5.0, "g": 4.0}
    rows = grade(swaps, points, ["a", "d", "e", "g"])
    assert [(r.verdict, r.made) for r in rows] == [
        ("right", True),
        ("wrong", False),
        ("level", True),
        ("right", True),
    ]
    total = totals(rows)
    assert (total.advised, total.right, total.wrong, total.level, total.made) == (3, 1, 1, 1, 2)
    assert total.points == pytest.approx(1.1)  # the sum of all rows, the bad one too
    assert (total.out_replaced, total.out_points) == (1, 4.0)


def test_a_score_that_is_not_known_is_said_and_adds_nothing() -> None:
    (row,) = grade([_swap("a", "b")], {"a": 3.0}, ["b"])
    assert (row.verdict, row.difference) == ("unknown", None)
    assert (totals([row]).unknown, totals([row]).points) == (1, 0.0)


class Lines:
    """Every week has one game, ``KICKOFF`` plus seven days a week after week 4."""

    def now(self) -> datetime:
        return NOW

    async def week(self, season: int, week: int) -> WeekLines:
        kickoff = KICKOFF + timedelta(weeks=week - 4)
        return WeekLines({"BUF": Game(None, None, True, kickoff)}, kickoff)


def _kept(seen: datetime | None) -> KeptWeek:
    return KeptWeek("1", ("a",), (_swap("a", "b"),), {"a": 10.0, "b": 2.0}, seen)


def _keep(api: Any, platform: str, league: str, week: int, kept: KeptWeek) -> None:
    store: RecordStore = api.app.state.advice_record
    store.update("local", platform, league, 2027, week, lambda _: kept, NOW.date())


def _app() -> TestClient:
    return TestClient(create_app(Settings(environment="test", api_requests_per_minute=100_000)))


def test_espn_grades_only_a_week_read_after_its_games() -> None:
    with _app() as api:
        api.app.state.game_lines = Lines()  # type: ignore[attr-defined]
        route = "/api/v1/espn/leagues/1234567/advice-record"
        assert api.get(route).json()["weeks"] == []
        _keep(api, "espn", "1234567", 2, _kept(NOW))
        _keep(api, "espn", "1234567", 4, _kept(KICKOFF + timedelta(hours=1)))
        _keep(api, "espn", "1234567", 5, _kept(NOW))
        body = api.get(route).json()
        assert [(w["week"], w["state"]) for w in body["weeks"]] == [
            (5, "waiting"),
            (4, "unread"),
            (2, "graded"),
        ]
        assert body["missing"] == [3]
        assert (body["total"]["advised"], body["total"]["points"]) == (1, 8.0)
        assert body["weeks"][2]["swaps"][0]["verdict"] == "right"


def test_sleeper_grades_from_the_finished_matchups(fake_sleeper: FakeSleeperAPI) -> None:
    matchups = [
        {"roster_id": 1, "starters": ["b"], "players_points": {"a": 1.5, "b": 7.0}},
        {"roster_id": 2, "starters": [], "players_points": {}},
    ]
    fake_sleeper.responses.update(
        {
            f"/league/{LEAGUE}": {"league_id": LEAGUE, "season": "2027", "settings": {}},
            f"/league/{LEAGUE}/matchups/3": matchups,
            "/state/nfl": {"season": "2027", "season_type": "regular", "week": 4},
        }
    )
    with _app() as api:
        api.app.state.game_lines = Lines()  # type: ignore[attr-defined]
        _keep(api, "sleeper", LEAGUE, 3, _kept(None))
        _keep(api, "sleeper", LEAGUE, 4, _kept(None))
        body = api.get(f"/api/v1/sleeper/leagues/{LEAGUE}/advice-record").json()
    assert [(w["week"], w["state"]) for w in body["weeks"]] == [(4, "waiting"), (3, "graded")]
    (swap,) = body["weeks"][1]["swaps"]
    assert (swap["startPoints"], swap["sitPoints"], swap["difference"]) == (1.5, 7.0, -5.5)
    assert (swap["verdict"], swap["made"]) == ("wrong", False)
