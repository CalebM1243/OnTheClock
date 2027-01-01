"""Setting an ESPN lineup from a phone (issue #2011): the person says yes on the phone, and
the browser extension on their computer comes for the order and makes the change, through
every step of :mod:`ontheclock.api.lineup_orders`.

1. ``GET /espn/lineup-computer``: whether a computer that could do it has asked for work
   lately. The page says so before the yes.
2. ``POST .../orders/{order}/send``: the yes. The order now waits, 15 minutes at most and
   never past two minutes before the first kickoff of a player in it.
3. ``POST /espn/lineup-orders/next``: a computer asks for work. It gets one order and the
   secret that lets it, and no other computer, start and end that order.
4. ``POST .../orders/{order}/cancel``: the person takes back one that hasn't started.

Every time is the server's own: a computer's clock decides nothing. :func:`watching` tells
the person's phones when an order from a phone failed.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import time
from collections.abc import AsyncIterator, Iterable
from datetime import UTC, datetime, timedelta
from typing import Annotated

from fastapi import APIRouter, Depends, FastAPI, HTTPException, Request
from pydantic import Field

from ontheclock.account_data import forget_if_deleted
from ontheclock.adapters.espn.mapping import defense_team, nfl_team
from ontheclock.alerts_push import kept_messages
from ontheclock.alerts_push.webpush import Delivery
from ontheclock.api import alerts
from ontheclock.api.lineup_orders import (
    OrderId,
    OrderOut,
    Orders,
    Taker,
    get_orders_of,
    mine,
    must_have_agreed,
    notice_out,
    order_out,
    require_phone_switch,
    require_switch,
)
from ontheclock.api.security import limit_client, require_token
from ontheclock.api.waivers import (
    EspnLeagueId,
    _caller_account,
    _caller_key,
    game_lines_of,
    get_espn_store_of,
)
from ontheclock.domain.models import DomainModel
from ontheclock.league_copies import Kind, restored
from ontheclock.lineup_orders import KeptOrder, OrderStateError, Reason
from ontheclock.usage.features import ON_THE_WAY, UPLOAD, Feature, counts_as, not_counted
from ontheclock.waivers.matchup import GameLines

log = logging.getLogger(__name__)

SEEN_SECONDS = 600.0
"""A computer that hasn't asked for this long is taken to be off or asleep."""
OFTEN, SELDOM = 60, 300
"""Seconds between two asks of a computer: while an order may come, and otherwise."""
GAME_NEAR = timedelta(hours=3)
WANTED_SECONDS = 600.0
"""How long after someone looked at the page on a phone an order may still come."""
MAX_LEAGUES = 20
CHECK_SECONDS = 15.0
"""How often failed orders are looked for."""
ALERT_SECONDS = 3600
"""How long a push service may hold the message."""


router = APIRouter(
    prefix="/api/v1",
    tags=["lineup"],
    dependencies=[
        Depends(require_token),
        Depends(limit_client),
        Depends(require_switch),
        Depends(require_phone_switch),
    ],
)


class ComputerOut(DomainModel):
    here: bool
    """A computer asked for work in the last ten minutes."""
    seen_seconds: int | None = None
    """How long ago one last did; ``None``: never."""
    every: int
    """Seconds between its asks now: the longest an order waits before it is picked up."""


class NextIn(DomainModel):
    leagues: Annotated[
        list[Annotated[str, Field(pattern=r"^\d{1,12}$")]], Field(max_length=MAX_LEAGUES)
    ]
    """The ESPN leagues this computer can change."""


class NextOrderOut(DomainModel):
    id: str
    league_id: str
    taker: Taker


class NextOut(DomainModel):
    order: NextOrderOut | None = None
    again: int
    """Seconds until it should ask again."""


def _wanted(app: FastAPI) -> dict[str, float]:
    """When each account last looked at the page on a phone. Lost at a restart, which only
    makes one pick-up slower."""
    found: dict[str, float] | None = getattr(app.state, "phone_orders_wanted", None)
    if found is None:
        found = app.state.phone_orders_wanted = {}
    return found


def _want(app: FastAPI, account: str) -> None:
    wanted = _wanted(app)
    now = time.monotonic()
    for key in [k for k, at in wanted.items() if now - at > WANTED_SECONDS]:
        del wanted[key]
    wanted[account] = now


def _is_wanted(app: FastAPI, account: str) -> bool:
    at = _wanted(app).get(account)
    return at is not None and time.monotonic() - at <= WANTED_SECONDS


async def _game_near(app: FastAPI) -> bool:
    """A game starts within three hours. Worked out once a minute for everybody."""
    now = time.monotonic()
    kept: tuple[float, bool] | None = getattr(app.state, "phone_orders_near", None)
    if kept is not None and now - kept[0] < OFTEN:
        return kept[1]
    slate = await game_lines_of(app).upcoming()
    today = datetime.now(UTC)
    starts = () if slate is None else slate.kickoffs.values()
    near = any(timedelta(0) <= at - today <= GAME_NEAR for at in starts)
    app.state.phone_orders_near = (now, near)
    return near


async def _every(app: FastAPI, account: str) -> int:
    if _is_wanted(app, account) or await _game_near(app):
        return OFTEN
    waits = await asyncio.to_thread(get_orders_of(app).waits, account)
    return OFTEN if waits else SELDOM


@router.get("/espn/lineup-computer", response_model=ComputerOut)
@not_counted(ON_THE_WAY)
async def lineup_computer(request: Request, orders: Orders) -> ComputerOut:
    account = _caller_key(request)
    # What a computer does until it has heard of this look.
    every = await _every(request.app, account)
    _want(request.app, account)
    seen = await asyncio.to_thread(orders.last_seen, account)
    ago = None if seen is None else max(0.0, orders.now - seen)
    return ComputerOut(
        here=ago is not None and ago <= SEEN_SECONDS,
        seen_seconds=None if ago is None else round(ago),
        every=every,
    )


async def _first_kickoff(app: FastAPI, account: str, order: KeptOrder) -> float | None:
    """Of the players who move. ``None``: no game of theirs is known; ESPN itself still
    refuses a player whose game has started."""
    kept = get_espn_store_of(app).get(account, order.league_id)
    if kept is None or kept.snapshot is None:
        return None
    moved = {m.player_id for m in order.moves}
    teams = {
        defense_team(p.id) or nfl_team(p.pro_team_id)
        for p in kept.snapshot.players
        if p.id in moved
    }
    lines: GameLines = game_lines_of(app)
    week = await lines.week(order.season, order.week)
    games = [] if week is None else [week.games[t] for t in teams if t and t in week.games]
    return min((g.kickoff.timestamp() for g in games if not g.postponed), default=None)


@router.post(
    "/espn/leagues/{league_id}/lineup/orders/{order_id}/send",
    response_model=OrderOut,
    dependencies=[restored(Kind.WAIVERS)],
)
@counts_as(Feature.LINEUP)
async def send_order(
    request: Request, league_id: EspnLeagueId, order_id: OrderId, orders: Orders
) -> OrderOut:
    must_have_agreed(request, orders)
    account = _caller_key(request)
    order = mine(orders, request, league_id, order_id)
    kickoff = await _first_kickoff(request.app, account, order)
    try:
        sent = await asyncio.to_thread(orders.send, account, order_id, kickoff)
    except OrderStateError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    await forget_if_deleted(request.app, _caller_account(request))
    return order_out(sent, orders.now)


@router.post("/espn/leagues/{league_id}/lineup/orders/{order_id}/cancel", response_model=OrderOut)
@not_counted(ON_THE_WAY)
async def cancel_order(
    request: Request, league_id: EspnLeagueId, order_id: OrderId, orders: Orders
) -> OrderOut:
    mine(orders, request, league_id, order_id)
    try:
        ended = await asyncio.to_thread(orders.cancel, _caller_key(request), order_id)
    except OrderStateError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    return order_out(ended, orders.now)


@router.post("/espn/lineup-orders/next", response_model=NextOut)
@not_counted(UPLOAD)
async def next_order(request: Request, body: NextIn, orders: Orders) -> NextOut:
    account = _caller_key(request)
    # Seen also before the note is agreed to, so the page knows by the time it is.
    await asyncio.to_thread(orders.computer_seen, account)
    agreed = notice_out(request, orders).agreed
    leagues = frozenset(body.leagues) if agreed else frozenset[str]()
    taken = await asyncio.to_thread(orders.take, account, leagues)
    await forget_if_deleted(request.app, _caller_account(request))
    order = (
        None
        if taken is None or taken.taker is None
        else NextOrderOut(id=taken.id, league_id=taken.league_id, taker=taken.taker)
    )
    return NextOut(order=order, again=await _every(request.app, account))


# ------------------------------------------------------------------ telling about a failure

WHY: dict[Reason, str] = {
    "no_computer": "Your computer didn't pick it up in time.",
    "changed": "Your team on ESPN had changed.",
    "started": "A game had already started.",
    "not_yours": "Your computer hasn't opened this league on ESPN.",
    "signed_out": "Your computer is signed out of ESPN.",
    "no_answer": "ESPN didn't answer.",
    "refused": "ESPN said no to the moves.",
    "late": "Your computer didn't finish in time.",
}


def failure_message(failed: Iterable[KeptOrder], now: float) -> dict[str, object]:
    """One message for everything of one account that failed at once."""
    orders = list(failed)
    many = len(orders) > 1
    lineups = f"{len(orders)} ESPN lineups" if many else "ESPN lineup"
    if any(order.state == "unknown" for order in orders):
        title = f"Check your {lineups}"
        body = "We can't tell whether ESPN took the change. Look on ESPN before kickoff."
    else:
        title = f"Your {lineups} {'were' if many else 'was'}n't set"
        whys = {WHY.get(o.reason, "") for o in orders if o.reason is not None}
        why = whys.pop() if len(whys) == 1 else ""
        body = f"{why} Set {'them' if many else 'it'} on ESPN before kickoff.".strip()
    url = "/app/league/" if many else f"/app/league/#lineup/espn/{orders[0].league_id}"
    return {
        "title": title,
        "body": body,
        "url": url,
        "tag": f"lineup-order-{orders[0].id[:12]}",
        "until": int(now) + ALERT_SECONDS,
    }


async def _tell(app: FastAPI, account: int, orders: list[KeptOrder]) -> None:
    ready: alerts.Alerts | None = getattr(app.state, "alerts", None)
    if ready is None:
        return
    message = failure_message(orders, time.time())
    payload = json.dumps(message, ensure_ascii=False).encode()
    outcomes = []
    for device in await asyncio.to_thread(ready.store.devices, account):
        outcome = await ready.sender.send(device, payload, ttl=ALERT_SECONDS)
        outcomes.append(outcome)
        if outcome is Delivery.GONE:
            await asyncio.to_thread(ready.store.drop_gone, account, device.endpoint)
    if outcomes:
        await kept_messages.keep(
            ready.store,
            account,
            message,
            sent=Delivery.SENT in outcomes,
            about=[str(message["tag"])],
            yahoo=False,
        )


async def tell_failed(app: FastAPI) -> None:
    """Send what failed since the last look. An order is told about once, also when the
    message doesn't get through: the page says it too."""
    found: dict[int, list[KeptOrder]] = {}
    for key, order in await asyncio.to_thread(get_orders_of(app).failed):
        number = key.removeprefix("account:")
        if number != key and number.isdecimal():
            found.setdefault(int(number), []).append(order)
    for account, orders in found.items():
        try:
            await _tell(app, account, orders)
        except Exception:  # one person's phone never holds back the next one's
            log.exception("phone orders: a failure wasn't told")


@contextlib.asynccontextmanager
async def watching(app: FastAPI) -> AsyncIterator[None]:
    """Runs :func:`tell_failed` every few seconds while open."""

    async def run() -> None:
        while True:
            await asyncio.sleep(CHECK_SECONDS)
            try:
                await tell_failed(app)
            except Exception:
                log.exception("phone orders: a look for failures failed")

    task = asyncio.create_task(run(), name="phone-orders")
    try:
        yield
    finally:
        task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await task
