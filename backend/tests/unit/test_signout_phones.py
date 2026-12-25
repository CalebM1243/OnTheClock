"""Sign-out: "sign out everywhere else" on the account, and the operator's sign out and
removal from the invite list."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import SecretStr

from ontheclock.accounts import AccountStore
from ontheclock.alerts_push.store import PushStore
from ontheclock.alerts_push.webpush import Subscription
from ontheclock.api.auth import form_token
from ontheclock.config import Settings
from ontheclock.main import create_app
from ontheclock.sealing import DataKey
from ontheclock.signin import SESSION_COOKIE
from tests.unit.test_alerts_webpush import AUTH, UA_PUBLIC

DATA_KEY = "d" * 44
ORIGIN = "https://testserver"
ADMIN = "boss@example.com"
FRIEND = "friend@example.com"
SAME_SITE = {"Origin": ORIGIN}


def _phone(name: str) -> Subscription:
    return Subscription.checked(f"https://web.push.apple.com/{name}", UA_PUBLIC, AUTH)


class World:
    """An accounts file with an operator, a friend (two sessions) and a stranger, and a
    phone or two for each."""

    def __init__(self, path: Path) -> None:
        self.path = path
        with AccountStore(path / "accounts.sqlite3", key=DataKey(DATA_KEY)) as store:
            store.allow_email(FRIEND)
            store.allow_email("sam@example.com")
            admin = store.account_for_google("admin-sub", ADMIN)
            friend = store.account_for_google("friend-sub", FRIEND)
            sam = store.account_for_google("sam-sub", "sam@example.com")
            self.admin_id, self.friend_id, self.sam_id = admin.id, friend.id, sam.id
            self.admin_name, self.friend_name = admin.name, friend.name
            self.admin_web = store.start_session(admin.id, "web")[1]
            self.first = store.start_session(friend.id, "extension")[1]
            self.second = store.start_session(friend.id, "extension")[1]
            self.sam_session = store.start_session(sam.id, "extension")[1]

    def app(self) -> FastAPI:
        return create_app(
            Settings(
                environment="production",
                accounts_db=self.path / "accounts.sqlite3",
                data_key=SecretStr(DATA_KEY),
                api_token=SecretStr("t" * 40),
                admin_emails=ADMIN,
                public_url=ORIGIN,
                api_requests_per_minute=100_000,
            )
        )


@pytest.fixture
def world(tmp_path: Path) -> World:
    return World(tmp_path)


@pytest.fixture
def api(world: World) -> Iterator[TestClient]:
    app = world.app()
    with TestClient(app, base_url=ORIGIN, follow_redirects=False) as client:
        store: PushStore = app.state.alerts_store
        store.add(world.friend_id, _phone("one"))
        store.add(world.friend_id, _phone("two"))
        store.add(world.sam_id, _phone("sams"))
        yield client


def _phones(api: TestClient, account: int) -> int:
    store: PushStore = api.app.state.alerts_store  # type: ignore[attr-defined]
    return len(store.devices(account))


def _bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def test_signing_out_everywhere_else_keeps_this_one_and_removes_the_phones(
    api: TestClient, world: World
) -> None:
    answer = api.post("/auth/signout-others", headers=_bearer(world.first))
    assert answer.status_code == 200
    assert answer.json() == {"sessionsEnded": 1, "phonesRemoved": 2}
    assert api.get("/auth/me", headers=_bearer(world.first)).json()["signedIn"] is True
    assert api.get("/auth/me", headers=_bearer(world.second)).json()["signedIn"] is False
    assert _phones(api, world.friend_id) == 0


def test_another_accounts_sessions_and_phones_are_left_alone(api: TestClient, world: World) -> None:
    api.post("/auth/signout-others", headers=_bearer(world.first))
    assert _phones(api, world.sam_id) == 1
    assert api.get("/auth/me", headers=_bearer(world.sam_session)).json()["signedIn"] is True


def test_signing_out_elsewhere_needs_a_session(api: TestClient) -> None:
    assert api.post("/auth/signout-others").status_code in (401, 403)
    assert api.post("/auth/signout-others", headers=_bearer("x" * 40)).status_code == 401


def test_a_cookie_may_not_sign_out_elsewhere_from_another_site(
    api: TestClient, world: World
) -> None:
    api.cookies.set(SESSION_COOKIE, world.first)
    wrong = api.post("/auth/signout-others", headers={"Origin": "https://evil.example"})
    assert wrong.status_code == 403
    assert _phones(api, world.friend_id) == 2
    assert api.post("/auth/signout-others", headers=SAME_SITE).status_code == 200
    assert _phones(api, world.friend_id) == 0


def _admin(api: TestClient, world: World) -> str:
    api.cookies.set(SESSION_COOKIE, world.admin_web)
    return form_token(world.admin_web)


def test_the_operators_sign_out_removes_the_phones(api: TestClient, world: World) -> None:
    csrf = _admin(api, world)
    data = {"name": world.friend_name, "csrf": csrf}
    assert api.post("/admin/signout", data=data, headers=SAME_SITE).status_code == 303
    assert _phones(api, world.friend_id) == 0
    assert api.get("/auth/me", headers=_bearer(world.first)).json()["signedIn"] is False
    assert _phones(api, world.sam_id) == 1


def test_taking_an_email_off_the_list_removes_the_phones(api: TestClient, world: World) -> None:
    csrf = _admin(api, world)
    data: dict[str, Any] = {"email": FRIEND, "csrf": csrf}
    assert api.post("/admin/disallow", data=data, headers=SAME_SITE).status_code == 303
    assert _phones(api, world.friend_id) == 0
    assert _phones(api, world.sam_id) == 1


def test_removal_from_the_list_takes_phones_with_no_session_left(
    api: TestClient, world: World
) -> None:
    accounts: AccountStore = api.app.state.accounts  # type: ignore[attr-defined]
    accounts.end_sessions(world.friend_name)
    csrf = _admin(api, world)
    api.post("/admin/disallow", data={"email": FRIEND, "csrf": csrf}, headers=SAME_SITE)
    assert _phones(api, world.friend_id) == 0


def test_a_phone_added_while_the_session_ends_is_not_kept(
    api: TestClient, world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    accounts: AccountStore = api.app.state.accounts  # type: ignore[attr-defined]
    store: PushStore = api.app.state.alerts_store  # type: ignore[attr-defined]
    add = store.add

    def add_then_sign_out(account: int, subscription: Subscription) -> None:
        add(account, subscription)
        accounts.end_session(world.first)

    monkeypatch.setattr(store, "add", add_then_sign_out)
    body = {
        "endpoint": "https://web.push.apple.com/late",
        "keys": {"p256dh": UA_PUBLIC, "auth": AUTH},
    }
    answer = api.post("/api/v1/alerts/devices", json=body, headers=_bearer(world.first))
    assert answer.status_code == 401
    assert _phones(api, world.friend_id) == 2


def test_an_operator_staying_on_the_list_keeps_their_phones(api: TestClient, world: World) -> None:
    store: PushStore = api.app.state.alerts_store  # type: ignore[attr-defined]
    store.add(world.admin_id, _phone("boss"))
    csrf = _admin(api, world)
    api.post("/admin/disallow", data={"email": ADMIN, "csrf": csrf}, headers=SAME_SITE)
    assert _phones(api, world.admin_id) == 1


def test_the_store_removes_every_phone_of_one_account(api: TestClient, world: World) -> None:
    store: PushStore = api.app.state.alerts_store  # type: ignore[attr-defined]
    assert store.remove_all(world.friend_id) == 2
    assert store.remove_all(world.friend_id) == 0
    assert store.count(world.sam_id) == 1
