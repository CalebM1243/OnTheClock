"""Who has these players in a league, for the pages that mark them (issue #2262;
:mod:`ontheclock.league_owners`). Read-only.

* ``GET /api/v1/sleeper/leagues/{league_id}/owners?user=&ids=``
* ``GET /api/v1/espn/leagues/{league_id}/owners?ids=``

``ids`` are Sleeper's player ids, a team defense's being its club. A player who is not in
the answer is not known. A Sleeper league's rosters are kept :data:`KEPT_SECONDS`; ESPN
is what the extension last read, and says nothing once that is a day old."""

from __future__ import annotations

import time
from collections import OrderedDict
from collections.abc import Iterable
from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, FastAPI, HTTPException, Query, Request

from ontheclock.adapters.errors import (
    NotFoundError,
    PlatformUnavailableError,
    UnexpectedPayloadError,
)
from ontheclock.api.security import limit_client, require_token
from ontheclock.api.swap import SleeperLeagueId, SleeperUser
from ontheclock.api.waivers import (
    EspnLeagueId,
    Lines,
    _caller_key,
    get_espn_news,
    get_espn_store_of,
    get_waivers,
    league_place,
)
from ontheclock.domain.models import DomainModel
from ontheclock.league_copies import Kind, restored
from ontheclock.league_owners import Owners, Status, espn_owners, sleeper_owners
from ontheclock.usage.features import Feature, counts_as
from ontheclock.waivers.service import WaiverService

router = APIRouter(
    prefix="/api/v1",
    tags=["league"],
    dependencies=[Depends(require_token), Depends(limit_client)],
)

MAX_IDS = 300
KEPT_SECONDS = 60.0
MAX_KEPT = 200

PlayerIds = Annotated[
    str,
    Query(
        pattern=rf"^[A-Za-z0-9]{{1,12}}(,[A-Za-z0-9]{{1,12}}){{0,{MAX_IDS - 1}}}$",
        description="Sleeper player ids, separated by commas",
    ),
]


class PlayerOwner(DomainModel):
    status: Status
    team: str | None = None
    """The team that has him; only with ``taken``."""


class LeagueOwners(DomainModel):
    players: dict[str, PlayerOwner]
    """By Sleeper id. A player who isn't here is not known: never to be called free."""
    known: bool
    """``False``: nothing can be said of this league now."""
    read_at: datetime | None
    """When the extension read the league; ``None`` for Sleeper, read now."""


def _answer(owners: Owners, ids: Iterable[str]) -> LeagueOwners:
    players = {}
    for player_id in ids:
        mark = owners.of(player_id)
        if mark is not None:
            players[player_id] = PlayerOwner(status=mark.status, team=mark.team)
    return LeagueOwners(players=players, known=owners.known, read_at=owners.read_at)


_Kept = OrderedDict[tuple[str, str], tuple[float, Owners]]


def _kept(app: FastAPI) -> _Kept:
    kept: _Kept | None = getattr(app.state, "league_owners", None)
    if kept is None:
        kept = app.state.league_owners = OrderedDict()
    return kept


async def sleeper_league_owners_of(
    app: FastAPI, service: WaiverService, league_id: str, username: str
) -> Owners:
    """A Sleeper league's, read at most once a minute for one user."""
    kept, key = _kept(app), (league_id, username.lower())
    held = kept.get(key)
    if held is not None and time.monotonic() - held[0] < KEPT_SECONDS:
        return held[1]
    rosters = await service.client.get_raw(f"/league/{league_id}/rosters")
    user = await service.client.get_user(username)
    owners = sleeper_owners(rosters, await service.league_users(league_id), user.user_id)
    kept[key] = (time.monotonic(), owners)
    kept.move_to_end(key)
    while len(kept) > MAX_KEPT:
        kept.popitem(last=False)
    return owners


async def espn_league_owners_of(request: Request, league_id: str, now: datetime) -> Owners:
    """The caller's kept read of an ESPN league. A route that calls this needs
    ``restored(Kind.WAIVERS)`` for the read to be back after a restart."""
    kept = get_espn_store_of(request.app).get(_caller_key(request), league_id)
    news = get_espn_news(request.app)
    index = None if kept is None or news is None else await news.player_index()
    return espn_owners(kept, index, now)


@router.get(
    "/sleeper/leagues/{league_id}/owners",
    response_model=LeagueOwners,
    dependencies=[Depends(league_place)],
)
@counts_as(Feature.WAIVERS)
async def sleeper_owners_route(
    request: Request,
    league_id: SleeperLeagueId,
    user: SleeperUser,
    ids: PlayerIds,
    service: Annotated[WaiverService, Depends(get_waivers)],
) -> LeagueOwners:
    """Who has these players in this Sleeper league."""
    try:
        owners = await sleeper_league_owners_of(request.app, service, league_id, user)
    except NotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except UnexpectedPayloadError as exc:
        raise HTTPException(status_code=502, detail="Unexpected data from Sleeper") from exc
    except PlatformUnavailableError as exc:
        raise HTTPException(status_code=503, detail="Sleeper is unavailable") from exc
    return _answer(owners, ids.split(","))


@router.get(
    "/espn/leagues/{league_id}/owners",
    response_model=LeagueOwners,
    dependencies=[restored(Kind.WAIVERS)],
)
@counts_as(Feature.WAIVERS)
async def espn_owners_route(
    request: Request, league_id: EspnLeagueId, ids: PlayerIds, lines: Lines
) -> LeagueOwners:
    """Who has these players in an ESPN league, from the extension's last read."""
    owners = await espn_league_owners_of(request, league_id, lines.now())
    return _answer(owners, ids.split(","))
