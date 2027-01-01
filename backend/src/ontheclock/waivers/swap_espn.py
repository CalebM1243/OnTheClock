"""An ESPN league's context for the swap and player answers
(:mod:`ontheclock.waivers.swap`), worked out from the extension's snapshot exactly as the
waiver page works out its advice (:func:`~ontheclock.waivers.elimination.league_inputs`)."""

from __future__ import annotations

from collections.abc import Mapping
from datetime import datetime

from ontheclock.waivers.elimination import EliminationState, league_inputs
from ontheclock.waivers.espn import EspnWaiverSnapshot, SleeperStatus, kickoffs
from ontheclock.waivers.espn_store import Kept
from ontheclock.waivers.guillotine_bids import guillotine_setup
from ontheclock.waivers.live import prepare_from
from ontheclock.waivers.matchup import WeekLines
from ontheclock.waivers.swap import Context

WEEK_SOURCE = "ESPN's projection for this week"
WEEK_SOURCE_AVERAGED = (
    "ESPN's projection for this week, averaged with Sleeper's where both are known "
    "(quarterbacks, running backs, wide receivers and tight ends)"
)
LATER_SOURCE = "ESPN's season projection per game, adjusted for injuries and byes"
LATER_SOURCE_CORRECTED = (
    "ESPN's season projection per game, adjusted for injuries and byes (kickers and "
    "defenses: our estimate from games played)"
)
OUT = "Your team has been knocked out of this Knockout league: there are no more moves."


def team_names(kept: Kept) -> dict[int, str]:
    """The names the teams were sent with. The kept snapshot has none (the store drops
    them); the upload it was worked out from still does."""
    if not kept.upload:
        return {}
    try:
        sent = EspnWaiverSnapshot.model_validate_json(kept.sent())
    except ValueError:
        return {}
    return {t.id: t.name for t in sent.teams if t.name}


def _owners(
    snapshot: EspnWaiverSnapshot, state: EliminationState | None, names: Mapping[int, str]
) -> dict[str, str]:
    """Everyone else's players, by team name; a knocked out team's are free."""
    out = state.out if state is not None else {}
    return {
        str(p): names.get(t.id) or f"Team {t.id}"
        for t in snapshot.teams
        if t.id != snapshot.team_id and t.id not in out
        for p in t.players
    }


def espn_context(
    snapshot: EspnWaiverSnapshot,
    read_at: datetime,
    games: WeekLines | None = None,
    now: datetime | None = None,
    statuses: Mapping[int, SleeperStatus] | None = None,
    corrected: Mapping[str, float] | None = None,
    byes: Mapping[str, int] | None = None,
    sleeper: Mapping[int, float] | None = None,
    settled: frozenset[str] = frozenset(),
    names: Mapping[int, str] | None = None,
) -> Context:
    """The context of a league as the waiver page works it out, with the same arguments
    as :func:`~ontheclock.waivers.elimination.league_advice`. ``names``: each team's
    name by id (a team without one is "Team N")."""
    inputs, state, adjusted = league_inputs(
        snapshot, read_at, games, now, statuses, corrected, byes, sleeper
    )
    mine_team = next(t for t in snapshot.teams if t.id == snapshot.team_id)
    out = state is not None and snapshot.team_id in state.out
    week_source = WEEK_SOURCE_AVERAGED if sleeper else WEEK_SOURCE
    later = LATER_SOURCE_CORRECTED if corrected is not None else LATER_SOURCE
    owners = _owners(snapshot, state, names or {})
    mine = frozenset(str(p) for p in mine_team.players)
    reserve = frozenset(str(p) for p in mine_team.reserve)
    if state is not None and not out:
        started, locked = kickoffs(adjusted, games, now or read_at)
        setup = guillotine_setup(
            adjusted,
            state,
            started,
            statuses,
            byes,
            games=games,
            read_at=read_at,
            sleeper=sleeper,
            settled=settled,
            locked=locked,
        )
        if setup is not None:
            players, view = setup
            return Context(
                view=view,
                players=players,
                mine=mine,
                reserve=reserve,
                owners=owners,
                addable={},
                helper=None,
                week_source=week_source,
                later_source=later,
                notes=(
                    "This is a Knockout league: moves are valued by the rule that won the "
                    "most made-up Knockout leagues, over every week left (four while more "
                    "than six teams are in).",
                ),
                read_at=read_at,
            )
    prep = prepare_from(inputs)
    return Context(
        view=prep.view,
        players=prep.players,
        mine=mine,
        reserve=reserve,
        owners=owners,
        addable=prep.addable,
        helper=prep.helper,
        week_source=week_source,
        later_source=later,
        out=OUT if out else None,
        bench_locked=prep.bench_locked,
        claims=prep.ahead,
        read_at=read_at,
    )


def kept_context(
    kept: Kept,
    games: WeekLines | None,
    now: datetime,
    byes: Mapping[str, int] | None,
    settled: frozenset[str],
) -> Context:
    """The context of a kept league, worked out as the ESPN Waivers tab works it."""
    if kept.snapshot is None:
        raise ValueError("the league was kept without its snapshot")
    return espn_context(
        kept.snapshot,
        kept.read_at,
        games,
        now,
        kept.inputs.statuses,
        kept.inputs.corrected,
        byes,
        kept.inputs.sleeper,
        settled,
        team_names(kept),
    )
