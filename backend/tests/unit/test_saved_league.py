"""The league an account has saved, so a second device knows it (issue #1319):
``GET`` and ``PUT /api/v1/account/league``. Made-up leagues and names."""

from __future__ import annotations

import json
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import SecretStr

from ontheclock.accounts import AccountStore
from ontheclock.config import Settings
from ontheclock.main import create_app
from ontheclock.saved_league import SavedLeagues
from ontheclock.sealing import DataKey

LEAGUE = "/api/v1/account/league"
DATA_KEY = "k" * 44
SLEEPER = {"platform": "sleeper", "leagueId": "1179000000000000001", "username": "Some_Manager"}
ESPN = {"platform": "espn", "leagueId": "24681357", "username": None}
NOTHING = {"platform": None, "leagueId": None, "username": None}


def _bearer(key: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {key}"}


@pytest.fixture
def path(tmp_path: Path) -> Path:
    return tmp_path / "accounts.sqlite3"


@pytest.fixture
def keys(path: Path) -> dict[str, str]:
    with AccountStore(path, key=DataKey(DATA_KEY)) as store:
        return {name: store.create(name)[1] for name in ("jake", "sam")}


@pytest.fixture
def app(path: Path, keys: dict[str, str]) -> FastAPI:
    del keys
    return create_app(Settings(environment="test", accounts_db=path, data_key=SecretStr(DATA_KEY)))


@pytest.fixture
def api(app: FastAPI) -> Iterator[TestClient]:
    with TestClient(app) as client:
        yield client


def _put(api: TestClient, body: object, key: str) -> Any:
    return api.put(LEAGUE, json=body, headers=_bearer(key))


def _get(api: TestClient, key: str) -> Any:
    return api.get(LEAGUE, headers=_bearer(key))


@pytest.mark.parametrize("league", [SLEEPER, ESPN])
def test_a_league_is_saved_and_read_back_by_its_own_account_only(
    api: TestClient, keys: dict[str, str], league: dict[str, object]
) -> None:
    assert _get(api, keys["jake"]).json() == NOTHING
    assert _put(api, league, keys["jake"]).status_code == 204
    read = _get(api, keys["jake"])
    assert read.json() == league
    assert read.headers["Cache-Control"] == "no-store"
    assert _get(api, keys["sam"]).json() == NOTHING


def test_the_newest_choice_replaces_the_one_before(api: TestClient, keys: dict[str, str]) -> None:
    _put(api, SLEEPER, keys["jake"])
    _put(api, ESPN, keys["jake"])
    assert _get(api, keys["jake"]).json() == ESPN


def test_the_sleeper_name_is_kept_when_another_site_is_picked(
    app: FastAPI, api: TestClient, keys: dict[str, str]
) -> None:
    """A person with leagues on both sites: Your career still has their Sleeper name."""
    store: AccountStore = app.state.accounts
    saved = SavedLeagues(store)
    jake = store.get("jake").id
    assert saved.sleeper_name(jake) is None
    _put(api, ESPN, keys["jake"])
    assert saved.sleeper_name(jake) is None
    _put(api, SLEEPER, keys["jake"])
    _put(api, ESPN, keys["jake"])
    _put(api, {**ESPN, "leagueId": "99"}, keys["jake"])  # and the next one after it
    assert saved.sleeper_name(jake) == "Some_Manager"
    assert _get(api, keys["jake"]).json() == {**ESPN, "leagueId": "99"}
    assert saved.sleeper_name(store.get("sam").id) is None
    exported = api.get("/api/v1/account/data", headers=_bearer(keys["jake"])).json()
    assert "Some_Manager" in json.dumps(exported)
    _put(api, {**SLEEPER, "username": "Other_Name"}, keys["jake"])
    assert saved.sleeper_name(jake) == "Other_Name"


@pytest.mark.parametrize(
    "bad",
    [
        {**SLEEPER, "platform": "yahoo"},
        {**SLEEPER, "leagueId": "12; DROP"},
        {**SLEEPER, "leagueId": "1" * 26},
        {**SLEEPER, "leagueId": "١١٧٩٠٠"},
        {**SLEEPER, "username": None},
        {**SLEEPER, "username": "a" * 41},
        {**SLEEPER, "username": "<script>"},
        {**SLEEPER, "username": "name\n"},
        {**ESPN, "leagueId": "1" * 21},
        {**ESPN, "username": "extra"},
        {**SLEEPER, "note": "x"},
        {},
    ],
)
def test_a_value_the_league_page_would_refuse_is_not_saved(
    api: TestClient, keys: dict[str, str], bad: dict[str, object]
) -> None:
    assert _put(api, bad, keys["jake"]).status_code == 422
    assert _get(api, keys["jake"]).json() == NOTHING


def test_a_big_body_is_refused(api: TestClient, keys: dict[str, str]) -> None:
    assert _put(api, {**SLEEPER, "username": "a" * 2000}, keys["jake"]).status_code == 413


def test_it_needs_a_key_and_the_shared_token_has_no_account(api: TestClient) -> None:
    assert api.get(LEAGUE).status_code == 401
    assert api.put(LEAGUE, json=SLEEPER).status_code == 401
    token = "t" * 40
    with TestClient(create_app(Settings(environment="test", api_token=SecretStr(token)))) as other:
        assert other.get(LEAGUE, headers=_bearer(token)).status_code == 409


def test_the_file_holds_neither_the_name_nor_the_league_in_the_clear(
    api: TestClient, keys: dict[str, str], path: Path
) -> None:
    _put(api, SLEEPER, keys["jake"])
    held = b"".join(p.read_bytes() for p in path.parent.glob(f"{path.name}*"))
    assert b"Some_Manager" not in held
    assert b"1179000000000000001" not in held


def test_the_account_page_lists_it_and_deleting_the_account_removes_it(
    app: FastAPI, api: TestClient, keys: dict[str, str]
) -> None:
    _put(api, SLEEPER, keys["jake"])
    _put(api, ESPN, keys["sam"])
    kept = api.get("/api/v1/account", headers=_bearer(keys["jake"])).json()["kept"]
    assert {"what": "The league you follow, so your other devices know it", "count": 1} in kept
    deleted = api.request(
        "DELETE", "/api/v1/account", json={"confirm": "jake"}, headers=_bearer(keys["jake"])
    )
    assert deleted.status_code == 200
    store: AccountStore = app.state.accounts
    assert _league_rows(store) == [store.get("sam").id]


def _league_rows(store: AccountStore) -> list[int]:
    return [row[0] for row in store._db.execute("SELECT account_id FROM saved_leagues")]


def test_a_row_an_older_server_left_behind_goes_at_the_next_start(path: Path) -> None:
    with AccountStore(path) as store:
        gone, stays = store.create("jake")[0], store.create("sam")[0]
        store.save_league(gone.id, "made up")
        store.save_league(stays.id, "made up too")
        store._db.execute("DELETE FROM accounts WHERE id = ?", (gone.id,))  # as the old delete
    with AccountStore(path) as store:
        assert _league_rows(store) == [stays.id]


@pytest.mark.parametrize("how", ["delete", "delete_own"])
def test_every_way_of_deleting_an_account_drops_the_row(path: Path, how: str) -> None:
    with AccountStore(path) as store:
        account = store.create("jake")[0]
        store.save_league(account.id, "made up")
        if how == "delete":
            store.delete("jake")
        else:
            store.delete_own(account.id)
        assert store.saved_league(account.id) is None
        assert _league_rows(store) == []
        store.save_league(account.id, "late")  # a request that was let in before the delete
        assert _league_rows(store) == []


def test_a_row_written_without_a_data_key_is_sealed_once_there_is_one(path: Path) -> None:
    with AccountStore(path) as store:
        account = store.create("jake")[0]
        store.save_league(account.id, "Some_Manager")
    with AccountStore(path, key=DataKey(DATA_KEY)) as store:
        assert store.saved_league(account.id) == "Some_Manager"
    assert b"Some_Manager" not in path.read_bytes()
    with AccountStore(path) as store:  # the key gone: unreadable, never garbage
        assert store.saved_league(account.id) is None


def test_saving_reads_no_account_again_and_the_same_choice_is_not_written_twice(
    path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """It holds the lock every request waits for, so it must not grow with the accounts."""
    with AccountStore(path, key=DataKey(DATA_KEY)) as store:
        account = store.create("jake")[0]

        def refuse() -> None:
            raise AssertionError("the accounts were read again")

        monkeypatch.setattr(store, "_reload", refuse)
        store.save_league(account.id, "first")
        store.save_league(account.id, "second")
        row = "SELECT choice FROM saved_leagues"
        kept = store._db.execute(row).fetchall()
        store.save_league(account.id, "second")
        assert store._db.execute(row).fetchall() == kept
        assert store.saved_league(account.id) == "second"
        monkeypatch.undo()
