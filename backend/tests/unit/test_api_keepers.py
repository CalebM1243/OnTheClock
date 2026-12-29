"""The keeper calculator routes, on made-up projections (no real league)."""

from __future__ import annotations

import asyncio
from datetime import date
from typing import Any, Literal

import httpx
import pytest
from fastapi.testclient import TestClient

from ontheclock.adapters.sleeper.client import DEFAULT_PROJECTIONS_URL
from ontheclock.api import keepers as keepers_api
from ontheclock.api.turns import TooManyWaiting, Turns
from ontheclock.config import Settings
from ontheclock.main import create_app
from ontheclock.sessions import advice as advice_module
from ontheclock.sessions import findings as findings_module
from tests.conftest import FakeSleeperAPI, load_sleeper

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


def _api(fake: FakeSleeperAPI, *, projections: Literal["off", "sleeper"] = "sleeper") -> TestClient:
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
        assert plan["season"] == "2027"  # August 2027: that month's draft, not 2028's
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


def test_a_reversal_round_moves_the_pick(fake_sleeper: FakeSleeperAPI) -> None:
    body = {"league": LEAGUE, "candidates": [{"playerId": "9040", "round": 3}]}
    third_round: dict[str, object] = {**LEAGUE, "reversalRound": 3}
    linear_order: dict[str, object] = {**LEAGUE, "draftType": "linear"}
    third = {**body, "league": third_round}
    linear = {**body, "league": linear_order}
    with _api(fake_sleeper) as api:
        picks = [
            api.post("/api/v1/keepers", json=b).json()["options"][0]["pickNo"]
            for b in (body, third, linear)
        ]
    # Ten teams, slot 3, round 3: 23 in a snake, 28 with the third-round reversal
    # (round 3 runs 10 -> 1), 23 in a linear draft too (every round 1 -> 10).
    assert picks == [23, 28, 23]


def test_an_account_with_many_calculations_waiting_is_asked_to_wait(
    fake_sleeper: FakeSleeperAPI,
) -> None:
    body = {"league": LEAGUE, "candidates": [{"playerId": "9005", "round": 9}]}
    with _api(fake_sleeper) as api:
        api.app.state.keeper_turns = Turns(at_once=2, per_account=0)  # type: ignore[attr-defined]
        answer = api.post("/api/v1/keepers", json=body)
        assert answer.status_code == 429
        assert answer.headers["Retry-After"] == "5"
        assert "keeper calculations" in answer.json()["detail"]
        assert "leagues" not in answer.json()["detail"]
        del api.app.state.keeper_turns  # type: ignore[attr-defined]
        assert api.post("/api/v1/keepers", json=body).status_code == 200


def test_the_keeper_turns_are_three_for_each_account(fake_sleeper: FakeSleeperAPI) -> None:
    body = {"league": LEAGUE, "candidates": [{"playerId": "9005", "round": 9}]}
    with _api(fake_sleeper) as api:
        assert api.post("/api/v1/keepers", json=body).status_code == 200
        turns = api.app.state.keeper_turns  # type: ignore[attr-defined]
        assert isinstance(turns, Turns)
        assert turns._per_account == 3 == keepers_api.KEEPER_WAITING


def test_keeper_turns_are_shared_between_accounts(
    fake_sleeper: FakeSleeperAPI,
) -> None:
    """One account has three running or waiting; a fourth is refused and another
    account's runs in turn."""

    async def scenario() -> tuple[list[str], list[str]]:
        turns = Turns(at_once=2, per_account=keepers_api.KEEPER_WAITING)
        order: list[str] = []

        def work(name: str) -> str:
            import time

            time.sleep(0.05)
            order.append(name)
            return name

        mine = [asyncio.create_task(turns.run("a", work, f"a{n}")) for n in range(3)]
        await asyncio.sleep(0)
        refused = []
        try:
            await turns.run("a", work, "a-extra")
        except TooManyWaiting:
            refused.append("a-extra")
        other = await turns.run("b", work, "b0")
        await asyncio.gather(*mine)
        return order, [other, *refused]

    order, answered = asyncio.run(scenario())
    assert answered == ["b0", "a-extra"]
    assert order.index("b0") < order.index("a2")


LEAGUE_ID = "1180000000000000001"
ME = "800000000000000003"


def _league_setup(fake: FakeSleeperAPI) -> None:
    fake.load_scenario("league_snake_3rr")
    fake.add_past_season(
        "league_snake_3rr",
        league_id="1050000000000000001",
        season="2026",
        current_league_id=LEAGUE_ID,
    )
    rosters = load_sleeper("league_snake_3rr", "rosters")
    for roster in rosters:
        if roster["owner_id"] == ME:
            roster["players"] = ["5002", "9001", "9030"]
    fake.responses[f"/league/{LEAGUE_ID}/rosters"] = rosters
    fake.responses["/user/tacotuesday"] = {"user_id": ME, "username": "tacotuesday"}


def test_a_leagues_name_is_cut_and_a_missing_one_is_none(fake_sleeper: FakeSleeperAPI) -> None:
    _league_setup(fake_sleeper)
    url = f"/api/v1/keepers/sleeper/{LEAGUE_ID}"
    league = load_sleeper("league_snake_3rr", "league")
    names: list[object] = []
    for name in ("  " + "x" * 80, "   ", None):
        fake_sleeper.responses[f"/league/{LEAGUE_ID}"] = {**league, "name": name}
        with _api(fake_sleeper) as api:
            names.append(api.get(url, params={"user": "tacotuesday"}).json()["leagueName"])
    assert names == ["x" * 60, None, None]


def test_a_sleeper_league_is_read_with_names_and_costs(fake_sleeper: FakeSleeperAPI) -> None:
    _league_setup(fake_sleeper)
    url = f"/api/v1/keepers/sleeper/{LEAGUE_ID}"
    with _api(fake_sleeper) as api:
        answer = api.get(url, params={"user": "tacotuesday", "roundsEarlier": 1})
        assert answer.status_code == 200, answer.text
        read = answer.json()
        assert read["league"]["teams"] == 12
        assert read["league"]["lineup"] == "sf"
        assert read["league"]["slot"] == 4
        assert read["league"]["reversalRound"] == 3
        assert read["costSeason"] == "2026"
        assert 0 < len(read["leagueName"]) <= 60
        by_id = {p["playerId"]: p for p in read["players"]}
        # Projected players first, with names; 5002 was drafted (round 1) but isn't
        # projected; 9001 and 9030 weren't drafted last season, so no cost.
        assert [p["playerId"] for p in read["players"]] == ["9001", "9030", "5002"]
        assert by_id["9001"]["name"] == "Made Up1"
        assert by_id["9001"]["round"] is None
        assert by_id["9001"]["drafted"] is False
        assert by_id["5002"] == {**by_id["5002"], "round": 1, "drafted": True, "name": None}
        stranger = api.get(url, params={"user": "nobodyhere"})
        assert stranger.status_code == 404
        assert "Check the link and the name" in stranger.json()["detail"]
        assert api.get(url, params={"user": "bad name!"}).status_code == 422
        assert api.get("/api/v1/keepers/sleeper/abc", params={"user": "x"}).status_code == 422
