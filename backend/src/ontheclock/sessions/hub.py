"""Live draft sessions: one feed per draft, shared by everyone watching it.

Following a draft costs platform calls for as long as it runs (Sleeper: a picks call
every 2 seconds). If every request or every viewer started its own feed, two people in
the same league would double that, and a busy evening would run the server's one IP
address into the platform's limit. So the server keeps **one session per draft**: one
:class:`~ontheclock.adapters.base.DraftSource` feeding one
:class:`~ontheclock.engine.DraftEngine`, and every request about that draft reads the
same engine.

A session starts with the first request for its draft and is kept while requests keep
coming. Nothing here can run forever or grow without bound:

* at most ``max_sessions`` drafts are followed at once (a request for one more is
  refused, after sessions nobody uses any more have been dropped);
* a session nobody has asked about for ``idle_seconds`` is stopped. The hub checks on
  every request and on its own timer, so sessions also stop when requests stop
  altogether;
* a session whose draft finished keeps its last state for ``ended_ttl_seconds`` (so a
  late request still gets the final board) and is then dropped;
* a session whose feed failed (draft not found, the platform down for good) is kept for
  ``retry_seconds``: requests in that time get the same answer without new platform
  calls, and the first request after it starts over;
* the source itself gives up after its own limits (failed polls in a row, a day of
  watching).

Sessions live in this process's memory. With several server processes each would follow
the same draft once; that is the same caveat as the platform budget (see
``docs/ARCHITECTURE.md``) and the reason the server runs as one process today.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
import time
from collections.abc import Awaitable, Callable, Coroutine
from contextlib import AbstractContextManager
from dataclasses import dataclass
from typing import Any, Literal

from ontheclock.adapters.base import DraftSource, FedSource, HintedSource
from ontheclock.adapters.errors import AdapterError, PlatformUnavailableError
from ontheclock.domain.events import AuctionBlockChanged, ContextLoaded
from ontheclock.engine import DraftEngine
from ontheclock.sessions.tasks import stop_tasks

log = logging.getLogger(__name__)

SourceFactory = Callable[[str], DraftSource]
"""Makes the source for a draft id. The hub calls it once per session."""

FeedScope = Callable[[], AbstractContextManager[object]]
"""Entered around a session's whole feed, in the feed's own task. The server passes the
platform client's log redaction, so nothing a feed logs or reports can quote an id or a
payload value."""


@dataclass(frozen=True)
class SessionLimits:
    max_sessions: int = 15
    max_polled: int | None = None
    """Of those, how many may be ones the server reads the platform for itself (a draft
    nobody feeds): that is what the platform's call budget pays for. ``None``: all of
    them. A draft whose client feeds it (see :class:`~ontheclock.adapters.base.FedSource`)
    costs next to nothing and only counts against ``max_sessions``."""
    idle_seconds: float = 300.0
    ended_ttl_seconds: float = 600.0
    retry_seconds: float = 10.0
    """How long a failed feed's error is the answer before a request may try again."""
    ready_timeout_seconds: float = 15.0
    """How long a request waits for a new session's first full read of the draft."""
    sweep_seconds: float = 30.0
    """How often the hub looks for sessions to drop when no request makes it look."""

    def __post_init__(self) -> None:
        if self.max_sessions < 1:
            raise ValueError("max_sessions must be >= 1")
        if self.max_polled is not None and not 1 <= self.max_polled <= self.max_sessions:
            raise ValueError("max_polled must be between 1 and max_sessions")
        for name in (
            "idle_seconds",
            "ended_ttl_seconds",
            "retry_seconds",
            "ready_timeout_seconds",
            "sweep_seconds",
        ):
            if getattr(self, name) <= 0:
                raise ValueError(f"{name} must be > 0")


class TooManySessionsError(PlatformUnavailableError):
    """The server is following as many drafts as it allows itself."""


class SessionNotReadyError(PlatformUnavailableError):
    """The draft's first read has not finished in time (the platform is slow or down)."""


class DraftSession:
    """One followed draft. Read :attr:`engine` only after :meth:`ready`."""

    def __init__(
        self,
        draft_id: str,
        source: DraftSource,
        *,
        monotonic: Callable[[], float],
        feed_scope: FeedScope = contextlib.nullcontext,
    ) -> None:
        self.draft_id = draft_id
        self._source = source
        self._monotonic = monotonic
        self._feed_scope = feed_scope
        self._engine: DraftEngine | None = None
        self._task: asyncio.Task[None] | None = None
        self._ended = asyncio.Event()
        self._pulse = asyncio.Event()
        self._block_pulse = asyncio.Event()
        self.block: AuctionBlockChanged | None = None
        """In an auction, who is up for bids as the feed last said (Sleeper's feed says;
        ``None`` until it has). Not part of the board: a change here leaves the engine,
        its version and :meth:`wait_changed` alone, and wakes :meth:`wait_block_changed`."""
        self.error: AdapterError | None = None
        """Why the feed stopped, if it failed (``None`` for a finished draft)."""
        self.started_at = self.last_used = monotonic()
        self.ended_at: float | None = None

    # ---------------------------------------------------------------- lifecycle

    def start(self) -> None:
        if self._task is None:
            self._task = asyncio.create_task(self._pump(), name=f"draft-session-{self.draft_id}")

    async def _pump(self) -> None:
        try:
            with self._feed_scope():
                async for event in self._source.events():
                    if isinstance(event, AuctionBlockChanged):
                        self.block = event
                        pulse, self._block_pulse = self._block_pulse, asyncio.Event()
                        pulse.set()
                        continue
                    if self._engine is None:
                        # The stream always opens with the context; nothing can be
                        # applied before it.
                        if isinstance(event, ContextLoaded):
                            self._engine = DraftEngine(event.context)
                        continue
                    self._engine.apply(event)
                    self.notify()
        except AdapterError as exc:
            self.error = exc
            log.warning("draft session %s: the feed stopped (%s)", self.draft_id, exc)
        except Exception as exc:  # the feed must never take the server down with it
            self.error = PlatformUnavailableError(f"the draft feed failed ({type(exc).__name__})")
            log.exception("draft session %s: the feed crashed", self.draft_id)
        finally:
            self.ended_at = self._monotonic()
            self._ended.set()
            self.notify()

    async def stop(self) -> None:
        """Stop following the draft. Safe to call more than once."""
        task = self._task
        if task is not None and not task.done():
            await stop_tasks(task)
        if self.ended_at is None:
            self.ended_at = self._monotonic()
        self._ended.set()
        self.notify()

    # ---------------------------------------------------------------- watching

    def notify(self) -> None:
        """Wake everyone in :meth:`wait_changed`: something about this draft that a
        watcher shows has changed (the board, the feed stopping, new predictions)."""
        pulse, self._pulse = self._pulse, asyncio.Event()
        pulse.set()

    def wait_changed(self) -> Coroutine[Any, Any, Literal[True]]:
        """A wait for the next :meth:`notify` after this call. Look at the state, then
        call this with no ``await`` in between, and no change can be missed: the wait
        is tied to this moment by the call itself, so it may be awaited later, or
        handed to a task that starts later, and still sees a change made in between."""
        return self._pulse.wait()

    def wait_block_changed(self) -> Coroutine[Any, Any, Literal[True]]:
        """A wait for the next change of :attr:`block` after this call, tied to the
        moment of the call like :meth:`wait_changed`."""
        return self._block_pulse.wait()

    # ------------------------------------------------------------------- state

    @property
    def ended(self) -> bool:
        """True once the feed has stopped: the draft finished, or the feed gave up."""
        return self._ended.is_set()

    @property
    def is_ready(self) -> bool:
        return self._engine is not None and self._source.synced

    async def ready(self, wait_seconds: float) -> DraftEngine:
        """The engine, once the draft has been read in full for the first time.

        Raises the feed's own error if it failed before that (draft not found, platform
        down), or :class:`SessionNotReadyError` after ``wait_seconds``.
        """
        if not self.is_ready and not self.ended:
            synced = asyncio.ensure_future(self._source.wait_synced())
            ended = asyncio.ensure_future(self._ended.wait())
            try:
                await asyncio.wait(
                    {synced, ended}, timeout=wait_seconds, return_when="FIRST_COMPLETED"
                )
            finally:
                for waiter in (synced, ended):
                    waiter.cancel()
        if self._engine is not None and self._source.synced:
            return self._engine
        if self.error is not None:
            raise self.error
        raise SessionNotReadyError(f"draft {self.draft_id} is still being read; try again")

    @property
    def engine(self) -> DraftEngine:
        if self._engine is None:
            raise SessionNotReadyError(f"draft {self.draft_id} has not been read yet")
        return self._engine

    def touch(self) -> None:
        self.last_used = self._monotonic()

    @property
    def polling(self) -> bool:
        """True while the server reads the platform for this draft itself."""
        if self.ended:
            return False
        source = self._source
        return source.polling if isinstance(source, FedSource) else True

    def watched_by(self, viewer: str) -> None:
        """Tell a source that takes feeds who is watching or feeding (see
        :meth:`~ontheclock.adapters.base.FedSource.watched_by`)."""
        if isinstance(self._source, FedSource):
            self._source.watched_by(viewer)

    def feed(self, picks: list[Any], draft: Any | None) -> bool:
        """Hand over what a client read from the platform, to a source that takes it.
        True if the source took it; :class:`~ontheclock.adapters.errors.UnexpectedPayloadError`
        if it isn't what the platform sends."""
        if self.ended or not isinstance(self._source, FedSource):
            return False
        return self._source.accept_feed(picks, draft)

    def feed_unreadable(self, viewer: str | None = None) -> bool:
        """Pass on that the feeding client cannot read the platform (see
        :meth:`~ontheclock.adapters.base.FedSource.feed_unreadable`). True if the source
        stopped using what was fed."""
        if self.ended or not isinstance(self._source, FedSource):
            return False
        return self._source.feed_unreadable(viewer)

    def look_now(self) -> bool:
        """Pass on a hint that a pick was just made, to a source that takes hints and is
        still running. True if the source took it."""
        if self.ended or not isinstance(self._source, HintedSource):
            return False
        return self._source.look_now()


class DraftHub:
    """Every draft this process is following, by draft id."""

    def __init__(
        self,
        source_for: SourceFactory,
        limits: SessionLimits | None = None,
        *,
        monotonic: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
        feed_scope: FeedScope = contextlib.nullcontext,
    ) -> None:
        self._source_for = source_for
        self._feed_scope = feed_scope
        self.limits = limits or SessionLimits()
        self._monotonic = monotonic
        self._sleep = sleep
        self._sessions: dict[str, DraftSession] = {}
        # Opening and sweeping both await (stopping a feed), so they take turns. Two
        # requests for the same new draft must never start two feeds: the second feed
        # would have nothing holding it, and so nothing to stop it.
        self._lock = asyncio.Lock()
        self._sweeper: asyncio.Task[None] | None = None
        self._closed = False

    def __len__(self) -> int:
        return len(self._sessions)

    def get(self, draft_id: str) -> DraftSession | None:
        return self._sessions.get(draft_id)

    @property
    def following(self) -> int:
        """Sessions whose feed is still running (the ones that cost platform calls)."""
        return sum(1 for session in self._sessions.values() if not session.ended)

    @property
    def polled(self) -> int:
        """Sessions the server reads the platform for itself, which the call budget pays
        for (a fed draft isn't one)."""
        return sum(1 for session in self._sessions.values() if session.polling)

    # ----------------------------------------------------------------- dropping

    def _expired(self, session: DraftSession, now: float) -> bool:
        limits = self.limits
        idle = now - session.last_used
        if not session.ended:
            return idle >= limits.idle_seconds
        kept = now - (session.ended_at if session.ended_at is not None else now)
        if session.error is not None:
            return kept >= limits.retry_seconds
        return kept >= limits.ended_ttl_seconds or idle >= limits.idle_seconds

    async def _drop(self, session: DraftSession) -> None:
        del self._sessions[session.draft_id]
        await session.stop()

    async def _sweep(self) -> None:
        now = self._monotonic()
        for session in list(self._sessions.values()):
            if self._expired(session, now):
                if not session.ended:
                    log.info(
                        "draft session %s: stopped after %.0fs without a request",
                        session.draft_id, now - session.last_used,
                    )  # fmt: skip
                await self._drop(session)

    async def sweep(self) -> None:
        """Drop sessions that are no longer needed: idle ones, failed ones whose retry
        time has passed, and finished ones whose last state has been kept long enough."""
        async with self._lock:
            await self._sweep()

    async def _keep_sweeping(self) -> None:
        """Runs while there are sessions, so they are dropped on time even when no
        request arrives to do it. Ends by itself once nothing is left."""
        while True:
            await self._sleep(self.limits.sweep_seconds)
            async with self._lock:
                await self._sweep()
                if not self._sessions:
                    self._sweeper = None
                    return

    # ------------------------------------------------------------------ opening

    async def open(self, draft_id: str, *, fed: bool = False) -> DraftSession:
        """The session for ``draft_id``, started if there is none. Does not wait for it
        to be ready (see :meth:`DraftSession.ready`). ``fed``: the caller is about to
        feed it (it is the client that reads the platform), so a new session is not held
        to the limit on drafts the server reads for itself."""
        async with self._lock:
            if self._closed:
                raise PlatformUnavailableError("the server is shutting down")
            await self._sweep()
            if self._closed:
                # close() was called while the sweep above was stopping a feed. It is
                # waiting for this lock to stop everything; start nothing new.
                raise PlatformUnavailableError("the server is shutting down")
            session = self._sessions.get(draft_id)
            if session is None:
                if self.following >= self.limits.max_sessions:
                    raise TooManySessionsError(
                        f"already following {self.following} drafts, which is this "
                        "server's limit; try again in a few minutes"
                    )
                limit = self.limits.max_polled
                if not fed and limit is not None and self.polled >= limit:
                    raise TooManySessionsError(
                        f"already reading {self.polled} drafts from the platform, which is "
                        "this server's limit; the extension, open on the draft page, "
                        "takes the load off the server. Try again in a few minutes"
                    )
                # Ended sessions are only kept for their last answer; they must not
                # pile up either.
                while len(self._sessions) >= 2 * self.limits.max_sessions:
                    ended = [s for s in self._sessions.values() if s.ended]
                    await self._drop(min(ended, key=lambda s: s.last_used))
                source = self._source_for(draft_id)
                session = DraftSession(
                    draft_id, source, monotonic=self._monotonic, feed_scope=self._feed_scope
                )
                self._sessions[draft_id] = session
                session.start()
            session.touch()
            if self._sweeper is None:
                self._sweeper = asyncio.create_task(self._keep_sweeping(), name="draft-hub-sweep")
            return session

    async def engine(
        self, draft_id: str, *, viewer: str | None = None
    ) -> tuple[DraftSession, DraftEngine]:
        """Open the session and wait for its first full read. ``viewer``: who it is
        for (see :meth:`DraftSession.watched_by`)."""
        session = await self.open(draft_id)
        if viewer is not None:
            session.watched_by(viewer)
        engine = await session.ready(self.limits.ready_timeout_seconds)
        return session, engine

    async def close(self) -> None:
        """Stop every session (server shutdown). Nothing can be opened afterwards."""
        self._closed = True
        async with self._lock:
            sessions, self._sessions = list(self._sessions.values()), {}
            for session in sessions:
                await session.stop()
            # Taken under the lock: an open() that held it when close() was called can
            # no longer start a timer after this one is stopped.
            sweeper, self._sweeper = self._sweeper, None
        if sweeper is not None and not sweeper.done():
            await stop_tasks(sweeper)
