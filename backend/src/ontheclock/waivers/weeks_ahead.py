"""The weeks still to come for one team: who is on a bye, which starting spots nobody can
fill, and the best lineup each week (docs/WAIVERS.md, "Weeks ahead"; issue #1978).

A pure function of a :class:`~ontheclock.waivers.swap.Context`: nothing is read, and no
number the advice uses is changed. A later week's points are each player's usual game, with
byes and injuries counted (``view.knowledge.outlook``), not that week's own projection."""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass

from ontheclock.domain.enums import RosterSlot
from ontheclock.waivers.live import LivePlayer
from ontheclock.waivers.replay import SeatView, seated_lineup
from ontheclock.waivers.swap import Context

DEFENDER_SPOTS = frozenset({RosterSlot.DL, RosterSlot.LB, RosterSlot.DB, RosterSlot.IDP_FLEX})


@dataclass(frozen=True)
class Seated:
    slot: RosterSlot
    player: LivePlayer
    points: float


@dataclass(frozen=True)
class Ahead:
    week: int
    points: float
    """The best lineup's expected points."""
    byes: tuple[LivePlayer, ...]
    open: tuple[RosterSlot, ...]
    """Starting slots nobody on the roster with expected points can fill."""
    lineup: tuple[Seated, ...]
    """In the league's slot order."""


@dataclass(frozen=True)
class WeeksAhead:
    week: int
    """The week being played; ``weeks`` are the ones after it."""
    weeks: tuple[Ahead, ...]
    byes_known: bool
    """The schedule was read, so an empty list of byes means there are none."""
    out: str | None = None
    """Why this team has no weeks to plan (it has been knocked out)."""
    unrated: bool = False
    """The league starts defenders we have no numbers for: no week's points count them."""


def weeks_ahead(context: Context) -> WeeksAhead:
    view = context.view
    byes_known = any(p.bye_week is not None for p in context.players.values())
    if context.out is not None or not view.roster:
        return WeeksAhead(view.week, (), byes_known, context.out)
    seats = _rated(context)
    later = tuple(_week(context, seats, week) for week in view.remaining if week > view.week)
    left = Counter(view.seats) - Counter(seats)
    return WeeksAhead(view.week, later, byes_known, unrated=bool(left.keys() & DEFENDER_SPOTS))


def _rated(context: Context) -> tuple[RosterSlot, ...]:
    """The starting slots someone in the league's numbers could fill. A Sleeper league's
    defensive players have none, so their slots would read as open every week."""
    held = {p.position for p in context.players.values()}
    return tuple(slot for slot in context.view.seats if not slot.eligible.isdisjoint(held))


def _week(context: Context, seats: tuple[RosterSlot, ...], week: int) -> Ahead:
    view: SeatView = context.view
    roster = sorted(view.roster)
    worth = {p: view.knowledge.outlook(p, week, view.week) for p in roster}
    seated = seated_lineup(seats, roster, view.positions, worth)
    order = {slot: at for at, slot in reversed(list(enumerate(seats)))}
    lineup = sorted(
        (Seated(slot, context.players[p], worth[p]) for p, slot in seated),
        key=lambda s: (order[s.slot], -s.points, s.player.player_id),
    )
    filled = Counter(slot for _, slot in seated)
    empty: list[RosterSlot] = []
    for slot in seats:
        if filled[slot]:
            filled[slot] -= 1
        else:
            empty.append(slot)
    byes = tuple(
        context.players[p]
        for p in roster
        if p in context.players and context.players[p].bye_week == week
    )
    return Ahead(week, sum(s.points for s in lineup), byes, tuple(empty), tuple(lineup))
