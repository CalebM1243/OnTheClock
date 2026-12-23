"""What a roster change really paid, by lineups a manager could have set (docs/TRADES.md).

Each week from the decision week to the end of the regular season, both rosters (with
and without the change) start the best lineup by that week's own estimate among the
players who played, and open seats are filled from the waiver wire. The real points of
those lineups are compared. Nobody can set a lineup in hindsight, so unlike the report
card (:mod:`ontheclock.transactions.grade`) this doesn't credit a bench player for a
boom no one could have foreseen. Shared by :mod:`finder_backtest` and :mod:`backtest`.
"""

from __future__ import annotations

from collections.abc import Callable, Collection, Mapping, Sequence
from functools import partial
from typing import Protocol

from ontheclock.domain.enums import Position, RosterSlot
from ontheclock.trades.league import TradeLeague
from ontheclock.trades.lineup import WIRE_DEPTH
from ontheclock.waivers.stats import SeasonStats


class Estimate(Protocol):
    def __call__(self, player_id: str, week: int) -> float:
        """Points per game as known before ``week``."""
        ...


def payoff(
    league: TradeLeague,
    stats: SeasonStats,
    estimate: Estimate,
    before: Collection[str],
    after: Collection[str],
) -> float:
    """Real points a week the roster ``after`` gained on ``before`` from the decision
    week to the end of the regular season. ``estimate(player, week)``: points per game
    as known before that week."""
    positions = {p: x.position for p, x in league.players.items() if x.position is not None}
    seats = sorted(league.seats, key=lambda s: len(s.eligible))
    total, weeks = 0.0, 0
    for week in range(league.week, league.regular_weeks + 1):
        real = stats.week_points(week)
        believed, got = _wire(league.free, positions, real, partial(estimate, week=week))
        worth = {p: estimate(p, week) for p in {*before, *after} if p in real and p in positions}
        total += _started(seats, after, positions, worth, real, believed, got)
        total -= _started(seats, before, positions, worth, real, believed, got)
        weeks += 1
    return total / max(1, weeks)


def _wire(
    free: Collection[str],
    positions: dict[str, Position],
    real: Mapping[str, float],
    estimate: Callable[[str], float],
) -> tuple[dict[Position, float], dict[Position, float]]:
    """What the best free agents who played were believed worth, and really scored."""
    by_position: dict[Position, list[tuple[float, str]]] = {}
    for player in sorted(free):
        if player in real and player in positions:
            by_position.setdefault(positions[player], []).append((estimate(player), player))
    believed, got = {}, {}
    for position, players in by_position.items():
        top = sorted(players, key=lambda x: -x[0])[:WIRE_DEPTH]
        believed[position] = sum(v for v, _ in top) / len(top)
        got[position] = sum(real[p] for _, p in top) / len(top)
    return believed, got


def _started(
    seats: Sequence[RosterSlot],
    roster: Collection[str],
    positions: dict[str, Position],
    worth: Mapping[str, float],
    real: Mapping[str, float],
    believed: Mapping[Position, float],
    got: Mapping[Position, float],
) -> float:
    """Real points of the lineup ``roster`` would have started on ``worth``."""
    left = sorted(p for p in roster if p in worth)
    total = 0.0
    for seat in seats:
        eligible = [p for p in Position if p in seat.eligible]
        if not eligible:
            continue
        wire = max(eligible, key=lambda p: believed.get(p, 0.0))
        best, chosen = believed.get(wire, 0.0), None
        for player in left:
            if positions[player] in seat.eligible and worth[player] > best:
                best, chosen = worth[player], player
        if chosen is None:
            total += got.get(wire, 0.0)
        else:
            left.remove(chosen)
            total += real[chosen]
    return total
