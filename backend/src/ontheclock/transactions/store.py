"""The last ESPN report card per person and league, kept in memory only (like
:class:`ontheclock.waivers.espn_store.EspnWaiverStore`): a restart forgets it until the
extension sends the league again. Only the graded card is kept, never the history."""

from __future__ import annotations

import time
from collections import OrderedDict
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime

from ontheclock.config import MAX_ACCOUNTS_LIMIT
from ontheclock.transactions.draft import DraftCard
from ontheclock.transactions.report import Card

KEEP_SECONDS = 7 * 24 * 3600.0
MAX_LEAGUES_PER_CALLER = 10
MAX_CALLERS = MAX_ACCOUNTS_LIMIT


@dataclass(frozen=True)
class KeptCard:
    league_id: str
    season: int
    card: Card
    read_at: datetime
    at: float
    draft: DraftCard | None = None
    keep: float = KEEP_SECONDS
    """How long it lives: longer for a season that is over (issue #813)."""
    last_week: int = 0
    """The newest week in the history it came from (0: not known)."""


class CardStore:
    def __init__(self, monotonic: Callable[[], float] = time.monotonic) -> None:
        self._monotonic = monotonic
        self._by_caller: OrderedDict[str, OrderedDict[str, KeptCard]] = OrderedDict()

    def put(
        self,
        caller: str,
        league_id: str,
        season: int,
        card: Card,
        read_at: datetime,
        draft: DraftCard | None = None,
        age: float = 0.0,
        keep: float = KEEP_SECONDS,
        last_week: int = 0,
    ) -> None:
        leagues = self._by_caller.setdefault(caller, OrderedDict())
        self._by_caller.move_to_end(caller)
        leagues[league_id] = KeptCard(
            league_id, season, card, read_at, self._monotonic() - age, draft, keep, last_week
        )
        leagues.move_to_end(league_id)
        while len(leagues) > MAX_LEAGUES_PER_CALLER:
            leagues.popitem(last=False)
        while len(self._by_caller) > MAX_CALLERS:
            self._by_caller.popitem(last=False)

    def get(self, caller: str, league_id: str) -> KeptCard | None:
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
