"""Who nobody took (issue #2380): the best players still free when a draft ends, by the
same season points the report grades with. A list, not advice."""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterable, Mapping, Sequence

from pydantic import Field

from ontheclock.domain.enums import DynastyDraftKind, Position, RosterSlot
from ontheclock.domain.models import DomainModel, DraftContext, RosterRequirements
from ontheclock.valuation.value import Adjusted

MOST = 25
MOST_OF: Mapping[Position, int] = {Position.K: 2, Position.DEF: 2}
"""At most this many kickers and defenses: they would crowd out everyone else."""


class LeftPlayer(DomainModel):
    player_id: str
    name: str
    position: Position
    nfl_team: str | None
    points: float
    """Projected season points, as the report counts them."""
    injury: str | None = None


def _wanted(roster: RosterRequirements) -> frozenset[Position]:
    """The positions some starting spot of the league takes."""
    return frozenset(
        position
        for slot, n in roster.slots.items()
        if n > 0 and slot is not RosterSlot.BENCH
        for position in slot.eligible
    )


def listed(context: DraftContext) -> bool:
    """A best ball league adds nobody, and a rookie draft leaves most of the league's
    players out of the room."""
    return not context.best_ball and context.dynasty_kind is not DynastyDraftKind.ROOKIE


def left_over(
    context: DraftContext, everyone: Mapping[str, Adjusted], taken: Iterable[str]
) -> tuple[LeftPlayer, ...]:
    """Best first; a player on injured reserve is left out."""
    if not listed(context):
        return ()
    gone = set(taken)
    wanted = _wanted(context.roster)
    free = sorted(
        (
            one
            for key, one in everyone.items()
            if key not in gone
            and one.baseline.name
            and one.baseline.position in wanted
            and one.points > 0
            and (one.baseline.injury or "").strip().upper() != "IR"
        ),
        key=lambda one: (-one.points, one.baseline.name),
    )
    count: Counter[Position] = Counter()
    out: list[LeftPlayer] = []
    for one in free:
        position = one.baseline.position
        if position is None or count[position] >= MOST_OF.get(position, MOST):
            continue
        count[position] += 1
        out.append(
            LeftPlayer(
                player_id=one.baseline.player_id,
                name=one.baseline.name,
                position=position,
                nfl_team=one.baseline.nfl_team,
                points=round(one.points, 1),
                injury=one.baseline.injury,
            )
        )
        if len(out) == MOST:
            break
    return tuple(out)


OMITTED: dict[str, bool] = {"x-omitted": True}
"""As ``api.lineup.OMITTED``: the key is left out when there is nothing to say."""


class Depth(DomainModel):
    """One team's season points at one position, best first."""

    position: Position
    points: tuple[float, ...] = Field(default=())


def depth_of(players: Sequence[tuple[Position | None, float]]) -> tuple[Depth, ...]:
    by_position: dict[Position, list[float]] = {}
    for position, points in players:
        if position is not None:
            by_position.setdefault(position, []).append(round(points, 1))
    return tuple(
        Depth(position=position, points=tuple(sorted(points, reverse=True)))
        for position, points in sorted(by_position.items())
    )
