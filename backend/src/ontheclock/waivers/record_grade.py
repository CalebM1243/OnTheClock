"""How the advised pickups turned out (issue #2184).

For each pickup, over the four weeks from the one it was advised for: what he scored in
the weeks he would have been in the best lineup, less what the player to be dropped gave
there. Both lineups are picked by what was really scored. Every advised pickup is graded,
made or not, good or bad.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Literal

from ontheclock.domain.enums import Position, RosterSlot
from ontheclock.waivers.record import KeptPickups, Pickup
from ontheclock.waivers.replay import best_lineup

SPAN = 4
"""Weeks graded from the advised one."""
LAST_WEEK = 17
"""The last week of a fantasy season: the four weeks end with it."""

By = Literal["you", "other", "nobody"]


@dataclass(frozen=True)
class PlayedWeek:
    mine: frozenset[str]
    """The team's roster that week."""
    others: frozenset[str]
    """Everyone on another team."""
    points: Mapping[str, float]
    """Real points in the league's scoring; a player left out scored nothing."""
    unknown: frozenset[str] = field(default_factory=frozenset)
    """Players whose points that week can't be told: no pickup of theirs counts it."""


@dataclass(frozen=True)
class GradedPickup:
    week: int
    pickup: Pickup
    points: float | None
    """``None``: no week of the four can be graded yet."""
    weeks: int
    by: By | None
    lost: bool
    """Claimed and not won: somebody with a better claim got him."""


@dataclass(frozen=True)
class PickupTotals:
    advised: int
    made: int
    made_points: float
    scored: int
    """Pickups with points, leaving out the claims not won."""
    all_points: float
    lost: int


def advised_in(kept: KeptPickups) -> tuple[Pickup, ...]:
    """The week's pickups, each player once: the look before the claims, then Sunday's."""
    seen: dict[str, Pickup] = {}
    for look in (kept.main, kept.sunday):
        for pickup in look.pickups if look else ():
            seen.setdefault(pickup.add.player_id, pickup)
    return tuple(seen.values())


def grade_pickup(
    week: int,
    pickup: Pickup,
    seats: Sequence[RosterSlot],
    positions: Mapping[str, Position],
    played: Mapping[int, PlayedWeek],
    *,
    made_seen: bool,
    claim_failed: bool,
) -> GradedPickup:
    """``played``: the finished weeks that could be read, by week number."""
    add = pickup.add.player_id
    wanted = {add} | ({pickup.drop.player_id} if pickup.drop else set())
    finished = [played[w] for w in range(week, min(week + SPAN, LAST_WEEK + 1)) if w in played]
    span = [w for w in finished if not wanted & w.unknown]
    mine = made_seen or any(add in w.mine for w in finished)
    by: By | None = "you" if mine else None
    if by is None and finished:
        by = "other" if any(add in w.others for w in finished) else "nobody"
    points = sum(_gain(pickup, seats, positions, w) for w in span) if span else None
    return GradedPickup(
        week,
        pickup,
        None if points is None else round(points, 2),
        len(span),
        by,
        lost=claim_failed and not mine,
    )


def _gain(
    pickup: Pickup,
    seats: Sequence[RosterSlot],
    positions: Mapping[str, Position],
    week: PlayedWeek,
) -> float:
    add = pickup.add.player_id
    drop = None if pickup.drop is None else pickup.drop.player_id

    def given(player: str, instead_of: str | None) -> float:
        roster = (week.mine - {instead_of}) | {player}
        starts = best_lineup(seats, [p for p in roster if p], positions, week.points)
        return week.points.get(player, 0.0) if player in starts else 0.0

    return given(add, drop) - (0.0 if drop is None else given(drop, add))


def pickup_totals(graded: Sequence[GradedPickup]) -> PickupTotals:
    made = [g for g in graded if g.by == "you"]
    scored = [g for g in graded if g.points is not None and not g.lost]
    return PickupTotals(
        advised=len(graded),
        made=len(made),
        made_points=round(sum(g.points or 0.0 for g in made), 2),
        scored=len(scored),
        all_points=round(sum(g.points or 0.0 for g in scored), 2),
        lost=sum(g.lost for g in graded),
    )
