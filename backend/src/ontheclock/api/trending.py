"""``GET /api/v1/trending`` (issue #2199): the players everybody is adding and dropping
today on Sleeper. ``GET /api/v1/trending/leagues`` says which of them nobody has in the
leagues named: from rosters alone (ESPN: the league as last sent to us), with no advice.
Signed in, as the other routes."""

from __future__ import annotations

import asyncio
import logging
from typing import Annotated, Any, Final, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request

from ontheclock.adapters.errors import AdapterError
from ontheclock.adapters.sleeper.seasons import obj
from ontheclock.api.nfl_games import current_week
from ontheclock.api.security import limit_client, require_token
from ontheclock.api.swap import sleeper_key
from ontheclock.api.waivers import current_league, game_lines_of, get_waivers_of, league_place
from ontheclock.backtest.scoring import league_scoring
from ontheclock.domain.models import DomainModel
from ontheclock.usage.features import TRENDING, not_counted
from ontheclock.waivers.matchup import Game
from ontheclock.waivers.player_games import opponent_of
from ontheclock.waivers.service import WaiverService
from ontheclock.waivers.trending_page import (
    HOURS,
    TrendingLists,
    snap_change,
    teammate_away,
)

_LOG = logging.getLogger(__name__)

MAX_LEAGUES: Final = 10
"""Of each site. Every league taken is answered."""

router = APIRouter(
    prefix="/api/v1/trending",
    tags=["waivers"],
    dependencies=[Depends(require_token), Depends(limit_client)],
)

LeagueId = Annotated[str, Query(pattern=r"^\d{1,20}$")]


class TrendingPlayer(DomainModel):
    player_id: str
    """Sleeper's id."""
    name: str
    position: str | None
    team: str | None
    injury: str | None
    count: int
    """How many Sleeper teams added (or dropped) him in the last day."""
    opponent: str | None
    """This week's, "vs KC" or "@ BUF"; ``None`` on a bye or out of season."""
    fact: str | None


class TrendingOut(DomainModel):
    hours: int
    week: int | None
    """``None``: out of season, when the lists are short and full of dynasty adds."""
    added: list[TrendingPlayer]
    dropped: list[TrendingPlayer]


class TrendingLeague(DomainModel):
    platform: Literal["sleeper", "espn"]
    league_id: str
    known: bool
    """``False``: the league couldn't be read, so nothing is said of it."""
    free: list[str]
    """Sleeper ids of the trending players nobody in the league has."""
    ids: dict[str, str]
    """For an ESPN league: its own id of each trending player, by Sleeper's."""


class TrendingLeagues(DomainModel):
    leagues: list[TrendingLeague]


def _lists_of(request: Request) -> TrendingLists:
    state = request.app.state
    lists: TrendingLists | None = getattr(state, "trending_lists", None)
    if lists is None:
        lists = state.trending_lists = TrendingLists()
    return lists


async def _games(request: Request, season: int, week: int | None) -> dict[str, Game]:
    if week is None:
        return {}
    read = await game_lines_of(request.app).week(season, week)
    return {} if read is None else dict(read.games)


async def _snaps(service: WaiverService, season: int, week: int | None) -> bool:
    """Whether the season's games are held, so a player's snaps can be asked for."""
    if week is None or week < 3:
        return False
    try:
        table = league_scoring(1.0)
        return await service.season_stats(str(season), week, table) is not None
    except (AdapterError, ValueError) as exc:  # an extra: the list stands without it
        _LOG.warning("trending: the games couldn't be read (%s)", type(exc).__name__)
        return False


@router.get("", response_model=TrendingOut)
@not_counted(TRENDING)
async def trending(request: Request) -> TrendingOut:
    lists = await _lists_of(request).read(request.app.state.sleeper_client)
    if lists is None:
        raise HTTPException(503, "Couldn't read today's adds and drops. Try again.")
    season, week = await current_week(request)
    service = get_waivers_of(request.app)
    try:
        players = await service.directory(str(season), week)
    except (AdapterError, ValueError) as exc:
        _LOG.warning("trending: the players couldn't be read (%s)", type(exc).__name__)
        raise HTTPException(503, "Couldn't read the players. Try again.") from None
    games = await _games(request, season, week)
    snaps = await _snaps(service, season, week)

    def row(player_id: str, count: int, added: bool) -> TrendingPlayer | None:
        player = players.get(player_id)
        if player is None:
            return None
        game = None if player.team is None else games.get(player.team)
        opponent = None
        if game is not None and player.team is not None:
            other = opponent_of(games, player.team)
            opponent = None if other is None else f"{'vs' if game.home else '@'} {other}"
        fact = teammate_away(player, players) if added else None
        if fact is None and snaps and week is not None:
            fact = snap_change(service.week_stats(str(season), week, player_id), week)
        return TrendingPlayer(
            player_id=player_id,
            name=player.name,
            position=None if player.position is None else player.position.value,
            team=player.team,
            injury=player.injury,
            count=count,
            opponent=opponent,
            fact=fact,
        )

    def rows(listed: tuple[tuple[str, int], ...], added: bool) -> list[TrendingPlayer]:
        return [r for pid, n in listed if (r := row(pid, n, added)) is not None]

    return TrendingOut(
        hours=HOURS,
        week=week,
        added=rows(lists.added, True),
        dropped=rows(lists.dropped, False),
    )


def _held(rosters: object) -> set[str] | None:
    """Everyone on a Sleeper league's rosters; ``None`` for an answer that isn't rosters."""
    if not isinstance(rosters, list) or not rosters:
        return None
    return {
        str(player)
        for roster in rosters
        for player in (obj(roster).get("players") or [])
        if isinstance(player, str | int)
    }


async def _sleeper(request: Request, league_id: str, wanted: list[str]) -> TrendingLeague:
    try:
        held = _held(await request.app.state.sleeper_client.get_raw(f"/league/{league_id}/rosters"))
    except (AdapterError, ValueError) as exc:
        _LOG.warning("trending: a league's rosters couldn't be read (%s)", type(exc).__name__)
        held = None
    return TrendingLeague(
        platform="sleeper",
        league_id=league_id,
        known=held is not None,
        free=[] if held is None else [p for p in wanted if p not in held],
        ids={},
    )


async def _espn(request: Request, league_id: str, wanted: set[str]) -> TrendingLeague:
    """From the league as the extension last sent it: it lists every rostered player and
    the best free ones, so a player in neither isn't said to be anything."""
    unknown = TrendingLeague(platform="espn", league_id=league_id, known=False, free=[], ids={})
    try:
        kept = await current_league(request, league_id)
    except HTTPException:
        return unknown
    if kept is None or kept.snapshot is None:
        return unknown
    held = {player for team in kept.snapshot.teams for player in team.players}
    ids: dict[str, str] = {}
    free: list[str] = []
    for player in kept.snapshot.players:
        try:
            key = await sleeper_key(request, player)
        except (AdapterError, ValueError) as exc:
            _LOG.warning("trending: ESPN players couldn't be matched (%s)", type(exc).__name__)
            return unknown
        if key is None or key not in wanted:
            continue
        ids[key] = str(player.id)
        if player.id not in held:
            free.append(key)
    return TrendingLeague(platform="espn", league_id=league_id, known=True, free=free, ids=ids)


@router.get("/leagues", response_model=TrendingLeagues, dependencies=[Depends(league_place)])
@not_counted(TRENDING)
async def trending_leagues(
    request: Request,
    sleeper: Annotated[list[LeagueId] | None, Query(max_length=MAX_LEAGUES)] = None,
    espn: Annotated[list[LeagueId] | None, Query(max_length=MAX_LEAGUES)] = None,
) -> TrendingLeagues:
    lists = await _lists_of(request).read(request.app.state.sleeper_client)
    if lists is None:
        raise HTTPException(503, "Couldn't read today's adds and drops. Try again.")
    wanted = list(dict.fromkeys(pid for pid, _ in (*lists.added, *lists.dropped)))
    asked: list[Any] = [_sleeper(request, one, wanted) for one in dict.fromkeys(sleeper or [])]
    asked += [_espn(request, one, set(wanted)) for one in dict.fromkeys(espn or [])]
    return TrendingLeagues(leagues=list(await asyncio.gather(*asked)))
