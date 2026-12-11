"""The contract every platform adapter implements."""

from __future__ import annotations

from collections.abc import AsyncIterator
from typing import Protocol

from ontheclock.domain.events import DraftEvent
from ontheclock.domain.models import DraftContext, DraftPick


class DraftSource(Protocol):
    """A live draft on one platform.

    Sleeper implements this by polling its public API. ESPN will implement it from
    websocket frames that the browser extension forwards to the backend.
    """

    async def load_context(self) -> DraftContext:
        """Fetch league and draft settings, managers, order, trades and keepers."""
        ...

    async def fetch_picks(self, context: DraftContext) -> list[DraftPick]:
        """Every pick made so far, ordered by ``pick_no``."""
        ...

    def events(self) -> AsyncIterator[DraftEvent]:
        """Stream events until the draft completes (or the consumer stops iterating)."""
        ...
