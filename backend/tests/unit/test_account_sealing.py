"""Google sign-in emails and ids sealed at rest with the data key (security review L4):
nothing readable on disk, plain values sealed at the next open, a missing or wrong key
keeps key accounts working but stops sign-in changes, and lookups stay correct across
two processes."""

from __future__ import annotations

import sqlite3
from contextlib import closing
from pathlib import Path

import httpx
import pytest
import respx
from fastapi.testclient import TestClient

from ontheclock.accounts import AccountError, AccountNotFoundError, AccountStore
from ontheclock.cli import main as cli_main
from ontheclock.config import Settings
from ontheclock.main import create_app
from ontheclock.sealing import DataKey, is_sealed
from tests.unit.test_accounts import ADMIN, admin_headers

KEY = DataKey("k" * 43)
OTHER_KEY = DataKey("o" * 43)
FRIEND = "friend@example.com"
SUBJECT = "google-sub-1234567890"


def raw(path: Path) -> tuple[list[tuple[str | None, str | None]], list[str]]:
    """The accounts' email and Google id columns and the invite list, as stored."""
    with closing(sqlite3.connect(path)) as db:
        accounts = db.execute("SELECT email, google_sub FROM accounts").fetchall()
        allowed = [row[0] for row in db.execute("SELECT email FROM allowed_emails")]
    return accounts, allowed


def signed_up(store: AccountStore, email: str = FRIEND, subject: str = SUBJECT) -> int:
    store.allow_email(email)
    return store.account_for_google(subject, email).id


def test_with_a_key_no_email_or_google_id_is_readable_on_disk(tmp_path: Path) -> None:
    path = tmp_path / "accounts.sqlite3"
    with AccountStore(path, key=KEY) as store:
        account_id = signed_up(store)
        assert store.account_by_id(account_id).email == FRIEND  # type: ignore[union-attr]
    with path.open("rb") as file:
        data = file.read()
    for wal in path.parent.glob("*-wal"):
        data += wal.read_bytes()
    assert FRIEND.encode() not in data
    assert SUBJECT.encode() not in data
    accounts, allowed = raw(path)
    assert all(is_sealed(value) for row in accounts for value in row if value is not None)
    assert all(is_sealed(value) for value in allowed)
    # Read back by a new process with the key: found by Google id and by email.
    with AccountStore(path, key=KEY) as store:
        assert store.may_sign_in(FRIEND)
        assert store.account_for_google(SUBJECT, FRIEND).id == account_id
        assert store.account_for_google("new-sub", FRIEND).id != account_id  # moved
        assert store.account_by_id(account_id).email is None  # type: ignore[union-attr]


def test_plain_values_are_sealed_when_the_key_is_set(tmp_path: Path) -> None:
    path = tmp_path / "accounts.sqlite3"
    with AccountStore(path) as store:
        account_id = signed_up(store)
    accounts, allowed = raw(path)
    assert accounts == [(FRIEND, SUBJECT)]
    assert allowed == [FRIEND]
    with AccountStore(path, key=KEY) as store:
        assert store.account_by_id(account_id).email == FRIEND  # type: ignore[union-attr]
        assert store.account_for_google(SUBJECT, FRIEND).id == account_id
    accounts, allowed = raw(path)
    assert all(is_sealed(value) for row in accounts for value in row if value is not None)
    assert all(is_sealed(value) for value in allowed)


@pytest.mark.parametrize("key", [None, OTHER_KEY], ids=["missing", "wrong"])
def test_without_the_right_key_keys_work_but_sign_in_changes_are_refused(
    tmp_path: Path, key: DataKey | None
) -> None:
    path = tmp_path / "accounts.sqlite3"
    with AccountStore(path, key=KEY) as store:
        signed_up(store)
        keyed, secret = store.create("caleb")
        session = store.start_session(store.account_for_google(SUBJECT, FRIEND).id, "web")[1]
    with AccountStore(path, key=key) as store:
        assert store.unreadable == 3  # the email, the Google id, the invite-list entry
        assert store.authenticate(secret) == store.account_by_id(keyed.id)
        assert store.authenticate(session) is None  # its email can't be read
        assert not store.may_sign_in(FRIEND)
        # Nothing is made twice: no second account, no second invite-list entry.
        with pytest.raises(AccountError, match="ONTHECLOCK_DATA_KEY"):
            store.account_for_google(SUBJECT, FRIEND)
        with pytest.raises(AccountError, match="ONTHECLOCK_DATA_KEY"):
            store.allow_email(FRIEND)
        with pytest.raises(AccountError, match="ONTHECLOCK_DATA_KEY"):
            store.disallow_email(FRIEND)
        assert len(store) == 2
    with AccountStore(path, key=KEY) as store:  # the key is back: all as it was
        assert store.unreadable == 0
        assert store.may_sign_in(FRIEND)
        assert store.authenticate(session) is not None


def test_two_processes_never_give_one_email_two_accounts(tmp_path: Path) -> None:
    path = tmp_path / "accounts.sqlite3"
    with AccountStore(path, key=KEY) as first, AccountStore(path, key=KEY) as second:
        first.allow_email(FRIEND)
        second.allow_email(FRIEND)  # seen inside the write: once
        assert len(first.allowed_emails()) == 1
        old = first.account_for_google("sub-1", FRIEND).id
        new = second.account_for_google("sub-2", FRIEND).id  # the email moves
        assert first.account_by_id(old).email is None  # type: ignore[union-attr]
        assert first.account_by_id(new).email == FRIEND  # type: ignore[union-attr]
        assert second.account_for_google("sub-1", FRIEND).id == old  # by Google id
        assert second.disallow_email(FRIEND) == 0  # no sessions to end
        assert not first.may_sign_in(FRIEND)
        with pytest.raises(AccountNotFoundError):
            first.disallow_email(FRIEND)


def test_a_sealed_email_copied_to_another_account_does_not_open(tmp_path: Path) -> None:
    path = tmp_path / "accounts.sqlite3"
    with AccountStore(path, key=KEY) as store:
        one = signed_up(store, "one@example.com", "sub-1")
        two = signed_up(store, "two@example.com", "sub-2")
    with closing(sqlite3.connect(path)) as db, db:
        (sealed,) = db.execute("SELECT email FROM accounts WHERE id = ?", (one,)).fetchone()
        db.execute("UPDATE accounts SET email = NULL WHERE id = ?", (one,))
        db.execute("UPDATE accounts SET email = ? WHERE id = ?", (sealed, two))
    with AccountStore(path, key=KEY) as store:
        assert store.account_by_id(two).email is None  # type: ignore[union-attr]
        assert store.unreadable == 1


def test_the_server_seals_with_the_data_key_setting(tmp_path: Path) -> None:
    path = tmp_path / "accounts.sqlite3"
    with AccountStore(path) as store:
        signed_up(store)
    settings = Settings(accounts_db=path, admin_token="a" * 40, data_key="d" * 43)  # type: ignore[arg-type]
    with TestClient(create_app(settings)):
        pass
    accounts, allowed = raw(path)
    assert all(is_sealed(value) for row in accounts for value in row if value is not None)
    assert all(is_sealed(value) for value in allowed)
    with AccountStore(path, key=DataKey("d" * 43)) as store:
        assert store.may_sign_in(FRIEND)


@pytest.mark.parametrize("value", ["short", "  "])
def test_a_short_data_key_is_refused_and_a_blank_one_is_none(value: str) -> None:
    if value.strip():
        with pytest.raises(ValueError, match="ONTHECLOCK_DATA_KEY"):
            Settings(data_key=value)  # type: ignore[arg-type]
    else:
        assert Settings(data_key=value).data_key is None  # type: ignore[arg-type]


# ------------------------------------------------------------ a key lost for good


@pytest.mark.parametrize("key", [None, OTHER_KEY], ids=["missing", "wrong"])
def test_a_lost_key_can_be_given_up_on(tmp_path: Path, key: DataKey | None) -> None:
    path = tmp_path / "accounts.sqlite3"
    with AccountStore(path, key=KEY) as store:
        lost = signed_up(store)
        keyed, secret = store.create("caleb")
    with AccountStore(path, key=key) as store:
        dropped = store.drop_unreadable()
        assert (dropped.emails, dropped.google_ids, dropped.invites) == (1, 1, 1)
        assert store.unreadable == 0
        assert store.drop_unreadable() == type(dropped)(0, 0, 0)  # nothing left to drop
        assert store.authenticate(secret) is not None  # key accounts untouched
        # Sign-in works again: the old account no longer holds the email, so the person
        # gets a new one once they are on the invite list again.
        store.allow_email(FRIEND)
        assert store.account_for_google(SUBJECT, FRIEND).id not in (lost, keyed.id)
        assert store.account_by_id(lost) is not None  # kept, by key only
    accounts, allowed = raw(path)
    assert len([value for row in accounts for value in row if value is not None]) == 2
    assert len(allowed) == 1


def test_dropping_keeps_everything_the_key_opens(tmp_path: Path) -> None:
    path = tmp_path / "accounts.sqlite3"
    with AccountStore(path) as store:
        signed_up(store, "plain@example.com", "sub-plain")  # written before the key
    with AccountStore(path, key=KEY) as store:
        signed_up(store)
        dropped = store.drop_unreadable()
        assert (dropped.emails, dropped.google_ids, dropped.invites) == (0, 0, 0)
        assert store.may_sign_in("plain@example.com")
        assert store.may_sign_in(FRIEND)


def test_the_operator_drops_unreadable_data_through_the_server(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    path = tmp_path / "accounts.sqlite3"
    with AccountStore(path, key=KEY) as store:
        signed_up(store)
    settings = Settings(accounts_db=path, admin_token=ADMIN, data_key="o" * 43)  # type: ignore[arg-type]
    with TestClient(create_app(settings)) as api:
        url = "/api/v1/admin/sign-in-data/drop-unreadable"
        assert api.post(url).status_code == 401
        answer = api.post(url, headers=admin_headers())
        assert answer.status_code == 200
        assert answer.json() == {
            "emails": 1,
            "googleIds": 1,
            "invites": 1,
            "phones": 0,
            "alertsRestart": False,
        }
        assert FRIEND not in answer.text
    monkeypatch.setenv("ONTHECLOCK_ADMIN_TOKEN", ADMIN)
    with respx.mock(assert_all_called=True) as mock:
        mock.post(f"https://otc.example.com{url}").mock(
            return_value=httpx.Response(200, json={"emails": 2, "googleIds": 2, "invites": 3})
        )
        server = ["--server", "https://otc.example.com"]
        assert cli_main(["admin", "accounts", "drop-unreadable", *server]) == 0
    assert "dropped 2 emails, 2 Google ids and 3 invite-list entries" in capsys.readouterr().out
    # Never on a file directly: the CLI doesn't have the server's key.
    with pytest.raises(SystemExit, match="--server"):
        cli_main(["admin", "accounts", "drop-unreadable", "--db", str(path)])
