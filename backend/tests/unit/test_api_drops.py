"""``drops`` on a (fake) live Sleeper league and on a league read on ESPN: what a free
player is worth with each player of the roster dropped, in the swap route's own numbers."""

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
ESPN_DROPS = f"/api/v1/espn/leagues/{espn.LEAGUE}/drops"


@pytest.fixture
def league(fake_sleeper: FakeSleeperAPI) -> FakeSleeperAPI:
    install(fake_sleeper)
    return fake_sleeper


@pytest.fixture
def api() -> TestClient:
    return TestClient(create_app(Settings(environment="test", api_requests_per_minute=100_000)))


@pytest.fixture
def read() -> Any:
    app = create_app(Settings(environment="test", api_requests_per_minute=100_000))
    with TestClient(app) as client:
        yield client


def _get(api: TestClient, path: str, **query: str) -> dict[str, Any]:
    response = api.get(path, params=query)
    assert response.status_code == 200, response.text
    body: dict[str, Any] = response.json()
    return body


def _first_free(api: TestClient) -> str:
    row = _get(api, f"{ROUTE}/free", **USER)["players"][0]
    name: str = row["player"]["playerId"]
    return name


def test_everyone_on_the_roster_is_a_choice(league: FakeSleeperAPI, api: TestClient) -> None:
    with api:
        add = _first_free(api)
        body = _get(api, f"{ROUTE}/drops", **USER, add=add)
    assert {choice["player"]["playerId"] for choice in body["choices"]} == set(MINE)
    assert body["add"]["playerId"] == add
    assert body["reasons"] == []
    assert body["week"] == 11
    assert body["projectionsAt"] is not None


def test_each_choice_is_the_swap_routes_answer(league: FakeSleeperAPI, api: TestClient) -> None:
    with api:
        add = _first_free(api)
        body = _get(api, f"{ROUTE}/drops", **USER, add=add)
        page = _get(api, f"{ROUTE}/swap", **USER, add=add)
        for choice in body["choices"]:
            asked = _get(api, f"{ROUTE}/swap", **USER, add=add, drop=choice["player"]["playerId"])
            assert (choice["reason"] is None) is asked["allowed"]
            if asked["allowed"]:
                assert choice["gain"] == asked["gain"]
            else:
                assert choice["gain"] is None
                assert choice["reason"] == asked["reasons"][0]
    assert body["weeks"] == page["weeks"]
    marked = [choice for choice in body["choices"] if choice["pages"]]
    assert [choice["player"]["playerId"] for choice in marked] == [page["drop"]["playerId"]]
    assert marked[0]["gain"] == page["gain"]
    assert body["choices"][0]["gain"] == page["gain"]


def test_a_player_on_the_team_has_no_choices(league: FakeSleeperAPI, api: TestClient) -> None:
    with api:
        body = _get(api, f"{ROUTE}/drops", **USER, add=sorted(MINE)[0])
    assert body["choices"] == []
    assert len(body["reasons"]) == 1
    assert "already on your team" in body["reasons"][0]


def test_a_name_nobody_has_is_a_404(league: FakeSleeperAPI, api: TestClient) -> None:
    with api:
        response = api.get(f"{ROUTE}/drops", params={**USER, "add": "Nobody Atall"})
    assert response.status_code == 404


def test_a_player_and_a_username_are_needed(league: FakeSleeperAPI, api: TestClient) -> None:
    with api:
        assert api.get(f"{ROUTE}/drops", params=USER).status_code == 422
        assert api.get(f"{ROUTE}/drops", params={"add": "fa"}).status_code == 422
        bad = api.get(f"{ROUTE}/drops", params={"user": "not a name!", "add": "fa"})
        assert bad.status_code == 422


def test_an_access_key_is_asked_for_where_one_is_set(league: FakeSleeperAPI) -> None:
    settings = Settings(environment="test", api_token=SecretStr("k" * 32))
    with TestClient(create_app(settings)) as locked:
        response = locked.get(f"{ROUTE}/drops", params={**USER, "add": "fa"})
    assert response.status_code == 401


def test_the_choices_of_an_espn_league(read: TestClient) -> None:
    espn._send(read)
    body = _get(read, ESPN_DROPS, add="Fay Free")
    assert body["add"]["name"] == "Fay Free"
    assert body["choices"]
    for choice in body["choices"]:
        asked = _get(read, espn.SWAP, add="Fay Free", drop=choice["player"]["playerId"])
        assert (choice["reason"] is None) is asked["allowed"]
        if asked["allowed"]:
            assert choice["gain"] == asked["gain"]
    page = _get(read, espn.SWAP, add="Fay Free")
    if page["drop"] is not None:
        marked = [c["player"]["playerId"] for c in body["choices"] if c["pages"]]
        assert marked == [page["drop"]["playerId"]]


def test_an_espn_league_not_read_yet_is_a_404(read: TestClient) -> None:
    assert read.get(ESPN_DROPS, params={"add": "Fay Free"}).status_code == 404


def test_a_name_that_fits_two_players_lists_both(read: TestClient) -> None:
    espn._send(read)
    response = read.get(ESPN_DROPS, params={"add": "Smith"})
    assert response.status_code == 422
    assert len(response.json()["detail"]["choices"]) == 2


def test_the_choices_are_priced_off_the_event_loop_in_the_callers_turn(
    league: FakeSleeperAPI, api: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    import asyncio

    from ontheclock.api.turns import TooManyWaiting, turns_of
    from ontheclock.waivers.drop_choices import drop_choices as priced

    on_loop: list[bool] = []

    def watched(*args: Any, **kwargs: Any) -> Any:
        try:
            asyncio.get_running_loop()
        except RuntimeError:
            on_loop.append(False)
        else:
            on_loop.append(True)
        return priced(*args, **kwargs)

    monkeypatch.setattr("ontheclock.api.swap.drop_choices", watched)
    with api:
        add = _first_free(api)
        _get(api, f"{ROUTE}/drops", **USER, add=add)
        assert on_loop == [False]

        async def full(*_: Any, **__: Any) -> Any:
            raise TooManyWaiting

        monkeypatch.setattr(turns_of(api.app), "run", full)  # type: ignore[arg-type]
        response = api.get(f"{ROUTE}/drops", params={**USER, "add": add})
    assert response.status_code == 429
