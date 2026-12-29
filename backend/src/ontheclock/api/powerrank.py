"""Weekly power rankings (docs/POWER_RANKINGS.md). Read-only.

* ``GET /api/v1/sleeper/leagues/{league_id}/power``: a Sleeper league, read by the server.
* ``GET /api/v1/espn/leagues/{league_id}/power``: an ESPN league from the history the
  extension last sent (the same upload as the trades card).
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, Depends, FastAPI, HTTPException, Path, Request
from pydantic import Field

from ontheclock.adapters.errors import (
    NotFoundError,
    PlatformUnavailableError,
    UnexpectedPayloadError,
)
from ontheclock.api.league_names import own_team
from ontheclock.api.look_back import history_is_current
from ontheclock.api.my_team import MyUser, sleeper_my_team
from ontheclock.api.security import limit_client, require_token
from ontheclock.api.waivers import OMITTED, _caller_key, league_place
from ontheclock.domain.models import DomainModel
from ontheclock.league_copies import Kind, restored
from ontheclock.powerrank.blurb import blurb
from ontheclock.powerrank.rank import Ranking, rank_through
from ontheclock.powerrank.service import LeagueWeeks, PowerNotReadyError, PowerService
from ontheclock.powerrank.store import PowerStore
from ontheclock.usage.features import Feature, counts_as

router = APIRouter(
    prefix="/api/v1",
    tags=["power rankings"],
    dependencies=[Depends(require_token), Depends(limit_client)],
)


class PowerTeamOut(DomainModel):
    team: int
    name: str
    """The team's name where the platform gave one, else "Team N"."""
    rank: int
    previous_rank: int | None
    movement: int
    """Places gained since last week (negative: dropped)."""
    rating: float
    all_play_wins: float
    all_play_games: int
    average_points: float
    recent_points: float
    streak: int
    history: list[int]
    """Rank after each week played, oldest first."""
    blurb: str


class PowerRankings(DomainModel):
    week: int
    league_average_points: float
    league_recent_points: float
    teams: list[PowerTeamOut]
    my_team: int | None = Field(
        default=None, exclude_if=lambda v: v is None, json_schema_extra=OMITTED
    )
    """The person's own team, when it is known."""
    read_at: datetime | None = None
    includes_playoffs: bool = False
    """The ranking counts playoff weeks (the league's regular season is shorter than
    ``week``); the Luck tab stops at the regular season."""

    @classmethod
    def of(
        cls,
        ranking: Ranking,
        names: dict[int, str],
        read_at: datetime | None,
        regular_weeks: int | None = None,
    ) -> PowerRankings:
        return cls(
            week=ranking.week,
            league_average_points=round(ranking.league_average_points, 1),
            league_recent_points=round(ranking.league_recent_points, 1),
            teams=[
                PowerTeamOut(
                    team=t.team,
                    name=names.get(t.team) or f"Team {t.team}",
                    rank=t.rank,
                    previous_rank=t.previous_rank,
                    movement=t.movement,
                    rating=round(t.rating, 3),
                    all_play_wins=round(t.all_play_wins, 1),
                    all_play_games=t.all_play_games,
                    average_points=round(t.average_points, 1),
                    recent_points=round(t.recent_points, 1),
                    streak=t.streak,
                    history=list(t.history),
                    blurb=blurb(t, ranking),
                )
                for t in ranking.teams
            ],
            read_at=read_at,
            includes_playoffs=regular_weeks is not None and ranking.week > regular_weeks,
        )


def ranked(league: LeagueWeeks, read_at: datetime) -> PowerRankings:
    ranking = rank_through(league.weekly, max(league.weekly, default=0))
    if ranking is None:
        raise HTTPException(status_code=409, detail="no week has been played yet")
    return PowerRankings.of(ranking, dict(league.names), read_at, league.regular_weeks)


def get_service(request: Request) -> PowerService:
    service: PowerService | None = getattr(request.app.state, "power_service", None)
    if service is None:
        service = PowerService(request.app.state.sleeper_client)
        request.app.state.power_service = service
    return service


def get_store_of(app: FastAPI) -> PowerStore:
    store: PowerStore | None = getattr(app.state, "power_store", None)
    if store is None:
        store = PowerStore()
        app.state.power_store = store
    return store


def get_store(request: Request) -> PowerStore:
    return get_store_of(request.app)


@router.get(
    "/sleeper/leagues/{league_id}/power",
    response_model=PowerRankings,
    dependencies=[Depends(league_place)],
)
@counts_as(Feature.POWER_RANKINGS)
async def sleeper_power(
    league_id: Annotated[str, Path(pattern=r"^\d{1,25}$")],
    service: Annotated[PowerService, Depends(get_service)],
    request: Request,
    user: MyUser = None,
) -> PowerRankings:
    try:
        out = ranked(await service.league(league_id), datetime.now(UTC))
        mine = await sleeper_my_team(request.app.state.sleeper_client, league_id, user)
        return out.model_copy(update={"my_team": mine})
    except NotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except PowerNotReadyError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except UnexpectedPayloadError as exc:
        raise HTTPException(status_code=502, detail="Unexpected data from Sleeper") from exc
    except PlatformUnavailableError as exc:
        raise HTTPException(status_code=503, detail="Sleeper is unavailable") from exc


@router.get(
    "/espn/leagues/{league_id}/power",
    response_model=PowerRankings,
    dependencies=[restored(Kind.HISTORY, Kind.WAIVERS)],
)
@counts_as(Feature.POWER_RANKINGS)
def espn_power(
    request: Request,
    league_id: Annotated[str, Path(pattern=r"^\d{1,12}$")],
    store: Annotated[PowerStore, Depends(get_store)],
) -> PowerRankings:
    kept = store.get(_caller_key(request), league_id)
    if not history_is_current(request, league_id, None if kept is None else kept.season):
        kept = None
    if kept is None:
        raise HTTPException(
            status_code=404,
            detail="No ESPN read of this league yet: open it on ESPN with the extension.",
        )
    out = ranked(kept.league, kept.read_at)
    mine = own_team(request.app, _caller_key(request), league_id)
    return out.model_copy(update={"my_team": mine})
