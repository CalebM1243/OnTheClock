"""A deleted account or imported draft leaves no bytes behind in the server's SQLite
files, the write-ahead log included (:mod:`ontheclock.sqlite_erase`, data audit Dec
2026). Before, ``DELETE`` only marked the space free, so a copy of the volume kept them."""

from __future__ import annotations

import sqlite3
import time
from contextlib import closing
from pathlib import Path

import pytest

from ontheclock.accounts import AccountNotFoundError, AccountStore
from ontheclock.board.notes import NOTES_FILE, NoteStore
from ontheclock.imports import IMPORTS_FILE, ImportStore
from ontheclock.sealing import DataKey
from ontheclock.sqlite_erase import erase_log
from tests.unit.test_league_imports import LEAGUE, draft

NAME = "zanzibar-tester"


def on_disk(path: Path) -> bytes:
    """The file and whatever SQLite keeps beside it (its log and shared memory)."""
    return b"".join(
        p.read_bytes() for p in (path, path.with_name(path.name + "-wal")) if p.exists()
    )


@pytest.mark.parametrize("own", [True, False], ids=["self-delete", "operator-delete"])
def test_a_deleted_account_leaves_no_name_in_the_files(tmp_path: Path, own: bool) -> None:
    path = tmp_path / "accounts.sqlite3"
    with AccountStore(path) as store:
        account, _key = store.create(NAME)
        store.create("someone-who-stays")
        assert NAME.encode() in on_disk(path)
        if own:
            store.delete_own(account.id)
        else:
            store.delete(NAME)
        # While the server still runs (the store open), not only after it stops.
        assert NAME.encode() not in on_disk(path)
        assert store.get("someone-who-stays").name == "someone-who-stays"
    assert NAME.encode() not in on_disk(path)


def test_deleted_imports_leave_no_draft_in_the_files(tmp_path: Path) -> None:
    path = tmp_path / IMPORTS_FILE
    with ImportStore(path) as store:
        store.add("1", "espn", LEAGUE, [draft("2025"), draft("2026")])
        store.add("2", "espn", "515151", [draft("2026")])
        with closing(sqlite3.connect(path)) as db:
            stored = db.execute("SELECT draft FROM imports WHERE account = ?", ("1",)).fetchall()
            others = db.execute("SELECT draft FROM imports WHERE account = ?", ("2",)).fetchall()
        assert len(stored) == 2
        # A piece of each stored draft that only that draft has (the other account's
        # copy of a season shares its picks): its hashed ids, sealed or not.
        pieces = [
            piece
            for row in stored
            for piece in (row[0][i : i + 48].encode() for i in range(0, len(row[0]) - 48, 48))
            if not any(piece in other[0].encode() for other in others)
        ]
        assert pieces
        assert all(piece in on_disk(path) for piece in pieces)
        assert store.delete_account("1") == 2
        left = on_disk(path)
        assert not any(piece in left for piece in pieces)
        assert store.count("2") == 1


def test_erase_log_says_when_it_could_not(tmp_path: Path) -> None:
    path = tmp_path / "x.sqlite3"
    db = sqlite3.connect(path, isolation_level=None)
    db.execute("PRAGMA journal_mode=WAL")
    db.execute("CREATE TABLE t (v TEXT)")
    db.execute("INSERT INTO t VALUES ('x')")
    reader = sqlite3.connect(path, isolation_level=None)
    reader.execute("BEGIN")
    reader.execute("SELECT * FROM t").fetchall()  # holds a snapshot: the log must stay
    db.execute("INSERT INTO t VALUES ('y')")
    assert erase_log(db) is False
    reader.execute("COMMIT")
    assert erase_log(db) is True
    assert path.with_name(path.name + "-wal").stat().st_size == 0
    reader.close()
    db.close()


def test_emails_sealed_later_leave_no_plain_copy(tmp_path: Path) -> None:
    """The operator sets the data key on a server that already has people."""
    path = tmp_path / "accounts.sqlite3"
    email, invited = "zoe.quux@example.com", "yan.quux@example.com"
    with AccountStore(path) as store:
        store.allow_email(invited)
        store.allow_email(email)
        store.account_for_google("google-subject-1", email)
        assert email.encode() in on_disk(path)
    with AccountStore(path, key=DataKey("k" * 44)) as store:
        left = on_disk(path)  # while it runs, the log included
        for plain in (email, invited, "google-subject-1"):
            assert plain.encode() not in left
        assert store.may_sign_in(email)


def test_an_email_taken_off_the_invite_list_leaves_the_files(tmp_path: Path) -> None:
    path = tmp_path / "accounts.sqlite3"
    with AccountStore(path) as store:
        store.allow_email("zoe.quux@example.com")
        assert b"zoe.quux" in on_disk(path)
        assert store.disallow_email("zoe.quux@example.com") == 0
        assert b"zoe.quux" not in on_disk(path)


def test_a_cleared_note_leaves_the_file(tmp_path: Path) -> None:
    path = tmp_path / NOTES_FILE
    store = NoteStore(path)
    store.put("1", "sleeper:1", "target", "handcuff for quuxbert")
    store.put("1", "sleeper:2", None, "plughton is my sleeper")
    assert b"quuxbert" in on_disk(path)
    store.put("1", "sleeper:1", None, "")
    assert b"quuxbert" not in on_disk(path)
    assert store.delete_account("1") == 1
    assert b"plughton" not in on_disk(path)
    store.close()


def test_a_busy_log_holds_a_delete_up_only_briefly(tmp_path: Path) -> None:
    """Deletes run beside live drafts: a reader in the way must not cost five seconds."""
    path = tmp_path / "accounts.sqlite3"
    with AccountStore(path) as store, closing(sqlite3.connect(path)) as reader:
        store.create(NAME)
        reader.execute("BEGIN")
        reader.execute("SELECT * FROM accounts").fetchall()
        begin = time.monotonic()
        store.delete(NAME)
        assert time.monotonic() - begin < 2.5
        with pytest.raises(AccountNotFoundError):
            store.get(NAME)
