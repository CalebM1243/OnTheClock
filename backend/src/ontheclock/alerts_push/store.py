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
from pathlib import Path

from ontheclock.alerts_push.webpush import Subscription, VapidKey
from ontheclock.sealing import DataKey, SealError
from ontheclock.sqlite_erase import erase_deleted, erase_earlier, erase_log

log = logging.getLogger(__name__)

PUSH_FILE = "phone_alerts.sqlite3"
MAX_DEVICES = 5
"""Per account; a sixth phone takes the place of the one added longest ago."""
BUSY_TIMEOUT_MS = 2000

_SCHEMA = """
CREATE TABLE IF NOT EXISTS server (name TEXT PRIMARY KEY, data BLOB NOT NULL);
CREATE TABLE IF NOT EXISTS devices (
    device TEXT PRIMARY KEY,
    account INTEGER NOT NULL,
    added REAL NOT NULL,
    data BLOB NOT NULL
);
"""
_KEY_CONTEXT = "phone-alerts\nsigning-key"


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
                    db.execute("DELETE FROM devices")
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

    def count(self, account: int) -> int:
        with self._lock:
            row = self._db.execute(
                "SELECT COUNT(*) FROM devices WHERE account = ?", (account,)
            ).fetchone()
        return int(row[0])

    def delete_account(self, account: int) -> int:
        with self._writing() as db:
            gone = db.execute("DELETE FROM devices WHERE account = ?", (account,)).rowcount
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
