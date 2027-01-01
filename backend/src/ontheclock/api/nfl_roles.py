"""``GET /api/v1/nfl/roles`` (issue #2139): who is playing more, or less, in his last two
games than before. No league in it, so one answer serves everybody, worked out again only
when a week is read. Signed in, as the other routes."""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Callable
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request

from ontheclock.adapters.sleeper.projections import SleeperStatRow
from ontheclock.adapters.sleeper.seasons import obj
from ontheclock.api.espn_numbers import espn_number
from ontheclock.api.listed import listed_players
from ontheclock.api.security import limit_client, require_token
from ontheclock.api.waivers import get_waivers_of
from ontheclock.domain.models import DomainModel
from ontheclock.shared_read import SharedReads
from ontheclock.usage.features import NFL_NUMBERS, not_counted
from ontheclock.waivers import roles as figures

_LOG = logging.getLogger(__name__)

LAST_WEEK = 18
_STATE_SECONDS = 3.0

router = APIRouter(
    prefix="/api/v1/nfl",
    tags=["nfl"],
    dependencies=[Depends(require_token), Depends(limit_client)],
)


class RoleOut(DomainModel):
    player_id: str
    espn_id: int | None
    name: str
    position: str
    team: str
    way: Literal["up", "down"]
    weeks: list[int]
    """The two games compared with the ones before them."""
    snaps_before: int | None
    snaps_now: int | None
    targets_before: float | None
    targets_now: float | None
    carries_before: float | None
    carries_now: float | None
    left_early: list[int]
    """Weeks left out because he went off early."""


class NewTeamOut(DomainModel):
    player_id: str
    espn_id: int | None
    name: str
    position: str
    team: str
    games: int


class NflRolesOut(DomainModel):
    through: int | None
    """The last week read; ``None``: there is no season to read."""
    enough: bool
    """``False``: nobody can have :data:`~ontheclock.waivers.roles.MIN_GAMES` games yet."""
    starters_rest: bool
    rows: list[RoleOut]
    new_team: list[NewTeamOut]


_NOTHING = NflRolesOut(through=None, enough=False, starters_rest=False, rows=[], new_team=[])


async def weeks_played(request: Request) -> tuple[str, int] | None:
    """The season and the week being decided; ``None`` outside the season."""
    try:
        client = request.app.state.sleeper_client
        state = obj(await asyncio.wait_for(client.get_raw_nfl_state(), _STATE_SECONDS))
        season = str(int(str(state.get("season"))))
    except Exception as error:  # the feed is someone else's: any failure is the same here
        _LOG.warning("nfl roles: the current week couldn't be read: %s", type(error).__name__)
        raise HTTPException(503, "Couldn't read this season's games. Try again.") from None
    week, kind = state.get("week"), state.get("season_type")
    if kind == "regular" and isinstance(week, int) and 2 <= week <= LAST_WEEK:
        return season, week
    if kind == "post":
        return season, LAST_WEEK + 1
    return None


def _build(request: Request, unpack: Callable[[], list[list[SleeperStatRow]]]) -> NflRolesOut:
    weeks = unpack()
    listed = listed_players(request.app)
    clubs = {key: player.team for key, player in listed.items()}
    found = figures.roles(weeks, clubs)

    def who(player_id: str) -> tuple[str, int | None] | None:
        player = listed.get(player_id)
        return None if player is None else (player.name, espn_number(player))

    rows = [
        RoleOut(
            player_id=r.player_id,
            espn_id=named[1],
            name=named[0],
            position=r.position,
            team=r.team,
            way=r.way,
            weeks=list(r.weeks),
            snaps_before=r.snaps_before,
            snaps_now=r.snaps_now,
            targets_before=r.targets_before,
            targets_now=r.targets_now,
            carries_before=r.carries_before,
            carries_now=r.carries_now,
            left_early=list(r.left_early),
        )
        for r in found.rows
        if (named := who(r.player_id)) is not None
    ]
    moved = [
        NewTeamOut(
            player_id=r.player_id,
            espn_id=named[1],
            name=named[0],
            position=r.position,
            team=r.team,
            games=r.games,
        )
        for r in found.new_team
        if (named := who(r.player_id)) is not None
    ]
    return NflRolesOut(
        through=found.through,
        enough=found.through >= figures.MIN_GAMES,
        starters_rest=found.through >= figures.REST_WEEK,
        rows=rows,
        new_team=sorted(moved, key=lambda p: p.name),
    )


async def _all(request: Request) -> NflRolesOut:
    now = await weeks_played(request)
    if now is None:
        return _NOTHING
    season, week = now
    try:
        held = await get_waivers_of(request.app).played_rows(season, week)
    except Exception as error:  # as above
        _LOG.warning("nfl roles: the weeks couldn't be read: %s", type(error).__name__)
        raise HTTPException(503, "Couldn't read this season's games. Try again.") from None
    if held is None:
        return _NOTHING
    unpack, generation = held
    listed = listed_players(request.app)
    if not listed:
        # Nobody can be named until Sleeper's list is in: not the same as too early a season.
        raise HTTPException(503, "Couldn't read this season's games. Try again.")
    # Kept until a week is read again or Sleeper's player list is.
    key = (season, week, generation, id(listed))
    state = request.app.state
    kept: tuple[object, NflRolesOut] | None = getattr(state, "nfl_roles", None)
    if kept is not None and kept[0] == key:
        return kept[1]
    reads: SharedReads[NflRolesOut] | None = getattr(state, "nfl_roles_reads", None)
    if reads is None:
        reads = state.nfl_roles_reads = SharedReads()

    async def building() -> NflRolesOut:
        answer = await asyncio.to_thread(_build, request, unpack)
        state.nfl_roles = (key, answer)
        return answer

    return await reads.get(str(key), building)


@router.get("/roles", response_model=NflRolesOut)
@not_counted(NFL_NUMBERS)
async def nfl_roles(
    request: Request,
    position: Annotated[Literal["RB", "WR", "TE"] | None, Query()] = None,
    way: Annotated[Literal["up", "down"] | None, Query()] = None,
) -> NflRolesOut:
    """Whose snaps, targets and carries changed most in his last two games."""
    full = await _all(request)
    return full.model_copy(
        update={
            "rows": [
                r for r in full.rows if position in (None, r.position) and way in (None, r.way)
            ],
            "new_team": [p for p in full.new_team if position in (None, p.position)],
        }
    )
