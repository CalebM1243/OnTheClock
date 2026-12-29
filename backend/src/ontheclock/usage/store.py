"""The usage counts (#1157), in ``usage.sqlite3`` beside the accounts file.

* ``marks``: one row per account and day, with a bit per feature used. Kept
  :data:`MARK_DAYS` days. No times, leagues, players or addresses.
* ``totals``: people per feature and day, and people active that day, in the last 7 and in
  the last 30. No account. Kept :data:`TOTAL_DAYS` days, like the two below.
* ``signups``: new accounts per day and where they signed up.
* ``turned_away``: refused sign-ins per day and reason.

* ``page_errors``: pages that broke (#1345), as a number a day for each page, error
  type, place in our own scripts, build and device. No account or address. Kept
  :data:`BROKEN_DAYS` days, at most :data:`BROKEN_PER_DAY` different rows a day.
* ``shares``: share cards shared, copied or saved (#1182), a number a day for each kind
  of card and way. No account. Kept like the totals.

A day is a Central time day. Marks go into memory and :meth:`UsageStore.flush` writes them
in one transaction, so a request never waits for the disk. Nothing here fails its caller
over the disk, except :meth:`UsageStore.forget` and :meth:`UsageStore.count`: deleting an
account must not claim to have removed what it couldn't.
"""

from __future__ import annotations

import logging
import sqlite3
import threading
from collections import Counter
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from ontheclock.damaged import verify
from ontheclock.sqlite_erase import erase_deleted, erase_log
from ontheclock.usage.features import Feature, name_of
from ontheclock.usage.tags import OWN_WORDS

log = logging.getLogger(__name__)

USAGE_FILE = "usage.sqlite3"
CENTRAL = ZoneInfo("America/Chicago")
MARK_DAYS = 35
TOTAL_DAYS = 800
BROKEN_DAYS = 90
BROKEN_PER_DAY = 200
TAGS_PER_DAY = 20
"""Different link tags counted in one day; more are ``other``."""
ACTIVE, ACTIVE_7, ACTIVE_30 = "active", "active_7", "active_30"
WINDOWS = ((ACTIVE_7, 7), (ACTIVE_30, 30))
BUSY_TIMEOUT_MS = 250
"""Short: deleting an account waits for the disk on the server's event loop."""
SCHEMA_VERSION = 1
TRY_STEPS = ("opened", "started", "finished", "signed_up")
"""The try-draft's daily totals (#1188), in the order a person passes them."""

_SCHEMA = """
CREATE TABLE IF NOT EXISTS marks (
    day TEXT NOT NULL,
    account_id INTEGER NOT NULL,
    features INTEGER NOT NULL,
    PRIMARY KEY (day, account_id)
);
CREATE TABLE IF NOT EXISTS totals (
    day TEXT NOT NULL,
    feature TEXT NOT NULL,
    people INTEGER NOT NULL,
    PRIMARY KEY (day, feature)
);
CREATE TABLE IF NOT EXISTS signups (
    day TEXT NOT NULL,
    source TEXT NOT NULL,
    made INTEGER NOT NULL,
    PRIMARY KEY (day, source)
);
CREATE TABLE IF NOT EXISTS waiting (
    source TEXT PRIMARY KEY,
    people INTEGER NOT NULL,
    since TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS telling (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    last_try TEXT,
    off INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS turned_away (
    day TEXT NOT NULL,
    reason TEXT NOT NULL,
    times INTEGER NOT NULL,
    PRIMARY KEY (day, reason)
);
CREATE TABLE IF NOT EXISTS page_errors (
    day TEXT NOT NULL,
    page TEXT NOT NULL,
    type TEXT NOT NULL,
    place TEXT NOT NULL,
    build TEXT NOT NULL,
    device TEXT NOT NULL,
    times INTEGER NOT NULL,
    PRIMARY KEY (day, page, type, place, build, device)
);
CREATE TABLE IF NOT EXISTS shares (
    day TEXT NOT NULL,
    card TEXT NOT NULL,
    how TEXT NOT NULL,
    times INTEGER NOT NULL,
    PRIMARY KEY (day, card, how)
);
CREATE TABLE IF NOT EXISTS tried (
    day TEXT NOT NULL,
    step TEXT NOT NULL,
    times INTEGER NOT NULL,
    PRIMARY KEY (day, step)
);
"""

_BROKE = (
    "INSERT INTO page_errors (day, page, type, place, build, device, times) "
    "VALUES (?, ?, ?, ?, ?, ?, ?) "
    "ON CONFLICT (day, page, type, place, build, device) DO UPDATE SET "
    "times = times + excluded.times"
)


@dataclass(frozen=True)
class Kept:
    """The file's rows, days as ISO text."""

    marks: list[tuple[str, int, int]]
    totals: list[tuple[str, str, int]]
    signups: list[tuple[str, str, int]]
    refused: list[tuple[str, str, int]]
    broke: list[tuple[str, str, str, str, str, str, int]] = field(default_factory=list)
    shares: list[tuple[str, str, str, int]] = field(default_factory=list)
    tries: list[tuple[str, str, int]] = field(default_factory=list)


@dataclass(frozen=True)
class BrokenPage:
    """What a broken page's report is counted under: nothing about a person."""

    page: str
    type: str
    place: str
    build: str
    device: str


@dataclass(frozen=True)
class Waiting:
    """New accounts the owner has not been told about."""

    sources: dict[str, int]
    since: datetime | None
    last_try: datetime | None
    on: bool

    @property
    def people(self) -> int:
        return sum(self.sources.values())


class UsageStore:
    """Safe to call from any thread. ``counting=False``: nothing new is noted, but what is
    kept is still deleted on time and with its account."""

    def __init__(
        self,
        path: Path,
        *,
        counting: bool = True,
        now: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        self.path = path
        self.counting = counting
        self._now = now
        self.writes = 0
        """Transactions :meth:`flush` has committed (for tests)."""
        self.on_signup: Callable[[], object] | None = None
        """Called after a new account is noted (wakes the phone message)."""
        # Two locks, so noting a mark never waits for a write under way.
        self._memory = threading.Lock()
        self._disk = threading.Lock()
        self._marks: dict[tuple[str, int], int] = {}
        self._refused: Counter[tuple[str, str]] = Counter()
        self._broke: Counter[tuple[str, BrokenPage]] = Counter()
        self._tries: Counter[tuple[str, str]] = Counter()
        self._shares: Counter[tuple[str, str, str]] = Counter()
        self._upkept: date | None = None
        self._warned = False
        self._closed = False
        path.parent.mkdir(parents=True, exist_ok=True)
        self._db = sqlite3.connect(path, check_same_thread=False, isolation_level=None)
        try:
            verify(self._db)  # junk or a cut-short file raises sqlite3.DatabaseError here
            self._db.execute("PRAGMA journal_mode=WAL")
            erase_deleted(self._db)  # a deleted account's rows leave no bytes behind
            self._db.execute(f"PRAGMA busy_timeout={BUSY_TIMEOUT_MS}")
            version = self._db.execute("PRAGMA user_version").fetchone()[0]
            if version > SCHEMA_VERSION:
                raise RuntimeError(
                    f"{path} was written by a newer server (schema {version}); upgrade it"
                )
            self._db.executescript(_SCHEMA)
            self._db.execute(f"PRAGMA user_version={SCHEMA_VERSION}")
        except BaseException:
            self._db.close()
            raise

    def close(self) -> None:
        with self._disk:
            self._closed = True
            self._db.close()

    def today(self) -> date:
        return self._now().astimezone(CENTRAL).date()

    # ------------------------------------------------------------------ noting

    def mark(self, account_id: int, features: Feature) -> None:
        """``account_id`` used ``features`` today. Memory only."""
        if not self.counting or not features:
            return
        key = (self.today().isoformat(), account_id)
        with self._memory:
            self._marks[key] = self._marks.get(key, 0) | int(features)

    def turned_away(self, reason: str) -> None:
        """A sign-in was refused. Memory only."""
        if not self.counting:
            return
        with self._memory:
            self._refused[(self.today().isoformat(), reason)] += 1

    def page_broke(self, broken: BrokenPage) -> None:
        """A page broke. Memory only; past a day's room for different rows, a new one
        is dropped."""
        if not self.counting:
            return
        key = (self.today().isoformat(), broken)
        with self._memory:
            if key in self._broke or len(self._broke) < BROKEN_PER_DAY:
                self._broke[key] += 1

    def try_step(self, step: str) -> None:
        """A try-draft reached ``step`` (one of :data:`TRY_STEPS`). Memory only: these
        routes are open to strangers."""
        if not self.counting:
            return
        with self._memory:
            self._tries[(self.today().isoformat(), step)] += 1

    def shared(self, card: str, how: str) -> None:
        """A share card was shared, copied or saved. Memory only."""
        if not self.counting:
            return
        with self._memory:
            self._shares[(self.today().isoformat(), card, how)] += 1

    def signed_up(self, source: str) -> None:
        """A new account was made. Written at once (rare, and not to be lost); off the
        event loop. With the phone message on, it also waits to be told."""
        if not self.counting:
            return
        now = self._now()
        try:
            with self._writing() as db:
                source = self._room_for(db, source)
                db.execute(
                    "INSERT INTO signups (day, source, made) VALUES (?, ?, 1) "
                    "ON CONFLICT (day, source) DO UPDATE SET made = made + 1",
                    (self.today().isoformat(), source),
                )
                off = db.execute("SELECT off FROM telling").fetchone()
                if off is None or not off[0]:
                    db.execute(
                        "INSERT INTO waiting (source, people, since) VALUES (?, 1, ?) "
                        "ON CONFLICT (source) DO UPDATE SET people = people + 1",
                        (source, now.isoformat()),
                    )
        except (sqlite3.Error, OSError) as exc:  # a closed store raises sqlite3.Error too
            self._warn(exc)
            return
        if self.on_signup is not None:
            self.on_signup()

    def _room_for(self, db: sqlite3.Connection, source: str) -> str:
        """``source``, or ``other`` for a tag too many today: a stranger who makes up
        links can't grow the file."""
        if source in OWN_WORDS:
            return source
        rows = db.execute("SELECT source FROM signups WHERE day = ?", (self.today().isoformat(),))
        tags = {name for (name,) in rows} - OWN_WORDS
        return source if source in tags or len(tags) < TAGS_PER_DAY else "other"

    @contextmanager
    def _writing(self) -> Iterator[sqlite3.Connection]:
        """One transaction, under the disk lock. A closed store raises."""
        with self._disk:
            self._db.execute("BEGIN IMMEDIATE")
            try:
                yield self._db
            except BaseException:
                self._db.execute("ROLLBACK")
                raise
            self._db.execute("COMMIT")

    # ------------------------------------------------------------------ telling

    def waiting(self) -> Waiting:
        with self._disk:
            rows = self._db.execute("SELECT source, people, since FROM waiting").fetchall()
            state = self._db.execute("SELECT last_try, off FROM telling").fetchone()
        last_try, off = state or (None, 0)
        return Waiting(
            sources={source: people for source, people, _ in rows},
            since=min((datetime.fromisoformat(since) for _, _, since in rows), default=None),
            last_try=None if last_try is None else datetime.fromisoformat(last_try),
            on=not off,
        )

    def tried(self, told: Waiting | None) -> None:
        """A message was tried now. ``told``: what it said, if it arrived; that much no
        longer waits (who signed up while it was on its way still does)."""
        now = self._now().isoformat()
        with self._writing() as db:
            db.execute(
                "INSERT INTO telling (id, last_try, off) VALUES (1, ?, 0) "
                "ON CONFLICT (id) DO UPDATE SET last_try = excluded.last_try",
                (now,),
            )
            for source, people in (told.sources if told else {}).items():
                db.execute(
                    "UPDATE waiting SET people = people - ?, since = ? WHERE source = ?",
                    (people, now, source),
                )
            db.execute("DELETE FROM waiting WHERE people <= 0")

    def drop_waiting(self) -> None:
        """Nobody to tell: a phone turned on later is not told of these."""
        with self._writing() as db:
            db.execute("DELETE FROM waiting")

    def tell_phone(self, on: bool) -> None:
        """The owner's switch. Either way nothing from before stays waiting."""
        with self._writing() as db:
            db.execute(
                "INSERT INTO telling (id, last_try, off) VALUES (1, NULL, ?) "
                "ON CONFLICT (id) DO UPDATE SET off = excluded.off",
                (int(not on),),
            )
            db.execute("DELETE FROM waiting")

    # ------------------------------------------------------------------ writing

    def due(self) -> bool:
        """Whether :meth:`flush` has something to do: marks to write, or a day's upkeep."""
        with self._memory:
            waiting = any((self._marks, self._refused, self._tries, self._broke, self._shares))
            return waiting or self._upkept != self.today()

    def flush(self, exists: Callable[[int], bool]) -> None:
        """Write what memory holds in one transaction, work out the totals of the days it
        touched and drop what is past its time. ``exists``: whether an account is still
        there, so a mark noted while it was deleted is not written back, and (at a start
        and once a day) the days of one deleted while an earlier version of the server ran,
        which doesn't know this file, go too. A disk that can't be written keeps the marks
        in memory for the next try."""
        with self._disk:
            if self._closed:
                return
            with self._memory:
                marks, self._marks = self._marks, {}
                refused, self._refused = self._refused, Counter()
                broke, self._broke = self._broke, Counter()
                tries, self._tries = self._tries, Counter()
                shares, self._shares = self._shares, Counter()
            today = self.today()
            try:
                self._write(marks, refused, tries, today, exists)
                # Written: a later fault must not add them again.
                marks, refused, tries = {}, Counter(), Counter()
                self._write_broken(broke, shares, today)
                broke, shares = Counter(), Counter()
            except (sqlite3.Error, OSError) as exc:
                self._warn(exc)
                self._keep_for_later(marks, refused, tries, today)
                with self._memory:
                    self._broke.update(broke)
                    self._shares.update(shares)
                return
            self._upkept = today
            self.writes += 1
            self._warned = False

    def _write(
        self,
        marks: dict[tuple[str, int], int],
        refused: Counter[tuple[str, str]],
        tries: Counter[tuple[str, str]],
        today: date,
        exists: Callable[[int], bool],
    ) -> None:
        db = self._db
        db.execute("BEGIN IMMEDIATE")
        try:
            gone = [] if self._upkept == today else self._without_account(exists)
            db.executemany("DELETE FROM marks WHERE account_id = ?", gone)
            kept = [(day, who, bits) for (day, who), bits in marks.items() if exists(who)]
            db.executemany(
                "INSERT INTO marks (day, account_id, features) VALUES (?, ?, ?) "
                "ON CONFLICT (day, account_id) DO UPDATE SET "
                "features = features | excluded.features",
                kept,
            )
            db.executemany(
                "INSERT INTO turned_away (day, reason, times) VALUES (?, ?, ?) "
                "ON CONFLICT (day, reason) DO UPDATE SET times = times + excluded.times",
                [(day, reason, times) for (day, reason), times in refused.items()],
            )
            db.executemany(
                "INSERT INTO tried (day, step, times) VALUES (?, ?, ?) "
                "ON CONFLICT (day, step) DO UPDATE SET times = times + excluded.times",
                [(day, step, times) for (day, step), times in tries.items()],
            )
            for day in sorted({date.fromisoformat(day) for day, _, _ in kept} | self._gap(today)):
                self._total(day)
            oldest_mark = (today - timedelta(days=MARK_DAYS - 1)).isoformat()
            dropped = db.execute("DELETE FROM marks WHERE day < ?", (oldest_mark,)).rowcount
            oldest = (today - timedelta(days=TOTAL_DAYS - 1)).isoformat()
            db.execute("DELETE FROM totals WHERE day < ?", (oldest,))
            db.execute("DELETE FROM signups WHERE day < ?", (oldest,))
            db.execute("DELETE FROM turned_away WHERE day < ?", (oldest,))
            db.execute("DELETE FROM tried WHERE day < ?", (oldest,))
        except BaseException:
            db.execute("ROLLBACK")
            raise
        db.execute("COMMIT")
        if dropped or gone:
            erase_log(db)

    def _write_broken(
        self,
        broke: Counter[tuple[str, BrokenPage]],
        shares: Counter[tuple[str, str, str]],
        today: date,
    ) -> None:
        """Broken pages and shares, which name nobody, in a transaction of their own, so a
        fault here leaves the marks written."""
        db = self._db
        db.execute("BEGIN IMMEDIATE")
        try:
            for (day, broken), times in broke.items():
                row = (day, broken.page, broken.type, broken.place, broken.build, broken.device)
                if self._room_for_broken(row):
                    db.execute(_BROKE, (*row, times))
            oldest = (today - timedelta(days=BROKEN_DAYS - 1)).isoformat()
            db.execute("DELETE FROM page_errors WHERE day < ?", (oldest,))
            db.executemany(
                "INSERT INTO shares (day, card, how, times) VALUES (?, ?, ?, ?) "
                "ON CONFLICT (day, card, how) DO UPDATE SET times = times + excluded.times",
                [(*key, times) for key, times in shares.items()],
            )
            oldest = (today - timedelta(days=TOTAL_DAYS - 1)).isoformat()
            db.execute("DELETE FROM shares WHERE day < ?", (oldest,))
        except BaseException:
            db.execute("ROLLBACK")
            raise
        db.execute("COMMIT")

    def _room_for_broken(self, row: tuple[str, ...]) -> bool:
        found = self._db.execute(
            "SELECT 1 FROM page_errors WHERE day = ? AND page = ? AND type = ? "
            "AND place = ? AND build = ? AND device = ?",
            row,
        ).fetchone()
        if found is not None:
            return True
        count = self._db.execute("SELECT COUNT(*) FROM page_errors WHERE day = ?", row[:1])
        return int(count.fetchone()[0]) < BROKEN_PER_DAY

    def _without_account(self, exists: Callable[[int], bool]) -> list[tuple[int]]:
        """The accounts that have days here and are no longer there."""
        rows = self._db.execute("SELECT DISTINCT account_id FROM marks").fetchall()
        return [(who,) for (who,) in rows if not exists(who)]

    def _gap(self, today: date) -> set[date]:
        """Past days with no totals yet (nobody came, or the server was off), as far back
        as the marks still hold a whole 30 days for."""
        row = self._db.execute("SELECT MAX(day) FROM totals").fetchone()
        if row[0] is None:
            return set()
        longest = max(days for _, days in WINDOWS)
        first = max(
            date.fromisoformat(row[0]) + timedelta(days=1),
            today - timedelta(days=MARK_DAYS - longest),
        )
        return {first + timedelta(days=n) for n in range((today - first).days)}

    def _total(self, day: date) -> None:
        text = day.isoformat()
        rows = self._db.execute("SELECT features FROM marks WHERE day = ?", (text,)).fetchall()
        people = {
            name_of(feature): sum(1 for (bits,) in rows if bits & feature) for feature in Feature
        }
        people = {name: count for name, count in people.items() if count}
        people[ACTIVE] = len(rows)
        for name, days in WINDOWS:
            first = (day - timedelta(days=days - 1)).isoformat()
            people[name] = self._db.execute(
                "SELECT COUNT(DISTINCT account_id) FROM marks WHERE day BETWEEN ? AND ?",
                (first, text),
            ).fetchone()[0]
        self._db.execute("DELETE FROM totals WHERE day = ?", (text,))
        self._db.executemany(
            "INSERT INTO totals (day, feature, people) VALUES (?, ?, ?)",
            [(text, name, count) for name, count in people.items()],
        )

    def _keep_for_later(
        self,
        marks: dict[tuple[str, int], int],
        refused: Counter[tuple[str, str]],
        tries: Counter[tuple[str, str]],
        today: date,
    ) -> None:
        oldest = (today - timedelta(days=MARK_DAYS - 1)).isoformat()
        with self._memory:
            for key, bits in marks.items():
                if key[0] >= oldest:
                    self._marks[key] = self._marks.get(key, 0) | bits
            self._refused.update({key: n for key, n in refused.items() if key[0] >= oldest})
            self._tries.update({key: n for key, n in tries.items() if key[0] >= oldest})

    def _warn(self, exc: Exception) -> None:
        """Once until a write works again."""
        if not self._warned:
            self._warned = True
            log.error("usage counts could not be written (%s)", type(exc).__name__)

    # ------------------------------------------------------------------ reading

    def read(self) -> Kept:
        """Everything written, for the usage page (flush first for what waits)."""
        with self._disk:
            return Kept(
                marks=self._db.execute("SELECT day, account_id, features FROM marks").fetchall(),
                totals=self._db.execute("SELECT day, feature, people FROM totals").fetchall(),
                signups=self._db.execute("SELECT day, source, made FROM signups").fetchall(),
                refused=self._db.execute("SELECT day, reason, times FROM turned_away").fetchall(),
                broke=self._db.execute(
                    "SELECT day, page, type, place, build, device, times FROM page_errors"
                ).fetchall(),
                tries=self._db.execute("SELECT day, step, times FROM tried").fetchall(),
                shares=self._db.execute("SELECT day, card, how, times FROM shares").fetchall(),
            )

    # ------------------------------------------------------------- one account

    def count(self, account_id: int) -> int:
        """The days kept for this account."""
        with self._disk:
            rows = self._db.execute("SELECT day FROM marks WHERE account_id = ?", (account_id,))
            days = {day for (day,) in rows}
            with self._memory:
                days.update(day for day, who in self._marks if who == account_id)
        return len(days)

    def days(self, account_id: int) -> dict[str, int]:
        """This account's days, each with its features as bits."""
        with self._disk:
            rows = self._db.execute(
                "SELECT day, features FROM marks WHERE account_id = ?", (account_id,)
            )
            days: dict[str, int] = dict(rows)
            with self._memory:
                for (day, who), features in self._marks.items():
                    if who == account_id:
                        days[day] = days.get(day, 0) | features
        return days

    def forget(self, account_id: int) -> int:
        """Drop this account's days, from memory and the file. Totals stay: they are
        numbers about nobody."""
        with self._disk:
            with self._memory:
                waiting = [key for key in self._marks if key[1] == account_id]
                for key in waiting:
                    del self._marks[key]
            rows = self._db.execute("SELECT day FROM marks WHERE account_id = ?", (account_id,))
            days = {day for (day,) in rows} | {day for day, _ in waiting}
            self._db.execute("DELETE FROM marks WHERE account_id = ?", (account_id,))
            erase_log(self._db)
        return len(days)
