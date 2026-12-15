"""The waiver route on a (fake) live Sleeper league."""

from __future__ import annotations

from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient

from ontheclock.adapters.sleeper.client import (
    DEFAULT_PROJECTIONS_URL,
    DEFAULT_WEEKLY_PROJECTIONS_URL,
)
from ontheclock.config import Settings
from ontheclock.main import create_app
from tests.conftest import FakeSleeperAPI

LEAGUE = "1180000000000000555"
ROUTE = f"/api/v1/sleeper/leagues/{LEAGUE}/waivers"
ME = "100000000000000001"


def _row(pid: str, pos: str, pts: float, status: str | None = None) -> dict[str, Any]:
    return {"player_id": pid, "stats": {"pts_std": pts},
            "player": {"first_name": "P", "last_name": pid, "position": pos, "team": "KC",
                       "injury_status": status}}  # fmt: skip


PROJECTED = [_row("q1", "QB", 20), _row("r1", "RB", 14), _row("r2", "RB", 2, "Out"),
             _row("w1", "WR", 12), _row("fa", "RB", 15), _row("theirs", "RB", 30)]  # fmt: skip


@pytest.fixture
def league(fake_sleeper: FakeSleeperAPI) -> FakeSleeperAPI:
    fake_sleeper.responses.update({
        f"/league/{LEAGUE}": {
            "league_id": LEAGUE, "season": "2026",
            "roster_positions": ["QB", "RB", "WR", "FLEX", "BN"],
            "scoring_settings": {"rec": 1.0},
            "settings": {"waiver_type": 2, "waiver_budget": 100},
        },
        f"/league/{LEAGUE}/rosters": [
            {"roster_id": 1, "owner_id": ME, "players": ["q1", "r1", "r2", "w1", "w2"],
             "settings": {"waiver_budget_used": 30}},
            {"roster_id": 2, "owner_id": "2", "players": ["theirs"], "settings": {}},
        ],
        "/state/nfl": {"season": "2026", "season_type": "regular", "week": 15},
        "/user/me_user": {"user_id": ME, "username": "me_user"},
    })  # fmt: skip
    for base in (DEFAULT_WEEKLY_PROJECTIONS_URL, DEFAULT_PROJECTIONS_URL):
        fake_sleeper.router.get(url__startswith=f"{base}/projections/").mock(
            side_effect=lambda request: httpx.Response(200, json=PROJECTED)
        )
    return fake_sleeper


def _api() -> TestClient:
    return TestClient(create_app(Settings(environment="test", api_requests_per_minute=100_000)))


def test_this_weeks_lineup_and_moves(league: FakeSleeperAPI) -> None:
    with _api() as api:
        response = api.get(ROUTE, params={"user": "me_user"})
        assert response.status_code == 200, response.text
        body = response.json()
        assert body["week"] == 15
        assert body["budgetLeft"] == 70
        assert set(body["starters"]) == {"q1", "r1", "w1"} | ({"fa"} & set(body["starters"]))
        assert body["projectionsAt"] is not None
        first = body["moves"][0]
        assert first["add"]["playerId"] == "fa"  # "theirs" is on another team
        assert first["drop"]["playerId"] in {"r2", "w2"}
        assert first["bid"] <= 35
        out = next(p for p in body["roster"] if p["playerId"] == "r2")
        assert out["injury"] == "Out"
        calls = len(league.router.calls)
        assert api.get(ROUTE, params={"user": "me_user"}).status_code == 200
        projection_calls = [
            c for c in league.router.calls[calls:] if "/projections/" in str(c.request.url)
        ]
        assert projection_calls == []  # kept for half an hour


@pytest.mark.parametrize(
    ("change", "status"),
    [
        ({"/state/nfl": {"season": "2026", "season_type": "post", "week": 18}}, 409),
        ({"/state/nfl": {"season": "2027", "season_type": "regular", "week": 1}}, 409),
        ({"/user/me_user": {"user_id": "999", "username": "me_user"}}, 404),
    ],
)
def test_when_there_is_nothing_to_advise(
    league: FakeSleeperAPI, change: dict[str, Any], status: int
) -> None:
    league.responses.update(change)
    with _api() as api:
        assert api.get(ROUTE, params={"user": "me_user"}).status_code == status


def test_odd_input_never_reaches_sleeper(league: FakeSleeperAPI) -> None:
    with _api() as api:
        assert api.get(ROUTE, params={"user": "../x"}).status_code == 422
        assert (
            api.get("/api/v1/sleeper/leagues/abc/waivers", params={"user": "a"}).status_code == 422
        )
    assert not any(".." in c for c in league.calls)


TRENDING = "/players/nfl/trending/add"


def test_players_trending_across_sleeper_and_free_here(league: FakeSleeperAPI) -> None:
    league.responses[TRENDING] = [
        {"player_id": "theirs", "count": 9000},  # on another team: never shown
        {"player_id": "fa", "count": 4321},
        {"player_id": "r1", "count": 800},  # already mine
        {"player_id": "nobody", "count": 700},  # not in this week's projections
        {"player_id": "fa2", "count": "many"},  # not a count
    ]
    with _api() as api:
        body = api.get(ROUTE, params={"user": "me_user"}).json()
    assert [(t["player"]["playerId"], t["adds"]) for t in body["trending"]] == [("fa", 4321)]
    hot = body["trending"][0]
    first = body["moves"][0]
    assert (hot["gain"], hot["drop"]["playerId"]) == (first["gain"], first["drop"]["playerId"])
    assert hot["worthClaim"] is True
    assert body["trendingAt"] is not None


def test_a_failed_trending_read_never_fails_the_advice(league: FakeSleeperAPI) -> None:
    league.broken[TRENDING] = 500
    with _api() as api:
        response = api.get(ROUTE, params={"user": "me_user"})
    assert response.status_code == 200
    assert response.json()["trending"] == []
    assert response.json()["trendingAt"] is None


def test_ir_and_taxi_players_are_kept_but_never_dropped(league: FakeSleeperAPI) -> None:
    rosters = league.responses[f"/league/{LEAGUE}/rosters"]
    rosters[0] = rosters[0] | {"reserve": ["r2"], "taxi": ["w2"]}
    with _api() as api:
        body = api.get(ROUTE, params={"user": "me_user"}).json()
    assert {p["playerId"] for p in body["roster"]} == {"q1", "r1", "w1"}
    assert all(
        m["drop"] is None or m["drop"]["playerId"] not in {"r2", "w2"} for m in body["moves"]
    )
    assert all(m["add"]["playerId"] not in {"r2", "w2"} for m in body["moves"])
