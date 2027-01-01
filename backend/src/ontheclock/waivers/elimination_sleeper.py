"""Sleeper's guillotine ("Chopped") leagues, league type 3: who is still in.

The same facts :mod:`ontheclock.waivers.elimination` gives for ESPN, read from
``/league/<id>`` and ``/league/<id>/rosters``. The type number,
``roster.settings.eliminated`` (the week a team was chopped) and
``league.settings.last_chopped_leg`` were checked against one real 2026 league on
2026-12-22 (docs/WAIVERS.md).
"""

from __future__ import annotations

import math
from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from ontheclock.adapters.sleeper.seasons import GUILLOTINE_TYPE, obj, to_int
from ontheclock.adapters.sleeper.team_names import team_names_of
from ontheclock.inseason.seasons import finite_numbers
from ontheclock.waivers.elimination import (
    LAST_NFL_WEEK,
    EliminationState,
    GuillotineView,
    LivingTeam,
)
from ontheclock.waivers.season_end import season_over_text, sleeper_over


@dataclass(frozen=True)
class SleeperTeam:
    roster_id: int
    players: tuple[str, ...]
    """The whole roster, IR and taxi included."""
    budget_left: int | None
    """``None`` in a waiver-order league, or when Sleeper sent no counter."""
    waiver_rank: int | None


@dataclass(frozen=True)
class SleeperElimination:
    week: int
    """The week not yet decided."""
    final_week: int
    """The week the last team standing is decided: the league's last scored week."""
    alive: tuple[SleeperTeam, ...]
    out: Mapping[int, int | None]
    """Roster id -> the week it was chopped (``None``: not said)."""

    @property
    def weeks_left(self) -> int:
        return self.final_week - self.week + 1

    @property
    def gone(self) -> frozenset[int]:
        return frozenset(self.out)


def is_guillotine(league: Mapping[str, Any]) -> bool:
    return to_int(obj(league.get("settings")).get("type")) == GUILLOTINE_TYPE


def roster_players(roster: Mapping[str, Any]) -> tuple[str, ...]:
    found: dict[str, None] = {}
    for key in ("players", "reserve", "taxi"):
        value = roster.get(key)
        if isinstance(value, list):
            found.update((str(p), None) for p in value if isinstance(p, str | int))
    return tuple(found)


def elimination_state(
    league: Mapping[str, Any], rosters: Sequence[Any], *, week: int
) -> SleeperElimination | None:
    """``None`` for other leagues, and when nobody reads as still in (nonsense).

    A team is out when Sleeper stamps it with a week up to ``week``. Only when Sleeper
    says nothing about a team does an empty roster count, once the league has a scored
    week and while other teams have players: when unsure, a team is still in.
    """
    if not is_guillotine(league):
        return None
    settings = obj(league.get("settings"))
    start = max(1, to_int(settings.get("start_week")) or 1)
    scored = to_int(settings.get("last_scored_leg"))
    teams: dict[int, Mapping[str, Any]] = {}
    for roster in rosters:
        if isinstance(roster, dict) and (rid := to_int(roster.get("roster_id"))) and rid > 0:
            teams.setdefault(rid, roster)
    may_guess = (
        scored is not None and scored >= start and any(roster_players(r) for r in teams.values())
    )
    budget = _budget(settings)
    out: dict[int, int | None] = {}
    alive: list[SleeperTeam] = []
    for rid, roster in sorted(teams.items()):
        team_settings = obj(roster.get("settings"))
        stamp = team_settings.get("eliminated")
        chopped = to_int(stamp)
        if chopped is not None and 1 <= chopped <= week:
            out[rid] = chopped
        elif stamp is None and may_guess and "players" in roster and not roster_players(roster):
            out[rid] = None
        else:
            used = to_int(team_settings.get("waiver_budget_used"))
            alive.append(
                SleeperTeam(
                    roster_id=rid,
                    players=roster_players(roster),
                    budget_left=None if budget is None or used is None else max(0, budget - used),
                    waiver_rank=to_int(team_settings.get("waiver_position")),
                )
            )
    if not alive:
        return None
    current = max(week, start, max((w for w in out.values() if w), default=0) + 1)
    return SleeperElimination(
        week=current,
        final_week=_final_week(current, len(alive), out),
        alive=tuple(alive),
        out=out,
    )


def league_over(league: Mapping[str, Any], rosters: object, week: int) -> str | None:
    """The plain message for a league of either kind that is decided before ``week`` ends,
    else ``None``: past its last week by its settings, or a guillotine league with one team
    left (its winner has no lineup to set, however many weeks the NFL still plays)."""
    if not isinstance(rosters, list):
        return None
    if not is_guillotine(league):
        return sleeper_over(finite_numbers(league.get("settings")), week, len(rosters))
    state = elimination_state(league, rosters, week=week)
    if state is None or len(state.alive) > 1 or not state.out:
        return None
    return season_over_text(max((w for w in state.out.values() if w), default=week))


def _final_week(current: int, alive: int, out: Mapping[int, int | None]) -> int:
    """One team goes a week (as many as before where the league has chopped more),
    so the last is decided ``alive - 1`` chops from now, never past the NFL's season."""
    by_week = Counter(w for w in out.values() if w)
    per_week = max(1, round(sum(by_week.values()) / len(by_week))) if by_week else 1
    left = max(1, math.ceil((alive - 1) / per_week))
    return max(current, min(LAST_NFL_WEEK, current + left - 1))


def _budget(settings: Mapping[str, Any]) -> int | None:
    if to_int(settings.get("waiver_type")) != 2:
        return None
    return to_int(settings.get("waiver_budget"))


def guillotine_view(
    state: SleeperElimination,
    league: Mapping[str, Any],
    rosters: Sequence[Any],
    users: object,
    my_team: int,
) -> GuillotineView:
    """What the Waivers tab's guillotine card shows. It reads no player ids."""
    given = team_names_of(users, rosters)
    ids = [*(t.roster_id for t in state.alive), *state.out]
    return GuillotineView(
        state=EliminationState(
            week=state.week,
            final_week=state.final_week,
            alive=tuple(
                LivingTeam(t.roster_id, (), (), t.budget_left, t.waiver_rank) for t in state.alive
            ),
            out=state.out,
        ),
        my_team=my_team,
        names={i: given.get(i, f"Team {i}") for i in ids},
        uses_faab=to_int(obj(league.get("settings")).get("waiver_type")) == 2,
        over=len(state.alive) == 1 or state.week > LAST_NFL_WEEK,
    )
