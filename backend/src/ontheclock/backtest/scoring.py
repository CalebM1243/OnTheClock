"""How a drafted team really did: its best starting lineup on actual points.

With weekly stats (the fair way), a team scores, every week, the points of the best
lineup its roster could field that week, summed over the weeks: "best ball". A
starter who is hurt or on his bye scores nothing that week and his backup starts, so
bench depth counts as it does in a real season. Lineups are found exactly (an
assignment of players to starting slots, flex slots included).

Best ball starts, with hindsight, whoever scored most that week, which flatters deep
benches (a third quarterback's one good week always counts). The hindsight-free mode
(``projected``) starts, each week, the lineup the preseason projections favour among
the team's players who played that week, and scores what those starters really did:
a manager who knows who is active but not how the week will go, with no waiver moves.

With only season totals, the best lineup is found once on the totals. That is cruder: it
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
    """One week's points per Sleeper player id (rows of a weekly stats payload), for
    every player who played (``gp`` over 0) or scored.

    Sleeper leaves ``pts_std`` out of a row whose standard total is 0, so a player who
    played and scored nothing counts as having played, with his 0 (plus whatever the
    league pays beyond standard scoring, such as receptions)."""
    table = league_table(ScoringSettings(points_per_reception=ppr, te_reception_bonus=te_premium))
    out: dict[str, float] = {}
    for row in rows:
        if row.player_id in out:
            continue
        if "pts_std" not in row.stats and row.stats.get("gp", 0.0) > 0:
            row = row.model_copy(update={"stats": {**row.stats, "pts_std": 0.0}})
        points = league_points(row, table)
        if points is not None:
            out[row.player_id] = points
    return out


def team_points(
    slots: Mapping[RosterSlot, int],
    roster: Sequence[str],
    positions: Mapping[str, Position | None],
    weeks: Sequence[Mapping[str, float]],
    projected: Mapping[str, float] | None = None,
) -> float:
    """The roster's points summed over ``weeks`` (each: points per player id who
    played that week; a player missing from a week did not play).

    Without ``projected``: each week's best lineup (best ball). With it (season
    projections per player id): each week the players who played are seated by their
    projections, and what those starters scored is counted."""
    total = 0.0
    for week in weeks:
        if projected is None:
            total += lineup_points(slots, [(positions.get(p), week.get(p, 0.0)) for p in roster])
            continue
        played = [p for p in roster if p in week]
        chosen = chosen_lineup(
            slots, [(positions.get(p), _SEAT + max(projected.get(p, 0.0), 0.0)) for p in played]
        )
        total += sum(week[played[i]] for i in chosen)
    return total


_SEAT = 1e4
"""Added to every eligible player's projection so that an open slot is always filled
(a manager starts somebody), whatever his projection."""


def chosen_lineup(
    slots: Mapping[RosterSlot, int],
    players: Sequence[tuple[Position | None, float]],
) -> list[int]:
    """The players (indices) the best lineup by ``points`` starts. Nobody with
    negative points starts; a player of unknown position can't."""
    seats = [slot for slot, n in sorted(slots.items()) if slot.is_starter for _ in range(n)]
    if not seats or not players:
        return []
    worth = np.full((len(players), len(seats)), _NOT_ALLOWED)
    for i, (position, points) in enumerate(players):
        if position is None:
            continue
        for j, slot in enumerate(seats):
            if position in slot.eligible:
                worth[i, j] = max(points, 0.0)
    rows, cols = linear_sum_assignment(worth, maximize=True)
    return [int(i) for i, j in zip(rows, cols, strict=True) if worth[i, j] > 0]


def lineup_points(
    slots: Mapping[RosterSlot, int],
    players: Sequence[tuple[Position | None, float]],
) -> float:
    """Points of the best lineup ``players`` (position, season points) can field in
    ``slots``. A slot nobody can fill scores nothing, and nobody is made to start at a
    loss: a player with negative points sits."""
    return float(sum(max(players[i][1], 0.0) for i in chosen_lineup(slots, players)))


def ranks(scores: Mapping[int, float]) -> dict[int, float]:
    """1 for the highest score; tied teams share the average of their places."""
    ordered = sorted(scores.values(), reverse=True)
    out: dict[int, float] = {}
    for team, score in scores.items():
        first = ordered.index(score) + 1
        last = len(ordered) - ordered[::-1].index(score)
        out[team] = (first + last) / 2
    return out
