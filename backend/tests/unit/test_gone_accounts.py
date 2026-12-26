"""At start, nothing stays for an account that no longer exists."""

from __future__ import annotations

import sqlite3
from contextlib import closing
from pathlib import Path

from fastapi.testclient import TestClient
from pydantic import SecretStr

from ontheclock.accounts import AccountStore
from ontheclock.alerts_push.store import PUSH_FILE, DraftNote, PushStore, Setting
from ontheclock.config import Settings
from ontheclock.main import create_app
from ontheclock.sealing import DataKey

KEY = "d" * 44


def _settings(tmp_path: Path) -> Settings:
    return Settings(
        accounts_db=tmp_path / "accounts.sqlite3", data_key=SecretStr(KEY), environment="test"
    )


def _leave_behind(tmp_path: Path, people: int, deleted: int) -> list[int]:
    """``people`` accounts with things kept, the first ``deleted`` of which are then
    removed from the accounts file alone, as an older version's deletion would leave the
    newer tables."""
    with AccountStore(tmp_path / "accounts.sqlite3", key=DataKey(KEY)) as accounts:
        ids = [accounts.create(f"person {n}")[0].id for n in range(people)]
        for n, number in enumerate(ids):
            accounts.set_feature(f"person {n}", "something", True)
            accounts.note_delivery(number)
    push = PushStore(tmp_path / PUSH_FILE, key=DataKey(KEY))
    for number in ids:
        push.save_setting(number, Setting(drafts=True))
        push.keep_drafts(number, [DraftNote("sleeper", "1")])
    push.close()
    with AccountStore(tmp_path / "accounts.sqlite3", key=DataKey(KEY)) as accounts:
        for number in ids[:deleted]:
            accounts._db.execute("DELETE FROM accounts WHERE id = ?", (number,))
    return ids


def _kept(tmp_path: Path, number: int) -> tuple[int, int, int]:
    with closing(sqlite3.connect(tmp_path / "accounts.sqlite3")) as db:
        ticked, delivered = (
            db.execute(f"SELECT COUNT(*) FROM {table} WHERE account_id = ?", (number,)).fetchone()[  # noqa: S608
                0
            ]
            for table in ("account_features", "account_deliveries")
        )
    push = PushStore(tmp_path / PUSH_FILE, key=DataKey(KEY))
    drafts = len(push.draft_notes(number))
    push.close()
    return ticked, delivered, drafts


def _start(tmp_path: Path) -> None:
    with TestClient(create_app(_settings(tmp_path))):
        pass


def test_a_deleted_accounts_leftovers_go_and_the_others_stay(tmp_path: Path) -> None:
    gone, stays = _leave_behind(tmp_path, 2, 1)
    _start(tmp_path)
    assert _kept(tmp_path, gone) == (0, 0, 0)
    assert _kept(tmp_path, stays) == (1, 1, 1)


def test_so_many_missing_at_once_are_kept(tmp_path: Path) -> None:
    ids = _leave_behind(tmp_path, 23, 22)
    _start(tmp_path)
    assert _kept(tmp_path, ids[0]) == (1, 1, 1)


def test_nothing_goes_after_the_accounts_file_was_damaged(tmp_path: Path) -> None:
    gone, _ = _leave_behind(tmp_path, 2, 1)
    (tmp_path / "accounts.sqlite3.damaged-20270101T000000Z").write_bytes(b"old")
    _start(tmp_path)
    assert _kept(tmp_path, gone) == (1, 1, 1)


def _drafts(tmp_path: Path, number: int) -> int:
    push = PushStore(tmp_path / PUSH_FILE, key=DataKey(KEY))
    try:
        return len(push.draft_notes(number))
    finally:
        push.close()


def test_a_missing_accounts_file_loses_nothing_of_those_it_held(tmp_path: Path) -> None:
    ids = _leave_behind(tmp_path, 8, 0)
    for found in tmp_path.glob("accounts.sqlite3*"):
        found.unlink()
    _start(tmp_path)
    with AccountStore(tmp_path / "accounts.sqlite3", key=DataKey(KEY)) as accounts:
        new = accounts.create("first again")[0].id
    assert new > max(ids)
    _start(tmp_path)
    assert [_drafts(tmp_path, n) for n in ids] == [1] * 8


def test_an_older_copy_of_the_accounts_file_loses_nothing(tmp_path: Path) -> None:
    ids = _leave_behind(tmp_path, 8, 0)
    db = sqlite3.connect(tmp_path / "accounts.sqlite3")
    for number in ids[3:]:
        for table in ("account_features", "account_deliveries"):
            db.execute(f"DELETE FROM {table} WHERE account_id=?", (number,))  # noqa: S608
        db.execute("DELETE FROM accounts WHERE id=?", (number,))
    db.execute("UPDATE sqlite_sequence SET seq=? WHERE name='accounts'", (ids[2],))
    db.commit()
    db.close()
    _start(tmp_path)
    assert [_drafts(tmp_path, n) for n in ids] == [1] * 8
