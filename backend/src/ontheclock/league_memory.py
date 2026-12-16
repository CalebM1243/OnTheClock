"""What the extension sent per person and league, kept in this process's memory only.

Several League-page features keep the last answer the server made of an ESPN league
for the person who sent it (waiver advice, playoff odds, power-ranking weeks, practice
leagues). They share one policy, kept here: at most :data:`MAX_LEAGUES_PER_CALLER`
leagues per person and :data:`MAX_CALLERS` people (the least recently sent are dropped
first), and a league nobody sent again for the store's keep time is forgotten. Nothing
is written to disk, so a restart forgets everything until the extension sends it again.
"""

from __future__ import annotations

import time
from collections import OrderedDict
from collections.abc import Callable
from typing import Protocol

MAX_LEAGUES_PER_CALLER = 10
MAX_CALLERS = 1000


class _Stamped(Protocol):
    @property
    def at(self) -> float:
        """When it was kept, on the store's monotonic clock."""
        ...


class LeagueMemory[K: _Stamped]:
    """Kept entries per caller and league id, most recently sent last.

    A store subclasses this with its own ``put`` that builds its entry (stamped with
    :meth:`_now`) and hands it to :meth:`_keep`."""

    def __init__(
        self,
        keep_seconds: float,
        monotonic: Callable[[], float] = time.monotonic,
        *,
        max_leagues_per_caller: int = MAX_LEAGUES_PER_CALLER,
        max_callers: int = MAX_CALLERS,
    ) -> None:
        self._keep_seconds = keep_seconds
        self._monotonic = monotonic
        self._max_leagues = max_leagues_per_caller
        self._max_callers = max_callers
        self._by_caller: OrderedDict[str, OrderedDict[str, K]] = OrderedDict()

    def _now(self) -> float:
        return self._monotonic()

    def _keep(self, caller: str, league_id: str, kept: K) -> None:
        leagues = self._by_caller.setdefault(caller, OrderedDict())
        self._by_caller.move_to_end(caller)
        leagues[league_id] = kept
        leagues.move_to_end(league_id)
        while len(leagues) > self._max_leagues:
            leagues.popitem(last=False)
        while len(self._by_caller) > self._max_callers:
            self._by_caller.popitem(last=False)

    def leagues(self, caller: str) -> list[K]:
        """The caller's leagues, most recently sent first."""
        self._expire(caller)
        return list(reversed(self._by_caller.get(caller, OrderedDict()).values()))

    def get(self, caller: str, league_id: str) -> K | None:
        self._expire(caller)
        return self._by_caller.get(caller, OrderedDict()).get(league_id)

    def count(self, caller: str) -> int:
        self._expire(caller)
        return len(self._by_caller.get(caller, ()))

    def forget(self, caller: str) -> int:
        """Drop everything kept for ``caller`` (their account was deleted). How many
        leagues were dropped."""
        return len(self._by_caller.pop(caller, ()))

    def _expire(self, caller: str) -> None:
        leagues = self._by_caller.get(caller)
        if leagues is None:
            return
        now = self._monotonic()
        for league_id in [k for k, v in leagues.items() if now - v.at >= self._keep_seconds]:
            del leagues[league_id]
        if not leagues:
            del self._by_caller[caller]
