"""When a practice draft was finished and a sheet printed (#2979): kept per account, newer
wins, exported and deleted with the account."""

from __future__ import annotations

import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from ontheclock.board.notes import MAX_PREP_PER_ACCOUNT, NoteStore
from ontheclock.sealing import DataKey
from tests.unit.test_league_imports import imports_api, new_account

PATH = "/api/v1/prep-done/sleeper:123"
NOTHING = {"practicedAt": None, "printed": None}


@pytest.fixture
def client(tmp_path: Path) -> Iterator[TestClient]:
    with imports_api(tmp_path) as api:
        yield api


@pytest.fixture
def auth(client: TestClient) -> dict[str, str]:
    return new_account(client)


def sheet(at: int, **more: Any) -> dict[str, Any]:
    return {
        "at": at,
        "spot": 5,
        "teams": 12,
        "scoring": "ppr",
        "dateMs": None,
        "auction": False,
        "lineup": "1qb",
        **more,
    }


def put(client: TestClient, auth: dict[str, str], body: dict[str, Any]) -> dict[str, Any]:
    answer = client.put(PATH, json=body, headers=auth)
    assert answer.status_code == 200, answer.text
    return dict(answer.json())


def test_each_is_kept_and_the_newer_wins(client: TestClient, auth: dict[str, str]) -> None:
    assert client.get(PATH, headers=auth).json() == NOTHING
    put(client, auth, {"practicedAt": 2000})
    put(client, auth, {"printed": sheet(3000)})
    late = put(client, auth, {"practicedAt": 1000, "printed": sheet(1000, spot=9)})
    assert late == {"practicedAt": 2000, "printed": sheet(3000)}
    assert put(client, auth, {}) == late
    again = put(client, auth, {"practicedAt": 4000, "printed": sheet(5000, spot=9)})
    assert client.get(PATH, headers=auth).json() == again
    assert again["printed"]["spot"] == 9


def test_a_time_ahead_of_the_server_is_brought_back(
    client: TestClient, auth: dict[str, str]
) -> None:
    ahead = int(time.time() * 1000) + 10**10
    saved = put(client, auth, {"practicedAt": ahead, "printed": sheet(ahead)})
    now = int(time.time() * 1000)
    assert saved["practicedAt"] <= now
    assert saved["printed"]["at"] <= now


@pytest.mark.parametrize(
    "body",
    [
        {"practicedAt": -1},
        {"practicedAt": 10**20},
        {"printed": sheet(1, scoring="custom")},
        {"printed": sheet(1, lineup="3qb")},
        {"printed": sheet(1, teams=0)},
        {"printed": {"at": 1}},
        {"notes": "text"},
    ],
)
def test_limits(client: TestClient, auth: dict[str, str], body: dict[str, Any]) -> None:
    assert client.put(PATH, json=body, headers=auth).status_code == 422


@pytest.mark.parametrize("league", ["none", "typed:1", "sleeper:", "sleeper:a%20b"])
def test_only_a_real_league(client: TestClient, auth: dict[str, str], league: str) -> None:
    assert client.get(f"/api/v1/prep-done/{league}", headers=auth).status_code in (404, 422)


def test_no_key_no_answer(client: TestClient) -> None:
    assert client.get(PATH).status_code == 401
    assert client.put(PATH, json={"practicedAt": 1}).status_code == 401


def test_one_account_cant_read_another_and_deleting_removes_it(tmp_path: Path) -> None:
    with imports_api(tmp_path) as api:
        mine, theirs = new_account(api, "one"), new_account(api, "two")
        api.put(PATH, json={"practicedAt": 2345}, headers=mine)
        assert api.get(PATH, headers=theirs).json() == NOTHING
        export = api.get("/api/v1/account/data", headers=mine)
        assert "2345" in export.text
        assert '"draftPrep": []' in api.get("/api/v1/account/data", headers=theirs).text.replace(
            '"draftPrep":[]', '"draftPrep": []'
        )
        gone = api.request("DELETE", "/api/v1/account", json={"confirm": "one"}, headers=mine)
        assert gone.status_code < 300, gone.text


def test_ten_leagues_the_newest_kept_and_nothing_readable_on_disk(tmp_path: Path) -> None:
    store = NoteStore(tmp_path / "notes.sqlite3", key=DataKey("k" * 43))
    for n in range(MAX_PREP_PER_ACCOUNT + 2):
        store.merge_prep_done("a", f"sleeper:{n}", lambda _: '{"practicedAt": 1}')
    assert len(store.preps_done("a")) == MAX_PREP_PER_ACCOUNT
    assert store.prep_done("a", "sleeper:0") is None
    assert store.prep_done("a", "sleeper:11") == '{"practicedAt": 1}'
    assert store.prep_done("b", "sleeper:11") is None
    assert store.count("a") == MAX_PREP_PER_ACCOUNT
    assert store.delete_account("a") == MAX_PREP_PER_ACCOUNT
    assert store.preps_done("a") == []
    store.close()
    assert b"practicedAt" not in (tmp_path / "notes.sqlite3").read_bytes()
