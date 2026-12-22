"""The survival engine on an ESPN Knockout league, from the extension's snapshot."""

from __future__ import annotations

from collections.abc import Mapping
from statistics import median

from ontheclock.waivers import survival as sv
from ontheclock.waivers.elimination import EliminationState
from ontheclock.waivers.espn import EspnWaiverSnapshot, live_player, roster_positions
from ontheclock.waivers.live import LiveKnowledge
from ontheclock.waivers.replay import NOT_ROSTER, lineup_seats


def espn_survival(
    snapshot: EspnWaiverSnapshot,
    state: EliminationState,
    *,
    assumptions: sv.Assumptions | None = None,
    settings: sv.Settings | None = None,
    rest: Mapping[str, float] | None = None,
) -> sv.SurvivalAdvice | None:
    """This run's claims for the person's team, and every living team's risk.

    ``None`` when there is nothing to advise: the person's team is out, one team is
    left, or the league's budgets aren't known (no FAAB, or mine not sent). Player ids
    in the answer are ESPN's, as strings (the live engine's ids). Takes up to
    ``settings.time_limit`` seconds of one core: call it off the request thread.
    ``rest``: each NFL team's chance of resting starters in week 18.
    """
    mine = next((t for t in state.alive if t.team_id == snapshot.team_id), None)
    if mine is None or mine.budget_left is None or len(state.alive) < 2:
        return None
    players = {str(p.id): live_player(p, snapshot.period) for p in snapshot.players}
    names = roster_positions(snapshot.lineup_slot_counts)
    # A rival whose spending wasn't sent is taken to hold what the others do.
    known = [t.budget_left for t in state.alive if t.budget_left is not None]
    typical = round(median(known))
    teams = tuple(
        sv.AliveTeam(
            team_id=t.team_id,
            budget=typical if t.budget_left is None else t.budget_left,
            waiver_rank=t.waiver_rank,
            players=tuple(str(p) for p in t.players if p not in set(t.reserve)),
        )
        for t in state.alive
    )
    held = {str(p) for t in state.alive for p in t.players}
    cap = max(sum(1 for n in names if n not in NOT_ROSTER), *(len(t.players) for t in teams))
    league = sv.Elimination(
        week=state.week,
        final_week=min(state.final_week, sv.MAX_WEEKS),
        seats=lineup_seats(names),
        roster_cap=cap,
        teams=teams,
        my_team_id=snapshot.team_id,
        free=frozenset(players) - held,
        positions={i: p.position for i, p in players.items() if p.position is not None},
        clubs={i: p.team for i, p in players.items() if p.team is not None},
        rest=rest,
    )
    if league.week > league.final_week:
        return None
    return sv.plan(
        league,
        LiveKnowledge(state.week, players),
        assumptions=assumptions,
        settings=settings,
    )
