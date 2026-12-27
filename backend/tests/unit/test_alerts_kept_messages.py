"""Reading alerts again (issue #1981): what is kept of each message sent."""

from __future__ import annotations

import asyncio
import contextlib
import logging
import sqlite3
from collections.abc import Iterator
from pathlib import Path

import pytest

from ontheclock.alerts_push import kept_messages
from ontheclock.alerts_push.store import (
    MAX_MESSAGES,
    MESSAGE_KEEP_SECONDS,
    League,
    PushStore,
    Setting,
)
from ontheclock.sealing import DataKey

NOW = 1_800_000_000.0


class Clock:
    def __init__(self) -> None:
        self.now = NOW

    def __call__(self) -> float:
        return self.now


@pytest.fixture
def clock() -> Clock:
    return Clock()


@pytest.fixture
def store(tmp_path: Path, clock: Clock) -> Iterator[PushStore]:
    path = tmp_path / "a.sqlite3"
    with contextlib.closing(PushStore(path, key=DataKey("d" * 44), clock=clock)) as made:
        for account in (1, 2):
            made.watch(account, League("sleeper", "1", "jo"))
        yield made


def keep(
    store: PushStore,
    tag: str,
    *,
    sent: bool = True,
    about: str = "",
    account: int = 1,
    yahoo: bool = False,
    **more: object,
) -> None:
    message = {
        "tag": tag,
        "title": f"Title {tag}",
        "body": "Secret Falcons",
        "url": "/app/x",
        **more,
    }
    asyncio.run(
        kept_messages.keep(
            store, account, message, sent=sent, about=[about] if about else [], yahoo=yahoo
        )
    )


def tags(store: PushStore, account: int = 1) -> list[str]:
    return [x.tag for x in store.messages(account)]


def test_a_message_is_kept_with_its_words(store: PushStore) -> None:
    keep(store, "kickoff-1-2", until=123)
    [kept] = store.messages(1)
    assert (kept.title, kept.body, kept.url, kept.until, kept.sent, kept.at) == (
        "Title kickoff-1-2",
        "Secret Falcons",
        "/app/x",
        123,
        True,
        NOW,
    )
    assert store.messages(2) == []


def test_the_words_are_sealed_and_bound_to_the_account(store: PushStore) -> None:
    keep(store, "kickoff-1-2")
    with contextlib.closing(sqlite3.connect(store.path)) as raw:
        [(data,)] = raw.execute("SELECT data FROM messages").fetchall()
        assert b"Falcons" not in data
        raw.execute("UPDATE messages SET account = 2")
        raw.commit()
    assert store.messages(2) == []


def test_the_same_tag_is_one_row(store: PushStore, clock: Clock) -> None:
    keep(store, "draft-day-5-ab", sent=False)
    clock.now += 300
    keep(store, "draft-day-5-ab")
    assert [(x.tag, x.sent, x.at) for x in store.messages(1)] == [
        ("draft-day-5-ab", True, clock.now)
    ]


def test_a_later_try_replaces_the_one_no_phone_took(store: PushStore, clock: Clock) -> None:
    keep(store, "kickoff-9-100", sent=False, about="league:9")
    clock.now += 300
    keep(store, "kickoff-9-400", about="league:9")
    assert tags(store) == ["kickoff-9-400"]


def test_a_reminder_keeps_the_message_it_repeats(store: PushStore, clock: Clock) -> None:
    keep(store, "kickoff-9-100", about="league:9")
    clock.now += 300
    keep(store, "kickoff-9-400", about="league:9")
    assert tags(store) == ["kickoff-9-400", "kickoff-9-100"]


def test_another_leagues_missed_message_stays(store: PushStore, clock: Clock) -> None:
    keep(store, "kickoff-9-100", sent=False, about="one:9")
    clock.now += 300
    keep(store, "kickoff-9-400", about="two:9")
    assert tags(store) == ["kickoff-9-400", "kickoff-9-100"]


def test_the_forty_first_pushes_out_the_oldest(store: PushStore, clock: Clock) -> None:
    for i in range(MAX_MESSAGES + 1):
        clock.now += 1
        keep(store, f"recap-{i}")
    assert len(tags(store)) == MAX_MESSAGES
    assert "recap-0" not in tags(store)


def test_fifteen_days_old_is_gone(store: PushStore, clock: Clock) -> None:
    keep(store, "recap-1")
    keep(store, "recap-1", account=2)
    clock.now += MESSAGE_KEEP_SECONDS + 86400
    assert tags(store) == []
    keep(store, "recap-2")  # a write removes the account's old ones
    store.drop_old_sent()  # and the daily clean-up everybody's
    with contextlib.closing(sqlite3.connect(store.path)) as raw:
        assert raw.execute("SELECT tag FROM messages").fetchall() == [("recap-2",)]


def test_emptying_and_deleting_the_account(store: PushStore) -> None:
    keep(store, "recap-1")
    keep(store, "recap-2", account=2)
    assert store.kept(1) == 2  # the league and the message
    store.clear_messages(1)
    assert (tags(store), tags(store, 2)) == ([], ["recap-2"])
    store.delete_account(2)
    assert tags(store, 2) == []
    keep(store, "recap-3", account=2)  # a message still on its way brings nothing back
    assert tags(store, 2) == []


def test_an_account_with_only_a_setting_has_its_messages_kept(store: PushStore) -> None:
    store.save_setting(3, Setting(chosen=True, drafts=True))
    keep(store, "draft-day-1", account=3)
    assert tags(store, 3) == ["draft-day-1"]


def test_nothing_yahoo_said_is_written_down(store: PushStore) -> None:
    keep(store, "kickoff-1-2", yahoo=True)
    [kept] = store.messages(1)
    assert (kept.title, kept.body) == (kept_messages.YAHOO_TITLE, kept_messages.YAHOO_BODY)
    assert kept.url == "/app/x"


def test_a_write_that_fails_says_only_its_kind(
    store: PushStore, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    def broken(*_: object) -> None:
        raise sqlite3.OperationalError("disk is full: Secret Falcons")

    monkeypatch.setattr(store, "keep_message", broken)
    with caplog.at_level(logging.WARNING):
        keep(store, "kickoff-1-2")
    assert "OperationalError" in caplog.text
    assert "Falcons" not in caplog.text


def test_missed_at_is_the_newest_lately_missed(store: PushStore, clock: Clock) -> None:
    assert kept_messages.missed_at(store, 1, clock.now) is None
    keep(store, "recap-1", sent=False)
    clock.now += 60
    keep(store, "recap-2")
    assert kept_messages.missed_at(store, 1, clock.now) == int(NOW)
    assert kept_messages.missed_at(store, 1, NOW + kept_messages.MISSED_SECONDS + 1) is None


def test_missed_at_never_raises(store: PushStore, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(store, "messages", lambda _: 1 / 0)
    assert kept_messages.missed_at(store, 1, NOW) is None
