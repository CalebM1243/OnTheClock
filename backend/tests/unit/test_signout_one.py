"""Signing out one browser or extension from Account (issue #2313)."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from ontheclock.accounts import MAX_SESSIONS_PER_ACCOUNT, AccountStore
from ontheclock.alerts_push.store import PushStore
from ontheclock.sealing import DataKey
from ontheclock.signin import SESSION_COOKIE
from tests.unit.test_signout_phones import DATA_KEY, ORIGIN, SAME_SITE, World, _phone

ONE = "/auth/signout-one"


@pytest.fixture
def world(tmp_path: Path) -> World:
    return World(tmp_path)


@pytest.fixture
def api(world: World) -> Iterator[TestClient]:
    app = world.app()
    with TestClient(app, base_url=ORIGIN, follow_redirects=False) as client:
        store: PushStore = app.state.alerts_store
        store.add(world.friend_id, _phone("one"))
        yield client


def _bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def _sessions(api: TestClient, token: str) -> list[dict[str, Any]]:
    answer = api.get("/api/v1/account", headers=_bearer(token))
    assert answer.status_code == 200, answer.text
    assert token not in answer.text
    listed: list[dict[str, Any]] = answer.json()["sessions"]
    return listed


def _works(api: TestClient, token: str) -> bool:
    return api.get("/api/v1/account", headers=_bearer(token)).status_code == 200


def test_the_list_marks_this_one(api: TestClient, world: World) -> None:
    first = _sessions(api, world.first)
    second = _sessions(api, world.second)
    assert [s["current"] for s in first] == [True, False]
    assert [s["current"] for s in second] == [False, True]
    assert [s["id"] for s in first] == [s["id"] for s in second]
    assert all(s["lastUsedAt"] >= s["createdAt"] for s in first)


def test_ending_one_leaves_the_others_and_the_phones(api: TestClient, world: World) -> None:
    other = _sessions(api, world.first)[1]["id"]
    answer = api.post(ONE, json={"session": other}, headers=_bearer(world.first))
    assert answer.status_code == 204, answer.text
    assert not _works(api, world.second)
    assert _works(api, world.first)
    assert _works(api, world.sam_session)
    phones: PushStore = api.app.state.alerts_store  # type: ignore[attr-defined]
    assert len(phones.devices(world.friend_id)) == 1
    again = api.post(ONE, json={"session": other}, headers=_bearer(world.first))
    assert again.status_code == 404


def test_another_accounts_number_is_not_there(api: TestClient, world: World) -> None:
    theirs = _sessions(api, world.sam_session)[0]["id"]
    wrong = api.post(ONE, json={"session": theirs}, headers=_bearer(world.first))
    missing = api.post(ONE, json={"session": 999_999}, headers=_bearer(world.first))
    assert wrong.status_code == missing.status_code == 404
    assert wrong.json() == missing.json()
    assert _works(api, world.sam_session)


def test_only_a_live_sign_in_from_our_own_pages_may_ask(api: TestClient, world: World) -> None:
    mine = _sessions(api, world.first)[0]["id"]
    body = {"session": mine}
    assert api.post(ONE, json=body).status_code == 401
    assert api.post(ONE).status_code == 401
    assert api.post(ONE, json=body, headers=_bearer("t" * 40)).status_code == 401
    api.cookies.set(SESSION_COOKIE, world.first)
    evil = {"Origin": "https://evil.example"}
    assert api.post(ONE, json=body, headers=evil).status_code == 403
    assert api.post(ONE, json={"session": "all"}, headers=SAME_SITE).status_code == 422
    assert api.post(ONE, json=body, headers=SAME_SITE).status_code == 204
    # It was its own: an ended sign-in can end nothing more.
    assert api.post(ONE, json=body, headers=SAME_SITE).status_code == 401


def test_one_sign_in_and_the_most_an_account_keeps(tmp_path: Path) -> None:
    with AccountStore(tmp_path / "accounts.sqlite3", key=DataKey(DATA_KEY)) as store:
        store.allow_email("jo@example.com")
        jo = store.account_for_google("jo-sub", "jo@example.com")
        store.start_session(jo.id, "web")
        assert len(store.sessions_of(jo.id)) == 1
        for _ in range(MAX_SESSIONS_PER_ACCOUNT + 1):
            store.start_session(jo.id, "web")
        listed = store.sessions_of(jo.id)
        assert len(listed) == MAX_SESSIONS_PER_ACCOUNT
        assert store.end_session_numbered(jo.id, listed[0].id)
        assert not store.end_session_numbered(jo.id, listed[0].id)
        assert len(store.sessions_of(jo.id)) == MAX_SESSIONS_PER_ACCOUNT - 1
