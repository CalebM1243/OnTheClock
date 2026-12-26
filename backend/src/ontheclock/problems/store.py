"""Problem reports, kept on disk until the operator has read them (issue #1162).

What a person writes under "Report a problem" goes into ``problems.sqlite3``, beside the
accounts file, and nowhere else: never to GitHub (the repository is public) and never to
a log. Only the operator reads it, at ``/admin/problems``.

* **The text is sealed** with ``ONTHECLOCK_DATA_KEY`` (:mod:`ontheclock.sealing`), bound
  to its row, so a copy of the volume shows none of it. The short fields beside it
  (kind, page name from a fixed list, version, browser and system names, window size)
  are what the report page shows before sending. No address, user agent or email is
  stored: the operator's page looks an email up from the account, and only when the
  person ticked that they may be written to.
* **Without the data key the feature is off** (:attr:`ProblemStore.on`): nothing new is
  kept or read, but what is stored can still be deleted (a person's account deletion
  reaches it either way).
* **Limits**, decided in one transaction with the write, from the stored rows (so a
  restart forgets nothing): an account may send :data:`PER_ACCOUNT_DAY` reports in 24
  hours; someone signed out :data:`SIGNED_OUT_DAY` in all, whoever they are. Per address
  they may send :data:`PER_ADDRESS_HOUR` an hour; that count lives in memory only
  (:class:`AddressLimit`) and the address is never stored. At most :data:`MAX_KEPT` are
  kept: a full store drops handled reports first, oldest first, and never an open one.
* **Kept** :data:`KEEP_DAYS` days; a report marked handled goes :data:`HANDLED_DAYS` days
  after that. Pruned when the store opens and about once a day after.
"""

from __future__ import annotations

import logging
import sqlite3
import threading
import time
from collections import deque
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path

from ontheclock.damaged import verify
from ontheclock.sealing import DataKey, SealError
from ontheclock.sqlite_erase import erase_deleted, erase_earlier, erase_log

log = logging.getLogger(__name__)

PROBLEMS_FILE = "problems.sqlite3"
"""The file, beside the accounts file."""
SCHEMA_VERSION = 1
BUSY_TIMEOUT_MS = 5000
MAX_TEXT = 2000
MAX_KEPT = 1000
SIGNED_OUT_KEPT = 500
"""Of those, the most that may come from people who are signed out."""
PER_ACCOUNT_DAY = 5
SIGNED_OUT_DAY = 30
PER_ADDRESS_HOUR = 3
KEEP_DAYS = 180
MINE_SHOWN = 20
MINE_CHARS = 120
HANDLED_DAYS = 30
PRUNE_EVERY = timedelta(days=1)

_SCHEMA = """
CREATE TABLE IF NOT EXISTS reports (
    number INTEGER PRIMARY KEY AUTOINCREMENT,
    at TEXT NOT NULL,
    kind TEXT NOT NULL,
    body TEXT NOT NULL,
    page TEXT NOT NULL,
    version TEXT NOT NULL,
    extension TEXT NOT NULL,
    browser TEXT NOT NULL,
    browser_version INTEGER NOT NULL,
    system TEXT NOT NULL,
    width INTEGER NOT NULL,
    height INTEGER NOT NULL,
    account INTEGER,
    may_email INTEGER NOT NULL,
    handled_at TEXT
);
CREATE INDEX IF NOT EXISTS reports_by_account ON reports (account, at);
"""

CANT_OPEN = "(this server's data key can't open this report)"


class ProblemsOffError(RuntimeError):
    """The store has no data key: nothing is kept or read."""


class LimitError(Exception):
    """A report is turned away; the message says why, in words for the sender."""

    def __init__(self, message: str, *, full: bool = False) -> None:
        super().__init__(message)
        self.full = full
        """The store itself is full (503), not the sender's allowance (429)."""


@dataclass(frozen=True)
class NewReport:
    kind: str
    text: str
    page: str
    version: str
    extension: str
    browser: str
    browser_version: int
    system: str
    width: int
    height: int
    may_email: bool


@dataclass(frozen=True)
class Report:
    number: int
    at: datetime
    kind: str
    text: str
    page: str
    version: str
    extension: str
    browser: str
    browser_version: int
    system: str
    width: int
    height: int
    account: int | None
    may_email: bool
    handled_at: datetime | None


@dataclass(frozen=True)
class OwnReport:
    """What a person is shown of a report they sent."""

    at: datetime
    kind: str
    text: str
    handled_at: datetime | None


def _stamp(moment: datetime) -> str:
    return moment.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def _moment(text: str) -> datetime:
    return datetime.strptime(text, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=UTC)


class AddressLimit:
    """Reports per address and hour, counted in memory only. An address is remembered
    for an hour, and only when it sent a report. For the problem form the day's
    signed-out allowance keeps that list short; a user with no such total gives
    ``most``, the ceiling on addresses remembered at once."""

    def __init__(
        self,
        per_hour: int = PER_ADDRESS_HOUR,
        *,
        most: int | None = None,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._per_hour = per_hour
        self._most = most
        self._walked = 0.0
        self._clock = clock
        self._seen: dict[str, deque[float]] = {}
        self._lock = threading.Lock()

    def _no_room(self, address: str) -> bool:
        return (
            self._most is not None and address not in self._seen and len(self._seen) >= self._most
        )

    def _forget_old(self, now: float) -> None:
        self._walked = now
        for address in [a for a, times in self._seen.items() if now - times[-1] >= 3600]:
            del self._seen[address]
        for times in self._seen.values():
            while times and now - times[0] >= 3600:
                times.popleft()

    def take(self, address: str) -> bool:
        """Count one report from ``address`` if it may send one. Checked and counted in
        one step, so requests sent side by side can't all get through."""
        with self._lock:
            now = self._clock()
            # A full list turns a new address away, walking it at most once a minute.
            if self._no_room(address) and now - self._walked < 60:
                return False
            self._forget_old(now)
            if self._no_room(address):
                return False
            times = self._seen.get(address)
            if times is not None and len(times) >= self._per_hour:
                return False
            self._seen.setdefault(address, deque()).append(now)
            return True

    def give_back(self, address: str) -> None:
        """The report was not kept after all."""
        with self._lock:
            times = self._seen.get(address)
            if times:
                times.pop()
                if not times:
                    del self._seen[address]


def _room_for_signed_out(db: sqlite3.Connection) -> None:
    """Anyone can send without signing in, so those reports get only part of the store:
    at most :data:`SIGNED_OUT_KEPT`. A handled one goes to make room, never an open one."""
    kept = db.execute("SELECT COUNT(*) FROM reports WHERE account IS NULL").fetchone()[0]
    if kept < SIGNED_OUT_KEPT:
        return
    dropped = db.execute(
        "DELETE FROM reports WHERE number = (SELECT number FROM reports "
        "WHERE account IS NULL AND handled_at IS NOT NULL ORDER BY number LIMIT 1)"
    ).rowcount
    if not dropped:
        raise LimitError(
            "We have more reports than we can take right now from people who are signed "
            "out. Please sign in, then send it again.",
            full=True,
        )


class ProblemStore:
    """Reports in one SQLite file. Safe to call from any thread."""

    def __init__(
        self,
        path: Path,
        *,
        key: DataKey | None,
        now: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        self.path = path
        self._key = key
        self._now = now
        self._lock = threading.Lock()
        self._last_prune = now()
        path.parent.mkdir(parents=True, exist_ok=True)
        self._db = sqlite3.connect(path, check_same_thread=False, isolation_level=None)
        try:
            verify(self._db)  # junk or a cut-short file raises sqlite3.DatabaseError here
            self._db.execute("PRAGMA journal_mode=WAL")
            erase_deleted(self._db)  # deleted reports leave no bytes behind
            self._db.execute(f"PRAGMA busy_timeout={BUSY_TIMEOUT_MS}")
            version = self._db.execute("PRAGMA user_version").fetchone()[0]
            if version > SCHEMA_VERSION:
                raise RuntimeError(
                    f"{path} was written by a newer OnTheClock (schema {version}); "
                    "upgrade the server"
                )
            self._db.executescript(_SCHEMA)
            self._db.execute(f"PRAGMA user_version={SCHEMA_VERSION}")
            erase_earlier(self._db)
            self.expire()
        except BaseException:
            self._db.close()
            raise

    @property
    def on(self) -> bool:
        """Whether reports are kept and read (the data key is set)."""
        return self._key is not None

    def close(self) -> None:
        with self._lock:
            self._db.close()

    def __enter__(self) -> ProblemStore:
        return self

    def __exit__(self, *_: object) -> None:
        self.close()

    @contextmanager
    def _writing(self) -> Iterator[sqlite3.Connection]:
        with self._lock:
            self._db.execute("BEGIN IMMEDIATE")
            try:
                yield self._db
            except BaseException:
                self._db.execute("ROLLBACK")
                raise
            self._db.execute("COMMIT")

    @staticmethod
    def _context(number: int) -> str:
        return f"problems\n{number}"

    def _require_key(self) -> DataKey:
        if self._key is None:
            raise ProblemsOffError("reports are switched off: no data key")
        return self._key

    # ---------------------------------------------------------------- writing

    def add(self, report: NewReport, account: int | None) -> int:
        """Keep ``report``; its number. Raises :class:`LimitError` when the sender is
        past an allowance or the store is full of open reports."""
        key = self._require_key()
        now = self._now()
        self.expire_if_due()
        day_ago = _stamp(now - timedelta(days=1))
        with self._writing() as db:
            if account is not None:
                sent = db.execute(
                    "SELECT COUNT(*) FROM reports WHERE account = ? AND at > ?",
                    (account, day_ago),
                ).fetchone()[0]
                if sent >= PER_ACCOUNT_DAY:
                    raise LimitError(
                        f"You have sent {PER_ACCOUNT_DAY} reports in the last day. "
                        "Please try again tomorrow."
                    )
            else:
                sent = db.execute(
                    "SELECT COUNT(*) FROM reports WHERE account IS NULL AND at > ?", (day_ago,)
                ).fetchone()[0]
                if sent >= SIGNED_OUT_DAY:
                    raise LimitError(
                        "Too many reports have come in from people who are signed out today. "
                        "Please sign in, or try again tomorrow."
                    )
                _room_for_signed_out(db)
            if db.execute("SELECT COUNT(*) FROM reports").fetchone()[0] >= MAX_KEPT:
                dropped = db.execute(
                    "DELETE FROM reports WHERE number = (SELECT number FROM reports "
                    "WHERE handled_at IS NOT NULL ORDER BY number LIMIT 1)"
                ).rowcount
                if not dropped:  # an open report is never dropped to make room
                    raise LimitError("We have more reports than we can take right now.", full=True)
            cursor = db.execute(
                "INSERT INTO reports (at, kind, body, page, version, extension, browser, "
                "browser_version, system, width, height, account, may_email) "
                "VALUES (?, ?, '', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    _stamp(now),
                    report.kind,
                    report.page,
                    report.version,
                    report.extension,
                    report.browser,
                    report.browser_version,
                    report.system,
                    report.width,
                    report.height,
                    account,
                    int(report.may_email and account is not None),
                ),
            )
            number = cursor.lastrowid
            if number is None:  # pragma: no cover - an INSERT always has a row id
                raise sqlite3.OperationalError("the report was not stored")
            db.execute(
                "UPDATE reports SET body = ? WHERE number = ?",
                (key.seal(report.text, self._context(number)), number),
            )
        return number

    def set_handled(self, number: int, handled: bool) -> bool:
        """Mark a report handled (or open again); whether it exists."""
        stamp = _stamp(self._now()) if handled else None
        with self._writing() as db:
            return bool(
                db.execute(
                    "UPDATE reports SET handled_at = ? WHERE number = ?", (stamp, number)
                ).rowcount
            )

    def delete(self, number: int) -> bool:
        with self._writing() as db:
            gone = bool(db.execute("DELETE FROM reports WHERE number = ?", (number,)).rowcount)
        self._erase_log()
        return gone

    def delete_account(self, account: int) -> int:
        """Delete every report the account sent, open or not; how many."""
        with self._writing() as db:
            dropped = db.execute("DELETE FROM reports WHERE account = ?", (account,)).rowcount
        if dropped:
            self._erase_log()
        return dropped

    def expire(self) -> int:
        """Drop reports past their time; how many."""
        now = self._now()
        self._last_prune = now
        with self._writing() as db:
            dropped = db.execute(
                "DELETE FROM reports WHERE at <= ? OR (handled_at IS NOT NULL AND handled_at <= ?)",
                (
                    _stamp(now - timedelta(days=KEEP_DAYS)),
                    _stamp(now - timedelta(days=HANDLED_DAYS)),
                ),
            ).rowcount
        if dropped:
            self._erase_log()
        return dropped

    def _erase_log(self) -> None:
        """The connection is shared between threads, and a write in progress would make
        the truncate fail: take the lock."""
        with self._lock:
            erase_log(self._db)

    def expire_if_due(self) -> None:
        if self._now() - self._last_prune >= PRUNE_EVERY:
            self.expire()

    # ---------------------------------------------------------------- reading

    def mine(self, account: int) -> list[OwnReport]:
        """The account's own reports, newest first, at most :data:`MINE_SHOWN`. Empty
        without the data key; a report the key can't open is left out."""
        if self._key is None:
            return []
        self.expire_if_due()
        with self._lock:
            rows = self._db.execute(
                "SELECT number, at, kind, body, handled_at FROM reports "
                "WHERE account = ? ORDER BY number DESC LIMIT ?",
                (account, MINE_SHOWN),
            ).fetchall()
        found = []
        for number, at, kind, body, handled_at in rows:
            try:
                text = self._key.open(str(body), self._context(int(number)))
            except SealError:
                log.warning("a report could not be opened with this key")
                continue
            if len(text) > MINE_CHARS:
                text = text[:MINE_CHARS].rstrip() + "…"
            done = None if handled_at is None else _moment(str(handled_at))
            found.append(OwnReport(_moment(str(at)), str(kind), text, done))
        return found

    def count(self, account: int) -> int:
        with self._lock:
            row = self._db.execute(
                "SELECT COUNT(*) FROM reports WHERE account = ?", (account,)
            ).fetchone()
        return int(row[0])

    def open_count(self) -> int:
        with self._lock:
            row = self._db.execute(
                "SELECT COUNT(*) FROM reports WHERE handled_at IS NULL"
            ).fetchone()
        return int(row[0])

    def total(self) -> int:
        with self._lock:
            return int(self._db.execute("SELECT COUNT(*) FROM reports").fetchone()[0])

    def page(self, number: int, per_page: int = 50) -> list[Report]:
        """One page of reports (from 1): open ones first, newest first."""
        with self._lock:
            rows = self._db.execute(
                "SELECT number, at, kind, body, page, version, extension, browser, "
                "browser_version, system, width, height, account, may_email, handled_at "
                "FROM reports ORDER BY handled_at IS NOT NULL, number DESC LIMIT ? OFFSET ?",
                (per_page, max(0, number - 1) * per_page),
            ).fetchall()
        return [self._report(row) for row in rows]

    def _report(self, row: tuple[object, ...]) -> Report:
        (num, at, kind, body, page, version, ext, browser, bversion, system, width, height) = row[
            :12
        ]
        account, may_email, handled_at = row[12:]
        text = CANT_OPEN
        if self._key is not None:
            try:
                text = self._key.open(str(body), self._context(int(str(num))))
            except SealError:
                log.warning("a report could not be opened with this key")
        return Report(
            number=int(str(num)),
            at=_moment(str(at)),
            kind=str(kind),
            text=text,
            page=str(page),
            version=str(version),
            extension=str(ext),
            browser=str(browser),
            browser_version=int(str(bversion)),
            system=str(system),
            width=int(str(width)),
            height=int(str(height)),
            account=None if account is None else int(str(account)),
            may_email=bool(may_email),
            handled_at=None if handled_at is None else _moment(str(handled_at)),
        )
