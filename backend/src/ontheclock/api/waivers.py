"""``GET /api/v1/sleeper/leagues/{league_id}/waivers``: this week's lineup and waiver
moves for one team of a live Sleeper league (docs/WAIVERS.md). Read-only: it never
submits a claim. Every answer says how old its projections are."""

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
from ontheclock.waivers.live import LiveAdvice, LivePlayer
from ontheclock.waivers.service import LeagueNotReadyError, WaiverService

router = APIRouter(
    prefix="/api/v1/sleeper",
    tags=["waivers"],
    dependencies=[Depends(require_token), Depends(limit_client)],
)


class WaiverPlayer(DomainModel):
    player_id: str
    name: str
    position: str | None
    team: str | None
    injury: str | None
    projected: float
    """Projected points this week, in the league's scoring."""
    per_game: float


class WaiverMove(DomainModel):
    add: WaiverPlayer
    drop: WaiverPlayer | None
    gain: float
    """Expected points added over the next four weeks (this week counting most)."""
    bid: int | None


class WaiverTrend(DomainModel):
    """A player being added fast across Sleeper who is free in this league."""

    player: WaiverPlayer
    adds: int
    """Adds across Sleeper leagues in the last day (data from Sleeper)."""
    gain: float
    """What adding him, dropping ``drop``, is worth to this roster (may be below 0)."""
    drop: WaiverPlayer | None
    worth_claim: bool
    """Whether the gain clears the helper's floor for a move (the page says so)."""


class WaiverAdvice(DomainModel):
    week: int
    starters: list[str]
    roster: list[WaiverPlayer]
    moves: list[WaiverMove]
    """In order: each move assumes the ones before it were made."""
    budget_left: int | None
    projections_at: datetime | None
    """When this week's projections (and the injury news in them) were read."""
    trending: list[WaiverTrend]
    """Most added first; empty when Sleeper's trending list couldn't be read."""
    trending_at: datetime | None

    @classmethod
    def of(cls, advice: LiveAdvice) -> WaiverAdvice:
        return cls(
            week=advice.week,
            starters=list(advice.starters),
            roster=[_player(p) for p in advice.roster],
            moves=[
                WaiverMove(
                    add=_player(m.add),
                    drop=None if m.drop is None else _player(m.drop),
                    gain=round(m.gain, 1),
                    bid=m.bid,
                )
                for m in advice.moves
            ],
            budget_left=advice.budget_left,
            projections_at=advice.projections_at,
            trending=[
                WaiverTrend(
                    player=_player(t.player),
                    adds=t.adds,
                    gain=round(t.gain, 1),
                    drop=None if t.drop is None else _player(t.drop),
                    worth_claim=t.worth_claim,
                )
                for t in advice.trending
            ],
            trending_at=advice.trending_at,
        )


def _player(p: LivePlayer) -> WaiverPlayer:
    return WaiverPlayer(
        player_id=p.player_id,
        name=p.name,
        position=None if p.position is None else p.position.value,
        team=p.team,
        injury=p.injury,
        projected=round(p.this_week, 1),
        per_game=round(p.per_game, 1),
    )


def get_waivers(request: Request) -> WaiverService:
    service: WaiverService | None = getattr(request.app.state, "waivers", None)
    if service is None:
        service = WaiverService(request.app.state.sleeper_client)
        request.app.state.waivers = service
    return service


@router.get("/leagues/{league_id}/waivers", response_model=WaiverAdvice)
async def league_waivers(
    league_id: Annotated[str, Path(pattern=r"^\d{1,25}$")],
    user: Annotated[str, Query(pattern=r"^[A-Za-z0-9_]{1,40}$", description="Sleeper username")],
    service: Annotated[WaiverService, Depends(get_waivers)],
) -> WaiverAdvice:
    try:
        return WaiverAdvice.of(await service.advice(league_id, user))
    except NotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except LeagueNotReadyError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except UnexpectedPayloadError as exc:
        raise HTTPException(status_code=502, detail="Unexpected data from Sleeper") from exc
    except PlatformUnavailableError as exc:
        raise HTTPException(status_code=503, detail="Sleeper is unavailable") from exc
