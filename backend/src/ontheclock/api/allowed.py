"""``GET /api/v1/{sleeper|espn}/leagues/{league_id}/allowed`` (issue #2074): what each
defense has given up to each position so far, in the league's scoring. The season's games
are the ones the player view reads (:mod:`ontheclock.api.player`); no new outside read."""

from __future__ import annotations

import asyncio
import logging
from datetime import timedelta
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Request

from ontheclock.adapters.errors import AdapterError
from ontheclock.api.player import _sleeper_stats
from ontheclock.api.security import limit_client, require_token
from ontheclock.api.swap import SleeperLeagueId
from ontheclock.api.waivers import (
    EspnLeagueId,
    Lines,
    LookBack,
    current_league,
    get_waivers,
    league_place,
    look_back,
    season_to_date,
)
from ontheclock.domain.models import DomainModel
from ontheclock.league_copies import Kind, restored
from ontheclock.waivers.allowed import MIN_WEEKS, allowed
from ontheclock.waivers.espn_form import league_scoring_of
from ontheclock.waivers.matchup import GameLines
from ontheclock.waivers.service import MAX_WEEK, WaiverService
from ontheclock.waivers.stats import SeasonStats

_log = logging.getLogger(__name__)
GAME_LENGTH = timedelta(hours=4)

router = APIRouter(
    prefix="/api/v1",
    tags=["waivers"],
    dependencies=[Depends(require_token), Depends(limit_client)],
)


class DefenseOut(DomainModel):
    team: str
    games: int
    per_game: float
    place: int
    recent: float


class PositionOut(DomainModel):
    position: Literal["QB", "RB", "WR", "TE", "K"]
    defenses: list[DefenseOut]


class AllowedOut(DomainModel):
    unread: bool
    """The season's games couldn't be read; nothing else here means anything."""
    early: bool
    """Too few finished weeks: ``positions`` is empty."""
    weeks: int
    """The finished weeks counted."""
    missing: list[int]
    """Finished weeks left out because their games couldn't be read."""
    week: int
    """The week being played or next to be."""
    opponents: dict[str, str]
    """Each club's opponent that week; a club on a bye isn't listed."""
    positions: list[PositionOut]


async def _finished(
    lines: GameLines, season: int, stats: SeasonStats
) -> tuple[dict[int, dict[str, str]], list[int]]:
    """Each finished week's opponents, and the weeks that couldn't be read."""
    now = lines.now()
    games: dict[int, dict[str, str]] = {}
    missing: list[int] = []
    for week in range(1, stats.weeks + 1):
        pairs = await lines.pairs(season, week)
        if not pairs or not stats.week_points(week):
            missing.append(week)
            continue
        found: dict[str, str] = {}
        for away, home, kickoff in pairs:
            # A game moved later in the week waits until it is over.
            if kickoff + GAME_LENGTH <= now:
                found[away], found[home] = home, away
        games[week] = found
    return games, missing


def _unread() -> AllowedOut:
    return AllowedOut(
        unread=True, early=False, weeks=0, missing=[], week=1, opponents={}, positions=[]
    )


async def _answer(lines: GameLines, season: int, stats: SeasonStats) -> AllowedOut:
    games, missing = await _finished(lines, season, stats)
    week = min(stats.weeks + 1, MAX_WEEK)
    opponents: dict[str, str] = {}
    coming = await lines.pairs(season, week)
    # Once the week's last game is over there is nothing left to play.
    if any(kickoff + GAME_LENGTH > lines.now() for _, _, kickoff in coming):
        for away, home, _ in coming:
            opponents[away], opponents[home] = home, away
    early = len(games) < MIN_WEEKS
    table = {} if early else await asyncio.to_thread(allowed, stats, games)
    return AllowedOut(
        unread=False,
        early=early,
        weeks=len(games),
        missing=missing,
        week=week,
        opponents=opponents,
        positions=[
            PositionOut.model_validate(
                {
                    "position": position.value,
                    "defenses": [DefenseOut.model_validate(r, from_attributes=True) for r in rows],
                }
            )
            for position, rows in table.items()
        ],
    )


async def _looking_back(service: WaiverService, lines: GameLines, back: LookBack) -> AllowedOut:
    try:
        _, stats = await season_to_date(service, back.season, back.scoring)
    except (AdapterError, ValueError) as exc:
        _log.warning("what defenses give up could not be read (%s)", type(exc).__name__)
        return _unread()
    return _unread() if stats is None else await _answer(lines, back.season, stats)


@router.get(
    "/sleeper/leagues/{league_id}/allowed",
    response_model=AllowedOut,
    dependencies=[Depends(league_place)],
)
async def sleeper_allowed(
    league_id: SleeperLeagueId,
    service: Annotated[WaiverService, Depends(get_waivers)],
    lines: Lines,
) -> AllowedOut:
    season, stats, _ = await _sleeper_stats(service, league_id)
    if season is None or stats is None:
        return _unread()
    return await _answer(lines, season, stats)


@router.get(
    "/espn/leagues/{league_id}/allowed",
    response_model=AllowedOut,
    dependencies=[restored(Kind.WAIVERS, Kind.RULES)],
)
async def espn_allowed(
    request: Request,
    league_id: EspnLeagueId,
    service: Annotated[WaiverService, Depends(get_waivers)],
    lines: Lines,
) -> AllowedOut:
    try:
        kept = await current_league(request, league_id, this_week_only=False)
    except HTTPException as exc:
        # Nothing ahead of it any more: the season that was played is still to be read.
        back = look_back(request, league_id) if exc.status_code == 409 else None
        if back is None:
            raise
        return await _looking_back(service, lines, back)
    if kept is None:
        raise HTTPException(404, "No league with that number is kept for your account.")
    snapshot = kept.snapshot
    scoring = None if snapshot is None else league_scoring_of(snapshot)
    if snapshot is None or scoring is None:
        raise HTTPException(409, "Open your ESPN league once with the extension to see this.")
    try:
        state = await service.nfl_week()
        if state is None or state[0] != str(snapshot.season) or snapshot.period > state[1]:
            return _unread()
        stats = await service.season_stats(state[0], state[1], scoring)
    except (AdapterError, ValueError) as exc:
        _log.warning("what defenses give up could not be read (%s)", type(exc).__name__)
        return _unread()
    if stats is None:
        return _unread()
    return await _answer(lines, int(snapshot.season), stats)
