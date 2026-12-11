"""The contract every platform adapter implements."""

from __future__ import annotations

from collections.abc import AsyncIterator
from typing import Protocol, runtime_checkable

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

    @property
    def synced(self) -> bool:
        """True once :meth:`events` has sent everything the platform had when it was
        last asked: the context and every pick made so far. Until then a consumer's
        board is still filling up and should not be shown or predicted from."""
        ...

    async def wait_synced(self) -> None:
        """Return once :attr:`synced` is true. It may never be (the platform is down):
        wait with a timeout, alongside whatever is consuming :meth:`events`."""
        ...


@runtime_checkable
class HintedSource(Protocol):
    """A source that can be told a pick was probably just made, and look sooner
    (Sleeper: the draft page heard it). Only a hint: the source still reads the picks
    from the platform, and may ignore it (see the source's budget for hints)."""

    def look_now(self) -> bool:
        """True if the hint was taken."""
        ...
