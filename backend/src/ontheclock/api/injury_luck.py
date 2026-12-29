"""Injury luck (issue #2311, docs/LUCK.md). Read-only.

* ``GET /api/v1/sleeper/leagues/{league_id}/injury-luck``
* ``GET /api/v1/espn/leagues/{league_id}/injury-luck``: from the history the extension sent.

Both count from the report card the server already holds for the league.
"""

from __future__ import annotations

import asyncio
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, FastAPI, HTTPException, Path, Request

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
from ontheclock.luck.health import HealthStore
from ontheclock.luck.injuries import InjuryLuck, TeamInjuries, injury_luck
from ontheclock.playoffodds.service import OddsService
from ontheclock.transactions.report import Card
from ontheclock.transactions.service import TransactionService, TransactionsNotReadyError
from ontheclock.transactions.store import CardStore
from ontheclock.usage.features import LOOKUP_PAGE, not_counted

router = APIRouter(
    prefix="/api/v1",
    tags=["injury luck"],
    dependencies=[Depends(require_token), Depends(limit_client)],
)


class InjuredPlayerOut(DomainModel):
    player_id: str
    name: str
    position: str | None
    team: str | None
    """NFL team letters, for his picture."""
    weeks: list[int]
    points: float


class InjuryTeamOut(DomainModel):
    team: int
    name: str | None
    points: float
    place: int
    """1 lost the most; teams level share the place."""
    players: list[InjuredPlayerOut]
    too_few: list[InjuredPlayerOut]
    """Out hurt with fewer than three games played: in no sum."""
    by_week: dict[int, float]


class WorstWeekOut(DomainModel):
    team: int
    week: int
    points: float


class InjuryLuckOut(DomainModel):
    season: int | None
    teams: list[InjuryTeamOut]
    """Most points lost first."""
    weeks: list[int]
    missing_weeks: list[int]
    worst: WorstWeekOut | None
    """The unluckiest week of one team in the league."""
    matched: int
    unmatched: int
    mine: int | None


def get_health_store(app: FastAPI) -> HealthStore:
    store: HealthStore | None = getattr(app.state, "injury_health", None)
    if store is None:
        store = HealthStore()
        app.state.injury_health = store
    return store


def _team(found: TeamInjuries, place: int, card: Card, clubs: dict[str, str]) -> InjuryTeamOut:
    out = [
        [
            InjuredPlayerOut(
                player_id=p.player,
                name=p.name,
                position=p.position,
                team=clubs.get(p.player),
                weeks=list(p.weeks),
                points=round(p.points, 1),
            )
            for p in players
        ]
        for players in (found.players, found.too_few)
    ]
    return InjuryTeamOut(
        team=found.team,
        name=card.team_names.get(found.team),
        points=round(found.points, 1),
        place=place,
        players=out[0],
        too_few=out[1],
        by_week={w: round(v, 1) for w, v in found.by_week.items()},
    )


def _answer(card: Card, luck: InjuryLuck, clubs: dict[str, str], mine: int | None) -> InjuryLuckOut:
    totals = [round(t.points, 1) for t in luck.teams]
    teams = [
        _team(t, totals.index(total) + 1, card, clubs)
        for t, total in zip(luck.teams, totals, strict=True)
    ]
    weeks = [(v, -w, -t.team) for t in teams for w, v in t.by_week.items() if v > 0]
    top = max(weeks, default=None)
    return InjuryLuckOut(
        season=card.season,
        teams=teams,
        weeks=list(luck.weeks),
        missing_weeks=list(luck.missing_weeks),
        worst=None if top is None else WorstWeekOut(team=-top[2], week=-top[1], points=top[0]),
        matched=luck.matched,
        unmatched=luck.unmatched,
        mine=mine if any(t.team == mine for t in teams) else None,
    )


async def _of(
    request: Request, card: Card, platform: Literal["sleeper", "espn"], mine: int | None
) -> InjuryLuckOut:
    base = card.injuries
    if base is None or card.season is None or not base.weeks:
        raise HTTPException(status_code=409, detail="no regular-season week has been played yet")
    files = await asyncio.to_thread(get_health_store(request.app).get, card.season)
    if files is None:
        raise HTTPException(
            status_code=503,
            detail="The injury files can't be read right now. Try again in an hour.",
        )
    health = files.sleeper if platform == "sleeper" else files.espn
    luck = await asyncio.to_thread(injury_luck, base, health)
    return _answer(card, luck, dict(health.clubs), mine)


@router.get(
    "/sleeper/leagues/{league_id}/injury-luck",
    response_model=InjuryLuckOut,
    dependencies=[Depends(league_place)],
)
@not_counted(LOOKUP_PAGE)
async def sleeper_injury_luck(
    request: Request,
    league_id: Annotated[str, Path(pattern=r"^\d{1,25}$")],
    service: Annotated[TransactionService, Depends(get_service)],
    odds: Annotated[OddsService, Depends(playoff_odds.get_service)],
    user: MyUser = None,
) -> InjuryLuckOut:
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
    return await _of(request, card, "sleeper", await sleeper_team(odds, card, user))


@router.get(
    "/espn/leagues/{league_id}/injury-luck",
    response_model=InjuryLuckOut,
    dependencies=[restored(Kind.HISTORY, Kind.WAIVERS)],
)
@not_counted(LOOKUP_PAGE)
async def espn_injury_luck(
    request: Request,
    league_id: EspnLeagueId,
    store: Annotated[CardStore, Depends(get_card_store)],
) -> InjuryLuckOut:
    kept = store.get(_caller_key(request), league_id)
    if not history_is_current(request, league_id, None if kept is None else kept.season):
        kept = None
    if kept is None:
        raise HTTPException(
            status_code=404,
            detail="No ESPN read of this league's moves yet: open it on ESPN with the extension.",
        )
    mine = own_team(request.app, _caller_key(request), league_id)
    return await _of(request, kept.card, "espn", mine)
