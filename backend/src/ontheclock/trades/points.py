"""Rest-of-season expected points of players, for the trade analyzer (docs/TRADES.md).

Each player's expected points in each week left (:class:`~ontheclock.waivers.live.
LiveKnowledge` or, for Sleeper, :class:`~ontheclock.waivers.live_form.LiveForm`: the
same numbers the waiver helper acts on), added up over
the regular-season weeks left (the playoff weeks when the regular season is over).

The players' points added up (gets minus gives) are one part of a trade's number;
the other is the change in best-lineup points (:mod:`lineup`). See
:mod:`analysis` and docs/TRADES.md. Estimates from projections, not advice.
"""

from __future__ import annotations

from ontheclock.trades.league import TradeLeague
from ontheclock.waivers.knowledge import Outlook
from ontheclock.waivers.live import LiveKnowledge


class PlayerPoints:
    """Expected points of the players of one league; each player is worked out once.

    ``knowledge`` defaults to the live league's own (its ``outlook``, else its players'
    projections); the
    trade backtest passes the time-safe :class:`~ontheclock.waivers.knowledge.Knowledge`
    of a past season instead."""

    def __init__(self, league: TradeLeague, knowledge: Outlook | None = None) -> None:
        self.league = league
        self.weeks = tuple(range(league.week, league.last_week + 1))
        self.knowledge: Outlook = (
            knowledge or league.outlook or LiveKnowledge(league.week, league.players)
        )
        self._weekly: dict[str, tuple[float, ...]] = {}

    def window(self) -> int:
        """Weeks counted: the regular season left, or every week left when the regular
        season is over (the playoffs only)."""
        left = sum(1 for w in self.weeks if w <= self.league.regular_weeks)
        return left if left > 0 else len(self.weeks)

    def weekly(self, player_id: str) -> tuple[float, ...]:
        """Expected points of the player in each week left (0 when he is unknown)."""
        if player_id not in self._weekly:
            now = self.league.week
            self._weekly[player_id] = tuple(
                self.knowledge.outlook(player_id, w, now) for w in self.weeks
            )
        return self._weekly[player_id]

    def of(self, player_id: str) -> float:
        """Expected points of the player over :meth:`window`."""
        return sum(self.weekly(player_id)[: self.window()])
