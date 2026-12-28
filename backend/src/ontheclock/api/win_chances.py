"""``GET /api/v1/win-chances`` (issue #2238): every club's chance to win each week, for
survivor pools. No league in it, so one answer serves everybody. Signed in, as the other
routes."""

from __future__ import annotations

import asyncio
import logging
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request

from ontheclock.adapters.errors import AdapterError
from ontheclock.adapters.sleeper.seasons import obj
from ontheclock.api.security import limit_client, require_token
from ontheclock.api.waivers import get_game_lines
from ontheclock.domain.models import DomainModel
from ontheclock.lineups import win_chances
from ontheclock.usage.features import not_counted

_LOG = logging.getLogger(__name__)
_READ_SECONDS = 20.0

router = APIRouter(
    prefix="/api/v1",
    tags=["nfl"],
    dependencies=[Depends(require_token), Depends(limit_client)],
)


class WinCellOut(DomainModel):
    week: int
    opponent: str
    home: bool
    neutral: bool
    chance: float
    lined: bool
    won: bool | None


class ClubChancesOut(DomainModel):
    team: str
    weeks: list[WinCellOut]


class WinChancesOut(DomainModel):
    season: int
    status: Literal["waiting", "open", "over"]
    """``waiting``: the schedule isn't out yet (it comes in May)."""
    week: int
    clubs: list[ClubChancesOut]


def _answer(season: int, found: win_chances.Grid | None) -> WinChancesOut:
    if found is None:
        return WinChancesOut(season=season, status="waiting", week=1, clubs=[])
    clubs = [
        ClubChancesOut(
            team=team,
            weeks=[
                WinCellOut.model_validate(c, from_attributes=True) for _, c in sorted(w.items())
            ],
        )
        for team, w in sorted(found.clubs.items())
    ]
    over = found.week > max(win_chances.WEEKS)
    return WinChancesOut(
        season=season,
        status="over" if over else "open",
        week=min(found.week, max(win_chances.WEEKS)),
        clubs=clubs,
    )


@router.get("/win-chances", response_model=WinChancesOut)
@not_counted("survivor pools: the whole NFL, no league in it, and no feature bit of its own")
async def win_chances_route(request: Request) -> WinChancesOut:
    try:
        async with asyncio.timeout(_READ_SECONDS):
            state = obj(await request.app.state.sleeper_client.get_raw_nfl_state())
        season = int(str(state.get("season")))
        rows = await get_game_lines(request).rows()
        if rows is None:
            raise HTTPException(503, "The NFL schedule couldn't be read. Try again.")
        return _answer(season, await asyncio.to_thread(win_chances.grid, rows, season))
    except (AdapterError, TimeoutError, ValueError) as error:
        _LOG.warning("win chances: %s", type(error).__name__)
        raise HTTPException(503, "Couldn't read the season. Try again.") from None
