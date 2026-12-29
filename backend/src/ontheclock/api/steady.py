"""How often each player gives a good week, for the Steady page (issue #2229): counts over
the games already played this season (:mod:`ontheclock.waivers.steady`). Read-only and no
advice.

* ``GET /api/v1/steady?position=&scoring=``
* ``GET /api/v1/sleeper/leagues/{league_id}/steady?user=&position=``
* ``GET /api/v1/espn/leagues/{league_id}/steady?position=``

The first is in standard, half or full point-per-reception scoring; a league's is in its
own, with the caller's players marked and a word on how steady their team is."""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Mapping
from typing import Annotated, Final, Literal

from fastapi import APIRouter, Depends, Query, Request

from ontheclock.adapters.errors import AdapterError
from ontheclock.adapters.sleeper.seasons import obj
from ontheclock.api.listed import DEFENDER, UNKNOWN_PLAYER, listed_players
from ontheclock.api.player import _sleeper_stats
from ontheclock.api.player_list import _espn_read
from ontheclock.api.security import limit_client, require_token
from ontheclock.api.swap import (
    SleeperLeagueId,
    SleeperUser,
    _espn_kept,
    _sleeper,
    get_swap_reads,
)
from ontheclock.api.turns import turns_of
from ontheclock.api.waivers import (
    EspnLeagueId,
    Lines,
    _caller_key,
    _settled,
    get_waivers,
    league_place,
)
from ontheclock.backtest.scoring import league_scoring
from ontheclock.domain.models import DomainModel
from ontheclock.league_copies import Kind, restored
from ontheclock.usage.features import Feature, counts_as
from ontheclock.waivers import steady as counting
from ontheclock.waivers.service import MAX_WEEK, WaiverService
from ontheclock.waivers.stats import SeasonStats
from ontheclock.waivers.swap_espn import kept_context
from ontheclock.waivers.swap_sleeper import SwapReads

_log = logging.getLogger(__name__)

router = APIRouter(
    prefix="/api/v1",
    tags=["waivers"],
    dependencies=[Depends(require_token), Depends(limit_client)],
)

Position = Literal["QB", "RB", "WR", "TE", "K", "DEF"]
Scoring = Literal["standard", "half", "ppr"]
_PER_CATCH: Final[Mapping[str, float]] = {"standard": 0.0, "half": 0.5, "ppr": 1.0}


class SteadyGameOut(DomainModel):
    week: int
    points: float
    few_snaps: bool
    """He normally plays much of the game and played very little of this one."""


class SteadyRowOut(DomainModel):
    player_id: str
    name: str
    team: str | None
    mine: bool
    games: int
    missed: int
    """Weeks without a game, byes aside."""
    median: float
    low: float
    """With ``high``: the middle half of his games."""
    high: float
    best: float
    worst: float
    reached: list[int]
    """How many games reached each of ``marks``."""
    starter_weeks: int
    """Weeks among the best ``starters`` at his position."""
    played: list[SteadyGameOut]


class SteadyListOut(DomainModel):
    scored: bool
    """False: there is no season to count (the off-season, or scores that can't be read)."""
    weeks: int
    """Weeks of the season counted."""
    fewest: int
    """A player needs this many games to be listed."""
    position: Position
    marks: list[int]
    starters: int
    team: Literal["steadier", "less", "same"] | None
    """How the caller's best players compare with the other teams' in the league."""
    players: list[SteadyRowOut]


def _name(listed: Mapping[str, object], player_id: str) -> str:
    name = getattr(listed.get(player_id), "name", None)
    if name and name != player_id:
        return str(name)
    return UNKNOWN_PLAYER if player_id.isdecimal() else DEFENDER


def _row(one: counting.Player, listed: Mapping[str, object], mine: bool) -> SteadyRowOut:
    found = one.counted
    return SteadyRowOut(
        player_id=one.player_id,
        name=_name(listed, one.player_id),
        team=getattr(listed.get(one.player_id), "team", None),
        mine=mine,
        games=found.games,
        missed=one.missed,
        median=round(found.median, 1),
        low=found.low,
        high=found.high,
        best=found.best,
        worst=found.worst,
        reached=list(found.reached),
        starter_weeks=one.starter_weeks,
        played=[
            SteadyGameOut(week=game.week, points=game.points, few_snaps=game.few_snaps)
            for game in one.played
        ],
    )


def _answer(
    stats: SeasonStats | None,
    position: Position,
    listed: Mapping[str, object],
    mine: frozenset[str] = frozenset(),
    others: tuple[frozenset[str], ...] = (),
) -> SteadyListOut:
    found: list[counting.Player] = []
    team = None
    if stats is not None:
        found = counting.players(stats, position)
        if mine:
            by_position = {
                one: found if one == position else counting.players(stats, one)
                for one in counting.TEAM_BEST
            }
            team = counting.verdict(mine, others, by_position)
    found.sort(key=lambda one: (-one.counted.median, one.player_id))
    return SteadyListOut.model_validate(
        {
            "scored": stats is not None and stats.weeks > 0,
            "weeks": 0 if stats is None else stats.weeks,
            "fewest": counting.MIN_GAMES,
            "position": position,
            "marks": list(counting.MARKS[position]),
            "starters": counting.STARTERS[position],
            "team": team,
            "players": [_row(one, listed, one.player_id in mine) for one in found],
        }
    )


async def _season(service: WaiverService, scoring: Scoring) -> SeasonStats | None:
    """This season so far; after the regular season, all of it. Only the season Sleeper's
    calendar is on, so the store every league page reads is never emptied."""
    try:
        state = obj(await service.client.get_raw_nfl_state())
        season = str(state.get("season") or "")
        if not season.isdecimal() or state.get("season_type") == "pre":
            return None
        week = state.get("week") if state.get("season_type") == "regular" else MAX_WEEK
        if not isinstance(week, int) or not 1 <= week <= MAX_WEEK:
            return None
        return await service.season_stats(season, week, league_scoring(_PER_CATCH[scoring]))
    except (AdapterError, ValueError) as exc:
        _log.warning("the season's games could not be read (%s)", type(exc).__name__)
        return None


@router.get("/steady", response_model=SteadyListOut)
@counts_as(Feature.WAIVERS)
async def steady(
    request: Request,
    service: Annotated[WaiverService, Depends(get_waivers)],
    position: Annotated[Position, Query()] = "RB",
    scoring: Annotated[Scoring, Query()] = "ppr",
) -> SteadyListOut:
    """Everyone at a position with six games or more."""
    stats = await _season(service, scoring)
    return await turns_of(request.app).run(
        _caller_key(request), _answer, stats, position, listed_players(request.app)
    )


@router.get(
    "/sleeper/leagues/{league_id}/steady",
    response_model=SteadyListOut,
    dependencies=[Depends(league_place)],
)
@counts_as(Feature.WAIVERS)
async def sleeper_steady(
    request: Request,
    league_id: SleeperLeagueId,
    user: SleeperUser,
    service: Annotated[WaiverService, Depends(get_waivers)],
    lines: Lines,
    reads: Annotated[SwapReads, Depends(get_swap_reads)],
    position: Annotated[Position, Query()] = "RB",
) -> SteadyListOut:
    """As :func:`steady`, in a Sleeper league's scoring."""
    context, (_, stats, _) = await asyncio.gather(
        _sleeper(request, league_id, user, service, lines, reads),
        _sleeper_stats(service, league_id),
    )
    teams: dict[str, set[str]] = {}
    for player_id, team in context.owners.items():
        teams.setdefault(team, set()).add(player_id)
    return await turns_of(request.app).run(
        _caller_key(request),
        _answer,
        stats,
        position,
        listed_players(request.app),
        context.mine,
        tuple(frozenset(team) for team in teams.values()),
    )


@router.get(
    "/espn/leagues/{league_id}/steady",
    response_model=SteadyListOut,
    dependencies=[restored(Kind.WAIVERS)],
)
@counts_as(Feature.WAIVERS)
async def espn_steady(
    request: Request,
    league_id: EspnLeagueId,
    service: Annotated[WaiverService, Depends(get_waivers)],
    lines: Lines,
    position: Annotated[Position, Query()] = "RB",
) -> SteadyListOut:
    """As :func:`steady`, for a league the extension read on ESPN."""
    kept, snapshot = await _espn_kept(request, league_id)
    games = await lines.week(kept.season, kept.period)
    byes = await lines.byes(kept.season)
    read = await _espn_read(request, service, kept)
    settled = await _settled(snapshot, lines)
    turns = turns_of(request.app)
    caller = _caller_key(request)
    context = await turns.run(caller, kept_context, kept, games, lines.now(), byes, settled)
    # ESPN's players under the ids the season's games are kept by.
    keys = read.keys or {}
    teams: dict[str, set[str]] = {}
    for player_id, team in context.owners.items():
        if (key := keys.get(player_id)) is not None:
            teams.setdefault(team, set()).add(key)
    return await turns.run(
        caller,
        _answer,
        read.stats,
        position,
        listed_players(request.app),
        frozenset(key for player_id in context.mine if (key := keys.get(player_id)) is not None),
        tuple(frozenset(team) for team in teams.values()),
    )
