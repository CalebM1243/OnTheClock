"""Deleted rows leave nothing behind in the server's SQLite files (data audit, Dec 2026).

SQLite's ``DELETE`` only marks a row's space free: the bytes (an account's name and key
hint, a sealed email, a sealed imported draft and its hashes) stay in the file until
something overwrites them, and in write-ahead-log mode older copies of the pages also
stay in the ``-wal`` file. A copy of the volume taken after someone deleted their
account would still hold them. So the stores that keep people's data:

* once per file, rewrite it whole when it is opened, which drops what was deleted before
  the server erased its deletes (:func:`erase_earlier`),
* turn on ``secure_delete``, which overwrites deleted content with zeros, and
* after a delete (or once emails kept plain have been sealed), checkpoint the log and
  truncate it (:func:`erase_log`), so no older copy of a page survives there either.
"""

from __future__ import annotations

import logging
import sqlite3

log = logging.getLogger(__name__)

ERASE_WAIT_MS = 250
"""How long to wait for another connection that still reads the log. Deletes run on the
server's event loop, beside live drafts, so not the stores' five seconds."""


def erase_deleted(db: sqlite3.Connection) -> None:
    """From now on, deleted content is overwritten with zeros (in the file and its log)."""
    db.execute("PRAGMA secure_delete=ON")


ERASED = 0x4F544345
"""``PRAGMA application_id`` of a file rewritten by :func:`erase_earlier` ("OTCE"). Not
the schema version: an older server must still open the file after a rollback."""


def erase_earlier(db: sqlite3.Connection) -> bool:
    """Rewrite a file written before deletes were erased, once, without its deleted
    rows; call as the store opens, after :func:`erase_deleted`, outside a transaction.
    Free pages are not the only place they stay (a page still in use keeps them too),
    so every file without the mark is rewritten, whatever ``freelist_count`` says.
    Best effort: a file that is busy, or a full disk, must not keep the server down, so
    it is tried again at the next open. Says whether the file is rewritten."""
    try:
        if db.execute("PRAGMA application_id").fetchone()[0] == ERASED:
            return True
        db.execute("VACUUM")
        if not erase_log(db):
            return False
        db.execute(f"PRAGMA application_id={ERASED}")
    except sqlite3.Error as exc:
        log.warning("rows deleted earlier could not be erased (%s)", type(exc).__name__)
        return False
    return True


def erase_log(db: sqlite3.Connection) -> bool:
    """Copy the log into the file and truncate it to nothing; outside a transaction.
    Best effort: another connection still reading an old page holds the log back (it
    is truncated by the next delete or checkpoint). Says whether it was truncated."""
    try:
        before = int(db.execute("PRAGMA busy_timeout").fetchone()[0])
        db.execute(f"PRAGMA busy_timeout={ERASE_WAIT_MS}")
        try:
            busy, _pages, _done = db.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchone()
        finally:
            db.execute(f"PRAGMA busy_timeout={before}")
    except sqlite3.Error as exc:
        log.warning("the database log could not be truncated (%s)", type(exc).__name__)
        return False
    return not busy
