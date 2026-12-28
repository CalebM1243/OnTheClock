"""``GET /api/v1/{sleeper|espn}/leagues/{league_id}/players/{player_id}/path`` (issue #2308):
how one player moved through the league this season, from the season already read for the
report card (:mod:`ontheclock.transactions.player_path`). The player is named as the
player view names him; on ESPN that is Sleeper's number, matched when the history is read."""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import asdict
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Path, Request

from ontheclock.adapters.errors import (
    NotFoundError,
    PlatformUnavailableError,
    UnexpectedPayloadError,
)
from ontheclock.api import playoff_odds
from ontheclock.api.league_names import own_team
from ontheclock.api.look_back import history_is_current
from ontheclock.api.my_team import MyUser
from ontheclock.api.player import PlayerId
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
from ontheclock.transactions.player_path import PlayerPath, StepKind
from ontheclock.transactions.report import Card
from ontheclock.transactions.service import TransactionService, TransactionsNotReadyError
from ontheclock.transactions.store import CardStore
from ontheclock.usage.features import Feature, counts_as

router = APIRouter(
    prefix="/api/v1",
    tags=["transactions"],
    dependencies=[Depends(require_token), Depends(limit_client)],
)


class PathStep(DomainModel):
    kind: StepKind
    week: int
    team: int
    other: int | None
    round: int | None
    pick: int | None
    price: int | None


class PathStay(DomainModel):
    team: int
    first: int
    last: int
    started: int
    points: float
    bench: float


class PlayerPathOut(DomainModel):
    steps: list[PathStep]
    """Oldest first; empty for a player never drafted and never on a team."""
    stays: list[PathStay]
    team_names: dict[str, str]
    mine: int | None
    """The asking person's team, when known."""


def _out(card: Card, player_id: str, mine: int | None) -> PlayerPathOut:
    path = card.paths.get(player_id, PlayerPath((), ()))
    return PlayerPathOut(
        steps=[PathStep(**asdict(s)) for s in path.steps],
        stays=[PathStay(**asdict(s)) for s in path.stays],
        team_names={str(k): v for k, v in card.team_names.items()},
        mine=mine,
    )


@contextmanager
def _sleeper_errors() -> Iterator[None]:
    try:
        yield
    except NotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except TransactionsNotReadyError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except UnexpectedPayloadError as exc:
        raise HTTPException(status_code=502, detail="Unexpected data from Sleeper") from exc
    except PlatformUnavailableError as exc:
        raise HTTPException(status_code=503, detail="Sleeper is unavailable") from exc


@router.get(
    "/sleeper/leagues/{league_id}/players/{player_id}/path",
    response_model=PlayerPathOut,
    dependencies=[Depends(league_place)],
)
@counts_as(Feature.REPORT_CARDS)
async def sleeper_path(
    league_id: Annotated[str, Path(pattern=r"^\d{1,25}$")],
    player_id: PlayerId,
    service: Annotated[TransactionService, Depends(get_service)],
    odds: Annotated[OddsService, Depends(playoff_odds.get_service)],
    user: MyUser = None,
) -> PlayerPathOut:
    with _sleeper_errors():
        card = await service.report(league_id)
        return _out(card, player_id, await sleeper_team(odds, card, user))


@router.get(
    "/espn/leagues/{league_id}/players/{player_id}/path",
    response_model=PlayerPathOut,
    dependencies=[restored(Kind.HISTORY, Kind.WAIVERS)],
)
@counts_as(Feature.REPORT_CARDS)
def espn_path(
    request: Request,
    league_id: EspnLeagueId,
    player_id: PlayerId,
    store: Annotated[CardStore, Depends(get_card_store)],
) -> PlayerPathOut:
    kept = store.get(_caller_key(request), league_id)
    if not history_is_current(request, league_id, None if kept is None else kept.season):
        kept = None
    if kept is None:
        raise HTTPException(status_code=404, detail="no history of this league yet")
    return _out(kept.card, player_id, own_team(request.app, _caller_key(request), league_id))
