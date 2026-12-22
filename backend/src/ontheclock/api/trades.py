"""Trade analyzer (docs/TRADES.md). Read-only: it never proposes or sends a trade.

* ``GET /api/v1/{sleeper|espn}/leagues/{league_id}/trade-league``: every team's roster,
  with each player's expected points over the weeks left, for the page's pickers.
  Sleeper is read by the server (``?user=`` marks the person's own team); ESPN is the
  league the extension last sent (the same snapshot as the waiver helper's, kept in
  memory).
* ``POST /api/v1/{sleeper|espn}/leagues/{league_id}/trade-analysis``: for a swap of
  players between two teams, each side's value over the rest of the regular season:
  the change in its best-lineup points plus a quarter of the players' expected points
  added up (the blend measured best on real trades, docs/TRADES.md), with both parts.
"""

from __future__ import annotations

import asyncio
from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, FastAPI, HTTPException, Path, Query, Request
from pydantic import Field

from ontheclock.adapters.errors import (
    NotFoundError,
    PlatformUnavailableError,
    UnexpectedPayloadError,
)
from ontheclock.api.security import limit_client, require_token
from ontheclock.api.waivers import _caller_key, current_league, get_waivers
from ontheclock.domain.models import DomainModel
from ontheclock.league_copies import Kind, restored
from ontheclock.trades.analysis import (
    MAX_TRADE_PLAYERS,
    SUM_WEIGHT,
    SideResult,
    TradeError,
    TradeResult,
    analyze_trade,
)
from ontheclock.trades.league import TradeLeague
from ontheclock.trades.points import PlayerPoints
from ontheclock.trades.sleeper import TradeService
from ontheclock.trades.store import get_trade_store_of
from ontheclock.waivers.live import LivePlayer
from ontheclock.waivers.service import LeagueNotReadyError, WaiverService

router = APIRouter(
    prefix="/api/v1",
    tags=["trades"],
    dependencies=[Depends(require_token), Depends(limit_client)],
)
ANALYSIS_SECONDS = 30.0
"""The longest an analysis may take before the client is told to try again."""
MAX_AT_ONCE = 2
"""Analyses worked out at the same moment."""


class TradePlayerOut(DomainModel):
    player_id: str
    name: str
    position: str | None
    team: str | None
    injury: str | None
    ros_points: float
    """Expected points over the weeks counted, if he started every week."""


class TradeTeamOut(DomainModel):
    team_id: str
    label: str
    mine: bool
    record: str
    players: list[TradePlayerOut]
    """Best expected points first; injured-reserve players last."""
    reserve: list[str]
    """Ids of the players in an injured-reserve or taxi slot."""


class TradeLeagueOut(DomainModel):
    week: int
    weeks_counted: int
    teams: list[TradeTeamOut]
    projections_at: datetime | None
    max_players: int = MAX_TRADE_PLAYERS
    deadline_at: datetime | None = None
    """When trades close (ESPN); ``None``: no deadline or not known."""
    deadline_week: int | None = None
    """Trades close after this week's last game (Sleeper)."""


class TradeRequest(DomainModel):
    team_a: Annotated[str, Field(pattern=r"^\d{1,4}$")]
    team_b: Annotated[str, Field(pattern=r"^\d{1,4}$")]
    a_gives: Annotated[list[Annotated[str, Field(max_length=40)]], Field(max_length=20)]
    b_gives: Annotated[list[Annotated[str, Field(max_length=40)]], Field(max_length=20)]


class TradeSideOut(DomainModel):
    team_id: str
    label: str
    gives: list[TradePlayerOut]
    gets: list[TradePlayerOut]
    dropped: list[TradePlayerOut]
    """Players this side must drop to fit its roster after the trade."""
    points_given: float
    points_got: float
    points_delta: float
    """The players' expected points added up: gets minus gives."""
    lineup_before: float
    lineup_after: float
    lineup_delta: float
    """Change in best-lineup points over the weeks counted."""
    value: float
    """The side's number: ``lineupDelta`` + ``sumWeight`` x ``pointsDelta``."""


class ConfidenceOut(DomainModel):
    """How often real trades like this one (gap, weeks left, players moved) went the way
    the number says."""

    favoured: str
    """Team id of the side ahead on ``value`` (the first side on an exact tie)."""
    gap: float
    rate: float
    """Share of real trades with a gap like this one, for the weeks left and the players
    in the trade, that went the favoured side's way."""


class TradeAnalysisOut(DomainModel):
    week: int
    weeks_counted: int
    sides: list[TradeSideOut]
    projections_at: datetime | None
    confidence: ConfidenceOut
    sum_weight: float = SUM_WEIGHT


def _player(points: PlayerPoints, player_id: str) -> TradePlayerOut:
    known: LivePlayer | None = points.league.players.get(player_id)
    return TradePlayerOut(
        player_id=player_id,
        name=player_id if known is None else known.name,
        position=None if known is None or known.position is None else known.position.value,
        team=None if known is None else known.team,
        injury=None if known is None else known.injury,
        ros_points=round(points.of(player_id), 1),
    )


def league_out(league: TradeLeague) -> TradeLeagueOut:
    points = PlayerPoints(league)
    teams = []
    for team in league.teams:
        away = set(team.reserve)
        ordered = sorted(team.players, key=lambda p: (p in away, -points.of(p), p))
        teams.append(
            TradeTeamOut(
                team_id=team.team_id,
                label=team.label,
                mine=team.mine,
                record=team.record,
                players=[_player(points, p) for p in ordered],
                reserve=sorted(away),
            )
        )
    return TradeLeagueOut(
        week=league.week,
        weeks_counted=points.window(),
        teams=teams,
        projections_at=league.projections_at,
        deadline_at=league.deadline_at,
        deadline_week=league.deadline_week,
    )


def analysis_out(league: TradeLeague, result: TradeResult) -> TradeAnalysisOut:
    points = PlayerPoints(league)

    def side(s: SideResult) -> TradeSideOut:
        return TradeSideOut(
            team_id=s.team_id,
            label=s.label,
            gives=[_player(points, p) for p in s.gives],
            gets=[_player(points, p) for p in s.gets],
            dropped=[_player(points, p) for p in s.dropped],
            points_given=round(s.points_given, 1),
            points_got=round(s.points_got, 1),
            points_delta=round(s.points_delta, 1),
            lineup_before=round(s.lineup_before, 1),
            lineup_after=round(s.lineup_after, 1),
            lineup_delta=round(s.lineup_delta, 1),
            value=round(s.value, 1),
        )

    return TradeAnalysisOut(
        week=result.week,
        weeks_counted=result.weeks_counted,
        sides=[side(s) for s in result.sides],
        confidence=ConfidenceOut(
            favoured=result.favoured.team_id,
            gap=round(result.gap, 1),
            rate=result.confidence,
        ),
        projections_at=league.projections_at,
    )


def _slot(app: FastAPI) -> asyncio.Semaphore:
    slot: asyncio.Semaphore | None = getattr(app.state, "trade_slot", None)
    if slot is None:
        slot = asyncio.Semaphore(MAX_AT_ONCE)
        app.state.trade_slot = slot
    return slot


async def _analyze(app: FastAPI, league: TradeLeague, body: TradeRequest) -> TradeAnalysisOut:
    async with _slot(app):
        try:
            result = await asyncio.wait_for(
                asyncio.to_thread(
                    analyze_trade, league, body.team_a, body.team_b, body.a_gives, body.b_gives
                ),
                ANALYSIS_SECONDS,
            )
        except TradeError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        except TimeoutError as exc:
            raise HTTPException(status_code=503, detail="The analysis took too long") from exc
    return analysis_out(league, result)


# -------------------------------------------------------------------------- Sleeper

SleeperId = Annotated[str, Path(pattern=r"^\d{1,25}$")]
SleeperUser = Annotated[str, Query(pattern=r"^[A-Za-z0-9_]{1,40}$")]


def get_trades(request: Request) -> TradeService:
    service: TradeService | None = getattr(request.app.state, "trades", None)
    if service is None:
        waivers: WaiverService = get_waivers(request)
        service = TradeService(waivers)
        request.app.state.trades = service
    return service


async def _sleeper_league(service: TradeService, league_id: str, user: str | None) -> TradeLeague:
    try:
        return await service.league(league_id, user)
    except NotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except LeagueNotReadyError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except UnexpectedPayloadError as exc:
        raise HTTPException(status_code=502, detail="Unexpected data from Sleeper") from exc
    except PlatformUnavailableError as exc:
        raise HTTPException(status_code=503, detail="Sleeper is unavailable") from exc


@router.get("/sleeper/leagues/{league_id}/trade-league", response_model=TradeLeagueOut)
async def sleeper_trade_league(
    league_id: SleeperId,
    service: Annotated[TradeService, Depends(get_trades)],
    user: SleeperUser | None = None,
) -> TradeLeagueOut:
    league = await _sleeper_league(service, league_id, user)
    return await asyncio.to_thread(league_out, league)


@router.post("/sleeper/leagues/{league_id}/trade-analysis", response_model=TradeAnalysisOut)
async def sleeper_trade_analysis(
    request: Request,
    league_id: SleeperId,
    body: TradeRequest,
    service: Annotated[TradeService, Depends(get_trades)],
) -> TradeAnalysisOut:
    league = await _sleeper_league(service, league_id, None)
    return await _analyze(request.app, league, body)


# ----------------------------------------------------------------------------- ESPN

EspnId = Annotated[str, Path(pattern=r"^\d{1,12}$")]
NO_ESPN_READ = "No ESPN read of this league yet: open the league on ESPN with the extension."


async def _kept(request: Request, league_id: str) -> TradeLeague:
    # Today's injury news. A league read in an earlier week is still shown: rosters and
    # values over the weeks left are not last week's moves.
    await current_league(request, league_id, this_week_only=False)
    league = get_trade_store_of(request.app).get(_caller_key(request), league_id)
    if league is None:
        raise HTTPException(status_code=404, detail=NO_ESPN_READ)
    return league


@router.get(
    "/espn/leagues/{league_id}/trade-league",
    response_model=TradeLeagueOut,
    dependencies=[restored(Kind.WAIVERS)],
)
async def espn_trade_league(request: Request, league_id: EspnId) -> TradeLeagueOut:
    return await asyncio.to_thread(league_out, await _kept(request, league_id))


@router.post(
    "/espn/leagues/{league_id}/trade-analysis",
    response_model=TradeAnalysisOut,
    dependencies=[restored(Kind.WAIVERS)],
)
async def espn_trade_analysis(
    request: Request, league_id: EspnId, body: TradeRequest
) -> TradeAnalysisOut:
    return await _analyze(request.app, await _kept(request, league_id), body)
