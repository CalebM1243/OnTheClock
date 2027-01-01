"""A trade between three teams of a Sleeper league (issue #2982, docs/TRADES.md, "Three
teams"). Read-only: nothing is sent to the league.

* ``POST /api/v1/sleeper/leagues/{league_id}/trade-three``: for each of the three teams,
  the players it gives and the team each goes to.
"""

from __future__ import annotations

from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import Field

from ontheclock.api.listed import listed_players, with_names
from ontheclock.api.security import limit_client, require_token
from ontheclock.api.trades import (
    SleeperId,
    TradeSideOut,
    _sleeper_league,
    _with_defender_places,
    byes_known,
    get_trades,
    side_out,
)
from ontheclock.api.turns import turns_of
from ontheclock.api.waivers import _caller_key, league_place
from ontheclock.domain.models import DomainModel
from ontheclock.features import STAND_IN, feature_on
from ontheclock.trades.analysis import TradeError, analyze_three
from ontheclock.trades.league import TradeLeague
from ontheclock.trades.points import PlayerPoints
from ontheclock.trades.sleeper import TradeService
from ontheclock.usage.features import Feature, counts_as

router = APIRouter(
    prefix="/api/v1",
    tags=["trades"],
    dependencies=[Depends(require_token), Depends(limit_client)],
)

TeamId = Annotated[str, Field(pattern=r"^\d{1,4}$")]


class Move(DomainModel):
    player: Annotated[str, Field(max_length=40)]
    to: TeamId


class ThreeSide(DomainModel):
    team: TeamId
    gives: Annotated[list[Move], Field(max_length=20)]


class TradeThreeRequest(DomainModel):
    sides: Annotated[list[ThreeSide], Field(min_length=3, max_length=3)]


class TradeThreeOut(DomainModel):
    week: int
    weeks_counted: int
    sides: list[TradeSideOut]
    """In the order asked. ``weekly`` and ``starts`` are empty."""
    projections_at: datetime | None
    byes_known: bool


def three_out(league: TradeLeague, body: TradeThreeRequest) -> TradeThreeOut:
    asked = []
    for side in body.sides:
        moves = {m.player: m.to for m in side.gives}
        if len(moves) != len(side.gives):
            raise TradeError("a player can only go to one team")
        asked.append((side.team, moves))
    result = analyze_three(league, asked)
    points = PlayerPoints(league)
    return TradeThreeOut(
        week=result.week,
        weeks_counted=result.weeks_counted,
        sides=[side_out(league, points, s) for s in result.sides],
        projections_at=league.projections_at,
        byes_known=byes_known(league),
    )


@router.post(
    "/sleeper/leagues/{league_id}/trade-three",
    response_model=TradeThreeOut,
    dependencies=[Depends(league_place)],
)
@counts_as(Feature.TRADES)
async def sleeper_trade_three(
    request: Request,
    league_id: SleeperId,
    body: TradeThreeRequest,
    service: Annotated[TradeService, Depends(get_trades)],
) -> TradeThreeOut:
    owner = feature_on(request, STAND_IN)
    league = await _sleeper_league(service, league_id, None, owner=owner)
    try:
        out = await turns_of(request.app).run(_caller_key(request), three_out, league, body)
    except TradeError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except TimeoutError as exc:
        raise HTTPException(status_code=503, detail="The analysis took too long") from exc
    out = await _with_defender_places(request, league, out)
    return with_names(out, listed_players(request.app))
