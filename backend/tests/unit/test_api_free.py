"""``free`` on a (fake) live Sleeper league and on a league read on ESPN: the league's free
players to browse, with the waiver page's own numbers."""

from __future__ import annotations

from typing import Any

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr

from ontheclock.config import Settings
from ontheclock.main import create_app
from tests.conftest import FakeSleeperAPI
from tests.swap_helpers import MINE, ROUTE, install
from tests.unit import test_api_swap_espn as espn

USER = {"user": "me_user"}
FREE = {"fa", "fb", "s1", "s2"}


@pytest.fixture
def league(fake_sleeper: FakeSleeperAPI) -> FakeSleeperAPI:
    install(fake_sleeper)
    return fake_sleeper


@pytest.fixture
def api() -> TestClient:
    return TestClient(create_app(Settings(environment="test", api_requests_per_minute=100_000)))


def _get(api: TestClient, path: str, **query: str) -> dict[str, Any]:
    response = api.get(path, params=query)
    assert response.status_code == 200, response.text
    body: dict[str, Any] = response.json()
    return body


def _names(body: dict[str, Any]) -> list[str]:
    return [row["player"]["playerId"] for row in body["players"]]


def test_the_free_players_of_a_sleeper_league(league: FakeSleeperAPI, api: TestClient) -> None:
    with api:
        body = _get(api, f"{ROUTE}/free", **USER)
    assert set(_names(body)) == FREE
    assert not set(_names(body)) & {*MINE, "theirs"}
    assert body["week"] == 11
    assert body["position"] is None
    assert body["positions"] == ["RB", "WR"]
    assert body["projectionsAt"] is not None


def test_each_row_carries_the_swap_routes_gain_and_drop(
    league: FakeSleeperAPI, api: TestClient
) -> None:
    with api:
        body = _get(api, f"{ROUTE}/free", **USER)
        for row in body["players"]:
            asked = _get(api, f"{ROUTE}/swap", **USER, add=row["player"]["playerId"])
            assert row["gain"] == asked["gain"]
            assert row["drop"] == asked["drop"]
            assert row["clearsFloor"] == asked["clearsFloor"]
            assert row["addable"] == asked["addable"]
    assert body["weeks"] == asked["weeks"]


def test_the_pages_first_move_is_the_lists_first_player(
    league: FakeSleeperAPI, api: TestClient
) -> None:
    with api:
        page = _get(api, f"{ROUTE}/waivers", **USER)
        body = _get(api, f"{ROUTE}/free", **USER)
    move, first = page["moves"][0], body["players"][0]
    assert first["player"]["playerId"] == move["add"]["playerId"]
    assert first["gain"] == move["gain"]
    assert first["drop"]["playerId"] == move["drop"]["playerId"]
    assert first["clearsFloor"] is True


def test_one_position_and_this_weeks_points(league: FakeSleeperAPI, api: TestClient) -> None:
    with api:
        body = _get(api, f"{ROUTE}/free", **USER, position="WR")
    assert body["position"] == "WR"
    assert _names(body) == ["fb", "s1", "s2"]
    assert [row["thisWeek"] for row in body["players"]] == [11.0, 5.0, 4.0]
    assert all(row["ahead"] >= row["thisWeek"] for row in body["players"])


def test_a_position_nobody_free_plays_is_empty(league: FakeSleeperAPI, api: TestClient) -> None:
    with api:
        body = _get(api, f"{ROUTE}/free", **USER, position="K")
    assert body["players"] == []
    assert body["positions"] == ["RB", "WR"]


@pytest.mark.parametrize("position", ["DL", "FLEX", "", "wr", "RB,WR"])
def test_a_position_the_list_does_not_have_is_refused(
    league: FakeSleeperAPI, api: TestClient, position: str
) -> None:
    with api:
        assert api.get(f"{ROUTE}/free", params={**USER, "position": position}).status_code == 422


def test_a_username_is_needed_and_checked(league: FakeSleeperAPI, api: TestClient) -> None:
    with api:
        assert api.get(f"{ROUTE}/free").status_code == 422
        assert api.get(f"{ROUTE}/free", params={"user": "no one!"}).status_code == 422


def test_an_access_key_is_asked_for_where_one_is_set(league: FakeSleeperAPI) -> None:
    app = create_app(Settings(environment="test", api_token=SecretStr("k" * 40)))
    with TestClient(app) as locked:
        assert locked.get(f"{ROUTE}/free", params=USER).status_code == 401


# ------------------------------------------------------------------------------ ESPN

ESPN_FREE = f"/api/v1/espn/leagues/{espn.LEAGUE}/free"


@pytest.fixture
def read() -> Any:
    app = create_app(Settings(environment="test", api_requests_per_minute=100_000))
    with TestClient(app) as client:
        yield client


def test_the_free_players_of_an_espn_league(read: TestClient) -> None:
    page = espn._send(read)
    body = _get(read, ESPN_FREE)
    assert {row["player"]["name"] for row in body["players"]} == {
        "Fay Free",
        "Fab Free",
        "Sam Smith",
        "Sue Smith",
    }
    first, move = body["players"][0], page["moves"][0]
    assert first["player"]["playerId"] == move["add"]["playerId"]
    assert first["gain"] == move["gain"]
    for row in body["players"]:
        asked = _get(read, espn.SWAP, add=row["player"]["playerId"])
        assert (row["gain"], row["drop"]) == (asked["gain"], asked["drop"])


def test_one_position_of_an_espn_league(read: TestClient) -> None:
    espn._send(read)
    body = _get(read, ESPN_FREE, position="RB")
    assert [row["player"]["name"] for row in body["players"]] == ["Fay Free"]


def test_an_espn_league_not_read_yet_is_a_404(read: TestClient) -> None:
    assert read.get(ESPN_FREE).status_code == 404


# ------------------------------------------------------------------- off the event loop


def _watch_pricing(monkeypatch: pytest.MonkeyPatch) -> list[bool]:
    """Notes, each time the list is priced, whether an event loop runs on that thread."""
    import asyncio

    from ontheclock.waivers.free_list import free_players as priced

    on_loop: list[bool] = []

    def watched(*args: Any, **kwargs: Any) -> Any:
        try:
            asyncio.get_running_loop()
        except RuntimeError:
            on_loop.append(False)
        else:
            on_loop.append(True)
        return priced(*args, **kwargs)

    monkeypatch.setattr("ontheclock.api.swap.free_players", watched)
    return on_loop


def test_a_sleeper_list_is_priced_off_the_event_loop(
    league: FakeSleeperAPI, api: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    on_loop = _watch_pricing(monkeypatch)
    with api:
        _get(api, f"{ROUTE}/free", **USER)
        _get(api, f"{ROUTE}/free", position="RB", **USER)
    assert on_loop == [False, False]


def test_an_espn_list_is_priced_off_the_event_loop(
    read: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    espn._send(read)
    on_loop = _watch_pricing(monkeypatch)
    _get(read, ESPN_FREE)
    assert on_loop == [False]


def test_the_list_waits_its_turn_like_the_accounts_other_calculations(
    league: FakeSleeperAPI, api: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    from ontheclock.api import swap
    from ontheclock.api.turns import TooManyWaiting, turns_of

    with api:
        asked: list[Any] = []
        queue = turns_of(api.app)  # type: ignore[arg-type]
        run = queue.run

        async def noted(caller: str, work: Any, *args: Any, **kwargs: Any) -> Any:
            asked.append(work)
            return await run(caller, work, *args, **kwargs)

        monkeypatch.setattr(queue, "run", noted)
        _get(api, f"{ROUTE}/free", **USER)
        assert swap._free_of in asked

        async def full(*_: Any, **__: Any) -> Any:
            raise TooManyWaiting

        monkeypatch.setattr(queue, "run", full)
        response = api.get(f"{ROUTE}/free", params=USER)
    assert response.status_code == 429
    assert response.headers["Retry-After"] == "30"
