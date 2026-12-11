"""User accounts: who may use a deployed server, each with a personal API key.

Accounts are **invite only**. The operator creates one per person (``ontheclock admin
accounts create <name>``, which calls the server's admin API) and sends that person
their key; nobody can sign themselves up. Every per-client limit of the server counts
per account, so one person can't use up what everyone shares.

How keys are kept:

* a key is ``otc_`` and 43 random URL-safe characters (256 bits). It is shown once,
  when it is made, and never stored: the database holds its SHA-256. A slow password
  hash is not needed, because nobody can try 2^256 guesses; a fast one lets every
  request be checked without a measurable cost;
* the accounts live in one SQLite file (on Railway, on a volume) and in this process's
  memory. Lookups never touch the disk. A change written by *another* process (the CLI
  run against the file directly, with the server stopped or not) is noticed through
  SQLite's ``data_version`` before the next lookup, so disabling an account takes
  effect on the next request either way;
* a disabled account's key stops working at once and keeps failing until the account
  is enabled again; deleting an account forgets it, and its id is never given to
  another (limits are counted by id). Open live channels re-check their key every few
  seconds, so they end too;
* noting when an account was last seen is best-effort: a key is never refused, and a
  lookup never waits more than a moment, because another process is writing.

Nothing here logs a key, and :class:`Account` holds none.
"""

from __future__ import annotations

import contextlib
import hashlib
import logging
import re
import secrets
import sqlite3
import threading
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, replace
from datetime import UTC, datetime, timedelta
from pathlib import Path

log = logging.getLogger(__name__)

KEY_PREFIX = "otc_"
KEY_BYTES = 32
KEY_LENGTH = len(KEY_PREFIX) + 43
"""``secrets.token_urlsafe(32)`` is 43 characters."""
_KEY_PATTERN = re.compile(r"^otc_[A-Za-z0-9_-]{43}$")
NAME_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9 _.-]{0,39}$")
"""A label for the operator (``caleb``, ``Jake M``): 1-40 characters."""
MAX_ACCOUNTS = 1000
"""An invite-only server never needs more; a bound keeps memory and listings small."""
SEEN_EVERY = timedelta(hours=1)
"""``last_seen_at`` is written at most this often per account."""
SCHEMA_VERSION = 1
BUSY_TIMEOUT_MS = 5000
"""How long a change waits for another process's write to finish."""
SEEN_WRITE_TIMEOUT_MS = 50
"""How long the ``last_seen_at`` bookkeeping write may wait for another writer. It is
best-effort: a key is never refused because it couldn't be written."""

_SCHEMA = """
CREATE TABLE IF NOT EXISTS accounts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL UNIQUE COLLATE NOCASE,
    key_hash TEXT NOT NULL UNIQUE,
    key_hint TEXT NOT NULL,
    created_at TEXT NOT NULL,
    disabled_at TEXT,
    last_seen_at TEXT
);
"""


class AccountError(ValueError):
    """A request to change accounts that can't be done; the message says why."""


class AccountNotFoundError(AccountError):
    pass


@dataclass(frozen=True)
class Account:
    id: int
    name: str
    key_hint: str
    """The key's first characters (``otc_AbCd``), so the operator can tell keys apart."""
    created_at: datetime
    disabled_at: datetime | None = None
    last_seen_at: datetime | None = None

    @property
    def disabled(self) -> bool:
        return self.disabled_at is not None


def new_key() -> str:
    return KEY_PREFIX + secrets.token_urlsafe(KEY_BYTES)


def key_hash(key: str) -> str:
    return hashlib.sha256(key.encode()).hexdigest()


def looks_like_key(text: str) -> bool:
    """Whether ``text`` has the shape of an account key (says nothing about whether it
    belongs to an account)."""
    return len(text) == KEY_LENGTH and _KEY_PATTERN.match(text) is not None


def _check_name(name: str) -> str:
    name = name.strip()
    if not NAME_PATTERN.match(name):
        raise AccountError(
            "a name is 1-40 letters, digits, spaces, '.', '_' or '-', starting with a "
            "letter or digit"
        )
    return name


def _time(text: str | None) -> datetime | None:
    return None if text is None else datetime.fromisoformat(text)


def _text(moment: datetime) -> str:
    return moment.astimezone(UTC).isoformat(timespec="seconds")


class AccountStore:
    """The accounts in one SQLite file. Safe to call from any thread."""

    def __init__(self, path: Path, *, now: Callable[[], datetime] | None = None) -> None:
        self.path = path
        self._now = now or (lambda: datetime.now(UTC))
        self._lock = threading.Lock()
        path.parent.mkdir(parents=True, exist_ok=True)
        self._db = sqlite3.connect(path, check_same_thread=False, isolation_level=None)
        try:
            self._db.execute("PRAGMA journal_mode=WAL")
            self._db.execute(f"PRAGMA busy_timeout={BUSY_TIMEOUT_MS}")
            version = self._db.execute("PRAGMA user_version").fetchone()[0]
            if version > SCHEMA_VERSION:
                raise RuntimeError(
                    f"{path} was written by a newer OnTheClock (schema {version}); "
                    "upgrade the server"
                )
            self._db.executescript(_SCHEMA)
            self._db.execute(f"PRAGMA user_version={SCHEMA_VERSION}")
        except BaseException:
            self._db.close()
            raise
        self._by_hash: dict[str, Account] = {}
        self._data_version = -1
        self._reload()

    def close(self) -> None:
        with self._lock:
            self._db.close()

    def __enter__(self) -> AccountStore:
        return self

    def __exit__(self, *_: object) -> None:
        self.close()

    # ------------------------------------------------------------------ reading

    def _reload(self) -> None:
        """Re-read every account into memory if another connection changed the file."""
        version = self._db.execute("PRAGMA data_version").fetchone()[0]
        if version == self._data_version:
            return
        rows = self._db.execute(
            "SELECT id, name, key_hash, key_hint, created_at, disabled_at, last_seen_at "
            "FROM accounts"
        ).fetchall()
        self._by_hash = {
            row[2]: Account(
                id=row[0],
                name=row[1],
                key_hint=row[3],
                created_at=datetime.fromisoformat(row[4]),
                disabled_at=_time(row[5]),
                last_seen_at=_time(row[6]),
            )
            for row in rows
        }
        self._data_version = version

    def authenticate(self, key: str) -> Account | None:
        """The enabled account this key belongs to, or ``None``. Marks it seen."""
        if not looks_like_key(key):
            return None
        digest = key_hash(key)
        with self._lock:
            self._reload()
            account = self._by_hash.get(digest)
            if account is None or account.disabled:
                return None
            now = self._now()
            if account.last_seen_at is None or now - account.last_seen_at >= SEEN_EVERY:
                account = replace(account, last_seen_at=now)
                self._by_hash[digest] = account  # tried once an hour, written or not
                try:
                    self._db.execute(f"PRAGMA busy_timeout={SEEN_WRITE_TIMEOUT_MS}")
                    self._db.execute(
                        "UPDATE accounts SET last_seen_at = ? WHERE id = ?",
                        (_text(now), account.id),
                    )
                except sqlite3.Error as exc:  # another process is writing: skip it
                    log.warning(
                        "could not note when account %s was last seen (%s)",
                        account.id, type(exc).__name__,
                    )  # fmt: skip
                finally:
                    with contextlib.suppress(sqlite3.Error):
                        self._db.execute(f"PRAGMA busy_timeout={BUSY_TIMEOUT_MS}")
            return account

    def still_valid(self, digest: str) -> bool:
        """Whether the key with this SHA-256 still lets its account in (not rotated,
        disabled or deleted). Never waits: if another thread holds the store, it
        answers from what is in memory, which is at most one change behind."""
        if self._lock.acquire(blocking=False):
            try:
                self._reload()
            except sqlite3.Error:
                pass  # answer from memory
            finally:
                self._lock.release()
        account = self._by_hash.get(digest)
        return account is not None and not account.disabled

    def accounts(self) -> list[Account]:
        with self._lock:
            self._reload()
            return sorted(self._by_hash.values(), key=lambda account: account.id)

    def __len__(self) -> int:
        with self._lock:
            self._reload()
            return len(self._by_hash)

    # ----------------------------------------------------------------- changing

    @contextmanager
    def _writing(self) -> Iterator[sqlite3.Connection]:
        with self._lock:
            self._reload()
            self._db.execute("BEGIN IMMEDIATE")
            try:
                yield self._db
            except BaseException:
                self._db.execute("ROLLBACK")
                raise
            self._db.execute("COMMIT")
            # Our own commits don't move data_version: read back what we wrote.
            self._data_version = -1
            self._reload()

    def _id_of(self, db: sqlite3.Connection, name: str) -> int:
        row = db.execute("SELECT id FROM accounts WHERE name = ?", (name.strip(),)).fetchone()
        if row is None:
            raise AccountNotFoundError(f"no account named {name.strip()!r}")
        return int(row[0])

    def create(self, name: str) -> tuple[Account, str]:
        """A new account and its key (the only time the key is seen)."""
        name = _check_name(name)
        key = new_key()
        with self._writing() as db:
            (count,) = db.execute("SELECT COUNT(*) FROM accounts").fetchone()
            if count >= MAX_ACCOUNTS:
                raise AccountError(f"this server already has {MAX_ACCOUNTS} accounts")
            if db.execute("SELECT 1 FROM accounts WHERE name = ?", (name,)).fetchone():
                raise AccountError(f"there is already an account named {name!r}")
            db.execute(
                "INSERT INTO accounts (name, key_hash, key_hint, created_at) VALUES (?, ?, ?, ?)",
                (name, key_hash(key), key[:8], _text(self._now())),
            )
        return self.get(name), key

    def get(self, name: str) -> Account:
        wanted = name.strip().casefold()
        for account in self.accounts():
            if account.name.casefold() == wanted:
                return account
        raise AccountNotFoundError(f"no account named {name.strip()!r}")

    def rotate(self, name: str) -> tuple[Account, str]:
        """A new key for the account; the old one stops working at once."""
        key = new_key()
        with self._writing() as db:
            account_id = self._id_of(db, name)
            db.execute(
                "UPDATE accounts SET key_hash = ?, key_hint = ? WHERE id = ?",
                (key_hash(key), key[:8], account_id),
            )
        return self.get(name), key

    def set_disabled(self, name: str, disabled: bool) -> Account:
        with self._writing() as db:
            account_id = self._id_of(db, name)
            db.execute(
                "UPDATE accounts SET disabled_at = ? WHERE id = ?",
                (_text(self._now()) if disabled else None, account_id),
            )
        return self.get(name)

    def delete(self, name: str) -> None:
        with self._writing() as db:
            account_id = self._id_of(db, name)
            db.execute("DELETE FROM accounts WHERE id = ?", (account_id,))
