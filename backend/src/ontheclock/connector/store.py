"""The apps connected to an account, and their tokens, in one SQLite file.

``connector.sqlite3`` sits beside the accounts file. Only **hashes** of tokens are kept
(a token is 256 random bits, so a plain SHA-256 is enough), so reading the file gives no
access. The signed-in person's Sleeper username (if they gave one on the consent page) is
sealed with the data key, bound to its account; without a data key it is not kept.

* An **access token** (``otm_...``) lasts an hour and opens ``/mcp`` only. A **refresh
  token** (``otmr_...``) lasts 30 days and is replaced every time it is used.
* A refresh token used a second time ends the **whole connection**: that is what a stolen
  and a real copy both being used looks like. The one exception is the same token sent
  twice within :data:`REFRESH_GRACE_SECONDS` (an app retrying, or two requests racing):
  the second is answered with a new pair too, and both new refresh tokens work; nobody is
  signed out for a normal race.
* Bounded: :data:`MAX_CONNECTIONS_PER_ACCOUNT` (the least recently used goes first),
  :data:`MAX_TOKEN_ROWS` rows and :data:`MAX_FILE_BYTES` in all (a new connection is
  refused past those), expired rows removed as it goes.
"""

from __future__ import annotations

import contextlib
import hashlib
import re
import secrets
import sqlite3
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from ontheclock.damaged import verify
from ontheclock.sealing import DataKey, SealError
from ontheclock.sqlite_erase import erase_deleted, erase_earlier

CONNECTOR_FILE = "connector.sqlite3"
ACCESS_PREFIX = "otm_"
REFRESH_PREFIX = "otmr_"
TOKEN_BYTES = 32
ACCESS_SECONDS = 3600
REFRESH_SECONDS = 30 * 24 * 3600
REFRESH_GRACE_SECONDS = 10.0
MAX_CONNECTIONS_PER_ACCOUNT = 10
MAX_TOKEN_ROWS = 5000
MAX_FILE_BYTES = 10_000_000
KEPT_REFRESH_ROWS = 8
"""Refresh tokens kept per connection, used ones included (a used one is how a copy that
is used later is noticed)."""
SEEN_EVERY_SECONDS = 60.0
BUSY_TIMEOUT_MS = 2000
MAX_SLEEPER_NAME = 40
TAG_LENGTH = 11
MAX_ID = 2**62
_TOKEN = re.compile(r"otmr?_[A-Za-z0-9_-]{43}")
_SLEEPER_NAME = re.compile(r"[A-Za-z0-9_]{1,40}")

_SCHEMA = """
CREATE TABLE IF NOT EXISTS connections (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    account INTEGER NOT NULL,
    client_id TEXT NOT NULL,
    label TEXT NOT NULL,
    resource TEXT NOT NULL,
    scope TEXT NOT NULL,
    created REAL NOT NULL,
    last_used REAL NOT NULL,
    tag TEXT NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS connections_account ON connections (account);
CREATE TABLE IF NOT EXISTS tokens (
    hash TEXT PRIMARY KEY,
    connection INTEGER NOT NULL,
    kind TEXT NOT NULL,
    generation INTEGER NOT NULL,
    expires REAL NOT NULL,
    used REAL
);
CREATE INDEX IF NOT EXISTS tokens_connection ON tokens (connection);
CREATE TABLE IF NOT EXISTS settings (
    account INTEGER PRIMARY KEY,
    sleeper TEXT NOT NULL
);
"""


class RefusedError(Exception):
    """A request the store won't do. ``code`` is an OAuth error name."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


@dataclass(frozen=True)
class Connection:
    id: int
    account: int
    client_id: str
    label: str
    resource: str
    scope: str
    created: float
    last_used: float


@dataclass(frozen=True)
class Pair:
    """A new access token and refresh token (the only time either is seen in full)."""

    access: str
    refresh: str
    expires_in: int
    scope: str
    connection: int


def looks_like_token(text: str) -> bool:
    return len(text) <= 64 and _TOKEN.fullmatch(text) is not None


def digest(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def valid_sleeper_name(name: str) -> bool:
    return _SLEEPER_NAME.fullmatch(name) is not None


def _new_token(prefix: str, tag: str = "") -> str:
    """A token: 256 random bits, of which a refresh token's first :data:`TAG_LENGTH`
    characters are its connection's own tag (the same in every refresh token of one
    connection, so a token whose row is gone is still known for whose it was)."""
    if not tag:
        return prefix + secrets.token_urlsafe(TOKEN_BYTES)
    return prefix + tag + secrets.token_urlsafe(TOKEN_BYTES)[: 43 - len(tag)]


def _tag_of(token: str) -> str:
    return token[len(REFRESH_PREFIX) : len(REFRESH_PREFIX) + TAG_LENGTH]


class ConnectorStore:
    """Safe to call from any thread."""

    def __init__(
        self,
        path: Path | None = None,
        key: DataKey | None = None,
        *,
        now: Callable[[], float] = time.time,
        max_connections: int = MAX_CONNECTIONS_PER_ACCOUNT,
        max_rows: int = MAX_TOKEN_ROWS,
        max_file_bytes: int = MAX_FILE_BYTES,
    ) -> None:
        self._key = key
        self._now = now
        self._path = path
        self._max_connections = max_connections
        self._max_rows = max_rows
        self._max_file_bytes = max_file_bytes
        self._lock = threading.Lock()
        if path is not None:
            path.parent.mkdir(parents=True, exist_ok=True)
        self._db = sqlite3.connect(
            str(path) if path is not None else ":memory:",
            check_same_thread=False,
            isolation_level=None,
        )
        try:
            self._db.execute(f"PRAGMA busy_timeout={BUSY_TIMEOUT_MS}")
            verify(self._db)  # junk or a cut-short file raises sqlite3.DatabaseError here
            erase_deleted(self._db)
            self._db.executescript(_SCHEMA)
            erase_earlier(self._db)
        except BaseException:
            self._db.close()
            raise
        self._expire()

    def close(self) -> None:
        with self._lock:
            self._db.close()

    @property
    def can_keep_username(self) -> bool:
        return self._key is not None

    # ---------------------------------------------------------------- helpers

    def _begin(self) -> None:
        self._db.execute("BEGIN IMMEDIATE")

    def _expire(self) -> None:
        """Remove tokens past their time, and connections left with none."""
        with self._lock:
            self._begin()
            try:
                self._db.execute("DELETE FROM tokens WHERE expires <= ?", (self._now(),))
                self._db.execute(
                    "DELETE FROM connections WHERE id NOT IN (SELECT connection FROM tokens)"
                    " AND created <= ?",
                    (self._now() - ACCESS_SECONDS,),
                )
                self._db.execute("COMMIT")
            except BaseException:
                if self._db.in_transaction:
                    self._db.execute("ROLLBACK")
                raise

    def _issue(self, connection: int, generation: int, now: float, scope: str, tag: str) -> Pair:
        access, refresh = _new_token(ACCESS_PREFIX), _new_token(REFRESH_PREFIX, tag)
        self._db.execute(
            "INSERT INTO tokens (hash, connection, kind, generation, expires) VALUES (?,?,?,?,?)",
            (digest(access), connection, "a", generation, now + ACCESS_SECONDS),
        )
        self._db.execute(
            "INSERT INTO tokens (hash, connection, kind, generation, expires) VALUES (?,?,?,?,?)",
            (digest(refresh), connection, "r", generation, now + REFRESH_SECONDS),
        )
        # Keep the newest few refresh tokens (used ones too) and drop the rest; drop
        # access tokens an earlier refresh issued once they have been replaced twice.
        self._db.execute(
            "DELETE FROM tokens WHERE connection = ? AND kind = 'r' AND hash NOT IN ("
            " SELECT hash FROM tokens WHERE connection = ? AND kind = 'r'"
            " ORDER BY generation DESC, rowid DESC LIMIT ?)",
            (connection, connection, KEPT_REFRESH_ROWS),
        )
        self._db.execute(
            "DELETE FROM tokens WHERE connection = ? AND kind = 'a' AND hash NOT IN ("
            " SELECT hash FROM tokens WHERE connection = ? AND kind = 'a'"
            " ORDER BY rowid DESC LIMIT 4)",
            (connection, connection),
        )
        return Pair(access, refresh, ACCESS_SECONDS, scope, connection)

    def _file_bytes(self) -> int:
        if self._path is None:
            return 0
        total = 0
        for suffix in ("", "-wal"):
            try:
                total += self._path.with_name(self._path.name + suffix).stat().st_size
            except OSError:
                continue
        return total

    def _end(self, connection: int) -> None:
        self._db.execute("DELETE FROM tokens WHERE connection = ?", (connection,))
        self._db.execute("DELETE FROM connections WHERE id = ?", (connection,))

    # ------------------------------------------------------------ connections

    def start(self, account: int, client_id: str, label: str, resource: str, scope: str) -> Pair:
        """A new connection for ``account``: its first pair of tokens."""
        self._expire()
        with self._lock:
            now = self._now()
            self._begin()
            try:
                rows = self._db.execute("SELECT COUNT(*) FROM tokens").fetchone()[0]
                if rows >= self._max_rows or self._file_bytes() >= self._max_file_bytes:
                    raise RefusedError(
                        "temporarily_unavailable", "Too many connections are kept right now."
                    )
                older = self._db.execute(
                    "SELECT id FROM connections WHERE account = ? ORDER BY last_used DESC, id DESC",
                    (account,),
                ).fetchall()
                for (old,) in older[self._max_connections - 1 :]:
                    self._end(old)
                tag = secrets.token_urlsafe(TAG_LENGTH)[:TAG_LENGTH]
                cursor = self._db.execute(
                    "INSERT INTO connections (account, client_id, label, resource, scope,"
                    " created, last_used, tag) VALUES (?,?,?,?,?,?,?,?)",
                    (account, client_id, label, resource, scope, now, now, tag),
                )
                pair = self._issue(int(cursor.lastrowid or 0), 1, now, scope, tag)
                self._db.execute("COMMIT")
            except BaseException:
                if self._db.in_transaction:
                    self._db.execute("ROLLBACK")
                raise
        return pair

    def _connection(self, connection: int) -> Connection | None:
        row = self._db.execute(
            "SELECT id, account, client_id, label, resource, scope, created, last_used"
            " FROM connections WHERE id = ?",
            (connection,),
        ).fetchone()
        return None if row is None else Connection(*row)

    def verify_access(self, token: str) -> Connection | None:
        """The connection an access token belongs to, or ``None`` (unknown, expired or
        ended). Notes the use at most once a minute."""
        if not looks_like_token(token) or not token.startswith(ACCESS_PREFIX):
            return None
        with self._lock:
            now = self._now()
            row = self._db.execute(
                "SELECT connection FROM tokens WHERE hash = ? AND kind = 'a' AND expires > ?",
                (digest(token), now),
            ).fetchone()
            if row is None:
                return None
            found = self._connection(row[0])
            if found is None:
                return None
            if now - found.last_used >= SEEN_EVERY_SECONDS:
                with contextlib.suppress(sqlite3.Error):  # bookkeeping only
                    self._db.execute(
                        "UPDATE connections SET last_used = ? WHERE id = ?", (now, found.id)
                    )
            return found

    def connection_of_access(self, token: str) -> Connection | None:
        """Like :meth:`verify_access`, without noting a use."""
        if not looks_like_token(token):
            return None
        with self._lock:
            row = self._db.execute(
                "SELECT connection FROM tokens WHERE hash = ? AND kind = 'a' AND expires > ?",
                (digest(token), self._now()),
            ).fetchone()
            return None if row is None else self._connection(row[0])

    def refresh(self, token: str, client_id: str) -> Pair:
        """Trade a refresh token for a new pair. Raises :class:`RefusedError`
        (``invalid_grant``) for a token that is unknown, expired, another client's, or
        used before (which also ends its connection)."""
        bad = RefusedError("invalid_grant", "That refresh token is not valid. Sign in again.")
        if not looks_like_token(token) or not token.startswith(REFRESH_PREFIX):
            raise bad
        with self._lock:
            now = self._now()
            self._begin()
            try:
                row = self._db.execute(
                    "SELECT connection, generation, expires, used FROM tokens"
                    " WHERE hash = ? AND kind = 'r'",
                    (digest(token),),
                ).fetchone()
                if row is None:
                    # No such row. If it carries a connection's tag it is one that was
                    # used and has since been dropped: a copy is in use, so end it.
                    owner = self._db.execute(
                        "SELECT id FROM connections WHERE tag = ?", (_tag_of(token),)
                    ).fetchone()
                    if owner is not None:
                        self._end(owner[0])
                        self._db.execute("COMMIT")
                    else:
                        self._db.execute("ROLLBACK")
                    raise bad
                found = self._connection(row[0])
                if found is None or row[2] <= now or found.client_id != client_id:
                    self._db.execute("ROLLBACK")
                    raise bad
                used = row[3]
                if used is not None and now - used > REFRESH_GRACE_SECONDS:
                    # A used token again, later than a retry: a copy has been taken.
                    self._end(found.id)
                    self._db.execute("COMMIT")
                    raise bad
                tag = self._db.execute(
                    "SELECT tag FROM connections WHERE id = ?", (found.id,)
                ).fetchone()[0]
                # This token and every other unused one of the same or an earlier
                # generation are used up now: a sibling (from a retry within the grace)
                # that is used later than a retry ends the connection.
                self._db.execute(
                    "UPDATE tokens SET used = ? WHERE connection = ? AND kind = 'r'"
                    " AND used IS NULL AND generation <= ?",
                    (now, found.id, row[1]),
                )
                pair = self._issue(found.id, row[1] + 1, now, found.scope, tag)
                self._db.execute(
                    "UPDATE connections SET last_used = ? WHERE id = ?", (now, found.id)
                )
                self._db.execute("COMMIT")
                return pair
            except RefusedError:
                raise
            except BaseException:
                if self._db.in_transaction:
                    self._db.execute("ROLLBACK")
                raise
        raise AssertionError("unreachable")  # pragma: no cover

    def revoke(self, token: str, client_id: str) -> bool:
        """End the connection a token of ``client_id`` belongs to. Whether one ended."""
        if not looks_like_token(token):
            return False
        with self._lock:
            row = self._db.execute(
                "SELECT connection FROM tokens WHERE hash = ?", (digest(token),)
            ).fetchone()
            found = None if row is None else self._connection(row[0])
            if found is None or found.client_id != client_id:
                return False
            self._begin()
            try:
                self._end(found.id)
                self._db.execute("COMMIT")
            except BaseException:
                if self._db.in_transaction:
                    self._db.execute("ROLLBACK")
                raise
        return True

    def connections_of(self, account: int) -> list[Connection]:
        with self._lock:
            rows = self._db.execute(
                "SELECT id, account, client_id, label, resource, scope, created, last_used"
                " FROM connections WHERE account = ? ORDER BY created DESC",
                (account,),
            ).fetchall()
        return [Connection(*row) for row in rows]

    def disconnect(self, account: int, connection: int) -> bool:
        """End one of ``account``'s connections (not anyone else's)."""
        if not 0 <= connection < MAX_ID:
            return False
        with self._lock:
            found = self._connection(connection)
            if found is None or found.account != account:
                return False
            self._begin()
            try:
                self._end(connection)
                self._db.execute("COMMIT")
            except BaseException:
                if self._db.in_transaction:
                    self._db.execute("ROLLBACK")
                raise
        return True

    def count(self, account: int) -> int:
        with self._lock:
            connections = self._db.execute(
                "SELECT COUNT(*) FROM connections WHERE account = ?", (account,)
            ).fetchone()[0]
            kept = self._db.execute(
                "SELECT COUNT(*) FROM settings WHERE account = ?", (account,)
            ).fetchone()[0]
        return int(connections) + int(kept)

    def forget(self, account: int) -> int:
        """Everything kept for ``account`` (its account was deleted): how many items."""
        gone = 0
        with self._lock:
            self._begin()
            try:
                for (connection,) in self._db.execute(
                    "SELECT id FROM connections WHERE account = ?", (account,)
                ).fetchall():
                    self._end(connection)
                    gone += 1
                gone += self._db.execute(
                    "DELETE FROM settings WHERE account = ?", (account,)
                ).rowcount
                self._db.execute("COMMIT")
            except BaseException:
                if self._db.in_transaction:
                    self._db.execute("ROLLBACK")
                raise
        return gone

    # --------------------------------------------------------- Sleeper username

    @staticmethod
    def _context(account: int) -> str:
        return f"connector-sleeper\n{account}"

    def set_sleeper(self, account: int, username: str | None) -> bool:
        """Keep (sealed) or clear the account's Sleeper username. ``False``: it can't be
        kept (no data key, or not a username)."""
        with self._lock:
            if username is None or username == "":
                self._db.execute("DELETE FROM settings WHERE account = ?", (account,))
                return True
            if self._key is None or not valid_sleeper_name(username):
                return False
            sealed = self._key.seal(username, self._context(account))
            self._db.execute(
                "INSERT INTO settings (account, sleeper) VALUES (?, ?)"
                " ON CONFLICT (account) DO UPDATE SET sleeper = excluded.sleeper",
                (account, sealed),
            )
        return True

    def sleeper(self, account: int) -> str | None:
        with self._lock:
            row = self._db.execute(
                "SELECT sleeper FROM settings WHERE account = ?", (account,)
            ).fetchone()
        if row is None or self._key is None:
            return None
        try:
            return self._key.open(row[0], self._context(account))
        except SealError:
            return None
