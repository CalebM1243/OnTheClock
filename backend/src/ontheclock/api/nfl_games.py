"""``GET /api/v1/nfl/games`` (issue #2035): every NFL game of a week. No league in it, so
one answer serves everybody. The scores are the game clock's read
(:mod:`ontheclock.lineups.game_clock`); when that can't be had, the kickoffs of the
schedule are answered without scores. Signed in, as the other routes."""

from __future__ import annotations

import asyncio
import logging
import time
from collections.abc import Mapping
from datetime import UTC, datetime
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request

from ontheclock.adapters.sleeper.seasons import obj
from ontheclock.api.lineup import game_clock_of
from ontheclock.api.security import limit_client, require_token
from ontheclock.api.waivers import get_game_lines
from ontheclock.domain.models import DomainModel
from ontheclock.features import GAME_CLOCK, feature_on
from ontheclock.lineups.nfl_games import NflGame
from ontheclock.usage.features import not_counted
from ontheclock.waivers.service import opener_near

_LOG = logging.getLogger(__name__)

LAST_WEEK = 18
_now = time.monotonic
_STATE_SECONDS = 3.0
_STATE_KEPT_SECONDS = 3600.0
"""How old the last read of the NFL week may be and still stand in for a failed one."""

router = APIRouter(
    prefix="/api/v1/nfl",
    tags=["nfl"],
    dependencies=[Depends(require_token), Depends(limit_client)],
)


class NflGameOut(DomainModel):
    away: str
    home: str
    kickoff: datetime | None
    state: Literal["before", "on", "over", "postponed", "canceled"]
    channel: str | None
    away_score: int | None
    home_score: int | None
    time: str | None
    ball: str | None
    red_zone: bool
    away_record: str | None
    home_record: str | None


class NflGamesOut(DomainModel):
    week: int | None
    """``None``: no regular-season week to show: it is over, or not yet near."""
    games: list[NflGameOut]
    scores: bool
    """``False``: the scores couldn't be read; the games are the schedule's."""
    as_of: datetime | None


async def _nfl_state(request: Request) -> tuple[int, Mapping[str, Any]]:
    """The season and Sleeper's NFL state. When it can't be read, or waits too long for
    its turn on a busy server, the last read stands in; with none to hand, a 503."""
    app = request.app
    try:
        client = app.state.sleeper_client
        state = obj(await asyncio.wait_for(client.get_raw_nfl_state(), _STATE_SECONDS))
        season = int(str(state.get("season")))
    except Exception as error:  # the feed is someone else's: any failure is the same here
        _LOG.warning("nfl games: the current week couldn't be read: %s", type(error).__name__)
        kept = getattr(app.state, "nfl_state", None)
        if kept is None or _now() - kept[0] > _STATE_KEPT_SECONDS:
            raise HTTPException(503, "Couldn't read this week's games. Try again.") from None
        return kept[1], kept[2]
    app.state.nfl_state = (_now(), season, state)
    return season, state


async def current_week(request: Request) -> tuple[int, int | None]:
    """The season and its regular week being played; ``None`` outside the season."""
    season, state = await _nfl_state(request)
    week, kind = state.get("week"), state.get("season_type")
    if kind == "pre" and opener_near(state, datetime.now(UTC)):
        return season, 1
    if kind == "regular" and isinstance(week, int) and 1 <= week <= LAST_WEEK:
        return season, week
    return season, None


def _out(game: NflGame) -> NflGameOut:
    return NflGameOut.model_validate(game, from_attributes=True)


async def _scheduled(request: Request, season: int, week: int) -> list[NflGameOut]:
    pairs = await get_game_lines(request).pairs(season, week)
    return [_out(NflGame(away, home, at, "before")) for away, home, at in pairs]


@router.get("/games", response_model=NflGamesOut)
@not_counted("the NFL's own scores: no league in it, and no feature bit of its own")
async def nfl_games(
    request: Request, week: Annotated[int | None, Query(ge=1, le=LAST_WEEK)] = None
) -> NflGamesOut:
    season, current = await current_week(request)
    asked = week or current
    if asked is None:
        return NflGamesOut(week=None, games=[], scores=False, as_of=None)
    return await week_games(request, season, asked)


async def week_games(request: Request, season: int, week: int) -> NflGamesOut:
    """Every game of ``week``, with scores where they can be read; a 503 without either."""
    read = None
    if feature_on(request, GAME_CLOCK):
        read = await game_clock_of(request.app).games(season, week)
    if read is None:
        games = await _scheduled(request, season, week)
        if not games:
            _LOG.warning("nfl games: week %d has neither scores nor a schedule", week)
            raise HTTPException(503, "Couldn't read this week's games. Try again.")
        return NflGamesOut(week=week, games=games, scores=False, as_of=None)
    at, found = read
    return NflGamesOut(week=week, games=[_out(g) for g in found], scores=True, as_of=at)
