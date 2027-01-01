"""The newest result per person and league, kept in memory only: what the report card,
the rivalries, the scouting report and the playoff odds stores share. A restart forgets
it until the league is sent again."""

from __future__ import annotations

import time
from collections import OrderedDict
from collections.abc import Callable
from typing import Protocol


class Dated(Protocol):
    @property
    def at(self) -> float:
        """When it was made, on the store's monotonic clock."""

    @property
    def keep(self) -> float:
        """How long it lives, in seconds."""


class LeagueMemory[E: Dated]:
    """Each store adds its own ``put`` and ``get``, and says its limits."""

    def __init__(self, monotonic: Callable[[], float] = time.monotonic) -> None:
        self._monotonic = monotonic
        self._by_caller: OrderedDict[str, OrderedDict[str, E]] = OrderedDict()

    def _limits(self) -> tuple[int, int]:
        """(most leagues per caller, most callers)."""
        raise NotImplementedError

    def _keep(self, caller: str, league_id: str, entry: E) -> None:
        max_leagues, max_callers = self._limits()
        leagues = self._by_caller.setdefault(caller, OrderedDict())
        self._by_caller.move_to_end(caller)
        leagues[league_id] = entry
        leagues.move_to_end(league_id)
        while len(leagues) > max_leagues:
            leagues.popitem(last=False)
        while len(self._by_caller) > max_callers:
            self._by_caller.popitem(last=False)

    def _entry(self, caller: str, league_id: str) -> E | None:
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
