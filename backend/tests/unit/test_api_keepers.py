"""The keeper calculator routes, on made-up projections (no real league)."""

from __future__ import annotations

from datetime import date
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient

from ontheclock.adapters.sleeper.client import DEFAULT_PROJECTIONS_URL
from ontheclock.config import Settings
from ontheclock.main import create_app
from ontheclock.sessions import advice as advice_module
from ontheclock.sessions import findings as findings_module
from tests.conftest import FakeSleeperAPI

POSITIONS = ["QB", "RB", "WR", "TE"]


@pytest.fixture(autouse=True)
def in_2027(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(advice_module, "_today", lambda: date(2027, 8, 20))
    monkeypatch.setattr(findings_module, "_today", lambda: date(2027, 8, 20))


def _rows() -> list[dict[str, Any]]:
    rows = []
    for n in range(120):
        rows.append(
            {
                "player_id": f"{9000 + n}",
                "player": {
                    "position": POSITIONS[n % 4],
                    "first_name": "Made",
                    "last_name": f"Up{n}",
                    "team": "KC",
                },
                "stats": {"pts_std": 330.0 - 2 * n, "rec": 20.0, "adp_ppr": float(n + 1)},
                "season": "2027",
                "company": "madeup",
            }
        )
    return rows


def _api(fake: FakeSleeperAPI, *, projections: str = "sleeper") -> TestClient:
    fake.router.get(url__startswith=f"{DEFAULT_PROJECTIONS_URL}/projections/").mock(
        side_effect=lambda request: httpx.Response(200, json=_rows())
    )
    settings = Settings(
        environment="test", advice_projections=projections, api_requests_per_minute=100_000
    )
    return TestClient(create_app(settings))


LEAGUE = {"teams": 10, "lineup": "1qb", "scoring": "ppr", "bench": 5, "slot": 3}


def test_a_snake_keeper_set_is_compared(fake_sleeper: FakeSleeperAPI) -> None:
    body = {
        "league": LEAGUE,
        "candidates": [
            {"playerId": "9005", "round": 9},
            {"playerId": "9040", "round": 3},
            {"playerId": "nobody", "round": 4},
        ],
    }
    with _api(fake_sleeper) as api:
        answer = api.post("/api/v1/keepers", json=body)
        assert answer.status_code == 200, answer.text
        plan = answer.json()
        assert plan["unit"] == "points"
        by_id = {o["playerId"]: o for o in plan["options"]}
        assert set(by_id) == {"9005", "9040"}
        assert by_id["9005"]["surplus"] > by_id["9040"]["surplus"]
        assert plan["best"]["players"] == ["9005"]
        assert any("nobody" in reason for reason in plan["leftOut"])
        assert plan["season"] == "2028"  # August 2027: the next season's draft
        assert plan["rounds"] > 5


def test_an_auction_set_uses_prices(fake_sleeper: FakeSleeperAPI) -> None:
    league = {**LEAGUE, "draftType": "auction", "budget": 200}
    body = {"league": league, "candidates": [{"playerId": "9001", "price": 8}]}
    with _api(fake_sleeper) as api:
        answer = api.post("/api/v1/keepers", json=body)
        assert answer.status_code == 200, answer.text
        plan = answer.json()
        assert plan["unit"] == "dollars"
        assert plan["options"][0]["surplus"] > 0
        assert plan["rounds"] is None


def test_bad_requests_are_refused(fake_sleeper: FakeSleeperAPI) -> None:
    with _api(fake_sleeper) as api:
        url = "/api/v1/keepers"
        assert api.post(url, json={"league": LEAGUE, "candidates": []}).status_code == 422
        no_round = {"league": LEAGUE, "candidates": [{"playerId": "9005"}]}
        assert api.post(url, json=no_round).status_code == 422
        bad = {"league": {**LEAGUE, "teams": 99}, "candidates": [{"playerId": "9005", "round": 2}]}
        assert api.post(url, json=bad).status_code == 422


def test_a_server_without_projections_says_so(fake_sleeper: FakeSleeperAPI) -> None:
    with _api(fake_sleeper, projections="off") as api:
        body = {"league": LEAGUE, "candidates": [{"playerId": "9005", "round": 9}]}
        assert api.post("/api/v1/keepers", json=body).status_code == 503
        assert api.get("/api/v1/keepers/players", params={"q": "Up1"}).status_code == 503


def test_players_are_found_by_name(fake_sleeper: FakeSleeperAPI) -> None:
    with _api(fake_sleeper) as api:
        found = api.get("/api/v1/keepers/players", params={"q": "up1"}).json()
        assert 0 < len(found) <= 12
        assert found[0]["name"].startswith("Made")
        assert {"playerId", "name", "position", "team"} <= set(found[0])
        assert api.get("/api/v1/keepers/players", params={"q": "u"}).status_code == 422
        none = api.get("/api/v1/keepers/players", params={"q": "zzzz"}).json()
        assert none == []
