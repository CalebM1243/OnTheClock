"""``GET /api/v1/handcuffs``: every team's starting running back and backup.

Public, counted against the per-client limit, answered from memory: nothing is read or
worked out for a visitor. The same rows go into the page's HTML (:mod:`api.drawn`).
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import asdict
from pathlib import Path
from typing import Final

from fastapi import APIRouter, Depends, FastAPI, Request, Response

from ontheclock.api import draft_class, stats
from ontheclock.api.security import limit_client
from ontheclock.domain.models import DomainModel
from ontheclock.draft_class import ClassKeeper
from ontheclock.handcuffs.keeper import Keeper
from ontheclock.handcuffs.page import filled

CACHE: Final = "public, max-age=3600"

router = APIRouter(prefix="/api/v1", tags=["handcuffs"])


class HandcuffTeam(DomainModel):
    team: str
    name: str
    logo: str
    starter: str
    backup: str
    starter_id: str | None = None
    backup_id: str | None = None


class Handcuffs(DomainModel):
    line: str | None
    """The list's date in words; ``None`` until one has been read."""
    teams: tuple[HandcuffTeam, ...]


def listed(keeper: Keeper) -> Handcuffs:
    listing = keeper.listing
    if listing is None:
        return Handcuffs(line=None, teams=())
    return Handcuffs(
        line=listing.line(keeper.today()),
        teams=tuple(HandcuffTeam(**asdict(team)) for team in listing.teams),
    )


def add_public_routes(app: FastAPI, kept_dir: Path | None) -> None:
    """The routes of the public pages' data: the stats pages', this one's and the draft
    class's, with the keepers that read the two lists."""
    stats.add_routes(app)
    app.state.handcuffs = Keeper(kept_dir)
    app.include_router(router)
    app.state.draft_class = ClassKeeper(kept_dir)
    app.include_router(draft_class.router)


def page_fill(keeper: Keeper) -> dict[str, Callable[[str], str]]:
    """What the running server adds to the built page (:class:`api.drawn.DrawnFiles`)."""

    def fill(html: str) -> str:
        return filled(html, listed(keeper).model_dump(mode="json", by_alias=True))

    return {"handcuffs/index.html": fill}


@router.get("/handcuffs", response_model=Handcuffs, dependencies=[Depends(limit_client)])
async def handcuffs(request: Request, response: Response) -> Handcuffs:
    """The list as last read."""
    found = listed(request.app.state.handcuffs)
    # An empty answer is only the minutes before the first read: not one to keep.
    response.headers["Cache-Control"] = CACHE if found.teams else "no-store"
    return found
