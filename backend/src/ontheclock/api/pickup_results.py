"""The record of the advised pickups (issue #2184): read once the weeks after are final.

A Sleeper league is scored from its own matchups, and Sleeper's weekly stats for the
players nobody rostered. An ESPN league is scored from the history read of it that is
held, with the same stats under its own rules for unrostered players
(:mod:`ontheclock.api.pickup_espn`). One person's own record only.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Mapping
from dataclasses import asdict
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Request

from ontheclock.adapters.errors import AdapterError
from ontheclock.adapters.sleeper.seasons import SeasonProblems, finished_week, team_week_from
from ontheclock.api.advice_results import AdviceManOut
from ontheclock.api.own_team import kept_under
from ontheclock.api.pickup_espn import grade_espn
from ontheclock.api.pickup_record import get_pickups_of
from ontheclock.api.security import limit_client, require_token
from ontheclock.api.swap import SleeperLeagueId
from ontheclock.api.waivers import EspnLeagueId, Lines, get_waivers, league_place
from ontheclock.domain.enums import Position
from ontheclock.domain.models import DomainModel
from ontheclock.league_copies import Kind, restored
from ontheclock.lineups.record_store import season_of
from ontheclock.usage.features import Feature, counts_as
from ontheclock.waivers.record import KeptPickups, Pickup
from ontheclock.waivers.record_grade import (
    LAST_WEEK,
    SPAN,
    GradedPickup,
    PlayedWeek,
    advised_in,
    grade_pickup,
    pickup_totals,
)
from ontheclock.waivers.replay import lineup_seats
from ontheclock.waivers.service import WaiverService

log = logging.getLogger(__name__)
router = APIRouter(
    prefix="/api/v1",
    tags=["pickup record"],
    dependencies=[Depends(require_token), Depends(limit_client)],
)


class PickupGradedOut(DomainModel):
    week: int
    add: AdviceManOut
    drop: AdviceManOut | None
    points: float | None
    """``None``: not scored (the week isn't over, or its points aren't known)."""
    weeks: int
    """How many of the four weeks are in ``points``."""
    by: str | None
    """``you``, ``other`` or ``nobody``; ``None``: not known."""
    lost: bool


class PickupTotalOut(DomainModel):
    advised: int
    made: int
    made_points: float
    scored: int
    all_points: float
    lost: int


class PickupRecordOut(DomainModel):
    season: int
    scored: bool
    """``False``: no read is held that could score them, so none are given."""
    pickups: list[PickupGradedOut]
    """Newest week first."""
    total: PickupTotalOut


def _row(g: GradedPickup) -> PickupGradedOut:
    drop = g.pickup.drop
    return PickupGradedOut(
        week=g.week,
        add=AdviceManOut(**asdict(g.pickup.add)),
        drop=None if drop is None else AdviceManOut(**asdict(drop)),
        points=g.points,
        weeks=g.weeks,
        by=g.by,
        lost=g.lost,
    )


def _answer(season: int, graded: list[GradedPickup], *, scored: bool) -> PickupRecordOut:
    graded.sort(key=lambda g: -g.week)
    return PickupRecordOut(
        season=season,
        scored=scored,
        pickups=[_row(g) for g in graded],
        total=PickupTotalOut(**asdict(pickup_totals(graded))),
    )


async def _kept(
    request: Request, platform: str, league_id: str, season: int
) -> dict[int, KeptPickups]:
    store = get_pickups_of(request.app)
    caller = kept_under(request.state.caller)
    return await asyncio.to_thread(store.weeks, caller, platform, league_id, season)


async def _raw(service: WaiverService, path: str) -> Any:
    try:
        return await service.client.get_raw(path)
    except (AdapterError, ValueError) as exc:
        log.warning("a league could not be read (%s)", type(exc).__name__)
        return None


async def _played_week(
    service: WaiverService,
    league_id: str,
    season: int,
    week: int,
    team_id: str,
    table: Mapping[str, float],
) -> tuple[PlayedWeek, dict[str, Position]] | None:
    """One finished week's rosters and points; ``None`` when either can't be read."""
    raw = await _raw(service, f"/league/{league_id}/matchups/{week}")
    problems = SeasonProblems()
    teams = [
        t for e in (raw if isinstance(raw, list) else []) if (t := team_week_from(e, problems))
    ]
    mine = next((t for t in teams if str(t.roster_id) == team_id), None)
    if mine is None:
        return None
    try:
        rows = await service.client.get_week_stats(str(season), week)
    except (AdapterError, ValueError) as exc:
        log.warning("a week's stats could not be read (%s)", type(exc).__name__)
        return None
    if not rows:  # a played week always has stats
        return None
    points = {r.player_id: sum(v * table.get(k, 0.0) for k, v in r.stats.items()) for r in rows}
    # The league's own number wins: it has the commissioner's changes.
    points.update({p: v for t in teams for p, v in t.player_points.items()})
    positions = {
        r.player_id: Position(r.player.position)
        for r in rows
        if r.player is not None and r.player.position in set(Position)
    }
    others = frozenset(p for t in teams if t is not mine for p in t.players)
    return PlayedWeek(frozenset(mine.players), others, points), positions


async def _failed_claims(
    service: WaiverService, league_id: str, week: int, team_id: str
) -> set[str]:
    """Players the team claimed in this week's round and didn't get."""
    raw = await _raw(service, f"/league/{league_id}/transactions/{week}")
    failed: set[str] = set()
    for move in raw if isinstance(raw, list) else []:
        if not isinstance(move, Mapping) or move.get("status") != "failed":
            continue
        adds = move.get("adds")
        if isinstance(adds, Mapping):
            failed |= {str(p) for p, roster in adds.items() if str(roster) == team_id}
    return failed


async def _finished(service: WaiverService, league_id: str) -> tuple[Any, int]:
    league = await _raw(service, f"/league/{league_id}")
    try:
        state = await service.client.get_raw_nfl_state()
    except (AdapterError, ValueError) as exc:
        log.warning("the NFL week could not be read (%s)", type(exc).__name__)
        return league, 0
    if not isinstance(league, Mapping) or not isinstance(state, Mapping):
        return league, 0
    return league, finished_week(league, state, max_week=LAST_WEEK)


def _table(league: Any) -> tuple[dict[str, float], tuple[str, ...]]:
    """The league's scoring and lineup spots, as far as they can be read."""
    held = league if isinstance(league, Mapping) else {}
    scoring = held.get("scoring_settings")
    spots = held.get("roster_positions")
    table = {
        str(k): float(v)
        for k, v in (scoring.items() if isinstance(scoring, Mapping) else ())
        if isinstance(v, int | float)
    }
    return table, tuple(map(str, spots)) if isinstance(spots, list) else ()


async def _grade_sleeper(
    service: WaiverService, league_id: str, season: int, kept: dict[int, KeptPickups]
) -> list[GradedPickup]:
    league, finished = await _finished(service, league_id)
    table, spots = _table(league)
    team_id = kept[max(kept)].team_id
    wanted = sorted({w for k in kept for w in range(k, k + SPAN) if w <= finished})
    weeks = wanted if table and spots else []
    read = await asyncio.gather(
        *(_played_week(service, league_id, season, w, team_id, table) for w in weeks)
    )
    played = {w: found[0] for w, found in zip(weeks, read, strict=True) if found}
    positions = {p: pos for found in read if found for p, pos in found[1].items()}
    seats = lineup_seats(spots)
    graded: list[GradedPickup] = []
    for week, held in sorted(kept.items()):
        failed = await _failed_claims(service, league_id, week, held.team_id)
        graded += [
            grade_pickup(
                week,
                pickup,
                seats,
                {**positions, **_positions_of(pickup)},
                played,
                made_seen=pickup.add.player_id in held.made,
                claim_failed=pickup.add.player_id in failed,
            )
            for pickup in advised_in(held)
        ]
    return graded


def _positions_of(pickup: Pickup) -> dict[str, Position]:
    """The positions the advice itself named, for a player with no stats row."""
    return {
        man.player_id: Position(man.position)
        for man in (pickup.add, pickup.drop)
        if man is not None and man.position in set(Position)
    }


@router.get(
    "/sleeper/leagues/{league_id}/pickup-record",
    response_model=PickupRecordOut,
    dependencies=[Depends(league_place)],
)
@counts_as(Feature.WAIVERS)
async def sleeper_pickup_record(
    request: Request,
    league_id: SleeperLeagueId,
    service: Annotated[WaiverService, Depends(get_waivers)],
    lines: Lines,
) -> PickupRecordOut:
    season = season_of(lines.now().date())
    kept = await _kept(request, "sleeper", league_id, season)
    graded = await _grade_sleeper(service, league_id, season, kept) if kept else []
    return _answer(season, graded, scored=True)


@router.get(
    "/espn/leagues/{league_id}/pickup-record",
    response_model=PickupRecordOut,
    dependencies=[restored(Kind.HISTORY, Kind.WAIVERS)],
)
@counts_as(Feature.WAIVERS)
async def espn_pickup_record(
    request: Request, league_id: EspnLeagueId, lines: Lines
) -> PickupRecordOut:
    season = season_of(lines.now().date())
    kept = await _kept(request, "espn", league_id, season)
    graded, scored = await grade_espn(request, league_id, season, kept, lines)
    return _answer(season, graded, scored=scored)
