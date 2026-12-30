"""The names site search finds players by (issue #2079), the same for everybody.

* ``GET /api/v1/nfl/players/names``

Every fantasy-position player with a club, and any without one among the first
:data:`BY_PICK` by average pick. Most drafted first, so a page that keeps the order lists
them that way. Each is ``[id, name, position, club]``, Sleeper's ids."""

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import time
from collections.abc import Mapping
from dataclasses import dataclass

from fastapi import APIRouter, Depends, FastAPI, HTTPException, Request, Response

from ontheclock.adapters.espn.players import SleeperPlayer
from ontheclock.adapters.sleeper.projections import LIST_FIELDS, listed_places
from ontheclock.api.listed import listed_players
from ontheclock.api.security import limit_client, require_token
from ontheclock.domain.enums import Position
from ontheclock.domain.models import DomainModel
from ontheclock.handcuffs.keeper import TEAMS
from ontheclock.recommend.live import AdviceUnavailableError
from ontheclock.sessions.advice import (
    AdviceBusyError,
    AdviceNotSetUpError,
    AdviceService,
    ProjectionsUnavailableError,
)
from ontheclock.usage.features import ON_THE_WAY, not_counted

_log = logging.getLogger(__name__)

router = APIRouter(
    prefix="/api/v1/nfl/players",
    tags=["players"],
    dependencies=[Depends(require_token), Depends(limit_client)],
)

BY_PICK = 600
KEPT_SECONDS = 3600.0
"""How long a list is used before it is worked out again."""
UNORDERED_SECONDS = 60.0
"""As long, for one made while the average picks couldn't be read."""


class PlayerNamesOut(DomainModel):
    players: list[list[str | None]]
    """``[id, name, position, club]``, most drafted first."""


@dataclass(frozen=True)
class _Kept:
    body: bytes
    etag: str
    until: float


def _name(player: SleeperPlayer) -> str:
    """A defense by its club's whole name, as the league pages show it ("Houston Texans", not
    "HOU D/ST"): that is what people type."""
    if player.position is Position.DEF and player.team is not None:
        return TEAMS.get(player.team, player.name)
    return player.name


def names_of(
    listed: Mapping[str, SleeperPlayer], places: Mapping[str, float]
) -> list[list[str | None]]:
    """Who is worth finding, by average pick and then by name."""
    first = {pid for pid, _ in sorted(places.items(), key=lambda item: item[1])[:BY_PICK]}
    found = [
        p
        for p in listed.values()
        if p.position is not None and p.name and (p.team or p.player_id in first)
    ]
    found.sort(key=lambda p: (places.get(p.player_id, float("inf")), p.name, p.player_id))
    return [
        [p.player_id, _name(p), p.position.value, p.team] for p in found if p.position is not None
    ]


async def _average_picks(app: FastAPI) -> Mapping[str, float]:
    """Half-PPR average picks of the season being drafted; empty when they can't be had."""
    advice: AdviceService | None = getattr(app.state, "advice", None)
    if advice is None:
        return {}
    try:
        inputs = await advice.season_inputs()
    except (
        AdviceNotSetUpError,
        AdviceUnavailableError,
        ProjectionsUnavailableError,
        AdviceBusyError,
    ) as exc:
        _log.info("player names are unordered (%s)", type(exc).__name__)
        return {}
    return listed_places(inputs.payload.rows, LIST_FIELDS["half"])


async def _list(app: FastAPI) -> Mapping[str, SleeperPlayer]:
    listed = listed_players(app)
    read = getattr(getattr(app.state, "sleeper_players", None), "index", None)
    if not listed and read is not None:
        await read()
        listed = listed_players(app)
    return listed


async def _made(app: FastAPI) -> _Kept:
    kept: _Kept | None = getattr(app.state, "player_names", None)
    if kept is not None and time.monotonic() < kept.until:
        return kept
    listed = await _list(app)
    if not listed:
        raise HTTPException(
            status_code=503,
            detail="The player list isn't read yet.",
            headers={"Retry-After": "60"},
        )
    places = await _average_picks(app)
    players = await asyncio.to_thread(names_of, listed, places)
    body = json.dumps({"players": players}, separators=(",", ":"), ensure_ascii=False).encode()
    etag = f'"{hashlib.sha256(body).hexdigest()[:20]}"'
    seconds = KEPT_SECONDS if places else UNORDERED_SECONDS
    kept = app.state.player_names = _Kept(body, etag, time.monotonic() + seconds)
    return kept


@router.get(
    "/names",
    response_model=PlayerNamesOut,
    responses={503: {"description": "The player list isn't read yet."}},
)
@not_counted(ON_THE_WAY)
async def player_names(request: Request) -> Response:
    kept = await _made(request.app)
    headers = {"ETag": kept.etag, "Cache-Control": "private, max-age=3600"}
    if request.headers.get("if-none-match") == kept.etag:
        return Response(status_code=304, headers=headers)
    return Response(kept.body, media_type="application/json", headers=headers)
