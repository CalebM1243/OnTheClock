"""A Sleeper team holding more players than the league has spots (issue #1634): Sleeper
locks its lineup and pickups until someone is dropped. Who to drop and who may move
instead are named here; the advice's own numbers are not touched. A module of its own:
January's test loads :mod:`ontheclock.waivers.live`, whose classes stay as they are."""

from __future__ import annotations

from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from ontheclock.domain.enums import Position, RosterSlot
from ontheclock.inseason.seasons import finite_numbers
from ontheclock.waivers.addable import Add
from ontheclock.waivers.elimination_sleeper import is_guillotine
from ontheclock.waivers.helper import Helper
from ontheclock.waivers.keeping import DYNASTY
from ontheclock.waivers.live import (
    HELPER,
    PLAIN_HELPER,
    AfterKickoff,
    LiveKnowledge,
    LivePlayer,
    with_unlisted,
)
from ontheclock.waivers.replay import NOT_ROSTER, SeatView, lineup_seats
from ontheclock.waivers.rules import droppable

VALUED = frozenset({Position.QB, Position.RB, Position.WR, Position.TE})
"""The positions the dynasty trade values cover."""
ONE_SPOT = {Position.K: RosterSlot.K, Position.DEF: RosterSlot.DEF}
"""Positions with a spot of their own and no other."""
UNDRAFTED = frozenset({"pre_draft", "drafting"})
"""League states with no roster to be over."""


@dataclass(frozen=True)
class OverRoster:
    count: int
    """How many players too many."""
    drop: tuple[LivePlayer, ...] = ()
    """Whom to drop, the first first. Fewer than ``count`` (or none) when they can't be
    named."""
    ir: tuple[LivePlayer, ...] = ()
    """Who may go to a free injured-reserve spot instead."""
    taxi: tuple[LivePlayer, ...] = ()
    """Rookies who may go to a free taxi spot instead."""
    pickups_only: bool = False
    """The lineup sets itself or there is nothing to lock but pickups (best ball,
    guillotine)."""


def ids(team: Mapping[str, Any], key: str) -> list[str]:
    held = team.get(key)
    return [str(p) for p in held if isinstance(p, str | int)] if isinstance(held, list) else []


def extra_players(league: Mapping[str, Any], team: Mapping[str, Any]) -> int:
    """Players outside injured reserve and the taxi squad, above the league's spots.
    0 when the spots or players weren't read, or nobody has drafted yet."""
    positions = league.get("roster_positions")
    if league.get("status") in UNDRAFTED or not isinstance(positions, list):
        return 0
    spots = sum(1 for p in positions if isinstance(p, str) and p not in NOT_ROSTER)
    if not spots:
        return 0
    away = set(ids(team, "reserve")) | set(ids(team, "taxi"))
    held = [p for p in ids(team, "players") if p not in away]
    return max(0, len(held) - spots)


def pickups_only(league: Mapping[str, Any]) -> bool:
    return is_guillotine(league) or finite_numbers(league.get("settings")).get("best_ball") == 1


def _spare(view: SeatView, open_: Collection[str], gone: Collection[str]) -> str | None:
    """The weakest kicker or defense of a team with more of them than it can start."""
    left = [p for p in view.roster if p not in gone]
    spare = [
        p
        for p in open_
        for position, slot in ONE_SPOT.items()
        if view.positions.get(p) == position
        and sum(view.positions.get(q) == position for q in left) > view.seats.count(slot)
    ]
    return min(spare, key=lambda p: (view.knowledge.per_game(p, view.week), p), default=None)


def who_to_drop(
    helper: Helper,
    view: SeatView,
    count: int,
    players: Collection[str],
    values: Mapping[str, float] | None,
) -> list[str]:
    """``count`` drops, one after another, among ``players`` (those that can be named).
    ``values``: a dynasty league's trade values, lowest dropped first; ``None`` otherwise,
    and the helper's cheapest drop is taken. Kept and locked players are never named.

    Trade values hold no kickers, defenses or defenders, which is not to say they are worth
    nothing. A kicker or defense beyond the league's spots for one goes first; those the
    lineup needs are never named, nor is a defender."""
    held = set(view.roster) & set(players)
    out: list[str] = []
    for _ in range(count):
        if values is None:
            pick = helper.cheapest_drop(view, held)
        else:
            open_ = [p for p in held - set(view.locked) if droppable(view, p)]
            pick = _spare(view, open_, set(out)) or min(
                (p for p in open_ if view.positions.get(p) in VALUED),
                key=lambda p: (values.get(p, 0.0), p),
                default=None,
            )
        if pick is None:
            break
        out.append(pick)
        held.discard(pick)
    return out


def _worked_out(
    given: Mapping[str, Any],
) -> tuple[Helper, SeatView, Mapping[str, LivePlayer]]:
    """The helper, the team as it sees it and the players, from the arguments of
    :func:`~ontheclock.waivers.live.advise`, valued the way it values a drop (nobody has
    moved out of injured reserve yet)."""
    week = given["week"]
    players = with_unlisted(
        given["players"], given["unlisted"] or {}, [*given["roster"], *given["returning"]]
    )
    knowledge = given["knowledge"] or LiveKnowledge(week, players)
    plain = isinstance(knowledge, LiveKnowledge)
    helper = given["helper"] or (PLAIN_HELPER if plain else HELPER)
    started = given["started"]
    if given["add_now_first"]:
        # As in the advice: a claim runs after today's games, so it is worth nothing this week.
        later = {p for p, add in (given["addable"] or {}).items() if add in (Add.CLAIM, Add.NO)}
        started = started | (later - set(given["roster"]))
    if started:
        knowledge = AfterKickoff(knowledge, week, started)
    left_out = given["leave_out"]
    view = SeatView(
        week=week,
        remaining=tuple(range(week, given["season_end"] + 1)),
        roster=frozenset(given["roster"]),
        free=frozenset(p for p, who in players.items() if who.position not in left_out)
        - given["rostered"],
        budget=given["budget_left"],
        roster_cap=sum(1 for p in given["roster_positions"] if p not in NOT_ROSTER),
        seats=lineup_seats(given["roster_positions"]),
        positions={p: who.position for p, who in players.items() if who.position is not None},
        knowledge=knowledge,
        position_limits=given["position_limits"],
        locked=dict(given["locked"] or {}),
        frozen=given["bench_locked"] | given["keep"],
    )
    return helper, view, players


def over_roster(
    inputs: Mapping[str, Any],
    *,
    league: Mapping[str, Any],
    team: Mapping[str, Any],
    stash: Sequence[str],
    open_ir: int,
    rookies: Collection[str],
    values: Mapping[str, float] | None,
    keeps: bool,
    kept: Collection[str],
    taxi_open: bool,
) -> OverRoster | None:
    """``inputs``: the arguments the advice gave :func:`~ontheclock.waivers.live.advise`.
    ``keeps`` with nobody ``kept`` (the values couldn't be read) names no drop: this
    season's points would cut a prospect first. ``taxi_open``: players may still be moved
    to the taxi squad."""
    count = extra_players(league, team)
    if not count:
        return None
    settings = finite_numbers(league.get("settings"))
    helper, view, players = _worked_out(inputs)
    names: list[str] = []
    dynasty = settings.get("type") == DYNASTY
    if (not keeps or kept) and not (dynasty and values is None):
        names = who_to_drop(helper, view, count, players, values if dynasty else None)
    slots = int(settings.get("taxi_slots", 0)) if taxi_open else 0
    free_taxi = max(0, slots - len(ids(team, "taxi")))
    movable = [p for p in view.roster if p in players and p not in view.locked]
    to_ir = [p for p in stash if p in movable][: max(0, open_ir)]
    young = [p for p in movable if p in rookies and p not in to_ir] if free_taxi else []
    # Bench players first: moving a starter to the taxi squad takes him out of the lineup.
    started = set(ids(team, "starters"))
    young.sort(key=lambda p: (p in started, -(values or {}).get(p, 0.0), p))
    return OverRoster(
        count=count,
        drop=tuple(players[p] for p in names),
        ir=tuple(players[p] for p in to_ir[:count]),
        taxi=tuple(players[p] for p in young[: min(free_taxi, count)]),
        pickups_only=pickups_only(league),
    )
