"""The last ESPN rivalries per person and league, kept in memory only (like the
transaction card store): a restart forgets them until the extension sends the league
again. Only the added-up records are kept, never the games."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from ontheclock.config import MAX_ACCOUNTS_LIMIT
from ontheclock.league_memory import LeagueMemory
from ontheclock.rivalry.service import LeagueRivalries

KEEP_SECONDS = 7 * 24 * 3600.0
MAX_LEAGUES_PER_CALLER = 10
MAX_CALLERS = MAX_ACCOUNTS_LIMIT


@dataclass(frozen=True)
class KeptRivalries:
    value: LeagueRivalries
    read_at: datetime
    at: float
    keep: float = KEEP_SECONDS
    """How long it lives: as long as the league's history when that is kept for months."""


class RivalryStore(LeagueMemory[KeptRivalries]):
    def _limits(self) -> tuple[int, int]:
        return MAX_LEAGUES_PER_CALLER, MAX_CALLERS

    def put(
        self,
        caller: str,
        league_id: str,
        value: LeagueRivalries,
        read_at: datetime,
        age: float = 0.0,
        keep: float = KEEP_SECONDS,
    ) -> None:
        self._keep(caller, league_id, KeptRivalries(value, read_at, self._monotonic() - age, keep))

    def get(self, caller: str, league_id: str) -> KeptRivalries | None:
        return self._entry(caller, league_id)

    def leagues(self, caller: str) -> list[tuple[str, KeptRivalries]]:
        """The caller's own leagues, by ESPN's league id."""
        self._expire(caller)
        return sorted(self._by_caller.get(caller, {}).items())
