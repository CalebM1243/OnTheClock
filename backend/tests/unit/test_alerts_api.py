"""Turning phone alerts on and off, the test alert, and what is kept."""

from __future__ import annotations

import asyncio
import contextlib
import logging
import sqlite3
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from ontheclock.accounts import AccountStore
from ontheclock.alerts_push.store import (
    MAX_DEVICES,
    PUSH_FILE,
    Kind,
    Message,
    Setting,
    opened_push_store,
)
from ontheclock.alerts_push.webpush import Sender, Subscription
from ontheclock.config import Settings
from ontheclock.damaged import DataHealth
from ontheclock.main import create_app
from ontheclock.sealing import DataKey, SealError
from tests.unit.test_alerts_webpush import AUTH, UA_PUBLIC

DATA_KEY = "d" * 44
TOKEN = "t" * 40
ADMIN = "a" * 40
ALERTS = "/api/v1/alerts"


def _endpoint(name: str) -> str:
    return f"https://web.push.apple.com/{name}"


def _device(name: str = "phone-token") -> dict[str, Any]:
    return {"endpoint": _endpoint(name), "keys": {"p256dh": UA_PUBLIC, "auth": AUTH}}


@pytest.fixture
def accounts_path(tmp_path: Path) -> Path:
    return tmp_path / "accounts.sqlite3"


@pytest.fixture
def keys(accounts_path: Path) -> dict[str, dict[str, str]]:
    with AccountStore(accounts_path, key=DataKey(DATA_KEY)) as store:
        return {
            name: {"Authorization": f"Bearer {store.create(name)[1]}"} for name in ("jake", "sam")
        }


def _app(accounts_path: Path, **more: Any) -> FastAPI:
    settings = {
        "environment": "production",
        "accounts_db": accounts_path,
        "data_key": DATA_KEY,
        "api_token": TOKEN,
    }
    return create_app(Settings(**{**settings, **more}))


@pytest.fixture
def app(accounts_path: Path, keys: dict[str, Any]) -> FastAPI:
    return _app(accounts_path)


class Service:
    """The push service: what it was sent, and what it answers."""

    def __init__(self) -> None:
        self.status = 201
        self.sent: list[str] = []

    def handle(self, request: httpx.Request) -> httpx.Response:
        self.sent.append(str(request.url))
        return httpx.Response(self.status)


@pytest.fixture
def service() -> Service:
    return Service()


@pytest.fixture
def api(app: FastAPI, service: Service) -> Iterator[TestClient]:
    with TestClient(app) as client:
        real: Sender = app.state.alerts.sender
        fake = httpx.AsyncClient(transport=httpx.MockTransport(service.handle))
        object.__setattr__(
            app.state.alerts, "sender", Sender(real.key, "https://example.test", client=fake)
        )
        yield client


def test_a_signed_in_person_gets_the_key_and_turns_a_phone_on_and_off(
    api: TestClient, keys: dict[str, dict[str, str]]
) -> None:
    jake = keys["jake"]
    status = api.get(ALERTS, headers=jake).json()
    assert status["available"] is True
    assert status["reason"] is None
    assert len(status["publicKey"]) == 87
    assert status["devices"] == 0

    assert api.post(f"{ALERTS}/devices", json=_device(), headers=jake).json() == {"devices": 1}
    # The same phone again is still one.
    assert api.post(f"{ALERTS}/devices", json=_device(), headers=jake).json() == {"devices": 1}
    assert api.get(ALERTS, headers=jake).json()["devices"] == 1

    gone = {"endpoint": _endpoint("phone-token")}
    assert api.post(f"{ALERTS}/devices/remove", json=gone, headers=jake).json() == {"devices": 0}


def test_the_key_stays_the_same_across_a_restart(
    accounts_path: Path, keys: dict[str, dict[str, str]]
) -> None:
    seen = []
    for _ in range(2):
        with TestClient(_app(accounts_path)) as api:
            seen.append(api.get(ALERTS, headers=keys["jake"]).json()["publicKey"])
    assert seen[0] == seen[1]


def test_a_test_alert_goes_to_that_phone_only(
    api: TestClient, keys: dict[str, dict[str, str]], service: Service
) -> None:
    jake = keys["jake"]
    for name in ("one", "two"):
        api.post(f"{ALERTS}/devices", json=_device(name), headers=jake)
    answer = api.post(f"{ALERTS}/test", json={"endpoint": _endpoint("two")}, headers=jake)
    assert answer.json() == {"sent": True}
    assert service.sent == [_endpoint("two")]


def test_one_account_cannot_reach_anothers_phone(
    api: TestClient, keys: dict[str, dict[str, str]], service: Service
) -> None:
    api.post(f"{ALERTS}/devices", json=_device(), headers=keys["jake"])
    named = {"endpoint": _endpoint("phone-token")}
    assert api.post(f"{ALERTS}/test", json=named, headers=keys["sam"]).status_code == 404
    api.post(f"{ALERTS}/devices/remove", json=named, headers=keys["sam"])
    assert api.get(ALERTS, headers=keys["jake"]).json()["devices"] == 1
    assert service.sent == []


def test_a_phone_signed_in_as_someone_else_moves_to_them(
    api: TestClient, keys: dict[str, dict[str, str]]
) -> None:
    api.post(f"{ALERTS}/devices", json=_device(), headers=keys["jake"])
    api.post(f"{ALERTS}/devices", json=_device(), headers=keys["sam"])
    assert api.get(ALERTS, headers=keys["jake"]).json()["devices"] == 0
    assert api.get(ALERTS, headers=keys["sam"]).json()["devices"] == 1


def test_at_most_five_phones(
    api: TestClient, keys: dict[str, dict[str, str]], app: FastAPI
) -> None:
    for i in range(MAX_DEVICES + 2):
        answer = api.post(f"{ALERTS}/devices", json=_device(f"p{i}"), headers=keys["jake"])
    assert answer.json() == {"devices": MAX_DEVICES}
    with AccountStore(app.state.settings.accounts_db, key=DataKey(DATA_KEY)) as accounts:
        jake = accounts.get("jake").id
    held = [s.endpoint for s in app.state.alerts_store.devices(jake)]
    assert held == [_endpoint(f"p{i}") for i in range(2, MAX_DEVICES + 2)]


@pytest.mark.parametrize("status", [404, 410])
def test_a_dropped_subscription_is_forgotten(
    api: TestClient, keys: dict[str, dict[str, str]], service: Service, status: int
) -> None:
    api.post(f"{ALERTS}/devices", json=_device(), headers=keys["jake"])
    service.status = status
    named = {"endpoint": _endpoint("phone-token")}
    assert api.post(f"{ALERTS}/test", json=named, headers=keys["jake"]).status_code == 404
    told = api.get(ALERTS, headers=keys["jake"]).json()
    assert told["devices"] == 0
    assert told["droppedAt"] > 0
    assert "droppedAt" not in api.get(ALERTS, headers=keys["sam"]).json()
    api.post(f"{ALERTS}/devices", json=_device("new-phone"), headers=keys["jake"])
    assert "droppedAt" not in api.get(ALERTS, headers=keys["jake"]).json()


def test_a_phone_turned_off_by_the_person_is_not_called_dropped(
    api: TestClient, keys: dict[str, dict[str, str]], service: Service
) -> None:
    api.post(f"{ALERTS}/devices", json=_device("one"), headers=keys["jake"])
    api.post(f"{ALERTS}/devices", json=_device("two"), headers=keys["jake"])
    api.post(f"{ALERTS}/devices/remove", json={"endpoint": _endpoint("one")}, headers=keys["jake"])
    assert "droppedAt" not in api.get(ALERTS, headers=keys["jake"]).json()
    service.status = 410
    api.post(f"{ALERTS}/test", json={"endpoint": _endpoint("two")}, headers=keys["jake"])
    assert api.get(ALERTS, headers=keys["jake"]).json()["droppedAt"] > 0
    # "Turn off on all devices" is the person's own word: the note goes with it.
    api.post(f"{ALERTS}/off", json={}, headers=keys["jake"])
    assert "droppedAt" not in api.get(ALERTS, headers=keys["jake"]).json()


def test_a_push_service_that_is_down_keeps_the_phone(
    api: TestClient, keys: dict[str, dict[str, str]], service: Service
) -> None:
    api.post(f"{ALERTS}/devices", json=_device(), headers=keys["jake"])
    service.status = 500
    named = {"endpoint": _endpoint("phone-token")}
    assert api.post(f"{ALERTS}/test", json=named, headers=keys["jake"]).status_code == 502
    assert api.get(ALERTS, headers=keys["jake"]).json()["devices"] == 1


def test_an_address_outside_the_push_services_is_refused(
    api: TestClient, keys: dict[str, dict[str, str]]
) -> None:
    bad = {**_device(), "endpoint": "https://example.com/abc"}
    assert api.post(f"{ALERTS}/devices", json=bad, headers=keys["jake"]).status_code == 422
    assert api.get(ALERTS, headers=keys["jake"]).json()["devices"] == 0


def test_the_shared_token_has_no_account_so_no_alerts(api: TestClient) -> None:
    shared = {"Authorization": f"Bearer {TOKEN}"}
    status = api.get(ALERTS, headers=shared).json()
    assert status["available"] is False
    assert "your own account" in status["reason"]
    assert api.post(f"{ALERTS}/devices", json=_device(), headers=shared).status_code == 403
    assert api.get(ALERTS).status_code == 401


def test_without_the_data_key_the_feature_is_off_and_says_so(
    accounts_path: Path, keys: dict[str, dict[str, str]], tmp_path: Path
) -> None:
    with AccountStore(accounts_path) as store:
        headers = {"Authorization": f"Bearer {store.create('lee')[1]}"}
    with TestClient(_app(accounts_path, data_key=None)) as api:
        status = api.get(ALERTS, headers=headers).json()
        assert status == {
            "available": False,
            "reason": "Phone alerts are not set up on this server.",
            "publicKey": None,
            "devices": 0,
            "leagues": [],
            "allLeagues": None,
            "allWaivers": False,
            "allKickoff": True,
            "allRecap": False,
            "leftOut": [],
            "draftReminders": False,
        }
        assert api.post(f"{ALERTS}/devices", json=_device(), headers=headers).status_code == 503
    assert not (tmp_path / PUSH_FILE).exists()


def test_the_file_shows_no_address_and_nothing_is_logged(
    api: TestClient,
    keys: dict[str, dict[str, str]],
    accounts_path: Path,
    caplog: pytest.LogCaptureFixture,
) -> None:
    with caplog.at_level(logging.DEBUG, logger="ontheclock"):
        api.post(f"{ALERTS}/devices", json=_device("secret-device"), headers=keys["jake"])
        api.post(
            f"{ALERTS}/test", json={"endpoint": _endpoint("secret-device")}, headers=keys["jake"]
        )
    assert "secret-device" not in caplog.text
    beside = accounts_path.parent
    for path in beside.glob(PUSH_FILE + "*"):
        assert b"secret-device" not in path.read_bytes()
        assert b"apple" not in path.read_bytes()


def test_deleting_the_account_removes_its_phones(
    api: TestClient, keys: dict[str, dict[str, str]], app: FastAPI
) -> None:
    api.post(f"{ALERTS}/devices", json=_device(), headers=keys["jake"])
    answer = api.request(
        "DELETE", "/api/v1/account", json={"confirm": "jake"}, headers=keys["jake"]
    )
    assert answer.status_code == 200
    with contextlib.closing(sqlite3.connect(app.state.alerts_store.path)) as db:
        assert db.execute("SELECT COUNT(*) FROM devices").fetchone()[0] == 0


def test_a_phone_added_while_the_account_is_deleted_is_not_kept(
    api: TestClient,
    keys: dict[str, dict[str, str]],
    app: FastAPI,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    add = app.state.alerts_store.add

    def deleted_first(account: int, subscription: Subscription) -> None:
        app.state.accounts.delete("jake")  # after the key was checked, before the write
        add(account, subscription)

    monkeypatch.setattr(app.state.alerts_store, "add", deleted_first)
    answer = api.post(f"{ALERTS}/devices", json=_device(), headers=keys["jake"])
    assert answer.status_code == 401
    with contextlib.closing(sqlite3.connect(app.state.alerts_store.path)) as db:
        assert db.execute("SELECT COUNT(*) FROM devices").fetchone()[0] == 0


def test_a_changed_data_key_deletes_no_phone(tmp_path: Path) -> None:
    path = tmp_path / PUSH_FILE
    device = Subscription.checked(_endpoint("x"), UA_PUBLIC, AUTH)
    with opened_push_store(path, DataKey(DATA_KEY)) as store:
        assert store is not None
        first = store.signing_key().public
        store.add(1, device)
        assert store.drop_unreadable() is None  # the key opens: nothing changes
    with opened_push_store(path, DataKey("e" * 44)) as store:
        assert store is not None
        with pytest.raises(SealError):
            store.signing_key()
        assert store.count(1) == 1
    with opened_push_store(path, DataKey(DATA_KEY)) as store:
        assert store is not None
        assert store.signing_key().public == first
        assert store.devices(1) == [device]


def test_dropping_a_lost_data_keys_phones_makes_a_new_signing_key(tmp_path: Path) -> None:
    path = tmp_path / PUSH_FILE
    with opened_push_store(path, DataKey(DATA_KEY)) as store:
        assert store is not None
        first = store.signing_key().public
        store.add(1, Subscription.checked(_endpoint("x"), UA_PUBLIC, AUTH))
    with opened_push_store(path, DataKey("e" * 44)) as store:
        assert store is not None
        assert store.drop_unreadable() == 1
        assert store.count(1) == 0
        assert store.signing_key().public != first
        assert store.drop_unreadable() is None


def test_a_wrong_data_key_turns_alerts_off_and_keeps_every_phone(
    tmp_path: Path, accounts_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    other = "e" * 44
    with AccountStore(accounts_path, key=DataKey(DATA_KEY)) as accounts:
        auth = {"Authorization": f"Bearer {accounts.create('jake')[1]}"}
    with TestClient(_app(accounts_path)) as api:
        api.post(f"{ALERTS}/devices", json=_device(), headers=auth)
    with TestClient(_app(accounts_path, data_key=other)) as api:
        assert api.get("/healthz").json()["data"] == "damaged"
        assert api.get(ALERTS, headers=auth).json()["available"] is False
        assert api.post(f"{ALERTS}/devices", json=_device(), headers=auth).status_code == 503
    assert "phone alerts are off" in caplog.text
    assert "web.push.apple.com" not in caplog.text
    with TestClient(_app(accounts_path)) as api:
        assert api.get(ALERTS, headers=auth).json()["devices"] == 1


def test_the_operator_drops_a_lost_keys_phones_and_alerts_are_back_after_a_restart(
    tmp_path: Path, accounts_path: Path
) -> None:
    other = "e" * 44
    admin = {"Authorization": f"Bearer {ADMIN}"}
    url = "/api/v1/admin/sign-in-data/drop-unreadable"
    with AccountStore(accounts_path, key=DataKey(DATA_KEY)) as accounts:
        auth = {"Authorization": f"Bearer {accounts.create('jake')[1]}"}
    with TestClient(_app(accounts_path)) as api:
        api.post(f"{ALERTS}/devices", json=_device(), headers=auth)
    with TestClient(_app(accounts_path, data_key=other, admin_token=ADMIN)) as api:
        answer = api.post(url, headers=admin).json()
        assert (answer["phones"], answer["alertsRestart"]) == (1, True)
    with TestClient(_app(accounts_path, data_key=other, admin_token=ADMIN)) as api:
        assert api.get(ALERTS, headers=auth).json()["available"] is True
        assert api.get(ALERTS, headers=auth).json()["devices"] == 0
        assert api.post(url, headers=admin).json()["alertsRestart"] is False


@pytest.mark.parametrize("name", [PUSH_FILE, "espn_leagues.sqlite3"])
def test_a_damaged_file_is_replaced_at_the_same_start(accounts_path: Path, name: str) -> None:
    with AccountStore(accounts_path, key=DataKey(DATA_KEY)) as accounts:
        auth = {"Authorization": f"Bearer {accounts.create('jake')[1]}"}
    path = accounts_path.parent / name
    path.write_bytes(b"\x00garbage" * 2000)
    with TestClient(_app(accounts_path)) as api:
        assert api.get(ALERTS, headers=auth).json()["available"] is True
        assert api.app.state.league_restorer is not None  # type: ignore[attr-defined]
        data = api.get("/healthz").json()["data"]
        assert data == ("damaged" if name == PUSH_FILE else "ok")
        gone = api.request("DELETE", "/api/v1/account", headers=auth, json={"confirm": "jake"})
        assert gone.status_code == 200, gone.text


def test_phones_are_still_deleted_once_the_data_key_is_gone(tmp_path: Path) -> None:
    path = tmp_path / PUSH_FILE
    with opened_push_store(path, DataKey(DATA_KEY)) as store:
        assert store is not None
        store.add(1, Subscription.checked(_endpoint("x"), UA_PUBLIC, AUTH))
    with opened_push_store(path, None) as store:
        assert store is not None
        assert not store.usable
        with pytest.raises(SealError):
            store.signing_key()
        assert store.count(1) == 1
        assert store.delete_account(1) == 1


def test_a_dropped_phones_note_goes_with_the_account_and_stays_through_the_switches(
    tmp_path: Path,
) -> None:
    with opened_push_store(tmp_path / PUSH_FILE, DataKey(DATA_KEY)) as store:
        assert store is not None
        for account in (1, 2):
            store.add(account, Subscription.checked(_endpoint(f"a{account}"), UA_PUBLIC, AUTH))
            store.drop_gone(account, _endpoint(f"a{account}"))
        kinds: tuple[Kind, ...] = ("kickoff", "waivers", "recap", "status", "scores")
        for kind in kinds:
            for on in (True, False):
                store.set_kind(1, kind, on)
        assert store.dropped_at(1) is not None
        store.delete_account(1)
        assert store.dropped_at(1) is None
        assert store.dropped_at(2) is not None


def test_a_file_that_is_no_database_is_moved_aside(tmp_path: Path) -> None:
    path = tmp_path / PUSH_FILE
    path.write_bytes(b"not a database at all, " * 100)
    health = DataHealth()
    with opened_push_store(path, DataKey(DATA_KEY), health) as store:
        assert store is not None
        assert store.count(1) == 0
    assert list(tmp_path.glob(PUSH_FILE + ".damaged-*"))
    assert not health.off


def test_a_file_that_cannot_be_opened_turns_the_feature_off(tmp_path: Path) -> None:
    path = tmp_path / PUSH_FILE
    path.mkdir()  # not damage: nothing is moved
    health = DataHealth()
    with opened_push_store(path, DataKey(DATA_KEY), health) as store:
        assert store is None
    assert health.off == {"phone alerts"}
    with opened_push_store(None, DataKey(DATA_KEY)) as store:
        assert store is None


def test_a_league_is_switched_on_and_off(
    api: TestClient, keys: dict[str, dict[str, str]], app: FastAPI
) -> None:
    jake = keys["jake"]
    league = {"platform": "sleeper", "leagueId": "123456789", "username": "jake_s", "on": True}
    on = [
        {
            "platform": "sleeper",
            "leagueId": "123456789",
            "waivers": False,
            "found": False,
            "recap": False,
            "status": True,  # a new account
            "kickoff": True,
            "muted": False,
            "name": "",
        }
    ]
    assert api.post(f"{ALERTS}/leagues", json=league, headers=jake).json() == {"leagues": on}
    assert api.get(ALERTS, headers=jake).json()["leagues"] == on
    assert api.get(ALERTS, headers=keys["sam"]).json()["leagues"] == []
    # Kept, sealed: the file shows neither the league nor the username.
    for path in app.state.alerts_store.path.parent.glob(PUSH_FILE + "*"):
        assert b"123456789" not in path.read_bytes()
        assert b"jake_s" not in path.read_bytes()
    sunday = {**league, "waivers": True}
    assert api.post(f"{ALERTS}/leagues", json=sunday, headers=jake).json() == {
        "leagues": [{**on[0], "waivers": True}]
    }
    off = {**league, "username": "", "on": False}
    assert api.post(f"{ALERTS}/leagues", json=off, headers=jake).json() == {"leagues": []}


def test_ten_leagues_at_most_and_a_username_to_turn_one_on(
    api: TestClient, keys: dict[str, dict[str, str]]
) -> None:
    jake = keys["jake"]
    for i in range(10):
        league = {"platform": "sleeper", "leagueId": str(i), "username": "u", "on": True}
        assert api.post(f"{ALERTS}/leagues", json=league, headers=jake).status_code == 200
    more = {"platform": "sleeper", "leagueId": "99", "username": "u", "on": True}
    assert api.post(f"{ALERTS}/leagues", json=more, headers=jake).status_code == 409
    nameless = {**more, "username": ""}
    assert api.post(f"{ALERTS}/leagues", json=nameless, headers=jake).status_code == 422
    shared = {"Authorization": f"Bearer {TOKEN}"}
    assert api.post(f"{ALERTS}/leagues", json=more, headers=shared).status_code == 403


def test_the_running_server_has_the_loop(api: TestClient, app: FastAPI) -> None:
    async def names() -> set[str]:
        return {task.get_name() for task in asyncio.all_tasks()}

    assert api.portal is not None
    assert "phone-alerts" in api.portal.call(names)


def test_draft_reminders_are_switched_on_and_off(api: TestClient, keys: dict[str, Any]) -> None:
    jake = keys["jake"]
    assert api.get(ALERTS, headers=jake).json()["draftReminders"] is False
    answer = api.post(f"{ALERTS}/drafts", json={"on": True}, headers=jake)
    assert answer.json() == {"draftReminders": True}
    after = api.get(ALERTS, headers=jake).json()
    assert (after["draftReminders"], after["allLeagues"]) == (True, None)  # never chosen
    everything = api.post(f"{ALERTS}/all", json={"on": False}, headers=jake).json()
    assert everything["draftReminders"] is False
    assert api.post(f"{ALERTS}/all", json={"on": True}, headers=jake).json()["draftReminders"]
    off = api.post(f"{ALERTS}/drafts", json={"on": False}, headers=jake)
    assert off.json() == {"draftReminders": False}


def test_the_near_pick_message_is_switched_on_and_off(
    api: TestClient, keys: dict[str, Any]
) -> None:
    jake = keys["jake"]
    assert "nearPick" not in api.get(ALERTS, headers=jake).json()
    answer = api.post(f"{ALERTS}/near", json={"on": True, "username": "jo"}, headers=jake)
    assert answer.json() == {"nearPick": True}
    assert api.get(ALERTS, headers=jake).json()["nearPick"] is True
    assert "nearPick" not in api.get(ALERTS, headers=keys["sam"]).json()
    off = api.post(f"{ALERTS}/near", json={"on": False}, headers=jake)
    assert off.json() == {"nearPick": False}
    assert api.post(f"{ALERTS}/near", json={"on": True}).status_code == 401


def test_the_league_news_message_is_switched_on_and_off(
    api: TestClient, keys: dict[str, Any]
) -> None:
    jake = keys["jake"]
    assert "leagueNews" not in api.get(ALERTS, headers=jake).json()
    body = {"on": True, "username": "jo", "timeZone": "America/Chicago"}
    answer = api.post(f"{ALERTS}/league-news", json=body, headers=jake)
    assert answer.json() == {"leagueNews": True}
    assert api.get(ALERTS, headers=jake).json()["leagueNews"] is True
    assert "leagueNews" not in api.get(ALERTS, headers=keys["sam"]).json()
    off = api.post(f"{ALERTS}/league-news", json={"on": False}, headers=jake)
    assert off.json() == {"leagueNews": False}
    assert api.post(f"{ALERTS}/league-news", json=body).status_code == 401


@pytest.mark.parametrize(
    ("address", "origin"),
    [("https://handcuff.example", "https://handcuff.example"), (None, None)],
)
def test_the_sender_is_given_this_servers_own_address(
    accounts_path: Path,
    keys: dict[str, Any],
    monkeypatch: pytest.MonkeyPatch,
    address: str | None,
    origin: str | None,
) -> None:
    monkeypatch.delenv("RAILWAY_PUBLIC_DOMAIN", raising=False)
    more = {} if address is None else {"public_url": address}
    with TestClient(_app(accounts_path, **more)) as client:
        assert client.app.state.alerts.sender._origin == origin  # type: ignore[attr-defined]


def test_the_messages_can_be_read_and_emptied_by_their_owner_only(
    api: TestClient, app: FastAPI, keys: dict[str, dict[str, str]]
) -> None:
    mine, theirs = list(keys.values())[:2]
    path = "/api/v1/alerts/messages"
    assert api.get(path, headers=mine).json() == {"messages": []}
    account = api.get("/api/v1/account", headers=mine)
    assert account.status_code == 200
    store = app.state.alerts.store
    for number in (1, 2):
        store.save_setting(number, Setting(chosen=True))
        store.keep_message(
            number,
            Message(f"waivers-{number}", "Title", f"Body {number}", "/app/x", 50, sent=False),
        )
    [told] = api.get(path, headers=mine).json()["messages"]
    assert {**told, "at": 0} == {
        "at": 0,
        "kind": "waivers",
        "title": "Title",
        "body": told["body"],
        "url": "/app/x",
        "until": 50,
        "sent": False,
    }
    [other] = api.get(path, headers=theirs).json()["messages"]
    assert other["body"] != told["body"]
    assert api.delete(path, headers=mine).json() == {"messages": []}
    assert api.get(path, headers=mine).json() == {"messages": []}
    assert len(api.get(path, headers=theirs).json()["messages"]) == 1


def test_the_messages_need_an_account(api: TestClient) -> None:
    assert api.get("/api/v1/alerts/messages").status_code == 401
