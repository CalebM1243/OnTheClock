"""One damaged side file must not stop the server from starting (issue #860).

A store whose SQLite file is not a database (junk, cut short, malformed) is moved aside
as ``<name>.damaged-<UTC time>`` (never deleted: it may still be repairable; at most two
are kept per file; ``-wal`` and ``-shm`` go with it), an ERROR is logged, and the server
starts with a new empty file. Only a *damaged* file is renamed. A locked file or a full
disk (``sqlite3.OperationalError``, ``OSError``) renames nothing: that store then runs
without its file. A bug in our own code is not caught here, so it still fails loudly.

The moved-aside files may hold people's data, so deleting an account removes them too
(``docs/DATA_MAP.md``), and the numbers of accounts are never reused when the accounts
file starts again (:func:`highest_account_number`).
"""

from __future__ import annotations

import contextlib
import logging
import re
import sqlite3
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from pathlib import Path

log = logging.getLogger(__name__)

MARK = ".damaged-"
KEEP_PER_FILE = 2
RECENT = timedelta(days=7)
"""``/healthz`` says ``data: damaged`` for this long after a file was moved aside."""
SUFFIXES = ("", "-wal", "-shm")
_STAMP = "%Y%m%dT%H%M%SZ"


def is_damage(error: BaseException) -> bool:
    """Whether ``error`` says the file itself is bad (not a database, malformed), as
    opposed to a locked file or a full disk (``OperationalError``)."""
    return isinstance(error, sqlite3.DatabaseError) and not isinstance(
        error, sqlite3.OperationalError
    )


def verify(db: sqlite3.Connection) -> None:
    """Raise ``sqlite3.DatabaseError`` unless the file is intact. Call right after
    connecting: junk fails here, and so does a file cut short."""
    rows = db.execute("PRAGMA quick_check").fetchall()
    if rows != [("ok",)]:
        raise sqlite3.DatabaseError("database disk image is malformed")


def damaged_files(path: Path) -> list[Path]:
    """The files moved aside from ``path``, oldest first (their names sort by time)."""
    return sorted(
        p for p in path.parent.glob(f"{path.name}{MARK}*") if not p.name.endswith(("-wal", "-shm"))
    )


def move_aside(path: Path, now: datetime | None = None) -> Path:
    """Rename ``path`` (and its ``-wal`` and ``-shm``) to ``<name>.damaged-<time>``, then
    drop all but the newest :data:`KEEP_PER_FILE`. Returns the new name."""
    stamp = (now or datetime.now(UTC)).strftime(_STAMP)
    target = path.with_name(f"{path.name}{MARK}{stamp}")
    for suffix in SUFFIXES:
        source = path.with_name(path.name + suffix)
        if source.exists():
            source.replace(target.with_name(target.name + suffix))
    for old in damaged_files(path)[:-KEEP_PER_FILE]:
        for suffix in SUFFIXES:
            with contextlib.suppress(OSError):
                old.with_name(old.name + suffix).unlink(missing_ok=True)
    return target


def recent_damage(folder: Path, now: datetime | None = None) -> bool:
    """A file was moved aside in this folder in the last :data:`RECENT`."""
    now = now or datetime.now(UTC)
    try:
        names = [p.name for p in folder.iterdir() if MARK in p.name]
    except OSError:
        return False
    for name in names:
        stamp = name.rsplit(MARK, 1)[1].split("-")[0]
        try:
            when = datetime.strptime(stamp, _STAMP).replace(tzinfo=UTC)
        except ValueError:
            continue
        if now - when <= RECENT:
            return True
    return False


def remove_damaged(folder: Path) -> int:
    """Delete every moved-aside file in ``folder`` (they can't be searched for one
    person's data, so deleting an account deletes them all). How many files."""
    gone = 0
    for path in sorted(folder.glob(f"*{MARK}*")):
        path.unlink(missing_ok=True)
        gone += 1
    return gone


def count_damaged(folder: Path) -> int:
    return sum(1 for _ in folder.glob(f"*{MARK}*"))


class DataHealth:
    """Which stores are off because their file could not be opened (never why, never
    anything about people): for ``/healthz``."""

    def __init__(self) -> None:
        self.off: set[str] = set()


def opened_or_replaced[T](
    make: Callable[[], T], path: Path, label: str, health: DataHealth
) -> T | None:
    """``make()``, the store on ``path``. A damaged file is moved aside and ``make()``
    runs again on a new file. A locked file or a full disk gives ``None`` (and the store
    is marked off); nothing is renamed then. Other errors (our own bugs, a newer schema)
    propagate."""
    try:
        return make()
    except (sqlite3.Error, OSError) as exc:
        if not is_damage(exc):
            log.error("%s is off: its file can't be opened (%s)", label, type(exc).__name__)
            health.off.add(label)
            return None
        aside = move_aside(path)
        log.error(
            "%s: its file was damaged (%s) and was moved aside as %s; starting with a new "
            "empty file",
            label,
            type(exc).__name__,
            aside.name,
        )
    try:
        return make()
    except (sqlite3.Error, OSError) as exc:
        log.error("%s is off: a new file can't be opened (%s)", label, type(exc).__name__)
        health.off.add(label)
        return None


def _numbers_in(db: sqlite3.Connection, sql: str) -> set[int]:
    numbers = set()
    for (value,) in db.execute(sql):
        found = (
            int(match.group(1))
            if isinstance(value, str) and (match := re.fullmatch(r"(?:account:)?(\d+)", value))
            else value
        )
        if isinstance(found, int):
            numbers.add(found)
    return numbers


_QUERIES: tuple[tuple[str, tuple[str, ...]], ...] = (
    (
        "notes.sqlite3",
        (
            "SELECT DISTINCT account FROM notes",
            "SELECT DISTINCT account FROM list_order",
            "SELECT DISTINCT account FROM plans",
            "SELECT DISTINCT account FROM prep_done",
            "SELECT DISTINCT account FROM looks",
            "SELECT DISTINCT account FROM goals",
            "SELECT DISTINCT account FROM mates",
            "SELECT DISTINCT account FROM own_calls",
        ),
    ),
    ("followed.sqlite3", ("SELECT DISTINCT account FROM followed",)),
    ("shared_recaps.sqlite3", ("SELECT DISTINCT account FROM recaps",)),
    ("champions.sqlite3", ("SELECT DISTINCT account FROM champions",)),
    ("advice_record.sqlite3", ("SELECT DISTINCT account FROM weeks",)),
    ("chance_lines.sqlite3", ("SELECT DISTINCT account FROM lines",)),
    ("called.sqlite3", ("SELECT DISTINCT account FROM weeks",)),
    ("pickup_record.sqlite3", ("SELECT DISTINCT account FROM weeks",)),
    ("prizes.sqlite3", ("SELECT DISTINCT account FROM prizes",)),
    (
        "lineup_orders.sqlite3",
        (
            "SELECT DISTINCT account FROM lineup_orders",
            "SELECT DISTINCT account FROM lineup_agreements",
            "SELECT DISTINCT account FROM phone_orders",
            "SELECT DISTINCT account FROM lineup_computers",
        ),
    ),
    ("season_previews.sqlite3", ("SELECT DISTINCT account FROM previews",)),
    ("past_years.sqlite3", ("SELECT DISTINCT account FROM past_drafts",)),
    (
        "monday_mocks.sqlite3",
        (
            "SELECT DISTINCT account FROM monday_leagues",
            "SELECT DISTINCT account FROM monday_lists",
            "SELECT DISTINCT account FROM monday_weeks",
        ),
    ),
    (
        "imports.sqlite3",
        ("SELECT DISTINCT account FROM imports", "SELECT DISTINCT account FROM agreed"),
    ),
    (
        "phone_alerts.sqlite3",
        (
            "SELECT DISTINCT account FROM devices",
            "SELECT DISTINCT account FROM leagues",
            "SELECT DISTINCT account FROM sent",
            "SELECT DISTINCT account FROM account_alerts",
            "SELECT DISTINCT account FROM drafts",
            "SELECT DISTINCT account FROM messages",
            "SELECT DISTINCT account FROM statuses",
            "SELECT DISTINCT account FROM finals",
            "SELECT DISTINCT account FROM scores",
            "SELECT DISTINCT account FROM dropped_phones",
        ),
    ),
    (
        "espn_leagues.sqlite3",
        ("SELECT DISTINCT account FROM copies", "SELECT DISTINCT account FROM gone"),
    ),
    ("picks.sqlite3", ("SELECT DISTINCT account FROM picks",)),
    ("trade_offers.sqlite3", ("SELECT DISTINCT account FROM offers",)),
    (
        "connector.sqlite3",
        ("SELECT DISTINCT account FROM connections", "SELECT DISTINCT account FROM settings"),
    ),
    ("yahoo.sqlite3", ("SELECT DISTINCT account FROM yahoo",)),
    ("problems.sqlite3", ("SELECT DISTINCT account FROM reports",)),
    ("usage.sqlite3", ("SELECT DISTINCT account_id FROM marks",)),
)


def account_numbers(folder: Path, numbers_folder: str = "espn-numbers") -> set[int]:
    """Every account number a file in ``folder``, other than the accounts file, holds data
    for. A file that can't be read is skipped."""
    found: set[int] = set()
    for name, queries in _QUERIES:
        path = folder / name
        if not path.exists():
            continue
        try:
            db = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
        except sqlite3.Error:
            continue
        try:
            for sql in queries:
                with contextlib.suppress(sqlite3.Error):
                    found |= _numbers_in(db, sql)
        finally:
            db.close()
    with contextlib.suppress(OSError):
        found |= {
            int(entry.name)
            for entry in (folder / numbers_folder).iterdir()
            if entry.name.isdecimal()
        }
    return found


def highest_account_number(folder: Path, numbers_folder: str = "espn-numbers") -> int:
    """The highest account number any other file in ``folder`` still holds data for.
    A new accounts file starts numbering above it, so a new account never inherits the
    notes of an old one."""
    return max(account_numbers(folder, numbers_folder), default=0)
