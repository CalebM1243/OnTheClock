"""Playoff and title odds week by week (docs/PLAYOFF_ODDS.md). Read-only.

``GET /api/v1/sleeper/leagues/{league_id}/playoff-odds``: a Sleeper league, read by the
server. The odds after each played week use only what was known after that week.
"""

from __future__ import annotations

from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Path, Query, Request

from ontheclock.adapters.errors import (
    NotFoundError,
    PlatformUnavailableError,
    UnexpectedPayloadError,
)
from ontheclock.api.security import limit_client, require_token
from ontheclock.domain.models import DomainModel
from ontheclock.playoffodds.service import OddsNotReadyError, OddsReport, OddsService

router = APIRouter(
    prefix="/api/v1",
    tags=["playoff-odds"],
    dependencies=[Depends(require_token), Depends(limit_client)],
)


class OddsTeamOut(DomainModel):
    team: int
    playoffs: list[float]
    """Chance of making the playoffs after each week in ``weeks``."""
    title: list[float]
    """Chance of winning the title after each week in ``weeks``."""


class OddsSwingOut(DomainModel):
    team: int
    week: int
    change: float
    """Playoff odds after ``week`` minus after the week before (a fraction)."""


class PlayoffOdds(DomainModel):
    weeks: list[int]
    teams: list[OddsTeamOut]
    playoff_teams: int
    regular_weeks: int
    in_season: bool
    swings: list[OddsSwingOut]
    mine: int | None
    """The named user's team, when found in the league."""
    read_at: datetime

    @classmethod
    def of(cls, report: OddsReport, mine: int | None) -> PlayoffOdds:
        return cls(
            weeks=list(report.weeks),
            teams=[
                OddsTeamOut(team=t.team, playoffs=list(t.playoffs), title=list(t.title))
                for t in report.teams
            ],
            playoff_teams=report.playoff_teams,
            regular_weeks=report.regular_weeks,
            in_season=report.in_season,
            swings=[OddsSwingOut(team=t, week=w, change=c) for t, w, c in report.swings],
            mine=mine,
            read_at=report.read_at,
        )


def get_service(request: Request) -> OddsService:
    service: OddsService | None = getattr(request.app.state, "playoff_odds", None)
    if service is None:
        service = OddsService(request.app.state.sleeper_client)
        request.app.state.playoff_odds = service
    return service


@router.get("/sleeper/leagues/{league_id}/playoff-odds", response_model=PlayoffOdds)
async def sleeper_playoff_odds(
    league_id: Annotated[str, Path(pattern=r"^\d{1,25}$")],
    service: Annotated[OddsService, Depends(get_service)],
    user: Annotated[
        str | None,
        Query(pattern=r"^[A-Za-z0-9_]{1,40}$", description="Sleeper username, to find your team"),
    ] = None,
) -> PlayoffOdds:
    try:
        report, mine = await service.report(league_id, user)
        return PlayoffOdds.of(report, mine)
    except NotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except OddsNotReadyError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except UnexpectedPayloadError as exc:
        raise HTTPException(status_code=502, detail="Unexpected data from Sleeper") from exc
    except PlatformUnavailableError as exc:
        raise HTTPException(status_code=503, detail="Sleeper is unavailable") from exc
