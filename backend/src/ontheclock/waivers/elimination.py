"""Guillotine (ESPN "Knockout") leagues: who is still in, and what each team can bid.

The lowest score each week is out and that roster goes to waivers, so the League page
and the bid advice need the format, who is out, and every living team's money and
waiver rank. All of it comes from the extension's snapshot (docs/WAIVERS.md).
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, replace
from datetime import datetime
from functools import partial
from typing import Any

from ontheclock.waivers.alerts import following
from ontheclock.waivers.espn import (
    EspnSnapshotTeam,
    EspnWaiverSnapshot,
    SleeperStatus,
    espn_advice,
    espn_inputs,
    kickoffs,
    locked_players,
)
from ontheclock.waivers.guillotine_bids import guillotine_bids
from ontheclock.waivers.live import LiveAdvice
from ontheclock.waivers.matchup import WeekLines

ALL_PLAY = "WEEKLY_ALL_PLAY_POINTS"
"""ESPN's scoring type for Knockout leagues. Its plain "all play" leagues use it too."""
KNOCKOUT_TYPE = 6
"""ESPN's ``createdAsLeagueType`` of a Knockout league."""
LAST_NFL_WEEK = 18


@dataclass(frozen=True)
class LivingTeam:
    team_id: int
    players: tuple[int, ...]
    """The whole roster, IR included."""
    reserve: tuple[int, ...]
    budget_left: int | None
    """FAAB left, as ESPN's Budget column shows it; ``None`` when the league uses none or
    ESPN didn't send the team's counter."""
    waiver_rank: int | None


@dataclass(frozen=True)
class EliminationState:
    week: int
    """The current week, not yet decided."""
    final_week: int
    alive: tuple[LivingTeam, ...]
    out: Mapping[int, int | None]
    """Team id -> the week it went out (``None``: not said)."""

    @property
    def weeks_left(self) -> int:
        """Weeks still to be played, the current one included."""
        return self.final_week - self.week + 1


@dataclass(frozen=True)
class GuillotineView:
    """What the Waivers tab shows of a guillotine league."""

    state: EliminationState
    my_team: int
    names: Mapping[int, str]
    """Team id -> the name ESPN shows (never a manager's); ``Team N`` without one."""
    uses_faab: bool
    over: bool
    """One team is left, or the league's last week is past."""


def guillotine_view(snapshot: EspnWaiverSnapshot) -> GuillotineView | None:
    """From the snapshot as sent: :func:`league_advice` works on a trimmed copy."""
    state = elimination_state(snapshot)
    if state is None:
        return None
    names = {t.id: (t.name or "").strip() or f"Team {t.id}" for t in snapshot.teams}
    return GuillotineView(
        state=state,
        my_team=snapshot.team_id,
        names=names,
        uses_faab=snapshot.faab_budget is not None,
        over=len(state.alive) == 1
        or snapshot.period > (snapshot.final_scoring_period or LAST_NFL_WEEK),
    )


def is_guillotine(snapshot: EspnWaiverSnapshot) -> bool:
    """A Knockout league. ESPN's league type 6 is enough on its own, whatever the
    scoring type says. Without a type, an all-play league is taken for one; with
    another type, only an all-play league that has knocked a team out is."""
    if snapshot.league_type == KNOCKOUT_TYPE:
        return True
    if snapshot.scoring_type != ALL_PLAY:
        return False
    if snapshot.league_type is None:
        return True
    return any((t.eliminated_in_week or 0) > 0 for t in snapshot.teams)


def elimination_state(snapshot: EspnWaiverSnapshot) -> EliminationState | None:
    """``None`` for other leagues, and when the read says nobody is left (nonsense).

    A team is out when ESPN marks it so for a week up to the current one. Only when
    ESPN says nothing about a team does an empty roster count, past the league's first
    week and while other teams have players: when unsure, a team is still in.
    """
    if not is_guillotine(snapshot):
        return None
    week = snapshot.period
    first = snapshot.first_scoring_period
    may_guess = first is not None and week > first and any(t.players for t in snapshot.teams)
    out: dict[int, int | None] = {}
    alive: list[LivingTeam] = []
    for team in snapshot.teams:
        marked = team.eliminated_in_week
        if marked is not None and 0 < marked <= week:
            out[team.id] = marked
        elif marked is None and may_guess and not team.players:
            out[team.id] = None
        else:
            alive.append(_living(team, snapshot.faab_budget))
    if not alive:
        return None
    final = snapshot.final_scoring_period or LAST_NFL_WEEK
    return EliminationState(week=week, final_week=max(week, final), alive=tuple(alive), out=out)


def league_view(
    snapshot: EspnWaiverSnapshot,
) -> tuple[EliminationState | None, EspnWaiverSnapshot, EspnWaiverSnapshot]:
    """``(who is out, the snapshot the bids are worked out on, the one the usual advice
    is)``. Not an elimination league: ``None`` and the snapshot twice. Otherwise the
    person's money is unknown where ESPN sent no counter for the team, and a knocked out
    team's players are free even where ESPN still lists them on it."""
    state = elimination_state(snapshot)
    if state is None:
        return None, snapshot, snapshot
    if any(t.id == snapshot.team_id and t.faab_spent is None for t in snapshot.teams):
        # ESPN sent no counter for my team: unknown money, so no bids from the whole budget.
        snapshot = snapshot.model_copy(update={"faab_budget": None})
    teams = [
        t.model_copy(update={"players": [], "reserve": []}) if t.id in state.out else t
        for t in snapshot.teams
    ]
    changed: dict[str, object] = {"teams": teams}
    if snapshot.team_id in state.out:
        changed["lineup"] = None  # his old starters are no longer his
    return state, snapshot, snapshot.model_copy(update=changed)


def league_inputs(
    snapshot: EspnWaiverSnapshot,
    read_at: datetime,
    games: WeekLines | None = None,
    now: datetime | None = None,
    statuses: Mapping[int, SleeperStatus] | None = None,
    corrected: Mapping[str, float] | None = None,
    byes: Mapping[str, int] | None = None,
    sleeper: Mapping[int, float] | None = None,
) -> tuple[dict[str, Any], EliminationState | None, EspnWaiverSnapshot]:
    """The arguments :func:`league_advice` advises on, who is out (``None``: not an
    elimination league), and the snapshot the bids are worked out on (:func:`league_view`)."""
    state, billed, shown = league_view(snapshot)
    inputs = espn_inputs(shown, read_at, games, now, statuses, corrected, byes, sleeper)
    return inputs, state, billed


def league_advice(
    snapshot: EspnWaiverSnapshot,
    read_at: datetime,
    games: WeekLines | None = None,
    now: datetime | None = None,
    statuses: Mapping[int, SleeperStatus] | None = None,
    corrected: Mapping[str, float] | None = None,
    byes: Mapping[str, int] | None = None,
    sleeper: Mapping[int, float] | None = None,
    settled: frozenset[str] = frozenset(),
) -> LiveAdvice:
    """:func:`~ontheclock.waivers.espn.espn_advice`, knowing who is out: a knocked out
    team's players are free even where ESPN still lists them on it, and a person whose
    own team is out has no lineup, move or bid. ``settled``: see
    :func:`~ontheclock.waivers.guillotine_bids.guillotine_bids`."""
    state, snapshot, shown = league_view(snapshot)
    advice = espn_advice(shown, read_at, games, now, statuses, corrected, byes, sleeper=sleeper)
    if state is None:
        return advice
    if snapshot.team_id not in state.out:
        if advice.lock_hold == "ir":
            return advice  # nobody can be added, so there is nothing to bid on
        started, locked = kickoffs(snapshot, games, now or read_at)
        bids = partial(
            guillotine_bids,
            snapshot,
            state,
            started,
            statuses,
            byes,
            games=games,
            read_at=read_at,
            sleeper=sleeper,
            settled=settled,
            returns=advice.ir_returns,
            locked=locked,
        )
        frozen = locked_players(snapshot, games, now or read_at)
        moves = bids(frozen=frozen)
        if moves is None:
            return advice
        held = not moves and bool(frozen) and bool(bids())
        alerts = following(advice.alerts, moves)
        return replace(advice, moves=moves, alerts=alerts, lock_hold="drops" if held else "")
    return replace(advice, moves=(), alerts=(), ir_returns=(), budget_left=None, stream_pool=None)


def _living(team: EspnSnapshotTeam, budget: int | None) -> LivingTeam:
    spent = team.faab_spent
    return LivingTeam(
        team_id=team.id,
        players=tuple(team.players),
        reserve=tuple(team.reserve),
        budget_left=None if budget is None or spent is None else max(0, budget - spent),
        waiver_rank=team.waiver_rank,
    )
