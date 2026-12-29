"""``GET /api/v1/touchdown-luck`` (issue #2208): the players furthest above and below
their expected touchdowns, from the files the stand-in forecast keeps
(:mod:`ontheclock.waivers.own_week.touchdowns`). No league in it, so one answer serves
everybody. ``GET /api/v1/espn/leagues/{league_id}/rostered`` says who in the person's ESPN
league is taken, by Sleeper id, so the page can mark them: ESPN numbers players its own
way. Signed in, as the other routes."""

from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request

from ontheclock.adapters.espn.players import SleeperIndex
from ontheclock.api.security import limit_client, require_token
from ontheclock.api.trades import EspnId
from ontheclock.api.waivers import _caller_key, no_espn_read
from ontheclock.domain.models import DomainModel
from ontheclock.league_copies import Kind, restored
from ontheclock.nflverse.cache import Cache, NflverseError
from ontheclock.trades.league import TradeLeague
from ontheclock.trades.store import get_trade_store_of
from ontheclock.usage.features import TABLE, not_counted
from ontheclock.waivers.own_week.touchdowns import Game, Group, Total, read, totals

_LOG = logging.getLogger(__name__)

SHOWN = 20
NOT_HERE = "The touchdown numbers can't be read right now."

router = APIRouter(
    prefix="/api/v1",
    tags=["touchdowns"],
    dependencies=[Depends(require_token), Depends(limit_client)],
)


class TouchdownLineOut(DomainModel):
    player_id: str
    """Sleeper's id, so a page can mark the players of a league."""
    name: str
    position: str
    team: str
    games: int
    touchdowns: int
    expected: float
    difference: float
    points: float
    """PPR points from the same chances."""
    expected_points: float


class TouchdownLuckOut(DomainModel):
    season: int
    through_week: int
    """The last week in the file, which can be a day or two behind."""
    more: list[TouchdownLineOut]
    """Scored more than their chances, furthest first."""
    fewer: list[TouchdownLineOut]


@dataclass(frozen=True)
class _Held:
    key: tuple[int, str, str]
    games: list[Game]
    ids: dict[str, str]
    """GSIS id -> Sleeper id."""


def gsis_ids(cache: Cache) -> dict[str, str]:
    """GSIS id -> Sleeper id, as the stand-in matches players."""
    found: dict[str, str] = {}
    for row in cache.rows("player_ids"):
        gsis, sleeper = row.get("gsis_id") or "", row.get("sleeper_id") or ""
        if gsis not in ("", "NA") and sleeper not in ("", "NA"):
            found.setdefault(gsis, sleeper.removesuffix(".0"))
    return found


def _load(root: Path, today: date, held: _Held | None) -> _Held:
    """This season's file, or the last one's until it is out. Raises
    :class:`NflverseError` when neither is held."""
    cache = Cache(root)
    newest = today.year if today.month >= 9 else today.year - 1
    ids = cache.entry("player_ids")
    for season in (newest, newest - 1):
        entry = cache.entry("ep_weekly", season)
        if entry is None or ids is None:
            continue
        key = (season, entry.sha256, ids.sha256)
        if held is not None and held.key == key:
            return held
        return _Held(key, read(cache.rows("ep_weekly", season)), gsis_ids(cache))
    raise NflverseError("no expected points file is held")


def _out(total: Total, sleeper: str) -> TouchdownLineOut:
    expected = round(total.expected, 1)
    return TouchdownLineOut(
        player_id=sleeper,
        name=total.name,
        position=total.position,
        team=total.team,
        games=total.games,
        touchdowns=total.touchdowns,
        expected=expected,
        difference=round(total.touchdowns - expected, 1),  # of the numbers as shown
        points=round(total.points, 1),
        expected_points=round(total.expected_points, 1),
    )


def _answer(held: _Held, group: Group, *, recent: bool) -> TouchdownLuckOut:
    rows = [
        _out(t, held.ids[t.player])
        for t in totals(held.games, group, recent=recent)
        if t.player in held.ids
    ]
    rows.sort(key=lambda r: (-r.difference, r.name))
    return TouchdownLuckOut(
        season=held.key[0],
        through_week=max((g.week for g in held.games), default=0),
        more=[r for r in rows if r.difference > 0][:SHOWN],
        fewer=[r for r in reversed(rows) if r.difference < 0][:SHOWN],
    )


@router.get("/touchdown-luck", response_model=TouchdownLuckOut)
@not_counted(TABLE)
async def touchdown_luck(
    request: Request,
    position: Group = "all",
    weeks: Annotated[Literal["season", "4"], Query()] = "season",
) -> TouchdownLuckOut:
    root: Path | None = request.app.state.settings.own_week_dir
    if root is None:
        raise HTTPException(503, NOT_HERE)
    before: _Held | None = getattr(request.app.state, "touchdowns", None)
    try:
        held = await asyncio.to_thread(_load, root, datetime.now(UTC).date(), before)
    except (NflverseError, OSError, KeyError) as error:
        _LOG.warning("touchdown luck: the files can't be read: %s", type(error).__name__)
        raise HTTPException(503, NOT_HERE) from None
    request.app.state.touchdowns = held
    return await asyncio.to_thread(_answer, held, position, recent=weeks == "4")


class RosteredOut(DomainModel):
    ready: bool = True
    """False while the list of players hasn't been read: nobody can be marked yet."""
    mine: list[str]
    """Sleeper ids on the person's own team."""
    taken: list[str]
    """Sleeper ids on any team."""
    unmatched: list[str]
    """Names on a team that have no Sleeper id here: don't call one of these free."""


def rostered(league: TradeLeague, index: SleeperIndex) -> RosteredOut:
    mine: set[str] = set()
    taken: set[str] = set()
    unmatched: set[str] = set()
    for team in league.teams:
        for espn_id in (*team.players, *team.reserve):
            player = league.players.get(espn_id)
            found = index.by_espn_id(int(espn_id)) if espn_id.isdecimal() else None
            if found is None and player is not None and player.position is not None:
                found = index.by_name(player.name, player.position, player.team)
            if found is None:
                if player is not None:
                    unmatched.add(player.name)
                continue
            taken.add(found.player_id)
            if team.mine:
                mine.add(found.player_id)
    return RosteredOut(mine=sorted(mine), taken=sorted(taken), unmatched=sorted(unmatched))


@router.get(
    "/espn/leagues/{league_id}/rostered",
    response_model=RosteredOut,
    dependencies=[restored(Kind.WAIVERS)],
)
@not_counted(TABLE)
async def espn_rostered(request: Request, league_id: EspnId) -> RosteredOut:
    league = get_trade_store_of(request.app).get(_caller_key(request), league_id)
    if league is None:
        raise await no_espn_read(request, league_id)
    index = await request.app.state.advice.players.index()
    if index is None:
        return RosteredOut(ready=False, mine=[], taken=[], unmatched=[])
    return await asyncio.to_thread(rostered, league, index)
