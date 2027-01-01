"""The leagues people have a mock of every Monday, and the drafts played
(:mod:`ontheclock.practice.monday`).

One SQLite file beside the accounts file. The leagues' team names are in it, so without
the server's data key nothing is written: the store is then in memory only. Rows are
sealed and a league is a keyed hash; the week and the account's number are plain. Deleted
with the account, and by itself when the person switches a league's mock off.
"""

from __future__ import annotations

import sqlite3
import threading
import zlib
from datetime import date
from pathlib import Path

from pydantic import ValidationError

from ontheclock.damaged import verify
from ontheclock.practice.monday import Follow, Listed, MondayDraft
from ontheclock.sealing import DataKey, SealError
from ontheclock.sqlite_erase import erase_deleted, erase_earlier

MONDAY_FILE = "monday_mocks.sqlite3"
MAX_LEAGUES = 2
"""Leagues one account may have a mock of."""
MAX_WEEKS = 40
MAX_LISTS = 2
"""This week's, and the one before it: this week's draft may have to be played again."""

_SCHEMA = """
CREATE TABLE IF NOT EXISTS monday_leagues (
    account INTEGER NOT NULL,
    league TEXT NOT NULL,
    data BLOB NOT NULL,
    PRIMARY KEY (account, league)
);
CREATE TABLE IF NOT EXISTS monday_lists (
    account INTEGER NOT NULL,
    league TEXT NOT NULL,
    week TEXT NOT NULL,
    data BLOB NOT NULL,
    PRIMARY KEY (account, league, week)
);
CREATE TABLE IF NOT EXISTS monday_weeks (
    account INTEGER NOT NULL,
    league TEXT NOT NULL,
    week TEXT NOT NULL,
    data BLOB NOT NULL,
    PRIMARY KEY (account, league, week)
);
"""


class MondayLimitError(ValueError):
    """The account has a mock of as many leagues as it may."""


class MondayStore:
    """Safe from any thread."""

    def __init__(self, path: Path | None = None, key: DataKey | None = None) -> None:
        self._key = key
        self._lock = threading.Lock()
        if key is None:
            path = None
        if path is not None:
            path.parent.mkdir(parents=True, exist_ok=True)
        self._db = sqlite3.connect(
            str(path) if path is not None else ":memory:",
            check_same_thread=False,
            isolation_level=None,
        )
        try:
            verify(self._db)  # junk or a cut-short file raises sqlite3.DatabaseError here
            erase_deleted(self._db)
            self._db.executescript(_SCHEMA)
            erase_earlier(self._db)
        except BaseException:
            self._db.close()
            raise

    def close(self) -> None:
        with self._lock:
            self._db.close()

    # -------------------------------------------------------------------- the rows

    def tag(self, platform: str, league_id: str) -> str:
        plain = f"{platform}:{league_id}"
        return plain if self._key is None else self._key.tag(f"monday\n{plain}")

    def _pack(self, text: str, *where: object) -> bytes:
        data = zlib.compress(text.encode(), 9)
        return data if self._key is None else self._key.seal_bytes(data, _context(*where))

    def _open(self, data: bytes, *where: object) -> str | None:
        """``None``: sealed under another key, or damaged."""
        try:
            if self._key is not None:
                data = self._key.open_bytes(data, _context(*where))
            return zlib.decompress(data).decode()
        except (SealError, zlib.error, UnicodeDecodeError):
            return None

    # ----------------------------------------------------------------- the leagues

    def follow(self, account: int, follow: Follow, week: date | None = None) -> None:
        """Switch a league on, or change its settings: ``week``'s draft, played from the old
        ones, is then dropped to be played again. The same settings again change nothing.
        Raises :class:`MondayLimitError`."""
        league = self.tag(follow.platform, follow.league)
        data = self._pack(follow.model_dump_json(), "follow", account, league)
        with self._lock:
            others = self._db.execute(
                "SELECT COUNT(*) FROM monday_leagues WHERE account = ? AND league != ?",
                (account, league),
            ).fetchone()[0]
            if others >= MAX_LEAGUES:
                raise MondayLimitError(
                    f"You can have a Monday mock of {MAX_LEAGUES} leagues. Switch one off first."
                )
            before = self._held(account, league)
            if before is not None and before.same_as(follow):
                return
            # An ended league that is switched on again keeps the last mock.
            if before is not None and before.ended is None and week is not None:
                self._db.execute(
                    "DELETE FROM monday_weeks WHERE account = ? AND league = ? AND week = ?",
                    (account, league, week.isoformat()),
                )
            self._db.execute(
                "INSERT INTO monday_leagues (account, league, data) VALUES (?,?,?) "
                "ON CONFLICT (account, league) DO UPDATE SET data = excluded.data",
                (account, league, data),
            )

    def followed(self, account: int, platform: str, league_id: str) -> Follow | None:
        league = self.tag(platform, league_id)
        with self._lock:
            return self._held(account, league)

    def _held(self, account: int, league: str) -> Follow | None:
        """The league as it is on now. Call with the lock."""
        row = self._db.execute(
            "SELECT data FROM monday_leagues WHERE account = ? AND league = ?", (account, league)
        ).fetchone()
        return None if row is None else self._follow(account, league, row[0])

    def end(self, account: int, follow: Follow, season: str) -> bool:
        """The league has held ``season``'s draft. Changes only a league that is still on
        with the settings of ``follow``."""
        league = self.tag(follow.platform, follow.league)
        ended = follow.model_copy(update={"ended": season})
        data = self._pack(ended.model_dump_json(), "follow", account, league)
        with self._lock:
            if self._held(account, league) != follow:
                return False
            self._db.execute(
                "UPDATE monday_leagues SET data = ? WHERE account = ? AND league = ?",
                (data, account, league),
            )
        return True

    def _follow(self, account: int, league: str, data: bytes) -> Follow | None:
        text = self._open(data, "follow", account, league)
        try:
            return None if text is None else Follow.model_validate_json(text)
        except ValidationError:
            return None

    def follows(self, account: int | None = None) -> list[tuple[int, Follow]]:
        """Every league that is on, of everybody or of one account."""
        with self._lock:
            rows = self._db.execute(
                "SELECT account, league, data FROM monday_leagues ORDER BY account, rowid"
            ).fetchall()
        found = (
            (int(a), self._follow(int(a), str(league), data))
            for a, league, data in rows
            if account is None or a == account
        )
        return [(a, follow) for a, follow in found if follow is not None]

    def drop(self, account: int, platform: str, league_id: str) -> bool:
        """Switch a league off and delete its drafts. Whether it was on."""
        league = self.tag(platform, league_id)
        with self._lock:
            gone = self._db.execute(
                "DELETE FROM monday_leagues WHERE account = ? AND league = ?", (account, league)
            ).rowcount
            for table in ("monday_lists", "monday_weeks"):
                self._db.execute(
                    f"DELETE FROM {table} WHERE account = ? AND league = ?",  # noqa: S608
                    (account, league),
                )
        return bool(gone)

    # ------------------------------------------------------------------ the drafts

    def save(self, account: int, follow: Follow, draft: MondayDraft, listed: Listed) -> bool:
        """Keep a week's draft and what it was made from. ``False``: the league was
        switched off or changed, or the account deleted, while it was played."""
        league, week = self.tag(follow.platform, follow.league), draft.week.isoformat()
        data = self._pack(
            draft.model_dump_json(exclude_defaults=True), "week", account, league, week
        )
        made_from = self._pack(listed.model_dump_json(), "list", account, league, week)
        with self._lock:
            if self._held(account, league) != follow:
                return False
            self._db.execute(
                "INSERT OR REPLACE INTO monday_weeks (account, league, week, data) "
                "VALUES (?,?,?,?)",
                (account, league, week, data),
            )
            self._db.execute(
                "INSERT OR REPLACE INTO monday_lists (account, league, week, data) "
                "VALUES (?,?,?,?)",
                (account, league, week, made_from),
            )
            for table, most in (("monday_weeks", MAX_WEEKS), ("monday_lists", MAX_LISTS)):
                self._db.execute(
                    f"DELETE FROM {table} WHERE account = ? AND league = ? AND week NOT IN "  # noqa: S608 - our own names
                    f"(SELECT week FROM {table} WHERE account = ? AND league = ? "
                    "ORDER BY week DESC LIMIT ?)",
                    (account, league, account, league, most),
                )
        return True

    def weeks(self, account: int, platform: str, league_id: str) -> list[date]:
        """The Mondays kept, newest first."""
        league = self.tag(platform, league_id)
        with self._lock:
            rows = self._db.execute(
                "SELECT week FROM monday_weeks WHERE account = ? AND league = ? ORDER BY week DESC",
                (account, league),
            ).fetchall()
        return [date.fromisoformat(str(week)) for (week,) in rows]

    def drafts(
        self, account: int, platform: str, league_id: str, wanted: list[date] | None = None
    ) -> list[MondayDraft]:
        """The drafts of the ``wanted`` Mondays (all of them), newest first."""
        league = self.tag(platform, league_id)
        with self._lock:
            rows = self._db.execute(
                "SELECT week, data FROM monday_weeks "
                "WHERE account = ? AND league = ? ORDER BY week DESC",
                (account, league),
            ).fetchall()
        out = []
        for week, data in rows:
            if wanted is not None and date.fromisoformat(week) not in wanted:
                continue
            text = self._open(data, "week", account, league, week)
            try:
                if text is not None:
                    out.append(MondayDraft.model_validate_json(text))
            except ValidationError:
                continue
        return out

    def listed(self, account: int, platform: str, league_id: str, before: date) -> Listed | None:
        """What the last draft of a Monday before ``before`` was made from."""
        league = self.tag(platform, league_id)
        with self._lock:
            row = self._db.execute(
                "SELECT week, data FROM monday_lists "
                "WHERE account = ? AND league = ? AND week < ? ORDER BY week DESC LIMIT 1",
                (account, league, before.isoformat()),
            ).fetchone()
        text = None if row is None else self._open(row[1], "list", account, league, row[0])
        try:
            return None if text is None else Listed.model_validate_json(text)
        except ValidationError:
            return None

    # ------------------------------------------------------------------ the account

    def everything(self, account: int) -> list[tuple[Follow, list[MondayDraft]]]:
        """For the account's own download."""
        return [
            (follow, self.drafts(account, follow.platform, follow.league))
            for _, follow in self.follows(account)
        ]

    def count(self, account: int) -> int:
        """Leagues that are on, and drafts kept."""
        with self._lock:
            return sum(
                int(
                    self._db.execute(
                        f"SELECT COUNT(*) FROM {table} WHERE account = ?",  # noqa: S608
                        (account,),
                    ).fetchone()[0]
                )
                for table in ("monday_leagues", "monday_weeks")
            )

    def delete_account(self, account: int) -> int:
        gone = self.count(account)
        with self._lock:
            for table in ("monday_leagues", "monday_lists", "monday_weeks"):
                self._db.execute(f"DELETE FROM {table} WHERE account = ?", (account,))  # noqa: S608
        return gone


def _context(*where: object) -> str:
    return "monday:" + ":".join(map(str, where))
