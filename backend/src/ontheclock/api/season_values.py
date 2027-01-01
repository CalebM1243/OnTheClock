"""``GET /api/v1/season-values`` (issue #2183): the season's steals and busts, from public
player numbers only (:mod:`ontheclock.report.season_values`). No league is read, so one
answer serves everybody. Signed in, as the other routes."""

from __future__ import annotations

import asyncio
import logging
import time
from datetime import UTC, date, datetime
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request

from ontheclock.adapters.sleeper.seasons import obj
from ontheclock.api.security import limit_client, require_token
from ontheclock.api.shown_picks import Source, picks_source, shown_picks
from ontheclock.board.shown_picks import SITE
from ontheclock.domain.models import DomainModel
from ontheclock.report.season_values import Season, season_values, tally_season, with_their_picks
from ontheclock.usage.features import not_counted

_LOG = logging.getLogger(__name__)

LAST_WEEK = 17
"""Week 18 isn't counted: most leagues are over."""
SHOW_FROM = 5
"""A new season is shown once this week is under way; before that, the one before."""
_HOUR = 3600.0
_DAY = 24 * _HOUR
_AT_ONCE = 4

router = APIRouter(
    prefix="/api/v1/season-values",
    tags=["season-values"],
    dependencies=[Depends(require_token), Depends(limit_client)],
)


class SeasonValueOut(DomainModel):
    player_id: str
    name: str
    position: str
    team: str | None
    pick: float | None
    """Average pick; ``None``: not taken in the first 15 rounds."""
    round: int | None
    picked_rank: int | None
    finished_rank: int
    points: float
    gave: float
    """Points over what a free player at his position scored, never below 0."""
    over: float
    """``gave`` less what the players picked around him gave."""
    missed: int
    """Games his team played that he didn't."""


class SeasonValuesOut(DomainModel):
    season: str
    weeks: int
    """Weeks counted, from week 1."""
    teams: int
    read_on: date
    """The day the average picks and the stats were read."""
    players: list[SeasonValueOut]
    picks_from: Source = "sleeper"
    """Whose average picks these are (#2918)."""


def which_season(state: dict[str, Any]) -> tuple[int, int]:
    """The season to show and its last finished week, from Sleeper's NFL state."""
    season, kind = int(str(state.get("season"))), state.get("season_type")
    week = state.get("week")
    if kind == "regular":
        if isinstance(week, int) and week >= SHOW_FROM:
            return season, min(week - 1, LAST_WEEK)
    elif kind == "post" or state.get("season_has_scores") is True:
        return season, LAST_WEEK
    return season - 1, LAST_WEEK


async def _read(client: Any, season: int, last: int) -> Season:
    gate = asyncio.Semaphore(_AT_ONCE)

    async def week(number: int) -> Any:
        async with gate:
            return await client.get_week_stats(str(season), number)

    listed, *weeks = await asyncio.gather(
        client.get_season_projections(str(season)), *(week(n) for n in range(1, last + 1))
    )
    return await asyncio.to_thread(tally_season, listed, weeks)


class SeasonCache:
    """The last season read, so that a page view costs no call to Sleeper."""

    def __init__(self) -> None:
        self._lock = asyncio.Lock()
        self._kept: tuple[tuple[int, int], float, date, Season] | None = None

    async def get(self, client: Any) -> tuple[int, date, Season]:
        state = obj(await client.get_raw_nfl_state())
        key = which_season(state)
        async with self._lock:
            kept = self._kept
            # A finished season only changes by stat corrections.
            lasts = _DAY if key[1] == LAST_WEEK else _HOUR
            if kept is None or kept[0] != key or time.monotonic() - kept[1] > lasts:
                season = await _read(client, *key)
                kept = (key, time.monotonic(), datetime.now(UTC).date(), season)
                self._kept = kept
            return key[0], kept[2], kept[3]


def _cache(request: Request) -> SeasonCache:
    cache: SeasonCache | None = getattr(request.app.state, "season_values", None)
    if cache is None:
        cache = SeasonCache()
        request.app.state.season_values = cache
    return cache


@router.get(
    "", response_model=SeasonValuesOut, responses={503: {"description": "Sleeper can't be read."}}
)
@not_counted("public player numbers of a season: no league in it, and no feature bit of its own")
async def get_season_values(
    request: Request,
    scoring: Annotated[Literal["ppr", "half", "std"], Query()] = "ppr",
    teams: Annotated[int, Query(ge=4, le=20)] = 12,
) -> SeasonValuesOut:
    """Who gave more and less than his average pick, in the season just played."""
    try:
        season, read_on, numbers = await _cache(request).get(request.app.state.sleeper_client)
    except Exception as error:  # the feed is someone else's: any failure is the same here
        _LOG.warning("season values: Sleeper couldn't be read: %s", type(error).__name__)
        raise HTTPException(503, "Couldn't read the season's numbers. Try again.") from None
    source = picks_source(request)
    if source != SITE:
        numbers = await asyncio.to_thread(with_their_picks, numbers, shown_picks(request), season)
        if not any(player.adp for player in numbers.players.values()):
            # Without a list everyone would read as taken by nobody.
            raise HTTPException(503, "Couldn't read the season's average picks. Try again.")
    rows = await asyncio.to_thread(season_values, numbers, scoring, teams)
    return SeasonValuesOut(
        season=str(season),
        weeks=numbers.weeks,
        teams=teams,
        read_on=read_on,
        picks_from=source,
        players=[SeasonValueOut.model_validate(row, from_attributes=True) for row in rows],
    )
