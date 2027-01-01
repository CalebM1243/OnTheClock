"""Old rows go on a quiet server too: nothing has to be saved or opened for their time to
run out (:data:`ontheclock.main.TIDY_EVERY_SECONDS`)."""

import sqlite3
import time
from datetime import UTC, datetime
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr

from ontheclock import main
from ontheclock.accounts import AccountStore
from ontheclock.alerts_push.store import PUSH_FILE, League, PushStore, Told
from ontheclock.config import Settings
from ontheclock.league_copies import COPIES_FILE, Kind, LeagueCopies
from ontheclock.sealing import DataKey

DATA_KEY = "tidy-test-data-key-0123456789abcdef0123456789abcdef"
MONTH = 30 * 24 * 3600.0


def _rows(path: Path, table: str) -> int:
    db = sqlite3.connect(path)
    try:
        return int(db.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0])  # noqa: S608
    finally:
        db.close()


def _write_old(folder: Path, account: int) -> None:
    """A sent record and an ESPN league copy, both from a month ago."""
    key, then = DataKey(DATA_KEY), time.time() - MONTH
    push = PushStore(folder / PUSH_FILE, key=key, clock=lambda: then)
    league = League("sleeper", "123456789")
    push.watch(account, league)
    push.tell(account, league, then, Told(count=1))
    push.close()
    copies = LeagueCopies(folder / COPIES_FILE, key=key, clock=lambda: then)
    assert copies.save(account, "42", Kind.WAIVERS, b"{}", datetime.fromtimestamp(then, UTC))
    copies.close()


def _left(folder: Path) -> tuple[int, int]:
    return _rows(folder / PUSH_FILE, "sent"), _rows(folder / COPIES_FILE, "copies")


def test_old_rows_go_while_the_server_runs(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(main, "TIDY_EVERY_SECONDS", 0.05)
    path = tmp_path / "accounts.sqlite3"
    with AccountStore(path, key=DataKey(DATA_KEY)) as accounts:
        account = accounts.create("jake")[0].id
    app = main.create_app(
        Settings(environment="test", accounts_db=path, data_key=SecretStr(DATA_KEY))
    )
    with TestClient(app):
        _write_old(tmp_path, account)
        deadline = time.monotonic() + 10
        while _left(tmp_path) != (0, 0) and time.monotonic() < deadline:
            time.sleep(0.02)
        assert _left(tmp_path) == (0, 0)
