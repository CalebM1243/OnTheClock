"""Team strength by position (issue #1984, docs/POWER_RANKINGS.md). Read-only.

* ``GET /api/v1/{sleeper|espn}/leagues/{league_id}/strengths``: every team's expected
  points a week at each position over the weeks left, and its place. The league is read
  as the trade analyzer's ``trade-league`` routes read it (:mod:`ontheclock.api.trades`).
"""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Request

from ontheclock.api.security import limit_client, require_token
from ontheclock.api.trades import (
    EspnId,
    SleeperId,
    _kept,
    _sleeper_league,
    get_trades,
)
from ontheclock.api.turns import turns_of
from ontheclock.api.waivers import _caller_key, league_place
from ontheclock.domain.models import DomainModel
from ontheclock.features import STAND_IN, feature_on
from ontheclock.league_copies import Kind, restored
from ontheclock.trades.league import TradeLeague
from ontheclock.trades.sleeper import TradeService
from ontheclock.trades.strengths import strengths
from ontheclock.usage.features import Feature, counts_as

router = APIRouter(
    prefix="/api/v1",
    tags=["power rankings"],
    dependencies=[Depends(require_token), Depends(limit_client)],
)


class PositionStrengthOut(DomainModel):
    position: str
    points: float
    """Expected points a week over the weeks left."""
    place: int


class TeamStrengthOut(DomainModel):
    team: int
    positions: list[PositionStrengthOut]


class StrengthsOut(DomainModel):
    week: int
    weeks: int
    teams: list[TeamStrengthOut]


def strengths_out(league: TradeLeague) -> StrengthsOut:
    found = strengths(league)
    return StrengthsOut(
        week=found.week,
        weeks=found.weeks,
        teams=[
            TeamStrengthOut(
                team=int(team.team_id),
                positions=[
                    PositionStrengthOut(position=p.position.value, points=p.points, place=p.place)
                    for p in team.positions
                ],
            )
            for team in found.teams
        ],
    )


async def _answer(request: Request, league: TradeLeague) -> StrengthsOut:
    return await turns_of(request.app).run(_caller_key(request), strengths_out, league)


@router.get(
    "/sleeper/leagues/{league_id}/strengths",
    response_model=StrengthsOut,
    dependencies=[Depends(league_place)],
)
@counts_as(Feature.POWER_RANKINGS)
async def sleeper_strengths(
    request: Request,
    league_id: SleeperId,
    service: Annotated[TradeService, Depends(get_trades)],
) -> StrengthsOut:
    owner = feature_on(request, STAND_IN)
    return await _answer(request, await _sleeper_league(service, league_id, None, owner=owner))


@router.get(
    "/espn/leagues/{league_id}/strengths",
    response_model=StrengthsOut,
    dependencies=[restored(Kind.WAIVERS, Kind.HISTORY)],
)
@counts_as(Feature.POWER_RANKINGS)
async def espn_strengths(request: Request, league_id: EspnId) -> StrengthsOut:
    return await _answer(request, await _kept(request, league_id))
