"""Mix expert consensus ranks into Sleeper's season projections.

Sleeper's projection is one forecaster's; FantasyPros' consensus rank averages many. A
rank is not a points figure, so each player's rank **within his position** is turned
into points with Sleeper's own curve: the player the experts rank k-th among running
backs gets the k-th highest running back projection in Sleeper's payload. The mix is::

    points = (1 - weight) x sleeper + weight x points_at(rank)

and every counting stat of the row is scaled by ``points / sleeper``, so a league's own
scoring still applies to the row as before.

Kickers, defenses, unranked players and rows projected under a point keep Sleeper's
numbers. So does the upside of a player who is out: the ranks can be a week old, so for
him the mix may lower the points but not raise them. That is a safety rule for ranks
older than the injury; its worth has not been measured.

**What it is worth** (issue #634, 75/25, dated August projections of 2019, 2020, 2021
and 2024, draft replay, points a season over the site alone): NFL.com +25 [+6, +43],
CBS +20 [-1, +41], ESPN +2 [-19, +22]. On Sleeper itself it was +34 in 2025 and -13
over 13 weeks of 2026 (issue #310). A small, probably positive change, not a proven
one; the 2027 test (issue #426) measures it on Sleeper.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from ontheclock.adapters.sleeper.projections import SleeperStatRow, position_of
from ontheclock.domain.enums import Position
from ontheclock.valuation.value import is_unavailable

BLEND_POSITIONS: frozenset[Position] = frozenset(
    {Position.QB, Position.RB, Position.WR, Position.TE}
)

DEFAULT_WEIGHT = 0.25
"""The ranks' share of the mix."""

MIN_POINTS = 1.0
"""Rows projected under this many PPR points are left alone: a factor on nothing is
noise."""

UNSCALED: frozenset[str] = frozenset({"gp", "cmp_pct"})
"""Stats that are not season counts: games played and a rate."""


@dataclass(frozen=True)
class BlendResult:
    rows: tuple[SleeperStatRow, ...]
    ranked: int
    """Players with a rank and a projection (the ones the mix was worked out for)."""


def _scalable(key: str) -> bool:
    return key not in UNSCALED and not key.startswith("adp_")


def _is_out(row: SleeperStatRow) -> bool:
    status = row.player.injury_status if row.player is not None else None
    return is_unavailable(status.strip() if status else None)


def blend_rows(
    rows: Sequence[SleeperStatRow],
    ranks: Mapping[str, float],
    weight: float = DEFAULT_WEIGHT,
) -> BlendResult:
    """``rows`` with each ranked player's stats scaled toward his consensus rank.

    ``ranks`` maps Sleeper player ids to the consensus rank (lower is better; only the
    order within a position is used, equal ranks by player id).
    """
    if not 0.0 <= weight <= 1.0:
        raise ValueError(f"weight must be between 0 and 1, not {weight}")
    if weight == 0.0 or not ranks:
        return BlendResult(tuple(rows), 0)
    by_position: dict[Position, list[SleeperStatRow]] = defaultdict(list)
    for row in rows:
        position = position_of(row)
        if position in BLEND_POSITIONS and row.stats.get("pts_ppr", 0.0) >= MIN_POINTS:
            by_position[position].append(row)
    factors: dict[str, float] = {}
    for listed in by_position.values():
        curve = sorted((row.stats["pts_ppr"] for row in listed), reverse=True)
        ranked = sorted(
            (row for row in listed if row.player_id in ranks),
            key=lambda row: (ranks[row.player_id], row.player_id),
        )
        for row, at_rank in zip(ranked, curve, strict=False):
            own = row.stats["pts_ppr"]
            factors[row.player_id] = ((1.0 - weight) * own + weight * at_rank) / own
    out = []
    for row in rows:
        factor = factors.get(row.player_id)
        if factor is not None and _is_out(row):
            factor = min(factor, 1.0)
        if factor is None or factor == 1.0 or row.stats.get("pts_ppr", 0.0) < MIN_POINTS:
            out.append(row)
            continue
        stats = {k: (v * factor if _scalable(k) else v) for k, v in row.stats.items()}
        out.append(row.model_copy(update={"stats": stats}))
    return BlendResult(tuple(out), len(factors))
