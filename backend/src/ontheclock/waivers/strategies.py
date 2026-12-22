"""Baseline strategies the waiver helper must beat, besides the real managers.

* :class:`DoNothing`: no moves all season; the best lineup each week from the drafted
  roster. How much real managers' moves are worth is measured against it.
* :class:`SimpleRule`: each week, the single add (with a drop when the roster is full)
  that most raises this week's expected lineup, if it raises it by at least a point,
  for the smallest bid. A fair, non-strawman rule: if the helper can't beat it, the
  rule ships instead.
* :class:`Late`: another strategy that decides its claims on news a week old (its
  lineups still use the backtest's news). Helper minus late helper is what reacting to
  news the same week is worth.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass, replace

from ontheclock.domain.enums import Position
from ontheclock.waivers.knowledge import Knowledge, News
from ontheclock.waivers.replay import Claim, SeatView, Strategy, best_lineup

CANDIDATES_PER_POSITION = 3
"""Free agents tried per position: the best by expected points this week."""


@dataclass(frozen=True)
class DoNothing:
    name: str = "nothing"

    def claims(self, view: SeatView) -> Sequence[Claim]:
        return ()


@dataclass(frozen=True)
class SimpleRule:
    name: str = "simple"
    min_gain: float = 1.0
    """Expected points this week a move must add."""

    def claims(self, view: SeatView) -> Sequence[Claim]:
        week, knowledge = view.week, view.knowledge
        worth = {p: knowledge.expected(p, week) for p in view.roster}
        base = _lineup_value(view, view.roster, worth)
        drops = _drop_order(view)
        best: tuple[float, Claim] | None = None
        for add in top_free(view, CANDIDATES_PER_POSITION):
            worth[add] = knowledge.expected(add, week)
            for drop in drops if len(view.roster) >= view.roster_cap else [None]:
                roster = (view.roster | {add}) - ({drop} if drop else set())
                gain = _lineup_value(view, roster, worth) - base
                if best is None or gain > best[0]:
                    best = (gain, Claim(add, drop, min_bid(view)))
                if drop is not None:
                    break  # only the least useful player is offered
        if best is None or best[0] < self.min_gain:
            return ()
        return (best[1],)


@dataclass(frozen=True)
class Late:
    """``inner``'s claims, decided on what was known ``delay`` weeks earlier: players'
    estimates and injury news as of then, though the free agents and the roster are
    this week's. Before week 1 only the preseason view is known."""

    inner: Strategy
    delay: int = 1
    name: str = "late"

    def __post_init__(self) -> None:
        if self.delay < 1:
            raise ValueError("delay must be at least 1 week")

    def claims(self, view: SeatView) -> Sequence[Claim]:
        if not isinstance(view.knowledge, Knowledge):
            raise TypeError("Late runs only in the backtest")
        return self.inner.claims(replace(view, knowledge=_Lagged(view.knowledge, self.delay)))


class _Lagged:
    """A :class:`Knowledge` read ``delay`` weeks behind."""

    def __init__(self, knowledge: Knowledge, delay: int) -> None:
        self._knowledge = knowledge
        self._delay = delay
        self._preseason = replace(knowledge, news=News.RESULTS, this_week=None, _cache={})

    def per_game(self, player_id: str, week: int) -> float:
        return self._knowledge.per_game(player_id, max(1, week - self._delay))

    def expected(self, player_id: str, week: int) -> float:
        return self.outlook(player_id, week, week)

    def outlook(self, player_id: str, week: int, now: int) -> float:
        then = now - self._delay
        if then >= 1:
            return self._knowledge.outlook(player_id, week, then)
        # Before the season: nobody has played, so week 1's view in ``results`` mode,
        # with his team as known then (a later trade must not show).
        stats = self._knowledge.stats
        team = stats.team_before(player_id, 1)
        if (
            team is None
            or not 1 <= week <= stats.weeks
            or team not in stats.teams_playing[week - 1]
        ):
            return 0.0
        return self._preseason.expected(player_id, 1)


def min_bid(view: SeatView) -> int:
    """The smallest bid: $0 in FAAB leagues (Sleeper allows it), nothing otherwise."""
    return 0


def top_free(view: SeatView, per_position: int) -> list[str]:
    """The best free agents by expected points this week, ``per_position`` of each
    position the lineup can start."""
    startable: set[Position] = set().union(*(slot.eligible for slot in view.seats))
    by_position: dict[Position, list[tuple[float, str]]] = {}
    for player in view.free:
        position = view.positions.get(player)
        if position in startable:
            value = view.knowledge.expected(player, view.week)
            if value > 0:
                by_position.setdefault(position, []).append((value, player))
    out: list[str] = []
    for entries in by_position.values():
        entries.sort(key=lambda e: (-e[0], e[1]))
        out.extend(p for _, p in entries[:per_position])
    return sorted(out)


def _drop_order(view: SeatView) -> list[str]:
    """Roster players by how little they are expected to score in a game (bye weeks
    don't make a player droppable), least first."""
    return sorted(view.roster, key=lambda p: (view.knowledge.per_game(p, view.week), p))


def _lineup_value(view: SeatView, roster: Iterable[str], worth: dict[str, float]) -> float:
    players = sorted(roster)
    starters = best_lineup(view.seats, players, view.positions, worth)
    return sum(worth.get(p, 0.0) for p in starters)
