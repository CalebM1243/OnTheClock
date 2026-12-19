"""Head-to-head rivalries of a league (docs/RIVALRIES.md). Read-only.

* ``GET /api/v1/sleeper/leagues/{league_id}/rivalries``: regular-season records of every
  pair of teams over this season and the seasons before it, plus the closest games and
  biggest blowouts. Teams are this season's team numbers; no names or account ids.
"""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Path, Request

from ontheclock.adapters.errors import (
    NotFoundError,
    PlatformUnavailableError,
    UnexpectedPayloadError,
)
from ontheclock.api.security import limit_client, require_token
from ontheclock.domain.models import DomainModel
from ontheclock.rivalry.compute import Game, Pair
from ontheclock.rivalry.service import LeagueRivalries, RivalriesNotReadyError, RivalryService

router = APIRouter(
    prefix="/api/v1",
    tags=["rivalries"],
    dependencies=[Depends(require_token), Depends(limit_client)],
)


class PairOut(DomainModel):
    team_a: int
    team_b: int
    """``team_a`` is the lower team number."""
    wins_a: int
    wins_b: int
    ties: int
    points_a: float
    points_b: float
    streak: int
    """Positive: ``team_a`` won that many in a row; negative: ``team_b`` did."""

    @classmethod
    def of(cls, pair: Pair) -> PairOut:
        return cls(
            team_a=pair.team_a, team_b=pair.team_b, wins_a=pair.wins_a, wins_b=pair.wins_b,
            ties=pair.ties, points_a=pair.points_a, points_b=pair.points_b, streak=pair.streak,
        )  # fmt: skip


class GameOut(DomainModel):
    season: int
    week: int
    team_a: int
    team_b: int
    points_a: float
    points_b: float
    margin: float

    @classmethod
    def of(cls, game: Game) -> GameOut:
        return cls(
            season=game.season, week=game.week, team_a=game.team_a, team_b=game.team_b,
            points_a=game.points_a, points_b=game.points_b, margin=round(game.margin, 2),
        )  # fmt: skip


class RivalriesOut(DomainModel):
    teams: list[int]
    """This season's team numbers."""
    pairs: list[PairOut]
    closest: list[GameOut]
    blowouts: list[GameOut]
    games: int
    seasons: int
    left_out: int
    """Games not counted because a team's manager is not in the league now."""

    @classmethod
    def of(cls, value: LeagueRivalries) -> RivalriesOut:
        r = value.rivalries
        return cls(
            teams=list(value.teams),
            pairs=[PairOut.of(p) for p in r.pairs],
            closest=[GameOut.of(g) for g in r.closest],
            blowouts=[GameOut.of(g) for g in r.blowouts],
            games=r.games,
            seasons=r.seasons,
            left_out=value.left_out,
        )


def get_service(request: Request) -> RivalryService:
    service: RivalryService | None = getattr(request.app.state, "rivalries", None)
    if service is None:
        service = RivalryService(request.app.state.sleeper_client)
        request.app.state.rivalries = service
    return service


@router.get("/sleeper/leagues/{league_id}/rivalries", response_model=RivalriesOut)
async def sleeper_rivalries(
    league_id: Annotated[str, Path(pattern=r"^\d{1,25}$")],
    service: Annotated[RivalryService, Depends(get_service)],
) -> RivalriesOut:
    try:
        return RivalriesOut.of(await service.report(league_id))
    except NotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except RivalriesNotReadyError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except UnexpectedPayloadError as exc:
        raise HTTPException(status_code=502, detail="Unexpected data from Sleeper") from exc
    except PlatformUnavailableError as exc:
        raise HTTPException(status_code=503, detail="Sleeper is unavailable") from exc
