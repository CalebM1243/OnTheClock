"""The phones that asked for alerts, sealed on the volume beside the accounts file.

One SQLite file holds the server's signing key and each account's push subscriptions.
Every value is sealed with ``ONTHECLOCK_DATA_KEY`` and bound to its row, and a device is
named by a keyed hash of its address, so a copy of the volume shows no address. Without
the data key the feature is off; a file an earlier run made is still opened, so deleting
an account removes its phones.
"""

from __future__ import annotations

import contextlib
import json
import logging
import sqlite3
import threading
import time
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field, replace
from pathlib import Path

from ontheclock.alerts_push.webpush import Subscription, VapidKey
from ontheclock.sealing import DataKey, SealError
from ontheclock.sqlite_erase import erase_deleted, erase_earlier, erase_log

log = logging.getLogger(__name__)

PUSH_FILE = "phone_alerts.sqlite3"
MAX_DEVICES = 5
"""Per account; a sixth phone takes the place of the one added longest ago."""
MAX_LEAGUES = 10
"""Per account."""
SENT_KEEP_SECONDS = 14 * 24 * 3600.0
BUSY_TIMEOUT_MS = 2000

_SCHEMA = """
CREATE TABLE IF NOT EXISTS server (name TEXT PRIMARY KEY, data BLOB NOT NULL);
CREATE TABLE IF NOT EXISTS devices (
    device TEXT PRIMARY KEY,
    account INTEGER NOT NULL,
    added REAL NOT NULL,
    data BLOB NOT NULL
);
CREATE TABLE IF NOT EXISTS leagues (
    account INTEGER NOT NULL,
    league TEXT NOT NULL,
    data BLOB NOT NULL,
    PRIMARY KEY (account, league)
);
CREATE TABLE IF NOT EXISTS sent (
    account INTEGER NOT NULL,
    league TEXT NOT NULL,
    kickoff REAL NOT NULL,
    data BLOB NOT NULL,
    PRIMARY KEY (account, league, kickoff)
);
"""
_KEY_CONTEXT = "phone-alerts\nsigning-key"


@dataclass(frozen=True)
class League:
    """A league that asked for alerts."""

    platform: str
    league_id: str = field(repr=False)
    username: str = field(default="", repr=False)
    """Whose team (Sleeper)."""
    teams: tuple[str, ...] = ()
    """The NFL teams on the roster when it was last read: which kickoffs matter when
    it can't be read."""
    week: int = 0
    """The NFL week of that read."""
    waivers: bool = False
    """Also alert on Sunday about waiver moves."""
    zone: str = ""
    """The person's time zone, for saying when an ESPN league was read."""
    warned: int = 0
    """The week (season * 100 + week) they were last told it couldn't be checked."""
    title: str = field(default="", repr=False)
    """What the league was called when last read (Sleeper: its name; ESPN: the person's own
    team), to say which league a line is about when two or more are on."""


@dataclass(frozen=True)
class Told:
    """What was sent for one league's kickoff."""

    count: int = 0
    out: frozenset[str] = frozenset()
    """The starters already named."""
    checked: bool = False
    """Whether the lineup was read at all while the kickoff was near."""
    last: float = 0.0
    """When the last message for this kickoff went out (epoch seconds; 0 if unknown)."""
    reminded: bool = False
    """Whether the one reminder for this kickoff was sent."""


class PushStore:
    """Safe to call from any thread. A failure raises: a person who turns alerts on or
    off must not be told it worked when it didn't."""

    def __init__(
        self, path: Path, *, key: DataKey | None, clock: Callable[[], float] = time.time
    ) -> None:
        self.path = path
        self._data_key = key
        self._clock = clock
        self._lock = threading.Lock()
        path.parent.mkdir(parents=True, exist_ok=True)
        self._db = sqlite3.connect(path, check_same_thread=False, isolation_level=None)
        try:
            self._db.execute(f"PRAGMA busy_timeout={BUSY_TIMEOUT_MS}")
            erase_deleted(self._db)
            self._db.execute("PRAGMA journal_mode=WAL")
            self._db.executescript(_SCHEMA)
            erase_earlier(self._db)
        except BaseException:
            self._db.close()
            raise

    @property
    def usable(self) -> bool:
        """Whether there is a data key, so things can be read and saved."""
        return self._data_key is not None

    @property
    def _key(self) -> DataKey:
        if self._data_key is None:
            raise SealError("no data key: phone alerts are off")
        return self._data_key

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

    def _erase(self) -> None:
        with self._lock:
            erase_log(self._db)

    def signing_key(self) -> VapidKey:
        """The server's key, made on the first call and kept. If the data key was
        changed the old one can't be opened: a new one is made, and the subscriptions
        made under it (which only it could use) are dropped."""
        with self._writing() as db:
            row = db.execute("SELECT data FROM server WHERE name = 'vapid'").fetchone()
            if row is not None:
                try:
                    return VapidKey.from_bytes(self._key.open_bytes(row[0], _KEY_CONTEXT))
                except (SealError, ValueError):
                    log.warning("phone alerts: the signing key can't be opened; making a new one")
                    for table in ("devices", "leagues", "sent"):
                        db.execute(f"DELETE FROM {table}")  # noqa: S608
            made = VapidKey.new()
            db.execute(
                "INSERT OR REPLACE INTO server VALUES ('vapid', ?)",
                (self._key.seal_bytes(made.to_bytes(), _KEY_CONTEXT),),
            )
            return made

    @staticmethod
    def _context(account: int, device: str) -> str:
        return f"phone-alerts\n{account}\n{device}"

    def add(self, account: int, subscription: Subscription) -> None:
        """Keep a phone for ``account``. One phone notifies one account: if another had
        it (someone else signed in on it), that one loses it."""
        device = self._key.tag(subscription.endpoint)
        data = json.dumps(
            {
                "endpoint": subscription.endpoint,
                "p256dh": subscription.p256dh,
                "auth": subscription.auth,
            }
        ).encode()
        with self._writing() as db:
            db.execute(
                "INSERT OR REPLACE INTO devices VALUES (?, ?, ?, ?)",
                (
                    device,
                    account,
                    self._clock(),
                    self._key.seal_bytes(data, self._context(account, device)),
                ),
            )
            db.execute(
                "DELETE FROM devices WHERE account = ? AND device NOT IN (SELECT device FROM "
                "devices WHERE account = ? ORDER BY added DESC, rowid DESC LIMIT ?)",
                (account, account, MAX_DEVICES),
            )
        self._erase()

    def devices(self, account: int) -> list[Subscription]:
        """The account's phones. A row that can't be opened is left out."""
        with self._lock:
            rows = self._db.execute(
                "SELECT device, data FROM devices WHERE account = ? ORDER BY added", (account,)
            ).fetchall()
        out: list[Subscription] = []
        for device, data in rows:
            try:
                told = json.loads(self._key.open_bytes(data, self._context(account, device)))
                out.append(Subscription(told["endpoint"], told["p256dh"], told["auth"]))
            except (SealError, ValueError, KeyError, TypeError):
                log.warning("phone alerts: a saved phone can't be opened")
        return out

    def remove(self, account: int, endpoint: str) -> bool:
        with self._writing() as db:
            gone = db.execute(
                "DELETE FROM devices WHERE account = ? AND device = ?",
                (account, self._key.tag(endpoint)),
            ).rowcount
        if gone:
            self._erase()
        return bool(gone)

    def _league_key(self, platform: str, league_id: str) -> str:
        return self._key.tag(f"{platform}\n{league_id}")

    @staticmethod
    def _league_context(account: int, league: str) -> str:
        return f"phone-alerts-league\n{account}\n{league}"

    def watch(self, account: int, league: League) -> bool:
        """Keep ``league`` (or what was last read of it). ``False``: the account has
        :data:`MAX_LEAGUES` others already."""
        tag = self._league_key(league.platform, league.league_id)
        with self._writing() as db:
            if not league.title:
                # Switching a setting on or off doesn't forget the name last read.
                row = db.execute(
                    "SELECT data FROM leagues WHERE account = ? AND league = ?", (account, tag)
                ).fetchone()
                kept = None if row is None else self._opened_league(account, tag, row[0])
                if kept is not None:
                    league = replace(league, title=kept.title)
            sealed = self._sealed_league(account, tag, league)
            others = db.execute(
                "SELECT COUNT(*) FROM leagues WHERE account = ? AND league != ?", (account, tag)
            ).fetchone()[0]
            if others >= MAX_LEAGUES:
                return False
            db.execute("INSERT OR REPLACE INTO leagues VALUES (?, ?, ?)", (account, tag, sealed))
        return True

    def _sealed_league(self, account: int, tag: str, league: League) -> bytes:
        data = json.dumps(
            {
                "platform": league.platform,
                "leagueId": league.league_id,
                "username": league.username,
                "teams": list(league.teams),
                "week": league.week,
                "waivers": league.waivers,
                "zone": league.zone,
                "warned": league.warned,
                "title": league.title,
            }
        ).encode()
        return self._key.seal_bytes(data, self._league_context(account, tag))

    def remember(self, account: int, league: League) -> None:
        """Save what was read of a league, only if it is still asked for (the person
        may have turned it off while it was being read). What they asked for is left
        as it is now, not as it was when the read began."""
        tag = self._league_key(league.platform, league.league_id)
        with self._writing() as db:
            row = db.execute(
                "SELECT data FROM leagues WHERE account = ? AND league = ?", (account, tag)
            ).fetchone()
            if row is None:
                return
            kept = self._opened_league(account, tag, row[0])
            if kept is not None:
                league = replace(league, waivers=kept.waivers)
            sealed = self._sealed_league(account, tag, league)
            db.execute(
                "UPDATE leagues SET data = ? WHERE account = ? AND league = ?",
                (sealed, account, tag),
            )

    def unwatch(self, account: int, platform: str, league_id: str) -> None:
        tag = self._league_key(platform, league_id)
        with self._writing() as db:
            db.execute("DELETE FROM leagues WHERE account = ? AND league = ?", (account, tag))
            db.execute("DELETE FROM sent WHERE account = ? AND league = ?", (account, tag))
        self._erase()

    def leagues(self, account: int) -> list[League]:
        with self._lock:
            rows = self._db.execute(
                "SELECT league, data FROM leagues WHERE account = ? ORDER BY rowid", (account,)
            ).fetchall()
        opened = (self._opened_league(account, tag, data) for tag, data in rows)
        return [league for league in opened if league is not None]

    def _opened_league(self, account: int, tag: str, data: bytes) -> League | None:
        """A saved row, or ``None`` when it can't be opened."""
        try:
            told = json.loads(self._key.open_bytes(data, self._league_context(account, tag)))
            return League(
                told["platform"],
                told["leagueId"],
                told["username"],
                tuple(told["teams"]),
                told["week"],
                waivers=bool(told.get("waivers", False)),
                zone=told.get("zone", ""),
                warned=told.get("warned", 0),
                title=str(told.get("title", "")),
            )
        except (SealError, ValueError, KeyError, TypeError):
            log.warning("phone alerts: a saved league can't be opened")
            return None

    def listening(self) -> list[int]:
        """Accounts with both a phone and a league: who the loop looks at."""
        with self._lock:
            rows = self._db.execute(
                "SELECT DISTINCT account FROM leagues WHERE account IN "
                "(SELECT account FROM devices) ORDER BY account"
            ).fetchall()
        return [int(r[0]) for r in rows]

    @staticmethod
    def _told_context(account: int, league: str, kickoff: float) -> str:
        return f"phone-alerts-sent\n{account}\n{league}\n{kickoff}"

    def told(self, account: int, league: League, kickoff: float) -> Told:
        tag = self._league_key(league.platform, league.league_id)
        with self._lock:
            row = self._db.execute(
                "SELECT data FROM sent WHERE account = ? AND league = ? AND kickoff = ?",
                (account, tag, kickoff),
            ).fetchone()
        if row is None:
            return Told()
        try:
            data = json.loads(
                self._key.open_bytes(row[0], self._told_context(account, tag, kickoff))
            )
            return Told(
                data["count"],
                frozenset(data["out"]),
                data["checked"],
                float(data.get("last", 0.0)),
                bool(data.get("reminded", False)),
            )
        except (SealError, ValueError, KeyError, TypeError):
            # Can't tell what was sent: say nothing more rather than repeat it.
            return Told(count=99, checked=True)

    def tell(self, account: int, league: League, kickoff: float, told: Told) -> None:
        tag = self._league_key(league.platform, league.league_id)
        data = json.dumps(
            {
                "count": told.count,
                "out": sorted(told.out),
                "checked": told.checked,
                "last": told.last,
                "reminded": told.reminded,
            }
        ).encode()
        with self._writing() as db:
            db.execute("DELETE FROM sent WHERE kickoff < ?", (self._clock() - SENT_KEEP_SECONDS,))
            # Only while the league is still kept: it may have been turned off, or the
            # account deleted, while it was being read.
            db.execute(
                "INSERT OR REPLACE INTO sent SELECT ?, ?, ?, ? WHERE EXISTS "
                "(SELECT 1 FROM leagues WHERE account = ? AND league = ?)",
                (
                    account,
                    tag,
                    kickoff,
                    self._key.seal_bytes(data, self._told_context(account, tag, kickoff)),
                    account,
                    tag,
                ),
            )

    def kept(self, account: int) -> int:
        """Phones and leagues kept for the account."""
        return self.count(account) + len(self.leagues(account))

    def count(self, account: int) -> int:
        with self._lock:
            row = self._db.execute(
                "SELECT COUNT(*) FROM devices WHERE account = ?", (account,)
            ).fetchone()
        return int(row[0])

    def delete_account(self, account: int) -> int:
        with self._writing() as db:
            gone = db.execute("DELETE FROM devices WHERE account = ?", (account,)).rowcount
            gone += db.execute("DELETE FROM leagues WHERE account = ?", (account,)).rowcount
            db.execute("DELETE FROM sent WHERE account = ?", (account,))
        self._erase()
        return gone


@contextlib.contextmanager
def opened_push_store(path: Path | None, key: DataKey | None) -> Iterator[PushStore | None]:
    """The store for the server's life. ``None``: nothing is kept (no accounts file, or
    no data key and no file from before), or the file can't be opened. Phone alerts are
    then off; the rest of the server works."""
    store = None
    if path is not None and (key is not None or path.exists()):
        try:
            store = PushStore(path, key=key)
        except (sqlite3.Error, OSError) as exc:
            log.error("phone alerts are off: the file can't be opened (%s)", type(exc).__name__)
    try:
        yield store
    finally:
        if store is not None:
            store.close()
