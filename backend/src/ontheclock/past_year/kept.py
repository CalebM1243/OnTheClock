"""The past years an account has drafted (#3108): year, place and record of the last
:data:`MAX_PER_ACCOUNT`. No league, no name of anyone.

Handled as the season previews are (:mod:`ontheclock.season_preview_store`): sealed with the
server's data key when there is one, deleted with the account, and kept in memory on a server
with no accounts file."""

from __future__ import annotations

import sqlite3
import threading
from pathlib import Path
from typing import Final

from ontheclock.damaged import verify
from ontheclock.sealing import DataKey, SealError, is_sealed
from ontheclock.sqlite_erase import erase_deleted, erase_earlier

MAX_PER_ACCOUNT: Final = 20
PAST_FILE = "past_years.sqlite3"

_SCHEMA = """
CREATE TABLE IF NOT EXISTS past_drafts (
    account TEXT NOT NULL,
    draft TEXT NOT NULL,
    data TEXT NOT NULL,
    PRIMARY KEY (account, draft)
);
"""


class PastDrafts:
    """Each finished draft as text, in one SQLite file (``None``: in memory). Safe from any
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

    @staticmethod
    def _context(account: str, draft: str) -> str:
        return f"past-draft:{account}:{draft}"

    def put(self, account: str, draft: str, text: str) -> None:
        """Keep a finished draft, once: the same one again changes nothing."""
        if self._key is not None:
            text = self._key.seal(text, self._context(account, draft))
        with self._lock:
            self._db.execute(
                "INSERT OR IGNORE INTO past_drafts (account, draft, data) VALUES (?,?,?)",
                (account, draft, text),
            )
            self._db.execute(
                "DELETE FROM past_drafts WHERE account = ? AND rowid NOT IN "
                "(SELECT rowid FROM past_drafts WHERE account = ? ORDER BY rowid DESC LIMIT ?)",
                (account, account, MAX_PER_ACCOUNT),
            )

    def everything(self, account: str) -> list[str]:
        """Newest first; one sealed under another key is left out."""
        with self._lock:
            rows = self._db.execute(
                "SELECT draft, data FROM past_drafts WHERE account = ? ORDER BY rowid DESC",
                (account,),
            ).fetchall()
        found = (self._open(account, str(draft), str(data)) for draft, data in rows)
        return [text for text in found if text is not None]

    def _open(self, account: str, draft: str, data: str) -> str | None:
        if not is_sealed(data):
            return data
        if self._key is None:
            return None
        try:
            return self._key.open(data, self._context(account, draft))
        except SealError:
            return None

    def count(self, account: str) -> int:
        with self._lock:
            row = self._db.execute(
                "SELECT COUNT(*) FROM past_drafts WHERE account = ?", (account,)
            ).fetchone()
        return int(row[0])

    def delete_account(self, account: str) -> int:
        with self._lock:
            return self._db.execute(
                "DELETE FROM past_drafts WHERE account = ?", (account,)
            ).rowcount
