"""The kept lineup advice (:mod:`ontheclock.lineups.record`), one row per account, league,
season and week.

Handled as the followed players are (:mod:`ontheclock.followed`): sealed with the server's
data key when there is one, deleted with the account, and kept in memory on a server with no
accounts file. With a key the league of a row is a keyed hash. Kept until the end of the
season after its own.
"""

from __future__ import annotations

import json
import sqlite3
import threading
from collections.abc import Callable, Mapping
from dataclasses import asdict
from datetime import date, datetime
from pathlib import Path
from typing import TYPE_CHECKING, ClassVar

from ontheclock.damaged import verify
from ontheclock.lineups.league import LineupWeek
from ontheclock.lineups.record import Advised, KeptWeek, Man, seen_week
from ontheclock.sealing import DataKey, SealError, is_sealed
from ontheclock.sqlite_erase import erase_deleted, erase_earlier

if TYPE_CHECKING:
    from _typeshed import DataclassInstance

RECORD_FILE = "advice_record.sqlite3"
MAX_WEEKS_PER_ACCOUNT = 600
"""Far above anyone's leagues; a bound on what one account can make us keep."""
MAX_BYTES_PER_ACCOUNT = 3 * 1024 * 1024
MAX_BYTES = 200 * 1024 * 1024
"""All accounts' rows together."""

_SCHEMA = """
CREATE TABLE IF NOT EXISTS weeks (
    account TEXT NOT NULL,
    league TEXT NOT NULL,
    season INTEGER NOT NULL,
    week INTEGER NOT NULL,
    size INTEGER NOT NULL,
    data TEXT NOT NULL,
    PRIMARY KEY (account, league, season, week)
);
"""
_ONE = "SELECT data, size FROM weeks WHERE account = ? AND league = ? AND season = ? AND week = ?"


class WeekStore[K: DataclassInstance]:
    """Kept weeks in one SQLite file (``None``: in memory). Safe from any thread. ``K`` is
    what a week holds: the lineup advice here, the pickups in
    :mod:`ontheclock.waivers.record_store`."""

    label: ClassVar[str]
    """Sets this store's rows apart from another's under the same data key."""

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
        return plain if self._key is None else self._key.tag(f"{self.label}\n{plain}")

    def update(
        self,
        account: str,
        platform: str,
        league_id: str,
        season: int,
        week: int,
        change: Callable[[K | None], K | None],
        today: date,
    ) -> None:
        """Replace a week's row with what ``change`` makes of it, as one step. ``change``
        giving ``None`` writes nothing. ``today``: the server's date, which alone says
        which seasons are old: a row's own season may come from an upload."""
        current = season_of(today)
        if abs(season - current) > 1:
            return
        league = self._league(platform, league_id)
        row = (account, league, season, week)
        context = f"{self.label}:" + ":".join(map(str, row))
        with self._lock:
            found = self._db.execute(_ONE, row).fetchone()
            kept = None if found is None else self._open(context, found[0])
            new = change(kept)
            if new is None or (found is None and self._count(account) >= MAX_WEEKS_PER_ACCOUNT):
                return
            text = json.dumps(asdict(new), default=datetime.isoformat)
            if self._key is not None:
                text = self._key.seal(text, context)
            self._db.execute("DELETE FROM weeks WHERE season < ?", (current - 1,))
            if self._too_big(account, len(text) - (0 if found is None else found[1])):
                return
            self._db.execute(
                "INSERT INTO weeks (account, league, season, week, size, data) "
                "VALUES (?,?,?,?,?,?) ON CONFLICT (account, league, season, week) "
                "DO UPDATE SET size = excluded.size, data = excluded.data",
                (*row, len(text), text),
            )

    def _too_big(self, account: str, more: int) -> bool:
        """Whether ``more`` bytes would pass a limit; writing less is always allowed. The
        caller holds the lock."""
        if more <= 0:
            return False
        mine = "SELECT COALESCE(SUM(size), 0) FROM weeks WHERE account = ?"
        if self._db.execute(mine, (account,)).fetchone()[0] + more > MAX_BYTES_PER_ACCOUNT:
            return True
        every = "SELECT COALESCE(SUM(size), 0) FROM weeks"
        return bool(self._db.execute(every).fetchone()[0] + more > MAX_BYTES)

    def weeks(self, account: str, platform: str, league_id: str, season: int) -> dict[int, K]:
        """A league's kept weeks of one season, by week."""
        league = self._league(platform, league_id)
        with self._lock:
            rows = self._db.execute(
                "SELECT week, data FROM weeks WHERE account = ? AND league = ? AND season = ? "
                "ORDER BY week",
                (account, league, season),
            ).fetchall()
        opened = (
            (week, self._open(f"{self.label}:{account}:{league}:{season}:{week}", data))
            for week, data in rows
        )
        return {week: kept for week, kept in opened if kept is not None}

    def everything(self, account: str) -> list[tuple[int, int, K]]:
        """Every kept week of an account, as season, week and what was kept."""
        with self._lock:
            rows = self._db.execute(
                "SELECT league, season, week, data FROM weeks WHERE account = ? "
                "ORDER BY season, week, league",
                (account,),
            ).fetchall()
        opened = (
            (season, week, self._open(f"{self.label}:{account}:{league}:{season}:{week}", data))
            for league, season, week, data in rows
        )
        return [(season, week, kept) for season, week, kept in opened if kept is not None]

    def _open(self, context: str, data: str) -> K | None:
        """``None`` for a row this server can't open (sealed under another key)."""
        if is_sealed(data):
            if self._key is None:
                return None
            try:
                data = self._key.open(data, context)
            except SealError:
                return None
        return self._read(json.loads(data))

    def _read(self, data: dict[str, object]) -> K:
        raise NotImplementedError

    def _count(self, account: str) -> int:
        row = self._db.execute("SELECT COUNT(*) FROM weeks WHERE account = ?", (account,))
        return int(row.fetchone()[0])

    def count(self, account: str) -> int:
        with self._lock:
            return self._count(account)

    def delete_account(self, account: str) -> int:
        with self._lock:
            return self._db.execute("DELETE FROM weeks WHERE account = ?", (account,)).rowcount


class RecordStore(WeekStore[KeptWeek]):
    """The kept lineup advice."""

    label = "advice-record"

    def _read(self, data: dict[str, object]) -> KeptWeek:
        return _week(data)

    def keep(
        self,
        account: str,
        platform: str,
        league_id: str,
        week: LineupWeek,
        swaps: tuple[Advised, ...],
        kickoffs: Mapping[str, datetime],
        now: datetime,
    ) -> None:
        """Keep what an answer for this person's own team advises. Best ball leagues, and
        guillotine leagues the team is out of, have no lineup to set: nothing is kept."""
        if week.best_ball or week.out or not week.season:
            return
        self.update(
            account,
            platform,
            league_id,
            week.season,
            week.week,
            lambda kept: seen_week(kept, week, swaps, kickoffs, now),
            now.date(),
        )


def season_of(today: date) -> int:
    """A season runs into the new year."""
    return today.year if today.month >= 3 else today.year - 1


def _time(text: str | None) -> datetime | None:
    return None if text is None else datetime.fromisoformat(text)


def _week(data: dict[str, object]) -> KeptWeek:
    swaps = tuple(
        Advised(
            start=Man(**s["start"]),
            sit=None if s["sit"] is None else Man(**s["sit"]),
            points=s["points"],
            out=s["out"],
            closes=_time(s["closes"]),
        )
        for s in data["swaps"]  # type: ignore[attr-defined]
    )
    return KeptWeek(
        team_id=str(data["team_id"]),
        starters=tuple(data["starters"]),  # type: ignore[arg-type]
        swaps=swaps,
        scored=data["scored"],  # type: ignore[arg-type]
        seen=_time(data["seen"]),  # type: ignore[arg-type]
    )
