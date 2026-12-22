"""The last ESPN league reads, sealed on the volume, so a restart doesn't empty the
League page (issue #503).

Everything the server works out about an ESPN league lives in memory, and every deploy
restarts it. So what the extension last sent for each account, league and page is kept
in one SQLite file beside the accounts file, and the first ask after a restart works the
answer out again from it (:mod:`ontheclock.api.restore`). What is stored is what was
**sent**, so new code gives new numbers. The scouting report is the one exception: its
upload holds past drafts, which are saved only with the person's consent
(:mod:`ontheclock.imports`), so the worked-out report (team names and habits) is kept.

* Only for accounts, and only with a data key (``ONTHECLOCK_DATA_KEY``). Each value is
  compressed and sealed with it, bound to its row; the league id is a keyed hash, so the
  file shows no league, team or player.
* Kept as long as the memory copy would be, at most :data:`MAX_LEAGUES` leagues and
  :data:`MAX_ACCOUNT_BYTES` per account and :data:`MAX_TOTAL_BYTES` in all (the oldest
  reads go first).
* It is a cache: a damaged file is removed, and any failure to read or write it is
  logged without ids and leaves the server working from memory. Deleting is the
  exception: it raises, so an account is never deleted with its reads left behind.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import sqlite3
import threading
import time
import zlib
from collections.abc import Awaitable, Callable, Iterator, Mapping
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from pathlib import Path
from typing import Any

from fastapi import Depends, FastAPI, Request

from ontheclock.sealing import DataKey, SealError
from ontheclock.sqlite_erase import erase_deleted, erase_earlier, erase_log

log = logging.getLogger(__name__)

COPIES_FILE = "espn_leagues.sqlite3"
MAX_LEAGUES = 10
MAX_ACCOUNT_BYTES = 8_000_000
MAX_TOTAL_BYTES = 200_000_000
DAY = 24 * 3600.0
BUSY_TIMEOUT_MS = 2000


class Kind(StrEnum):
    WAIVERS = "waivers"
    HISTORY = "history"
    RIVALRIES = "rivalries"
    SCOUTING = "scouting"
    PRACTICE = "practice"


KEEP_SECONDS: Mapping[Kind, float] = {
    Kind.WAIVERS: 7 * DAY,
    Kind.HISTORY: 7 * DAY,
    Kind.RIVALRIES: 7 * DAY,
    Kind.SCOUTING: 7 * DAY,
    Kind.PRACTICE: 14 * DAY,
}
"""The same as the memory stores keep them."""

_SCHEMA = """
CREATE TABLE IF NOT EXISTS copies (
    account INTEGER NOT NULL,
    league TEXT NOT NULL,
    kind TEXT NOT NULL,
    saved REAL NOT NULL,
    data BLOB NOT NULL,
    PRIMARY KEY (account, league, kind)
);
"""


@dataclass(frozen=True)
class Copy:
    kind: Kind
    league_id: str
    read_at: datetime
    payload: bytes


class LeagueCopies:
    """The file. Safe to call from any thread. Without a ``key`` nothing is saved or
    read, but what an earlier run saved can still be deleted."""

    def __init__(
        self, path: Path, *, key: DataKey | None, clock: Callable[[], float] = time.time
    ) -> None:
        self.path = path
        self._key = key
        self._clock = clock
        self._lock = threading.Lock()
        self._db = self._open(path)
        self.purge()

    @staticmethod
    def _open(path: Path) -> sqlite3.Connection:
        path.parent.mkdir(parents=True, exist_ok=True)
        db = sqlite3.connect(path, check_same_thread=False, isolation_level=None)
        try:
            db.execute(f"PRAGMA busy_timeout={BUSY_TIMEOUT_MS}")
            erase_deleted(db)
            db.execute("PRAGMA journal_mode=WAL")
            db.executescript(_SCHEMA)
            if db.execute("PRAGMA quick_check").fetchone()[0] != "ok":
                raise sqlite3.DatabaseError("quick_check failed")
            erase_earlier(db)
        except BaseException:
            db.close()
            raise
        return db

    def close(self) -> None:
        with self._lock:
            self._db.close()

    @contextlib.contextmanager
    def _writing(self) -> Iterator[sqlite3.Connection]:
        with self._lock:
            self._db.execute("BEGIN IMMEDIATE")
            try:
                yield self._db
                self._db.execute("COMMIT")
            except BaseException:
                if self._db.in_transaction:
                    self._db.execute("ROLLBACK")
                raise

    def _expire(self, db: sqlite3.Connection) -> int:
        now, gone = self._clock(), 0
        for kind, keep in KEEP_SECONDS.items():
            gone += db.execute(
                "DELETE FROM copies WHERE kind = ? AND saved <= ?", (kind, now - keep)
            ).rowcount
        return gone

    def _erase(self) -> None:
        with self._lock:
            erase_log(self._db)

    def purge(self) -> None:
        """Delete reads past their time from the file. Never raises."""
        try:
            with self._writing() as db:
                gone = self._expire(db)
            if gone:
                self._erase()
        except sqlite3.Error as exc:
            log.warning("espn league copies: not cleaned (%s)", type(exc).__name__)

    @staticmethod
    def _context(account: int, league: str, kind: str) -> str:
        return f"espn-league\n{account}\n{league}\n{kind}"

    def save(
        self,
        account: int,
        league_id: str,
        kind: Kind,
        payload: bytes,
        read_at: datetime,
    ) -> None:
        """Keep the latest ``payload``. Never raises: it is a cache."""
        if self._key is None:
            return
        try:
            league = self._key.tag(league_id)
            head = json.dumps({"league": league_id, "readAt": read_at.isoformat()})
            data = self._key.seal_bytes(
                zlib.compress(head.encode() + b"\n" + payload, 6),
                self._context(account, league, kind),
            )
            if len(data) > MAX_ACCOUNT_BYTES:
                return
            with self._writing() as db:
                self._expire(db)
                db.execute(
                    "INSERT OR REPLACE INTO copies VALUES (?, ?, ?, ?, ?)",
                    (account, league, kind, read_at.timestamp(), data),
                )
                self._trim(db, account)
            # A replaced or dropped read leaves no older copy in the log.
            self._erase()
        except (sqlite3.Error, OSError) as exc:
            log.warning("espn league copies: not saved (%s)", type(exc).__name__)

    def _trim(self, db: sqlite3.Connection, account: int) -> int:
        """The oldest reads past the limits go; how many did."""
        before = db.total_changes
        db.execute(
            "DELETE FROM copies WHERE account = ? AND league NOT IN (SELECT league FROM copies "
            "WHERE account = ? GROUP BY league ORDER BY MAX(saved) DESC LIMIT ?)",
            (account, account, MAX_LEAGUES),
        )
        for where, args, most in (
            (" WHERE account = ?", (account,), MAX_ACCOUNT_BYTES),
            ("", (), MAX_TOTAL_BYTES),
        ):
            db.execute(
                "DELETE FROM copies WHERE rowid IN (SELECT rowid FROM (SELECT rowid, "  # noqa: S608
                "SUM(LENGTH(data)) OVER (ORDER BY saved DESC, rowid DESC) AS total "
                f"FROM copies{where}) WHERE total > ?)",
                (*args, most),
            )
        return db.total_changes - before

    def load(self, account: int, league_id: str | None = None) -> list[Copy]:
        """The account's reads (one league's, or all), oldest first. A row that can't be
        opened (another key, damage) is left out. Never raises."""
        self.purge()
        if self._key is None:
            return []
        query = "SELECT league, kind, data FROM copies WHERE account = ?"
        args: tuple[Any, ...] = (account,)
        if league_id is not None:
            query, args = query + " AND league = ?", (*args, self._key.tag(league_id))
        try:
            with self._lock:
                rows = self._db.execute(query + " ORDER BY saved", args).fetchall()
        except sqlite3.Error as exc:
            log.warning("espn league copies: not read (%s)", type(exc).__name__)
            return []
        out, unreadable = [], 0
        for league, kind, data in rows:
            try:
                plain = zlib.decompress(
                    self._key.open_bytes(data, self._context(account, league, kind))
                )
                head, _, payload = plain.partition(b"\n")
                told = json.loads(head)
                read_at = datetime.fromisoformat(told["readAt"])
                out.append(Copy(Kind(kind), told["league"], read_at, payload))
            except (SealError, zlib.error, ValueError, KeyError, TypeError):
                unreadable += 1
        if unreadable:
            log.warning("espn league copies: %d could not be opened", unreadable)
        return out

    def drop(self, account: int, league_id: str, kind: Kind) -> None:
        """Forget one read the running code can't use. Never raises."""
        if self._key is None:
            return
        try:
            with self._writing() as db:
                db.execute(
                    "DELETE FROM copies WHERE account = ? AND league = ? AND kind = ?",
                    (account, self._key.tag(league_id), kind),
                )
            self._erase()
        except sqlite3.Error as exc:
            log.warning("espn league copies: not dropped (%s)", type(exc).__name__)

    def count(self, account: int) -> int:
        self.purge()
        with self._lock:
            return int(
                self._db.execute(
                    "SELECT COUNT(*) FROM copies WHERE account = ?", (account,)
                ).fetchone()[0]
            )

    def delete_account(self, account: int) -> int:
        with self._writing() as db:
            gone = db.execute("DELETE FROM copies WHERE account = ?", (account,)).rowcount
        self._erase()
        return gone


@contextlib.contextmanager
def opened_copies(path: Path | None, key: DataKey | None) -> Iterator[LeagueCopies | None]:
    """The store for the server's life. ``None``: nothing is kept on disk. A damaged
    file is removed (everything in it comes back from ESPN) and replaced next start."""
    store = None
    if path is not None and (key is not None or path.exists()):
        try:
            store = LeagueCopies(path, key=key)
        except (sqlite3.OperationalError, OSError) as exc:
            log.warning("espn league copies: unavailable (%s)", type(exc).__name__)
        except sqlite3.DatabaseError as exc:
            log.warning("espn league copies: damaged file removed (%s)", type(exc).__name__)
            for suffix in ("", "-wal", "-shm"):
                with contextlib.suppress(OSError):
                    path.with_name(path.name + suffix).unlink(missing_ok=True)
    try:
        yield store
    finally:
        if store is not None:
            store.close()


Apply = Callable[[], None]
"""Puts one worked-out read into the memory stores (on the event loop, no awaiting)."""
Work = Callable[[FastAPI, str, Copy, float], Awaitable[Apply]]
"""``(app, caller key, copy, age in seconds)``: work the read out again."""


class Restorer:
    """Loads an account's saved reads back into memory, once each per process. A read
    the extension has sent since the start is never overwritten by a saved one."""

    def __init__(self, store: LeagueCopies, work: Work) -> None:
        self.store = store
        self._work = work
        self._current: set[tuple[int, str, Kind]] = set()
        """Already in memory (sent or restored since the start)."""
        self._locks: dict[int, asyncio.Lock] = {}
        self._forgotten: dict[int, int] = {}

    def fresh(self, account: int, league_id: str, kind: Kind) -> None:
        self._current.add((account, league_id, kind))

    def forget(self, account: int) -> int:
        self._forgotten[account] = self._forgotten.get(account, 0) + 1
        return self.store.delete_account(account)

    async def restore(self, app: FastAPI, account: int, league_id: str | None) -> None:
        async with self._locks.setdefault(account, asyncio.Lock()):
            generation = self._forgotten.get(account, 0)
            for copy in await asyncio.to_thread(self.store.load, account, league_id):
                key = (account, copy.league_id, copy.kind)
                if key in self._current:
                    continue
                age = max(0.0, time.time() - copy.read_at.timestamp())
                try:
                    apply = await self._work(app, f"account:{account}", copy, age)
                    if key not in self._current and self._forgotten.get(account, 0) == generation:
                        apply()
                        self._current.add(key)
                except Exception as exc:
                    # An older server's upload this code can't read, or a part of the
                    # server that is off: the page asks for a new read, as before.
                    log.warning(
                        "espn league copies: a %s read was not restored (%s)",
                        copy.kind,
                        type(exc).__name__,
                    )
                    if isinstance(exc, ValueError):
                        await asyncio.to_thread(self.store.drop, account, copy.league_id, copy.kind)


def _account_id(request: Request) -> int | None:
    account = getattr(getattr(request.state, "caller", None), "account", None)
    return None if account is None else account.id


async def keep_copy(
    request: Request, league_id: str, kind: Kind, payload: bytes, read_at: datetime
) -> None:
    """Save what the extension just sent. Call it straight after the memory stores are
    filled (no ``await`` between) and before ``forget_if_deleted``."""
    restorer: Restorer | None = getattr(request.app.state, "league_restorer", None)
    account = _account_id(request)
    if restorer is None or account is None:
        return
    restorer.fresh(account, league_id, kind)
    await asyncio.to_thread(restorer.store.save, account, league_id, kind, payload, read_at)


async def _restore(request: Request) -> None:
    restorer: Restorer | None = getattr(request.app.state, "league_restorer", None)
    account = _account_id(request)
    if restorer is not None and account is not None:
        await restorer.restore(request.app, account, request.path_params.get("league_id"))


Restored = Depends(_restore)
"""A route dependency for whatever reads an ESPN memory store."""
