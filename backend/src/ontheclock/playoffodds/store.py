"""The last weekly odds per person and ESPN league, kept in memory only (like the
transaction card store): a restart forgets them until the extension sends the league
again. Only the odds are kept, never the games they came from."""

from __future__ import annotations

import time
from collections.abc import Callable
from dataclasses import dataclass

from ontheclock.league_memory import MAX_CALLERS, MAX_LEAGUES_PER_CALLER, LeagueMemory
from ontheclock.playoffodds.service import OddsReport

__all__ = ["KEEP_SECONDS", "MAX_CALLERS", "MAX_LEAGUES_PER_CALLER", "KeptOdds", "OddsStore"]

KEEP_SECONDS = 7 * 24 * 3600.0


@dataclass(frozen=True)
class KeptOdds:
    league_id: str
    season: int
    report: OddsReport
    at: float


class OddsStore(LeagueMemory[KeptOdds]):
    def __init__(self, monotonic: Callable[[], float] = time.monotonic) -> None:
        super().__init__(KEEP_SECONDS, monotonic)

    def put(self, caller: str, league_id: str, season: int, report: OddsReport) -> None:
        self._keep(caller, league_id, KeptOdds(league_id, season, report, self._now()))
