"""``GET /api/v1/players/{player_id}?scoring=`` (issue #2267): a player when no league is
chosen. The same view as a league's (:mod:`ontheclock.api.player`), built by the same
functions, without what only a league knows: who has him and what is expected of him."""

from __future__ import annotations

import asyncio
import logging
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Request

from ontheclock.adapters.errors import AdapterError
from ontheclock.adapters.sleeper.seasons import obj
from ontheclock.api.listed import list_missing, not_read, read_players
from ontheclock.api.player import (
    PlayerId,
    PlayerView,
    _latest,
    _matchup,
    _past,
    _view,
    _with_preseason,
)
from ontheclock.api.security import limit_client, require_token
from ontheclock.api.standsout import stands_out
from ontheclock.api.waivers import Lines, get_waivers
from ontheclock.backtest.scoring import league_scoring
from ontheclock.usage.features import ON_THE_WAY, not_counted
from ontheclock.waivers.matchup import WeekLines
from ontheclock.waivers.service import MAX_WEEK, WaiverService

_log = logging.getLogger(__name__)

_RECEPTIONS = {"ppr": 1.0, "half": 0.5, "std": 0.0}
Scoring = Literal["ppr", "half", "std"]

router = APIRouter(
    prefix="/api/v1",
    tags=["waivers"],
    dependencies=[Depends(require_token), Depends(limit_client)],
)


async def _calendar(service: WaiverService) -> tuple[int | None, int | None, int | None]:
    """The season, how far its stats go and the week being played; each ``None`` when
    it has none (before the season, or the calendar can't be read)."""
    try:
        state = obj(await service.client.get_raw_nfl_state())
    except (AdapterError, ValueError) as exc:
        _log.warning("the NFL week couldn't be read (%s)", type(exc).__name__)
        return None, None, None
    season = str(state.get("season") or "")
    if not season.isdecimal() or state.get("season_type") == "pre":
        return (int(season) if season.isdecimal() else None), None, None
    week = state.get("week")
    if state.get("season_type") != "regular":
        return int(season), MAX_WEEK, None
    if not isinstance(week, int) or not 1 <= week <= MAX_WEEK:
        return int(season), None, None
    return int(season), week, week


@router.get("/players/{player_id}", response_model=PlayerView)
@not_counted(ON_THE_WAY)
async def plain_player_view(
    request: Request,
    player_id: PlayerId,
    service: Annotated[WaiverService, Depends(get_waivers)],
    lines: Lines,
    scoring: Scoring = "ppr",
) -> PlayerView:
    """What he has done this season, in usual scoring, and his next game."""
    season, through, week = await _calendar(service)
    stats = None
    if season is not None and through is not None:
        try:
            table = league_scoring(_RECEPTIONS[scoring])
            stats = await service.season_stats(str(season), through, table)
        except (AdapterError, ValueError) as exc:
            _log.warning("a player's games could not be read (%s)", type(exc).__name__)
    listed = (await read_players(request.app)).get(player_id)
    club = None if listed is None else listed.team
    done = (
        {}
        if season is None or stats is None
        else service.week_stats(str(season), stats.weeks + 1, player_id)
    )
    past = await asyncio.to_thread(_past, stats, player_id, club, done)
    if listed is None and past.team is None and not past.games:
        if list_missing(request.app):
            raise not_read()
        raise HTTPException(status_code=404, detail="No numbers for this player.")

    async def scored(_: int) -> tuple[None, None]:
        return None, None

    view = await _view(player_id, None, None, past, season, lines, scored)
    team = club or past.team
    if team is not None and season is not None and week is not None:
        games: WeekLines | None = await lines.week(season, week)
        if games is not None:
            matchup = await _matchup(games, team, lines.now(), scored, week)
            view = view.model_copy(update={"matchup": matchup})
    view = await _latest(request, service, player_id, view)
    view = await _with_preseason(request, view, player_id)
    return view.model_copy(update={"stands_out": await stands_out(request, player_id)})
