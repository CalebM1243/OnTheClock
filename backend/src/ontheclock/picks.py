"""Pick the winners (issue #2232): a person's pick for each NFL game, kept per account,
and how those picks have done.

A pick can change until its game's kickoff (the caller decides what has started). One
game a week can be the "sure" one, which counts double. A tie is neither right nor
wrong, a game nobody picked is no pick, and the favorite is the one by the closing line.

Kept as the followed players are (:mod:`ontheclock.followed`): one row a week, sealed
with the server's data key when there is one, deleted with the account, and in memory on
a server with no accounts file.
"""

from __future__ import annotations

import json
import sqlite3
import threading
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

from ontheclock.damaged import verify
from ontheclock.sealing import DataKey, SealError, is_sealed
from ontheclock.sqlite_erase import erase_deleted, erase_earlier

PICKS_FILE = "picks.sqlite3"
MAX_WEEKS = 200
"""Rows one account may keep: about nine seasons."""

_SCHEMA = """
CREATE TABLE IF NOT EXISTS picks (
    account TEXT NOT NULL,
    season INTEGER NOT NULL,
    week INTEGER NOT NULL,
    data TEXT NOT NULL,
    PRIMARY KEY (account, season, week)
);
"""


class PickLimitError(ValueError):
    """The account keeps as many weeks as it may."""


@dataclass(frozen=True)
class WeekPicks:
    """One account's week: by game (``"KC@BUF"``), the club picked."""

    sides: Mapping[str, str]
    sure: str | None = None
    """The game that counts double."""


NO_PICKS = WeekPicks({})


class PickStore:
    """Picks in one SQLite file (``None``: in memory). Safe from any thread."""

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
            verify(self._db)
            erase_deleted(self._db)
            self._db.executescript(_SCHEMA)
            erase_earlier(self._db)
        except BaseException:
            self._db.close()
            raise

    def close(self) -> None:
        with self._lock:
            self._db.close()

    @staticmethod
    def _context(account: str, season: int, week: int) -> str:
        return f"picks:{account}:{season}:{week}"

    def _open(self, account: str, season: int, week: int, data: str) -> WeekPicks:
        """No picks for a row this server can't open (sealed under another key)."""
        if is_sealed(data):
            if self._key is None:
                return NO_PICKS
            try:
                data = self._key.open(data, self._context(account, season, week))
            except SealError:
                return NO_PICKS
        kept = json.loads(data)
        return WeekPicks(kept["sides"], kept.get("sure"))

    def _get(self, account: str, season: int, week: int) -> WeekPicks | None:
        row = self._db.execute(
            "SELECT data FROM picks WHERE account = ? AND season = ? AND week = ?",
            (account, season, week),
        ).fetchone()
        return None if row is None else self._open(account, season, week, row[0])

    def season(self, account: str, season: int) -> dict[int, WeekPicks]:
        with self._lock:
            rows = self._db.execute(
                "SELECT week, data FROM picks WHERE account = ? AND season = ?", (account, season)
            ).fetchall()
        return {week: self._open(account, season, week, data) for week, data in rows}

    def everything(self, account: str) -> list[tuple[int, int, WeekPicks]]:
        """Every week kept for the account, oldest first: (season, week, picks)."""
        with self._lock:
            rows = self._db.execute(
                "SELECT season, week, data FROM picks WHERE account = ? ORDER BY season, week",
                (account,),
            ).fetchall()
        return [(s, w, self._open(account, s, w, data)) for s, w, data in rows]

    def change(
        self, account: str, season: int, week: int, change: Callable[[WeekPicks], WeekPicks]
    ) -> None:
        """Replace the week with what ``change`` makes of it, in one step: two devices
        writing at once both count."""
        with self._lock:
            kept = self._get(account, season, week)
            if kept is None and self._count(account) >= MAX_WEEKS:
                raise PickLimitError("You have picks for as many weeks as we keep.")
            new = change(kept or NO_PICKS)
            data = json.dumps({"sides": dict(new.sides), "sure": new.sure})
            if self._key is not None:
                data = self._key.seal(data, self._context(account, season, week))
            self._db.execute(
                "INSERT INTO picks (account, season, week, data) VALUES (?,?,?,?) "
                "ON CONFLICT (account, season, week) DO UPDATE SET data = excluded.data",
                (account, season, week, data),
            )

    def _count(self, account: str) -> int:
        row = self._db.execute("SELECT COUNT(*) FROM picks WHERE account = ?", (account,))
        return int(row.fetchone()[0])

    def count(self, account: str) -> int:
        with self._lock:
            return self._count(account)

    def delete_account(self, account: str) -> int:
        with self._lock:
            cursor = self._db.execute("DELETE FROM picks WHERE account = ?", (account,))
            return cursor.rowcount


@dataclass(frozen=True)
class Decided:
    """A finished game, for the tally."""

    game: str
    winner: str | None
    """``None``: a tie."""
    favorite: str | None
    """``None``: neither side was favored."""


@dataclass(frozen=True)
class Tally:
    right: int = 0
    of: int = 0
    """Games picked that have a winner."""
    points: int = 0
    """``right``, with the sure game counting double."""
    favorite_right: int = 0
    """What always taking the favorite would have got of the same games."""


def tally(weeks: Sequence[tuple[WeekPicks, Sequence[Decided]]]) -> tuple[Tally, int]:
    """The record over ``weeks`` (in order, games by kickoff) and the longest run of
    right picks. A tie and a game not picked neither extend nor break a run."""
    right = of = points = favorite = run = longest = 0
    for picks, games in weeks:
        for game in games:
            side = picks.sides.get(game.game)
            if side is None or game.winner is None:
                continue
            of += 1
            favorite += game.favorite == game.winner
            if side == game.winner:
                right += 1
                points += 2 if picks.sure == game.game else 1
                run += 1
                longest = max(longest, run)
            else:
                run = 0
    return Tally(right, of, points, favorite), longest
