"""The last ESPN league the extension sent, per person, for the trade analyzer: in
memory only (a restart forgets it until the extension sends the league again), like
:class:`~ontheclock.waivers.espn_store.EspnWaiverStore`, which it mirrors."""

from __future__ import annotations

import time
from collections import OrderedDict
from collections.abc import Callable, Sequence
from dataclasses import replace

from fastapi import FastAPI

from ontheclock.trades.league import TradeLeague
from ontheclock.trades.tendency import Event, tendencies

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
    """The ESPN leagues kept for the trade analyzer, and (when the person's league
    history was read) who tends to trade in each: counts of trades and moves per team
    number, nothing else of the history (:mod:`ontheclock.trades.tendency`)."""

    def __init__(self, monotonic: Callable[[], float] = time.monotonic) -> None:
        super().__init__(monotonic)
        self._events: OrderedDict[tuple[str, str], tuple[int, tuple[Event, ...], float]] = (
            OrderedDict()
        )

    def keep_events(
        self,
        caller: str,
        league_id: str,
        season: int,
        events: Sequence[Event],
        age: float = 0.0,
    ) -> None:
        """Keep a history read of ``season``. An older season's history (the person looked
        at last year) never replaces a newer one that is still kept."""
        kept = self._events.get((caller, league_id))
        if kept is not None and kept[0] > season and self._monotonic() - kept[2] < KEEP_SECONDS:
            return
        self._events[(caller, league_id)] = (season, tuple(events), self._monotonic() - age)
        self._events.move_to_end((caller, league_id))
        while len(self._events) > MAX_CALLERS:
            self._events.popitem(last=False)

    def get(self, caller: str, league_id: str) -> TradeLeague | None:
        league = super().get(caller, league_id)
        return None if league is None else self.labelled(caller, league_id, league)

    def labelled(self, caller: str, league_id: str, league: TradeLeague) -> TradeLeague:
        """``league`` with who tends to trade, when the league's history was read."""
        kept = self._events.get((caller, league_id))
        if kept is None or self._monotonic() - kept[2] >= KEEP_SECONDS or kept[0] != league.season:
            return league  # no history of this season: no label
        teams = [t.team_id for t in league.teams]
        return replace(league, tendency=tendencies(teams, kept[1], league.week))

    def forget(self, caller: str) -> int:
        """Drop everything kept for ``caller`` (their account was deleted)."""
        for key in [k for k in self._events if k[0] == caller]:
            del self._events[key]
        return super().forget(caller)


def get_trade_store_of(app: FastAPI) -> TradeLeagueStore:
    store: TradeLeagueStore | None = getattr(app.state, "espn_trades", None)
    if store is None:
        store = TradeLeagueStore()
        app.state.espn_trades = store
    return store
