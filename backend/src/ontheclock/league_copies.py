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
  :data:`MAX_ACCOUNT_BYTES` per account (an account's oldest reads go first) and
  :data:`MAX_TOTAL_BYTES` in all (``league_copies_total_mb``). When the total is full the
  account that uses the most gives up its oldest read, never the oldest of anyone's;
  every account keeps the league it saved last, up to a fair size.
* It is a cache: a damaged file is removed, and any failure to read or write it is
  logged without ids and leaves the server working from memory. Deleting is the
  exception: it raises, so an account is never deleted with its reads left behind.
"""

from __future__ import annotations

import asyncio
import contextlib
import heapq
import json
import logging
import sqlite3
import threading
import time
import zlib
from collections.abc import Awaitable, Callable, Collection, Iterator, Mapping
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from pathlib import Path
from typing import Any

from fastapi import Depends, FastAPI, HTTPException, Request

from ontheclock.keep_seconds import SEASON_OVER_SECONDS, UNDRAFTED_SECONDS, WEEK_SECONDS
from ontheclock.sealing import DataKey, SealError
from ontheclock.sqlite_erase import erase_deleted, erase_earlier, erase_log

log = logging.getLogger(__name__)

COPIES_FILE = "espn_leagues.sqlite3"
MAX_LEAGUES = 10
MAX_ACCOUNT_BYTES = 8_000_000
PROTECTED_LEAGUE_BYTES = 500_000
"""An account's newest league is kept when the total is full only up to this size (a real
league is about 40 KB); a larger one can give way like any other read."""
MAX_TOTAL_BYTES = 50_000_000
"""The volume is small, and the in-season captures on it can't be taken again: this cache
stays far under what they leave free (about 1,000 leagues)."""
DAY = 24 * 3600.0
BUSY_TIMEOUT_MS = 2000


class Kind(StrEnum):
    WAIVERS = "waivers"
    WAIVERS_PRE = "waivers_pre"
    """The same upload from a league that has not drafted (issue #997): kept for weeks."""
    HISTORY = "history"
    HISTORY_OVER = "history_over"
    """The same upload from a league whose season is over (issue #813): kept for months."""
    RIVALRIES = "rivalries"
    RIVALRIES_OVER = "rivalries_over"
    """The same upload from a league whose history is kept for months (issue #975)."""
    SCOUTING = "scouting"
    SCOUTING_PRE = "scouting_pre"
    PRACTICE = "practice"


KEEP_SECONDS: Mapping[Kind, float] = {
    Kind.WAIVERS: WEEK_SECONDS,
    Kind.WAIVERS_PRE: UNDRAFTED_SECONDS,
    Kind.HISTORY: WEEK_SECONDS,
    Kind.HISTORY_OVER: SEASON_OVER_SECONDS,
    Kind.RIVALRIES: WEEK_SECONDS,
    Kind.RIVALRIES_OVER: SEASON_OVER_SECONDS,
    Kind.SCOUTING: WEEK_SECONDS,
    Kind.SCOUTING_PRE: UNDRAFTED_SECONDS,
    Kind.PRACTICE: 14 * DAY,
}
"""The same as the memory stores keep them."""

_FAMILY: Mapping[Kind, frozenset[Kind]] = {
    Kind.WAIVERS: frozenset({Kind.WAIVERS, Kind.WAIVERS_PRE}),
    Kind.WAIVERS_PRE: frozenset({Kind.WAIVERS, Kind.WAIVERS_PRE}),
    Kind.SCOUTING: frozenset({Kind.SCOUTING, Kind.SCOUTING_PRE}),
    Kind.SCOUTING_PRE: frozenset({Kind.SCOUTING, Kind.SCOUTING_PRE}),
    Kind.HISTORY: frozenset({Kind.HISTORY, Kind.HISTORY_OVER}),
    Kind.HISTORY_OVER: frozenset({Kind.HISTORY, Kind.HISTORY_OVER}),
    Kind.RIVALRIES: frozenset({Kind.RIVALRIES, Kind.RIVALRIES_OVER}),
    Kind.RIVALRIES_OVER: frozenset({Kind.RIVALRIES, Kind.RIVALRIES_OVER}),
}
"""Kinds that are one upload, saved under whichever fits its season: the newest of them
replaces the others, and a route that reads one reads both."""


def family(kind: Kind) -> frozenset[Kind]:
    return _FAMILY.get(kind, frozenset({kind}))


_SCHEMA = """
CREATE TABLE IF NOT EXISTS copies (
    account INTEGER NOT NULL,
    league TEXT NOT NULL,
    kind TEXT NOT NULL,
    saved REAL NOT NULL,
    data BLOB NOT NULL,
    PRIMARY KEY (account, league, kind)
);
CREATE TABLE IF NOT EXISTS gone (
    account INTEGER NOT NULL,
    league TEXT NOT NULL,
    what TEXT NOT NULL,
    at REAL NOT NULL,
    PRIMARY KEY (account, league, what)
);
"""
WHAT: Mapping[Kind, str] = {
    Kind.WAIVERS: "waivers",
    Kind.WAIVERS_PRE: "waivers",
    Kind.SCOUTING: "scouting",
    Kind.SCOUTING_PRE: "scouting",
}
"""The reads whose running out is remembered (issue #997), so a page can say "expired"
instead of "never read". The marker holds no data: a league tag, when it ran out."""
GONE_SECONDS = 365 * DAY
"""How long that is remembered."""


class _NoRoomError(Exception):
    """A save does not fit and nothing of anyone else's may give way."""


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
        self,
        path: Path,
        *,
        key: DataKey | None,
        clock: Callable[[], float] = time.time,
        max_total_bytes: int | None = None,
    ) -> None:
        self.path = path
        self._max_total = max_total_bytes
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
        db.execute("DELETE FROM gone WHERE at <= ?", (now - GONE_SECONDS,))
        for kind, keep in KEEP_SECONDS.items():
            if kind in WHAT:
                db.execute(
                    "INSERT OR REPLACE INTO gone SELECT account, league, ?, saved + ? "
                    "FROM copies WHERE kind = ? AND saved <= ?",
                    (WHAT[kind], keep, kind, now - keep),
                )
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
                if kind in WHAT:
                    db.execute(
                        "DELETE FROM gone WHERE account = ? AND league = ? AND what = ?",
                        (account, league, WHAT[kind]),
                    )
                for other in family(kind) - {kind}:
                    db.execute(
                        "DELETE FROM copies WHERE account = ? AND league = ? AND kind = ?",
                        (account, league, other),
                    )
                db.execute(
                    "INSERT OR REPLACE INTO copies VALUES (?, ?, ?, ?, ?)",
                    (account, league, kind, read_at.timestamp(), data),
                )
                self._trim(db, account)
            # A replaced or dropped read leaves no older copy in the log.
            self._erase()
        except _NoRoomError:
            log.warning("espn league copies: not saved (the file is full)")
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
        db.execute(
            "DELETE FROM copies WHERE rowid IN (SELECT rowid FROM (SELECT rowid, "
            "SUM(LENGTH(data)) OVER (ORDER BY saved DESC, rowid DESC) AS total "
            "FROM copies WHERE account = ?) WHERE total > ?)",
            (account, MAX_ACCOUNT_BYTES),
        )
        self._trim_total(db, account)
        return db.total_changes - before

    def _trim_total(self, db: sqlite3.Connection, saver: int) -> None:
        """While the file holds more than the total: the account that uses the most gives
        up its oldest read. Every account keeps the league it saved last (all its kinds
        of page), so no one is emptied by others' saves. Raises :class:`_NoRoomError` when
        nothing else can go: the save is then undone, so a refresh that does not fit
        leaves the older copy of that league. One sum when it all fits, otherwise the
        rows are read once and everything to drop is chosen in one pass."""
        most = MAX_TOTAL_BYTES if self._max_total is None else self._max_total
        total = db.execute("SELECT COALESCE(SUM(LENGTH(data)), 0) FROM copies").fetchone()[0]
        if total <= most:
            return
        rows = db.execute("SELECT rowid, account, league, saved, LENGTH(data) FROM copies")
        used: dict[int, int] = {}
        latest: dict[int, tuple[float, int, str]] = {}
        by_account: dict[int, list[tuple[float, int, str, int]]] = {}
        for rowid, account, league, saved, size in rows:
            used[account] = used.get(account, 0) + size
            by_account.setdefault(account, []).append((saved, rowid, league, size))
            if account not in latest or (saved, rowid) > latest[account][:2]:
                latest[account] = (saved, rowid, league)
        spare = {}
        for account, items in by_account.items():
            newest = latest[account][2]
            league_size = sum(r[3] for r in items if r[2] == newest)
            small = league_size <= PROTECTED_LEAGUE_BYTES
            spare[account] = sorted(r for r in items if r[2] != newest or not small)
        heap = [(-used[a], a) for a in used if spare[a]]
        heapq.heapify(heap)
        drop: list[int] = []
        while total > most:
            if not heap:
                raise _NoRoomError
            _, account = heapq.heappop(heap)
            _, rowid, _, size = spare[account].pop(0)
            drop.append(rowid)
            used[account] -= size
            total -= size
            if spare[account]:
                heapq.heappush(heap, (-used[account], account))
        db.executemany("DELETE FROM copies WHERE rowid = ?", [(r,) for r in drop])

    def tag(self, league_id: str) -> str | None:
        """How the file names a league (``None``: no key, so nothing can be read)."""
        return None if self._key is None else self._key.tag(league_id)

    def rows(self, account: int) -> set[tuple[str, Kind]] | None:
        """Which reads the file holds for the account, as ``(league tag, kind)``, without
        opening any. ``None``: the file couldn't be asked. Never raises."""
        if self._key is None:
            return set()
        self.purge()
        try:
            with self._lock:
                found = self._db.execute(
                    "SELECT league, kind FROM copies WHERE account = ?", (account,)
                ).fetchall()
        except sqlite3.Error as exc:
            log.warning("espn league copies: not read (%s)", type(exc).__name__)
            return None
        return {(league, Kind(kind)) for league, kind in found if kind in KEEP_SECONDS}

    def load(self, account: int, wanted: set[tuple[str, Kind]]) -> list[Copy]:
        """These of the account's reads (:meth:`rows`), oldest first. A row that can't be
        opened (another key, damage) is left out. Never raises."""
        if self._key is None or not wanted:
            return []
        try:
            with self._lock:
                rows = [
                    (league, kind, data, saved)
                    for league, kind in wanted
                    for data, saved in self._db.execute(
                        "SELECT data, saved FROM copies "
                        "WHERE account = ? AND league = ? AND kind = ?",
                        (account, league, kind),
                    )
                ]
        except sqlite3.Error as exc:
            log.warning("espn league copies: not read (%s)", type(exc).__name__)
            return []
        out, unreadable = [], 0
        for league, kind, data, _ in sorted(rows, key=lambda row: row[3]):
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

    def used_bytes(self) -> int:
        """What the file's reads hold now, in all."""
        with self._lock:
            return int(
                self._db.execute("SELECT COALESCE(SUM(LENGTH(data)), 0) FROM copies").fetchone()[0]
            )

    @property
    def max_total_bytes(self) -> int:
        return MAX_TOTAL_BYTES if self._max_total is None else self._max_total

    def count(self, account: int) -> int:
        self.purge()
        with self._lock:
            return int(
                self._db.execute(
                    "SELECT COUNT(*) FROM copies WHERE account = ?", (account,)
                ).fetchone()[0]
            )

    def ran_out(self, account: int, league_id: str, what: str) -> bool:
        """Whether a ``what`` read ("waivers", "scouting") of this league was kept and has
        run out since, with no newer one. Never raises."""
        if self._key is None:
            return False
        self.purge()
        tag = self._key.tag(league_id)
        try:
            with self._lock:
                found = self._db.execute(
                    "SELECT 1 FROM gone WHERE account = ? AND what = ? "
                    "AND league = ? "
                    "AND NOT EXISTS (SELECT 1 FROM copies c WHERE c.account = gone.account "
                    "AND c.league = gone.league AND c.kind IN (?, ?)) LIMIT 1",
                    (account, what, tag, what, f"{what}_pre"),
                ).fetchone()
        except sqlite3.Error as exc:
            log.warning("espn league copies: not read (%s)", type(exc).__name__)
            return False
        return found is not None

    def delete_account(self, account: int) -> int:
        with self._writing() as db:
            db.execute("DELETE FROM gone WHERE account = ?", (account,))
            gone = db.execute("DELETE FROM copies WHERE account = ?", (account,)).rowcount
        self._erase()
        return gone


@contextlib.contextmanager
def opened_copies(
    path: Path | None, key: DataKey | None, *, max_total_bytes: int | None = None
) -> Iterator[LeagueCopies | None]:
    """The store for the server's life. ``None``: nothing is kept on disk. A damaged
    file is removed (everything in it comes back from ESPN) and replaced next start."""
    store = None
    if path is not None and (key is not None or path.exists()):
        try:
            store = LeagueCopies(path, key=key, max_total_bytes=max_total_bytes)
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
        self._pending: dict[int, set[tuple[str, Kind]]] = {}
        """Per account, the file's reads still to restore (by league tag). Listed on the
        account's first ask; anything saved later is in memory already."""
        self._locks: dict[int, asyncio.Lock] = {}
        self._forgotten: dict[int, int] = {}

    def fresh(self, account: int, league_id: str, kind: Kind) -> None:
        tag = self.store.tag(league_id)
        for one in family(kind):
            self._current.add((account, league_id, one))
            if tag is not None:
                self._pending.get(account, set()).discard((tag, one))

    async def ran_out(self, account: int, league_id: str, what: str) -> bool:
        return await asyncio.to_thread(self.store.ran_out, account, league_id, what)

    def forget(self, account: int) -> int:
        self._forgotten[account] = self._forgotten.get(account, 0) + 1
        self._pending.pop(account, None)
        return self.store.delete_account(account)

    async def restore(
        self,
        app: FastAPI,
        account: int,
        league_id: str | None,
        kinds: Collection[Kind],
        *,
        exact: bool = False,
    ) -> None:
        """Restore what a route reads: these ``kinds``, of one league or of all. Kinds that
        stand for the same upload are restored together unless ``exact``."""
        async with self._locks.setdefault(account, asyncio.Lock()):
            generation = self._forgotten.get(account, 0)
            pending = self._pending.get(account)
            if pending is None:
                pending = await asyncio.to_thread(self.store.rows, account)
                if pending is None or self._forgotten.get(account, 0) != generation:
                    return
                self._pending[account] = pending
            tag = None if league_id is None else self.store.tag(league_id)
            wide = set(kinds) if exact else {one for kind in kinds for one in family(kind)}
            wanted = {row for row in pending if row[1] in wide and tag in (None, row[0])}
            if not wanted:
                return
            copies = await asyncio.to_thread(self.store.load, account, wanted)
            pending -= wanted
            for copy in copies:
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
                    log.warning(
                        "espn league copies: a %s read was not restored (%s)",
                        copy.kind,
                        type(exc).__name__,
                    )
                    if _unusable(exc):
                        # An upload this code can't use: the page asks for a new one.
                        await asyncio.to_thread(self.store.drop, account, copy.league_id, copy.kind)
                    else:
                        # A part of the server that is off: try again on the next ask.
                        tag_again = self.store.tag(copy.league_id)
                        if tag_again is not None:
                            pending.add((tag_again, copy.kind))


def _unusable(exc: Exception) -> bool:
    """Whether trying the same upload again would fail the same way."""
    if isinstance(exc, HTTPException):
        return exc.status_code in (409, 422)
    return isinstance(exc, ValueError)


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


async def read_ran_out(request: Request, league_id: str, what: str) -> bool:
    """Whether a read the server kept of this league ("waivers" or "scouting") has run
    out (issue #997): the page then says "expired" and not "never read"."""
    restorer: Restorer | None = getattr(request.app.state, "league_restorer", None)
    account = _account_id(request)
    if restorer is None or account is None:
        return False
    return await restorer.ran_out(account, league_id, what)


async def restore_kinds(
    request: Request, league_id: str | None, *kinds: Kind, exact: bool = False
) -> None:
    """Restore these kinds now, from a route that found it needs them (see
    :func:`restored` for one that always does)."""
    restorer: Restorer | None = getattr(request.app.state, "league_restorer", None)
    account = _account_id(request)
    if restorer is not None and account is not None:
        await restorer.restore(request.app, account, league_id, kinds, exact=exact)


def restored(*kinds: Kind) -> Any:
    """A route dependency for a route that reads these kinds from the memory stores."""

    async def restore(request: Request) -> None:
        restorer: Restorer | None = getattr(request.app.state, "league_restorer", None)
        account = _account_id(request)
        if restorer is not None and account is not None:
            league = request.path_params.get("league_id")
            await restorer.restore(request.app, account, league, kinds)

    return Depends(restore)
