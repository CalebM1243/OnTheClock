"""``GET /api/v1/nfl/outlook`` (issue #2145): this week's games with roof, weather and each
club's expected points. No league in it, so one answer serves everybody and is kept ten
minutes. Signed in, as the other routes."""

from __future__ import annotations

import asyncio
import logging
import time
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, Request

from ontheclock.api.lineup import hrrr_of
from ontheclock.api.security import limit_client, require_token
from ontheclock.api.waivers import get_game_lines
from ontheclock.domain.models import DomainModel
from ontheclock.lineups.outlook import OutlookGame, forecasts, rows
from ontheclock.usage.features import NFL_NUMBERS, not_counted

_LOG = logging.getLogger(__name__)

KEEP_SECONDS = 600.0
PARTIAL_SECONDS = 60.0
"""How long an answer with a forecast missing is kept."""

router = APIRouter(
    prefix="/api/v1/nfl",
    tags=["nfl"],
    dependencies=[Depends(require_token), Depends(limit_client)],
)


class OutlookOut(DomainModel):
    season: int | None
    week: int | None
    """``None``: the regular season is over (or the schedule has no week to show)."""
    games: list[OutlookGame]
    lines_read_at: datetime | None
    """When the schedule file, which holds the betting lines, was read."""


async def _build(request: Request) -> tuple[OutlookOut, float]:
    """The week's answer and how long it may be kept."""
    lines = get_game_lines(request)
    slate = await lines.upcoming()
    if slate is None:
        return OutlookOut(season=None, week=None, games=[], lines_read_at=None), PARTIAL_SECONDS
    week = await lines.week(slate.season, slate.week)
    pairs = await lines.pairs(slate.season, slate.week)
    if week is None or not pairs:
        raise HTTPException(503, "Couldn't read this week's games. Try again.")
    now = lines.now()
    home_sides = [week.games[h] for _, h, _ in pairs if h in week.games]
    weather, reading = await forecasts(home_sides, hrrr_of(request.app), now)
    games = rows(pairs, week, now, weather)
    short = reading or any(g.sky == "unread" for g in games)
    answer = OutlookOut(
        season=slate.season, week=slate.week, games=games, lines_read_at=week.read_at
    )
    return answer, PARTIAL_SECONDS if short else KEEP_SECONDS


@router.get("/outlook", response_model=OutlookOut)
@not_counted(NFL_NUMBERS)
async def nfl_outlook(request: Request) -> OutlookOut:
    state = request.app.state
    lock: asyncio.Lock | None = getattr(state, "outlook_lock", None)
    if lock is None:
        lock = state.outlook_lock = asyncio.Lock()
    async with lock:
        kept: tuple[float, OutlookOut] | None = getattr(state, "outlook_kept", None)
        if kept is not None and time.monotonic() < kept[0]:
            return kept[1]
        answer, keep = await _build(request)
        state.outlook_kept = (time.monotonic() + keep, answer)
        return answer
