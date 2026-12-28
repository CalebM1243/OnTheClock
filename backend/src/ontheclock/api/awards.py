"""The season's awards shelf (docs/STORY.md), from the week recaps. Read-only.

``GET /api/v1/{sleeper|espn}/leagues/{league_id}/awards``
"""

from __future__ import annotations

import dataclasses
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Path, Query, Request

from ontheclock.api import playoff_odds, transactions
from ontheclock.api.security import limit_client, require_token
from ontheclock.api.story import TWO_WEEK_RECAP, espn_card, sleeper_words
from ontheclock.api.transactions import sleeper_team
from ontheclock.api.waivers import league_place
from ontheclock.domain.models import DomainModel
from ontheclock.league_copies import Kind, restored
from ontheclock.playoffodds.service import OddsService
from ontheclock.story.shelf import shelves_of
from ontheclock.transactions.report import Card
from ontheclock.transactions.service import TransactionService
from ontheclock.transactions.store import CardStore
from ontheclock.usage.features import Feature, counts_as

router = APIRouter(
    prefix="/api/v1",
    tags=["week story"],
    dependencies=[Depends(require_token), Depends(limit_client)],
)


class BadgeOut(DomainModel):
    kind: str
    weeks: list[int]


class ShelfOut(DomainModel):
    team: int
    name: str
    total: int
    badges: list[BadgeOut]


class AwardLeaderOut(DomainModel):
    kind: str
    teams: list[int]
    count: int


class AwardsOut(DomainModel):
    season: int
    finished_weeks: list[int]
    missing_weeks: list[int]
    teams: list[ShelfOut]
    leaders: list[AwardLeaderOut]
    mine: int | None = None


def _answer(card: Card, mine: int | None) -> AwardsOut:
    book = card.story
    if book is None:
        raise HTTPException(status_code=409, detail=TWO_WEEK_RECAP)
    if not book.weeks:
        raise HTTPException(status_code=409, detail="no week of this league has finished yet")
    shelves = shelves_of(book)
    return AwardsOut(
        season=book.season,
        finished_weeks=list(shelves.finished_weeks),
        missing_weeks=list(shelves.missing_weeks),
        teams=[
            ShelfOut(
                team=s.team,
                name=s.name,
                total=s.total,
                badges=[BadgeOut(**dataclasses.asdict(b)) for b in s.badges],
            )
            for s in shelves.teams
        ],
        leaders=[AwardLeaderOut(**dataclasses.asdict(x)) for x in shelves.leaders],
        mine=mine if any(s.team == mine for s in shelves.teams) else None,
    )


@router.get(
    "/sleeper/leagues/{league_id}/awards",
    response_model=AwardsOut,
    dependencies=[Depends(league_place)],
)
@counts_as(Feature.REPORT_CARDS)
async def sleeper_awards(
    league_id: Annotated[str, Path(pattern=r"^\d{1,25}$")],
    service: Annotated[TransactionService, Depends(transactions.get_service)],
    odds: Annotated[OddsService, Depends(playoff_odds.get_service)],
    user: Annotated[str | None, Query(pattern=r"^[A-Za-z0-9_]{1,40}$")] = None,
) -> AwardsOut:
    with sleeper_words():
        card = await service.report(league_id)
        return _answer(card, await sleeper_team(odds, card, user))


@router.get(
    "/espn/leagues/{league_id}/awards",
    response_model=AwardsOut,
    dependencies=[restored(Kind.HISTORY, Kind.RIVALRIES, Kind.WAIVERS)],
)
@counts_as(Feature.REPORT_CARDS)
def espn_awards(
    request: Request,
    league_id: Annotated[str, Path(pattern=r"^\d{1,12}$")],
    store: Annotated[CardStore, Depends(transactions.get_card_store)],
) -> AwardsOut:
    kept, mine = espn_card(request, league_id, store)
    return _answer(kept.card, mine)
