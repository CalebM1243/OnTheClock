"""A Yahoo league kept with the account (issue #1395): the number only, and only while the
account is connected to Yahoo. A made-up league and a made-up Yahoo."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from ontheclock.saved_league import LeagueChoice, SavedLeagues
from tests.yahoo_season.app import (
    bearer,
    connect,
    made_up_world,
    make_account,
    settings,
)
from tests.yahoo_season.fake_yahoo import FakeYahoo

LEAGUE = "/api/v1/account/league"
YAHOO = {"platform": "yahoo", "leagueId": "461000006288", "username": None}
ESPN = {"platform": "espn", "leagueId": "24681357", "username": None}
NOTHING = {"platform": None, "leagueId": None, "username": None}


@pytest.fixture
def world(tmp_path: Path) -> Iterator[tuple[TestClient, str]]:
    _, key = make_account(tmp_path, "jake")
    with made_up_world(FakeYahoo(), settings(tmp_path)) as (_, api):
        yield api, key


def _put(api: TestClient, key: str, body: object) -> Any:
    return api.put(LEAGUE, json=body, headers=bearer(key))


def _get(api: TestClient, key: str) -> Any:
    return api.get(LEAGUE, headers=bearer(key)).json()


def test_a_connected_account_keeps_the_number_of_its_yahoo_league(
    world: tuple[TestClient, str],
) -> None:
    api, key = world
    connect(api, key)
    assert _put(api, key, YAHOO).status_code == 204
    assert _get(api, key) == YAHOO


def test_without_a_connection_a_yahoo_league_is_not_kept(world: tuple[TestClient, str]) -> None:
    api, key = world
    assert _put(api, key, YAHOO).status_code == 409
    assert _get(api, key) == NOTHING


def test_disconnecting_clears_it_and_a_device_cannot_bring_it_back(
    world: tuple[TestClient, str],
) -> None:
    api, key = world
    connect(api, key)
    _put(api, key, YAHOO)
    assert api.delete("/api/v1/yahoo/account", headers=bearer(key)).status_code == 200
    assert _get(api, key) == NOTHING
    assert _put(api, key, YAHOO).status_code == 409
    connect(api, key)
    assert _get(api, key) == NOTHING  # cleared, not only hidden


def test_disconnecting_leaves_another_sites_league(world: tuple[TestClient, str]) -> None:
    api, key = world
    connect(api, key)
    _put(api, key, ESPN)
    api.delete("/api/v1/yahoo/account", headers=bearer(key))
    assert _get(api, key) == ESPN


@pytest.mark.parametrize(
    "bad",
    [
        {**YAHOO, "leagueId": "461000006"},
        {**YAHOO, "leagueId": "4" * 14},
        {**YAHOO, "username": "me"},
    ],
)
def test_a_wrong_number_or_a_username_is_refused(
    world: tuple[TestClient, str], bad: dict[str, object]
) -> None:
    api, key = world
    connect(api, key)
    assert _put(api, key, bad).status_code == 422


def test_disconnecting_while_it_is_being_saved_leaves_nothing(
    world: tuple[TestClient, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    api, key = world
    connect(api, key)
    save = SavedLeagues.save

    def disconnected_first(self: SavedLeagues, account_id: int, choice: LeagueChoice) -> None:
        assert api.delete("/api/v1/yahoo/account", headers=bearer(key)).status_code == 200
        save(self, account_id, choice)

    with monkeypatch.context() as patch:
        patch.setattr(SavedLeagues, "save", disconnected_first)
        assert _put(api, key, YAHOO).status_code == 409
    connect(api, key)
    assert _get(api, key) == NOTHING  # cleared, not only hidden
