"""Who won an ESPN league's title, season by season (issue #2338).

ESPN does not say who won an earlier season to a later read, and the saved copy of a
finished season runs out after about 180 days, so the champion is written down when an
upload with a decided final arrives. One row an account, league and season; the newest
upload of a season wins. Handled as the followed players are
(:mod:`ontheclock.followed`): sealed with the server's data key when there is one,
deleted with the account (registered in :mod:`ontheclock.account_data`), and kept in
memory on a server with no accounts file.
"""

from __future__ import annotations

import json
import sqlite3
import threading
from dataclasses import dataclass
from pathlib import Path

from ontheclock.damaged import verify
from ontheclock.sealing import DataKey, SealError, is_sealed
from ontheclock.sqlite_erase import erase_deleted, erase_earlier

CHAMPIONS_FILE = "champions.sqlite3"
MAX_PER_ACCOUNT = 400
"""Forty leagues for ten seasons: nobody's use, but a bound on what we keep."""

_SCHEMA = """
CREATE TABLE IF NOT EXISTS champions (
    account TEXT NOT NULL,
    league TEXT NOT NULL,
    season INTEGER NOT NULL,
    data TEXT NOT NULL,
    PRIMARY KEY (account, league, season)
);
"""


@dataclass(frozen=True)
class Titled:
    season: int
    team: int
    """ESPN's team number that season."""
    name: str
    """The team's name that season; empty when ESPN sent none."""
    mine: bool | None = None
    """Whether it was the person's own team, as that upload numbered them; ``None``: the
    upload didn't say which team is theirs."""


class ChampionStore:
    """Champions in one SQLite file (``None``: in memory). Safe from any thread."""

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

    def _league(self, league_id: str) -> str:
        plain = f"espn:{league_id}"
        return plain if self._key is None else self._key.tag(f"champions\n{plain}")

    @staticmethod
    def _context(account: str, league: str, season: int) -> str:
        return f"champions:{account}:{league}:{season}"

    def put(self, account: str, league_id: str, champion: Titled) -> None:
        """Write a season's champion down, over whatever was there for that season."""
        league = self._league(league_id)
        data = json.dumps({"team": champion.team, "name": champion.name, "mine": champion.mine})
        if self._key is not None:
            data = self._key.seal(data, self._context(account, league, champion.season))
        with self._lock:
            self._db.execute(
                "INSERT INTO champions (account, league, season, data) VALUES (?,?,?,?) "
                "ON CONFLICT (account, league, season) DO UPDATE SET data = excluded.data",
                (account, league, champion.season, data),
            )
            self._db.execute(
                "DELETE FROM champions WHERE account = ? AND rowid NOT IN "
                "(SELECT rowid FROM champions WHERE account = ? "
                "ORDER BY season DESC, rowid DESC LIMIT ?)",
                (account, account, MAX_PER_ACCOUNT),
            )

    def _open(self, account: str, league: str, season: int, data: str) -> Titled | None:
        """``None`` for a row this server can't open (sealed under another key)."""
        if is_sealed(data):
            if self._key is None:
                return None
            try:
                data = self._key.open(data, self._context(account, league, season))
            except SealError:
                return None
        kept = json.loads(data)
        return Titled(season, kept["team"], kept["name"], kept.get("mine"))

    def of_league(self, account: str, league_id: str) -> list[Titled]:
        """The league's champions, newest season first."""
        league = self._league(league_id)
        with self._lock:
            rows = self._db.execute(
                "SELECT season, data FROM champions WHERE account = ? AND league = ? "
                "ORDER BY season DESC",
                (account, league),
            ).fetchall()
        opened = (self._open(account, league, season, data) for season, data in rows)
        return [one for one in opened if one is not None]

    def everything(self, account: str) -> list[list[Titled]]:
        """Every champion kept for the account, one list a league. The leagues themselves
        are kept only as tags, so they are not named."""
        with self._lock:
            rows = self._db.execute(
                "SELECT league, season, data FROM champions WHERE account = ? "
                "ORDER BY league, season DESC",
                (account,),
            ).fetchall()
        leagues: dict[str, list[Titled]] = {}
        for league, season, data in rows:
            one = self._open(account, league, season, data)
            if one is not None:
                leagues.setdefault(league, []).append(one)
        return list(leagues.values())

    def count(self, account: str) -> int:
        with self._lock:
            row = self._db.execute("SELECT COUNT(*) FROM champions WHERE account = ?", (account,))
            return int(row.fetchone()[0])

    def delete_account(self, account: str) -> int:
        with self._lock:
            return self._db.execute("DELETE FROM champions WHERE account = ?", (account,)).rowcount
