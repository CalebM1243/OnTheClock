"""Edges of the power rankings left loose elsewhere: the ESPN store's limits and expiry,
the Sleeper reader's caps, the rounding the page shows and the route's error codes."""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime
from typing import Any

import pytest
from fastapi.testclient import TestClient

from ontheclock.adapters.errors import (
    NotFoundError,
    PlatformUnavailableError,
    UnexpectedPayloadError,
)
from ontheclock.api.powerrank import PowerRankings, ranked
from ontheclock.config import Settings
from ontheclock.main import create_app
from ontheclock.powerrank.espn import weeks_from_espn
from ontheclock.powerrank.rank import Ranking, TeamRank
from ontheclock.powerrank.service import (
    LeagueWeeks,
    PowerNotReadyError,
    PowerService,
    weeks_from_sleeper,
)
from ontheclock.powerrank.store import MAX_CALLERS, PowerStore
from ontheclock.transactions.espn import EspnHistorySnapshot

READ = datetime(2026, 10, 1, tzinfo=UTC)


def _weeks(points: float = 1.0) -> LeagueWeeks:
    return LeagueWeeks({1: {1: points, 2: 0.5}}, {})


# ---------------------------------------------------------------- the ESPN store


def test_a_kept_league_lasts_a_week_and_then_is_forgotten() -> None:
    clock = [0.0]
    store = PowerStore(monotonic=lambda: clock[0])
    store.put("me", "7", 2026, _weeks(), READ)
    clock[0] = 7 * 24 * 3600.0 - 1
    kept = store.get("me", "7")
    assert kept is not None
    assert (kept.season, kept.read_at, kept.at) == (2026, READ, 0.0)
    clock[0] = 7 * 24 * 3600.0
    assert store.get("me", "7") is None
    # The caller's last league is gone, so the caller is gone too.
    assert store.count("me") == 0
    assert store.forget("me") == 0


def test_an_expired_league_leaves_the_callers_other_leagues() -> None:
    clock = [0.0]
    store = PowerStore(monotonic=lambda: clock[0])
    store.put("me", "1", 2026, _weeks(), READ)
    clock[0] = 100.0
    store.put("me", "2", 2026, _weeks(), READ)
    clock[0] = 7 * 24 * 3600.0
    assert store.get("me", "1") is None
    assert store.get("me", "2") is not None
    assert store.count("me") == 1


def test_a_missing_league_or_caller_is_none() -> None:
    store = PowerStore(monotonic=lambda: 0.0)
    assert store.get("me", "1") is None
    store.put("me", "1", 2026, _weeks(), READ)
    assert store.get("me", "2") is None
    assert store.get("you", "1") is None
    assert store.count("me") == 1


def test_each_caller_keeps_their_ten_newest_leagues() -> None:
    store = PowerStore(monotonic=lambda: 0.0)
    for i in range(10):
        store.put("me", str(i), 2026, _weeks(), READ)
    assert store.count("me") == 10
    store.put("me", "0", 2026, _weeks(2.0), READ)  # re-sent: now the newest
    store.put("me", "10", 2026, _weeks(), READ)
    assert store.count("me") == 10
    assert store.get("me", "1") is None  # the oldest went
    kept = store.get("me", "0")
    assert kept is not None
    assert kept.league.weekly[1][1] == 2.0
    assert store.get("me", "10") is not None


def test_the_store_keeps_the_most_recent_callers_up_to_the_account_limit() -> None:
    store = PowerStore(monotonic=lambda: 0.0)
    for i in range(MAX_CALLERS):
        store.put(f"c{i}", "1", 2026, _weeks(), READ)
    assert all(store.count(f"c{i}") == 1 for i in range(MAX_CALLERS))
    store.put("c0", "2", 2026, _weeks(), READ)  # c0 is now the most recent caller
    store.put("new", "1", 2026, _weeks(), READ)
    assert store.count("c1") == 0  # the least recent went
    assert store.count("c0") == 2
    assert store.count("new") == 1
    assert store.forget("c0") == 2
    assert store.count("c0") == 0


# ---------------------------------------------------------------- ESPN weeks


def test_espn_weeks_sum_starters_only_and_skip_unplayed_weeks() -> None:
    snapshot = EspnHistorySnapshot.model_validate(
        {
            "season": 2026,
            "lineupSlotCounts": {"2": 2, "20": 1},
            "weeks": [
                {
                    "week": 1,
                    "teams": [
                        {"id": 1, "players": [1, 2, 3], "starters": [1, 2],
                         "points": {"1": 10.5, "2": 4.0, "3": 99.0}},
                        {"id": 2, "players": [4, 5], "starters": [4, 5], "points": {"4": 7.0}},
                        {"id": 3, "players": [6], "starters": [], "points": {"6": 50.0}},
                    ],
                },
                {"week": 2, "teams": [{"id": 1, "players": [1], "starters": [], "points": {}}]},
            ],
            "moves": [],
            "teams": [{"id": 1, "name": "  Aces  "}, {"id": 2, "name": "  "}],
            "players": [],
        }
    )  # fmt: skip
    league = weeks_from_espn(snapshot)
    assert league.weekly == {1: {1: 14.5, 2: 7.0}}
    assert league.names == {1: "Aces"}


# ---------------------------------------------------------------- the Sleeper reader


class _Client:
    def __init__(self, settings: dict[str, Any]) -> None:
        self.settings = settings
        self.paths: list[str] = []

    async def get_raw_nfl_state(self) -> Any:
        return {"season": "2030", "season_type": "regular", "week": 3}  # another season

    async def get_raw(self, path: str) -> Any:
        self.paths.append(path)
        if path.endswith(("/users", "/rosters")):
            return []
        if "/matchups/" in path:
            return [{"roster_id": 1, "points": 1.0}, {"roster_id": 2, "points": 2.0}]
        return {"season": "2026", "settings": self.settings}


@pytest.mark.parametrize("settings", [{}, {"last_scored_leg": 19}])
def test_the_reader_never_reads_past_week_eighteen(settings: dict[str, Any]) -> None:
    client = _Client(settings)
    league = asyncio.run(PowerService(client).league("1"))  # type: ignore[arg-type]
    assert sorted(league.weekly) == list(range(1, 19))


def test_a_team_name_is_cut_at_sixty_characters() -> None:
    league = weeks_from_sleeper(
        {},
        [{"user_id": "a", "metadata": {"team_name": "N" * 61}}],
        [{"roster_id": 1, "owner_id": "a"}],
    )
    assert league.names == {1: "N" * 60}


def test_the_reader_keeps_fifty_leagues() -> None:
    client = _Client({"last_scored_leg": 1})
    service = PowerService(client, monotonic=lambda: 0.0)  # type: ignore[arg-type]

    async def go() -> None:
        for i in range(50):
            await service.league(str(i))
        reads = len(client.paths)
        for i in range(50):
            await service.league(str(i))
        assert len(client.paths) == reads  # all fifty still kept
        await service.league("50")
        reads = len(client.paths)
        await service.league("0")  # the oldest was dropped for league 50
        assert len(client.paths) > reads

    asyncio.run(go())


# ---------------------------------------------------------------- what the page shows


def test_the_page_rounds_each_number() -> None:
    team = TeamRank(
        team=4, rank=1, previous_rank=None, rating=0.123456, all_play_wins=3.14159,
        all_play_games=9, average_points=101.2345, recent_points=99.8765, streak=2,
        history=(1,),
    )  # fmt: skip
    ranking = Ranking(
        week=1, teams=(team,), league_recent_points=88.888, league_average_points=77.777
    )
    page = PowerRankings.of(ranking, {}, READ)
    assert page.league_average_points == 77.8
    assert page.league_recent_points == 88.9
    out = page.teams[0]
    assert (out.rating, out.all_play_wins, out.average_points, out.recent_points) == (
        0.123,
        3.1,
        101.2,
        99.9,
    )
    assert out.name == "Team 4"
    assert out.history == [1]
    assert page.read_at == READ


def test_no_played_week_is_a_conflict() -> None:
    from fastapi import HTTPException

    with pytest.raises(HTTPException) as caught:
        ranked(LeagueWeeks({}, {}), READ)
    assert caught.value.status_code == 409
    with pytest.raises(HTTPException) as zeros:
        ranked(LeagueWeeks({1: {1: 0.0, 2: 0.0}}, {}), READ)
    assert zeros.value.status_code == 409


class _Failing:
    def __init__(self, exc: Exception) -> None:
        self.exc = exc

    async def league(self, league_id: str) -> LeagueWeeks:
        raise self.exc


@pytest.mark.parametrize(
    ("exc", "status", "detail"),
    [
        (NotFoundError("no such league"), 404, "no such league"),
        (PowerNotReadyError("not yet"), 409, "not yet"),
        (UnexpectedPayloadError("junk"), 502, "Unexpected data from Sleeper"),
        (PlatformUnavailableError("down"), 503, "Sleeper is unavailable"),
    ],
)
def test_sleeper_failures_map_to_their_status(exc: Exception, status: int, detail: str) -> None:
    app = create_app(Settings(environment="test", api_requests_per_minute=100_000))
    with TestClient(app) as api:
        app.state.power_service = _Failing(exc)
        response = api.get("/api/v1/sleeper/leagues/123/power")
    assert response.status_code == status
    assert response.json()["detail"] == detail


def test_the_ranking_says_when_it_includes_playoff_weeks() -> None:
    """Issue #814: a ranking built past the regular season is flagged; a shorter one, or
    a league that doesn't say where its regular season ends, is not."""
    from ontheclock.api.powerrank import ranked
    from ontheclock.powerrank.service import LeagueWeeks

    weekly = {w: {1: 100.0 + w, 2: 90.0 + w, 3: 80.0 + w} for w in (1, 2, 3)}
    now = datetime.now(UTC)
    for regular, expected in [(2, True), (3, False), (14, False), (None, False)]:
        out = ranked(LeagueWeeks(weekly, {}, regular), now)
        assert out.week == 3
        assert out.includes_playoffs is expected


@pytest.mark.parametrize(
    ("settings", "expected"),
    [({"playoff_week_start": 15}, 14), ({"playoff_week_start": 1}, None), ({}, None),
     ({"playoff_week_start": True}, None), ({"playoff_week_start": "15"}, None), (None, None)],
)  # fmt: skip
def test_the_sleeper_regular_season_comes_from_the_playoff_start(
    settings: object, expected: int | None
) -> None:
    from ontheclock.powerrank.service import _regular_weeks

    assert _regular_weeks({"settings": settings}) == expected
