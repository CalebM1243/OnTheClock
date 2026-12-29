"""The last weekly odds per person and ESPN league, kept in memory only (like the
transaction card store): a restart forgets them until the extension sends the league
again. In the playoffs the scores the bracket needs are kept beside the odds
(:class:`~ontheclock.playoffodds.espn_title.EspnTitleInputs`: points per team and week,
never rosters), and the title odds last worked out from them."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from ontheclock.config import MAX_ACCOUNTS_LIMIT
from ontheclock.league_memory import LeagueMemory
from ontheclock.playoffodds.service import OddsReport

KEEP_SECONDS = 7 * 24 * 3600.0
MAX_LEAGUES_PER_CALLER = 10
MAX_CALLERS = MAX_ACCOUNTS_LIMIT


@dataclass(frozen=True)
class KeptOdds:
    league_id: str
    season: int
    report: OddsReport
    at: float
    keep: float = KEEP_SECONDS
    inputs: Any = None
    """The bracket's inputs (an ``EspnTitleInputs``), when the league is in its playoffs."""
    derived: dict[str, Any] = field(default_factory=dict, compare=False)
    """The title odds last worked out from ``inputs`` and the lineups read then."""


class OddsStore(LeagueMemory[KeptOdds]):
    def _limits(self) -> tuple[int, int]:
        return MAX_LEAGUES_PER_CALLER, MAX_CALLERS

    def put(
        self,
        caller: str,
        league_id: str,
        season: int,
        report: OddsReport,
        age: float = 0.0,
        keep: float = KEEP_SECONDS,
        inputs: Any = None,
    ) -> None:
        self._keep(
            caller,
            league_id,
            KeptOdds(league_id, season, report, self._monotonic() - age, keep, inputs),
        )

    def get(self, caller: str, league_id: str) -> KeptOdds | None:
        return self._entry(caller, league_id)
