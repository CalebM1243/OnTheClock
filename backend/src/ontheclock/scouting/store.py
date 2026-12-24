"""The last ESPN scouting report per person and league, kept in memory only (like the
ESPN report cards, :class:`ontheclock.transactions.store.CardStore`): ESPN past drafts
reach the server only from the extension, so the dashboard shows what it last sent. A
restart forgets the report until the extension sends the league again. Only the report
is kept (team names and habits), never the drafts; deleting an account forgets it."""

from __future__ import annotations

import time
from collections import OrderedDict
from collections.abc import Callable

from ontheclock.config import MAX_ACCOUNTS_LIMIT
from ontheclock.keep_seconds import WEEK_SECONDS
from ontheclock.scouting.report import ScoutingReport

KEEP_SECONDS = WEEK_SECONDS
MAX_LEAGUES_PER_CALLER = 10
MAX_CALLERS = MAX_ACCOUNTS_LIMIT


class ReportStore:
    def __init__(self, monotonic: Callable[[], float] = time.monotonic) -> None:
        self._monotonic = monotonic
        self._by_caller: OrderedDict[str, OrderedDict[str, tuple[float, ScoutingReport, float]]] = (
            OrderedDict()
        )

    def put(
        self,
        caller: str,
        league_id: str,
        report: ScoutingReport,
        age: float = 0.0,
        keep: float = WEEK_SECONDS,
    ) -> None:
        leagues = self._by_caller.setdefault(caller, OrderedDict())
        self._by_caller.move_to_end(caller)
        leagues[league_id] = (self._monotonic() - age, report, keep)
        leagues.move_to_end(league_id)
        while len(leagues) > MAX_LEAGUES_PER_CALLER:
            leagues.popitem(last=False)
        while len(self._by_caller) > MAX_CALLERS:
            self._by_caller.popitem(last=False)

    def get(self, caller: str, league_id: str) -> ScoutingReport | None:
        self._expire(caller)
        kept = self._by_caller.get(caller, OrderedDict()).get(league_id)
        return None if kept is None else kept[1]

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
        for league_id in [k for k, (at, _, keep) in leagues.items() if now - at >= keep]:
            del leagues[league_id]
        if not leagues:
            del self._by_caller[caller]
