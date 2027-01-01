"""``GET /api/v1/nfl/schedule`` (issue #2073): every club's opponent in every week, and its
bye. Facts from the schedule file the server already keeps; no new outside read, and no
word on whether a game is easy or hard. Signed in, as the team pages."""

from __future__ import annotations

import asyncio
import logging
from datetime import UTC, datetime

from fastapi import APIRouter, Depends, HTTPException, Request

from ontheclock.adapters.sleeper.seasons import obj
from ontheclock.api.security import limit_client, require_token
from ontheclock.api.waivers import Lines
from ontheclock.domain.models import DomainModel
from ontheclock.usage.features import ABOUT, not_counted
from ontheclock.waivers.matchup import REGULAR_WEEKS, Fixture
from ontheclock.waivers.service import opener_near

_LOG = logging.getLogger(__name__)
_STATE_SECONDS = 3.0

router = APIRouter(
    prefix="/api/v1/nfl",
    tags=["nfl"],
    dependencies=[Depends(require_token), Depends(limit_client)],
)


class FixtureOut(DomainModel):
    opponent: str
    home: bool
    neutral: bool


class ClubSeasonOut(DomainModel):
    team: str
    weeks: list[FixtureOut | None]
    """Weeks 1 to 18 in order; ``null`` is the bye."""


class NflScheduleOut(DomainModel):
    season: int
    week: int | None
    """The regular week being played; ``None`` outside the season."""
    clubs: list[ClubSeasonOut]
    """Empty while the season's schedule isn't out."""


async def _when(request: Request) -> tuple[int, int | None]:
    """The season whose schedule is wanted (the leagues' season, so that in spring it is
    the coming one) and its regular week, if one is being played."""
    try:
        client = request.app.state.sleeper_client
        state = obj(await asyncio.wait_for(client.get_raw_nfl_state(), _STATE_SECONDS))
        season = int(str(state.get("league_season") or state.get("season")))
    except Exception as error:  # the feed is someone else's: any failure is the same here
        _LOG.warning("nfl schedule: the season couldn't be read: %s", type(error).__name__)
        raise HTTPException(503, "Couldn't read the schedule. Try again.") from None
    week, kind = state.get("week"), state.get("season_type")
    if str(state.get("season")) != str(season):
        return season, None
    if kind == "pre" and opener_near(state, datetime.now(UTC)):
        return season, 1
    if kind == "regular" and isinstance(week, int) and week in REGULAR_WEEKS:
        return season, week
    return season, None


def _fixture(game: Fixture | None) -> FixtureOut | None:
    return None if game is None else FixtureOut.model_validate(game, from_attributes=True)


@router.get("/schedule", response_model=NflScheduleOut)
@not_counted(ABOUT)
async def nfl_schedule(request: Request, lines: Lines) -> NflScheduleOut:
    season, week = await _when(request)
    grid = await lines.season(season)
    if grid is None:
        raise HTTPException(503, "Couldn't read the schedule. Try again.")
    clubs = [
        ClubSeasonOut(team=team, weeks=[_fixture(g) for g in grid[team]]) for team in sorted(grid)
    ]
    return NflScheduleOut(season=season, week=week, clubs=clubs)
