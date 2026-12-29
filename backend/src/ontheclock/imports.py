"""Imported league drafts: kept per account, without names, for the shared data set.

When a user's extension starts an ESPN feed it sends the league's earlier seasons,
which only a member of a private league can read (:mod:`ontheclock.adapters.espn.
history`). They are used at once as the managers' starting styles, and kept here so
they can join the data set the models learn from, which otherwise has only public
Sleeper drafts. Caleb asked for that (December 2026): our users play with the same
people year after year, and their private leagues are the drafts we can't crawl.

**Only what a person chose to share is kept.** A league is first stored by the "Share
past drafts" button on its ESPN page (``POST /api/v1/espn/leagues/{id}/share``), after
the person reads what it does. The automatic reads (draft room, scouting report) only
refresh a league the account already shares.

What is kept, and what is not:

* **No account ids, names or league ids.** A draft is stored in the corpus format with
  every id replaced by a keyed hash under this server's own secret (HMAC-SHA256, the
  scheme of :class:`~ontheclock.prediction.corpus.UserHasher`): the league, the draft
  and each manager. Managers arrive as owner keys (already a hash made in the
  browser) and are hashed again, so a stored draft can't be matched to a live feed, a
  league or a person without the secret. Team names were never sent. Players are kept
  (by Sleeper id), with the league's settings and scoring.
* **Each draft belongs to the account that imported it**, so its owner can list and
  delete what they imported (``/api/v1/imports``), and deleting an account deletes its
  imports. The same league imported by two accounts is kept once per account; the
  export gives it once.
* **Only accounts' imports are kept.** A server without accounts (a shared token, a
  local server) keeps nothing.
* **People who asked not to be profiled** (the exclusion list,
  :mod:`ontheclock.privacy`) are stored as unknown managers, and nothing is kept when
  that list can't be read.
* Bounded: at most :data:`MAX_LEAGUES` leagues per account and
  :data:`MAX_SEASONS_PER_LEAGUE` seasons per league; a draft of at most
  :data:`MAX_TEAMS` teams, :data:`MAX_ROUNDS` rounds and :data:`MAX_PICKS` picks; at most
  ``max_account_bytes`` stored for an account and ``max_total_bytes`` in all
  (``imports_account_mb``, ``imports_total_mb``); nothing new with less than
  ``min_free_bytes`` free on the disk. A save that makes a season smaller is always
  allowed. A reserve file the size of one account's share is kept beside the store and
  given back when a delete finds the disk full, so deleting works then too.

The operator exports the drafts (``GET /api/v1/admin/imports``) as corpus lines. They
are **not** in any training run yet: ESPN rooms draft from ESPN's ranking, which the
models don't have for past seasons, so whether these drafts help the models must be
measured first (Caleb's rule: nothing that makes the predictions worse).

**Packed on disk** (#1638): a draft's JSON repeats its field names for every pick, so it
is stored compressed (:func:`_pack`), about a seventh of the size. Nothing is left out:
unpacking gives the same JSON back. The packed row is itself a small JSON object that
names its platform, so a server gone back to an earlier version starts, lists and deletes
such a league as before; only its export leaves it out. Rows written unpacked stay as
they are and are read as before.

**Encryption at rest** (security review, December 2026): with a data key
(``ONTHECLOCK_DATA_KEY``, :mod:`ontheclock.sealing`) each stored draft is sealed with
AES-256-GCM, bound to its row (account, league, season). The key and the hashing salt
(``ONTHECLOCK_IMPORT_SALT``) come from the host's variables, never the volume, so a copy
of the volume alone opens nothing and can't confirm a guessed league or person. In
production the server keeps no imports without both (:func:`ontheclock.main`). Rows
written before a key was set are sealed when the store next opens with one. The
account, league and season columns stay plain keyed hashes, so deleting by them works
without the key.

**After a rollback** a draft saved by a newer version may hold a field this one doesn't
know (#1295). Opening the store only checks that the key opens each draft, so the server
starts; the export skips such a draft and leaves it in the file, and its league is still
listed so its owner can delete it.
"""

from __future__ import annotations

import base64
import contextlib
import json
import logging
import shutil
import sqlite3
import threading
import zlib
from collections.abc import Callable, Iterable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path

from ontheclock.damaged import verify
from ontheclock.prediction.corpus import CorpusDraft, UserHasher
from ontheclock.sealing import DataKey, SealError, is_sealed
from ontheclock.sqlite_erase import erase_deleted, erase_earlier, erase_log

log = logging.getLogger(__name__)

MAX_LEAGUES = 50
MAX_SEASONS_PER_LEAGUE = 10
MAX_TEAMS = 32
MAX_ROUNDS = 60
MAX_PICKS = 2000
ACCOUNT_BYTES = 10_000_000
TOTAL_BYTES = 100_000_000
MIN_FREE_BYTES = 100_000_000
RESERVE_EXTRA_BYTES = 2_000_000
SCHEMA_VERSION = 1
BUSY_TIMEOUT_MS = 5000
SALT_ENV = "ONTHECLOCK_IMPORT_SALT"
RETENTION = timedelta(days=3 * 365)
"""A season not imported again for this long is deleted (security review, L2). Each
draft an account starts imports its league's recent past seasons again (ESPN: up to 5),
which restarts their clocks; older seasons, and leagues nobody has drafted in for three
years, are dropped. So an active league keeps about 8 seasons, not the 10 the store
allows."""
MAX_UNPACKED_BYTES = 5_000_000
"""Far above the largest draft :data:`MAX_PICKS` allows: unpacking stops there."""
_PACKED = '{"packed":'
"""How a packed row starts. A draft's own JSON never starts this way."""
IMPORTS_FILE = "imports.sqlite3"
"""The file, beside the accounts file."""

_SCHEMA = """
CREATE TABLE IF NOT EXISTS imports (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    account TEXT NOT NULL,
    league TEXT NOT NULL,
    season TEXT NOT NULL,
    draft TEXT NOT NULL,
    added_at TEXT NOT NULL,
    UNIQUE (account, league, season)
);
CREATE INDEX IF NOT EXISTS imports_by_account ON imports (account, league);
CREATE TABLE IF NOT EXISTS agreed (
    account TEXT NOT NULL,
    league TEXT NOT NULL,
    wording INTEGER NOT NULL,
    PRIMARY KEY (account, league)
);
"""
_ORPHANED = (
    "DELETE FROM agreed WHERE NOT EXISTS (SELECT 1 FROM imports "
    "WHERE imports.account = agreed.account AND imports.league = agreed.league)"
)


class ImportLimitError(ValueError):
    """A size or count limit of the shared past drafts: the message is plain, for the
    person who sent them."""


class ImportsClosedError(RuntimeError):
    """The store was opened only to delete (its key or salt is missing or wrong)."""


def _pack(draft: CorpusDraft) -> str:
    """The text a draft is kept as: its JSON compressed, and the platform in the clear
    (inside the seal). Base85 keeps it plain text that needs no escaping."""
    packed = base64.b85encode(zlib.compress(draft.model_dump_json().encode(), 9)).decode()
    return json.dumps({"packed": packed, "platform": draft.platform}, separators=(",", ":"))


def _unpack(text: str) -> str:
    """The draft's JSON from a stored text, packed or not. Raises ``ValueError`` for a
    packed row that is damaged."""
    if not text.startswith(_PACKED):
        return text
    try:
        unzip = zlib.decompressobj()
        data = unzip.decompress(base64.b85decode(json.loads(text)["packed"]), MAX_UNPACKED_BYTES)
    except (zlib.error, KeyError, TypeError) as exc:
        raise ValueError("a packed draft that can't be unpacked") from exc
    if not unzip.eof:
        raise ValueError("a packed draft that is cut short or too large")
    return data.decode()


@dataclass(frozen=True)
class ImportedLeague:
    league: str
    """The league's keyed hash: what the owner names it by to delete it."""
    platform: str
    seasons: tuple[str, ...]
    """Newest first."""
    added_at: datetime


def _note_wording(db: sqlite3.Connection, account: str, league: str, wording: int) -> None:
    """Inside a save's transaction, so a save that fails keeps what was held."""
    held = db.execute(
        "SELECT wording FROM agreed WHERE account = ? AND league = ?", (account, league)
    ).fetchone()
    if held is not None and held[0] >= wording:
        return
    db.execute("DELETE FROM imports WHERE account = ? AND league = ?", (account, league))
    db.execute(
        "INSERT OR REPLACE INTO agreed (account, league, wording) VALUES (?, ?, ?)",
        (account, league, wording),
    )


class ImportStore:
    """Imported drafts in one SQLite file. Safe to call from any thread."""

    def __init__(
        self,
        path: Path,
        *,
        salt_file: Path | None = None,
        salt: bytes | None = None,
        key: DataKey | None = None,
        deletion_only: bool = False,
        max_account_bytes: int = ACCOUNT_BYTES,
        max_total_bytes: int = TOTAL_BYTES,
        min_free_bytes: int = MIN_FREE_BYTES,
    ) -> None:
        """``salt``: the hashing secret (else ``ONTHECLOCK_IMPORT_SALT``, else a file
        beside the store). ``key``: seal what is stored (and seal what an earlier run
        stored without one). Raises :class:`~ontheclock.sealing.SealError` when the
        store holds sealed drafts that ``key`` can't open (or there is no key)."""
        self.path = path
        self._key = key
        self.max_account_bytes = max_account_bytes
        self.max_total_bytes = max_total_bytes
        self.min_free_bytes = min_free_bytes
        self.reserve_path = path.with_name(path.name + ".reserve")
        self.readable = not deletion_only
        """False: opened only so deletions still work (see :meth:`for_deletion`)."""
        self._hasher: UserHasher | None
        if salt is not None:
            self._hasher = UserHasher(salt)
        elif deletion_only:
            self._hasher = None  # never makes a salt file just to delete
        else:
            self._hasher = UserHasher.from_file(
                salt_file or path.with_name("import_salt"), env=SALT_ENV
            )
        self._lock = threading.Lock()
        path.parent.mkdir(parents=True, exist_ok=True)
        self._db = sqlite3.connect(path, check_same_thread=False, isolation_level=None)
        try:
            verify(self._db)  # junk or a cut-short file raises sqlite3.DatabaseError here
            self._db.execute("PRAGMA journal_mode=WAL")
            erase_deleted(self._db)  # deleted drafts leave no bytes behind
            self._db.execute(f"PRAGMA busy_timeout={BUSY_TIMEOUT_MS}")
            version = self._db.execute("PRAGMA user_version").fetchone()[0]
            if version > SCHEMA_VERSION:
                raise RuntimeError(
                    f"{path} was written by a newer Handcuff (schema {version}); upgrade the server"
                )
            self._db.executescript(_SCHEMA)
            self._db.execute(f"PRAGMA user_version={SCHEMA_VERSION}")
            erase_earlier(self._db)
            self.expire()
            if self.readable:
                self._check_and_seal()
            self._hold_reserve()
        except BaseException:
            self._db.close()
            raise

    @classmethod
    def for_deletion(
        cls,
        path: Path,
        *,
        salt: bytes | None = None,
        max_account_bytes: int = ACCOUNT_BYTES,
        max_total_bytes: int = TOTAL_BYTES,
        min_free_bytes: int = MIN_FREE_BYTES,
    ) -> ImportStore:
        """The store opened only to delete: an account's drafts and an owner's league
        work by their plain hash columns, and a league by its id too when the ``salt`` is
        known. Nothing can be added or read. For when the key or salt is missing or
        can't open what is stored: deleting must work even then (security review)."""
        return cls(
            path,
            salt=salt,
            deletion_only=True,
            max_account_bytes=max_account_bytes,
            max_total_bytes=max_total_bytes,
            min_free_bytes=min_free_bytes,
        )

    def _require_readable(self) -> None:
        if not self.readable:
            raise ImportsClosedError("imported drafts can only be deleted right now")

    def close(self) -> None:
        with self._lock:
            self._db.close()

    def __enter__(self) -> ImportStore:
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
                if self._db.in_transaction:  # SQLite may have rolled back already
                    self._db.execute("ROLLBACK")
                raise
            self._db.execute("COMMIT")

    # ---------------------------------------------------------- disk and reserve

    @property
    def reserve_bytes(self) -> int:
        return self.max_account_bytes + RESERVE_EXTRA_BYTES

    def free_bytes(self) -> int:
        return shutil.disk_usage(self.path.parent).free

    def _hold_reserve(self) -> None:
        """Keep a file of real bytes beside the store while the disk has room for it
        and the floor. A delete that finds the disk full gives it back
        (:meth:`_deleting`). Best effort: never fails the store."""
        try:
            if (
                self.reserve_path.exists()
                and self.reserve_path.stat().st_size >= self.reserve_bytes
            ):
                return  # a larger one (a smaller share than before) is left as it is
            if self.free_bytes() < self.min_free_bytes + self.reserve_bytes:
                return
            temporary = self.reserve_path.with_name(self.reserve_path.name + ".part")
            with temporary.open("wb") as handle:
                handle.write(b"\0" * self.reserve_bytes)
                handle.flush()
            temporary.replace(self.reserve_path)
        except OSError as exc:
            log.warning("imports: no reserve kept (%s)", type(exc).__name__)
            with contextlib.suppress(OSError):  # a half-written file would take the space
                self.reserve_path.with_name(self.reserve_path.name + ".part").unlink(
                    missing_ok=True
                )

    def release_reserve(self) -> bool:
        """Give the space back to a delete that finds the disk full; whether there was any."""
        try:
            self.reserve_path.unlink()
        except OSError:
            return False
        log.warning("imports: the disk was full, the reserve was given back to delete")
        return True

    def _deleting(self, operation: Callable[[], int]) -> int:
        """Run a delete; on a full disk give the reserve back and run it once more."""
        try:
            return operation()
        except sqlite3.OperationalError as exc:
            if "full" in str(exc).lower() and self.release_reserve():
                return operation()
            raise

    def used_bytes(self) -> int:
        """What the stored drafts hold now, in all."""
        with self._lock:
            row = self._db.execute("SELECT COALESCE(SUM(LENGTH(draft)), 0) FROM imports")
            return int(row.fetchone()[0])

    @staticmethod
    def _check_size(draft: CorpusDraft) -> None:
        if draft.teams > MAX_TEAMS or draft.rounds > MAX_ROUNDS or len(draft.picks) > MAX_PICKS:
            raise ImportLimitError(
                f"A saved draft may have at most {MAX_TEAMS} teams, {MAX_ROUNDS} rounds "
                f"and {MAX_PICKS:,} picks."
            )

    def _check_room(
        self,
        db: sqlite3.Connection,
        account: str,
        league: str,
        rows: list[tuple[str, str, str, str]],
    ) -> None:
        """Whether these sealed rows fit: only a save that makes the stored data bigger is
        checked against the account's share, the total and the free disk."""
        seasons = [season for _, _, season, _ in rows]
        marks = ",".join("?" * len(seasons))
        old = db.execute(
            "SELECT COALESCE(SUM(LENGTH(draft)), 0) FROM imports "  # noqa: S608
            f"WHERE account = ? AND league = ? AND season IN ({marks})",
            (account, league, *seasons),
        ).fetchone()[0]
        grow = sum(len(row[3]) for row in rows) - old
        if grow <= 0:
            return
        mine = db.execute(
            "SELECT COALESCE(SUM(LENGTH(draft)), 0) FROM imports WHERE account = ?", (account,)
        ).fetchone()[0]
        everyone = db.execute("SELECT COALESCE(SUM(LENGTH(draft)), 0) FROM imports").fetchone()[0]
        if mine + grow > self.max_account_bytes:
            raise ImportLimitError(
                f"An account may keep at most {self.max_account_bytes // 1_000_000} MB of "
                "shared drafts."
            )
        if everyone + grow > self.max_total_bytes:
            raise ImportLimitError("This server has no room for more shared drafts just now.")
        if self.free_bytes() < self.min_free_bytes + grow:
            raise ImportLimitError("This server has too little disk space to save drafts just now.")

    # ----------------------------------------------------------------- sealing

    @staticmethod
    def _context(account: str, league: str, season: str) -> str:
        return f"imports\n{account}\n{league}\n{season}"

    def _seal(self, account: str, league: str, season: str, text: str) -> str:
        if self._key is None:
            return text
        return self._key.seal(text, self._context(account, league, season))

    def _open(self, account: str, league: str, season: str, stored: str) -> str:
        """The stored draft's JSON. Raises :class:`SealError` if the key can't open it."""
        if not is_sealed(stored):
            return stored
        if self._key is None:
            raise SealError("imported drafts are sealed and no data key is set")
        return self._key.open(stored, self._context(account, league, season))

    def _platform(self, account: str, league: str, season: str, stored: str) -> str:
        """Read from the plain JSON, so a league saved by a newer version is still listed."""
        try:
            found = json.loads(self._open(account, league, season, stored))["platform"]
        except (ValueError, KeyError, TypeError, RecursionError) as exc:
            if isinstance(exc, SealError):
                raise
            return ""
        return found if isinstance(found, str) else ""

    def _check_and_seal(self) -> None:
        """At open: every sealed draft must open with this key (a wrong or missing key
        is found now, not at the first read), and with a key, drafts stored without
        one are sealed. Nothing else is checked: a draft this version can't read must
        not stop the start (#1295). A migration's batch is tiny (at most 50 leagues x
        10 seasons per account)."""
        rows = self._db.execute("SELECT id, account, league, season, draft FROM imports").fetchall()
        plain = []
        for row_id, account, league, season, stored in rows:
            text = self._open(account, league, season, stored)  # raises if it can't
            if self._key is not None and not is_sealed(stored):
                plain.append((self._seal(account, league, season, text), row_id))
        if plain:
            with self._writing() as db:
                db.executemany("UPDATE imports SET draft = ? WHERE id = ?", plain)
            log.info("imports: sealed %d drafts stored before the data key was set", len(plain))

    # ------------------------------------------------------------------ hashing

    @property
    def can_hash(self) -> bool:
        """Whether a league can be named by its platform id (the salt is known)."""
        return self._hasher is not None

    def _hash(self, text: str) -> str:
        if self._hasher is None:
            raise ImportsClosedError("the import salt is not set: leagues can't be named by id")
        hashed = self._hasher(text)
        if hashed is None:  # pragma: no cover - the text is never blank
            raise ValueError("nothing to hash")
        return hashed

    def league_of(self, platform: str, league_id: str) -> str:
        """The keyed hash a league is stored (and deleted) under."""
        return self._hash(f"{platform}:league:{league_id}")

    def _anonymous(
        self, platform: str, league_id: str, draft: CorpusDraft, excluded: frozenset[str]
    ) -> CorpusDraft:
        def manager(key: str | None) -> str | None:
            # Someone who asked not to be profiled is kept as an unknown manager.
            if not key or key in excluded:
                return None
            return self.manager_of(platform, key)

        return draft.model_copy(
            update={
                "draft_hash": self._hash(f"{platform}:draft:{league_id}:{draft.season}"),
                "league_hash": self.league_of(platform, league_id),
                "team_managers": {s: manager(m) for s, m in draft.team_managers.items()},
            }
        )

    def manager_of(self, platform: str, key: str) -> str:
        """The keyed hash a manager is stored under, from the extension's owner key."""
        return self._hash(f"{platform}:manager:{key}")

    # ----------------------------------------------------------------- changing

    def add(
        self,
        account: str,
        platform: str,
        league_id: str,
        drafts: Iterable[CorpusDraft],
        *,
        excluded: frozenset[str] = frozenset(),
        only_existing: bool = False,
        wording: int = 0,
    ) -> int:
        """Keep ``drafts`` (one league's seasons, with raw manager keys) for
        ``account``, replacing what it held for the same seasons. Managers in
        ``excluded`` (raw keys of people who asked not to be profiled) are stored as
        unknown. Returns how many were kept. Raises :class:`ImportLimitError` for a new
        league past the limit.

        ``only_existing``: a refresh. Write only while the account still holds the
        league, decided in the same transaction as the write, so a delete that lands
        first is never undone.

        ``wording``: which words of the consent box the person just agreed to (only a
        share says). Newer words than the league was held under replace everything held
        of it, so nothing shared under older words is ever counted under newer ones. An
        older share after a newer one is kept under the newer mark: it is the same
        account's own, pressed from an older extension."""
        self._require_readable()
        self.expire()
        league = self.league_of(platform, league_id)
        newest = sorted(drafts, key=lambda d: d.season, reverse=True)[:MAX_SEASONS_PER_LEAGUE]
        for draft in newest:
            self._check_size(draft)
        rows = [
            (account, league, d.season, self._anonymous(platform, league_id, d, excluded))
            for d in newest
        ]
        if not rows:
            return 0
        self._hold_reserve()
        now = datetime.now(UTC).isoformat()
        with self._writing() as db:
            leagues = {
                row[0]
                for row in db.execute(
                    "SELECT DISTINCT league FROM imports WHERE account = ?", (account,)
                )
            }
            if only_existing and league not in leagues:
                return 0
            if league not in leagues and len(leagues) >= MAX_LEAGUES:
                raise ImportLimitError(f"an account may keep {MAX_LEAGUES} imported leagues")
            if wording:
                _note_wording(db, account, league, wording)
            sealed = [
                (a, lg, season, self._seal(a, lg, season, _pack(d))) for a, lg, season, d in rows
            ]
            self._check_room(db, account, league, sealed)
            db.executemany(
                "INSERT INTO imports (account, league, season, draft, added_at) "
                "VALUES (?, ?, ?, ?, ?) ON CONFLICT (account, league, season) "
                "DO UPDATE SET draft = excluded.draft, added_at = excluded.added_at",
                [(a, lg, season, text, now) for a, lg, season, text in sealed],
            )
            # Oldest seasons past the cap go.
            db.execute(
                "DELETE FROM imports WHERE account = ? AND league = ? AND season NOT IN ("
                "SELECT season FROM imports WHERE account = ? AND league = ? "
                "ORDER BY season DESC LIMIT ?)",
                (account, league, account, league, MAX_SEASONS_PER_LEAGUE),
            )
        return len(rows)

    def expire(self, now: datetime | None = None) -> int:
        """Delete seasons last imported more than :data:`RETENTION` ago; returns how
        many. Works on a store opened only to delete too (it needs neither key nor salt).
        Runs when the store opens and before each add, list and export."""
        cutoff = (now or datetime.now(UTC)) - RETENTION

        def delete() -> int:
            with self._writing() as db:
                # added_at is always datetime.now(UTC).isoformat(): ISO text in one zone
                # sorts like the times it names.
                gone = db.execute(
                    "DELETE FROM imports WHERE added_at < ?", (cutoff.isoformat(),)
                ).rowcount
                db.execute(_ORPHANED)
                return gone

        gone = self._deleting(delete)
        if gone:
            log.info("deleted %d imported drafts older than the retention limit", gone)
            self._erase_log()
        return gone

    def delete(self, account: str, league: str) -> int:
        """Forget one imported league of ``account``; returns the drafts deleted."""

        def delete() -> int:
            with self._writing() as db:
                db.execute("DELETE FROM agreed WHERE account = ? AND league = ?", (account, league))
                return db.execute(
                    "DELETE FROM imports WHERE account = ? AND league = ?", (account, league)
                ).rowcount

        gone = self._deleting(delete)
        self._erase_log()
        return gone

    def delete_account(self, account: str) -> int:
        def delete() -> int:
            with self._writing() as db:
                db.execute("DELETE FROM agreed WHERE account = ?", (account,))
                return db.execute("DELETE FROM imports WHERE account = ?", (account,)).rowcount

        gone = self._deleting(delete)
        self._erase_log()
        return gone

    def delete_league(self, league: str) -> int:
        """Forget a league for every account (the operator, asked by a league member)."""

        def delete() -> int:
            with self._writing() as db:
                db.execute("DELETE FROM agreed WHERE league = ?", (league,))
                return db.execute("DELETE FROM imports WHERE league = ?", (league,)).rowcount

        gone = self._deleting(delete)
        self._erase_log()
        return gone

    def _erase_log(self) -> None:
        """No older copy of a deleted draft's pages stays in the log file."""
        with self._lock:
            erase_log(self._db)

    # ------------------------------------------------------------------ reading

    def seasons(self, account: str, league: str) -> tuple[str, ...]:
        """The seasons kept for one of ``account``'s leagues, newest first. Empty means
        the account does not share that league."""
        self._require_readable()
        self.expire()
        with self._lock:
            rows = self._db.execute(
                "SELECT season FROM imports WHERE account = ? AND league = ? ORDER BY season DESC",
                (account, league),
            ).fetchall()
        return tuple(row[0] for row in rows)

    def wording(self, account: str, league: str) -> int:
        """The consent words recorded for a league, or 0 (shared before they were)."""
        with self._lock:
            row = self._db.execute(
                "SELECT wording FROM agreed WHERE account = ? AND league = ?", (account, league)
            ).fetchone()
        return 0 if row is None else int(row[0])

    def leagues(self, account: str) -> list[ImportedLeague]:
        self._require_readable()
        self.expire()
        with self._lock:
            rows = self._db.execute(
                "SELECT league, season, draft, added_at FROM imports WHERE account = ? "
                "ORDER BY league, season DESC",
                (account,),
            ).fetchall()
        out: dict[str, ImportedLeague] = {}
        for league, season, draft, added in rows:
            known = out.get(league)
            added_at = datetime.fromisoformat(added)
            if known is None:
                platform = self._platform(account, league, season, draft)
                out[league] = ImportedLeague(league, platform, (season,), added_at)
            else:
                out[league] = ImportedLeague(
                    league, known.platform, (*known.seasons, season), max(known.added_at, added_at)
                )
        return list(out.values())

    def drafts(self, account: str, league: str) -> list[CorpusDraft]:
        """One of ``account``'s leagues as stored, newest first. A season this version
        can't read is left out."""
        self._require_readable()
        self.expire()
        with self._lock:
            rows = self._db.execute(
                "SELECT season, draft FROM imports WHERE account = ? AND league = ? "
                "ORDER BY season DESC",
                (account, league),
            ).fetchall()
        out: list[CorpusDraft] = []
        for season, stored in rows:
            text = self._open(account, league, season, stored)
            try:
                out.append(CorpusDraft.model_validate_json(_unpack(text)))
            except ValueError:
                log.warning("imports: a stored draft can't be read by this version")
        return out

    def export(self) -> Iterator[CorpusDraft]:
        """Every imported draft once (a league imported by several accounts gives each
        season once), in corpus format. One this version can't read is left out, and
        stays in the file."""
        self._require_readable()
        self.expire()
        with self._lock:
            rows = self._db.execute(
                "SELECT account, league, season, draft FROM imports WHERE id IN ("
                "SELECT MAX(id) FROM imports GROUP BY league, season) ORDER BY league, season"
            ).fetchall()
        unread = 0
        for account, league, season, stored in rows:
            text = self._open(account, league, season, stored)
            try:
                draft = CorpusDraft.model_validate_json(_unpack(text))
            except ValueError:  # pydantic's ValidationError is one too
                unread += 1
                continue
            yield draft
        if unread:  # a count only: never whose
            log.warning("imports: %d stored drafts can't be read by this version", unread)

    def count(self, account: str) -> int:
        """Drafts kept for ``account`` (one per league and season)."""
        with self._lock:
            return int(
                self._db.execute(
                    "SELECT COUNT(*) FROM imports WHERE account = ?", (account,)
                ).fetchone()[0]
            )

    def __len__(self) -> int:
        with self._lock:
            return int(self._db.execute("SELECT COUNT(*) FROM imports").fetchone()[0])
