"""What a strategy may know when it decides a week: only games already played, the
schedule, the preseason projections, and (in one mode) who is active this week.

Fair by construction: every estimate for week ``w`` reads results from weeks before
``w`` only. Past seasons kept no injury news, so news is simulated two ways:

* ``results``: news only as games show it. A player who played his last game is very
  likely to play; one who missed it (hurt, benched, inactive) is unlikely to.
* ``inactives``: the strategy also knows who plays this week, as if every injury and
  role report were read the moment it came out. Real news is noisier than this, so the
  gap between the two modes is an upper bound on what reacting fast to news is worth.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum
from typing import Protocol

from ontheclock.waivers.stats import SeasonStats


class Outlook(Protocol):
    """What strategies read about players: the backtest's :class:`Knowledge`, or the
    live league's view (:mod:`ontheclock.waivers.live`)."""

    def per_game(self, player_id: str, week: int) -> float: ...

    def expected(self, player_id: str, week: int) -> float: ...

    def outlook(self, player_id: str, week: int, now: int) -> float: ...


class News(StrEnum):
    RESULTS = "results"
    INACTIVES = "inactives"


PLAYED_LAST = 0.92
"""Chance to play for a player who played his team's last game (``results`` mode)."""
MISSED_LAST = 0.25
"""... and for one who missed it."""
NO_GAME_YET = 0.9
"""Week 1, or no game of his team seen yet: the preseason view."""
RECOVERY_PER_WEEK = 0.15
"""How much a missing player's chance to play grows per week ahead, up to
:data:`PLAYED_LAST`."""
PRIOR_GAMES = 4.0
"""How many games the preseason projection weighs against games played."""


@dataclass(frozen=True)
class Knowledge:
    stats: SeasonStats
    news: News = News.RESULTS
    prior_games: float = PRIOR_GAMES
    _cache: dict[tuple[str, int], float] = field(default_factory=dict, repr=False, compare=False)

    def per_game(self, player_id: str, week: int) -> float:
        """Expected points in a game he plays, from the preseason projection and his
        real games before ``week``, each game counting as much as the projection's
        ``prior_games`` share."""
        key = (player_id, week)
        if (known := self._cache.get(key)) is not None:
            return known
        value = self._per_game(player_id, week)
        self._cache[key] = value
        return value

    def _per_game(self, player_id: str, week: int) -> float:
        prior = self.stats.preseason.get(player_id)
        played = [
            pts
            for w in range(1, min(week, self.stats.weeks + 1))
            if (pts := self.stats.week_points(w).get(player_id)) is not None
        ]
        if prior is None:
            return sum(played) / len(played) if played else 0.0
        return (self.prior_games * prior + sum(played)) / (self.prior_games + len(played))

    def plays(self, player_id: str, week: int) -> float:
        """Chance he plays in ``week``: 0 on a bye; otherwise by the news mode."""
        if not self.stats.has_game(player_id, week):
            return 0.0
        if self.news is News.INACTIVES:
            return 1.0 if player_id in self.stats.week_points(week) else 0.0
        for w in range(week - 1, 0, -1):
            if self.stats.has_game(player_id, w):
                return PLAYED_LAST if player_id in self.stats.week_points(w) else MISSED_LAST
        return NO_GAME_YET

    def outlook(self, player_id: str, week: int, now: int) -> float:
        """Expected points in a later ``week``, as known when deciding week ``now``:
        nothing from week ``now`` on is read (his team as last seen before ``now``,
        his games before ``now``). A player who missed his last game is taken to come
        back step by step (:data:`RECOVERY_PER_WEEK`)."""
        if week <= now:
            return self.expected(player_id, now)
        team = self.stats.team_before(player_id, now)
        if team is None or not 1 <= week <= self.stats.weeks:
            return 0.0
        if team not in self.stats.teams_playing[week - 1]:
            return 0.0
        if self.stats.has_game(player_id, now):
            known = self.plays(player_id, now)
        else:  # a bye now: what his last game said
            known = Knowledge(self.stats, News.RESULTS, self.prior_games).plays(player_id, now + 1)
        chance = min(PLAYED_LAST, known + RECOVERY_PER_WEEK * (week - now))
        return chance * self.per_game(player_id, now)

    def expected(self, player_id: str, week: int) -> float:
        """Expected points in ``week``."""
        chance = self.plays(player_id, week)
        return 0.0 if chance == 0.0 else chance * self.per_game(player_id, week)
