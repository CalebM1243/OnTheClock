"""Events a live draft source emits.

Adapters turn platform-specific signals (Sleeper polling, ESPN websocket frames) into this
small vocabulary, so the draft engine downstream doesn't care where events came from.
"""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import Field

from ontheclock.domain.enums import DraftStatus
from ontheclock.domain.models import DomainModel, DraftContext, DraftPick


class ContextLoaded(DomainModel):
    """The draft context was loaded or changed (order set, trade, settings edit)."""

    kind: Literal["context_loaded"] = "context_loaded"
    context: DraftContext


class PickMade(DomainModel):
    kind: Literal["pick_made"] = "pick_made"
    pick: DraftPick


class PicksInvalidated(DomainModel):
    """Picks from ``from_pick_no`` onward were undone or changed by the commissioner.

    Consumers must drop every pick with ``pick_no >= from_pick_no``. Any picks that still
    exist are re-sent as :class:`PickMade` right after this event.
    """

    kind: Literal["picks_invalidated"] = "picks_invalidated"
    from_pick_no: int = Field(ge=1)


class StatusChanged(DomainModel):
    kind: Literal["status_changed"] = "status_changed"
    previous: DraftStatus
    current: DraftStatus


class SourceDegraded(DomainModel):
    """The board may be stale or incomplete until :class:`SourceRecovered`: the source
    could not reach the platform, or the platform reported a pick we can't place on the
    board (the message says which)."""

    kind: Literal["source_degraded"] = "source_degraded"
    consecutive_failures: int = Field(ge=1)
    message: str


class SourceRecovered(DomainModel):
    kind: Literal["source_recovered"] = "source_recovered"


class AuctionBlock(DomainModel):
    """The player up for bids in an auction, as the platform last said."""

    platform_id: str = Field(min_length=1, max_length=12)
    """The platform's player id (Sleeper: digits, or a team code for a defense)."""
    player_key: str
    """Our cross-platform id, as on a pick (``sleeper:<id>``)."""
    bid: int = Field(ge=0, le=100_000)
    """The high bid, in dollars."""
    bidder_slot: int | None = Field(default=None, ge=1, le=64)
    """The board column (draft slot) of the team holding the high bid."""
    nominator_slot: int | None = Field(default=None, ge=1, le=64)
    """The board column of the team that put him up."""
    ends_at: datetime | None = None
    """When bidding ends, on the platform's clock."""


class AuctionBlockChanged(DomainModel):
    """In an auction, someone else is up for bids, or the high bid moved. Not part of
    the board: the engine leaves it be, and a draft session keeps the latest."""

    kind: Literal["auction_block_changed"] = "auction_block_changed"
    block: AuctionBlock | None
    """``None``: nobody is up (a team is choosing whom to put up, or the draft isn't
    running)."""
    at: datetime | None
    """The platform's time for the action that left the block so, if it gave one."""
    nominating_slot: int | None = Field(default=None, ge=1, le=64)
    """With nobody up: the board column of the team choosing whom to put up, when the
    platform says. ``None``: not known (and always ``None`` while somebody is up)."""


DraftEvent = (
    ContextLoaded
    | PickMade
    | PicksInvalidated
    | StatusChanged
    | SourceDegraded
    | SourceRecovered
    | AuctionBlockChanged
)
