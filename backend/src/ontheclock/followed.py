"""The players a person follows in one of their leagues (issue #1980), kept per account.

At most :data:`MAX_PER_LEAGUE` a league, in the order they were followed, with each one's
name, position and team as they were then (so a player who drops out of the league's list
can still be named and removed). Handled as the board's notes are
(:mod:`ontheclock.board.notes`): sealed with the server's data key when there is one,
deleted with the account (registered in :mod:`ontheclock.account_data`), and kept in
memory on a server with no accounts file. With a key the league and player of a row are
keyed hashes, so the file shows neither.
"""

from __future__ import annotations

import json
import sqlite3
import threading
from collections.abc import Sequence
from dataclasses import asdict, dataclass
from pathlib import Path

from ontheclock.damaged import verify
from ontheclock.sealing import DataKey, SealError, is_sealed
from ontheclock.sqlite_erase import erase_deleted, erase_earlier

MAX_PER_LEAGUE = 30
MAX_PER_ACCOUNT = 600
"""Twenty full leagues: nobody's use, but a bound on what one account can make us keep."""
FOLLOWED_FILE = "followed.sqlite3"

_SCHEMA = """
CREATE TABLE IF NOT EXISTS followed (
    account TEXT NOT NULL,
    league TEXT NOT NULL,
    player TEXT NOT NULL,
    data TEXT NOT NULL,
    told INTEGER NOT NULL DEFAULT 1,
    PRIMARY KEY (account, league, player)
);
"""
_ADD_TOLD = "ALTER TABLE followed ADD COLUMN told INTEGER NOT NULL DEFAULT 1"


class FollowLimitError(ValueError):
    """The league, or the account, holds as many followed players as it may."""


@dataclass(frozen=True)
class Followed:
    player_id: str
    name: str
    position: str | None
    team: str | None


class FollowStore:
    """Followed players in one SQLite file (``None``: in memory). Safe from any thread."""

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
            erase_deleted(self._db)  # an unfollowed player leaves no bytes behind
            self._db.executescript(_SCHEMA)
            columns = {row[1] for row in self._db.execute("PRAGMA table_info(followed)")}
            if "told" not in columns:  # a file from before messages spoke of them
                self._db.execute(_ADD_TOLD)
            erase_earlier(self._db)
        except BaseException:
            self._db.close()
            raise

    def close(self) -> None:
        with self._lock:
            self._db.close()

    def _league(self, platform: str, league_id: str) -> str:
        plain = f"{platform}:{league_id}"
        return plain if self._key is None else self._key.tag(f"followed\n{plain}")

    def _player(self, league: str, player_id: str) -> str:
        if self._key is None:
            return player_id
        return self._key.tag(f"followed-player\n{league}\n{player_id}")

    @staticmethod
    def _context(account: str, league: str, player: str) -> str:
        return f"followed:{account}:{league}:{player}"

    def _seal(self, account: str, league: str, player: str, followed: Followed) -> str:
        text = json.dumps(asdict(followed))
        if self._key is None:
            return text
        return self._key.seal(text, self._context(account, league, player))

    def _open(self, account: str, league: str, player: str, data: str) -> Followed | None:
        """``None`` for a row this server can't open (sealed under another key)."""
        if is_sealed(data):
            if self._key is None:
                return None
            try:
                data = self._key.open(data, self._context(account, league, player))
            except SealError:
                return None
        return Followed(**json.loads(data))

    def add(
        self, account: str, platform: str, league_id: str, followed: Followed, *, free: bool = True
    ) -> None:
        """Follow a player; one already followed keeps his place. ``free``: nobody has him
        as he is followed, so no message needs to say he is (:meth:`watched`)."""
        league = self._league(platform, league_id)
        player = self._player(league, followed.player_id)
        with self._lock:
            exists = self._db.execute(
                "SELECT 1 FROM followed WHERE account = ? AND league = ? AND player = ?",
                (account, league, player),
            ).fetchone()
            if exists is None:
                self._room(account, league)
            self._db.execute(
                "INSERT INTO followed (account, league, player, data, told) VALUES (?,?,?,?,?) "
                "ON CONFLICT (account, league, player) DO UPDATE SET data = excluded.data",
                (account, league, player, self._seal(account, league, player, followed), free),
            )

    def _room(self, account: str, league: str) -> None:
        """Raise when no more may be followed. The caller holds the lock."""
        here = self._db.execute(
            "SELECT COUNT(*) FROM followed WHERE account = ? AND league = ?", (account, league)
        ).fetchone()[0]
        if here >= MAX_PER_LEAGUE:
            raise FollowLimitError(
                f"You can follow at most {MAX_PER_LEAGUE} players in a league. Unfollow one first."
            )
        if self._count(account) >= MAX_PER_ACCOUNT:
            raise FollowLimitError(
                f"You can follow at most {MAX_PER_ACCOUNT} players in all your leagues. "
                "Unfollow one first."
            )

    def remove(self, account: str, platform: str, league_id: str, player_id: str) -> None:
        league = self._league(platform, league_id)
        with self._lock:
            self._db.execute(
                "DELETE FROM followed WHERE account = ? AND league = ? AND player = ?",
                (account, league, self._player(league, player_id)),
            )

    def all(self, account: str, platform: str, league_id: str) -> list[Followed]:
        """A league's followed players, first followed first."""
        return [followed for followed, _ in self.watched(account, platform, league_id)]

    def watched(self, account: str, platform: str, league_id: str) -> list[tuple[Followed, bool]]:
        """:meth:`all`, each with whether he counts as told that he is free."""
        league = self._league(platform, league_id)
        with self._lock:
            rows = self._db.execute(
                "SELECT player, data, told FROM followed "
                "WHERE account = ? AND league = ? ORDER BY rowid",
                (account, league),
            ).fetchall()
        opened = ((self._open(account, league, p, data), bool(told)) for p, data, told in rows)
        return [(followed, told) for followed, told in opened if followed is not None]

    def set_told(
        self,
        account: str,
        platform: str,
        league_id: str,
        player_ids: Sequence[str],
        told: bool,
    ) -> None:
        league = self._league(platform, league_id)
        with self._lock:
            for player_id in player_ids:
                self._db.execute(
                    "UPDATE followed SET told = ? WHERE account = ? AND league = ? AND player = ?",
                    (told, account, league, self._player(league, player_id)),
                )

    def everything(self, account: str) -> list[list[Followed]]:
        """Every player the account follows, one list a league. The leagues themselves are
        kept only as tags, so they are not named."""
        with self._lock:
            rows = self._db.execute(
                "SELECT league, player, data FROM followed WHERE account = ? "
                "ORDER BY league, rowid",
                (account,),
            ).fetchall()
        leagues: dict[str, list[Followed]] = {}
        for league, player, data in rows:
            followed = self._open(account, league, player, data)
            if followed is not None:
                leagues.setdefault(league, []).append(followed)
        return list(leagues.values())

    def _count(self, account: str) -> int:
        row = self._db.execute("SELECT COUNT(*) FROM followed WHERE account = ?", (account,))
        return int(row.fetchone()[0])

    def count(self, account: str) -> int:
        with self._lock:
            return self._count(account)

    def delete_account(self, account: str) -> int:
        with self._lock:
            cursor = self._db.execute("DELETE FROM followed WHERE account = ?", (account,))
            return cursor.rowcount
