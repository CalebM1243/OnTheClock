"""Rest-of-season expected points of players, for the trade analyzer (docs/TRADES.md).

Each player's expected points in each week left (:class:`~ontheclock.waivers.live.
LiveKnowledge`: the injury status, next week's schedule, and the projection per game
for the weeks after that, the same numbers the waiver helper acts on), added up over
the regular-season weeks left (the playoff weeks when the regular season is over).

A trade's number for one side is simply the points of the players it gets minus those
it gives. That plain sum named the side that really gained more on 66% of held-out
real trades; a best-lineup projection did worse (55%), so the page shows only the sum
(docs/TRADES.md). It is an estimate from projections, not advice.
"""

from __future__ import annotations

from ontheclock.trades.league import TradeLeague
from ontheclock.waivers.knowledge import Outlook
from ontheclock.waivers.live import LiveKnowledge


class PlayerPoints:
    """Expected points of the players of one league; each player is worked out once.

    ``knowledge`` defaults to the live league's own (its players' projections); the
    trade backtest passes the time-safe :class:`~ontheclock.waivers.knowledge.Knowledge`
    of a past season instead."""

    def __init__(self, league: TradeLeague, knowledge: Outlook | None = None) -> None:
        self.league = league
        self.weeks = tuple(range(league.week, league.last_week + 1))
        self._knowledge: Outlook = knowledge or LiveKnowledge(league.week, league.players)
        self._points: dict[str, float] = {}

    def window(self) -> int:
        """Weeks counted: the regular season left, or every week left when the regular
        season is over (the playoffs only)."""
        left = sum(1 for w in self.weeks if w <= self.league.regular_weeks)
        return left if left > 0 else len(self.weeks)

    def of(self, player_id: str) -> float:
        """Expected points of the player over :meth:`window` (0 when he is unknown)."""
        if player_id not in self._points:
            now = self.league.week
            weeks = self.weeks[: self.window()]
            self._points[player_id] = sum(self._knowledge.outlook(player_id, w, now) for w in weeks)
        return self._points[player_id]
