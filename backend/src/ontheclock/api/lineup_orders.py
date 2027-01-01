"""Changing an ESPN lineup from the Lineup page (issue #2010), one tap at a time.

The server never talks to ESPN and never sees an ESPN sign-in. It keeps what the person
asked for and gives the extension in their browser leave to send it, once:

1. ``POST /espn/leagues/{league_id}/lineup/orders``: the page asks; the answer is what the
   confirmation lists.
2. ``GET .../orders/{order}``: the extension fetches the change itself, with its own
   sign-in, so a page can only name an order and never say what is in it.
3. ``POST .../orders/{order}/start``: leave to send, right before sending. Refused when the
   switch ``espn_lineup_write`` is off, the words weren't agreed to, or the order was used.
4. ``POST .../orders/{order}/result``: how it went.

From a phone the page's yes goes to the server instead and the person's computer comes for
it: ``api/phone_orders.py``.

The words shown before the first change are the operator's (``ONTHECLOCK_ESPN_LINEUP_NOTICE``).
Without them nobody can agree, and without an agreement to the current words nothing is sent.
"""

from __future__ import annotations

import asyncio
import hashlib
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, FastAPI, HTTPException, Path, Request
from pydantic import Field, model_validator

from ontheclock.account_data import forget_if_deleted
from ontheclock.adapters.espn.mapping import LINEUP_SLOTS
from ontheclock.api.security import limit_client, require_token
from ontheclock.api.waivers import (
    EspnLeagueId,
    _caller_account,
    _caller_key,
    get_espn_store_of,
    no_espn_read,
)
from ontheclock.domain.enums import RosterSlot
from ontheclock.domain.models import DomainModel
from ontheclock.features import ESPN_LINEUP_PHONE, ESPN_LINEUP_WRITE, feature_on
from ontheclock.league_copies import Kind, restored
from ontheclock.lineup_orders import (
    KeptOrder,
    LineupOrderStore,
    OrderMove,
    OrderStateError,
    Reason,
    State,
)
from ontheclock.lineups.espn_orders import (
    PLAYER_NUMBERS,
    Change,
    Move,
    OrderError,
    Step,
    change_of,
    undo_of,
)
from ontheclock.usage.features import ON_THE_WAY, UPLOAD, Feature, counts_as, not_counted

MAX_STEPS = 30


def require_switch(request: Request) -> None:
    if not feature_on(request, ESPN_LINEUP_WRITE):
        raise HTTPException(status_code=404, detail="Changing an ESPN lineup is switched off.")


def require_phone_switch(request: Request) -> None:
    if not feature_on(request, ESPN_LINEUP_PHONE):
        raise HTTPException(status_code=404, detail="Setting it from a phone is switched off.")


router = APIRouter(
    prefix="/api/v1",
    tags=["lineup"],
    dependencies=[Depends(require_token), Depends(limit_client), Depends(require_switch)],
)

OrderId = Annotated[str, Path(pattern=r"^[A-Za-z0-9_-]{32}$")]
PlayerNumber = Annotated[int, Field(ge=PLAYER_NUMBERS[0], le=PLAYER_NUMBERS[-1])]
MAX_NAME = 80


class StepIn(DomainModel):
    player: PlayerNumber
    slot: RosterSlot
    out: PlayerNumber | None = None
    """Who is in that spot when this step is reached; ``None``: it is empty."""


class OrderIn(DomainModel):
    week: Annotated[int, Field(ge=1, le=25)]
    steps: Annotated[list[StepIn], Field(max_length=MAX_STEPS)] = Field(default_factory=list)
    undo: Annotated[str, Field(pattern=r"^[A-Za-z0-9_-]{32}$")] | None = None
    """A change that was made, to put back; then there are no steps."""

    @model_validator(mode="after")
    def _one_of_the_two(self) -> OrderIn:
        if bool(self.steps) == (self.undo is not None):
            raise ValueError("either steps or a change to undo")
        return self


class MoveOut(DomainModel):
    player_id: int
    name: str
    from_slot: int
    """ESPN's own slot number, for the extension."""
    to_slot: int
    spot: RosterSlot
    """Where he goes, for the page (``BN``: the bench)."""


class OrderSpotOut(DomainModel):
    player_id: int
    slot: int


class OrderOut(DomainModel):
    id: str
    league_id: str
    season: int
    week: int
    team_id: int
    moves: list[MoveOut]
    before: list[OrderSpotOut]
    """Every player of the team and his spot, as the page showed it. The extension changes
    nothing unless ESPN says exactly the same."""
    state: State
    reason: Reason | None = None
    undoes: str | None = None
    seconds_left: int | None = None
    """Sent from a phone and not started yet: how long it still waits for a computer."""
    taken: bool = False
    """A computer came for it."""


Taker = Annotated[str, Field(pattern=r"^[A-Za-z0-9_-]{32}$")]


class StartIn(DomainModel):
    taker: Taker | None = None
    """What the computer got with an order sent from a phone: only it may go on."""


class ResultIn(StartIn):
    outcome: Literal["done", "refused", "unknown"]
    reason: Reason | None = None

    @model_validator(mode="after")
    def _done_has_no_reason(self) -> ResultIn:
        if (self.outcome == "done") != (self.reason is None):
            raise ValueError("a reason goes with every outcome but done")
        return self


class NoticeOut(DomainModel):
    text: str
    """Plain text, a blank line between paragraphs; empty: there are no words yet, so the
    button isn't shown."""
    version: str
    agreed: bool
    extensions: list[str]
    """The ids of our browser extension, for the page to ask whether one is there."""


class AgreeIn(DomainModel):
    version: Annotated[str, Field(min_length=1, max_length=64)]


def get_orders_of(app: FastAPI) -> LineupOrderStore:
    store: LineupOrderStore | None = getattr(app.state, "lineup_orders", None)
    if store is None:
        store = app.state.lineup_orders = LineupOrderStore(None)
    return store


def get_orders(request: Request) -> LineupOrderStore:
    return get_orders_of(request.app)


Orders = Annotated[LineupOrderStore, Depends(get_orders)]


def notice_out(request: Request, orders: LineupOrderStore) -> NoticeOut:
    text: str = request.app.state.settings.espn_lineup_notice.strip()
    # The version is the words themselves: changing them asks everyone again.
    version = hashlib.sha256(text.encode()).hexdigest()[:16] if text else ""
    agreed = orders.agreed(_caller_key(request))
    return NoticeOut(
        text=text,
        version=version,
        agreed=bool(text) and agreed is not None and agreed[0] == version,
        extensions=sorted(request.app.state.settings.extension_id_set),
    )


def must_have_agreed(request: Request, orders: LineupOrderStore) -> None:
    if not notice_out(request, orders).agreed:
        raise HTTPException(status_code=403, detail="Read and agree to the note first.")


def order_out(order: KeptOrder, now: float) -> OrderOut:
    waits = order.state == "waiting" and order.until is not None
    return OrderOut(
        id=order.id,
        league_id=order.league_id,
        season=order.season,
        week=order.week,
        team_id=order.team_id,
        moves=[
            MoveOut(
                player_id=m.player_id,
                name=m.name,
                from_slot=m.from_slot,
                to_slot=m.to_slot,
                spot=LINEUP_SLOTS.get(m.to_slot) or RosterSlot.BENCH,
            )
            for m in order.moves
        ],
        before=[OrderSpotOut(player_id=p, slot=s) for p, s in order.before.items()],
        state=order.state,
        reason=order.reason,
        undoes=order.undo_of,
        seconds_left=max(0, round((order.until or 0) - now)) if waits else None,
        taken=order.taker is not None,
    )


def mine(orders: LineupOrderStore, request: Request, league_id: str, order_id: str) -> KeptOrder:
    order = orders.get(_caller_key(request), order_id)
    if order is None or order.league_id != league_id:
        raise HTTPException(status_code=404, detail="No such change for this account.")
    return order


@router.get("/espn/lineup-notice", response_model=NoticeOut)
@not_counted(ON_THE_WAY)
def lineup_notice(request: Request, orders: Orders) -> NoticeOut:
    return notice_out(request, orders)


@router.put("/espn/lineup-notice", response_model=NoticeOut)
@not_counted(ON_THE_WAY)
async def agree_to_notice(request: Request, body: AgreeIn, orders: Orders) -> NoticeOut:
    now = notice_out(request, orders)
    if not now.text or body.version != now.version:
        raise HTTPException(status_code=409, detail="The note has changed. Read it again.")
    await asyncio.to_thread(orders.agree, _caller_key(request), now.version)
    # A request let in just before the account was deleted must not leave a row.
    await forget_if_deleted(request.app, _caller_account(request))
    return notice_out(request, orders)


@router.post(
    "/espn/leagues/{league_id}/lineup/orders",
    response_model=OrderOut,
    dependencies=[restored(Kind.WAIVERS)],
)
@counts_as(Feature.LINEUP)
async def order_lineup(
    request: Request, league_id: EspnLeagueId, body: OrderIn, orders: Orders
) -> OrderOut:
    must_have_agreed(request, orders)
    order = (
        await _asked(request, league_id, body)
        if body.undo is None
        else _undone(mine(orders, request, league_id, body.undo), body.week)
    )
    order = order.model_copy(update={"id": orders.new_id(), "made_at": orders.now})
    await asyncio.to_thread(orders.add, _caller_key(request), order)
    await forget_if_deleted(request.app, _caller_account(request))
    return order_out(order, orders.now)


async def _asked(request: Request, league_id: str, body: OrderIn) -> KeptOrder:
    kept = get_espn_store_of(request.app).get(_caller_key(request), league_id)
    if kept is None or kept.snapshot is None:
        raise await no_espn_read(request, league_id)
    snapshot = kept.snapshot
    if snapshot.period != body.week:
        raise HTTPException(status_code=409, detail="That week is over. Load the page again.")
    try:
        change = change_of(snapshot, [Step(s.player, s.slot, s.out) for s in body.steps])
    except OrderError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    names = {p.id: p.full_name for p in snapshot.players}
    return KeptOrder(
        id="",
        league_id=league_id,
        season=snapshot.season,
        week=snapshot.period,
        team_id=snapshot.team_id,
        made_at=0,
        before=change.before,
        moves=[
            OrderMove(
                player_id=m.player,
                name=names.get(m.player, str(m.player))[:MAX_NAME],
                from_slot=m.from_slot,
                to_slot=m.to_slot,
            )
            for m in change.moves
        ],
    )


def _undone(order: KeptOrder, week: int) -> KeptOrder:
    if order.state != "done" or order.week != week:
        raise HTTPException(status_code=409, detail="There is nothing to undo.")
    names = {m.player_id: m.name for m in order.moves}
    moves = tuple(Move(m.player_id, m.from_slot, m.to_slot) for m in order.moves)
    back = undo_of(Change(order.before, moves))
    return KeptOrder(
        id="",
        league_id=order.league_id,
        season=order.season,
        week=order.week,
        team_id=order.team_id,
        made_at=0,
        before=back.before,
        moves=[
            OrderMove(
                player_id=m.player,
                name=names[m.player],
                from_slot=m.from_slot,
                to_slot=m.to_slot,
            )
            for m in back.moves
        ],
        undo_of=order.id,
    )


@router.get("/espn/leagues/{league_id}/lineup/orders/{order_id}", response_model=OrderOut)
@not_counted(ON_THE_WAY)
def lineup_order(
    request: Request, league_id: EspnLeagueId, order_id: OrderId, orders: Orders
) -> OrderOut:
    return order_out(mine(orders, request, league_id, order_id), orders.now)


@router.post("/espn/leagues/{league_id}/lineup/orders/{order_id}/start", response_model=OrderOut)
@not_counted(UPLOAD)
async def start_order(
    request: Request,
    league_id: EspnLeagueId,
    order_id: OrderId,
    orders: Orders,
    body: StartIn | None = None,
) -> OrderOut:
    must_have_agreed(request, orders)
    mine(orders, request, league_id, order_id)
    taker = None if body is None else body.taker
    if taker is not None:  # sent from a phone: its own switch stops it too
        require_phone_switch(request)
    try:
        started = await asyncio.to_thread(orders.start, _caller_key(request), order_id, taker)
    except OrderStateError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    return order_out(started, orders.now)


@router.post("/espn/leagues/{league_id}/lineup/orders/{order_id}/result", response_model=OrderOut)
@not_counted(UPLOAD)
async def end_order(
    request: Request, league_id: EspnLeagueId, order_id: OrderId, body: ResultIn, orders: Orders
) -> OrderOut:
    mine(orders, request, league_id, order_id)
    try:
        ended = await asyncio.to_thread(
            orders.end, _caller_key(request), order_id, body.outcome, body.reason, body.taker
        )
    except OrderStateError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    return order_out(ended, orders.now)
