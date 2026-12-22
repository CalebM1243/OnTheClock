"""The last ESPN league the extension sent, per person, for the trade analyzer: in
memory only (a restart forgets it until the extension sends the league again), like
:class:`~ontheclock.waivers.espn_store.EspnWaiverStore`, which it mirrors."""

from __future__ import annotations

import time
from collections import OrderedDict
from collections.abc import Callable

from fastapi import FastAPI

from ontheclock.trades.league import TradeLeague

KEEP_SECONDS = 7 * 24 * 3600.0
MAX_LEAGUES_PER_CALLER = 10
MAX_CALLERS = 1000


class CallerLeagues[L]:
    """One league of any kind per caller and league id, in memory, for a while."""

    def __init__(self, monotonic: Callable[[], float] = time.monotonic) -> None:
        self._monotonic = monotonic
        self._by_caller: OrderedDict[str, OrderedDict[str, tuple[L, float]]] = OrderedDict()

    def put(self, caller: str, league_id: str, league: L, age: float = 0.0) -> None:
        leagues = self._by_caller.setdefault(caller, OrderedDict())
        self._by_caller.move_to_end(caller)
        leagues[league_id] = (league, self._monotonic() - age)
        leagues.move_to_end(league_id)
        while len(leagues) > MAX_LEAGUES_PER_CALLER:
            leagues.popitem(last=False)
        while len(self._by_caller) > MAX_CALLERS:
            self._by_caller.popitem(last=False)

    def get(self, caller: str, league_id: str) -> L | None:
        leagues = self._by_caller.get(caller)
        if leagues is None:
            return None
        kept = leagues.get(league_id)
        if kept is None:
            return None
        if self._monotonic() - kept[1] >= KEEP_SECONDS:
            del leagues[league_id]
            if not leagues:
                del self._by_caller[caller]
            return None
        return kept[0]

    def count(self, caller: str) -> int:
        return len(self._by_caller.get(caller, {}))

    def forget(self, caller: str) -> int:
        """Drop everything kept for ``caller`` (their account was deleted)."""
        return len(self._by_caller.pop(caller, {}))


class TradeLeagueStore(CallerLeagues[TradeLeague]):
    """The ESPN leagues kept for the trade analyzer."""

    def forget(self, caller: str) -> int:
        """Drop everything kept for ``caller`` (their account was deleted)."""
        return super().forget(caller)


def get_trade_store_of(app: FastAPI) -> TradeLeagueStore:
    store: TradeLeagueStore | None = getattr(app.state, "espn_trades", None)
    if store is None:
        store = TradeLeagueStore()
        app.state.espn_trades = store
    return store
