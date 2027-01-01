"""A week recap as a link that opens without an account (#2151).

* ``POST /api/v1/{sleeper|espn}/leagues/{league_id}/recaps``: keep a finished week's
  built-in recap under a new random address. The server writes it from the same facts as
  the League page: nothing the browser sends becomes its text, except the league's name
  when the person ticked it.
* ``GET /api/v1/recaps`` and ``DELETE /api/v1/recaps/{id}``: the person's own links.
* ``GET /api/v1/recaps/{id}``: open to everyone, and only reads what was kept.

Behind the switch ``recap_link``: off, making and reading are a plain 404. What is kept:
:mod:`ontheclock.story.shared`.
"""

from __future__ import annotations

from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Path, Request, Response
from pydantic import Field

from ontheclock.account_data import forget_if_deleted
from ontheclock.api import playoff_odds, rivalries, story, transactions
from ontheclock.api.security import Caller, limit_client, require_token, stranger_may_see
from ontheclock.api.waivers import _caller_key, league_place
from ontheclock.domain.models import DomainModel
from ontheclock.features import RECAP_LINK, feature_on
from ontheclock.league_copies import Kind, restored
from ontheclock.playoffodds.service import OddsService
from ontheclock.rivalry.service import RivalryService
from ontheclock.story.shared import Shared, SharedLimitError, SharedStore
from ontheclock.transactions.service import TransactionService
from ontheclock.transactions.store import CardStore
from ontheclock.usage.features import SHARED_RECAP, Feature, counts_as, not_counted

GONE = "This recap isn't here any more."
TOO_MANY = "You have as many shared recaps as you can. Take one back first."
NOT_KEPT = "Links can't be made just now. Try again later."
MAX_LEAGUE_NAME = 60


class RecapAsk(DomainModel):
    week: int = Field(ge=1, le=22)
    league_name: str | None = Field(default=None, max_length=MAX_LEAGUE_NAME)
    """Only when the person ticked it."""


class SharedGame(DomainModel):
    headline: str
    text: str
    first: str
    """The winner's team name; with a tie, either."""
    second: str
    first_points: float
    second_points: float


class SharedRecord(DomainModel):
    wins: int
    losses: int
    ties: int


class SharedTeam(DomainModel):
    name: str
    rank: int | None
    previous_rank: int | None
    record: SharedRecord | None


class SharedRecap(DomainModel):
    """All a link shows. Team and player names only: no id of any kind."""

    season: int
    week: int
    playoff: bool
    league_name: str | None
    headline: str
    lead: str | None
    games: list[SharedGame]
    awards: list[str]
    table: list[SharedTeam]


class SharedLink(DomainModel):
    id: str
    season: int
    week: int
    league_name: str | None
    made: datetime
    expires: datetime


class SharedLinks(DomainModel):
    links: list[SharedLink]


def recap_to_keep(told: story.WeekStory, league_name: str | None) -> SharedRecap:
    """The parts of a week's story that a link shows, chosen one by one: a field added to
    the story later is not shared by itself."""
    games = []
    for text in told.recap.games:
        game = told.games[text.game]
        games.append(
            SharedGame(
                headline=text.headline,
                text=text.text,
                first=game.first.name,
                second=game.second.name,
                first_points=game.first.points,
                second_points=game.second.points,
            )
        )
    return SharedRecap(
        season=told.season,
        week=told.week,
        playoff=told.playoff,
        league_name=(league_name or "").strip() or None,
        headline=told.recap.headline,
        lead=told.recap.lead,
        games=games,
        awards=told.recap.awards,
        table=[
            SharedTeam(
                name=team.name,
                rank=team.rank,
                previous_rank=team.previous_rank,
                record=None
                if team.record is None
                else SharedRecord(
                    wins=team.record.wins, losses=team.record.losses, ties=team.record.ties
                ),
            )
            for team in told.table
        ],
    )


def _link(kept: Shared) -> SharedLink:
    recap = SharedRecap.model_validate_json(kept.body)
    return SharedLink(
        id=kept.id,
        season=recap.season,
        week=recap.week,
        league_name=recap.league_name,
        made=kept.made,
        expires=kept.expires,
    )


def _store(request: Request) -> SharedStore:
    store: SharedStore | None = getattr(request.app.state, "shared_recaps", None)
    if store is None:
        raise HTTPException(status_code=503, detail=NOT_KEPT)
    return store


def _making(request: Request) -> SharedStore:
    """The store, when the caller may make a link."""
    if not feature_on(request, RECAP_LINK):
        raise HTTPException(status_code=404, detail="Not Found")
    return _store(request)


async def _keep(
    request: Request, store: SharedStore, told: story.WeekStory, asked: RecapAsk
) -> SharedLink:
    body = recap_to_keep(told, asked.league_name).model_dump_json(by_alias=True)
    try:
        kept = store.put(_caller_key(request), body)
    except SharedLimitError:
        raise HTTPException(status_code=409, detail=TOO_MANY) from None
    caller = request.state.caller
    if isinstance(caller, Caller) and await forget_if_deleted(request.app, caller.account):
        raise HTTPException(status_code=401, detail="This account no longer exists.")
    return _link(kept)


router = APIRouter(
    prefix="/api/v1",
    tags=["shared recaps"],
    dependencies=[Depends(require_token), Depends(limit_client)],
)
open_router = APIRouter(
    prefix="/api/v1", tags=["shared recaps"], dependencies=[Depends(limit_client)]
)


@router.post("/sleeper/leagues/{league_id}/recaps", dependencies=[Depends(league_place)])
@counts_as(Feature.WEEK_RECAP)
async def share_sleeper_recap(
    request: Request,
    league_id: Annotated[str, Path(pattern=r"^\d{1,25}$")],
    asked: RecapAsk,
    store: Annotated[SharedStore, Depends(_making)],
    service: Annotated[TransactionService, Depends(transactions.get_service)],
    rivals: Annotated[RivalryService, Depends(rivalries.get_service)],
    odds: Annotated[OddsService, Depends(playoff_odds.get_service)],
) -> SharedLink:
    told = await story.sleeper_story(
        request, league_id, service, rivals, odds, week=asked.week, user=None, style=None
    )
    return await _keep(request, store, told, asked)


@router.post(
    "/espn/leagues/{league_id}/recaps",
    dependencies=[restored(Kind.HISTORY, Kind.RIVALRIES, Kind.WAIVERS)],
)
@counts_as(Feature.WEEK_RECAP)
async def share_espn_recap(
    request: Request,
    league_id: Annotated[str, Path(pattern=r"^\d{1,12}$")],
    asked: RecapAsk,
    store: Annotated[SharedStore, Depends(_making)],
    cards: Annotated[CardStore, Depends(transactions.get_card_store)],
) -> SharedLink:
    told = await story.espn_story(request, league_id, cards, week=asked.week, style=None)
    return await _keep(request, store, told, asked)


@router.get("/recaps")
@not_counted(SHARED_RECAP)
async def my_recaps(
    request: Request, store: Annotated[SharedStore, Depends(_store)]
) -> SharedLinks:
    """The person's own links. Works while the switch is off, so they can take one back."""
    return SharedLinks(links=[_link(kept) for kept in store.of_account(_caller_key(request))])


@router.delete("/recaps/{recap_id}", status_code=204)
@not_counted(SHARED_RECAP)
async def take_back(
    request: Request, recap_id: str, store: Annotated[SharedStore, Depends(_store)]
) -> Response:
    store.take_back(_caller_key(request), recap_id)
    return Response(status_code=204)


@open_router.get("/recaps/{recap_id}")
@not_counted(SHARED_RECAP)
async def read_recap(request: Request, recap_id: str, response: Response) -> SharedRecap:
    """For everyone with the address. A wrong, ended or taken-back one answers alike."""
    if not stranger_may_see(request, RECAP_LINK):
        raise HTTPException(status_code=404, detail="Not Found")
    kept = _store(request).get(recap_id)
    if kept is None:
        raise HTTPException(status_code=404, detail=GONE)
    response.headers["X-Robots-Tag"] = "noindex, nofollow"
    response.headers["Cache-Control"] = "no-store"
    return SharedRecap.model_validate_json(kept.body)


ROUTERS = (router, open_router)
