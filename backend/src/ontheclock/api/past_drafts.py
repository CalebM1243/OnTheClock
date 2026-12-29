"""Every past draft of a league, colored by how the picks turned out (issue #2715).

* ``GET /api/v1/sleeper/leagues/{league_id}/past-drafts``: each finished season's draft,
  read when asked from the league's earlier seasons, with what every player went on to do
  (:mod:`ontheclock.transactions.past_drafts`). Managers are named only when they are in
  the league now. Read-only.
"""

from __future__ import annotations

import logging
import time
from collections.abc import Sequence
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Path, Request
from pydantic import Field

from ontheclock.adapters.errors import (
    NotFoundError,
    PlatformUnavailableError,
    UnexpectedPayloadError,
)
from ontheclock.adapters.sleeper import SleeperClient
from ontheclock.adapters.sleeper.history import MAX_SEASONS, LeagueHistory, load_league_history
from ontheclock.api.my_team import MyUser
from ontheclock.api.security import limit_client, require_token
from ontheclock.api.turns import turns_of
from ontheclock.api.waivers import _caller_key, league_place
from ontheclock.domain.models import DomainModel
from ontheclock.prediction.corpus import CorpusDraft
from ontheclock.transactions.past_drafts import PastResult, grade_past
from ontheclock.usage.features import Feature, counts_as
from ontheclock.waivers.past_seasons import PastSeason, PastSeasons

log = logging.getLogger(__name__)

router = APIRouter(
    prefix="/api/v1",
    tags=["draft-report"],
    dependencies=[Depends(require_token), Depends(limit_client)],
)

NOT_READ = "Past seasons' stats haven't been read from Sleeper yet. Try again later."
KEEP_SECONDS = 3600.0
MAX_KEPT = 50


class PastPick(DomainModel):
    pick_no: int
    round: int
    """In an auction, by price."""
    team: int
    """The drafting team's column that season."""
    player_id: str
    name: str
    position: str | None
    club: str | None
    keeper: bool
    amount: int | None
    points: float | None
    games: int
    rank: int | None
    """His place among his position that season."""
    over: float
    """Points over what his slot returned across that draft."""
    unrated: bool


class PastDraft(DomainModel):
    season: str
    kind: Literal["snake", "auction"]
    teams: int
    team_names: dict[str, str] = Field(default_factory=dict)
    """Column (as text) to the manager's name now; missing = a former manager."""
    my_team: int | None = None
    picks: list[PastPick]


class PastDrafts(DomainModel):
    seasons: list[PastDraft] = Field(default_factory=list)
    """Newest first."""
    notes: list[str] = Field(default_factory=list)
    """Why a season is missing."""
    closed: str | None = None
    """Why there is nothing to show."""


def _pick(result: PastResult) -> PastPick:
    pick = result.pick
    return PastPick(
        pick_no=pick.pick_no,
        round=result.round,
        team=pick.team,
        player_id=pick.player_id,
        name=pick.name or "Unknown player",
        position=None if pick.position is None else pick.position.value,
        club=result.club,
        keeper=pick.is_keeper,
        amount=pick.amount,
        points=result.points,
        games=result.games,
        rank=result.rank,
        over=result.over,
        unrated=result.unrated,
    )


def past_drafts(
    history: LeagueHistory,
    seasons: Sequence[PastSeason],
    names: dict[str, str],
    me: str | None,
) -> PastDrafts:
    """``names``: by Sleeper user id, the managers in the league now. ``me``: the asker's."""
    held = {season.year: season for season in seasons}
    over = max(held) if held else 0
    out: list[PastDraft] = []
    notes = list(history.notes)
    for draft in history.drafts:
        year = int(draft.season) if draft.season.isdecimal() else 0
        if year > over:
            continue  # still being played
        if year not in held:
            notes.append(f"{draft.season}: the season's stats aren't held")
            continue
        out.append(_draft(draft, held[year], names, me))
    return PastDrafts(seasons=out, notes=notes)


def _draft(
    draft: CorpusDraft, season: PastSeason, names: dict[str, str], me: str | None
) -> PastDraft:
    managers = draft.team_managers
    return PastDraft(
        season=draft.season,
        kind="auction" if draft.draft_type.value == "auction" else "snake",
        teams=draft.teams,
        team_names={str(slot): names[who] for slot, who in managers.items() if who in names},
        my_team=next((slot for slot, who in managers.items() if me and who == me), None),
        picks=[_pick(r) for r in grade_past(draft, season)],
    )


async def _history(request: Request, client: SleeperClient, league_id: str) -> LeagueHistory:
    """Kept in memory only: it holds Sleeper user ids."""
    kept: dict[str, tuple[float, LeagueHistory]] = getattr(request.app.state, "past_drafts", {})
    request.app.state.past_drafts = kept
    found = kept.get(league_id)
    if found is not None and time.monotonic() - found[0] < KEEP_SECONDS:
        return found[1]
    history = await load_league_history(
        client, league_id, max_seasons=MAX_SEASONS, include_own=True
    )
    kept.pop(league_id, None)
    while len(kept) >= MAX_KEPT:
        kept.pop(next(iter(kept)))
    kept[league_id] = (time.monotonic(), history)
    return history


async def _names(client: SleeperClient, league_id: str) -> dict[str, str]:
    users = {u.user_id: u for u in await client.get_league_users(league_id)}
    names: dict[str, str] = {}
    for roster in await client.get_league_rosters(league_id):
        user = users.get(roster.owner_id or "")
        if user is None:
            continue
        team = None if user.metadata is None else user.metadata.team_name
        if name := team or user.display_name or user.username:
            names[user.user_id] = name
    return names


async def _my_id(client: SleeperClient, user: str | None) -> str | None:
    if not user:
        return None
    try:
        return (await client.get_user(user)).user_id
    except Exception as exc:  # a board without "(you)" beats no board
        log.info("a person's account wasn't found (%s)", type(exc).__name__)
        return None


@router.get(
    "/sleeper/leagues/{league_id}/past-drafts",
    response_model=PastDrafts,
    dependencies=[Depends(league_place)],
)
@counts_as(Feature.DRAFT_REPORT)
async def sleeper_past_drafts(
    request: Request,
    league_id: Annotated[str, Path(pattern=r"^\d{1,25}$")],
    user: MyUser = None,
) -> PastDrafts:
    client: SleeperClient = request.app.state.sleeper_client
    store: PastSeasons = request.app.state.past_seasons
    seasons = store.held()
    if not seasons:
        return PastDrafts(closed=NOT_READ)
    try:
        names = await _names(client, league_id)
        history = await _history(request, client, league_id)
        me = await _my_id(client, user)
    except NotFoundError as exc:
        raise HTTPException(status_code=404, detail="No such Sleeper league") from exc
    except UnexpectedPayloadError as exc:
        raise HTTPException(status_code=502, detail="Unexpected data from Sleeper") from exc
    except PlatformUnavailableError as exc:
        raise HTTPException(status_code=503, detail="Sleeper is unavailable") from exc
    return await turns_of(request.app).run(
        _caller_key(request), past_drafts, history, seasons, names, me
    )
