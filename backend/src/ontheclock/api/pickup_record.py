"""Keeping which pickups the Waivers answer told a person to make for their own team
(issue #2184). The answer is sent first, so nobody waits for this and nothing in it
changes. As for the lineup advice (:mod:`ontheclock.api.advice_record`), only a person's
own team is kept."""

from __future__ import annotations

import asyncio
import logging
from datetime import datetime
from typing import TYPE_CHECKING

from fastapi import BackgroundTasks, FastAPI, Request

from ontheclock.account_data import forget_if_deleted
from ontheclock.api.own_team import kept_under, own_sleeper_team
from ontheclock.api.security import Caller
from ontheclock.lineups.record import Man
from ontheclock.waivers.record import PICKUPS, Pickup, Seen
from ontheclock.waivers.record_store import PickupStore

if TYPE_CHECKING:
    from ontheclock.api.waivers import WaiverAdvice, WaiverPlayer

log = logging.getLogger(__name__)


def get_pickups_of(app: FastAPI) -> PickupStore:
    store: PickupStore | None = getattr(app.state, "pickup_record", None)
    if store is None:
        store = app.state.pickup_record = PickupStore(None)
    return store


def _man(player: WaiverPlayer) -> Man:
    return Man(player.player_id, player.name, player.position, player.team)


def _seen(out: WaiverAdvice, team_id: str) -> Seen:
    """What is kept of ``out``: the first moves, the team, and when claims run."""
    runs = [move.claim_runs for move in out.moves if move.claim_runs is not None]
    return Seen(
        team_id=team_id,
        roster=tuple(p.player_id for p in out.roster),
        pickups=tuple(
            Pickup(
                add=_man(move.add),
                drop=None if move.drop is None else _man(move.drop),
                gain=move.gain,
                bid=move.bid,
            )
            for move in out.moves[:PICKUPS]
        ),
        runs=min(runs, default=None),
    )


async def _keep(
    request: Request,
    platform: str,
    league_id: str,
    team_id: str,
    out: WaiverAdvice,
    now: datetime,
    user: str | None,
) -> None:
    caller = getattr(request.state, "caller", None)
    if not isinstance(caller, Caller) or out.season is None or out.adds_off:
        return
    account = caller.account
    try:
        if (
            user is not None
            and account is not None
            and not await own_sleeper_team(request, account.id, user)
        ):
            return
        store = get_pickups_of(request.app)
        await asyncio.to_thread(
            store.keep,
            kept_under(caller),
            platform,
            league_id,
            out.season,
            out.week,
            _seen(out, team_id),
            now,
            now.date(),
        )
        await forget_if_deleted(request.app, account)
    except Exception as exc:
        # The answer is already sent; a full disk or a slow read must not fail anything.
        log.warning("advised pickups weren't kept (%s)", type(exc).__name__)


def keep_pickups_after(
    request: Request,
    background: BackgroundTasks,
    platform: str,
    league_id: str,
    team_id: str,
    out: WaiverAdvice,
    now: datetime,
    user: str | None = None,
) -> None:
    """Keep ``out``'s pickups once it has been sent. ``user``: the Sleeper name asked for."""
    background.add_task(_keep, request, platform, league_id, team_id, out, now, user)
