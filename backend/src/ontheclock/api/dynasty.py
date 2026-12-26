"""The dynasty trade value chart and trade check (docs/DYNASTY_TRADES.md). Read-only;
nothing about any league is read or kept.

* ``GET /api/v1/dynasty/trade-values?format=1qb|sf``: every player on the platform's
  current dynasty list with his value, and the rookie picks' values.
* ``POST /api/v1/dynasty/trade-check``: value two sides of a trade.

Players are placed by Sleeper's current dynasty list, which comes with the season
projections the server already reads for the draft advice (no extra platform calls
beyond those, which are held for hours and shared).
"""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import Field

from ontheclock.api.security import limit_client, require_token
from ontheclock.api.waivers import OMITTED
from ontheclock.domain.models import DomainModel
from ontheclock.dynasty.current_chart import current_chart
from ontheclock.dynasty.live import is_rookie
from ontheclock.dynasty.trade_value import (
    EVEN_LEAD,
    MAX_SIDE_ITEMS,
    ROUNDS,
    TEAMS,
    Chart,
    PickAsset,
    TradeFormat,
    check_trade,
    load_chart_file,
)
from ontheclock.sessions.advice import (
    ProjectionStore,
    ProjectionsUnavailableError,
    current_draft_season,
)

router = APIRouter(
    prefix="/api/v1/dynasty",
    tags=["dynasty"],
    dependencies=[Depends(require_token), Depends(limit_client)],
)
NOT_READY = "the dynasty list can't be read right now; try again in a minute"


class DynastyValuedPlayer(DomainModel):
    player_id: str
    name: str
    position: str
    team: str | None
    place: int
    """1 = first QB/RB/WR/TE on the current dynasty list."""
    value: float
    """Points above a starter's replacement level over the next three seasons."""
    rookie: bool = Field(default=False, exclude_if=lambda v: not v, json_schema_extra=OMITTED)
    """A rookie of the season the next drafts are for."""


class RookiePickValue(DomainModel):
    round: int
    slot: int | None
    """``None``: the round's average (the slot isn't known yet)."""
    value: float


class DynastyTradeMargin(DomainModel):
    lead: float
    trades: int
    right: float


class DynastyTradeValues(DomainModel):
    format: TradeFormat
    season: str
    """The season whose projections payload carried the list."""
    horizon: int
    teams: int
    fitted_on: str
    players: list[DynastyValuedPlayer]
    picks: list[RookiePickValue]
    margins: list[DynastyTradeMargin]
    """How often the favored side of a made-up trade really scored more, by its lead,
    on seasons the curves never saw."""
    even_lead: float


class DynastyTradePickIn(DomainModel):
    season: int = Field(ge=2000, le=2100)
    round: int = Field(ge=1, le=ROUNDS)
    slot: int | None = Field(default=None, ge=1, le=32)


class DynastyTradeSideIn(DomainModel):
    players: list[Annotated[str, Field(min_length=1, max_length=40)]] = Field(
        default_factory=list, max_length=MAX_SIDE_ITEMS
    )
    picks: list[DynastyTradePickIn] = Field(default_factory=list, max_length=MAX_SIDE_ITEMS)


class DynastyTradeIn(DomainModel):
    format: TradeFormat = TradeFormat.ONE_QB
    teams: int = Field(default=TEAMS, ge=2, le=32)
    sides: list[DynastyTradeSideIn] = Field(min_length=2, max_length=2)


class DynastyTradeItemOut(DomainModel):
    label: str
    value: float
    player_id: str | None


class DynastyTradeSideOut(DomainModel):
    items: list[DynastyTradeItemOut]
    total: float


class DynastyTradeOut(DomainModel):
    format: TradeFormat
    sides: list[DynastyTradeSideOut]
    favored: int | None
    """0 or 1, the side that gets more; ``None``: about even."""
    lead: float
    right_share: float | None
    unknown: list[str]


async def chart_of(request: Request, fmt: TradeFormat) -> tuple[Chart, str]:
    store: ProjectionStore | None = getattr(request.app.state, "projections", None)
    if store is None:
        raise HTTPException(503, NOT_READY)
    found = await current_chart(store, fmt, current_draft_season())
    if found is None:
        raise HTTPException(503, NOT_READY)
    return found


async def _rookies(request: Request) -> set[str]:
    """This draft season's rookies by player id; none while its players can't be read."""
    store: ProjectionStore = request.app.state.projections
    season = current_draft_season()
    try:
        payload = await store.payload(season)
    except ProjectionsUnavailableError:
        return set()
    return {row.player_id for row in payload.rows if is_rookie(row, int(season))}


@router.get("/trade-values", response_model=DynastyTradeValues)
async def trade_values(
    request: Request, format: Annotated[TradeFormat, Query()] = TradeFormat.ONE_QB
) -> DynastyTradeValues:
    chart, season = await chart_of(request, format)
    file = load_chart_file()
    rookies = await _rookies(request)
    picks = [
        RookiePickValue(round=r, slot=s, value=round(chart.pick_value(r, s), 1))
        for r in range(1, ROUNDS + 1)
        for s in (None, *range(1, TEAMS + 1))
    ]
    return DynastyTradeValues(
        format=format,
        season=season,
        horizon=file.horizon,
        teams=TEAMS,
        fitted_on=file.fitted_on,
        players=[
            DynastyValuedPlayer(
                player_id=p.player_id,
                name=p.name,
                position=p.position,
                team=p.team,
                place=p.place,
                value=p.value,
                rookie=p.player_id in rookies,
            )
            for p in chart.players
        ],
        picks=picks,
        margins=[DynastyTradeMargin(**m.model_dump()) for m in chart.curves.margins],
        even_lead=EVEN_LEAD,
    )


@router.post("/trade-check", response_model=DynastyTradeOut)
async def trade_check(request: Request, trade: DynastyTradeIn) -> DynastyTradeOut:
    for side in trade.sides:
        if len(side.players) + len(side.picks) > MAX_SIDE_ITEMS:
            raise HTTPException(422, f"at most {MAX_SIDE_ITEMS} players and picks a side")
        for pick in side.picks:
            if pick.slot is not None and pick.slot > trade.teams:
                raise HTTPException(422, "a pick's slot is past the league's last team")
    chart, _ = await chart_of(request, trade.format)
    verdict = check_trade(
        chart,
        [
            (side.players, [PickAsset(p.season, p.round, p.slot) for p in side.picks])
            for side in trade.sides
        ],
        teams=trade.teams,
    )
    return DynastyTradeOut(
        format=trade.format,
        sides=[
            DynastyTradeSideOut(
                items=[
                    DynastyTradeItemOut(label=i.label, value=i.value, player_id=i.player_id)
                    for i in side.items
                ],
                total=side.total,
            )
            for side in verdict.sides
        ],
        favored=verdict.favored,
        lead=verdict.lead,
        right_share=verdict.right_share,
        unknown=list(verdict.unknown),
    )
