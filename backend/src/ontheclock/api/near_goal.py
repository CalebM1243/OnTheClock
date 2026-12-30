"""``GET /api/v1/near-goal`` (issue #2226): who gets the ball inside the 20, the 10 and
the 5. No league in it. Answered from what was counted last night; nothing is downloaded
for a visitor. Signed in, as the other routes."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator, Mapping
from contextlib import asynccontextmanager
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, FastAPI, HTTPException, Query, Request

from ontheclock.adapters.espn.players import SleeperPlayer
from ontheclock.api.espn_numbers import espn_number
from ontheclock.api.listed import listed_players
from ontheclock.api.security import limit_client, require_token
from ontheclock.domain.models import DomainModel
from ontheclock.lineups import near_goal
from ontheclock.lineups.play_reader import PlayKeeper
from ontheclock.usage.features import NFL_PLAYS, not_counted

POSITIONS = ("QB", "RB", "WR", "TE")

router = APIRouter(
    prefix="/api/v1",
    tags=["nfl"],
    dependencies=[Depends(require_token), Depends(limit_client)],
)


class ZoneOut(DomainModel):
    carries: int
    targets: int
    catches: int
    touchdowns: int
    club: int
    """His club's carries and targets that close, in the same weeks."""


class NearGoalRow(DomainModel):
    player_id: str
    espn_id: int | None
    name: str
    position: str
    team: str
    inside20: ZoneOut
    inside10: ZoneOut
    inside5: ZoneOut


class NearGoalOut(DomainModel):
    season: int | None
    """``None``: nothing has been counted yet."""
    through: int | None
    rows: list[NearGoalRow]


def _keeper(app: FastAPI) -> PlayKeeper:
    held: PlayKeeper | None = getattr(app.state, "near_goal", None)
    if held is None:
        folder = app.state.settings.kept_dir
        path = None if folder is None else folder / "near_goal.json"
        held = app.state.near_goal = PlayKeeper(path, near_goal.fetch)
    return held


@asynccontextmanager
async def counting_nightly(app: FastAPI) -> AsyncIterator[None]:
    """Count last night's play file while the server runs."""
    task = asyncio.create_task(_keeper(app).run(), name="near-goal")
    try:
        yield
    finally:
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)


def _rows(
    kept: Mapping[str, Any], listed: Mapping[str, SleeperPlayer], last: int | None
) -> list[NearGoalRow]:
    rows = []
    for one in near_goal.summed(kept, last):
        player = listed.get(one.player_id)
        position = None if player is None else player.position
        if player is None or position is None or position.value not in POSITIONS:
            continue
        inside20, inside10, inside5 = (
            ZoneOut.model_validate(zone, from_attributes=True) for zone in one.zones
        )
        rows.append(
            NearGoalRow(
                player_id=one.player_id,
                espn_id=espn_number(player),
                name=player.name,
                position=position.value,
                team=one.team,
                inside20=inside20,
                inside10=inside10,
                inside5=inside5,
            )
        )
    return sorted(
        (r for r in rows if r.inside20.carries + r.inside20.targets),
        key=lambda r: (-(r.inside20.carries + r.inside20.targets), r.name),
    )


@router.get("/near-goal", response_model=NearGoalOut)
@not_counted(NFL_PLAYS)
async def near_the_goal(
    request: Request,
    position: Annotated[Literal["QB", "RB", "WR", "TE"] | None, Query()] = None,
    weeks: Annotated[Literal["season", "4", "1"], Query()] = "season",
) -> NearGoalOut:
    """Carries and targets close to the goal line, most inside the 20 first."""
    kept = _keeper(request.app).held
    if kept is None:
        return NearGoalOut(season=None, through=None, rows=[])
    listed = listed_players(request.app)
    if not listed:
        # Nobody can be named until Sleeper's list is in: not the same as nothing counted.
        raise HTTPException(503, "Couldn't read this season's plays. Try again.")
    last = None if weeks == "season" else int(weeks)
    rows = await asyncio.to_thread(_rows, kept, listed, last)
    return NearGoalOut(
        season=kept["season"],
        through=kept["through"],
        rows=[r for r in rows if position in (None, r.position)],
    )
