"""``GET /api/v1/nfl/byes`` (issue #2110): each NFL club's bye week this season, from the
schedule. The same for everybody, so it is kept an hour and answers 304 to a caller who
already has it. Signed in, as the other routes."""

from __future__ import annotations

import asyncio
import hashlib
import logging
from typing import Final

from fastapi import APIRouter, Depends, Request, Response

from ontheclock.adapters.sleeper.seasons import obj
from ontheclock.api.security import limit_client, require_token
from ontheclock.api.waivers import get_game_lines
from ontheclock.domain.models import DomainModel
from ontheclock.usage.features import NFL_NUMBERS, not_counted

_LOG = logging.getLogger(__name__)

_STATE_SECONDS: Final = 3.0
CACHE: Final = "private, max-age=3600"

router = APIRouter(
    prefix="/api/v1/nfl",
    tags=["nfl"],
    dependencies=[Depends(require_token), Depends(limit_client)],
)


class NflByesOut(DomainModel):
    season: str | None
    """``None`` with no byes: they aren't known."""
    byes: dict[str, int]
    """By club code."""


async def _season(request: Request) -> int | None:
    try:
        client = request.app.state.sleeper_client
        state = obj(await asyncio.wait_for(client.get_raw_nfl_state(), _STATE_SECONDS))
        return int(str(state.get("season")))
    except Exception as error:  # the feed is someone else's: any failure is the same here
        _LOG.warning("nfl byes: the season couldn't be read: %s", type(error).__name__)
        return None


@router.get("/byes", response_model=NflByesOut)
@not_counted(NFL_NUMBERS)
async def nfl_byes(request: Request, response: Response) -> NflByesOut | Response:
    season = await _season(request)
    byes = None if season is None else await get_game_lines(request).byes(season)
    if not byes:
        # Not one to keep: the schedule may be back in a minute.
        response.headers["Cache-Control"] = "no-store"
        return NflByesOut(season=None, byes={})
    found = NflByesOut(season=str(season), byes=dict(sorted(byes.items())))
    tag = f'"{hashlib.sha256(found.model_dump_json().encode()).hexdigest()[:16]}"'
    headers = {"Cache-Control": CACHE, "ETag": tag}
    if tag in request.headers.get("if-none-match", ""):
        return Response(status_code=304, headers=headers)
    response.headers.update(headers)
    return found
