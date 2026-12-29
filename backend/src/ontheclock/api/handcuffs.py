"""``GET /api/v1/handcuffs``: every team's starting running back and backup.

Public, counted against the per-client limit, answered from memory: no visitor waits on a
read. The same rows go into the page's HTML (:mod:`api.drawn`).
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import asdict
from pathlib import Path
from typing import Final

from fastapi import APIRouter, Depends, FastAPI, Request, Response

from ontheclock.adapters.espn.players import SleeperIndex
from ontheclock.api import draft_class, placed_by_hand, stats
from ontheclock.api.security import limit_client
from ontheclock.domain.models import DomainModel
from ontheclock.draft_class import ClassKeeper
from ontheclock.handcuffs.keeper import Keeper
from ontheclock.handcuffs.page import filled
from ontheclock.sessions.espn_players import SleeperPlayerList
from ontheclock.usage.features import ABOUT, not_counted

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
    starter_sleeper_id: str | None = None
    """Sleeper's id for him, to find him in a Sleeper league's rosters; only the API's
    answer has it, and only while Sleeper's player list is held."""
    backup_sleeper_id: str | None = None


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


def _sleeper_id(site_id: str | None, index: SleeperIndex) -> str | None:
    """Sleeper's id for an ``espn:<number>`` of the depth chart."""
    number = (site_id or "").removeprefix("espn:")
    player = index.by_espn_id(int(number)) if number.isdecimal() else None
    return None if player is None else player.player_id


def with_sleeper_ids(found: Handcuffs, index: SleeperIndex | None) -> Handcuffs:
    if index is None:
        return found
    teams = tuple(
        team.model_copy(
            update={
                "starter_sleeper_id": _sleeper_id(team.starter_id, index),
                "backup_sleeper_id": _sleeper_id(team.backup_id, index),
            }
        )
        for team in found.teams
    )
    return found.model_copy(update={"teams": teams})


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
        # The public page is the same for everyone: no Sleeper ids in it.
        added = {"starter_sleeper_id", "backup_sleeper_id"}
        listing = listed(keeper).model_dump(
            mode="json", by_alias=True, exclude={"teams": {"__all__": added}}
        )
        return filled(html, listing)

    return {"handcuffs/index.html": fill}


@router.get("/handcuffs", response_model=Handcuffs, dependencies=[Depends(limit_client)])
@not_counted(ABOUT)
async def handcuffs(request: Request, response: Response) -> Handcuffs:
    """The list as last read."""
    players: SleeperPlayerList | None = getattr(request.app.state, "sleeper_players", None)
    index = None if players is None else players.index_now()
    found = with_sleeper_ids(listed(request.app.state.handcuffs), index)
    # An empty answer is only the minutes before the first read: not one to keep.
    response.headers["Cache-Control"] = CACHE if found.teams else "no-store"
    return found


INCLUDE = placed_by_hand
