"""``/api/v1/corrections`` (#2220): the list, and what it did to a matchup. Made-up league."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from fastapi import FastAPI
from fastapi.testclient import TestClient

from ontheclock.adapters.sleeper.schemas import SleeperLeague, SleeperRoster, SleeperUser
from ontheclock.api import corrections as api
from ontheclock.api.security import limit_client, require_token
from ontheclock.api.sleeper import get_sleeper_client
from ontheclock.lineups.corrections import Corrections, points_change

CHANGE = {
    "playerId": "1",
    "name": "Made Up 1",
    "position": "WR",
    "team": "KC",
    "before": {"rec_yd": 100.0},
    "after": {"rec_yd": 80.0},
    "points": {"pts_std": [10.0, 8.0], "pts_half_ppr": [12.0, 10.0], "pts_ppr": [14.0, 12.0]},
}


class Fake:
    async def get_league(self, league_id: str) -> SleeperLeague:
        return SleeperLeague(league_id=league_id, season="2026", scoring_settings={"rec_yd": 0.1})

    async def get_user(self, name: str) -> SleeperUser:
        return SleeperUser(user_id="10")

    async def get_league_rosters(self, league_id: str) -> list[SleeperRoster]:
        return [SleeperRoster(roster_id=1, owner_id="10"), SleeperRoster(roster_id=2)]

    async def get_raw(self, path: str) -> Any:
        return [
            {"roster_id": 1, "matchup_id": 1, "points": 116.2, "starters": ["1"]},
            {"roster_id": 2, "matchup_id": 1, "points": 113.0, "starters": ["9"]},
        ]


def app_with(tmp_path: Path, changes: list[dict[str, Any]]) -> TestClient:
    record = {"weeks": {"14": {"copiedAt": "x", "comparedAt": "y", "changes": changes}}}
    (tmp_path / "2026.json").write_text(json.dumps(record))
    app = FastAPI()
    app.include_router(api.router)
    app.state.corrections = Corrections(tmp_path, *(None,) * 3)  # type: ignore[arg-type]
    for need in (require_token, limit_client):
        app.dependency_overrides[need] = lambda: None
    app.dependency_overrides[get_sleeper_client] = Fake
    return TestClient(app)


def test_the_list_in_the_scoring_asked_for(tmp_path: Path) -> None:
    client = app_with(tmp_path, [CHANGE])
    found = client.get("/api/v1/corrections").json()
    assert (found["season"], found["week"], found["weeks"], found["copied"]) == (
        2026,
        14,
        [14],
        True,
    )
    (player,) = found["players"]
    assert (player["before"], player["after"]) == (14.0, 12.0)
    assert player["stats"] == [{"stat": "rec_yd", "before": 100.0, "after": 80.0}]
    std = client.get("/api/v1/corrections?scoring=std&week=14").json()
    assert std["players"][0]["after"] == 8.0


def test_a_week_with_no_copy(tmp_path: Path) -> None:
    found = app_with(tmp_path, [CHANGE]).get("/api/v1/corrections?week=13").json()
    assert found["copied"] is False
    assert found["players"] == []
    assert found["weeks"] == [14]


def test_nothing_kept_at_all(tmp_path: Path) -> None:
    app = FastAPI()
    app.include_router(api.router)
    for need in (require_token, limit_client):
        app.dependency_overrides[need] = lambda: None
    found = TestClient(app).get("/api/v1/corrections").json()
    assert found["season"] is None
    assert found["weeks"] == []


def test_a_win_that_shrank(tmp_path: Path) -> None:
    client = app_with(tmp_path, [CHANGE])
    found = client.get("/api/v1/corrections/league?league_id=1&user=sam&week=14").json()
    assert found == {
        "changed": True,
        "before": 118.2,
        "after": 116.2,
        "opponentBefore": 113.0,
        "opponentAfter": 113.0,
    }


def test_no_starter_moved(tmp_path: Path) -> None:
    client = app_with(tmp_path, [{**CHANGE, "playerId": "77"}])
    found = client.get("/api/v1/corrections/league?league_id=1&user=sam&week=14").json()
    assert found["changed"] is False


def test_points_change_pays_each_stat() -> None:
    change = {"playerId": "KC", "before": {"sack": 4.0, "x": 1.0}, "after": {"sack": 3.0}}
    assert points_change(["KC", None], {"sack": 1.0}, [change]) == -1.0
