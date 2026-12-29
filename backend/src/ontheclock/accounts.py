"""User accounts: who may use a deployed server, each with a personal API key.

Accounts are **invite only** by default (``ONTHECLOCK_SIGNUP=invite``). The operator
creates one per person (``ontheclock admin accounts create <name>``, which calls the
server's admin API) and sends that person their key; nobody can sign themselves up.
The operator can open the door to anyone with a Google account
(``ONTHECLOCK_SIGNUP=open``, :meth:`AccountStore.admit_google`), up to a cap on accounts
and on new accounts per day; see "Who may sign in" below. Every per-client limit of the
server counts per account, so one person can't use up what everyone shares.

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

Accounts can also come from **Google sign-in** (:mod:`ontheclock.signin`): the server
lets in only emails on an allowlist the operator keeps (plus the operator's own,
``ONTHECLOCK_ADMIN_EMAILS``), and gives the browser or extension a **session** instead
of a key. Sessions are kept like keys:

* a session token is ``ots_`` and 43 random URL-safe characters; the database holds
  its SHA-256 only;
* it renews itself while it is used: it ends after :data:`SESSION_IDLE` without use, and
  in any case :data:`SESSION_MAX` after sign-in (then one click signs in again);
* it ends at once when the operator signs the account out, disables or deletes it, or
  takes its email off the allowlist. Open live channels re-check every few seconds.

Who may sign in with Google (:meth:`AccountStore.sign_in_check`, decided inside the same
transaction that makes the account, so two people can't both take the last place):

1. in an **open** store, an account that already exists (found by Google id, then by
   email) always gets in, unless it is disabled (the caller refuses that);
2. the operator's emails and the invite list, which skip both caps;
3. in an open store, anyone else, while there are fewer than ``max_accounts`` accounts
   (``full``) and fewer than ``new_per_day`` made by the open door since 00:00 UTC
   (``full_today``, counted from ``signup_days``, a date and a number kept in the file,
   which also counts accounts since deleted; a restart doesn't reset it);
4. otherwise ``not_invited``.

(``made_today`` comes between 2 and 3: the open door already made an account for this
Google user today, and it is gone. A keyed hash of their Google id is held in memory
only until 00:00 UTC, so one person uses one of the day's places however often they
delete and come back. The operator's emails and invitees are not held to it and are not
counted.)

Someone let in by the open door is put on the invite list too, so closing sign-up again
signs nobody out; deleting the account takes the entry off, as for anyone invited.

Nothing here logs a key or a session token, and :class:`Account` holds neither.

With a data key (``ONTHECLOCK_DATA_KEY``, :mod:`ontheclock.sealing`), **emails and
Google ids are sealed** in the file (security review L4): each with AES-256-GCM, bound
to its account (or to the invite list), so a copy of the volume alone doesn't name
anyone. They are opened into memory when the file is read, and every lookup by email or
Google id happens there, never in SQL; a change is checked against what is in memory
inside the write transaction, so two processes can't give one email to two accounts.
Plain values written before the key was set are sealed the next time the file opens
with it. Without the key, sealed values can't be read: those accounts still work by
key, but Google sign-in and invite-list changes are refused until the key is back, so
nothing is made twice.
"""

from __future__ import annotations

import contextlib
import hashlib
import hmac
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
from typing import Literal

from ontheclock.config import MAX_ACCOUNTS_LIMIT
from ontheclock.damaged import verify
from ontheclock.sealing import DataKey, SealError, is_sealed
from ontheclock.sqlite_erase import erase_deleted, erase_earlier, erase_log

log = logging.getLogger(__name__)

KEY_PREFIX = "otc_"
KEY_BYTES = 32
KEY_LENGTH = len(KEY_PREFIX) + 43
"""``secrets.token_urlsafe(32)`` is 43 characters."""
_KEY_PATTERN = re.compile(r"^otc_[A-Za-z0-9_-]{43}$")
NAME_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9 _.-]{0,39}$")
"""A label for the operator (``caleb``, ``Jake M``): 1-40 characters."""
MAX_ACCOUNTS = MAX_ACCOUNTS_LIMIT
"""No server keeps more accounts than this, whoever made them: a bound keeps memory and
listings small. The open sign-up's own cap (``max_accounts``) is at most this."""
DEFAULT_MAX_ACCOUNTS = 200
DEFAULT_NEW_PER_DAY = 50
SEEN_EVERY = timedelta(hours=1)
"""``last_seen_at`` is written at most this often per account."""
SCHEMA_VERSION = 2
SESSION_PREFIX = "ots_"
SESSION_LENGTH = len(SESSION_PREFIX) + 43
_SESSION_PATTERN = re.compile(r"^ots_[A-Za-z0-9_-]{43}$")
SESSION_IDLE = timedelta(days=30)
"""A session nobody has used for this long has ended."""
SESSION_MAX = timedelta(days=180)
"""No session lasts longer than this after its sign-in, used or not."""
SESSION_RENEW_EVERY = timedelta(hours=1)
"""A session's end is pushed back at most this often (one write an hour per session)."""
MAX_SESSIONS_PER_ACCOUNT = 10
"""Signed-in browsers and extensions per account; a new sign-in past this ends the
oldest."""
MAX_ALLOWED_EMAILS = 2 * MAX_ACCOUNTS_LIMIT
EMAIL_PATTERN = re.compile(r"^[^@\s]{1,64}@[A-Za-z0-9.-]{1,190}\.[A-Za-z]{2,24}$")
GOOGLE_KEY_HINT = "google"
"""The key hint of an account made by Google sign-in. Such an account has a key no one
has ever seen (the column can't be empty); the operator can still rotate it to hand
out a real one."""
BUSY_TIMEOUT_MS = 5000
"""How long a change waits for another process's write to finish."""
SEEN_WRITE_TIMEOUT_MS = 50
"""How long the ``last_seen_at`` bookkeeping write may wait for another writer. It is
best-effort: a key is never refused because it couldn't be written."""

_SCHEMA = """
CREATE TABLE IF NOT EXISTS file_id (
    one INTEGER PRIMARY KEY CHECK (one = 1),
    id TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS not_given (
    above INTEGER PRIMARY KEY,
    up_to INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS signup_days (
    day TEXT PRIMARY KEY,
    made INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS saved_leagues (
    account_id INTEGER PRIMARY KEY,
    choice TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS draft_readings (
    account_id INTEGER NOT NULL,
    platform TEXT NOT NULL,
    at TEXT NOT NULL,
    picks INTEGER NOT NULL,
    PRIMARY KEY (account_id, platform)
);
CREATE TABLE IF NOT EXISTS account_features (
    account_id INTEGER NOT NULL,
    feature TEXT NOT NULL,
    added_at TEXT NOT NULL,
    PRIMARY KEY (account_id, feature)
);
CREATE TABLE IF NOT EXISTS open_accounts (
    account_id INTEGER PRIMARY KEY
);
CREATE TABLE IF NOT EXISTS extension_used (
    account_id INTEGER PRIMARY KEY,
    at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS account_deliveries (
    account_id INTEGER PRIMARY KEY,
    at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS unused_watch (
    account_id INTEGER PRIMARY KEY,
    checks INTEGER NOT NULL,
    warned INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS unused_state (
    one INTEGER PRIMARY KEY CHECK (one = 1),
    since TEXT NOT NULL,
    last_run TEXT NOT NULL
);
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

_SCHEMA_2 = """
ALTER TABLE accounts ADD COLUMN email TEXT;
ALTER TABLE accounts ADD COLUMN google_sub TEXT;
CREATE UNIQUE INDEX IF NOT EXISTS accounts_google_sub
    ON accounts (google_sub) WHERE google_sub IS NOT NULL;
CREATE UNIQUE INDEX IF NOT EXISTS accounts_email
    ON accounts (email COLLATE NOCASE) WHERE email IS NOT NULL;
CREATE TABLE IF NOT EXISTS sessions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    token_hash TEXT NOT NULL UNIQUE,
    account_id INTEGER NOT NULL,
    kind TEXT NOT NULL,
    created_at TEXT NOT NULL,
    expires_at TEXT NOT NULL,
    renewed_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS sessions_account ON sessions (account_id);
CREATE TABLE IF NOT EXISTS allowed_emails (
    email TEXT PRIMARY KEY COLLATE NOCASE,
    added_at TEXT NOT NULL
);
"""


class AccountError(ValueError):
    """A request to change accounts that can't be done; the message says why."""


SignInCheck = Literal["allowed", "not_invited", "full", "full_today", "made_today"]
"""Whether an email may sign in now; see :meth:`AccountStore.sign_in_check`."""


class SignInRefusedError(AccountError):
    """:meth:`AccountStore.admit_google` refused: ``reason`` is the check's answer."""

    def __init__(self, reason: SignInCheck) -> None:
        super().__init__(f"sign-in refused: {reason}")
        self.reason = reason


@dataclass(frozen=True)
class SignupStats:
    """Numbers about accounts and the open door; no names or emails."""

    open: bool
    accounts: int
    max_accounts: int
    new_today: int
    new_per_day: int
    seen_7_days: int

    @property
    def state(self) -> Literal["invite", "open", "full"]:
        if not self.open:
            return "invite"
        full = self.accounts >= self.max_accounts or self.new_today >= self.new_per_day
        return "full" if full else "open"


class AccountNotFoundError(AccountError):
    pass


class OtherAccountsFileError(AccountError):
    """A list of deleted accounts was saved from another accounts file than this one."""


class CannotJudgeError(AccountError):
    """The store can't tell which accounts may be removed as unused, so none may."""


def _aware(text: str | None) -> datetime | None:
    """A stored time; raises for one without a time zone (it can't be compared)."""
    moment = _time(text)
    if moment is not None and moment.tzinfo is None:
        raise ValueError("a stored time has no time zone")
    return moment


@dataclass(frozen=True)
class Account:
    id: int
    name: str
    key_hint: str
    """The key's first characters (``otc_AbCd``), so the operator can tell keys apart."""
    created_at: datetime
    disabled_at: datetime | None = None
    last_seen_at: datetime | None = None
    email: str | None = None
    """Set for an account made by Google sign-in (always lower case)."""

    @property
    def disabled(self) -> bool:
        return self.disabled_at is not None


SessionKind = Literal["web", "extension"]


@dataclass(frozen=True)
class Session:
    """A signed-in browser or extension. Holds no token."""

    id: int
    account_id: int
    kind: str
    created_at: datetime
    expires_at: datetime
    renewed_at: datetime


@dataclass(frozen=True)
class DeletedNumbers:
    """The numbers of an accounts file's deleted accounts, as saved before a copy of the
    disk is put back (:meth:`AccountStore.deleted_numbers`)."""

    file_id: str
    issued: int
    """The highest number the file had given out."""
    saved_at: datetime
    numbers: list[int]


@dataclass(frozen=True)
class DeletedAccount:
    """What deleting one's own account removed from the accounts file."""

    sessions: int
    """Signed-in browsers and extensions ended."""
    invite_removed: bool
    """Whether the account's email was taken off the invite list."""


@dataclass(frozen=True)
class AllowedEmail:
    email: str
    added_at: datetime
    open_door: bool = False
    """Written by the server when open sign-up let this person in, not by the owner.
    (Entries the owner or an older server wrote have no mark.)"""


def new_key() -> str:
    return KEY_PREFIX + secrets.token_urlsafe(KEY_BYTES)


def new_session_token() -> str:
    return SESSION_PREFIX + secrets.token_urlsafe(KEY_BYTES)


def looks_like_session(text: str) -> bool:
    return len(text) == SESSION_LENGTH and _SESSION_PATTERN.match(text) is not None


def normal_email(email: str) -> str:
    """An email as it is compared and kept: trimmed, lower case. Raises
    :class:`AccountError` if it doesn't look like an email."""
    email = email.strip().lower()
    if len(email) > 254 or not EMAIL_PATTERN.match(email):
        raise AccountError(f"{email[:60]!r} is not an email address")
    return email


def name_from_email(email: str) -> str:
    """A readable account name from an email's first part (``jake.m`` from
    ``Jake.M@gmail.com``), always one :data:`NAME_PATTERN` accepts."""
    local = re.sub(r"[^A-Za-z0-9_.-]", "", email.split("@", 1)[0])[:32]
    local = local.lstrip("_.-")
    return local or "user"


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


_OPEN_DOOR = "open"
"""``allowed_emails.source`` of an entry the open sign-up wrote (the column is NULL for
the owner's own). Added without a new schema version, so an older server still opens
the file: it never reads or writes the column."""
_ALLOWED_CONTEXT = "accounts:invite-list"
"""What a sealed invite-list email is bound to (its rowid may change on VACUUM)."""


@dataclass(frozen=True)
class UnreadableDropped:
    """What :meth:`AccountStore.drop_unreadable` forgot: counts only."""

    emails: int
    google_ids: int
    invites: int


def _email_context(account_id: int) -> str:
    return f"accounts:{account_id}:email"


def _league_context(account_id: int) -> str:
    return f"account-league:{account_id}"


_ACCOUNT_TABLES = (
    "account_features",
    "open_accounts",
    "account_deliveries",
    "unused_watch",
    "saved_leagues",
    "draft_readings",
    "extension_used",
)
"""This file's tables with a row per account, but for the sessions."""


def _google_context(account_id: int) -> str:
    return f"accounts:{account_id}:google"


class AccountStore:
    """The accounts in one SQLite file. Safe to call from any thread."""

    def __init__(
        self,
        path: Path,
        *,
        now: Callable[[], datetime] | None = None,
        always_allowed: frozenset[str] = frozenset(),
        key: DataKey | None = None,
        first_number: int = 0,
        signup_open: bool = False,
        max_accounts: int = DEFAULT_MAX_ACCOUNTS,
        new_per_day: int = DEFAULT_NEW_PER_DAY,
    ) -> None:
        """``first_number``: the highest account number already used in files beside this
        one; new accounts are numbered above it, never below what the file gave (#860).
        ``always_allowed``: emails that may sign in without being on the allowlist
        (the operator's own, ``ONTHECLOCK_ADMIN_EMAILS``), in lower case. ``key``: seal
        emails and Google ids (and seal plain ones written before it was set).
        ``signup_open``, ``max_accounts``, ``new_per_day``: the open door and its caps."""
        self.path = path
        self.signup_open = signup_open
        self._made_key = secrets.token_bytes(32)
        self._made: set[bytes] = set()
        self._made_day = ""
        self.max_accounts = min(max_accounts, MAX_ACCOUNTS)
        self.new_per_day = new_per_day
        self._key = key
        self._now = now or (lambda: datetime.now(UTC))
        self.always_allowed = frozenset(email.strip().lower() for email in always_allowed)
        self._lock = threading.Lock()
        path.parent.mkdir(parents=True, exist_ok=True)
        self._db = sqlite3.connect(path, check_same_thread=False, isolation_level=None)
        try:
            verify(self._db)  # junk or a cut-short file raises sqlite3.DatabaseError here
            self._db.execute("PRAGMA journal_mode=WAL")
            erase_deleted(self._db)  # a deleted account leaves no bytes behind
            self._db.execute(f"PRAGMA busy_timeout={BUSY_TIMEOUT_MS}")
            version = self._db.execute("PRAGMA user_version").fetchone()[0]
            if version > SCHEMA_VERSION:
                raise RuntimeError(
                    f"{path} was written by a newer Handcuff (schema {version}); upgrade the server"
                )
            self._db.executescript(_SCHEMA)
            self._migrate()
            self._drop_leagues_left_behind()
            self._start_numbers_at(first_number)
            self.file_id = self._read_file_id()
            """A random id of this accounts file, made once. A lost or moved-aside file
            gets another, so the PC's copy can tell a rebuilt server, where account
            numbers may be given out again, from a deleted account (#1296). It says
            nothing about anyone."""
            erase_earlier(self._db)
        except BaseException:
            self._db.close()
            raise
        self._by_hash: dict[str, Account] = {}
        self._by_id: dict[int, Account] = {}
        self._sessions: dict[str, Session] = {}
        self._allowed: dict[str, AllowedEmail] = {}
        self._allowed_rows: dict[str, int] = {}
        """Invite-list email -> its rowid (the column holds it sealed)."""
        self._id_by_email: dict[str, int] = {}
        self._id_by_google: dict[str, int] = {}
        self._google_ids: set[int] = set()
        """Accounts with a Google id."""
        self.unreadable = 0
        """Sealed values this store can't open (no key, or another key)."""
        self._data_version = -1
        self._reload()
        if key is not None:
            self._seal_plain()
        if self.unreadable:
            log.error(
                "%d sealed emails or Google ids can't be opened (ONTHECLOCK_DATA_KEY is "
                "missing or different); Google sign-in is off until it is back",
                self.unreadable,
            )

    def _migrate(self) -> None:
        """Bring the file to :data:`SCHEMA_VERSION`, once, even with another process
        opening it at the same moment (the version is read again inside the write)."""
        self._db.execute("BEGIN IMMEDIATE")
        try:
            version = self._db.execute("PRAGMA user_version").fetchone()[0]
            if version < 2:
                for statement in _SCHEMA_2.split(";"):
                    if statement.strip():
                        self._db.execute(statement)
            columns = {row[1] for row in self._db.execute("PRAGMA table_info(allowed_emails)")}
            if "source" not in columns:
                self._db.execute("ALTER TABLE allowed_emails ADD COLUMN source TEXT")
            self._db.execute(f"PRAGMA user_version={SCHEMA_VERSION}")
        except BaseException:
            self._db.execute("ROLLBACK")
            raise
        self._db.execute("COMMIT")

    def _drop_leagues_left_behind(self) -> None:
        """A server from before the followed league or the draft readings doesn't know
        their tables, so an account deleted there left its rows behind. They go when the
        file is next opened."""
        for table in ("saved_leagues", "draft_readings"):
            self._db.execute(
                f"DELETE FROM {table} WHERE account_id NOT IN (SELECT id FROM accounts)"  # noqa: S608
            )

    def _start_numbers_at(self, floor: int) -> None:
        """Make the next new account's number higher than ``floor`` (never lowers it).
        The numbers passed over are noted: another accounts file gave them out, so this
        one can't say that their accounts were deleted (:meth:`gone`)."""
        if floor <= 0:
            return
        self._db.execute("BEGIN IMMEDIATE")
        try:
            held = self._db.execute("SELECT seq FROM sqlite_sequence WHERE name='accounts'")
            row = held.fetchone()
            top = 0 if row is None else row[0]
            if top < floor:
                self._db.execute("INSERT OR REPLACE INTO not_given VALUES (?, ?)", (top, floor))
            if row is None:
                self._db.execute(
                    "INSERT INTO sqlite_sequence (name, seq) VALUES ('accounts', ?)", (floor,)
                )
            elif row[0] < floor:
                self._db.execute(
                    "UPDATE sqlite_sequence SET seq = ? WHERE name='accounts'", (floor,)
                )
        except BaseException:
            self._db.execute("ROLLBACK")
            raise
        self._db.execute("COMMIT")

    def _read_file_id(self) -> str:
        """The file's id, made if it has none. Two processes opening at once agree."""
        self._db.execute(
            "INSERT OR IGNORE INTO file_id (one, id) VALUES (1, ?)", (secrets.token_hex(16),)
        )
        return str(self._db.execute("SELECT id FROM file_id").fetchone()[0])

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
            "SELECT id, name, key_hash, key_hint, created_at, disabled_at, last_seen_at, "
            "email, google_sub FROM accounts"
        ).fetchall()
        self.unreadable = 0
        emails = {row[0]: self._open(row[7], _email_context(row[0])) for row in rows}
        googles = {row[0]: self._open(row[8], _google_context(row[0])) for row in rows}
        self._id_by_email = {email: id_ for id_, email in emails.items() if email is not None}
        self._id_by_google = {sub: id_ for id_, sub in googles.items() if sub is not None}
        self._google_ids = {row[0] for row in rows if row[8] is not None}
        self._by_hash = {
            row[2]: Account(
                id=row[0],
                name=row[1],
                key_hint=row[3],
                created_at=datetime.fromisoformat(row[4]),
                disabled_at=_time(row[5]),
                last_seen_at=_time(row[6]),
                email=emails[row[0]],
            )
            for row in rows
        }
        self._by_id = {account.id: account for account in self._by_hash.values()}
        self._sessions = {
            row[1]: Session(
                id=row[0],
                account_id=row[2],
                kind=row[3],
                created_at=datetime.fromisoformat(row[4]),
                expires_at=datetime.fromisoformat(row[5]),
                renewed_at=datetime.fromisoformat(row[6]),
            )
            for row in self._db.execute(
                "SELECT id, token_hash, account_id, kind, created_at, expires_at, renewed_at "
                "FROM sessions"
            )
        }
        self._allowed = {}
        self._allowed_rows = {}
        for rowid, stored, added, source in self._db.execute(
            "SELECT rowid, email, added_at, source FROM allowed_emails"
        ):
            email = self._open(stored, _ALLOWED_CONTEXT)
            if email is not None:
                self._allowed[email] = AllowedEmail(
                    email, datetime.fromisoformat(added), open_door=source == _OPEN_DOOR
                )
                self._allowed_rows[email] = rowid
        self._data_version = version

    # ------------------------------------------------------------------ sealing

    def _seal(self, value: str, context: str) -> str:
        return value if self._key is None else self._key.seal(value, context)

    def _open(self, stored: str | None, context: str) -> str | None:
        """A stored email or Google id as text; ``None`` if there is none, or it is
        sealed and this store can't open it (counted in :attr:`unreadable`)."""
        if stored is None or not is_sealed(stored):
            return stored
        if self._key is not None:
            try:
                return self._key.open(stored, context)
            except SealError:
                pass
        self.unreadable += 1
        return None

    def _seal_plain(self) -> None:
        """Seal the emails and Google ids written before the key was set."""
        with self._writing() as db:
            rows = db.execute("SELECT id, email, google_sub FROM accounts").fetchall()
            for id_, email, sub in rows:
                for column, value, context in (
                    ("email", email, _email_context(id_)),
                    ("google_sub", sub, _google_context(id_)),
                ):
                    if value is not None and not is_sealed(value):
                        db.execute(
                            f"UPDATE accounts SET {column} = ? WHERE id = ?",  # noqa: S608
                            (self._seal(value, context), id_),
                        )
            for id_, choice in db.execute(
                "SELECT account_id, choice FROM saved_leagues"
            ).fetchall():
                if not is_sealed(choice):
                    db.execute(
                        "UPDATE saved_leagues SET choice = ? WHERE account_id = ?",
                        (self._seal(choice, _league_context(id_)), id_),
                    )
            for rowid, email in db.execute("SELECT rowid, email FROM allowed_emails").fetchall():
                if not is_sealed(email):
                    db.execute(
                        "UPDATE allowed_emails SET email = ? WHERE rowid = ?",
                        (self._seal(email, _ALLOWED_CONTEXT), rowid),
                    )
        self._erase_log()  # the plain ones are not to stay in the log

    def _openable(self, stored: str | None, context: str) -> bool:
        """Whether a stored value is plain or opens with this store's key."""
        if stored is None or not is_sealed(stored):
            return True
        if self._key is None:
            return False
        try:
            self._key.open(stored, context)
        except SealError:
            return False
        return True

    def drop_unreadable(self) -> UnreadableDropped:
        """For a data key that is lost for good: forget the emails and Google ids that
        can't be opened (their accounts keep working by key; their owners get a new
        account at their next Google sign-in) and the invite-list entries that can't
        (they must be added again). Counts only; nothing is logged but the counts."""
        emails = googles = invites = 0
        with self._writing() as db:
            for id_, email, sub in db.execute(
                "SELECT id, email, google_sub FROM accounts"
            ).fetchall():
                if not self._openable(email, _email_context(id_)):
                    db.execute("UPDATE accounts SET email = NULL WHERE id = ?", (id_,))
                    emails += 1
                if not self._openable(sub, _google_context(id_)):
                    db.execute("UPDATE accounts SET google_sub = NULL WHERE id = ?", (id_,))
                    googles += 1
            for rowid, email in db.execute("SELECT rowid, email FROM allowed_emails").fetchall():
                if not self._openable(email, _ALLOWED_CONTEXT):
                    db.execute("DELETE FROM allowed_emails WHERE rowid = ?", (rowid,))
                    invites += 1
        dropped = UnreadableDropped(emails, googles, invites)
        if emails or googles or invites:
            log.warning("dropped sign-in data that can't be opened: %s", dropped)
        return dropped

    def _require_readable(self) -> None:
        """Refuse a sign-in change while sealed values can't be read: it could give a
        person a second account or a second invite-list entry. Holds the lock."""
        if self.unreadable:
            raise AccountError(
                "sign-in data is sealed with a data key this server doesn't have; set "
                "ONTHECLOCK_DATA_KEY back to the key it was sealed with (or, if that key is "
                "lost for good: ontheclock admin accounts drop-unreadable)"
            )

    def authenticate(self, key: str) -> Account | None:
        """The enabled account this key (or session token) belongs to, or ``None``.
        Marks it seen, and pushes a session's end back."""
        if looks_like_session(key):
            return self._authenticate_session(key)
        if not looks_like_key(key):
            return None
        digest = key_hash(key)
        with self._lock:
            self._reload()
            account = self._by_hash.get(digest)
            if account is None or account.disabled:
                return None
            return self._seen(account)

    def _seen(self, account: Account) -> Account:
        """Note that ``account`` was just let in (at most once an hour). Holds the lock."""
        now = self._now()
        if account.last_seen_at is not None and now - account.last_seen_at < SEEN_EVERY:
            return account
        updated = replace(account, last_seen_at=now)
        # Tried once an hour, written or not.
        for digest, kept in self._by_hash.items():
            if kept.id == account.id:
                self._by_hash[digest] = updated
                break
        self._by_id[account.id] = updated
        self._best_effort(
            "UPDATE accounts SET last_seen_at = ? WHERE id = ?", (_text(now), account.id)
        )
        return updated

    def _best_effort(self, sql: str, values: tuple[object, ...]) -> None:
        """A bookkeeping write that never waits more than a moment for another writer
        and never fails the caller. Holds the lock."""
        try:
            self._db.execute(f"PRAGMA busy_timeout={SEEN_WRITE_TIMEOUT_MS}")
            self._db.execute(sql, values)
        except sqlite3.Error as exc:  # another process is writing: skip it
            log.warning("a bookkeeping write was skipped (%s)", type(exc).__name__)
        finally:
            with contextlib.suppress(sqlite3.Error):
                self._db.execute(f"PRAGMA busy_timeout={BUSY_TIMEOUT_MS}")

    def _session_account(self, session: Session | None, now: datetime) -> Account | None:
        """The account a session lets in now, or ``None``: it has ended, or its account
        is gone, disabled, or no longer allowed to sign in. Holds the lock (or reads
        what is in memory)."""
        if session is None or now >= session.expires_at:
            return None
        account = self._by_id.get(session.account_id)
        if account is None or account.disabled or account.email is None:
            return None
        if not self._may_sign_in(account.email):
            return None
        return account

    def _authenticate_session(self, token: str) -> Account | None:
        digest = key_hash(token)
        with self._lock:
            self._reload()
            session = self._sessions.get(digest)
            now = self._now()
            account = self._session_account(session, now)
            if account is None or session is None:
                return None
            if now - session.renewed_at >= SESSION_RENEW_EVERY:
                expires = min(now + SESSION_IDLE, session.created_at + SESSION_MAX)
                self._sessions[digest] = replace(session, expires_at=expires, renewed_at=now)
                self._best_effort(
                    "UPDATE sessions SET expires_at = ?, renewed_at = ? WHERE id = ?",
                    (_text(expires), _text(now), session.id),
                )
            return self._seen(account)

    def session_for(self, token: str) -> Session | None:
        """The live session of this token (no renewal, no bookkeeping), or ``None``."""
        if not looks_like_session(token):
            return None
        digest = key_hash(token)
        with self._lock:
            self._reload()
            session = self._sessions.get(digest)
            if self._session_account(session, self._now()) is None:
                return None
            return session

    def account_by_id(self, account_id: int) -> Account | None:
        with self._lock:
            self._reload()
            return self._by_id.get(account_id)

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
        if account is not None:
            return not account.disabled
        return self._session_account(self._sessions.get(digest), self._now()) is not None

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
            self._db.execute("BEGIN IMMEDIATE")
            try:
                # Read inside the transaction: checks against memory then see every
                # other process's last write, and none can come in before ours.
                self._reload()
                yield self._db
            except BaseException:
                self._db.execute("ROLLBACK")
                raise
            self._db.execute("COMMIT")
            # Our own commits don't move data_version: read back what we wrote.
            self._data_version = -1
            self._reload()

    def _erase_log(self) -> None:
        """No older copy of what was just deleted or sealed stays in the log file."""
        with self._lock:
            erase_log(self._db)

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
        """Disabling also signs the account out everywhere (its sessions would stop
        working anyway; this makes enabling it again not bring them back)."""
        with self._writing() as db:
            account_id = self._id_of(db, name)
            if disabled:
                db.execute("DELETE FROM sessions WHERE account_id = ?", (account_id,))
            db.execute(
                "UPDATE accounts SET disabled_at = ? WHERE id = ?",
                (_text(self._now()) if disabled else None, account_id),
            )
        return self.get(name)

    def has_feature(self, account_id: int, feature: str) -> bool:
        """Whether the operator ticked ``feature`` for this account. Read from the file at
        each call, so taking it off works on the account's next request."""
        with self._lock:
            row = self._db.execute(
                "SELECT 1 FROM account_features WHERE account_id = ? AND feature = ?",
                (account_id, feature),
            ).fetchone()
        return row is not None

    def features_of(self, account_ids: list[int]) -> dict[int, frozenset[str]]:
        """What is ticked for each of these accounts (none: an empty set)."""
        found: dict[int, set[str]] = {account_id: set() for account_id in account_ids}
        with self._lock:
            for start in range(0, len(account_ids), 500):
                chunk = account_ids[start : start + 500]
                marks = ",".join("?" * len(chunk))
                for account_id, feature in self._db.execute(
                    f"SELECT account_id, feature FROM account_features "  # noqa: S608
                    f"WHERE account_id IN ({marks})",
                    chunk,
                ):
                    found[account_id].add(feature)
        return {account_id: frozenset(names) for account_id, names in found.items()}

    def set_feature(self, name: str, feature: str, on: bool) -> None:
        """Tick or untick ``feature`` for the account called ``name``. The caller checks
        that the feature exists and may be chosen; this only keeps the row."""
        with self._writing() as db:
            account_id = self._id_of(db, name)
            if on:
                db.execute(
                    "INSERT OR IGNORE INTO account_features (account_id, feature, added_at) "
                    "VALUES (?, ?, ?)",
                    (account_id, feature, _text(self._now())),
                )
            else:
                db.execute(
                    "DELETE FROM account_features WHERE account_id = ? AND feature = ?",
                    (account_id, feature),
                )
        if not on:
            self._erase_log()

    def saved_league(self, account_id: int) -> str | None:
        """The league choice kept for this account (:mod:`ontheclock.saved_league`), or
        ``None``: nothing kept, or sealed with a key this server doesn't have."""
        with self._lock:
            row = self._db.execute(
                "SELECT choice FROM saved_leagues WHERE account_id = ?", (account_id,)
            ).fetchone()
        if row is None:
            return None
        stored: str = row[0]
        if not is_sealed(stored):
            return stored
        if self._key is None:
            return None
        try:
            return self._key.open(stored, _league_context(account_id))
        except SealError:
            return None

    def save_league(self, account_id: int, choice: str) -> None:
        """Keep ``choice`` (sealed with a data key) for an account that still exists.

        Nothing held in memory changes, so the accounts aren't read again as after
        :meth:`_writing`, and a choice already kept isn't written again: a person may
        pick a league as often as they like, however many accounts there are."""
        if self.saved_league(account_id) == choice:
            return
        sealed = self._seal(choice, _league_context(account_id))
        with self._lock:  # one statement, so it is whole or not at all
            self._db.execute(
                "INSERT OR REPLACE INTO saved_leagues (account_id, choice) "
                "SELECT id, ? FROM accounts WHERE id = ?",
                (sealed, account_id),
            )

    def forget_saved_league(self, account_id: int) -> int:
        with self._writing() as db:
            gone = db.execute(
                "DELETE FROM saved_leagues WHERE account_id = ?", (account_id,)
            ).rowcount
        if gone:
            self._erase_log()
        return gone

    def save_draft_reading(
        self, account_id: int, platform: str, at: datetime, picks: int, *, oldest: datetime
    ) -> None:
        """Keep the newest reading of a draft room for an account that still exists
        (:mod:`ontheclock.draft_readings`), and drop every reading from before
        ``oldest``. Nothing held in memory changes."""
        with self._lock:
            self._db.execute("DELETE FROM draft_readings WHERE at < ?", (_text(oldest),))
            self._db.execute(
                "INSERT OR REPLACE INTO draft_readings (account_id, platform, at, picks) "
                "SELECT id, ?, ?, ? FROM accounts WHERE id = ?",
                (platform, _text(at), picks, account_id),
            )

    def prune_draft_readings(self, oldest: datetime) -> int:
        """Delete every account's readings from before ``oldest``."""
        with self._writing() as db:
            gone = db.execute("DELETE FROM draft_readings WHERE at < ?", (_text(oldest),)).rowcount
        if gone:
            self._erase_log()
        return gone

    def draft_readings(self, account_id: int) -> list[tuple[str, str, int]]:
        """``(platform, at, picks)`` for each platform read for this account."""
        with self._lock:
            return self._db.execute(
                "SELECT platform, at, picks FROM draft_readings WHERE account_id = ?",
                (account_id,),
            ).fetchall()

    def forget_draft_readings(self, account_id: int) -> int:
        with self._writing() as db:
            gone = db.execute(
                "DELETE FROM draft_readings WHERE account_id = ?", (account_id,)
            ).rowcount
        if gone:
            self._erase_log()
        return gone

    def delete(self, name: str) -> None:
        """The operator deletes an account. An invite-list entry the owner wrote stays
        (that is theirs to change); one the open door wrote goes with the account, since
        the server made it and the admin page doesn't show it."""
        with self._writing() as db:
            account_id = self._id_of(db, name)
            account = self._by_id.get(account_id)
            if account is not None and account.email is not None:
                self._drop_open_door_entry(db, account.email)
            db.execute("DELETE FROM sessions WHERE account_id = ?", (account_id,))
            self._drop_account_rows(db, account_id)
        self._erase_log()

    def _drop_account_rows(self, db: sqlite3.Connection, account_id: int) -> None:
        """The account and every row of this file that is about it, but for sessions."""
        for table in _ACCOUNT_TABLES:
            db.execute(f"DELETE FROM {table} WHERE account_id = ?", (account_id,))  # noqa: S608
        db.execute("DELETE FROM accounts WHERE id = ?", (account_id,))

    def gone(self, held: set[int]) -> list[int]:
        """Of ``held`` and the numbers in this file's own tables, those this file gave out
        to an account that no longer exists. None at all from a file with no account."""
        with self._lock:
            issued = self._db.execute(
                "SELECT seq FROM sqlite_sequence WHERE name = 'accounts'"
            ).fetchone()
            living = {row[0] for row in self._db.execute("SELECT id FROM accounts")}
            own = {
                row[0]
                for table in _ACCOUNT_TABLES
                for row in self._db.execute(f"SELECT account_id FROM {table}")  # noqa: S608
            }
            others = self._db.execute("SELECT above, up_to FROM not_given").fetchall()
        if issued is None or not living:
            return []
        return sorted(
            n
            for n in held | own
            if 0 < n <= issued[0]
            and n not in living
            and not any(above < n <= up_to for above, up_to in others)
        )

    def deleted_numbers(self) -> DeletedNumbers:
        """Every number this file gave out to an account that no longer exists, with the
        file's id, its highest number and the time: what a restored copy of the disk
        needs to delete again (:meth:`repeat_deletions`, ``docs/DEPLOY.md``). Numbers
        only, which say nothing about anyone."""
        with self._lock:
            issued = self._db.execute(
                "SELECT seq FROM sqlite_sequence WHERE name = 'accounts'"
            ).fetchone()
            living = {row[0] for row in self._db.execute("SELECT id FROM accounts")}
            others = self._db.execute("SELECT above, up_to FROM not_given").fetchall()
        top = 0 if issued is None else int(issued[0])
        numbers = [
            n
            for n in range(1, top + 1)
            if n not in living and not any(above < n <= up_to for above, up_to in others)
        ]
        return DeletedNumbers(
            file_id=self.file_id, issued=top, saved_at=self._now(), numbers=numbers
        )

    def restored_before(self, saved: DeletedNumbers) -> list[int]:
        """Of ``saved.numbers``, the accounts that are here again because this file is
        an older copy of the one the list was read from: made before the list was
        saved, so not somebody new who got an old number since. Raises
        :class:`OtherAccountsFileError` for a list from another accounts file. Also
        numbers new accounts above ``saved.issued`` from now on, so nobody new gets a
        number the newer file had already given out."""
        if saved.file_id != self.file_id:
            raise OtherAccountsFileError(
                "that list was saved from another accounts file; nothing was deleted"
            )
        with self._lock:
            self._start_numbers_at(saved.issued)
            self._data_version = -1
            self._reload()
            wanted = set(saved.numbers)
            return sorted(
                account.id
                for account in self._by_id.values()
                if account.id in wanted and account.created_at < saved.saved_at
            )

    def drop_gone(self, account_id: int) -> None:
        """This file's rows about an account that no longer exists."""
        with self._writing() as db:
            if db.execute("SELECT 1 FROM accounts WHERE id = ?", (account_id,)).fetchone():
                return
            db.execute("DELETE FROM sessions WHERE account_id = ?", (account_id,))
            self._drop_account_rows(db, account_id)
        self._erase_log()

    def delete_own(self, account_id: int) -> DeletedAccount:
        """A person deletes their own account: its sessions, the account (name, key
        fingerprint, email, Google id) and their email's invite-list entry, in one
        transaction. Signing in again then needs a new invite (the operator's own
        emails, which are allowed without one, excepted)."""
        with self._writing() as db:
            account = self._by_id.get(account_id)
            if account is None:
                raise AccountNotFoundError("that account no longer exists")
            deleted = self._delete_own_rows(db, account)
        self._erase_log()
        return deleted

    def _delete_own_rows(self, db: sqlite3.Connection, account: Account) -> DeletedAccount:
        sessions = db.execute("DELETE FROM sessions WHERE account_id = ?", (account.id,)).rowcount
        rowid = self._allowed_rows.get(account.email) if account.email else None
        if rowid is not None:
            db.execute("DELETE FROM allowed_emails WHERE rowid = ?", (rowid,))
        self._drop_account_rows(db, account.id)
        return DeletedAccount(sessions=sessions, invite_removed=rowid is not None)

    # ----------------------------------------------------------- unused accounts
    # What ontheclock.unused_accounts needs. An account may be removed as unused only
    # if this file *shows* it was made by the open sign-up and nothing since made it
    # someone's invitee, the operator's or a chosen account. Anything unsure keeps it.

    def now(self) -> datetime:
        return self._now()

    def note_use(self, account_id: int) -> None:
        """The account is in use (a signed-in page asking who it is, which doesn't go
        through :meth:`authenticate`)."""
        with self._lock:
            self._reload()
            account = self._by_id.get(account_id)
            if account is not None and not account.disabled:
                self._seen(account)

    def used_extension(self, account_id: int) -> bool:
        """Whether the extension has ever signed in to the account, so that pages stop
        telling its owner to get it. The row outlives the sign-in; a sign-in made before
        rows were kept counts while it lasts."""
        with self._lock:
            self._reload()
            row = self._db.execute(
                "SELECT 1 FROM extension_used WHERE account_id = ?", (account_id,)
            ).fetchone()
        return row is not None or any(s.kind == "extension" for s in self.sessions_of(account_id))

    def note_delivery(self, account_id: int) -> None:
        """A phone alert reached the account: someone who only follows alerts is using
        the app. Kept apart from ``last_seen_at``, which counts visits."""
        with self._lock:
            self._best_effort(
                "INSERT OR REPLACE INTO account_deliveries (account_id, at) "
                "SELECT id, ? FROM accounts WHERE id = ?",
                (_text(self._now()), account_id),
            )

    def _require_judgeable(self) -> None:
        if self.unreadable:
            raise CannotJudgeError("sign-in data can't be opened, so nobody can be told apart")
        if not self.always_allowed:
            raise CannotJudgeError("no operator email is set (ONTHECLOCK_ADMIN_EMAILS)")

    def _removable(self, account: Account) -> bool:
        email = account.email
        if (
            email is None
            or account.disabled
            or account.key_hint != GOOGLE_KEY_HINT
            or account.id not in self._google_ids
            or email in self.always_allowed
        ):
            return False
        entry = self._allowed.get(email)
        if entry is None or not entry.open_door:
            return False
        made_open = self._db.execute(
            "SELECT 1 FROM open_accounts WHERE account_id = ?", (account.id,)
        ).fetchone()
        ticked = self._db.execute(
            "SELECT 1 FROM account_features WHERE account_id = ?", (account.id,)
        ).fetchone()
        return made_open is not None and ticked is None

    def _session_moments(self) -> dict[int, list[datetime]]:
        """Account id -> when its sessions were made and renewed, in one pass."""
        found: dict[int, list[datetime]] = {}
        for session in self._sessions.values():
            found.setdefault(session.account_id, []).extend(
                (session.created_at, session.renewed_at)
            )
        return found

    def _last_used(
        self, account: Account, since: datetime, sessions: dict[int, list[datetime]]
    ) -> datetime | None:
        """The newest sign of use, or ``None`` if that can't be told: a time kept for it
        can't be read. Never earlier than ``since``, the last moment the watch lost
        sight of who uses the server."""
        moments = [account.created_at, account.last_seen_at or account.created_at, since]
        try:
            for row in self._db.execute(
                "SELECT at FROM account_deliveries WHERE account_id = ?", (account.id,)
            ):
                delivered = _aware(row[0])
                if delivered is not None:
                    moments.append(delivered)
        except (TypeError, ValueError):
            return None
        moments += sessions.get(account.id, [])
        if any(moment.tzinfo is None for moment in moments):
            return None
        return max(moments)

    def removable_accounts(self, since: datetime) -> list[tuple[Account, datetime]]:
        """Every account that could ever be removed as unused, with when it was last
        used. Raises :class:`CannotJudgeError`."""
        with self._lock:
            self._reload()
            self._require_judgeable()
            found = []
            sessions = self._session_moments()
            for account in sorted(self._by_id.values(), key=lambda a: a.id):
                if self._removable(account):
                    used = self._last_used(account, since, sessions)
                    if used is not None:
                        found.append((account, used))
            return found

    def newest_use(self) -> datetime | None:
        """The newest visit any account has: a clock behind it is wrong."""
        with self._lock:
            self._reload()
            seen = [a.last_seen_at for a in self._by_id.values() if a.last_seen_at is not None]
            return max((s for s in seen if s.tzinfo is not None), default=None)

    def _watch_mark(self) -> Path:
        return self.path.with_name(self.path.name + ".watched")

    def watched_before(self) -> bool:
        """Whether a watch on unused accounts ever ran beside this file: kept outside
        it, so that an older copy of the file put back doesn't pass for a first start."""
        return self._watch_mark().exists()

    def watched_at(self) -> datetime | None:
        """The last check noted beside the file, or ``None``. Later than the file's own
        ``last_run``, it shows that an older copy of the file was put back."""
        try:
            return _aware(self._watch_mark().read_text(encoding="utf-8").strip() or None)
        except FileNotFoundError:
            return None
        except (OSError, TypeError, ValueError) as exc:
            raise CannotJudgeError("the watch's mark can't be read") from exc

    def unused_state(self) -> tuple[datetime, datetime] | None:
        """``(since, last_run)`` of the watch on unused accounts, or ``None``."""
        with self._lock:
            row = self._db.execute("SELECT since, last_run FROM unused_state").fetchone()
        if row is None:
            return None
        try:
            since, last_run = _aware(row[0]), _aware(row[1])
        except (TypeError, ValueError) as exc:
            raise CannotJudgeError("the watch's times can't be read") from exc
        if since is None or last_run is None:
            raise CannotJudgeError("the watch's times are missing")
        return since, last_run

    def unused_watch(self) -> dict[int, tuple[int, bool]]:
        """Account id -> (daily checks it has been found near removal, notice sent)."""
        with self._lock:
            rows = self._db.execute(
                "SELECT account_id, checks, warned FROM unused_watch"
            ).fetchall()
        if any(not isinstance(checks, int) or checks < 0 for _, checks, _ in rows):
            raise CannotJudgeError("the watch's counts can't be read")
        return {id_: (checks, bool(warned)) for id_, checks, warned in rows}

    def save_unused_watch(
        self, since: datetime, last_run: datetime, watch: dict[int, tuple[int, bool]]
    ) -> None:
        """Replace what the watch keeps."""
        self._watch_mark().touch()
        with self._writing() as db:
            db.execute(
                "INSERT OR REPLACE INTO unused_state (one, since, last_run) VALUES (1, ?, ?)",
                (_text(since), _text(last_run)),
            )
            db.execute("DELETE FROM unused_watch")
            db.executemany(
                "INSERT INTO unused_watch (account_id, checks, warned) "
                "SELECT id, ?, ? FROM accounts WHERE id = ?",
                [(checks, int(warned), id_) for id_, (checks, warned) in watch.items()],
            )
        self._watch_mark().write_text(_text(last_run), encoding="utf-8")

    def still_unused(self, account_id: int, since: datetime, before: datetime) -> bool:
        """Whether the account may be removed and nothing used it after ``before``."""
        with self._lock:
            self._reload()
            return self._still_unused(account_id, since, before) is not None

    def _still_unused(self, account_id: int, since: datetime, before: datetime) -> Account | None:
        self._require_judgeable()
        account = self._by_id.get(account_id)
        if account is None or not self._removable(account):
            return None
        used = self._last_used(account, since, self._session_moments())
        return account if used is not None and used <= before else None

    def delete_unused(self, account_id: int, since: datetime, before: datetime) -> bool:
        """Delete the account as :meth:`delete_own` does, only if :meth:`still_unused`
        says so inside the same transaction. Whether it was deleted."""
        with self._writing() as db:
            account = self._still_unused(account_id, since, before)
            if account is None:
                return False
            self._delete_own_rows(db, account)
        self._erase_log()
        return True

    # ------------------------------------------------------------ Google sign-in

    def _may_sign_in(self, email: str) -> bool:
        email = email.lower()
        return email in self.always_allowed or email in self._allowed

    def _invited(self, email: str) -> bool:
        """The operator's own email, or one the owner put on the list."""
        entry = self._allowed.get(email)
        return email in self.always_allowed or (entry is not None and not entry.open_door)

    def may_sign_in(self, email: str) -> bool:
        """Whether this (verified) email may sign in: it is on the allowlist or is one
        of the operator's own."""
        with self._lock:
            self._reload()
            return self._may_sign_in(email)

    def _existing_id(self, subject: str, email: str) -> int | None:
        """The account this Google user already has: by Google id, then by an email an
        account without a Google id holds (as :meth:`account_for_google` finds it)."""
        found = self._id_by_google.get(subject)
        if found is None:
            holder = self._id_by_email.get(email)
            if holder is not None and holder not in self._google_ids:
                found = holder
        return found

    def _day(self) -> str:
        return self._now().astimezone(UTC).date().isoformat()

    def _new_today(self) -> int:
        """Accounts the open door made since 00:00 UTC, counting ones since deleted
        (``signup_days``: a date and a number, nothing personal), so deleting and
        signing up again doesn't dodge the day cap. The operator's own emails, the
        invite list and the operator's own accounts are not counted."""
        row = self._db.execute(
            "SELECT made FROM signup_days WHERE day = ?", (self._day(),)
        ).fetchone()
        return int(row[0]) if row else 0

    def _person_hash(self, subject: str) -> bytes:
        return hmac.new(self._made_key, subject.encode(), "sha256").digest()

    def _made_here_today(self, subject: str) -> bool:
        """Whether the open door already made an account for this Google user today.
        Kept in memory only (a keyed hash of Google's id, the key made at start-up), emptied
        at 00:00 UTC, never written or logged: so one person can use only one of the
        day's places, however often they delete the account. A restart empties it."""
        if self._made_day != self._day():
            self._made_day, self._made = self._day(), set()
        return self._person_hash(subject) in self._made

    def _tally_new_account(self, db: sqlite3.Connection, subject: str) -> None:
        """One more account made by the open door today. Inside a write (the person's
        hash joins the day's set only after the write is committed, in
        :meth:`admit_google`, so a failed write doesn't lock them out). Days older than a
        week go."""
        today = self._new_today() + 1
        db.execute(
            "INSERT INTO signup_days (day, made) VALUES (?, ?) "
            "ON CONFLICT(day) DO UPDATE SET made = excluded.made",
            (self._day(), today),
        )
        old = (self._now().astimezone(UTC) - timedelta(days=7)).date().isoformat()
        db.execute("DELETE FROM signup_days WHERE day < ?", (old,))

    def _check(self, subject: str, email: str) -> SignInCheck:
        """:meth:`sign_in_check` for a normal email. Holds the lock, memory fresh."""
        if self.signup_open and self._existing_id(subject, email) is not None:
            return "allowed"
        if self._may_sign_in(email):
            return "allowed"
        if not self.signup_open:
            return "not_invited"
        if self._made_here_today(subject):
            return "made_today"
        if len(self._by_id) >= self.max_accounts:
            return "full"
        if self._new_today() >= self.new_per_day:
            return "full_today"
        return "allowed"

    def sign_in_check(self, subject: str, email: str) -> SignInCheck:
        """Whether this verified Google user may sign in now (a read; for the answer
        that counts, :meth:`admit_google` decides again inside its transaction).

        ``allowed``; ``not_invited`` (sign-up is closed and the email is not the
        operator's or on the invite list); ``full`` (open, but at the account cap);
        ``full_today`` (open, but the day's new accounts are used up). An existing
        account gets in whatever the caps say; disabled accounts are the caller's to
        refuse."""
        email = normal_email(email)
        with self._lock:
            self._reload()
            return self._check(subject, email)

    def signup_stats(self) -> SignupStats:
        """Counts for the admin page, ``/auth/me`` and ``/healthz``."""
        with self._lock:
            self._reload()
            now = self._now()
            week_ago = now - timedelta(days=7)
            seen = sum(
                1
                for account in self._by_id.values()
                if account.last_seen_at is not None and account.last_seen_at >= week_ago
            )
            return SignupStats(
                open=self.signup_open,
                accounts=len(self._by_id),
                max_accounts=self.max_accounts,
                new_today=self._new_today(),
                new_per_day=self.new_per_day,
                seen_7_days=seen,
            )

    def accounts_page(self, page: int, per_page: int) -> tuple[list[Account], int]:
        """One page (from 0) of the accounts, oldest first, and the number of pages."""
        with self._lock:
            self._reload()
            ordered = sorted(self._by_id.values(), key=lambda account: account.id)
        pages = max(1, -(-len(ordered) // per_page))
        page = min(max(page, 0), pages - 1)
        return ordered[page * per_page : (page + 1) * per_page], pages

    def admit_google(
        self, subject: str, email: str, *, on_new: Callable[[], None] | None = None
    ) -> Account:
        """The account of this Google user, made if they are allowed in and are new:
        :meth:`sign_in_check` and the insert happen in one transaction, so two people
        can't both take the last place. Raises :class:`SignInRefusedError`. Someone let in
        by the open door goes on the invite list, so closing sign-up again signs them
        out of nothing. ``on_new`` is called, after the commit, if the account is new."""
        email = normal_email(email)
        if not subject or len(subject) > 255:
            raise AccountError("Google sent no usable user id")
        made_by_open_door = False
        with self._writing() as db:
            self._require_readable()
            verdict = self._check(subject, email)
            if verdict != "allowed":
                raise SignInRefusedError(verdict)
            existing = self._existing_id(subject, email)
            old_email = self._by_id[existing].email if existing in self._by_id else None
            by_open_door = self.signup_open and not self._may_sign_in(email)
            account_id = self._google_account(db, subject, email, open_door=by_open_door)
            made_by_open_door = by_open_door and existing is None
            if old_email is not None and old_email != email:
                self._drop_open_door_entry(db, old_email)  # they moved to another address
            if made_by_open_door:
                db.execute("INSERT OR IGNORE INTO open_accounts VALUES (?)", (account_id,))
            elif self._invited(email):
                # The owner asked for this person: never to be removed as unused, even
                # after a later change of address.
                db.execute("DELETE FROM open_accounts WHERE account_id = ?", (account_id,))
            disabled = db.execute(
                "SELECT disabled_at FROM accounts WHERE id = ?", (account_id,)
            ).fetchone()
            # A turned-off account stays out, and its email stays off the list if the
            # owner removed it: signing in again must not undo that.
            if self.signup_open and not self._may_sign_in(email) and disabled[0] is None:
                self._add_to_invite_list(db, email)
        if made_by_open_door:  # committed: now this person has used their place today
            with self._lock:
                self._made_here_today(subject)  # starts the day's set
                self._made.add(self._person_hash(subject))
        if existing is None and on_new is not None:
            on_new()
        with self._lock:
            return self._by_id[account_id]

    def _drop_open_door_entry(self, db: sqlite3.Connection, email: str) -> None:
        """Take an email off the invite list if the open door put it there (an entry the
        owner wrote stays: it is theirs)."""
        entry = self._allowed.get(email)
        rowid = self._allowed_rows.get(email)
        if entry is not None and entry.open_door and rowid is not None:
            db.execute("DELETE FROM allowed_emails WHERE rowid = ?", (rowid,))

    def _add_to_invite_list(self, db: sqlite3.Connection, email: str) -> None:
        if len(self._allowed) >= MAX_ALLOWED_EMAILS:
            raise AccountError("this server's invite list is full")
        db.execute(
            "INSERT INTO allowed_emails (email, added_at, source) VALUES (?, ?, ?)",
            (self._seal(email, _ALLOWED_CONTEXT), _text(self._now()), _OPEN_DOOR),
        )

    def owner_invites(self) -> list[AllowedEmail]:
        """The invite list without the people the open door let in (the admin page's
        list, which stays short however many sign up)."""
        return [entry for entry in self.allowed_emails() if not entry.open_door]

    def allowed_emails(self) -> list[AllowedEmail]:
        with self._lock:
            self._reload()
            return sorted(self._allowed.values(), key=lambda entry: entry.email)

    def allow_email(self, email: str) -> AllowedEmail:
        """Put an email on the allowlist (no change if it is there already)."""
        email = normal_email(email)
        with self._writing() as db:
            self._require_readable()
            entry = self._allowed.get(email)
            holder = self._id_by_email.get(email)
            if holder is not None:
                db.execute("DELETE FROM open_accounts WHERE account_id = ?", (holder,))
            if entry is not None and entry.open_door:
                # The owner invites someone the open door let in: now it is theirs.
                db.execute(
                    "UPDATE allowed_emails SET source = NULL WHERE rowid = ?",
                    (self._allowed_rows[email],),
                )
            if entry is None:
                if len(self._allowed) >= MAX_ALLOWED_EMAILS:
                    raise AccountError(f"the allowlist already has {MAX_ALLOWED_EMAILS} emails")
                db.execute(
                    "INSERT INTO allowed_emails (email, added_at) VALUES (?, ?)",
                    (self._seal(email, _ALLOWED_CONTEXT), _text(self._now())),
                )
        with self._lock:
            return self._allowed[email]

    def disallow_email(self, email: str) -> int:
        """Take an email off the allowlist and end its sessions (unless it is one of the
        operator's own, which stay allowed). How many sessions were ended."""
        email = normal_email(email)
        with self._writing() as db:
            rowid = self._allowed_rows.get(email)
            if rowid is None:
                # A sealed entry this server can't read may be this email: say so.
                self._require_readable()
                raise AccountNotFoundError(f"{email} is not on the allowlist")
            db.execute("DELETE FROM allowed_emails WHERE rowid = ?", (rowid,))
            account_id = self._id_by_email.get(email)
            ended = 0
            if email not in self.always_allowed and account_id is not None:
                ended = db.execute(
                    "DELETE FROM sessions WHERE account_id = ?", (account_id,)
                ).rowcount
        self._erase_log()
        return ended

    def account_for_google(self, subject: str, email: str) -> Account:
        """The account of this Google user, made the first time they sign in. Found by
        Google's id for them (which never changes) first, then by email; the email
        is updated if they changed it at Google. The caller checks the email may sign
        in, and that the account is not disabled."""
        email = normal_email(email)
        if not subject or len(subject) > 255:
            raise AccountError("Google sent no usable user id")
        with self._writing() as db:
            self._require_readable()
            account_id = self._google_account(db, subject, email)
        with self._lock:
            return self._by_id[account_id]

    def _google_account(
        self, db: sqlite3.Connection, subject: str, email: str, *, open_door: bool = False
    ) -> int:
        """The id of this Google user's account, made if there is none. Inside a write."""
        found = self._existing_id(subject, email)
        if found is not None:
            # Another account may hold the email (the person moved it between
            # Google accounts): it lets go of it.
            self._let_go_of(db, email, keep=found)
            self._set_google(db, found, subject, email)
            return found
        return self._insert_google_account(db, subject, email, open_door=open_door)

    def _insert_google_account(
        self, db: sqlite3.Connection, subject: str, email: str, *, open_door: bool = False
    ) -> int:
        (count,) = db.execute("SELECT COUNT(*) FROM accounts").fetchone()
        if count >= MAX_ACCOUNTS:
            raise AccountError(f"this server already has {MAX_ACCOUNTS} accounts")
        self._let_go_of(db, email, keep=None)
        base = name_from_email(email)
        name = base
        number = 2
        while db.execute("SELECT 1 FROM accounts WHERE name = ?", (name,)).fetchone():
            name = f"{base[:32]} {number}"
            number += 1
        cursor = db.execute(
            "INSERT INTO accounts (name, key_hash, key_hint, created_at) VALUES (?, ?, ?, ?)",
            (name, key_hash(new_key()), GOOGLE_KEY_HINT, _text(self._now())),
        )
        account_id = int(cursor.lastrowid or 0)
        if open_door:
            self._tally_new_account(db, subject)
        # Sealed after the insert: each value is bound to the account's id.
        self._set_google(db, account_id, subject, email)
        return account_id

    def _let_go_of(self, db: sqlite3.Connection, email: str, *, keep: int | None) -> None:
        """The account other than ``keep`` that holds ``email`` (in memory, read inside
        this transaction) gives it up."""
        holder = self._id_by_email.get(email)
        if holder is not None and holder != keep:
            db.execute("UPDATE accounts SET email = NULL WHERE id = ?", (holder,))

    def _set_google(
        self, db: sqlite3.Connection, account_id: int, subject: str, email: str
    ) -> None:
        db.execute(
            "UPDATE accounts SET google_sub = ?, email = ? WHERE id = ?",
            (
                self._seal(subject, _google_context(account_id)),
                self._seal(email, _email_context(account_id)),
                account_id,
            ),
        )

    def start_session(self, account_id: int, kind: SessionKind) -> tuple[Session, str]:
        """A new session for the account and its token (the only time it is seen).
        Ended sessions are cleared out, and past :data:`MAX_SESSIONS_PER_ACCOUNT` the
        account's oldest one ends."""
        token = new_session_token()
        now = self._now()
        with self._writing() as db:
            if db.execute("SELECT 1 FROM accounts WHERE id = ?", (account_id,)).fetchone() is None:
                raise AccountNotFoundError("that account no longer exists")
            db.execute("DELETE FROM sessions WHERE expires_at <= ?", (_text(now),))
            db.execute(
                "DELETE FROM sessions WHERE id IN (SELECT id FROM sessions WHERE account_id = ? "
                "ORDER BY id DESC LIMIT -1 OFFSET ?)",
                (account_id, MAX_SESSIONS_PER_ACCOUNT - 1),
            )
            db.execute(
                "INSERT INTO sessions (token_hash, account_id, kind, created_at, expires_at, "
                "renewed_at) VALUES (?, ?, ?, ?, ?, ?)",
                (key_hash(token), account_id, kind, _text(now), _text(now + SESSION_IDLE),
                 _text(now)),
            )  # fmt: skip
            if kind == "extension":
                db.execute(
                    "INSERT OR IGNORE INTO extension_used (account_id, at) VALUES (?, ?)",
                    (account_id, _text(now)),
                )
        with self._lock:
            return self._sessions[key_hash(token)], token

    def end_session(self, token: str) -> bool:
        """Sign this session out. Whether there was one."""
        if not looks_like_session(token):
            return False
        with self._writing() as db:
            return bool(
                db.execute("DELETE FROM sessions WHERE token_hash = ?", (key_hash(token),)).rowcount
            )

    def end_session_numbered(self, account_id: int, session_id: int) -> bool:
        """End one of this account's sessions by its number. Whether it was theirs: one
        statement names both, so a number alone ends nothing."""
        with self._writing() as db:
            return bool(
                db.execute(
                    "DELETE FROM sessions WHERE id = ? AND account_id = ?",
                    (session_id, account_id),
                ).rowcount
            )

    def end_sessions(self, name: str) -> int:
        """Sign the account out everywhere. How many sessions ended."""
        with self._writing() as db:
            account_id = self._id_of(db, name)
            return db.execute("DELETE FROM sessions WHERE account_id = ?", (account_id,)).rowcount

    def end_other_sessions(self, account_id: int, keep_token: str) -> int:
        """Sign the account out everywhere but the session ``keep_token`` is. How many
        sessions ended."""
        keep = key_hash(keep_token) if looks_like_session(keep_token) else ""
        with self._writing() as db:
            return db.execute(
                "DELETE FROM sessions WHERE account_id = ? AND token_hash != ?",
                (account_id, keep),
            ).rowcount

    def id_named(self, name: str) -> int | None:
        """The account's number by its name (``None``: no such account)."""
        with self._lock:
            row = self._db.execute(
                "SELECT id FROM accounts WHERE name = ?", (name.strip(),)
            ).fetchone()
        return None if row is None else int(row[0])

    def id_with_email(self, email: str) -> int | None:
        """The account's number by its email (``None``: no such account)."""
        with self._lock:
            self._reload()
            return self._id_by_email.get(normal_email(email))

    def sessions_of(self, account_id: int) -> list[Session]:
        """The account's sessions that have not ended, oldest first."""
        with self._lock:
            self._reload()
            now = self._now()
            return sorted(
                (
                    session
                    for session in self._sessions.values()
                    if session.account_id == account_id and now < session.expires_at
                ),
                key=lambda session: session.id,
            )
