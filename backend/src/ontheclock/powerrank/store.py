"""The weekly points of the last ESPN history each person sent, in memory only (like the
report-card store): a restart forgets them until the extension sends the league again.
Only team-by-week points are kept, never rosters or players."""

from __future__ import annotations

import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime

from ontheclock.league_memory import MAX_CALLERS, MAX_LEAGUES_PER_CALLER, LeagueMemory
from ontheclock.powerrank.service import LeagueWeeks

__all__ = ["KEEP_SECONDS", "MAX_CALLERS", "MAX_LEAGUES_PER_CALLER", "KeptWeeks", "PowerStore"]

KEEP_SECONDS = 7 * 24 * 3600.0


@dataclass(frozen=True)
class KeptWeeks:
    league: LeagueWeeks
    season: int
    read_at: datetime
    at: float


class PowerStore(LeagueMemory[KeptWeeks]):
    def __init__(self, monotonic: Callable[[], float] = time.monotonic) -> None:
        super().__init__(KEEP_SECONDS, monotonic)

    def put(
        self, caller: str, league_id: str, season: int, league: LeagueWeeks, read_at: datetime
    ) -> None:
        self._keep(caller, league_id, KeptWeeks(league, season, read_at, self._now()))
