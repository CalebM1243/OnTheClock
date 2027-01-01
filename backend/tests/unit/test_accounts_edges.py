"""The edges of the accounts file: what counts as an account's key, who is kept or let
go, the limits, and the times at which something changes. Made-up people."""

from __future__ import annotations

import sqlite3
from collections.abc import Callable, Iterator
from contextlib import closing
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from ontheclock import accounts as module
from ontheclock.accounts import (
    KEY_LENGTH,
    AccountError,
    AccountStore,
    CannotJudgeError,
    looks_like_key,
    name_from_email,
    normal_email,
)
from ontheclock.sealing import DataKey


class Clock:
    def __init__(self) -> None:
        self.now = datetime(2027, 8, 1, 12, 0, tzinfo=UTC)

    def __call__(self) -> datetime:
        return self.now


@pytest.fixture
def clock() -> Clock:
    return Clock()


def opened(tmp_path: Path, clock: Clock, **values: Any) -> AccountStore:
    given = {
        "always_allowed": frozenset({"owner@example.com"}),
        "signup_open": True,
        **values,
    }
    return AccountStore(tmp_path / "accounts.sqlite3", now=clock, **given)


@pytest.fixture
def store(tmp_path: Path, clock: Clock) -> Iterator[AccountStore]:
    with opened(tmp_path, clock) as store:
        yield store


def change(store: AccountStore, sql: str, *values: object) -> None:
    """Change the file behind the store's back, as another process would."""
    with closing(sqlite3.connect(store.path)) as db, db:
        db.execute(sql, values)


# ---------------------------------------------------------- shapes and names


def test_only_a_text_of_a_keys_own_shape_looks_like_one() -> None:
    assert looks_like_key("otc_" + "a" * 43)
    assert not looks_like_key("!" * KEY_LENGTH)


def test_an_email_of_254_characters_is_the_longest_taken() -> None:
    def of(length: int) -> str:
        start = "a" * 64 + "@"
        labels = "b" * (length - len(start) - len(".com"))
        return f"{start}{labels}.com"

    assert normal_email(of(254)) == of(254)
    with pytest.raises(AccountError):
        normal_email(of(255))


def test_a_name_from_an_email_is_at_most_32_characters() -> None:
    assert name_from_email("a" * 40 + "@example.com") == "a" * 32


def test_a_second_person_of_one_name_is_numbered_from_two(store: AccountStore) -> None:
    long = "a" * 40
    names = [store.admit_google(f"sub{n}", f"{long}@e{n}.example").name for n in range(3)]
    assert names == ["a" * 32, "a" * 32 + " 2", "a" * 32 + " 3"]


@pytest.mark.parametrize("admit", ["admit_google", "account_for_google"])
def test_a_google_id_is_one_to_255_characters(store: AccountStore, admit: str) -> None:
    sign_in = getattr(store, admit)
    for subject in ("", "s" * 256):
        with pytest.raises(AccountError, match="user id"):
            sign_in(subject, "owner@example.com")
    assert sign_in("s" * 255, "owner@example.com").email == "owner@example.com"


# ------------------------------------------------------------- opening a file


def test_the_folders_above_the_file_are_made(tmp_path: Path) -> None:
    with AccountStore(tmp_path / "not" / "there" / "accounts.sqlite3") as store:
        assert store.create("a")[0].id == 1


def test_numbers_start_above_one_already_used_beside_the_file(tmp_path: Path) -> None:
    with AccountStore(tmp_path / "accounts.sqlite3", first_number=1) as store:
        assert store.create("a")[0].id == 2


def test_a_league_kept_before_the_data_key_is_sealed_when_the_key_is_set(
    tmp_path: Path, clock: Clock
) -> None:
    with opened(tmp_path, clock) as plain:
        account, _ = plain.create("a")
        plain.save_league(account.id, "made-up-choice")
    with opened(tmp_path, clock, key=DataKey("k" * 43)) as sealed:
        assert sealed.saved_league(account.id) == "made-up-choice"
        with closing(sqlite3.connect(sealed.path)) as db:
            (kept,) = db.execute("SELECT choice FROM saved_leagues").fetchone()
        assert "made-up-choice" not in kept


# -------------------------------------------------------------------- features


def test_a_rotated_keys_hint_is_its_first_eight_characters(store: AccountStore) -> None:
    store.create("a")
    account, key = store.rotate("a")
    assert account.key_hint == key[:8]


def test_features_are_found_for_more_accounts_than_one_read_takes(store: AccountStore) -> None:
    for name in ("first", "other"):
        store.create(name)
        store.set_feature(name, "beta", True)
    first, other = store.get("first").id, store.get("other").id
    asked = [first, *range(1000, 1499), other]
    found = store.features_of(asked)
    assert found[first] == frozenset({"beta"})
    assert found[other] == frozenset({"beta"})
    assert len(found) == len(asked)


def test_taking_a_feature_off_clears_the_log(
    store: AccountStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    store.create("a")
    cleared: list[bool] = []
    monkeypatch.setattr(store, "_erase_log", lambda: cleared.append(True))
    store.set_feature("a", "beta", True)
    assert cleared == []
    store.set_feature("a", "beta", False)
    assert cleared == [True]


# -------------------------------------------------------------- deleted numbers


def test_a_file_with_no_account_says_nobody_is_gone(store: AccountStore) -> None:
    number = store.create("a")[0].id
    store.delete("a")
    assert store.gone({number}) == []


def test_gone_numbers_are_those_from_one_to_the_highest_given(store: AccountStore) -> None:
    numbers = [store.create(name)[0].id for name in ("a", "b", "c")]
    store.delete("a")
    store.delete("c")
    assert numbers == [1, 2, 3]
    assert store.gone({0, 1, 2, 3, 4}) == [1, 3]
    assert store.deleted_numbers().numbers == [1, 3]


def test_a_number_given_just_before_a_jump_can_still_be_called_gone(
    tmp_path: Path, clock: Clock
) -> None:
    with opened(tmp_path, clock) as store:
        for name in ("a", "b"):
            store.create(name)
        store.delete("b")
    # Another file beside this one gave out 3 to 10.
    with opened(tmp_path, clock, first_number=10) as store:
        assert store.create("c")[0].id == 11
        assert store.gone({2, 3, 10}) == [2]
        assert store.deleted_numbers().numbers == [2]


# ------------------------------------------------------------ seen and sessions


def test_a_turned_off_account_is_not_marked_in_use(store: AccountStore) -> None:
    account, _ = store.create("a")
    store.set_disabled("a", True)
    store.note_use(account.id)
    store.note_use(999)
    assert store.get("a").last_seen_at is None


def test_a_visit_is_noted_again_an_hour_later(store: AccountStore, clock: Clock) -> None:
    _, key = store.create("a")
    first = clock.now
    store.authenticate(key)
    clock.now = first + timedelta(minutes=59)
    store.authenticate(key)
    assert store.get("a").last_seen_at == first
    clock.now = first + timedelta(hours=1)
    store.authenticate(key)
    assert store.get("a").last_seen_at == clock.now


def test_a_sessions_end_is_pushed_back_an_hour_after_it_was(
    store: AccountStore, clock: Clock
) -> None:
    account = store.admit_google("sub", "a@example.com")
    session, token = store.start_session(account.id, "web")
    clock.now += timedelta(hours=1)
    assert store.authenticate(token) is not None
    (renewed,) = store.sessions_of(account.id)
    assert renewed.expires_at == session.expires_at + timedelta(hours=1)


def test_an_account_lists_its_own_sessions_that_have_not_ended(
    store: AccountStore, clock: Clock
) -> None:
    mine = store.admit_google("sub1", "a@example.com")
    theirs = store.admit_google("sub2", "b@example.com")
    session, _ = store.start_session(mine.id, "web")
    store.start_session(theirs.id, "web")
    assert [s.id for s in store.sessions_of(mine.id)] == [session.id]
    clock.now = session.expires_at
    assert store.sessions_of(mine.id) == []


def test_an_eleventh_sign_in_ends_the_oldest(store: AccountStore) -> None:
    account = store.admit_google("sub", "a@example.com")
    ids = [store.start_session(account.id, "web")[0].id for _ in range(11)]
    assert [s.id for s in store.sessions_of(account.id)] == ids[1:]


def test_ending_what_is_no_session_ends_none(store: AccountStore) -> None:
    assert store.end_session("nonsense") is False


# ------------------------------------------------------------------ the counts


def test_those_seen_in_the_last_seven_days_are_counted(store: AccountStore, clock: Clock) -> None:
    for name in ("older", "a week ago", "today"):
        store.create(name)
    today = clock.now
    for name, ago in (("older", 8), ("a week ago", 7), ("today", 0)):
        clock.now = today - timedelta(days=ago)
        store.note_use(store.get(name).id)
    clock.now = today
    assert store.signup_stats().seen_7_days == 2


def test_no_accounts_is_still_one_page(store: AccountStore) -> None:
    assert store.accounts_page(0, 10) == ([], 1)


def test_an_account_linked_to_google_takes_none_of_the_days_places(
    store: AccountStore,
) -> None:
    store.account_for_google("sub", "a@example.com")
    assert store.signup_stats().new_today == 0


def test_no_account_is_made_past_the_most(
    store: AccountStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(module, "MAX_ACCOUNTS", 1)
    store.create("a")
    with pytest.raises(AccountError, match="already has 1"):
        store.admit_google("sub", "owner@example.com")


@pytest.mark.parametrize("how", ["the open door", "the owner"])
def test_a_full_invite_list_takes_no_more(
    store: AccountStore, monkeypatch: pytest.MonkeyPatch, how: str
) -> None:
    monkeypatch.setattr(module, "MAX_ALLOWED_EMAILS", 1)
    store.allow_email("first@example.com")
    ways: dict[str, Callable[[], object]] = {
        "the owner": lambda: store.allow_email("second@example.com"),
        "the open door": lambda: store.admit_google("sub", "second@example.com"),
    }
    with pytest.raises(AccountError, match=r"already has 1|full"):
        ways[how]()
    assert [e.email for e in store.allowed_emails()] == ["first@example.com"]


# ------------------------------------------------------- who is kept or let go


def test_signing_in_after_sign_up_closed_keeps_a_person_on_the_list(
    tmp_path: Path, clock: Clock
) -> None:
    with opened(tmp_path, clock) as store:
        store.admit_google("sub", "a@example.com")
    with opened(tmp_path, clock, signup_open=False) as store:
        store.admit_google("sub", "a@example.com")
        assert store.may_sign_in("a@example.com")


def test_moving_to_an_invited_address_makes_an_account_the_owners(
    store: AccountStore,
) -> None:
    account = store.admit_google("sub", "old@example.com")
    store.allow_email("invited@example.com")
    store.admit_google("sub", "invited@example.com")
    with closing(sqlite3.connect(store.path)) as db:
        marked = db.execute(
            "SELECT 1 FROM open_accounts WHERE account_id = ?", (account.id,)
        ).fetchone()
    assert marked is None


def test_only_an_account_the_open_door_still_vouches_for_may_be_removed(
    store: AccountStore, clock: Clock
) -> None:
    account = store.admit_google("sub", "a@example.com")
    since, before = clock.now, clock.now + timedelta(days=400)
    assert store.still_unused(account.id, since, before)
    assert not store.still_unused(999, since, before)
    assert not store.delete_unused(999, since, before)
    # Its invite-list entry is gone: nothing shows any more that the open door made it.
    store.disallow_email("a@example.com")
    assert not store.still_unused(account.id, since, before)
    assert not store.delete_unused(account.id, since, before)


@pytest.mark.parametrize("count", [-1, "many"])
def test_a_watch_with_an_unreadable_count_judges_nobody(
    store: AccountStore, clock: Clock, count: object
) -> None:
    account, _ = store.create("a")
    store.save_unused_watch(clock.now, clock.now, {account.id: (0, False)})
    assert store.unused_watch() == {account.id: (0, False)}
    change(store, "UPDATE unused_watch SET checks = ?", count)
    with pytest.raises(CannotJudgeError, match="counts"):
        store.unused_watch()
