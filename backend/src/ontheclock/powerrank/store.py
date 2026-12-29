"""The weekly points of the last ESPN history each person sent, in memory only (like the
report-card store): a restart forgets them until the extension sends the league again.
Only team-by-week points are kept, never rosters or players."""

from __future__ import annotations

import time
from collections import OrderedDict
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime

from ontheclock.config import MAX_ACCOUNTS_LIMIT
from ontheclock.powerrank.service import LeagueWeeks

KEEP_SECONDS = 7 * 24 * 3600.0
MAX_LEAGUES_PER_CALLER = 10
MAX_CALLERS = MAX_ACCOUNTS_LIMIT


@dataclass(frozen=True)
class KeptWeeks:
    league: LeagueWeeks
    season: int
    read_at: datetime
    at: float
    keep: float = KEEP_SECONDS
    final_week: int = 0
    """The league's own last week (0: not known), for "ended after week N"."""
    name: str | None = None
    """The league's own name; ``None``: not said (an older extension)."""
    team: int | None = None
    """The person's own team in ``season``; ``None``: not said."""
    teams: int | None = None
    """How many teams the league had."""
    keepers: int | None = None
    """How many players each team keeps; ``None``: not said."""


class PowerStore:
    def __init__(self, monotonic: Callable[[], float] = time.monotonic) -> None:
        self._monotonic = monotonic
        self._by_caller: OrderedDict[str, OrderedDict[str, KeptWeeks]] = OrderedDict()

    def put(
        self,
        caller: str,
        league_id: str,
        season: int,
        league: LeagueWeeks,
        read_at: datetime,
        age: float = 0.0,
        keep: float = KEEP_SECONDS,
        final_week: int = 0,
        name: str | None = None,
        team: int | None = None,
        teams: int | None = None,
        keepers: int | None = None,
    ) -> None:
        leagues = self._by_caller.setdefault(caller, OrderedDict())
        self._by_caller.move_to_end(caller)
        leagues[league_id] = KeptWeeks(
            league,
            season,
            read_at,
            self._monotonic() - age,
            keep,
            final_week,
            name,
            team,
            teams,
            keepers,
        )
        leagues.move_to_end(league_id)
        while len(leagues) > MAX_LEAGUES_PER_CALLER:
            leagues.popitem(last=False)
        while len(self._by_caller) > MAX_CALLERS:
            self._by_caller.popitem(last=False)

    def get(self, caller: str, league_id: str) -> KeptWeeks | None:
        leagues = self._by_caller.get(caller)
        if leagues is None:
            return None
        kept = leagues.get(league_id)
        if kept is not None and self._monotonic() - kept.at >= kept.keep:
            del leagues[league_id]
            if not leagues:
                del self._by_caller[caller]
            return None
        return kept

    def finished(self, caller: str) -> list[tuple[str, KeptWeeks]]:
        """The caller's leagues whose whole season is in the history kept (issue #813),
        most recently read first."""
        found = [
            (league_id, kept)
            for league_id in list(self._by_caller.get(caller, {}))
            if (kept := self.get(caller, league_id)) is not None and kept.keep > KEEP_SECONDS
        ]
        return sorted(found, key=lambda pair: pair[1].read_at, reverse=True)

    def count(self, caller: str) -> int:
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
