"""The last weekly odds per person and ESPN league, kept in memory only (like the
transaction card store): a restart forgets them until the extension sends the league
again. In the playoffs the scores the bracket needs are kept beside the odds
(:class:`~ontheclock.playoffodds.espn_title.EspnTitleInputs`: points per team and week,
never rosters), and the title odds last worked out from them."""

from __future__ import annotations

import time
from collections import OrderedDict
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from ontheclock.config import MAX_ACCOUNTS_LIMIT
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


class OddsStore:
    def __init__(self, monotonic: Callable[[], float] = time.monotonic) -> None:
        self._monotonic = monotonic
        self._by_caller: OrderedDict[str, OrderedDict[str, KeptOdds]] = OrderedDict()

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
        leagues = self._by_caller.setdefault(caller, OrderedDict())
        self._by_caller.move_to_end(caller)
        leagues[league_id] = KeptOdds(
            league_id, season, report, self._monotonic() - age, keep, inputs
        )
        leagues.move_to_end(league_id)
        while len(leagues) > MAX_LEAGUES_PER_CALLER:
            leagues.popitem(last=False)
        while len(self._by_caller) > MAX_CALLERS:
            self._by_caller.popitem(last=False)

    def get(self, caller: str, league_id: str) -> KeptOdds | None:
        self._expire(caller)
        return self._by_caller.get(caller, OrderedDict()).get(league_id)

    def count(self, caller: str) -> int:
        self._expire(caller)
        return len(self._by_caller.get(caller, {}))

    def forget(self, caller: str) -> int:
        return len(self._by_caller.pop(caller, {}))

    def drop_league(self, caller: str, league_id: str) -> bool:
        """Let one league go from memory (it comes back from its saved copy). Whether it
        was kept."""
        leagues = self._by_caller.get(caller)
        if leagues is None or leagues.pop(league_id, None) is None:
            return False
        if not leagues:
            del self._by_caller[caller]
        return True

    def _expire(self, caller: str) -> None:
        leagues = self._by_caller.get(caller)
        if leagues is None:
            return
        now = self._monotonic()
        for league_id in [k for k, v in leagues.items() if now - v.at >= v.keep]:
            del leagues[league_id]
        if not leagues:
            del self._by_caller[caller]
