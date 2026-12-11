"""Events a live draft source emits.

Adapters turn platform-specific signals (Sleeper polling, ESPN websocket frames) into this
small vocabulary, so the draft engine downstream doesn't care where events came from.
"""

from __future__ import annotations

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


DraftEvent = (
    ContextLoaded | PickMade | PicksInvalidated | StatusChanged | SourceDegraded | SourceRecovered
)
