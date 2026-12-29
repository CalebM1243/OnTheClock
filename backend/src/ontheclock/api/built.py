"""How teams were built (issue #2206): each team's starting points by draft, pickup and
trade. Read-only, from the same season as the report card (:mod:`ontheclock.transactions`).

``GET /api/v1/{sleeper|espn}/leagues/{league_id}/built``. Teams are this season's team
numbers; the only team names are the ones their managers gave them.
"""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Path, Request
from pydantic import Field

from ontheclock.adapters.errors import (
    NotFoundError,
    PlatformUnavailableError,
    UnexpectedPayloadError,
)
from ontheclock.api import playoff_odds
from ontheclock.api.league_names import own_team
from ontheclock.api.look_back import history_is_current
from ontheclock.api.my_team import MyUser
from ontheclock.api.security import limit_client, require_token
from ontheclock.api.transactions import (
    EspnLeagueId,
    get_card_store,
    get_service,
    sleeper_team,
)
from ontheclock.api.waivers import _caller_key, league_place
from ontheclock.domain.models import DomainModel
from ontheclock.league_copies import Kind, restored
from ontheclock.playoffodds.service import OddsService
from ontheclock.transactions.built import BuiltCard, View
from ontheclock.transactions.service import TransactionService, TransactionsNotReadyError
from ontheclock.transactions.store import CardStore
from ontheclock.usage.features import Feature, counts_as

router = APIRouter(
    prefix="/api/v1",
    tags=["built"],
    dependencies=[Depends(require_token), Depends(limit_client)],
)


class BuiltPlayerOut(DomainModel):
    player_id: str
    name: str
    position: str | None
    team: str | None
    points: float


class BuiltWeekOut(DomainModel):
    week: int
    points: dict[str, float]


class BuiltViewOut(DomainModel):
    points: dict[str, float]
    """Starting points by source: "drafted", "kept", "added", "traded", "before" (dynasty:
    on the team before this season) and "other". Sources that gave nothing are left out."""
    best: dict[str, list[BuiltPlayerOut]]
    by_week: list[BuiltWeekOut]

    @classmethod
    def of(cls, view: View) -> BuiltViewOut:
        return cls(
            points=dict(view.points),
            best={
                source: [BuiltPlayerOut.model_validate(p, from_attributes=True) for p in players]
                for source, players in view.best.items()
            },
            by_week=[BuiltWeekOut(week=w, points=dict(p)) for w, p in view.by_week],
        )


class TeamBuiltOut(DomainModel):
    team: int
    all: BuiltViewOut
    skill: BuiltViewOut
    """Without kickers and defenses."""


class BuiltOut(DomainModel):
    teams: list[TeamBuiltOut]
    weeks: list[int]
    """The regular-season weeks counted."""
    missing_weeks: list[int] = Field(default_factory=list)
    my_team: int | None = None
    team_names: dict[str, str] = Field(default_factory=dict)

    @classmethod
    def of(cls, built: BuiltCard | None, names: dict[str, str], mine: int | None) -> BuiltOut:
        if built is None:
            raise HTTPException(status_code=409, detail="no week has been played yet")
        return cls(
            teams=[
                TeamBuiltOut(
                    team=t.team, all=BuiltViewOut.of(t.all), skill=BuiltViewOut.of(t.skill)
                )
                for t in built.teams
            ],
            weeks=list(built.weeks),
            missing_weeks=list(built.missing_weeks),
            my_team=mine if any(t.team == mine for t in built.teams) else None,
            team_names=names,
        )


@router.get(
    "/sleeper/leagues/{league_id}/built",
    response_model=BuiltOut,
    dependencies=[Depends(league_place)],
)
@counts_as(Feature.REPORT_CARDS)
async def sleeper_built(
    league_id: Annotated[str, Path(pattern=r"^\d{1,25}$")],
    service: Annotated[TransactionService, Depends(get_service)],
    odds: Annotated[OddsService, Depends(playoff_odds.get_service)],
    user: MyUser = None,
) -> BuiltOut:
    try:
        card = await service.report(league_id)
    except NotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except TransactionsNotReadyError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except UnexpectedPayloadError as exc:
        raise HTTPException(status_code=502, detail="Unexpected data from Sleeper") from exc
    except PlatformUnavailableError as exc:
        raise HTTPException(status_code=503, detail="Sleeper is unavailable") from exc
    names = {str(t): n for t, n in card.team_names.items()}
    return BuiltOut.of(card.built, names, await sleeper_team(odds, card, user))


@router.get(
    "/espn/leagues/{league_id}/built",
    response_model=BuiltOut,
    dependencies=[restored(Kind.HISTORY, Kind.WAIVERS)],
)
@counts_as(Feature.REPORT_CARDS)
def espn_built(
    request: Request,
    league_id: EspnLeagueId,
    store: Annotated[CardStore, Depends(get_card_store)],
) -> BuiltOut:
    kept = store.get(_caller_key(request), league_id)
    # Asked first: in week 1 it answers that the page starts later, kept read or none.
    if not history_is_current(request, league_id, None if kept is None else kept.season):
        kept = None
    if kept is None:
        raise HTTPException(
            status_code=404,
            detail="No ESPN read of this league's moves yet: open it on ESPN with the extension.",
        )
    names = {str(t): n for t, n in kept.card.team_names.items()}
    return BuiltOut.of(
        kept.card.built, names, own_team(request.app, _caller_key(request), league_id)
    )
