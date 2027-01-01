"""Edges of the accounts file: what another process changed is seen by every read, what is
deleted leaves the log too, and who may sign in while sign-up is closed."""

from __future__ import annotations

import sqlite3
from collections.abc import Callable, Iterator
from contextlib import closing
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from ontheclock.accounts import (
    AccountStore,
    looks_like_key,
    looks_like_session,
    new_key,
    new_session_token,
)

NOW = datetime(2027, 8, 1, 12, 0, tzinfo=UTC)
OWNER = "owner@example.com"


def opened(path: Path, *, signup_open: bool = True) -> AccountStore:
    return AccountStore(
        path, now=lambda: NOW, always_allowed=frozenset({OWNER}), signup_open=signup_open
    )


@pytest.fixture
def path(tmp_path: Path) -> Path:
    return tmp_path / "accounts.sqlite3"


@pytest.fixture
def store(path: Path) -> Iterator[AccountStore]:
    with opened(path) as made:
        yield made


def log_size(path: Path) -> int:
    log = path.with_name(path.name + "-wal")
    return log.stat().st_size if log.exists() else 0


def test_a_key_or_token_with_a_line_break_after_it_is_neither() -> None:
    key, token = new_key(), new_session_token()
    assert looks_like_key(key)
    assert looks_like_session(token)
    assert not looks_like_key(key + "\n")
    assert not looks_like_session(token + "\n")


def test_every_read_sees_what_another_process_changed(path: Path, store: AccountStore) -> None:
    reads: dict[str, Callable[[AccountStore, int], bool]] = {
        "account_by_id": lambda s, i: s.account_by_id(i) is not None,
        "accounts": lambda s, i: any(a.id == i for a in s.accounts()),
        "len": lambda s, i: len(s) == 1,
        "page": lambda s, i: bool(s.accounts_page(0, 5)[0]),
        "stats": lambda s, i: s.signup_stats().accounts == 1,
        "named": lambda s, i: s.id_named("jake") == i,
        "invites": lambda s, i: any(e.email == "a@example.com" for e in s.allowed_emails()),
        "may": lambda s, i: s.may_sign_in("a@example.com"),
    }
    readers = {name: opened(path) for name in reads}
    try:
        assert not any(reads[name](reader, 1) for name, reader in readers.items())
        number = store.create("jake")[0].id
        store.allow_email("a@example.com")
        assert {name: reads[name](reader, number) for name, reader in readers.items()} == {
            name: True for name in reads
        }
    finally:
        for reader in readers.values():
            reader.close()


@pytest.mark.parametrize(
    "delete",
    [
        lambda s, i: s.forget_saved_league(i),
        lambda s, i: s.forget_draft_readings(i),
        lambda s, i: s.prune_draft_readings(NOW + timedelta(days=1)),
    ],
    ids=["league", "readings", "old readings"],
)
def test_what_is_deleted_leaves_the_log_too(
    path: Path, store: AccountStore, delete: object
) -> None:
    number = store.create("jake")[0].id
    store.save_league(number, "sleeper:1:2")
    store.save_draft_reading(number, "sleeper", NOW, 3, oldest=NOW - timedelta(days=1))
    assert log_size(path) > 0
    assert delete(store, number) == 1  # type: ignore[operator]
    assert log_size(path) == 0


def test_a_new_reading_drops_the_ones_too_old(store: AccountStore) -> None:
    number = store.create("jake")[0].id
    store.save_draft_reading(number, "espn", NOW - timedelta(days=9), 1, oldest=NOW - timedelta(30))
    store.save_draft_reading(number, "sleeper", NOW, 2, oldest=NOW - timedelta(days=7))
    assert [row[0] for row in store.draft_readings(number)] == ["sleeper"]


def test_rows_an_older_server_left_for_a_deleted_account_go_at_the_next_start(
    path: Path,
) -> None:
    with opened(path) as first:
        stays, goes = first.create("stays")[0].id, first.create("goes")[0].id
        for number in (stays, goes):
            first.save_league(number, "sleeper:1:2")
            first.save_draft_reading(number, "sleeper", NOW, 1, oldest=NOW - timedelta(1))
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("DELETE FROM accounts WHERE id = ?", (goes,))
    with opened(path) as again:
        assert again.saved_league(goes) is None
        assert again.draft_readings(goes) == []
        assert again.saved_league(stays) == "sleeper:1:2"
        assert len(again.draft_readings(stays)) == 1


def test_with_sign_up_closed_an_account_off_the_list_does_not_get_in(path: Path) -> None:
    with opened(path) as store:
        store.admit_google("sub", "a@example.com")
        assert store.sign_in_check("sub", "a@example.com") == "allowed"
    with opened(path, signup_open=False) as store:
        assert store.sign_in_check("sub", "a@example.com") == "allowed"  # still on the list
        store.disallow_email("a@example.com")
        assert store.sign_in_check("sub", "a@example.com") == "not_invited"


def test_the_new_account_notice_is_given_once(store: AccountStore) -> None:
    told: list[int] = []
    for _ in range(3):
        store.admit_google("sub", "a@example.com", on_new=lambda: told.append(1))
    assert told == [1]


def test_keeping_a_session_that_is_not_one_keeps_none(store: AccountStore) -> None:
    number = store.admit_google("sub", "a@example.com").id
    kept = store.start_session(number, "web")[1]
    other = store.start_session(number, "extension")[1]
    assert store.end_other_sessions(number, kept) == 1
    assert store.session_for(other) is None
    assert store.session_for(kept) is not None
    assert store.end_other_sessions(number, "junk") == 1
    assert store.session_for(kept) is None


def test_an_extension_signed_in_before_rows_were_kept_still_counts(
    path: Path, store: AccountStore
) -> None:
    number = store.admit_google("sub", "a@example.com").id
    assert not store.used_extension(number)
    store.start_session(number, "extension")
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("DELETE FROM extension_used")
    assert store.used_extension(number)


def test_a_name_nobody_has_gives_no_number(store: AccountStore) -> None:
    assert store.id_named("nobody") is None
    assert store.id_named("jake") is None
    number = store.create("jake")[0].id
    assert store.id_named("jake") == number
