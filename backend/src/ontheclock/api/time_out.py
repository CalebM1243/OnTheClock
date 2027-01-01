"""``GET /api/v1/time-out?part=&position=`` (issue #2230): how long others with the same
injury were out. Counted once from nflverse (:mod:`ontheclock.time_out`); beside it, the
players who are hurt now, so a page can fill the choices in for one of them. Signed in, the
same for everyone."""

from __future__ import annotations

import asyncio
import json
import logging
import time
from functools import cache
from pathlib import Path
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, Query, Request

from ontheclock.adapters.errors import AdapterError
from ontheclock.adapters.sleeper.projections import STANDARD
from ontheclock.api.security import limit_client, require_token
from ontheclock.api.waivers import get_waivers
from ontheclock.domain.models import DomainModel
from ontheclock.time_out.cases import POSITIONS
from ontheclock.time_out.parts import LABELS, part_of
from ontheclock.usage.features import Feature, counts_as
from ontheclock.waivers.service import WaiverService

_log = logging.getLogger(__name__)

router = APIRouter(
    prefix="/api/v1",
    tags=["players"],
    dependencies=[Depends(require_token), Depends(limit_client)],
)

COUNTS = Path(__file__).parents[1] / "time_out" / "counts.json"
KEPT_SECONDS = 60.0
HURT = frozenset({"questionable", "doubtful", "out", "ir", "pup"})

Shown = Literal["ALL", "QB", "RB", "WR", "TE"]


class Group(DomainModel):
    cases: int
    back: list[float] | None = None
    """The share back within 1, 2, ... weeks; ``None``: too few cases to draw."""
    again: float | None = None
    """Of those who came back, the share who missed another game hurt within 4 weeks."""


class Part(DomainModel):
    part: str
    label: str


class HurtPlayer(DomainModel):
    player_id: str
    name: str
    position: str
    team: str | None
    injury: str
    part: str


class TimeOut(DomainModel):
    first: int
    last: int
    parts: list[Part]
    part: str
    position: Shown
    everyone: Group
    off_reserve: Group
    on_reserve: Group
    hurt: list[HurtPlayer]


@cache
def _counts() -> dict[str, Any]:
    return dict(json.loads(COUNTS.read_text(encoding="utf-8")))


class _Store:
    def __init__(self) -> None:
        self.at = 0.0
        self.hurt: list[HurtPlayer] = []
        self.lock = asyncio.Lock()


def _store(request: Request) -> _Store:
    store: _Store | None = getattr(request.app.state, "time_out", None)
    if store is None:
        store = request.app.state.time_out = _Store()
    return store


async def _read_hurt(service: WaiverService) -> list[HurtPlayer]:
    now = await service.nfl_week()
    if now is None:
        return []
    season, week = now
    players, *_ = await service.league_players(
        {"scoring_settings": {**STANDARD, "rec": 1.0}}, season, week, average=True
    )
    found = []
    for player in players.values():
        part = part_of(player.body_part)
        status = (player.injury or "").strip().lower()
        position = str(player.position)
        if part and player.injury and status in HURT and position in POSITIONS:
            found.append(
                HurtPlayer(
                    player_id=player.player_id,
                    name=player.name,
                    position=position,
                    team=player.team,
                    injury=player.injury,
                    part=part,
                )
            )
    return sorted(found, key=lambda p: (p.name.casefold(), p.player_id))


async def _hurt(request: Request, service: WaiverService) -> list[HurtPlayer]:
    """Who is hurt now; the last list, or none, when it can't be read."""
    store = _store(request)
    async with store.lock:
        if not store.at or time.monotonic() - store.at >= KEPT_SECONDS:
            try:
                store.hurt = await _read_hurt(service)
            except (AdapterError, ValueError) as exc:
                _log.warning("who is hurt can't be read (%s)", type(exc).__name__)
            store.at = time.monotonic()
        return store.hurt


@router.get("/time-out", response_model=TimeOut)
@counts_as(Feature.WAIVERS)
async def time_out(
    request: Request,
    service: Annotated[WaiverService, Depends(get_waivers)],
    part: Annotated[str, Query(max_length=20)] = "hamstring",
    position: Annotated[Shown, Query()] = "ALL",
) -> TimeOut:
    """How many weeks others with this injury missed."""
    counts = _counts()
    if part not in counts["parts"]:
        part = "hamstring"
    groups = counts["parts"][part][position]
    return TimeOut(
        first=counts["first"],
        last=counts["last"],
        parts=[Part(part=p, label=LABELS[p]) for p in sorted(counts["parts"])],
        part=part,
        position=position,
        everyone=Group(**groups["all"]),
        off_reserve=Group(**groups["off_reserve"]),
        on_reserve=Group(**groups["on_reserve"]),
        hurt=await _hurt(request, service),
    )
