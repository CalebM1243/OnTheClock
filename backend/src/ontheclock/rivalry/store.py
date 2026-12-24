"""The last ESPN rivalries per person and league, kept in memory only (like the
transaction card store): a restart forgets them until the extension sends the league
again. Only the added-up records are kept, never the games."""

from __future__ import annotations

import time
from collections import OrderedDict
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime

from ontheclock.config import MAX_ACCOUNTS_LIMIT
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


class RivalryStore:
    def __init__(self, monotonic: Callable[[], float] = time.monotonic) -> None:
        self._monotonic = monotonic
        self._by_caller: OrderedDict[str, OrderedDict[str, KeptRivalries]] = OrderedDict()

    def put(
        self,
        caller: str,
        league_id: str,
        value: LeagueRivalries,
        read_at: datetime,
        age: float = 0.0,
        keep: float = KEEP_SECONDS,
    ) -> None:
        leagues = self._by_caller.setdefault(caller, OrderedDict())
        self._by_caller.move_to_end(caller)
        leagues[league_id] = KeptRivalries(value, read_at, self._monotonic() - age, keep)
        leagues.move_to_end(league_id)
        while len(leagues) > MAX_LEAGUES_PER_CALLER:
            leagues.popitem(last=False)
        while len(self._by_caller) > MAX_CALLERS:
            self._by_caller.popitem(last=False)

    def get(self, caller: str, league_id: str) -> KeptRivalries | None:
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
