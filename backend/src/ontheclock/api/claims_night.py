"""The whole league's waiver results (issue #2203, Sleeper only). Read-only.

``GET /api/v1/sleeper/leagues/{league_id}/claims?week=``. Teams are this season's team
numbers; the only names are the ones managers gave their teams. Sleeper sends ESPN no
failed claims, so there is no ESPN route.
"""

from __future__ import annotations

import asyncio
from collections.abc import Mapping
from datetime import datetime
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Path, Query, Request
from pydantic import Field

from ontheclock.adapters.errors import (
    NotFoundError,
    PlatformUnavailableError,
    UnexpectedPayloadError,
)
from ontheclock.adapters.sleeper import SleeperClient
from ontheclock.adapters.sleeper.seasons import obj
from ontheclock.adapters.sleeper.team_names import read_team_names
from ontheclock.api.claim_results import ClaimPlayerOut
from ontheclock.api.listed import listed_players, with_names
from ontheclock.api.my_team import MyUser, sleeper_my_team
from ontheclock.api.security import limit_client, require_token
from ontheclock.api.waivers import league_place
from ontheclock.domain.models import DomainModel
from ontheclock.inseason.seasons import finite_numbers
from ontheclock.usage.features import Feature, counts_as
from ontheclock.waivers import claims_night
from ontheclock.waivers.service import budget_left_of

router = APIRouter(
    prefix="/api/v1",
    tags=["claims"],
    dependencies=[Depends(require_token), Depends(limit_client)],
)

LAST_WEEK = 18


class OtherBidOut(DomainModel):
    team: int
    bid: int | None
    reason: str
    """"outbid", "order" (the order in line decided) or "other"."""
    note: str | None = None
    """Sleeper's own reason, for "other"."""


class ClaimedOut(DomainModel):
    player: ClaimPlayerOut
    winner: int | None
    bid: int | None
    dropped: ClaimPlayerOut | None
    others: list[OtherBidOut]
    would_have_won: int | None = None
    """Your claim lost: the bid that would have beaten the winner's."""


class TeamMoneyOut(DomainModel):
    team: int
    left: int


class ClaimRunOut(DomainModel):
    ran_at: datetime
    players: list[ClaimedOut]
    money: list[TeamMoneyOut] = Field(default_factory=list)
    """Each team's money after this run, most first; empty in a league without bids."""


class ClaimsNightOut(DomainModel):
    week: int
    current_week: int
    bids: bool
    runs: list[ClaimRunOut]
    """Newest first; empty when the week had none."""
    my_team: int | None = None
    team_names: dict[str, str] = Field(default_factory=dict)


def _player(player_id: str) -> ClaimPlayerOut:
    """His id for a name; :func:`with_names` puts the listed one in its place."""
    return ClaimPlayerOut(player_id=player_id, name=player_id, position=None, team=None)


def current_week(league: Mapping[str, Any], state: Mapping[str, Any]) -> int:
    """The week whose claims are the newest. 409 before the league has drafted."""
    if league.get("status") in ("pre_draft", "drafting"):
        raise HTTPException(status_code=409, detail="no week of this league has been played yet")
    week = state.get("week")
    running = str(state.get("season")) == str(league.get("season"))
    if running and state.get("season_type") == "regular" and type(week) is int:
        return min(max(week, 1), LAST_WEEK)
    last = obj(league.get("settings")).get("last_scored_leg")
    return last if type(last) is int and 1 <= last <= LAST_WEEK else LAST_WEEK


async def _week(client: SleeperClient, league_id: str, week: int) -> list[object]:
    found = await client.get_raw(f"/league/{league_id}/transactions/{week}")
    if not isinstance(found, list):
        raise UnexpectedPayloadError("a week's moves are not a list")
    return found


async def _read(
    client: SleeperClient, league_id: str, asked: int | None
) -> tuple[dict[str, Any], list[Any], int, int, list[object]]:
    """The league, its rosters, the week shown, the current week, and that week's moves."""
    league, rosters, state = await asyncio.gather(
        client.get_raw(f"/league/{league_id}"),
        client.get_raw(f"/league/{league_id}/rosters"),
        client.get_raw_nfl_state(),
    )
    if not isinstance(league, dict) or not isinstance(rosters, list):
        raise NotFoundError("no such league")
    current = current_week(league, obj(state))
    week = min(asked or current, current)
    moves = await _week(client, league_id, week)
    # Before this week's run, the newest results are last week's.
    bids = obj(league.get("settings")).get("waiver_type") == 2
    if asked is None and week > 1 and not claims_night.runs_of(moves, bids=bids):
        week -= 1
        moves = await _week(client, league_id, week)
    return league, rosters, week, current, moves


def _money(league: Mapping[str, Any], rosters: list[Any]) -> dict[int, int]:
    settings = finite_numbers(league.get("settings"))
    found: dict[int, int] = {}
    for roster in map(obj, rosters):
        team = roster.get("roster_id")
        left = budget_left_of(settings, obj(roster.get("settings")))
        if type(team) is int and left is not None:
            found[team] = left
    return found


def _run(run: claims_night.Run, money: dict[int, int], mine: int | None) -> ClaimRunOut:
    players = []
    for claimed in run.players:
        need = None
        if mine is not None:
            need = claims_night.would_have_won(claimed, mine, money.get(mine))
        players.append(
            ClaimedOut(
                player=_player(claimed.player_id),
                winner=claimed.winner,
                bid=claimed.bid,
                dropped=None if claimed.dropped is None else _player(claimed.dropped),
                others=[
                    OtherBidOut(team=b.team, bid=b.bid, reason=b.reason, note=b.note)
                    for b in claimed.others
                ],
                would_have_won=need,
            )
        )
    ordered = sorted(money.items(), key=lambda m: (-m[1], m[0]))
    return ClaimRunOut(
        ran_at=run.ran_at,
        players=players,
        money=[TeamMoneyOut(team=team, left=left) for team, left in ordered],
    )


async def _night(
    request: Request, league_id: str, asked: int | None, user: str | None
) -> ClaimsNightOut:
    client: SleeperClient = request.app.state.sleeper_client
    league, rosters, week, current, moves = await _read(client, league_id, asked)
    bids = obj(league.get("settings")).get("waiver_type") == 2
    runs = claims_night.runs_of(moves, bids=bids)
    now = _money(league, rosters) if bids and runs else {}
    later = list(moves)
    if now:
        for number in range(week + 1, current + 1):
            later += await _week(client, league_id, number)
    mine = await sleeper_my_team(client, league_id, user)
    names = await read_team_names(client, league_id, rosters)
    return ClaimsNightOut(
        week=week,
        current_week=current,
        bids=bids,
        runs=[_run(r, claims_night.money_after(now, later, r.ran_at), mine) for r in runs],
        my_team=mine,
        team_names={str(t): n for t, n in names.items()},
    )


@router.get(
    "/sleeper/leagues/{league_id}/claims",
    response_model=ClaimsNightOut,
    dependencies=[Depends(league_place)],
)
@counts_as(Feature.WAIVERS)
async def sleeper_claims(
    league_id: Annotated[str, Path(pattern=r"^\d{1,25}$")],
    request: Request,
    week: Annotated[int | None, Query(ge=1, le=LAST_WEEK)] = None,
    user: MyUser = None,
) -> ClaimsNightOut:
    try:
        out = await _night(request, league_id, week, user)
    except NotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except UnexpectedPayloadError as exc:
        raise HTTPException(status_code=502, detail="Unexpected data from Sleeper") from exc
    except PlatformUnavailableError as exc:
        raise HTTPException(status_code=503, detail="Sleeper is unavailable") from exc
    return with_names(out, listed_players(request.app))
