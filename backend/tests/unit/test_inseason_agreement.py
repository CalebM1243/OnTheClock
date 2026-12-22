"""The Waivers, Lineup and Trades tabs must describe the same player the same way.

Each tab reads the league for itself, so nothing else keeps them in step (issue #586).
"""

from __future__ import annotations

import json
from typing import Any

from fastapi.testclient import TestClient

from tests.conftest import FakeSleeperAPI
from tests.unit.test_lineup_api import _espn
from tests.unit.test_trades_api import ROUTE, _api, league
from tests.unit.test_waiver_espn import LEAGUE as ESPN_LEAGUE

__all__ = ["league"]  # the Sleeper fixture, used by name


def _compare(waivers: dict[str, Any], api: TestClient, route: str, params: dict[str, str]) -> None:
    lineup = api.get(f"{route}/lineup", params=params).json()
    trades = api.get(f"{route}/trade-league", params=params).json()
    assert waivers["week"] == lineup["week"] == trades["week"]

    roster = {p["playerId"]: p for p in waivers["roster"]}
    seats = [s["player"] for s in lineup["best"] if s["player"]]
    mine = next(t for t in trades["teams"] if t["mine"])
    assert seats
    for tab, players in (("lineup", seats), ("trades", mine["players"])):
        shared = [p for p in players if p["playerId"] in roster]
        assert shared, tab
        for player in shared:
            same = ["name", "position", "team", "injury"]
            if tab == "lineup":
                same.append("projected")  # this week's points; Trades counts the season
            expected = roster[player["playerId"]]
            assert {k: player[k] for k in same} == {k: expected[k] for k in same}, tab


def test_the_tabs_agree_on_a_sleeper_league(league: FakeSleeperAPI) -> None:
    league.responses["/league/{}/matchups/9".format(ROUTE.rsplit("/", 1)[-1])] = []
    params = {"user": "me_user"}
    with _api() as api:
        response = api.get(f"{ROUTE}/waivers", params=params)
        assert response.status_code == 200, response.text
        _compare(response.json(), api, ROUTE, params)


def test_the_tabs_agree_on_an_espn_league() -> None:
    route = f"/api/v1/espn/leagues/{ESPN_LEAGUE}"
    with _api() as api:
        response = api.post(f"{route}/waivers", content=json.dumps(_espn()))
        assert response.status_code == 200, response.text
        _compare(response.json(), api, route, {})
