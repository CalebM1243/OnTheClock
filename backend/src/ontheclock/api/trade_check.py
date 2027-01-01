"""Check a trade without a league (issue #2143).

``POST /api/v1/trade-check``: the players given and got, the league's size, scoring and
lineup spots, and if wanted the rest of the asker's team. The numbers are the season's
own that Trades uses (:mod:`ontheclock.trades.no_league`). The players are found by name
with ``GET /api/v1/keepers/players``."""

from __future__ import annotations

import asyncio
from datetime import datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import Field

from ontheclock.adapters.errors import PlatformUnavailableError, UnexpectedPayloadError
from ontheclock.adapters.sleeper.projections import league_table
from ontheclock.adapters.sleeper.seasons import obj
from ontheclock.api.security import limit_client, require_token
from ontheclock.api.trades import ANALYSIS_SECONDS, _for_a_trade
from ontheclock.api.waivers import get_game_lines, get_waivers, league_place, news_notes
from ontheclock.domain.models import DomainModel, ScoringSettings
from ontheclock.features import STAND_IN, feature_on
from ontheclock.trades.analysis import TradeError
from ontheclock.trades.no_league import (
    PLAYOFF_WEEKS,
    REGULAR_WEEKS,
    Asked,
    Checked,
    Read,
    Spots,
    check_trade,
)
from ontheclock.usage.features import Feature, counts_as
from ontheclock.waivers.service import WaiverService

router = APIRouter(
    prefix="/api/v1",
    tags=["trade-check"],
    dependencies=[Depends(require_token), Depends(limit_client)],
)
MAX_SIDE = 5
NOT_OPEN = "The trade check opens with week 1 of the season."
ENDED = "The fantasy season is over. The trade check opens again with week 1 of the next."
PlayerId = Annotated[str, Field(pattern=r"^[A-Za-z0-9]{1,12}$")]
Side = Annotated[list[PlayerId], Field(min_length=1, max_length=MAX_SIDE)]


class SpotsIn(DomainModel):
    qb: int = Field(default=1, ge=0, le=3)
    rb: int = Field(default=2, ge=0, le=5)
    wr: int = Field(default=2, ge=0, le=5)
    te: int = Field(default=1, ge=0, le=3)
    flex: int = Field(default=1, ge=0, le=4)
    superflex: int = Field(default=0, ge=0, le=2)
    k: int = Field(default=1, ge=0, le=2)
    dst: int = Field(default=1, ge=0, le=2)
    bench: int = Field(default=6, ge=0, le=20)


class TradeCheckIn(DomainModel):
    give: Side
    get: Side
    teams: int = Field(default=12, ge=4, le=20)
    scoring: Literal["ppr", "half", "std"] = "ppr"
    pass_td: Literal[4, 6] = 4
    te_premium: float = Field(default=0.0, ge=0, le=2)
    spots: SpotsIn = Field(default_factory=SpotsIn)
    team: list[PlayerId] = Field(default_factory=list, max_length=30)
    """The rest of your team (not the players you give)."""


class CheckedPlayer(DomainModel):
    player_id: str
    name: str
    position: str | None
    team: str | None
    injury: str | None
    worth: float
    """Points above a free player at his position over the weeks counted."""


class TradeCheckOut(DomainModel):
    week: int
    weeks_counted: int
    change: float
    """Points you gain over the weeks counted (negative: you lose)."""
    with_team: bool
    give: list[CheckedPlayer]
    get: list[CheckedPlayer]
    dropped: list[str]
    """Names of players you would have to drop to fit your team."""
    projections_at: datetime | None
    notes: list[str]


async def _week(service: WaiverService) -> tuple[str, int]:
    state = obj(await service.client.get_raw_nfl_state())
    season, week = str(state.get("season") or ""), state.get("week")
    kind, last = state.get("season_type"), REGULAR_WEEKS + PLAYOFF_WEEKS
    if kind == "post" or (kind == "regular" and isinstance(week, int) and week > last):
        raise HTTPException(409, ENDED)
    if kind != "regular" or not isinstance(week, int) or week < 1:
        raise HTTPException(409, NOT_OPEN)
    return season, week


async def _read(request: Request, body: TradeCheckIn) -> tuple[Read, str]:
    service = get_waivers(request)
    scoring = ScoringSettings(
        points_per_reception={"ppr": 1.0, "half": 0.5, "std": 0.0}[body.scoring],
        passing_td_points=body.pass_td,
        te_reception_bonus=body.te_premium,
    )
    try:
        season, week = await _week(service)
        players, read_at, outlook, _, _ = await service.league_players(
            {"scoring_settings": league_table(scoring)},
            season,
            week,
            [{"players": [*body.give, *body.get, *body.team]}],
            lines=get_game_lines(request),
            owner=feature_on(request, STAND_IN),
        )
    except UnexpectedPayloadError as exc:
        raise HTTPException(502, "Unexpected data from Sleeper") from exc
    except PlatformUnavailableError as exc:
        raise HTTPException(503, "Sleeper is unavailable") from exc
    return Read(week, players, outlook, read_at), season


def _out(body: TradeCheckIn, read: Read, found: Checked, notes: list[str]) -> TradeCheckOut:
    def player(player_id: str) -> CheckedPlayer:
        known = read.players[player_id]
        return CheckedPlayer(
            player_id=player_id,
            name=known.name,
            position=None if known.position is None else known.position.value,
            team=known.team,
            injury=known.injury,
            worth=round(found.worth[player_id], 1),
        )

    return TradeCheckOut(
        week=found.week,
        weeks_counted=found.weeks_counted,
        change=round(found.change, 1),
        with_team=found.with_team,
        give=[player(p) for p in body.give],
        get=[player(p) for p in body.get],
        dropped=[read.players[p].name for p in found.dropped],
        projections_at=read.projections_at,
        notes=notes,
    )


@router.post(
    "/trade-check",
    response_model=TradeCheckOut,
    dependencies=[Depends(league_place)],
)
@counts_as(Feature.TRADES)
async def trade_check(request: Request, body: TradeCheckIn) -> TradeCheckOut:
    """Whether a trade gains you points, worked out without a league."""
    read, season = await _read(request, body)
    asked = Asked(
        body.teams,
        Spots(**body.spots.model_dump()),
        tuple(body.give),
        tuple(body.get),
        tuple(body.team),
    )
    try:
        found = await asyncio.wait_for(
            asyncio.to_thread(check_trade, asked, read), ANALYSIS_SECONDS
        )
    except TradeError as exc:
        raise HTTPException(422, str(exc)) from exc
    except TimeoutError as exc:
        raise HTTPException(503, "The check took too long") from exc
    notes = news_notes(get_waivers(request), int(season), read.week)
    return _out(body, read, found, _for_a_trade(notes))
