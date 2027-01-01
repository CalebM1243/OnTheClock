"""The phone message about sign-ups (#1159), on a fake clock with a stand-in push service."""

from __future__ import annotations

import asyncio
import json
import re
import threading
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from ontheclock.alerts_push.store import PushStore
from ontheclock.alerts_push.webpush import Delivery, Subscription, VapidKey, b64
from ontheclock.api import usage as api_usage
from ontheclock.main import create_app
from ontheclock.sealing import DataKey
from ontheclock.signin import SESSION_COOKIE
from ontheclock.usage.store import CENTRAL, UsageStore
from ontheclock.usage.telling import due_at, tick
from tests.unit.test_signin import ADMIN_EMAIL, FRIEND, ORIGIN, settings, signed_in

OWNER, FRIENDS = 1, 2


def central(*when: int) -> datetime:
    return datetime(*when, tzinfo=CENTRAL).astimezone(UTC)  # type: ignore[misc,arg-type]


def phone(n: int) -> Subscription:
    public = VapidKey.new().public
    return Subscription.checked(f"https://fcm.googleapis.com/fcm/send/{n}", public, b64(b"a" * 16))


class Sender:
    def __init__(self) -> None:
        self.answer = Delivery.SENT
        self.sent: list[tuple[str, dict[str, str]]] = []
        self.arrived = threading.Event()

    async def send(self, subscription: Subscription, payload: bytes, *, ttl: int) -> Delivery:
        assert ttl > 0
        self.sent.append((subscription.endpoint, json.loads(payload)))
        self.arrived.set()
        return self.answer


class World:
    def __init__(self, tmp_path: Path) -> None:
        self.now = central(2027, 9, 1, 14, 10)
        self.path = tmp_path / "usage.sqlite3"
        self.store = UsageStore(self.path, now=lambda: self.now)
        self.push = PushStore(tmp_path / "push.sqlite3", key=DataKey("k" * 43))
        self.push.add(OWNER, phone(1))
        self.push.add(FRIENDS, phone(2))
        self.sender = Sender()

    def sign_up(self, times: int = 1, source: str = "extension") -> None:
        for _ in range(times):
            self.store.signed_up(source)

    def tick(self) -> datetime | None:
        return asyncio.run(
            tick(
                self.store,
                self.push,
                self.sender,  # type: ignore[arg-type]
                [OWNER],
                (38, 100),
                self.now,
            )
        )

    def said(self) -> list[dict[str, str]]:
        return [told for _, told in self.sender.sent]


@pytest.fixture
def world(tmp_path: Path) -> Iterator[World]:
    world = World(tmp_path)
    yield world
    world.store.close()
    world.push.close()


def test_one_sign_up_is_told_at_once_to_the_owners_phones_only(world: World) -> None:
    assert world.tick() is None  # nothing to tell
    world.sign_up()
    world.tick()
    assert [endpoint[-1] for endpoint, _ in world.sender.sent] == ["1"]
    assert world.said() == [
        {
            "title": "1 new person signed up",
            "body": "38 of 100 places taken. Came from: extension.",
            "url": "/admin/usage",
            "tag": "signups",
        }
    ]
    world.tick()
    assert len(world.sender.sent) == 1  # once


def test_a_flood_is_one_message_then_one_an_hour_later(world: World) -> None:
    world.sign_up()
    world.tick()
    world.now += timedelta(minutes=1)
    world.sign_up(42)
    world.sign_up(7, "direct")
    assert world.tick() == central(2027, 9, 1, 15, 10)
    assert len(world.sender.sent) == 1
    world.now = central(2027, 9, 1, 15, 10)
    world.tick()
    assert world.said()[-1]["title"] == "49 new people signed up"
    assert world.said()[-1]["body"] == (
        "Since 2:11 PM. 38 of 100 places taken. Most came from: extension (42)."
    )


def test_nothing_at_night_and_it_is_told_at_eight(world: World) -> None:
    world.now = central(2027, 9, 1, 23, 0)
    world.sign_up()
    assert world.tick() == central(2027, 9, 2, 8, 0)
    assert world.sender.sent == []
    world.now = central(2027, 9, 2, 8, 0)
    world.tick()
    assert len(world.sender.sent) == 1


def test_a_day_of_sign_ups_is_at_most_fourteen_messages(world: World) -> None:
    world.now = central(2027, 9, 1, 0, 0)
    for _ in range(24 * 12):  # one every five minutes, all day
        world.sign_up()
        world.tick()
        world.now += timedelta(minutes=5)
    assert len(world.sender.sent) == 14


@pytest.mark.parametrize(("month", "day"), [(3, 13), (11, 6)])  # the nights clocks change
def test_eight_in_the_morning_on_both_clock_change_days(month: int, day: int) -> None:
    due = due_at(None, central(2027, month, day, 22, 30))
    assert due == central(2027, month, day + 1, 8, 0)
    assert due.astimezone(CENTRAL).hour == 8


def test_a_restart_between_a_sign_up_and_its_message_sends_it_once(world: World) -> None:
    world.sign_up()
    world.store.close()
    world.store = UsageStore(world.path, now=lambda: world.now)
    world.tick()
    world.tick()
    assert len(world.sender.sent) == 1


def test_sign_ups_at_the_same_moment_are_each_counted_once(world: World) -> None:
    together = threading.Barrier(8)

    def sign_up() -> None:
        together.wait(timeout=10)
        world.sign_up(5)

    threads = [threading.Thread(target=sign_up) for _ in range(8)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=30)
    assert world.store.waiting().people == 40


def test_a_failed_send_keeps_the_count_and_tries_again_in_an_hour(world: World) -> None:
    world.sender.answer = Delivery.FAILED
    world.sign_up()
    assert world.tick() == world.now + timedelta(minutes=60)
    assert world.store.waiting().people == 1
    world.now += timedelta(minutes=30)
    world.tick()
    assert len(world.sender.sent) == 1
    world.now += timedelta(minutes=30)
    world.sender.answer = Delivery.SENT
    world.tick()
    assert world.store.waiting().people == 0


def test_no_phone_or_the_switch_off_sends_nothing_and_old_ones_are_not_told_later(
    world: World,
) -> None:
    world.store.tell_phone(False)
    world.sign_up(3)
    world.tick()
    world.store.tell_phone(True)
    world.tick()
    world.push.delete_account(OWNER)
    world.sign_up()
    world.tick()
    world.push.add(OWNER, phone(3))
    world.tick()
    assert world.sender.sent == []


def test_a_phone_that_is_gone_is_removed(world: World) -> None:
    world.sender.answer = Delivery.GONE
    world.sign_up()
    assert world.tick() is None
    assert world.push.devices(OWNER) == []
    assert world.store.waiting().people == 0


def test_the_message_names_nobody(world: World) -> None:
    world.sign_up()
    world.tick()
    text = json.dumps(world.said())
    assert "@" not in text
    assert FRIEND.split("@")[0] not in text


def test_counting_off_notes_nothing_to_tell(tmp_path: Path) -> None:
    store = UsageStore(tmp_path / "usage.sqlite3", counting=False)
    store.signed_up("direct")
    assert store.waiting().people == 0
    store.close()


# ------------------------------------------------------- in the running server


@pytest.fixture
def server(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> Iterator[tuple[FastAPI, TestClient, Sender]]:
    """A running server that has had its first look for someone to tell of. On a busy
    machine that look could still be under way when a test signs someone up: it had found
    no owner yet, so it dropped the sign-up (issue #2423)."""
    looked = threading.Event()
    look = api_usage._tick

    async def noted(*args: Any) -> datetime | None:
        try:
            return await look(*args)
        finally:
            looked.set()

    monkeypatch.setattr(api_usage, "_tick", noted)
    app = create_app(settings(tmp_path, data_key="k" * 43))
    with TestClient(app, base_url=ORIGIN, follow_redirects=False) as client:
        assert looked.wait(timeout=10)
        sender = Sender()
        app.state.alerts.sender.send = sender.send
        client.cookies.set(SESSION_COOKIE, signed_in(app.state.accounts, ADMIN_EMAIL, "sub-boss"))
        yield app, client, sender


def form(client: TestClient) -> dict[str, str]:
    page = client.get("/admin/usage").text
    return {"csrf": re.search(r'name="csrf" value="([^"]+)"', page).group(1)}  # type: ignore[union-attr]


def turn_on_a_phone(app: FastAPI) -> None:
    app.state.alerts.store.add(api_usage.owners(app)[0], phone(9))


def test_a_sign_up_wakes_the_loop(
    server: tuple[FastAPI, TestClient, Sender], monkeypatch: pytest.MonkeyPatch
) -> None:
    app, _, sender = server
    turn_on_a_phone(app)
    # Not held back at night, whenever this runs.
    monkeypatch.setattr("ontheclock.usage.telling.due_at", lambda last, now: now)
    app.state.usage.signed_up("direct")
    assert sender.arrived.wait(timeout=10)
    assert sender.sent[0][1]["title"] == "1 new person signed up"


def test_the_switch_and_the_test_button(server: tuple[FastAPI, TestClient, Sender]) -> None:
    app, client, sender = server
    assert "No phone is turned on yet." in client.get("/admin/usage").text
    turn_on_a_phone(app)
    assert "On, 1 phone." in client.get("/admin/usage").text
    fields = form(client)
    same = {"Origin": ORIGIN}
    done = client.post("/admin/usage/test", data=fields, headers=same)
    assert "Sent+to+1+of+1+phone" in done.headers["location"]
    assert sender.sent[-1][1]["url"] == "/admin/usage"
    client.post("/admin/usage/tell", data={**fields, "on": "0"}, headers=same)
    assert ">Off.<" in client.get("/admin/usage").text
    assert not app.state.usage.waiting().on
    client.post("/admin/usage/tell", data={**fields, "on": "1"}, headers=same)
    assert app.state.usage.waiting().on


def test_the_switch_needs_the_owner_this_site_and_the_form_token(
    server: tuple[FastAPI, TestClient, Sender],
) -> None:
    app, client, _ = server
    fields = {**form(client), "on": "0"}
    for url in ("/admin/usage/tell", "/admin/usage/test"):
        assert client.post(url, data=fields).status_code == 403  # no Origin
        wrong = client.post(url, data={**fields, "csrf": "x"}, headers={"Origin": ORIGIN})
        assert wrong.status_code == 403
    client.cookies.set(SESSION_COOKIE, signed_in(app.state.accounts, FRIEND, "sub-friend"))
    other = client.post("/admin/usage/tell", data=fields, headers={"Origin": ORIGIN})
    assert other.status_code == 403
    assert app.state.usage.waiting().on
