"""The dynasty trade value chart and trade check (docs/DYNASTY_TRADES.md). Read-only;
nothing about any league is read or kept.

* ``GET /api/v1/dynasty/trade-values?format=1qb|sf``: every player on the platform's
  current dynasty list with his value, how he moved, and the rookie picks' values.
* ``GET /api/v1/dynasty/values/{player_id}/history?format=``: his value and place on the
  days the server kept (:mod:`ontheclock.dynasty.value_history`).
* ``POST /api/v1/dynasty/trade-check``: value two sides of a trade.

Players are placed by Sleeper's current dynasty list, which comes with the season
projections the server already reads for the draft advice (no extra platform calls
beyond those, which are held for hours and shared).
"""

from __future__ import annotations

from datetime import UTC, date, datetime
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Path, Query, Request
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
from ontheclock.dynasty.value_history import ValueHistory, changes, comparable
from ontheclock.sessions.advice import (
    ProjectionStore,
    ProjectionsUnavailableError,
    current_draft_season,
)
from ontheclock.usage.features import Feature, counts_as

router = APIRouter(
    prefix="/api/v1/dynasty",
    tags=["dynasty"],
    dependencies=[Depends(require_token), Depends(limit_client)],
)
NOT_READY = "the dynasty list can't be read right now; try again in a minute"


class DynastyValueChange(DomainModel):
    places: int | None = None
    """Places gained on the list (positive: higher now); ``None`` for a new player."""
    value: float | None = None
    new: bool = Field(default=False, exclude_if=lambda v: not v, json_schema_extra=OMITTED)
    """He wasn't among the players kept then."""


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
    change: DynastyValueChange | None = Field(
        default=None, exclude_if=lambda v: v is None, json_schema_extra=OMITTED
    )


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
    change_days: int | None = Field(
        default=None, exclude_if=lambda v: v is None, json_schema_extra=OMITTED
    )
    """How many days back each player's ``change`` looks; left out until a week is kept."""
    counting_since: str | None = Field(
        default=None, exclude_if=lambda v: v is None, json_schema_extra=OMITTED
    )
    """The first day (ISO) a change can be counted from; left out where none is kept."""


class DynastyValuePoint(DomainModel):
    day: str
    value: float
    place: int


class DynastyValueLine(DomainModel):
    player_id: str
    format: TradeFormat
    points: list[DynastyValuePoint]
    """Oldest first; only days that can be compared with today."""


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


def _today() -> date:
    return datetime.now(UTC).date()


def _history(request: Request) -> ValueHistory | None:
    return getattr(request.app.state, "value_history", None)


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
@counts_as(Feature.DYNASTY)
async def trade_values(
    request: Request, format: Annotated[TradeFormat, Query()] = TradeFormat.ONE_QB
) -> DynastyTradeValues:
    chart, season = await chart_of(request, format)
    file = load_chart_file()
    rookies = await _rookies(request)
    history = _history(request)
    today = _today()
    kept = [] if history is None else comparable(history, format, season, file.fitted_on)
    found = changes(kept, chart, today)
    moved = {} if found is None else found[1]
    since = kept[0][0] if kept else None if history is None else today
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
                change=None
                if (c := moved.get(p.player_id)) is None
                else DynastyValueChange(places=c.places, value=c.value, new=c.places is None),
            )
            for p in chart.players
        ],
        picks=picks,
        margins=[DynastyTradeMargin(**m.model_dump()) for m in chart.curves.margins],
        even_lead=EVEN_LEAD,
        change_days=None if found is None else found[0],
        counting_since=None if since is None else since.isoformat(),
    )


@router.get("/values/{player_id}/history", response_model=DynastyValueLine)
@counts_as(Feature.DYNASTY)
async def value_history_of(
    request: Request,
    player_id: Annotated[str, Path(min_length=1, max_length=40)],
    format: Annotated[TradeFormat, Query()] = TradeFormat.ONE_QB,
) -> DynastyValueLine:
    _, season = await chart_of(request, format)
    history = _history(request)
    fitted_on = load_chart_file().fitted_on
    kept = [] if history is None else comparable(history, format, season, fitted_on)
    return DynastyValueLine(
        player_id=player_id,
        format=format,
        points=[
            DynastyValuePoint(day=day.isoformat(), value=held[0], place=held[1])
            for day, values in kept
            if (held := values.players.get(player_id)) is not None
        ],
    )


@router.post("/trade-check", response_model=DynastyTradeOut)
@counts_as(Feature.DYNASTY)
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
