"""The prizes a person typed for one of their leagues, and who has paid (issue #2207),
kept per account.

Handled as the followed players are (:mod:`ontheclock.followed`): sealed with the server's
data key when there is one, deleted with the account (registered in
:mod:`ontheclock.account_data`), and kept in memory on a server with no accounts file. With
a key the league of a row is a keyed hash, so the file doesn't show it.
"""

from __future__ import annotations

import sqlite3
import threading
from pathlib import Path

from ontheclock.damaged import verify
from ontheclock.sealing import DataKey, SealError, is_sealed
from ontheclock.sqlite_erase import erase_deleted, erase_earlier

MAX_PER_ACCOUNT = 40
"""Leagues one account may keep prizes for."""
PRIZES_FILE = "prizes.sqlite3"

_SCHEMA = """
CREATE TABLE IF NOT EXISTS prizes (
    account TEXT NOT NULL,
    league TEXT NOT NULL,
    data TEXT NOT NULL,
    PRIMARY KEY (account, league)
);
"""


class PrizeLimitError(ValueError):
    """The account keeps prizes for as many leagues as it may."""


class PrizeStore:
    """Each league's setup as text, in one SQLite file (``None``: in memory). Safe from any
    thread."""

    def __init__(self, path: Path | None = None, key: DataKey | None = None) -> None:
        self._key = key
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
            erase_deleted(self._db)
            self._db.executescript(_SCHEMA)
            erase_earlier(self._db)
        except BaseException:
            self._db.close()
            raise

    def close(self) -> None:
        with self._lock:
            self._db.close()

    def _league(self, platform: str, league_id: str) -> str:
        plain = f"{platform}:{league_id}"
        return plain if self._key is None else self._key.tag(f"prizes\n{plain}")

    @staticmethod
    def _context(account: str, league: str) -> str:
        return f"prizes:{account}:{league}"

    def get(self, account: str, platform: str, league_id: str) -> str | None:
        """``None`` when nothing is kept, or it was sealed under another key."""
        league = self._league(platform, league_id)
        with self._lock:
            row = self._db.execute(
                "SELECT data FROM prizes WHERE account = ? AND league = ?", (account, league)
            ).fetchone()
        return None if row is None else self._open(account, league, str(row[0]))

    def _open(self, account: str, league: str, data: str) -> str | None:
        if not is_sealed(data):
            return data
        if self._key is None:
            return None
        try:
            return self._key.open(data, self._context(account, league))
        except SealError:
            return None

    def put(self, account: str, platform: str, league_id: str, text: str) -> None:
        league = self._league(platform, league_id)
        if self._key is not None:
            text = self._key.seal(text, self._context(account, league))
        with self._lock:
            exists = self._db.execute(
                "SELECT 1 FROM prizes WHERE account = ? AND league = ?", (account, league)
            ).fetchone()
            if exists is None and self._count(account) >= MAX_PER_ACCOUNT:
                raise PrizeLimitError(f"You can keep prizes for at most {MAX_PER_ACCOUNT} leagues.")
            self._db.execute(
                "INSERT INTO prizes (account, league, data) VALUES (?,?,?) "
                "ON CONFLICT (account, league) DO UPDATE SET data = excluded.data",
                (account, league, text),
            )

    def everything(self, account: str) -> list[str]:
        """Each league's setup the account keeps, for its own download. The leagues
        themselves are kept only as tags, so they are not named."""
        with self._lock:
            rows = self._db.execute(
                "SELECT league, data FROM prizes WHERE account = ? ORDER BY rowid", (account,)
            ).fetchall()
        found = (self._open(account, str(league), str(data)) for league, data in rows)
        return [text for text in found if text is not None]

    def _count(self, account: str) -> int:
        row = self._db.execute("SELECT COUNT(*) FROM prizes WHERE account = ?", (account,))
        return int(row.fetchone()[0])

    def count(self, account: str) -> int:
        with self._lock:
            return self._count(account)

    def delete_account(self, account: str) -> int:
        with self._lock:
            cursor = self._db.execute("DELETE FROM prizes WHERE account = ?", (account,))
            return cursor.rowcount
