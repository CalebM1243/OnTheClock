"""The kept chance lines (:mod:`ontheclock.lineups.chance_line`), one row per account,
league, season and week.

Handled as the advice record is (:mod:`ontheclock.lineups.record_store`): sealed with the
server's data key when there is one, deleted with the account, in memory on a server with
no accounts file. A league keeps its last :data:`WEEKS_KEPT` weeks and the season's best
comeback.
"""

from __future__ import annotations

import json
import sqlite3
import threading
from collections.abc import Callable
from dataclasses import asdict
from datetime import date, datetime
from pathlib import Path

from ontheclock.damaged import verify
from ontheclock.lineups.chance_line import Line, Point, comeback
from ontheclock.lineups.record_store import season_of
from ontheclock.sealing import DataKey, SealError, is_sealed
from ontheclock.sqlite_erase import erase_deleted, erase_earlier

CHANCE_FILE = "chance_lines.sqlite3"
WEEKS_KEPT = 3
MAX_ROWS_PER_ACCOUNT = 100
MAX_ROWS = 20_000
MAX_BYTES_PER_ACCOUNT = 3 * 1024 * 1024
MAX_BYTES = 200 * 1024 * 1024
"""All accounts' rows together."""

_SCHEMA = """
CREATE TABLE IF NOT EXISTS lines (
    account TEXT NOT NULL,
    league TEXT NOT NULL,
    season INTEGER NOT NULL,
    week INTEGER NOT NULL,
    comeback REAL NOT NULL,
    size INTEGER NOT NULL,
    data TEXT NOT NULL,
    PRIMARY KEY (account, league, season, week)
);
"""
_ONE = "SELECT data, size FROM lines WHERE account = ? AND league = ? AND season = ? AND week = ?"


class ChanceStore:
    """Kept lines in one SQLite file (``None``: in memory). Safe from any thread."""

    def __init__(self, path: Path | None = None, key: DataKey | None = None) -> None:
        self._key = key
        self._lock = threading.Lock()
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

    def _league(self, platform: str, league_id: str) -> str:
        plain = f"{platform}:{league_id}"
        return plain if self._key is None else self._key.tag(f"chance-line\n{plain}")

    def update(
        self,
        account: str,
        platform: str,
        league_id: str,
        season: int,
        week: int,
        change: Callable[[Line | None], Line | None],
        today: date,
    ) -> None:
        """Replace a week's line with what ``change`` makes of it, as one step. ``change``
        giving ``None`` writes nothing. ``today``: the server's date, which alone says
        which seasons are old: a row's own season may come from an upload."""
        current = season_of(today)
        if abs(season - current) > 1:
            return
        league = self._league(platform, league_id)
        row = (account, league, season, week)
        context = _context(row)
        with self._lock:
            found = self._db.execute(_ONE, row).fetchone()
            new = change(None if found is None else self._open(context, found[0]))
            if new is None or (found is None and self._full(account)):
                return
            text = json.dumps(asdict(new), default=datetime.isoformat)
            if self._key is not None:
                text = self._key.seal(text, context)
            self._db.execute("DELETE FROM lines WHERE season < ?", (current,))
            if self._too_big(account, len(text) - (0 if found is None else found[1])):
                return
            self._db.execute(
                "INSERT INTO lines (account, league, season, week, comeback, size, data) "
                "VALUES (?,?,?,?,?,?,?) ON CONFLICT (account, league, season, week) "
                "DO UPDATE SET comeback = excluded.comeback, size = excluded.size, "
                "data = excluded.data",
                (*row, comeback(new), len(text), text),
            )
            if found is None:
                self._prune(account, league, week)

    def _too_big(self, account: str, more: int) -> bool:
        """Whether ``more`` bytes would pass a limit; writing less is always allowed. The
        caller holds the lock."""
        if more <= 0:
            return False
        mine = "SELECT COALESCE(SUM(size), 0) FROM lines WHERE account = ?"
        if self._db.execute(mine, (account,)).fetchone()[0] + more > MAX_BYTES_PER_ACCOUNT:
            return True
        every = "SELECT COALESCE(SUM(size), 0) FROM lines"
        return bool(self._db.execute(every).fetchone()[0] + more > MAX_BYTES)

    def _prune(self, account: str, league: str, week: int) -> None:
        """Drop this league's weeks older than the last few but for its best comeback.
        The caller holds the lock."""
        old = week - WEEKS_KEPT
        self._db.execute(
            "DELETE FROM lines WHERE account = ? AND league = ? AND week <= ? AND week NOT IN "
            "(SELECT week FROM lines WHERE account = ? AND league = ? AND comeback > 0 "
            "ORDER BY comeback DESC, week DESC LIMIT 1)",
            (account, league, old, account, league),
        )

    def _full(self, account: str) -> bool:
        total = self._db.execute("SELECT COUNT(*) FROM lines").fetchone()[0]
        return total >= MAX_ROWS or self._count(account) >= MAX_ROWS_PER_ACCOUNT

    def line(
        self, account: str, platform: str, league_id: str, season: int, week: int
    ) -> Line | None:
        row = (account, self._league(platform, league_id), season, week)
        with self._lock:
            found = self._db.execute(_ONE, row).fetchone()
        return None if found is None else self._open(_context(row), found[0])

    def everything(self, account: str) -> list[tuple[int, int, Line]]:
        """Every kept line of an account, as season, week and the line."""
        with self._lock:
            rows = self._db.execute(
                "SELECT league, season, week, data FROM lines WHERE account = ? "
                "ORDER BY season, week, league",
                (account,),
            ).fetchall()
        opened = (
            (season, week, self._open(_context((account, league, season, week)), data))
            for league, season, week, data in rows
        )
        return [(season, week, line) for season, week, line in opened if line is not None]

    def _open(self, context: str, data: str) -> Line | None:
        """``None`` for a row this server can't open (sealed under another key)."""
        if is_sealed(data):
            if self._key is None:
                return None
            try:
                data = self._key.open(data, context)
            except SealError:
                return None
        kept = json.loads(data)
        return Line(
            team_id=kept["team_id"],
            points=tuple(
                Point(
                    **{
                        **p,
                        "at": datetime.fromisoformat(p["at"]),
                        "until": datetime.fromisoformat(p["until"]),
                    }
                )
                for p in kept["points"]
            ),
            names=kept["names"],
        )

    def _count(self, account: str) -> int:
        row = self._db.execute("SELECT COUNT(*) FROM lines WHERE account = ?", (account,))
        return int(row.fetchone()[0])

    def count(self, account: str) -> int:
        with self._lock:
            return self._count(account)

    def delete_account(self, account: str) -> int:
        with self._lock:
            return self._db.execute("DELETE FROM lines WHERE account = ?", (account,)).rowcount


def _context(row: tuple[str, str, int, int]) -> str:
    return "chance-line:" + ":".join(map(str, row))
