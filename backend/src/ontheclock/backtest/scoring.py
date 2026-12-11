"""How a drafted team really did: its best starting lineup on actual points.

With weekly stats (the fair way), a team scores, every week, the points of the best
lineup its roster could field that week, summed over the weeks: "best ball". A
starter who is hurt or on his bye scores nothing that week and his backup starts, so
bench depth counts as it does in a real season. Lineups are found exactly (an
assignment of players to starting slots, flex slots included).

With only season totals, the same is done once on the totals. That is cruder: it
can't see byes or which weeks a player missed, and it undervalues depth.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence

import numpy as np
from scipy.optimize import linear_sum_assignment

from ontheclock.adapters.sleeper.projections import (
    SleeperStatRow,
    league_points,
    league_table,
    season_baselines,
)
from ontheclock.domain.enums import Position, RosterSlot
from ontheclock.domain.models import ScoringSettings

_NOT_ALLOWED = -1e9


def points_by_player(
    rows: Sequence[SleeperStatRow], *, ppr: float, te_premium: float = 0.0
) -> dict[str, float]:
    """Season points per Sleeper player id from a stats (or projections) payload, in a
    league that pays ``ppr`` per reception and ``te_premium`` more per TE reception."""
    board = season_baselines(
        rows, ScoringSettings(points_per_reception=ppr, te_reception_bonus=te_premium)
    )
    return {one.player_id.removeprefix("sleeper:"): one.points for one in board.baselines}


def week_points(
    rows: Sequence[SleeperStatRow], *, ppr: float, te_premium: float = 0.0
) -> dict[str, float]:
    """One week's points per Sleeper player id (rows of a weekly stats payload)."""
    table = league_table(ScoringSettings(points_per_reception=ppr, te_reception_bonus=te_premium))
    out: dict[str, float] = {}
    for row in rows:
        points = league_points(row, table)
        if points is not None and row.player_id not in out:
            out[row.player_id] = points
    return out


def team_points(
    slots: Mapping[RosterSlot, int],
    roster: Sequence[str],
    positions: Mapping[str, Position | None],
    weeks: Sequence[Mapping[str, float]],
) -> float:
    """The roster's best-lineup points summed over ``weeks`` (each: points per player
    id; a player missing from a week scored nothing)."""
    return sum(
        lineup_points(slots, [(positions.get(pid), week.get(pid, 0.0)) for pid in roster])
        for week in weeks
    )


def lineup_points(
    slots: Mapping[RosterSlot, int],
    players: Sequence[tuple[Position | None, float]],
) -> float:
    """Points of the best lineup ``players`` (position, season points) can field in
    ``slots``. A slot nobody can fill scores nothing, and nobody is made to start at a
    loss: a player with negative points sits."""
    seats = [slot for slot, n in sorted(slots.items()) if slot.is_starter for _ in range(n)]
    if not seats or not players:
        return 0.0
    worth = np.full((len(players), len(seats)), _NOT_ALLOWED)
    for i, (position, points) in enumerate(players):
        if position is None:
            continue
        for j, slot in enumerate(seats):
            if position in slot.eligible:
                worth[i, j] = max(points, 0.0)
    rows, cols = linear_sum_assignment(worth, maximize=True)
    return float(sum(max(worth[i, j], 0.0) for i, j in zip(rows, cols, strict=True)))


def ranks(scores: Mapping[int, float]) -> dict[int, float]:
    """1 for the highest score; tied teams share the average of their places."""
    ordered = sorted(scores.values(), reverse=True)
    out: dict[int, float] = {}
    for team, score in scores.items():
        first = ordered.index(score) + 1
        last = len(ordered) - ordered[::-1].index(score)
        out[team] = (first + last) / 2
    return out
