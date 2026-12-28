"""How the advised pickups turned out: every one graded, made or not (issue #2184)."""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from fastapi.testclient import TestClient

from ontheclock.config import Settings
from ontheclock.domain.enums import Position, RosterSlot
from ontheclock.lineups.record import Man
from ontheclock.main import create_app
from ontheclock.waivers.record import Pickup, Seen
from ontheclock.waivers.record_grade import (
    PlayedWeek,
    grade_pickup,
    pickup_totals,
)
from tests.conftest import FakeSleeperAPI

ET = ZoneInfo("America/New_York")
NOW = datetime(2027, 10, 5, 9, 0, tzinfo=ET)
LEAGUE = "1180000000000000888"
SEATS = (RosterSlot.RB,)
POSITIONS = {p: Position.RB for p in ("add", "drop", "star")}


def _man(pid: str) -> Man:
    return Man(pid, f"Player {pid}", "RB", "BUF")


PICKUP = Pickup(_man("add"), _man("drop"), 2.0, None)


def _week(mine: set[str], points: dict[str, float], others: set[str] = frozenset()) -> PlayedWeek:  # type: ignore[assignment]
    return PlayedWeek(frozenset(mine), frozenset(others), points)


def _grade(week: int, played: dict[int, PlayedWeek], **said: bool) -> Any:
    flags = {"made_seen": False, "claim_failed": False, **said}
    return grade_pickup(week, PICKUP, SEATS, POSITIONS, played, **flags)


def test_only_the_weeks_he_would_have_started_count_less_the_dropped_mans() -> None:
    played = {
        3: _week({"add"}, {"add": 12.0, "drop": 4.0}),  # +12 - 4
        4: _week({"add", "star"}, {"add": 9.0, "drop": 1.0, "star": 20.0}),  # neither starts
        5: _week({"drop"}, {"add": 0.0, "drop": 6.0}),  # -6, dropped again
        7: _week({"add"}, {"add": 50.0}),  # past the four weeks
    }
    graded = _grade(3, played)
    assert (graded.points, graded.weeks, graded.by) == (2.0, 3, "you")


def test_not_made_taken_lost_and_not_yet_played() -> None:
    nobody = _grade(3, {3: _week({"drop"}, {"add": 8.0, "drop": 3.0})})
    assert (nobody.points, nobody.by, nobody.lost) == (5.0, "nobody", False)
    taken = _grade(3, {3: _week({"drop"}, {"add": 1.0}, {"add"})}, claim_failed=True)
    assert (taken.points, taken.by, taken.lost) == (1.0, "other", True)
    waiting = _grade(3, {})
    assert (waiting.points, waiting.by) == (None, None)


def test_the_four_weeks_end_with_the_season() -> None:
    played = {w: _week({"add"}, {"add": 1.0}) for w in range(16, 19)}
    assert _grade(16, played).weeks == 2


def test_the_total_counts_every_pickup_the_bad_ones_too() -> None:
    good = _grade(3, {3: _week({"add"}, {"add": 10.0})})
    bad = _grade(3, {3: _week({"drop"}, {"drop": 7.0})})
    lost = _grade(3, {3: _week({"drop"}, {"add": 4.0}, {"add"})}, claim_failed=True)
    total = pickup_totals([good, bad, lost])
    assert (total.advised, total.made, total.made_points) == (3, 1, 10.0)
    assert (total.scored, total.all_points, total.lost) == (2, 3.0, 1)


def _app() -> TestClient:
    return TestClient(create_app(Settings(environment="test", api_requests_per_minute=100_000)))


def _keep(api: Any, platform: str, league: str, week: int) -> None:
    seen = Seen("1", ("drop",), (PICKUP,), None)
    api.app.state.pickup_record.keep("local", platform, league, 2027, week, seen, NOW, NOW.date())


class Lines:
    def now(self) -> datetime:
        return NOW + timedelta(days=14)


def test_sleeper_is_scored_from_matchups_and_stats(fake_sleeper: FakeSleeperAPI) -> None:
    stats = [{"player_id": "add", "stats": {"rush_yd": 90.0}, "player": {"position": "RB"}}]
    league = {
        "league_id": LEAGUE,
        "season": "2027",
        "settings": {},
        "scoring_settings": {"rush_yd": 0.1},
        "roster_positions": ["RB", "BN"],
    }
    matchups = [{"roster_id": 1, "starters": ["drop"], "players_points": {"drop": 3.0},
                 "players": ["drop"]}]  # fmt: skip
    fake_sleeper.responses.update(
        {
            f"/league/{LEAGUE}": league,
            f"/league/{LEAGUE}/matchups/3": matchups,
            f"/league/{LEAGUE}/transactions/3": [
                {"status": "failed", "adds": {"add": 1}, "type": "waiver"}
            ],
            "/state/nfl": {"season": "2027", "season_type": "regular", "week": 4},
        }
    )
    fake_sleeper.router.get(url__regex=r".*/stats/nfl/2027/3\?.*").respond(json=stats)
    with _app() as api:
        api.app.state.game_lines = Lines()  # type: ignore[attr-defined]
        api.get(f"/api/v1/sleeper/leagues/{LEAGUE}/pickup-record")  # builds the store
        _keep(api, "sleeper", LEAGUE, 3)
        body = api.get(f"/api/v1/sleeper/leagues/{LEAGUE}/pickup-record").json()
    (row,) = body["pickups"]
    assert (row["points"], row["weeks"], row["by"], row["lost"]) == (6.0, 1, "nobody", True)
    assert (body["scored"], body["total"]["lost"]) == (True, 1)


def test_espn_lists_what_was_advised_without_points() -> None:
    with _app() as api:
        api.app.state.game_lines = Lines()  # type: ignore[attr-defined]
        route = "/api/v1/espn/leagues/1234567/pickup-record"
        assert api.get(route).json()["pickups"] == []
        _keep(api, "espn", "1234567", 3)
        body = api.get(route).json()
    (row,) = body["pickups"]
    assert (row["points"], row["by"], body["scored"]) == (None, None, False)
    assert body["total"]["advised"] == 1
