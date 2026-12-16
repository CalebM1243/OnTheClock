"""A deleted account or imported draft leaves no bytes behind in the server's SQLite
files, the write-ahead log included (:mod:`ontheclock.sqlite_erase`, data audit Dec
2026). Before, ``DELETE`` only marked the space free, so a copy of the volume kept them."""

from __future__ import annotations

import sqlite3
from contextlib import closing
from pathlib import Path

import pytest

from ontheclock.accounts import AccountStore
from ontheclock.imports import IMPORTS_FILE, ImportStore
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
