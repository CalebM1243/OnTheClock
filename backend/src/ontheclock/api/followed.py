"""The players a person follows in a league (issue #1980), and where each one stands.

``GET``, ``PUT`` and ``DELETE /api/v1/{sleeper|espn}/leagues/{league_id}/followed``
(``/{player_id}`` for the last two; a Sleeper ``GET`` and ``PUT`` take ``user=``).

``GET`` answers with what the Waivers page would say of each
(:func:`ontheclock.waivers.swap.look`): no number of its own. A followed player now on
your team leaves the list."""

from __future__ import annotations

import asyncio
from collections.abc import Mapping
from datetime import datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, FastAPI, HTTPException, Request
from pydantic import Field

from ontheclock.account_data import forget_if_deleted
from ontheclock.api import swap as swap_api
from ontheclock.api.player import PlayerId
from ontheclock.api.security import limit_client, require_token
from ontheclock.api.turns import turns_of
from ontheclock.api.waivers import (
    OMITTED,
    AddState,
    EspnLeagueId,
    Lines,
    WaiverPlayer,
    _caller_account,
    _caller_key,
    _espn_claim_runs,
    get_waivers,
    league_place,
    waiver_player,
)
from ontheclock.domain.models import DomainModel
from ontheclock.followed import Followed, FollowLimitError, FollowStore
from ontheclock.league_copies import Kind, restored
from ontheclock.usage.features import Feature, counts_as
from ontheclock.waivers.service import WaiverService
from ontheclock.waivers.swap import Context, look
from ontheclock.waivers.swap_sleeper import SwapReads

router = APIRouter(
    prefix="/api/v1",
    tags=["waivers"],
    dependencies=[Depends(require_token), Depends(limit_client)],
)

Platform = Literal["sleeper", "espn"]


class FollowedPlayer(DomainModel):
    player: WaiverPlayer
    """For one who isn't :attr:`listed`, his name, position and team as last known, and
    zeros that mean nothing."""
    listed: bool
    """He is in this league's player list."""
    status: Literal["free", "taken"] | None
    """``None`` when not listed. (One on your own team isn't followed any more.)"""
    owner: str | None
    """The team that has him, by the name its manager gave it."""
    addable: AddState | None
    claim_runs: datetime | None = Field(
        default=None, exclude_if=lambda v: v is None, json_schema_extra=OMITTED
    )
    """When a claim for him runs; left out when he needs none, or it isn't sure."""
    this_week: float | None
    """Expected points this week (0 on a bye or ruled out)."""
    ahead: float | None
    """The same over the ``weeks`` of the answer."""


class FollowedAnswer(DomainModel):
    week: int | None
    weeks: int | None
    """How many weeks ``ahead`` counts, this one included; ``None``, with ``week``, when
    nobody is followed (the league isn't read then)."""
    players: list[FollowedPlayer]
    """In the order they were followed."""
    projections_at: datetime | None


def get_followed_of(app: FastAPI) -> FollowStore:
    store: FollowStore | None = getattr(app.state, "followed", None)
    if store is None:
        store = app.state.followed = FollowStore(None)
    return store


def get_followed(request: Request) -> FollowStore:
    return get_followed_of(request.app)


Store = Annotated[FollowStore, Depends(get_followed)]


def _row(context: Context, followed: Followed) -> tuple[FollowedPlayer, int | None]:
    """One followed player, and how many weeks his ``ahead`` counts."""
    player = context.players.get(followed.player_id)
    if player is None:
        return (
            FollowedPlayer(
                player=WaiverPlayer(
                    player_id=followed.player_id,
                    name=followed.name,
                    position=followed.position,
                    team=followed.team,
                    injury=None,
                    projected=0.0,
                    per_game=0.0,
                ),
                listed=False,
                status=None,
                owner=None,
                addable=None,
                this_week=None,
                ahead=None,
            ),
            None,
        )
    seen = look(context, player)
    points = [p for _, p in seen.weeks]
    row = FollowedPlayer(
        player=waiver_player(seen.player),
        listed=True,
        status="taken" if seen.status == "taken" else "free",
        owner=seen.owner,
        addable=None if seen.addable is None else seen.addable.value,
        this_week=round(points[0], 1) if points else 0.0,
        ahead=round(sum(points), 1),
    )
    return row, len(points)


def _answer(context: Context, followed: list[Followed]) -> FollowedAnswer:
    rows = [_row(context, one) for one in followed]
    weeks = next((count for _, count in rows if count is not None), None)
    return FollowedAnswer(
        week=context.view.week,
        weeks=weeks,
        players=[row for row, _ in rows],
        projections_at=context.read_at,
    )


async def _kept(
    request: Request, store: FollowStore, platform: Platform, league: str
) -> list[Followed]:
    return await asyncio.to_thread(store.all, _caller_key(request), platform, league)


_NOBODY = FollowedAnswer(week=None, weeks=None, players=[], projections_at=None)


async def _listed(
    request: Request,
    store: FollowStore,
    platform: Platform,
    league_id: str,
    followed: list[Followed],
    context: Context,
) -> FollowedAnswer:
    """The answer for ``followed``, those now on your team dropped from the list first."""
    mine = [one for one in followed if one.player_id in context.mine]
    for one in mine:
        await asyncio.to_thread(
            store.remove, _caller_key(request), platform, league_id, one.player_id
        )
    others = [one for one in followed if one.player_id not in context.mine]
    return await turns_of(request.app).run(_caller_key(request), _answer, context, others)


def _claimed(answer: FollowedAnswer) -> dict[str, str | None]:
    """Who of them can only be claimed, by the NFL team he plays for."""
    return {
        row.player.player_id: row.player.team for row in answer.players if row.addable == "claim"
    }


def _with_claim_runs(answer: FollowedAnswer, runs: Mapping[str, datetime]) -> FollowedAnswer:
    players = [
        row.model_copy(update={"claim_runs": runs.get(row.player.player_id)})
        if row.addable == "claim"
        else row
        for row in answer.players
    ]
    return answer.model_copy(update={"players": players})


async def _follow(
    request: Request,
    store: FollowStore,
    platform: Platform,
    league_id: str,
    player_id: str,
    context: Context,
) -> None:
    player = context.players.get(player_id)
    if player is None:
        raise HTTPException(status_code=404, detail="No such player in this league's numbers.")
    followed = Followed(
        player_id,
        player.name,
        None if player.position is None else player.position.value,
        player.team,
    )
    try:
        await asyncio.to_thread(
            store.add,
            _caller_key(request),
            platform,
            league_id,
            followed,
            free=player_id not in context.mine and player_id not in context.owners,
        )
    except FollowLimitError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    # A request let in just before the account was deleted must not leave a row.
    await forget_if_deleted(request.app, _caller_account(request))


async def _unfollow(
    request: Request, store: FollowStore, platform: Platform, league_id: str, player_id: str
) -> None:
    await asyncio.to_thread(store.remove, _caller_key(request), platform, league_id, player_id)


@router.get(
    "/sleeper/leagues/{league_id}/followed",
    response_model=FollowedAnswer,
    dependencies=[Depends(league_place)],
)
@counts_as(Feature.WAIVERS)
async def sleeper_followed(
    request: Request,
    league_id: swap_api.SleeperLeagueId,
    user: swap_api.SleeperUser,
    service: Annotated[WaiverService, Depends(get_waivers)],
    lines: Lines,
    reads: Annotated[SwapReads, Depends(swap_api.get_swap_reads)],
    store: Store,
) -> FollowedAnswer:
    """The players you follow in this league, where each one is and what he is expected
    to score."""
    followed = await _kept(request, store, "sleeper", league_id)
    if not followed:
        return _NOBODY
    context = await swap_api._sleeper(request, league_id, user, service, lines, reads)
    answer = await _listed(request, store, "sleeper", league_id, followed, context)
    if context.season is not None:
        runs = await service.claim_runs_of(
            league_id, _claimed(answer), context.season, context.view.week, lines
        )
        answer = _with_claim_runs(answer, runs)
    return await swap_api._as_pages_print(request, service, league_id, context, lines, answer)


@router.put(
    "/sleeper/leagues/{league_id}/followed/{player_id}",
    status_code=204,
    dependencies=[Depends(league_place)],
)
@counts_as(Feature.WAIVERS)
async def sleeper_follow(
    request: Request,
    league_id: swap_api.SleeperLeagueId,
    player_id: PlayerId,
    user: swap_api.SleeperUser,
    service: Annotated[WaiverService, Depends(get_waivers)],
    lines: Lines,
    reads: Annotated[SwapReads, Depends(swap_api.get_swap_reads)],
    store: Store,
) -> None:
    """Follow a player of this league (at most 30 a league)."""
    context = await swap_api._sleeper(request, league_id, user, service, lines, reads)
    await _follow(request, store, "sleeper", league_id, player_id, context)


@router.delete(
    "/sleeper/leagues/{league_id}/followed/{player_id}",
    status_code=204,
    dependencies=[Depends(league_place)],
)
@counts_as(Feature.WAIVERS)
async def sleeper_unfollow(
    request: Request, league_id: swap_api.SleeperLeagueId, player_id: PlayerId, store: Store
) -> None:
    """Stop following him."""
    await _unfollow(request, store, "sleeper", league_id, player_id)


@router.get(
    "/espn/leagues/{league_id}/followed",
    response_model=FollowedAnswer,
    dependencies=[restored(Kind.WAIVERS)],
)
@counts_as(Feature.WAIVERS)
async def espn_followed(
    request: Request, league_id: EspnLeagueId, lines: Lines, store: Store
) -> FollowedAnswer:
    """As :func:`sleeper_followed`, for a league the extension read on ESPN."""
    followed = await _kept(request, store, "espn", league_id)
    if not followed:
        await swap_api._espn_kept(request, league_id)  # still a 404 for no league read
        return _NOBODY
    context = await swap_api._espn(request, league_id, lines)
    answer = await _listed(request, store, "espn", league_id, followed, context)
    _, snapshot = await swap_api._espn_kept(request, league_id)
    return _with_claim_runs(answer, _espn_claim_runs(snapshot, lines.now()))


@router.put(
    "/espn/leagues/{league_id}/followed/{player_id}",
    status_code=204,
    dependencies=[restored(Kind.WAIVERS)],
)
@counts_as(Feature.WAIVERS)
async def espn_follow(
    request: Request, league_id: EspnLeagueId, player_id: PlayerId, lines: Lines, store: Store
) -> None:
    """As :func:`sleeper_follow`, for a league the extension read on ESPN."""
    context = await swap_api._espn(request, league_id, lines)
    await _follow(request, store, "espn", league_id, player_id, context)


@router.delete("/espn/leagues/{league_id}/followed/{player_id}", status_code=204)
@counts_as(Feature.WAIVERS)
async def espn_unfollow(
    request: Request, league_id: EspnLeagueId, player_id: PlayerId, store: Store
) -> None:
    """Stop following him."""
    await _unfollow(request, store, "espn", league_id, player_id)
