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
from collections.abc import AsyncIterator, Awaitable, Callable, Collection, Iterator, Mapping
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from pathlib import Path
from typing import Any, cast

from fastapi import Depends, FastAPI, HTTPException, Request

from ontheclock.api.turns import TooManyWaiting
from ontheclock.damaged import DataHealth
from ontheclock.keep_seconds import (
    LAST_SEASON_SECONDS,
    SEASON_OVER_SECONDS,
    UNDRAFTED_SECONDS,
    WEEK_SECONDS,
)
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
    SCORES = "scores"
    """ESPN's matchup scores of the last history read and what it changed (#2270)."""
    RULES = "rules"
    """An ESPN league's scoring rules and season alone, kept as long as a finished
    season's history (issue #2496)."""
    LAST_SEASON = "last_season"
    """What practice and Scouting need of a finished ESPN league, made by the server from
    its other reads (issue #3044, :mod:`ontheclock.practice.last_season`). Read from the
    file when it is needed, never put in the memory stores."""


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
    Kind.SCORES: SEASON_OVER_SECONDS,
    Kind.RULES: SEASON_OVER_SECONDS,
    Kind.LAST_SEASON: LAST_SEASON_SECONDS,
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


def _dropped(season: int) -> str:
    return f"last_season_{season}"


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
    ) -> bool:
        """Keep the latest ``payload``. Never raises: it is a cache. Whether it is on the
        file now (not when there is no key, the read is too big, or the file is full)."""
        if self._key is None:
            return False
        try:
            league = self._key.tag(league_id)
            head = json.dumps({"league": league_id, "readAt": read_at.isoformat()})
            data = self._key.seal_bytes(
                zlib.compress(head.encode() + b"\n" + payload, 6),
                self._context(account, league, kind),
            )
            if len(data) > MAX_ACCOUNT_BYTES:
                return False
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
            return False
        except (sqlite3.Error, OSError) as exc:
            log.warning("espn league copies: not saved (%s)", type(exc).__name__)
            return False
        return True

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
            "SUM(LENGTH(data)) OVER (ORDER BY kind = ? DESC, saved DESC, rowid DESC) AS total "
            "FROM copies WHERE account = ?) WHERE total > ?)",
            (Kind.LAST_SEASON, account, MAX_ACCOUNT_BYTES),
        )
        self._trim_total(db, account)
        return db.total_changes - before

    def _trim_total(self, db: sqlite3.Connection, saver: int) -> None:
        """While the file holds more than the total: the account that uses the most gives
        up its oldest read (a last season's copy only after its others). Every account keeps
        the league it saved last (all its kinds of page), so no one is emptied by others' saves.
        Raises :class:`_NoRoomError` when nothing else can go: the save is then undone, so a
        refresh that does not fit
        leaves the older copy of that league. One sum when it all fits, otherwise the
        rows are read once and everything to drop is chosen in one pass."""
        most = MAX_TOTAL_BYTES if self._max_total is None else self._max_total
        total = db.execute("SELECT COALESCE(SUM(LENGTH(data)), 0) FROM copies").fetchone()[0]
        if total <= most:
            return
        rows = db.execute(
            "SELECT rowid, account, league, saved, LENGTH(data), kind = ? FROM copies",
            (Kind.LAST_SEASON,),
        )
        used: dict[int, int] = {}
        latest: dict[int, tuple[float, int, str]] = {}
        by_account: dict[int, list[tuple[int, float, int, str, int]]] = {}
        for rowid, account, league, saved, size, last in rows:
            used[account] = used.get(account, 0) + size
            by_account.setdefault(account, []).append((last, saved, rowid, league, size))
            if account not in latest or (saved, rowid) > latest[account][:2]:
                latest[account] = (saved, rowid, league)
        spare = {}
        for account, items in by_account.items():
            newest = latest[account][2]
            league_size = sum(r[4] for r in items if r[3] == newest)
            small = league_size <= PROTECTED_LEAGUE_BYTES
            spare[account] = sorted(r for r in items if r[3] != newest or not small)
        heap = [(-used[a], a) for a in used if spare[a]]
        heapq.heapify(heap)
        drop: list[int] = []
        while total > most:
            if not heap:
                raise _NoRoomError
            _, account = heapq.heappop(heap)
            _, _, rowid, _, size = spare[account].pop(0)
            drop.append(rowid)
            used[account] -= size
            total -= size
            if spare[account]:
                heapq.heappush(heap, (-used[account], account))
        db.executemany("DELETE FROM copies WHERE rowid = ?", [(r,) for r in drop])

    def tag(self, league_id: str) -> str | None:
        """How the file names a league (``None``: no key, so nothing can be read)."""
        return None if self._key is None else self._key.tag(league_id)

    def rows(self, account: int, *, purge: bool = True) -> set[tuple[str, Kind]] | None:
        """Which reads the file holds for the account, as ``(league tag, kind)``, without
        opening any. ``None``: the file couldn't be asked. Never raises. ``purge=False``
        skips the clean-up write (the caller has set aside what is past its time)."""
        if self._key is None:
            return set()
        if purge:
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

    def stamps(self, account: int) -> dict[tuple[str, Kind], float] | None:
        """When each of the account's reads on the file was read, without opening any.
        ``None``: the file couldn't be asked. Never raises."""
        if self._key is None:
            return {}
        try:
            with self._lock:
                found = self._db.execute(
                    "SELECT league, kind, saved FROM copies WHERE account = ?", (account,)
                ).fetchall()
        except sqlite3.Error as exc:
            log.warning("espn league copies: not read (%s)", type(exc).__name__)
            return None
        return {
            (league, Kind(kind)): saved for league, kind, saved in found if kind in KEEP_SECONDS
        }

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

    def accounts(self) -> list[int]:
        """The accounts the file holds reads for."""
        with self._lock:
            found = self._db.execute("SELECT DISTINCT account FROM copies ORDER BY account")
            return [int(account) for (account,) in found]

    def drop_last_season(self, account: int, league: str, season: int) -> bool:
        """Delete a league's last-season copy because the person asked, and remember it, so
        that it isn't made again from the league's other reads. ``league``: its tag.
        Whether there was one. Raises like :meth:`delete_account`."""
        with self._writing() as db:
            found = db.execute(
                "DELETE FROM copies WHERE account = ? AND league = ? AND kind = ?",
                (account, league, Kind.LAST_SEASON),
            ).rowcount
            db.execute(
                "INSERT OR REPLACE INTO gone VALUES (?, ?, ?, ?)",
                (account, league, _dropped(season), self._clock()),
            )
        self._erase()
        return found > 0

    def dropped_last_season(self, account: int, league: str, season: int) -> bool:
        """Whether the person deleted the copy of this league and season."""
        with self._lock:
            return (
                self._db.execute(
                    "SELECT 1 FROM gone WHERE account = ? AND league = ? AND what = ?",
                    (account, league, _dropped(season)),
                ).fetchone()
                is not None
            )

    def forget_last_seasons(self, account: int) -> int:
        """Delete all of an account's last-season copies (the account is going)."""
        with self._writing() as db:
            gone = db.execute(
                "DELETE FROM copies WHERE account = ? AND kind = ?", (account, Kind.LAST_SEASON)
            ).rowcount
        self._erase()
        return gone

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
        """The account's kept reads (its last-season copies are counted apart)."""
        self.purge()
        with self._lock:
            return int(
                self._db.execute(
                    "SELECT COUNT(*) FROM copies WHERE account = ? AND kind != ?",
                    (account, Kind.LAST_SEASON),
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
    path: Path | None,
    key: DataKey | None,
    *,
    max_total_bytes: int | None = None,
    health: DataHealth | None = None,
) -> Iterator[LeagueCopies | None]:
    """The store for the server's life. ``None``: nothing is kept on disk. A damaged
    file is removed (everything in it comes back from ESPN) and a new one is opened at
    once; ``health`` is told if that fails too."""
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
                store = LeagueCopies(path, key=key, max_total_bytes=max_total_bytes)
            except (sqlite3.Error, OSError) as again:
                log.warning("espn league copies: unavailable (%s)", type(again).__name__)
                if health is not None:
                    health.off.add("espn league copies")
    try:
        yield store
    finally:
        if store is not None:
            store.close()


Apply = Callable[[], None]
"""Puts one worked-out read into the memory stores (on the event loop, no awaiting)."""
Work = Callable[[FastAPI, str, Copy, float], Awaitable[Apply]]
"""``(app, caller key, copy, age in seconds)``: work the read out again."""


RECENT_SECONDS = 600.0
"""A league used (sent, or a page read it) in this long is never let go of."""
MAX_REMEMBERED = 5000
"""Reads let go of that are remembered to be counted when they come back."""
PROTECTED_PER_ACCOUNT = 2
"""Of the leagues an account used in that time, only its two latest are held back."""
MEMORY_PER_PAYLOAD_BYTE = 10
"""What a league takes in memory for each byte its reads were sent with. Measured: about 6.5
for a real 12-team league and 7 to 11 for the largest a read may be (a league that has come
and gone leaves the process some of its pages); docs/CAPACITY.md."""
BACKGROUND_GRACE_SECONDS = 30.0
"""A league only the server itself read (a phone alert, the daily look over everyone's
leagues) is kept this long, so the read that asked for it finds it."""
ASK_MAX_SECONDS = 60.0
"""The longest an ask keeps leagues busy, so a stuck read can never pin memory for good."""

RESERVE_WAIT_SECONDS = 20.0
"""How long an ask waits for room for the leagues it brings back, before the answer is 503."""
MAX_ASKS_WAITING = 20
"""Of one account's asks, at most this many wait behind the one being restored; the next is
answered 429 at once. A page asks for a few things of one league, so two devices fit."""


class LeaguesBusyError(Exception):
    """No room for another league within the wait."""


@dataclass
class _Room:
    """What a batch of reads has reserved and not yet brought back."""

    left: int = 0


def age_of(copy: Copy) -> float:
    """How long ago ESPN was read for this copy."""
    return max(0.0, time.time() - copy.read_at.timestamp())


@dataclass
class _Look:
    """A list that looks at each league once: what it says about the league is the few
    fields the list shows (``None``: not one it lists). ``name`` keeps one list's fields
    apart from another's of the same read; with no name nothing is remembered."""

    visit: Callable[[str], object]
    found: list[object]
    name: str | None = ""


@dataclass(frozen=True)
class _Listed:
    """What a list saw in one saved read, good while that same read is on the file."""

    saved: float
    facts: object


@dataclass
class _Hold:
    """An ask reading leagues (see :meth:`Restorer.reading`). ``began``: when its restore
    was done. It holds nothing while it waits for its account's turn (asks waiting behind
    others would keep the room those need), and from its turn on it holds for as long as
    the restore takes."""

    began: float = float("-inf")


Release = Callable[[str, str, frozenset[Kind]], None]
"""``(caller key, league id, kinds)``: take what these kinds of read put in the memory
stores out of them, all at once."""


class Restorer:
    """Loads an account's saved reads back into memory, once each per process. A read
    the extension has sent since the start is never overwritten by a saved one.

    With ``limit`` / ``memory_bytes`` (issue #1122) and ``release``, the leagues in memory
    are held to a count and a size: past either, the league used longest ago leaves every
    store at once, and comes back through :meth:`restore` the next time a page or alert
    asks. Only a league whose reads are all on the file is let go of; a restart loses what
    such a league loses."""

    def __init__(
        self,
        store: LeagueCopies,
        work: Work,
        *,
        release: Release | None = None,
        limit: int = 0,
        memory_bytes: int = 0,
        clock: Callable[[], float] = time.monotonic,
        wall: Callable[[], float] = time.time,
    ) -> None:
        self.store = store
        self._work = work
        self._release = release
        self._limit = limit
        self._memory_bytes = memory_bytes
        self._clock = clock
        self._wall = wall
        self._current: set[tuple[int, str, Kind]] = set()
        """Already in memory (sent or restored since the start)."""
        self._pending: dict[int, set[tuple[str, Kind]]] = {}
        """Per account, the file's reads still to restore (by league tag). Listed on the
        account's first ask; anything saved later is in memory already."""
        self._locks: dict[int, asyncio.Lock] = {}
        self._queued: dict[int, int] = {}
        """Per account, the asks waiting for its lock."""
        self._listed: dict[int, dict[tuple[str, Kind, str], _Listed]] = {}
        """Per account, what the lists saw in reads that are only on the file."""
        self._forgotten: dict[int, int] = {}
        self._weight: dict[tuple[int, str, Kind], int] = {}
        """Bytes each read in memory was sent with."""
        self._read_at: dict[tuple[int, str, Kind], float] = {}
        """When ESPN was read for each read in memory (wall clock)."""
        self._used: dict[tuple[int, str], float] = {}
        """When each league in memory was last used (a send or a page), on ``clock``."""
        self._inflight = 0
        """The weight of the reads being unpacked now: not yet in memory, about to be."""
        self._wanted = 0
        """The weight of the reads waiting for room (their room is made by letting go)."""
        self._waiting: list[asyncio.Future[None]] = []
        self._restoring: set[tuple[int, str]] = set()
        """Leagues being brought back right now: never let go of."""
        self._asks: dict[tuple[int, str | None], list[_Hold]] = {}
        """Asks that are bringing back and reading leagues right now (:meth:`reading`),
        by account and league (``None``: all the account's): those leagues are busy, for at
        most ``ASK_MAX_SECONDS`` after the ask's restore is done."""
        self._stamp: dict[tuple[int, str], int] = {}
        """The order leagues were put in the stores (the stores keep an account's latest
        ten)."""
        self._counter = 0
        self._safe: set[tuple[int, str, Kind]] = set()
        """Reads in memory that the file holds as they are."""
        self._nocopy: set[tuple[int, str]] = set()
        """Leagues found to have no copy on the file, until they are sent again."""
        self._sent: dict[tuple[int, str, Kind], int] = {}
        self._saving: dict[tuple[int, str], int] = {}
        self._trim_lock = asyncio.Lock()
        self.restored_count = 0
        """Reads brought back from the file because they had left memory (not the first
        load after a start)."""
        self.let_go_count = 0
        self._left: dict[tuple[int, str, Kind], None] = {}
        """Reads let go of and not yet back (the latest few thousand), to count the ones that
        come back."""

    @property
    def limit(self) -> int:
        return self._limit

    @property
    def memory_bytes(self) -> int:
        return self._memory_bytes

    def estimated_bytes(self, only: tuple[int, str] | None = None) -> int:
        """What the leagues in memory take, worked out from the size of what was sent
        (all of them, or just ``only``)."""
        total = 0
        for key, size in self._weight.items():
            if key in self._current and only in (None, key[:2]):
                total += size
        return MEMORY_PER_PAYLOAD_BYTE * total

    def _needed(self) -> int:
        return self.estimated_bytes() + self._inflight + self._wanted

    def _over_budget(self) -> bool:
        return self._memory_bytes > 0 and self._needed() > self._memory_bytes

    def _over(self, hard: bool = False) -> bool:
        """Over the limits: the count and the size, or (``hard``) the size alone, which is
        the one that holds whatever else is in use."""
        if not hard and self._limit > 0 and self.in_memory() > self._limit:
            return True
        return self._over_budget()

    def in_memory(self) -> int:
        """How many leagues are in memory now."""
        return len({(account, league) for account, league, _ in self._current})

    def _use(self, account: int, league_id: str, *, background: bool = False) -> None:
        now = self._clock()
        used = now - RECENT_SECONDS + BACKGROUND_GRACE_SECONDS if background else now
        key = (account, league_id)
        self._used[key] = max(self._used.get(key, float("-inf")), used)

    def _put(self, account: int, league_id: str) -> None:
        """A league was put in the stores. An account's eleventh drops its oldest from them
        (and from the file), so that one stops counting here too."""
        league = (account, league_id)
        self._counter += 1
        self._stamp[league] = self._counter
        mine = {lg for who, lg, _ in self._current if who == account}
        while len(mine) > MAX_LEAGUES:
            oldest = min(mine, key=lambda lg: self._stamp.get((account, lg), 0))
            if oldest == league_id:
                break
            if self._release is not None:
                kinds = frozenset(k[2] for k in self._kinds(account, oldest))
                self._release(f"account:{account}", oldest, kinds)
            self._untrack(account, oldest)
            mine.discard(oldest)

    def _untrack(self, account: int, league_id: str, kinds: Collection[Kind] | None = None) -> None:
        """Stop counting a league (or some of its reads). It is gone from the stores
        already, or about to be."""
        for key in [
            k
            for k in self._current
            if k[:2] == (account, league_id) and (kinds is None or k[2] in kinds)
        ]:
            self._current.discard(key)
            self._safe.discard(key)
            self._weight.pop(key, None)
            self._read_at.pop(key, None)
            self._left.pop(key, None)
            if key[:2] not in self._saving:
                self._sent.pop(key, None)
        if not any(k[:2] == (account, league_id) for k in self._current):
            league = (account, league_id)
            for table in (self._used, self._stamp):
                table.pop(league, None)
            self._nocopy.discard(league)

    def fresh(self, account: int, league_id: str, kind: Kind) -> None:
        tag = self.store.tag(league_id)
        for one in family(kind):
            if one != kind:
                # One upload kept as either kind: the other kind is no longer in memory.
                self._untrack(account, league_id, {one})
            if tag is not None:
                self._pending.get(account, set()).discard((tag, one))
        self._use(account, league_id)
        self._nocopy.discard((account, league_id))
        key = (account, league_id, kind)
        self._current.add(key)
        self._safe.discard(key)
        self._sent[key] = self._sent.get(key, 0) + 1
        self._left.pop(key, None)
        self._put(account, league_id)

    async def ran_out(self, account: int, league_id: str, what: str) -> bool:
        return await asyncio.to_thread(self.store.ran_out, account, league_id, what)

    def forget(self, account: int) -> int:
        self._forgotten[account] = self._forgotten.get(account, 0) + 1
        self._pending.pop(account, None)
        self._listed.pop(account, None)
        for table in (self._current, self._safe, self._nocopy):
            for key in [k for k in table if k[0] == account]:
                table.discard(key)
        for key in [k for k in self._left if k[0] == account]:
            del self._left[key]
        for key in [k for k in self._sent if k[0] == account]:
            del self._sent[key]
        for key in [k for k in self._weight if k[0] == account]:
            del self._weight[key]
        for key in [k for k in self._read_at if k[0] == account]:
            del self._read_at[key]
        for league in [k for k in self._used if k[0] == account]:
            del self._used[league]
        for league in [k for k in self._stamp if k[0] == account]:
            del self._stamp[league]
        return self.store.delete_account(account)

    async def saved(
        self, account: int, league_id: str, kind: Kind, payload: bytes, at: datetime
    ) -> None:
        """Save a read just sent (after :meth:`fresh`). While it is being written the
        league is not let go of; if a newer send came meanwhile, this one doesn't make the
        league safe."""
        league = (account, league_id)
        self._read_at[(account, league_id, kind)] = at.timestamp()
        self._weight[(account, league_id, kind)] = len(payload)
        version = self._sent.get((account, league_id, kind), 0)
        self._saving[league] = self._saving.get(league, 0) + 1
        try:
            done = await asyncio.to_thread(self.store.save, account, league_id, kind, payload, at)
        finally:
            self._saving[league] -= 1
            if not self._saving[league]:
                del self._saving[league]
        if done and self._sent.get((account, league_id, kind), 0) == version:
            self._safe.add((account, league_id, kind))
        await self.trim()

    @contextlib.asynccontextmanager
    async def reading(
        self,
        app: FastAPI,
        account: int,
        league_id: str | None,
        kinds: Collection[Kind],
        *,
        exact: bool = False,
        background: bool = False,
    ) -> AsyncIterator[None]:
        """Restore (see :meth:`restore`) and keep what the ask reads busy until the block
        ends: a league it asked for (or all the account's) is never let go of meanwhile, so
        what it brought back or listed is there to read. Read inside the block."""
        ask = (account, league_id)
        hold = _Hold()
        self._asks.setdefault(ask, []).append(hold)
        try:
            await self.restore(
                app, account, league_id, kinds, exact=exact, background=background, hold=hold
            )
            hold.began = self._clock()
            yield
        finally:
            holds = self._asks.get(ask, [])
            if hold in holds:
                holds.remove(hold)
            if not holds:
                self._asks.pop(ask, None)
            self._wake()

    async def restore(
        self,
        app: FastAPI,
        account: int,
        league_id: str | None,
        kinds: Collection[Kind],
        *,
        exact: bool = False,
        background: bool = False,
        each: _Look | None = None,
        hold: _Hold | None = None,
    ) -> None:
        """Restore what a route reads: these ``kinds``, of one league or of all. Kinds that
        stand for the same upload are restored together unless ``exact``. ``background``:
        the server's own read (a phone alert, the daily look), which doesn't count as use
        by a person and so is the first to be let go of. To read what it brings back, use
        :meth:`reading`. ``each``: look at each league as it comes back and let it go again at
        once, for a list that needs a few fields (those are remembered, so the next list doesn't
        unpack it again). Raises 429 when the account already has ``MAX_ASKS_WAITING`` asks waiting
        (not for the server's own reads), and 503 when there is no room within
        ``RESERVE_WAIT_SECONDS`` (a server's own read too: its reader counts that as a read that
        failed, not as a league that was never sent)."""
        async with self._turn(account, background=background):
            if hold is not None:
                hold.began = float("inf")
            busy = await self._restore_locked(
                app, account, league_id, kinds, exact, background, each
            )
        await self.trim()
        if busy:
            raise HTTPException(
                503,
                "Too many leagues are being opened at once. Try again in a moment.",
                headers={"Retry-After": "5"},
            )

    @contextlib.asynccontextmanager
    async def _turn(self, account: int, *, background: bool) -> AsyncIterator[None]:
        """The account's turn: one restore at a time, and only so many waiting for it."""
        lock = self._locks.setdefault(account, asyncio.Lock())
        waits = lock.locked() and not background
        if waits:
            if self._queued.get(account, 0) >= MAX_ASKS_WAITING:
                raise TooManyWaiting
            self._queued[account] = self._queued.get(account, 0) + 1
        try:
            await lock.acquire()
        finally:
            if waits:
                self._queued[account] -= 1
                if not self._queued[account]:
                    del self._queued[account]
        try:
            yield
        finally:
            lock.release()

    async def _restore_locked(
        self,
        app: FastAPI,
        account: int,
        league_id: str | None,
        kinds: Collection[Kind],
        exact: bool,
        background: bool,
        each: _Look | None,
    ) -> bool:
        """The body of :meth:`restore`, with the account's lock held. Whether it gave up
        for want of room (what is left stays on the file for the next ask)."""
        generation = self._forgotten.get(account, 0)
        if league_id is not None:
            self._use(account, league_id, background=background)
        pending = self._pending.get(account)
        if pending is None:
            pending = await asyncio.to_thread(self.store.rows, account)
            if pending is None or self._forgotten.get(account, 0) != generation:
                return False
            self._pending[account] = pending
        tag = None if league_id is None else self.store.tag(league_id)
        wide = set(kinds) if exact else {one for kind in kinds for one in family(kind)}
        wanted = {row for row in pending if row[1] in wide and tag in (None, row[0])}
        if each is not None and wanted:
            wanted -= await self._remembered(account, wanted, each)
        if not wanted:
            return False
        pending -= wanted
        # One copy at a time when each is looked at and let go of (a list of leagues).
        todo = set(wanted)
        batches = [wanted] if each is None else [{row} for row in sorted(wanted)]
        copies: list[Copy] = []
        try:
            for batch in batches:
                copies = await asyncio.to_thread(self.store.load, account, batch)
                todo -= batch
                await self._bring_batch(
                    app, account, copies, generation, background or league_id is None, each, pending
                )
        except LeaguesBusyError:
            self._put_back(account, generation, pending, todo, copies)
            return True
        except BaseException:
            # Cut off (an alert's time limit, a shutdown): what was not brought back is
            # still on the file, so it stays there for the next ask.
            self._put_back(account, generation, pending, todo, copies)
            raise
        return False

    async def _remembered(
        self, account: int, wanted: set[tuple[str, Kind]], look: _Look
    ) -> set[tuple[str, Kind]]:
        """Of ``wanted``, the reads a list has seen before and that are still the same on
        the file: their fields go to ``look`` without unpacking them."""
        listed = self._listed.get(account)
        if not listed or look.name is None:
            return set()
        stamps = await asyncio.to_thread(self.store.stamps, account)
        if stamps is None:
            return set()
        for key in [k for k in listed if k[:2] not in stamps]:
            del listed[key]  # left the file (an eleventh league pushes the oldest out)
        now, seen = self._wall(), set()
        for row in wanted:
            key = (*row, look.name)
            one = listed.get(key)
            if one is None:
                continue
            if stamps.get(row) != one.saved:
                del listed[key]  # replaced
                continue
            seen.add(row)
            # One past its time is not listed, and is not worth unpacking to say so.
            if one.facts is not None and now - one.saved < KEEP_SECONDS[row[1]]:
                look.found.append(one.facts)
        return seen

    def _look_at(self, account: int, copy: Copy, look: _Look) -> None:
        facts = look.visit(copy.league_id)
        if facts is not None:
            look.found.append(facts)
        tag = self.store.tag(copy.league_id)
        if tag is not None and look.name is not None:
            seen = self._listed.setdefault(account, {})
            seen[(tag, copy.kind, look.name)] = _Listed(copy.read_at.timestamp(), facts)

    def _put_back(
        self,
        account: int,
        generation: int,
        pending: set[tuple[str, Kind]],
        todo: set[tuple[str, Kind]],
        copies: list[Copy],
    ) -> None:
        """Rows of reads that were not brought back go back to those still to come, unless
        the account was forgotten meanwhile."""
        if self._forgotten.get(account, 0) != generation:
            return
        pending.update(todo)
        for copy in copies:
            again = self.store.tag(copy.league_id)
            key = (account, copy.league_id, copy.kind)
            if again is not None and key not in self._current:
                pending.add((again, copy.kind))

    async def _bring_batch(
        self,
        app: FastAPI,
        account: int,
        copies: list[Copy],
        generation: int,
        quiet: bool,
        each: _Look | None,
        pending: set[tuple[str, Kind]],
    ) -> None:
        """Bring back the copies of one batch: room for all of them at once first, so that
        an ask that needs several never waits for room with some of them in hand."""
        leagues = {(account, copy.league_id) for copy in copies}
        self._restoring |= leagues
        room = _Room()
        try:
            for copy in copies:
                if not any(
                    (account, copy.league_id, one) in self._current for one in family(copy.kind)
                ):
                    room.left += len(copy.payload) * MEMORY_PER_PAYLOAD_BYTE
            await self._make_room(room)
            for copy in copies:
                await self._bring_back(app, account, copy, generation, quiet, each, pending, room)
        finally:
            self._inflight -= room.left
            self._restoring -= leagues
            self._wake()

    async def _bring_back(
        self,
        app: FastAPI,
        account: int,
        copy: Copy,
        generation: int,
        quiet: bool,
        each: _Look | None,
        pending: set[tuple[str, Kind]],
        room: _Room,
    ) -> None:
        key = (account, copy.league_id, copy.kind)
        if any((account, copy.league_id, one) in self._current for one in family(copy.kind)):
            return
        weight = len(copy.payload) * MEMORY_PER_PAYLOAD_BYTE
        try:
            apply = await self._work(app, f"account:{account}", copy, age_of(copy))
            if self._forgotten.get(account, 0) == generation and not any(
                (account, copy.league_id, one) in self._current for one in family(copy.kind)
            ):
                apply()
                if each is not None:
                    self._look_at(account, copy, each)
                    self._release_one(account, copy, pending)
                    return
                self._current.add(key)
                self._weight[key] = len(copy.payload)
                self._read_at[key] = copy.read_at.timestamp()
                self._safe.add(key)
                self._use(account, copy.league_id, background=quiet)
                self._put(account, copy.league_id)
                if key in self._left:
                    self._left.pop(key, None)
                    self.restored_count += 1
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
        finally:
            # Counted by what is in memory from here (or not at all).
            self._inflight -= weight
            room.left -= weight

    def _release_one(self, account: int, copy: Copy, pending: set[tuple[str, Kind]]) -> None:
        """A read that was only looked at: out of the stores again, still on the file."""
        if self._release is not None:
            self._release(f"account:{account}", copy.league_id, frozenset({copy.kind}))
        again = self.store.tag(copy.league_id)
        if again is not None:
            pending.add((again, copy.kind))

    def _fits(self, weight: int) -> bool:
        if not self._memory_bytes:
            return True
        if self._needed() - self._wanted + weight <= self._memory_bytes:
            return True
        # One read bigger than the whole size goes in when nothing else is there.
        return self._inflight == 0 and self.estimated_bytes() == 0

    async def _make_room(self, room: _Room) -> None:
        """Room for the reads about to be unpacked (all of an ask's at once): everything in
        memory, what is being unpacked and these reads must fit the size. Idle leagues go
        first; if that is not enough it waits its turn for asks to finish, up to
        ``RESERVE_WAIT_SECONDS``, then gives up. Reads that are bigger than the whole size
        together go in when nothing else is there."""
        weight = room.left
        if not weight:
            return
        if not self._memory_bytes:
            self._inflight += weight
            return
        loop = asyncio.get_running_loop()
        deadline = loop.time() + RESERVE_WAIT_SECONDS
        self._wanted += weight
        try:
            while True:
                await self.trim()
                if self._fits(weight):
                    self._inflight += weight
                    return
                left = deadline - loop.time()
                if left <= 0:
                    room.left = 0
                    raise LeaguesBusyError
                waiter: asyncio.Future[None] = loop.create_future()
                self._waiting.append(waiter)
                try:
                    await asyncio.wait_for(waiter, min(left, 1.0))
                except TimeoutError:
                    pass
                finally:
                    if waiter in self._waiting:
                        self._waiting.remove(waiter)
        except BaseException:
            room.left = 0
            raise
        finally:
            self._wanted -= weight

    def _wake(self) -> None:
        """Something that held memory ended: the asks waiting for room look again."""
        for waiter in self._waiting:
            if not waiter.done():
                waiter.set_result(None)
        self._waiting.clear()

    def _drop_aged(self) -> None:
        """Take out the reads past their keep time, from the stores too (they only drop one
        when its account asks again) and from the count. The file has dropped them as well,
        so nothing is brought back. Other reads of the same league stay."""
        now = self._wall()
        aged: dict[tuple[int, str], set[Kind]] = {}
        for key in self._current:
            read = self._read_at.get(key)
            if read is not None and now - read >= KEEP_SECONDS[key[2]]:
                aged.setdefault(key[:2], set()).add(key[2])
        for (account, league_id), kinds in aged.items():
            if self._release is not None:
                self._release(f"account:{account}", league_id, frozenset(kinds))
            self._untrack(account, league_id, kinds)

    def _protected(self, now: float, per_account: int) -> set[tuple[int, str]]:
        """Leagues held back: an account's latest ``per_account`` used lately."""
        by_account: dict[int, list[tuple[float, str]]] = {}
        for (account, league), used in self._used.items():
            if used > now - RECENT_SECONDS:
                by_account.setdefault(account, []).append((used, league))
        held: set[tuple[int, str]] = set()
        for account, lately in by_account.items():
            lately.sort(reverse=True)
            held.update((account, league) for _, league in lately[:per_account])
        return held

    def _kinds(self, account: int, league_id: str) -> list[tuple[int, str, Kind]]:
        return [k for k in self._current if k[:2] == (account, league_id)]

    def _asked(self, ask: tuple[int, str | None]) -> bool:
        """An ask for this is reading, and began less than ``ASK_MAX_SECONDS`` ago."""
        now = self._clock()
        return any(now - hold.began < ASK_MAX_SECONDS for hold in self._asks.get(ask, ()))

    def _busy(self, league: tuple[int, str]) -> bool:
        """A save, a restore or an ask reading it is going on: it is never let go of then."""
        asked = self._asked((league[0], None)) or self._asked(league)
        return league in self._saving or league in self._restoring or asked

    # How far each round of letting go reaches: the leagues held back per account, and
    # whether a league with no copy on the file may go.
    _ROUNDS = ((PROTECTED_PER_ACCOUNT, False), (1, False), (0, False), (0, True))

    async def trim(self) -> None:
        """Let go of the leagues used longest ago while memory is over its limits. First those
        with a copy on the file that nothing needs; then, if memory is still over, those
        held back for being used lately (all but each account's latest, then that too); last,
        those with no copy (never an account's latest), whose page then asks for ESPN to be
        opened again, as after a restart. A league being saved or restored now is never let
        go of. Each league with a copy is checked against the file first, and let go of with
        no ``await`` between that check and the release."""
        self._drop_aged()
        if self._release is None or not self._over():
            return
        async with self._trim_lock:
            for number, (per_account, without_copy) in enumerate(self._ROUNDS):
                # Leagues in use give way only to the size, never to the count.
                if not self._over(hard=number > 0):
                    return
                await self._round(per_account, without_copy, hard=number > 0)

    def _candidates(
        self, per_account: int, without_copy: bool
    ) -> list[tuple[float, tuple[int, str]]]:
        """The leagues this round may let go of, longest unused first."""
        held = self._protected(self._clock(), per_account)
        kinds_of: dict[tuple[int, str], list[tuple[int, str, Kind]]] = {}
        for key in self._current:
            kinds_of.setdefault(key[:2], []).append(key)
        newest: dict[int, tuple[float, int]] = {}
        for account, name in kinds_of:
            at = (
                self._used.get((account, name), float("-inf")),
                self._stamp.get((account, name), 0),
            )
            newest[account] = max(newest.get(account, at), at)
        order = []
        for league, kinds in kinds_of.items():
            if league in held or self._busy(league):
                continue
            used = self._used.get(league, float("-inf"))
            if without_copy:
                if (used, self._stamp.get(league, 0)) == newest[league[0]]:
                    continue  # an account's latest league stays
            elif league in self._nocopy or not all(k in self._safe for k in kinds):
                continue
            order.append((used, league))
        order.sort()
        return order

    def _on_file(
        self, league: tuple[int, str], tag: str, rows: set[tuple[str, Kind]]
    ) -> list[tuple[int, str, Kind]] | None:
        """The league's reads, if every one of them is on the file as it is in memory."""
        kinds = self._kinds(*league)
        if not all(k in self._safe for k in kinds):
            return None
        if not all(any((tag, one) in rows for one in family(k[2])) for k in kinds):
            # Nothing to bring it back from: it stays until it is sent again.
            self._nocopy.add(league)
            return None
        return kinds

    async def _round(self, per_account: int, without_copy: bool, *, hard: bool) -> None:
        seen: dict[int, set[tuple[str, Kind]] | None] = {}
        while self._over(hard):
            gone = False
            for _, league in self._candidates(per_account, without_copy):
                account, league_id = league
                tag = self.store.tag(league_id)
                rows: set[tuple[str, Kind]] = set()
                if not without_copy:
                    if account not in seen:
                        seen[account] = await asyncio.to_thread(
                            self.store.rows, account, purge=False
                        )
                    found = seen[account]
                    if found is None or tag is None:
                        continue
                    rows = found
                # The file and the leagues may have changed during the wait: check again.
                if (
                    league not in {k[:2] for k in self._current}
                    or self._busy(league)
                    or league in self._protected(self._clock(), per_account)
                ):
                    continue
                kinds = self._kinds(account, league_id)
                if not without_copy:
                    assert tag is not None  # noqa: S101
                    found_kinds = self._on_file(league, tag, rows)
                    if found_kinds is None:
                        continue
                    kinds = found_kinds
                self._let_go(account, league_id, tag, kinds, rows)
                gone = True
                if not self._over(hard):
                    return
            if not gone:
                return
            seen.clear()

    def _let_go(
        self,
        account: int,
        league_id: str,
        tag: str | None,
        kinds: list[tuple[int, str, Kind]],
        rows: set[tuple[str, Kind]],
    ) -> None:
        if self._release is not None:
            self._release(f"account:{account}", league_id, frozenset(k[2] for k in kinds))
        self._untrack(account, league_id)
        for key in kinds:
            self._left[key] = None
        while len(self._left) > MAX_REMEMBERED:
            del self._left[next(iter(self._left))]
        pending = self._pending.get(account)
        if pending is not None:
            pending.update(row for row in rows if row[0] == tag)
        self.let_go_count += 1
        self._wake()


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
    await restorer.saved(account, league_id, kind, payload, read_at)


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


async def restore_each[T](
    request: Request,
    kind: Kind,
    visit: Callable[[str], T | None],
    *,
    name: str | None,
    exact: bool = True,
) -> list[T]:
    """Look at every league of this person that is only on the file, one at a time (``visit``
    is called with its id while it is in memory, and returns the few fields a list shows)
    and let each go again at once. A league seen before, with the same read on the file, is
    not unpacked again. ``name=None`` remembers nothing, for a list whose rows can be big:
    server limits on what is held outside the league memory."""
    restorer: Restorer | None = getattr(request.app.state, "league_restorer", None)
    account = _account_id(request)
    look = _Look(visit, [], name)
    if restorer is not None and account is not None:
        await restorer.restore(request.app, account, None, (kind,), exact=exact, each=look)
    return cast("list[T]", look.found)


def restored(*kinds: Kind) -> Any:
    """A route dependency for a route that reads these kinds from the memory stores: what
    it brings back is kept until the route has answered."""

    async def restore(request: Request) -> AsyncIterator[None]:
        restorer: Restorer | None = getattr(request.app.state, "league_restorer", None)
        account = _account_id(request)
        if restorer is None or account is None:
            yield
            return
        league = request.path_params.get("league_id")
        async with restorer.reading(request.app, account, league, kinds):
            yield

    return Depends(restore, scope="function")
