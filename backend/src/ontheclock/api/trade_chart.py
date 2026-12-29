"""``GET /api/v1/trade-chart`` (issue #2237): one number for every player, in the asker's
scoring and size of league (:mod:`ontheclock.trades.chart`). With a Sleeper league and
username, the asker's own players are marked."""

from __future__ import annotations

import asyncio
import logging
from datetime import datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, FastAPI, HTTPException, Query, Request

from ontheclock.adapters.errors import PlatformUnavailableError, UnexpectedPayloadError
from ontheclock.adapters.sleeper.projections import league_table
from ontheclock.adapters.sleeper.seasons import obj
from ontheclock.api.my_team import MyUser, sleeper_my_team
from ontheclock.api.security import limit_client, require_token
from ontheclock.api.trades import ANALYSIS_SECONDS
from ontheclock.api.waivers import get_game_lines, get_waivers_of
from ontheclock.domain.models import DomainModel, ScoringSettings
from ontheclock.features import STAND_IN, feature_on
from ontheclock.trades.chart import LAST_WEEK, LATE_WEEK, SHAPES, ChartCopies, chart
from ontheclock.trades.no_league import Read
from ontheclock.usage.features import Feature, counts_as
from ontheclock.waivers.matchup import GameLines
from ontheclock.waivers.service import WaiverService

log = logging.getLogger(__name__)

router = APIRouter(
    prefix="/api/v1",
    tags=["trade-chart"],
    dependencies=[Depends(require_token), Depends(limit_client)],
)
CLOSED = "The trade chart opens with week 1 of the season."
ENDED = "The trade chart has ended for this season. It opens again with week 1 of the next."
Scoring = Literal["ppr", "half", "std"]
RECEPTION = {"ppr": 1.0, "half": 0.5, "std": 0.0}
LeagueId = Annotated[str | None, Query(alias="leagueId", pattern=r"^\d{1,25}$")]


class ChartPlayer(DomainModel):
    player_id: str
    name: str
    position: str
    team: str | None
    injury: str | None
    value: int
    """100 is the best player, 0 no better than a free pickup."""
    change: int | None
    """Since last week's copy; ``None`` without one, or if he wasn't on it."""
    mine: bool


class TradeChartOut(DomainModel):
    week: int
    weeks_counted: int
    late: bool
    """Most leagues' trade deadline is past."""
    projections_at: datetime | None
    players: list[ChartPlayer]


async def _week(service: WaiverService) -> tuple[str, int]:
    state = obj(await service.client.get_raw_nfl_state())
    season, week = str(state.get("season") or ""), state.get("week")
    kind = state.get("season_type")
    if kind == "post" or (kind == "regular" and isinstance(week, int) and week > LAST_WEEK):
        raise HTTPException(409, ENDED)
    if kind != "regular" or not isinstance(week, int) or week < 1:
        raise HTTPException(409, CLOSED)
    return season, week


async def _read(
    service: WaiverService, scoring: str, lines: GameLines, *, owner: bool
) -> tuple[Read, str]:
    settings = ScoringSettings(points_per_reception=RECEPTION[scoring], passing_td_points=4)
    season, week = await _week(service)
    players, read_at, outlook, _, _ = await service.league_players(
        {"scoring_settings": league_table(settings)}, season, week, [], lines=lines, owner=owner
    )
    return Read(week, players, outlook, read_at), season


def copies_of(app: FastAPI) -> ChartCopies:
    copies: ChartCopies | None = getattr(app.state, "trade_chart_copies", None)
    if copies is None:
        copies = app.state.trade_chart_copies = ChartCopies()
    return copies


async def keep_week(app: FastAPI, lines: GameLines) -> None:
    """This week's numbers for the usual shapes of league, if not yet kept: what next
    week's changes are measured from. Run daily; does nothing out of season."""
    service = get_waivers_of(app)
    copies = copies_of(app)
    try:
        for scoring in ("ppr", "half", "std"):
            season, week = await _week(service)
            missing = [
                teams
                for kind, teams in SHAPES
                if kind == scoring and copies.get(season, week, f"{kind}-{teams}") is None
            ]
            if not missing:
                continue
            read, season = await _read(service, scoring, lines, owner=False)
            for teams in missing:
                made = await asyncio.to_thread(chart, teams, read)
                copies.keep(season, read.week, f"{scoring}-{teams}", made.values)
    except HTTPException:
        return  # out of season
    except (PlatformUnavailableError, UnexpectedPayloadError) as exc:
        log.info("the trade chart's copy could not be made (%s)", type(exc).__name__)


async def _mine(service: WaiverService, league_id: str | None, user: str | None) -> set[str]:
    """The ids on the asker's Sleeper roster; empty when it can't be told."""
    if not league_id:
        return set()
    team = await sleeper_my_team(service.client, league_id, user)
    if team is None:
        return set()
    try:
        rosters = await service.client.get_raw(f"/league/{league_id}/rosters")
    except (PlatformUnavailableError, UnexpectedPayloadError):
        return set()
    return {
        str(player)
        for roster in (rosters if isinstance(rosters, list) else [])
        if isinstance(roster, dict) and roster.get("roster_id") == team
        for player in roster.get("players") or []
    }


@router.get("/trade-chart", response_model=TradeChartOut)
@counts_as(Feature.TRADES)
async def trade_chart(
    request: Request,
    scoring: Scoring = "ppr",
    teams: Annotated[int, Query(ge=4, le=20)] = 12,
    league_id: LeagueId = None,
    user: MyUser = None,
) -> TradeChartOut:
    """The 150 best players with a value each, for the weeks left."""
    service = get_waivers_of(request.app)
    try:
        read, season = await _read(
            service, scoring, get_game_lines(request), owner=feature_on(request, STAND_IN)
        )
        made = await asyncio.wait_for(asyncio.to_thread(chart, teams, read), ANALYSIS_SECONDS)
    except UnexpectedPayloadError as exc:
        raise HTTPException(502, "Unexpected data from Sleeper") from exc
    except PlatformUnavailableError as exc:
        raise HTTPException(503, "Sleeper is unavailable") from exc
    except TimeoutError as exc:
        raise HTTPException(503, "The chart took too long") from exc
    copies, shape = copies_of(request.app), f"{scoring}-{teams}"
    before = copies.get(season, read.week - 1, shape)
    if (scoring, teams) in SHAPES:
        copies.keep(season, read.week, shape, made.values)
    mine = await _mine(service, league_id, user)
    players = []
    for player_id, value in made.values.items():
        known = read.players[player_id]
        players.append(
            ChartPlayer(
                player_id=player_id,
                name=known.name,
                position=known.position.value if known.position else "",
                team=known.team,
                injury=known.injury,
                value=value,
                change=None
                if before is None or player_id not in before
                else value - before[player_id],
                mine=player_id in mine,
            )
        )
    return TradeChartOut(
        week=made.week,
        weeks_counted=made.weeks_counted,
        late=made.week >= LATE_WEEK,
        projections_at=read.projections_at,
        players=players,
    )
