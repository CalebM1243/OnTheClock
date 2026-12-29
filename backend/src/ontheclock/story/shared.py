"""Week recaps kept for an open link (#2151): what a person chose to send their league.

A kept recap is a copy of one finished week, as text: it never changes and shows nothing
newer. It holds team names and player names, no league id and no account name. Anyone with
its random address can read it until it is taken back, its 60 days end, or the account
that made it is deleted (registered in :mod:`ontheclock.account_data`). A server with no
accounts file keeps them in memory.
"""

from __future__ import annotations

import secrets
import sqlite3
import threading
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path

from ontheclock.damaged import verify
from ontheclock.sqlite_erase import erase_deleted, erase_earlier

SHARED_FILE = "shared_recaps.sqlite3"
LASTS = timedelta(days=60)
MAX_LINKS = 20
MAX_BYTES_PER_ACCOUNT = 300_000
ID_BYTES = 16
"""128 random bits in a link's address."""

_SCHEMA = """
CREATE TABLE IF NOT EXISTS recaps (
    id TEXT PRIMARY KEY,
    account TEXT NOT NULL,
    body TEXT NOT NULL,
    made REAL NOT NULL,
    expires REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS recaps_account ON recaps (account);
"""


class SharedLimitError(ValueError):
    """The account holds as many links, or as much text, as it may."""


@dataclass(frozen=True)
class Shared:
    id: str
    body: str
    made: datetime
    expires: datetime


def _now() -> datetime:
    return datetime.now(UTC)


class SharedStore:
    """Kept recaps in one SQLite file (``None``: in memory). Safe to call from any thread."""

    def __init__(self, path: Path | None = None, now: Callable[[], datetime] = _now) -> None:
        self._now = now
        self._lock = threading.Lock()
        if path is not None:
            path.parent.mkdir(parents=True, exist_ok=True)
        self._db = sqlite3.connect(
            str(path) if path is not None else ":memory:",
            check_same_thread=False,
            isolation_level=None,
        )
        try:
            verify(self._db)  # junk or a cut-short file raises sqlite3.DatabaseError here
            erase_deleted(self._db)  # a recap taken back leaves no bytes behind
            self._db.executescript(_SCHEMA)
            erase_earlier(self._db)
        except BaseException:
            self._db.close()
            raise

    def close(self) -> None:
        with self._lock:
            self._db.close()

    def _end_old(self) -> None:
        self._db.execute("DELETE FROM recaps WHERE expires <= ?", (self._now().timestamp(),))

    def put(self, account: str, body: str) -> Shared:
        """Keep ``body`` under a new address."""
        size = len(body.encode())
        with self._lock:
            self._end_old()
            count, held = self._db.execute(
                "SELECT COUNT(*), COALESCE(SUM(LENGTH(CAST(body AS BLOB))), 0) "
                "FROM recaps WHERE account = ?",
                (account,),
            ).fetchone()
            if count >= MAX_LINKS or held + size > MAX_BYTES_PER_ACCOUNT:
                raise SharedLimitError
            made = self._now()
            kept = Shared(secrets.token_urlsafe(ID_BYTES), body, made, made + LASTS)
            self._db.execute(
                "INSERT INTO recaps (id, account, body, made, expires) VALUES (?,?,?,?,?)",
                (kept.id, account, body, made.timestamp(), kept.expires.timestamp()),
            )
        return kept

    def get(self, recap_id: str) -> Shared | None:
        with self._lock:
            self._end_old()
            row = self._db.execute(
                "SELECT id, body, made, expires FROM recaps WHERE id = ?", (recap_id,)
            ).fetchone()
        return None if row is None else _shared(row)

    def of_account(self, account: str) -> list[Shared]:
        """The account's links, newest first."""
        with self._lock:
            self._end_old()
            rows = self._db.execute(
                "SELECT id, body, made, expires FROM recaps WHERE account = ? ORDER BY made DESC",
                (account,),
            ).fetchall()
        return [_shared(row) for row in rows]

    def take_back(self, account: str, recap_id: str) -> None:
        """Delete the account's own link; another's is left alone."""
        with self._lock:
            self._db.execute("DELETE FROM recaps WHERE id = ? AND account = ?", (recap_id, account))

    def count(self, account: str) -> int:
        return len(self.of_account(account))

    def delete_account(self, account: str) -> int:
        with self._lock:
            cursor = self._db.execute("DELETE FROM recaps WHERE account = ?", (account,))
            return cursor.rowcount


def _shared(row: tuple[str, str, float, float]) -> Shared:
    recap_id, body, made, expires = row
    return Shared(
        recap_id, body, datetime.fromtimestamp(made, UTC), datetime.fromtimestamp(expires, UTC)
    )
