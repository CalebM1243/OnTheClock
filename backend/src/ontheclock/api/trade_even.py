"""One player who would bring a lopsided trade closer to even (issue #2951,
docs/TRADES.md, "Closer to even"). Read-only: nothing is sent to the league.

* ``POST /api/v1/{sleeper|espn}/leagues/{league_id}/trade-even``: the body of the trade
  check, the person's team and the players kept; at most three players, each with the two
  sides the check would answer with him added.
"""

from __future__ import annotations

import time
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import Field

from ontheclock.api.listed import listed_players, with_names
from ontheclock.api.security import limit_client, require_token
from ontheclock.api.trades import (
    ANALYSIS_SECONDS,
    EspnId,
    SleeperId,
    TradePlayerOut,
    TradeRequest,
    TradeSideOut,
    _kept,
    _player,
    _sleeper_league,
    _with_defender_places,
    analysis_out,
    get_trades,
    trades_off,
)
from ontheclock.api.turns import turns_of
from ontheclock.api.waivers import _caller_key, league_place
from ontheclock.domain.models import DomainModel
from ontheclock.features import STAND_IN, feature_on
from ontheclock.league_copies import Kind, restored
from ontheclock.trades.analysis import TradeError
from ontheclock.trades.even import closer
from ontheclock.trades.finder import _closed
from ontheclock.trades.league import TradeLeague
from ontheclock.trades.points import PlayerPoints
from ontheclock.trades.sleeper import TradeService
from ontheclock.usage.features import Feature, counts_as

router = APIRouter(
    prefix="/api/v1",
    tags=["trades"],
    dependencies=[Depends(require_token), Depends(limit_client)],
)


class TradeEvenRequest(TradeRequest):
    team: Annotated[str, Field(pattern=r"^\d{1,4}$")]
    """The person's own team: one of the two."""
    keep: list[Annotated[str, Field(max_length=40)]] = Field(default_factory=list, max_length=5)
    """The person's players never named."""


class EvenPlayerOut(DomainModel):
    player: TradePlayerOut
    from_team: str
    sides: list[TradeSideOut]
    """The two sides with him added, as the trade check answers them."""


class TradeEvenOut(DomainModel):
    weeks_counted: int
    players: list[EvenPlayerOut]
    """Smallest cost to the person first; empty when none passes or the trade isn't
    lopsided."""


def even_out(league: TradeLeague, body: TradeEvenRequest) -> TradeEvenOut:
    points = PlayerPoints(league)
    if _closed(league) or trades_off(league):
        return TradeEvenOut(weeks_counted=points.window(), players=[])
    found = closer(
        league,
        body.team_a,
        body.team_b,
        body.a_gives,
        body.b_gives,
        mine=body.team,
        keep=body.keep,
        until=time.monotonic() + ANALYSIS_SECONDS,
    )
    return TradeEvenOut(
        weeks_counted=points.window(),
        players=[
            EvenPlayerOut(
                player=_player(points, c.player_id),
                from_team=c.from_team,
                sides=analysis_out(league, c.result).sides,
            )
            for c in found
        ],
    )


async def _answer(request: Request, league: TradeLeague, body: TradeEvenRequest) -> TradeEvenOut:
    if body.team not in (body.team_a, body.team_b):
        raise HTTPException(status_code=422, detail="your team is not in this trade")
    try:
        out = await turns_of(request.app).run(_caller_key(request), even_out, league, body)
    except TradeError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except TimeoutError as exc:
        raise HTTPException(status_code=503, detail="Looking for a player took too long") from exc
    out = await _with_defender_places(request, league, out)
    return with_names(out, listed_players(request.app))


@router.post(
    "/sleeper/leagues/{league_id}/trade-even",
    response_model=TradeEvenOut,
    dependencies=[Depends(league_place)],
)
@counts_as(Feature.TRADES)
async def sleeper_trade_even(
    request: Request,
    league_id: SleeperId,
    body: TradeEvenRequest,
    service: Annotated[TradeService, Depends(get_trades)],
) -> TradeEvenOut:
    owner = feature_on(request, STAND_IN)
    league = await _sleeper_league(service, league_id, None, owner=owner)
    return await _answer(request, league, body)


@router.post(
    "/espn/leagues/{league_id}/trade-even",
    response_model=TradeEvenOut,
    dependencies=[restored(Kind.WAIVERS)],
)
@counts_as(Feature.TRADES)
async def espn_trade_even(
    request: Request, league_id: EspnId, body: TradeEvenRequest
) -> TradeEvenOut:
    return await _answer(request, await _kept(request, league_id), body)
