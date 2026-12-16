"""Blend Sleeper's season projections with expert consensus ranks.

Sleeper's projection is one forecaster's. FantasyPros' expert consensus rank (ECR)
averages dozens. Averaging independent forecasts usually cuts error, and in the fair
advice backtest (docs/PROJECTION_BLEND.md) giving the consensus a quarter of the weight
won season points in both clean seasons.

A rank is not a points figure, so each player's consensus rank **within his position**
is turned into points with Sleeper's own curve: the player the experts rank k-th among
running backs gets the k-th highest running back projection in Sleeper's payload. That
uses nothing but the preseason payload itself (no fitted curve, no outcomes), keeps each
position's spread of points what Sleeper says it is, and only moves players up or down
inside their position. The blend is::

    blended = (1 - weight) x sleeper + weight x points_at(consensus rank)

and every counting stat of the row is scaled by ``blended / sleeper``, so a league's
own scoring still applies to the row as before.

Left as they are: kickers and defenses (not ranked here), rows without a projection or
with almost none (under one point: a factor on nothing is noise), and players the
consensus does not list (rookies before their first listing, deep players). A missing
or broken source leaves every row as Sleeper's.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from ontheclock.adapters.sleeper.projections import SleeperStatRow, position_of

BLEND_POSITIONS: tuple[str, ...] = ("QB", "RB", "WR", "TE")
"""Positions the consensus ranks are used for."""

DEFAULT_WEIGHT = 0.25
"""The consensus share. Chosen on accuracy before the advice backtest (best season
error in 2025; 2026 was level between 0.25 and 0.5) and not tuned on advice results."""

MIN_POINTS = 1.0
"""Rows projected under this many PPR points are left alone."""

UNSCALED: frozenset[str] = frozenset({"gp", "cmp_pct"})
"""Stats that are not season counts: a rate and games played."""

SOURCE_NAME = "FantasyPros consensus ranks"


@dataclass(frozen=True)
class BlendResult:
    rows: tuple[SleeperStatRow, ...]
    blended: int
    """How many players' rows were changed."""
    weight: float


def _scalable(key: str) -> bool:
    return key not in UNSCALED and not key.startswith("adp_")


def blend_rows(
    rows: Sequence[SleeperStatRow],
    ranks: Mapping[str, float],
    weight: float = DEFAULT_WEIGHT,
) -> BlendResult:
    """``rows`` with each ranked player's stats scaled toward his consensus rank.

    ``ranks`` maps Sleeper player ids to the consensus rank (any scale where lower is
    better: overall or within position; only the order within a position is used).
    """
    if not 0.0 <= weight <= 1.0:
        raise ValueError(f"weight must be between 0 and 1, not {weight}")
    if weight == 0.0 or not ranks:
        return BlendResult(tuple(rows), 0, weight)
    by_position: dict[str, list[SleeperStatRow]] = defaultdict(list)
    for row in rows:
        position = position_of(row)
        if position is None or position.value not in BLEND_POSITIONS:
            continue
        if row.stats.get("pts_ppr", 0.0) >= MIN_POINTS:
            by_position[position.value].append(row)
    factors: dict[int, float] = {}
    for listed in by_position.values():
        curve = sorted((row.stats["pts_ppr"] for row in listed), reverse=True)
        ranked = sorted(
            (row for row in listed if _usable_rank(ranks.get(row.player_id))),
            key=lambda row: (ranks[row.player_id], row.player_id),
        )
        for place, row in enumerate(ranked):
            own = row.stats["pts_ppr"]
            factors[id(row)] = ((1.0 - weight) * own + weight * curve[place]) / own
    out = []
    for row in rows:
        factor = factors.get(id(row))
        if factor is None or factor == 1.0:
            out.append(row)
            continue
        stats = {k: (v * factor if _scalable(k) else v) for k, v in row.stats.items()}
        out.append(row.model_copy(update={"stats": stats}))
    return BlendResult(tuple(out), len(factors), weight)


def _usable_rank(rank: float | None) -> bool:
    return rank is not None and rank == rank and 0.0 < rank < 10_000.0
