"""The contract every platform adapter implements."""

from __future__ import annotations

from collections.abc import AsyncIterator
from typing import Any, Protocol, runtime_checkable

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
class FedSource(Protocol):
    """A source whose platform data can also be handed to it by a client that read the
    platform itself (Sleeper: the extension, from the person's own address). While
    fresh, such data replaces the source's own platform reads, so the server spends no
    platform calls on the draft; when it stops coming the source polls again."""

    @property
    def polling(self) -> bool:
        """True while the source reads the platform itself (it costs platform calls)."""
        ...

    def watched_by(self, viewer: str) -> None:
        """``viewer`` is about to watch or feed: what one person fed must never be
        shown to another."""
        ...

    def accept_feed(
        self, picks: list[Any], draft: Any | None, traded: list[Any] | None = None
    ) -> bool:
        """Take what a client read. False if the source can't use it now."""
        ...

    def feed_unreadable(self, viewer: str | None = None) -> bool:
        """The feeding client (``viewer``, when the caller is known) says it can't read
        the platform now: stop using what it fed and read the platform now. True if that
        was done (False when nothing fed was in use, ``viewer`` is not who watches, or
        the source's allowance of early reads is spent)."""
        ...


@runtime_checkable
class SlowableSource(Protocol):
    """A source the server reads the platform for, which can be told to read the picks
    less often when too many drafts are being read at once."""

    def slow_by(self, factor: float) -> None:
        """Read the picks ``factor`` times (1 or more) less often than usual."""
        ...


@runtime_checkable
class HintedSource(Protocol):
    """A source that can be told a pick was probably just made, and look sooner
    (Sleeper: the draft page heard it). Only a hint: the source still reads the picks
    from the platform, and may ignore it (see the source's budget for hints)."""

    def look_now(self) -> bool:
        """True if the hint was taken."""
        ...
