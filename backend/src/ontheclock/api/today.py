"""``GET /api/v1/today`` (issue #2875): what happened to players in the last days, from the
stores the server keeps (injury words, club changes, depth charts), the week's snap shares and
Sleeper's most added. No league in it, so one answer serves everybody. A source that is off or
can't be read is left out and named in ``missing``. Signed in, as the other routes."""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Awaitable
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Annotated, Final

from fastapi import APIRouter, Depends, HTTPException, Query, Request

from ontheclock import player_news
from ontheclock.api import nfl_roles
from ontheclock.api.club_changes import season_totals
from ontheclock.api.espn_numbers import espn_number
from ontheclock.api.listed import listed_players
from ontheclock.api.nfl_games import current_week
from ontheclock.api.security import limit_client, require_token
from ontheclock.api.touchdowns import gsis_ids
from ontheclock.api.trending import lists_of
from ontheclock.api.waivers import game_lines_of
from ontheclock.domain.models import DomainModel
from ontheclock.nflverse.cache import Cache, NflverseError
from ontheclock.sessions.espn_players import SleeperPlayerList
from ontheclock.usage.features import TABLE, not_counted
from ontheclock.waivers.roles import SNAP_CHANGE

_LOG = logging.getLogger(__name__)

MOST_DAYS: Final = 14
TOP_PLACE: Final = 60
"""Among this many at his position, this season or last, a player is one people know."""
CHART_PLACE: Final = 2
_US_EAST: Final = timedelta(hours=5)

router = APIRouter(
    prefix="/api/v1",
    tags=["today"],
    dependencies=[Depends(require_token), Depends(limit_client)],
)


class FactOut(DomainModel):
    kind: player_news.Kind
    before: str | None
    after: str | None


class NewsOut(DomainModel):
    day: str
    player_id: str
    """Sleeper's id."""
    espn_id: int | None
    name: str
    position: str
    team: str | None
    """His club now."""
    known: bool
    """``False``: shown only when he is one of the reader's own players."""
    facts: list[FactOut]


class TodayOut(DomainModel):
    today: str
    days: int
    rows: list[NewsOut]
    missing: list[str]
    """Sources left out of this answer."""


def _injuries(request: Request) -> list[player_news.Seen]:
    held = getattr(request.app.state, "injury_changes", None)
    if held is None:
        raise LookupError
    return player_news.injuries(held.rows())


def _moves(request: Request) -> list[player_news.Seen]:
    held = getattr(request.app.state, "club_changes", None)
    if held is None:
        raise LookupError
    return player_news.moves(held.rows())


def _depth(request: Request) -> list[player_news.Seen]:
    held = getattr(request.app.state, "depth_changes", None)
    if held is None:
        raise LookupError
    return player_news.depth(held.rows())


async def _snaps(request: Request) -> list[player_news.Seen]:
    """The last week read, dated the day after its last game; nothing out of season."""
    found = await nfl_roles.nfl_roles(request, position=None, way=None)
    if found.through is None:
        return []
    season, _ = await current_week(request)
    read = await game_lines_of(request.app).week(season, found.through)
    if read is None or not read.games:
        raise LookupError
    last = max(game.kickoff for game in read.games.values())
    day = ((last - _US_EAST).date() + timedelta(days=1)).isoformat()
    shares = [
        (r.player_id, r.snaps_before, r.snaps_now)
        for r in found.rows
        if r.snaps_before is not None and r.snaps_now is not None
    ]
    return player_news.snaps(shares, day, SNAP_CHANGE)


async def _added(request: Request, today: date) -> list[player_news.Seen]:
    lists = await lists_of(request).read(request.app.state.sleeper_client)
    if lists is None:
        raise LookupError
    return player_news.added((player_id for player_id, _ in lists.added), today.isoformat())


def _top_places(root: Path, today: date) -> set[str]:
    """Those among the best at their position this season or last."""
    cache = Cache(root)
    ids = gsis_ids(cache)
    newest = today.year if today.month >= 9 else today.year - 1
    found: set[str] = set()
    for season in (newest, newest - 1):
        if cache.entry("player_stats", season) is not None:
            places = season_totals(cache, season, ids).places
            found |= {player_id for player_id, place in places.items() if place <= TOP_PLACE}
    return found


async def _known(request: Request, today: date) -> set[str]:
    held: SleeperPlayerList | None = getattr(request.app.state, "sleeper_players", None)
    depth = {} if held is None else held.depth()
    found = {player_id for player_id, (_, place) in depth.items() if place <= CHART_PLACE}
    root: Path | None = request.app.state.settings.own_week_dir
    if root is None:
        return found
    state = request.app.state
    kept: tuple[date, set[str]] | None = getattr(state, "news_known", None)
    if kept is None or kept[0] != today:
        try:
            kept = (today, await asyncio.to_thread(_top_places, root, today))
        except (NflverseError, OSError, KeyError) as error:
            _LOG.warning("player news: the season files can't be read: %s", type(error).__name__)
            return found
        state.news_known = kept
    return found | kept[1]


async def _read(
    name: str, source: Awaitable[list[player_news.Seen]], missing: list[str]
) -> list[player_news.Seen]:
    try:
        return await source
    except (LookupError, HTTPException) as error:
        _LOG.info("player news: %s left out (%s)", name, type(error).__name__)
    except Exception as error:  # one source failing never takes the page with it
        _LOG.warning("player news: %s can't be read (%s)", name, type(error).__name__)
    missing.append(name)
    return []


async def _stored(request: Request, today: date) -> tuple[list[player_news.Seen], list[str]]:
    missing: list[str] = []
    sources = {
        "injuries": asyncio.to_thread(_injuries, request),
        "moves": asyncio.to_thread(_moves, request),
        "depth": asyncio.to_thread(_depth, request),
        "snaps": _snaps(request),
        "adds": _added(request, today),
    }
    found = await asyncio.gather(*(_read(name, s, missing) for name, s in sources.items()))
    return [one for source in found for one in source], sorted(missing)


@router.get("/today", response_model=TodayOut)
@not_counted(TABLE)
async def today_news(
    request: Request, days: Annotated[int, Query(ge=1, le=MOST_DAYS)] = 7
) -> TodayOut:
    today = datetime.now(UTC).date()
    players = listed_players(request.app)
    if not players:
        return TodayOut(today=today.isoformat(), days=days, rows=[], missing=["players"])
    seen, missing = await _stored(request, today)
    rows = player_news.news(seen, players, await _known(request, today), today, days)
    return TodayOut(
        today=today.isoformat(),
        days=days,
        rows=[
            NewsOut(
                day=r.day,
                player_id=r.player.player_id,
                espn_id=espn_number(r.player),
                name=r.player.name,
                position=r.player.position.value if r.player.position else "",
                team=r.player.team,
                known=r.known,
                facts=[FactOut(kind=f.kind, before=f.before, after=f.after) for f in r.facts],
            )
            for r in rows
        ],
        missing=missing,
    )
