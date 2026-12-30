"""The live channel: a websocket that sends a followed draft's board, and one team's
predictions and pick advice, as they change.

``/live`` and ``/availability`` answer when asked; a client following a draft asks every
second or two. The channel turns that around. One connection per client, and the server
sends:

* ``{"type": "live", "feed": ..., "feedError": ..., "snapshot": {...}}``: the same body
  as ``/live`` (plus ``sentAt``, the server's clock), once on connect and again
  whenever the board or the feed's state
  changes. Each one replaces the last (a restarted feed counts its versions from zero);
* ``{"type": "availability", "report": {...}}``: the same body as ``/availability`` for
  the team the client named, after every change, and again when the managers' past
  drafts have been read;
* ``{"type": "unavailable", "detail": "..."}``: why there are no predictions (the same
  reasons ``/availability`` answers 409 or 503 with), once per reason;
* ``{"type": "advice", "advice": {...}, "projections": {...}, "noOddsBecause": ...}``:
  the same body as ``/advice`` for that team, for a client whose hello asked for it,
  after every change and again when the predictions behind it have changed;
* ``{"type": "busy", "detail": "..."}``: every place for advice on this server is taken
  (``ONTHECLOCK_MAX_ADVISED_DRAFTS``, docs/CAPACITY.md). The board and the predictions
  carry on; the server asks again for a place every 30 s and the advice comes when one
  is free. Sent once, until advice arrives;
* ``{"type": "adviceUnavailable", "detail": "..."}``: why there is no advice (the
  reasons ``/advice`` answers 409 or 503 with), once per reason. The board and the
  predictions carry on without it;
* ``{"type": "report", "report": {...}, "projections": {...}}``: once the draft is
  over, for a client whose hello asked for it, the draft report (every team graded,
  the league power-ranked, season odds; see :mod:`ontheclock.report`), right before
  the channel closes with 1000. ``{"type": "reportUnavailable", "detail": "..."}``
  instead when there is none. Beats keep coming while it is worked out;
* ``{"type": "news", "flags": [...]}``: on a server with live news checks between
  picks (:mod:`ontheclock.sessions.news`), for a client that asked for advice: every
  flag found so far in this draft (a player, the kind of news, a short summary and the
  pages it rests on), whenever a new one comes in. It moves no value; the panel shows
  it on the player;
* ``{"type": "moved", "draftId": "...", "slot": 3}``: this draft is now followed under
  another id (an ESPN draft room was reloaded). ``slot`` is the column, in the new draft,
  of the team this connection follows (the draft order may have changed); if it named
  none, of the person's own team; ``null`` when that isn't known. Sent right before the
  channel closes with 4404; the client connects to the new id;
* ``{"type": "beat"}``: nothing new, the connection is alive. Sent whenever the
  connection has had nothing for ``beat_seconds``. A dead network says nothing to a
  browser (no close arrives, the socket looks open for minutes), so the client counts
  the silence instead: each ``live`` message says ``beatSeconds``, and a client that
  hears nothing for a few beats connects again;
* ``{"type": "block", "block": {...} | null, "at": ..., "sentAt": ...}``: in a Sleeper
  auction, who is up for bids, the high bid and who holds it, whenever the feed reads a
  change (every couple of seconds while bidding goes on). Not part of the board: it
  moves no version and asks for no new predictions. ``sentAt`` is the server's clock as
  it was sent, so a client whose clock is off can still count down to ``endsAt``.

**The client says little.** Its first message, within a few seconds, is a hello:
``{"token": "...", "slot": 3, "top": 150, "advice": true, "adviceTop": 30}``. ``slot``
is the team to predict for (leave it out for the board alone); ``advice`` asks for pick
advice for that team as well. The token goes here and not in the URL or a header: a
browser can't set headers on a websocket, and a URL ends up in logs. Because nothing is
taken from cookies, another site's page can't open a channel on a user's behalf. After
the hello the one thing a client may send is ``{"kind": "pickSeen"}``: the draft page
it sits in has just heard a pick, so the feed should read the picks now (see
:meth:`DraftSession.look_now`). It carries no pick: the board still comes only from the
platform. Hints past ``HINTS_PER_SECOND`` (bursts of ``HINT_BURST``) are ignored, and a
client that keeps sending them anyway, or says anything else, is disconnected.

**Everything is bounded.** Connections in total and per client address, the wait for the
hello, the time one send may take (a client that stops reading is dropped, it does not
hold memory), the age of a connection, and the attempts to pick a stopped feed up
again. The work is shared: the board is serialised once per change however many are
connected, predictions come from the :class:`PredictionService`, one simulation per
pick and team, and advice from the :class:`AdviceService`, one calculation per pick and
team.

Close codes (4000-4999 are ours): 1000 the draft is over; 1001 the server is going
down; 1008 the client spoke after its hello; 4000 the connection reached its age limit
(connect again); 4400 bad hello; 4401 wrong key, or the key stopped working (rotated,
disabled or deleted: checked every tick); 4404 no such draft or team; 4408 no
hello in time; 4429 too many connections or requests; 4503 the draft can't be read (or
the API is closed).

Two things belong to the web server and not to this module. It reads a whole message
into memory before the application sees it, so the size check on the hello here only
decides what is parsed: what a client can make the server hold is set by uvicorn's
``--ws-max-size``, which the Dockerfile lowers from 16 MB to 4 KB (a larger message is
closed with 1009). And when uvicorn is told to stop, it closes open websockets itself
with 1012 before the application's shutdown runs, so that is the code clients usually
see on a restart; 1001 is sent when the application is closed any other way.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import math
import time
from collections import Counter, OrderedDict
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Annotated, Any, Literal, Protocol
from weakref import WeakKeyDictionary

from fastapi import APIRouter, Path, WebSocket
from pydantic import Field, ValidationError

from ontheclock.adapters.errors import AdapterError, NotFoundError
from ontheclock.api.draft_clock import DraftClocks, Pause, without_no_limit
from ontheclock.api.security import (
    Caller,
    ClientRateLimit,
    DraftAllowance,
    Gate,
    Verdict,
    request_address,
    websocket_session,
)
from ontheclock.api.shown_picks import odds_for_others
from ontheclock.api.sleeper import AuctionBlockNow, LiveDraft, feed_state
from ontheclock.board.shown_picks import ShownPicks
from ontheclock.domain.enums import DraftStatus, DraftType
from ontheclock.domain.models import DomainModel
from ontheclock.engine import DraftEngine
from ontheclock.features import EXPERT_MIX, SITE_AVERAGE_PICKS
from ontheclock.prediction.live import AvailabilityReport, PredictionUnavailableError
from ontheclock.recommend.live import AdviceUnavailableError
from ontheclock.research.live import NewsFlag
from ontheclock.sessions import DraftHub, DraftSession
from ontheclock.sessions.advice import (
    AdviceBusyError,
    AdviceFullError,
    AdviceNotSetUpError,
    AdviceService,
    ProjectionsUnavailableError,
    ServedAdvice,
)
from ontheclock.sessions.places import BUSY_TEXT
from ontheclock.sessions.predictions import (
    PredictionBusyError,
    PredictionService,
    PredictionsNotSetUpError,
    PredictionSupersededError,
)
from ontheclock.sessions.report import ReportService, ServedReport
from ontheclock.sessions.tasks import stop_tasks

log = logging.getLogger(__name__)

DRAFT_OVER, GOING_DOWN, SPOKE = 1000, 1001, 1008
TOO_OLD, BAD_HELLO, UNAUTHORIZED, NOT_FOUND = 4000, 4400, 4401, 4404
NO_HELLO, TOO_MANY, UNAVAILABLE = 4408, 4429, 4503

TokenCheck = Callable[[str | None, str], Verdict]
"""Who sent this key from this address (a :class:`Caller`), or why they may not use the
API (HTTP status, message). :meth:`Gate.check` is one."""


PICK_SEEN = '{"kind":"pickSeen"}'
"""The hint a client sends when its draft page has just heard a pick."""
HINT_BURST = 4
HINTS_PER_SECOND = 1.0
MAX_IGNORED_HINTS = 300
"""Hints past the pace above that a connection may send before it is disconnected."""


def shown_hint(text: object) -> bool | None:
    """``True`` for "the page is on the screen", ``False`` for "it is hidden", ``None``
    for anything else."""
    if not isinstance(text, str) or len(text) > 64:
        return None
    try:
        value = json.loads(text)
    except ValueError:
        return None
    return {"shown": True, "hidden": False}.get(value["kind"]) if _kind_only(value) else None


def _kind_only(value: object) -> bool:
    return isinstance(value, dict) and set(value) == {"kind"} and isinstance(value["kind"], str)


def is_pick_seen(text: object) -> bool:
    """True for the pick hint, spaced however JSON allows; nothing else."""
    if not isinstance(text, str) or len(text) > 64:
        return False
    try:
        value = json.loads(text)
    except ValueError:
        return False
    return isinstance(value, dict) and value == {"kind": "pickSeen"}


class Hello(DomainModel):
    """The one message a client sends."""

    token: str | None = Field(default=None, max_length=512)
    slot: int | None = Field(default=None, ge=1, le=64)
    """The team to predict for (its column on the board). Without it: the board only."""
    top: int = Field(default=150, ge=1, le=1000)
    """Players per availability report, best ADP first."""
    advice: bool = False
    """Send pick advice for the team in ``slot`` as well."""
    advice_top: int = Field(default=30, ge=1, le=200)
    """Options per advice, best first."""
    report: bool = False
    """Send the draft report once the draft is over (before the channel closes)."""


class LiveMessage(LiveDraft):
    type: Literal["live"] = "live"
    takes_visibility: bool = True
    """This server takes ``{"kind": "hidden"}`` and ``{"kind": "shown"}``: whether the
    page is on the screen, for the "your pick is near" phone message."""
    takes_hints: bool = True
    """This server takes pick hints (``{"kind": "pickSeen"}``) on the channel. A client
    sends none to a server that doesn't say so: an older one closes on them."""
    beat_seconds: float
    """The longest this connection goes without a message (a ``beat`` when nothing else
    is new). A client hearing nothing for a few times this may take it as dead. Older
    servers leave it out, and send no beats."""


def sent_now(frame: str) -> str:
    """``frame`` (a ``live`` message) with ``sentAt``, the server's clock as it goes out:
    a client compares the board's times with it, not with the device's own clock. Added
    here because the board's text is built once and sent to every connection."""
    return f'{frame[:-1]},"sentAt":"{datetime.now(UTC).isoformat(timespec="milliseconds")}"}}'


BEAT = '{"type":"beat"}'
"""Sent when a connection has had nothing for ``beat_seconds``."""

UNDER_WAY = frozenset({DraftStatus.DRAFTING, DraftStatus.PAUSED})


class AvailabilityMessage(DomainModel):
    type: Literal["availability"] = "availability"
    report: AvailabilityReport


class UnavailableMessage(DomainModel):
    type: Literal["unavailable"] = "unavailable"
    detail: str


class AdviceMessage(ServedAdvice):
    type: Literal["advice"] = "advice"


class NewsMessage(DomainModel):
    type: Literal["news"] = "news"
    flags: tuple[NewsFlag, ...]


class BusyMessage(DomainModel):
    """Every place for advice is taken: the board works, advice comes when one is free
    (the channel asks again every ``AdvicePlaces.retry_seconds``)."""

    type: Literal["busy"] = "busy"
    detail: str


class AdviceUnavailableMessage(DomainModel):
    type: Literal["adviceUnavailable"] = "adviceUnavailable"
    detail: str


class ReportMessage(ServedReport):
    type: Literal["report"] = "report"


class ReportUnavailableMessage(DomainModel):
    type: Literal["reportUnavailable"] = "reportUnavailable"
    detail: str


class MovedMessage(DomainModel):
    type: Literal["moved"] = "moved"
    draft_id: str
    slot: int | None


class MovedTo(Protocol):
    """The id that took over a draft, and the column there of a team (``manager_id``;
    ``None``: the caller's own). ``None`` if nothing did, or the caller may not know."""

    def __call__(
        self, caller: Caller, draft_id: str, manager_id: str | None
    ) -> tuple[str, int | None] | None: ...


class BlockMessage(AuctionBlockNow):
    """Who is up for bids in an auction (see :attr:`DraftSession.block`)."""

    type: Literal["block"] = "block"


@dataclass(frozen=True)
class ChannelLimits:
    max_connections: int = 300
    per_client: int = 20
    """Connections from one client address (a household drafting together shares one).
    Counted before the hello, when nothing else is known."""
    per_account: int = 6
    """Connections one account may hold (counted after its hello)."""
    max_waiting: int = 200
    """Connections waiting to sign in, counted apart from ``max_connections``."""
    hello_seconds: float = 5.0
    max_hello_bytes: int = 2048
    send_seconds: float = 10.0
    """A send that takes longer means the client has stopped reading: it is dropped."""
    tick_seconds: float = 5.0
    """How often a connection looks even when nothing told it to."""
    beat_seconds: float = 5.0
    """The longest a connection goes without a message (see ``BEAT``)."""
    retry_seconds: float = 2.0
    """Before asking again for predictions that were not ready."""
    reopen_seconds: float = 10.0
    """Between attempts to follow a draft whose feed stopped."""
    max_reopens: int = 30
    """Attempts in a row before the connection is closed (five minutes by default)."""
    max_seconds: float = 6 * 3600.0
    """No connection is older than this; the client connects again."""
    report_seconds: float = 60.0
    """The longest the channel waits for the draft report once the draft is over."""

    def __post_init__(self) -> None:
        if (
            self.max_connections < 1
            or self.per_client < 1
            or self.per_account < 1
            or self.max_reopens < 0
        ):
            raise ValueError(
                "max_connections, per_client and per_account must be >= 1, max_reopens >= 0"
            )
        if self.max_hello_bytes < 2:
            raise ValueError("max_hello_bytes must be >= 2")
        for name in (
            "hello_seconds",
            "send_seconds",
            "tick_seconds",
            "beat_seconds",
            "retry_seconds",
            "reopen_seconds",
            "max_seconds",
            "report_seconds",
        ):
            if getattr(self, name) <= 0:
                raise ValueError(f"{name} must be > 0")


class Socket(Protocol):
    """What the channel needs of a websocket (Starlette's has it)."""

    async def accept(self) -> None: ...

    async def receive(self) -> Mapping[str, Any]: ...

    async def send_text(self, data: str) -> None: ...

    async def close(self, code: int = 1000, reason: str | None = None) -> None: ...


class _GoneError(Exception):
    """The client is no longer there (or no longer reading)."""


def _reason(text: str) -> str:
    """A close frame holds 123 bytes of reason."""
    return text.encode()[:120].decode(errors="ignore")


def _no_list(_url: str) -> tuple[int, bytes]:
    return 404, b""


class LiveChannels:
    """Every open live channel of this process."""

    def __init__(
        self,
        hub: DraftHub,
        predictions: PredictionService,
        token_check: TokenCheck,
        limits: ChannelLimits | None = None,
        *,
        advice: AdviceService | None = None,
        reports: ReportService | None = None,
        drafts: DraftAllowance | None = None,
        still_valid: Callable[[Caller], bool] | None = None,
        may_read: Callable[[Caller, str], bool] | None = None,
        moved_to: MovedTo | None = None,
        is_owner: Callable[[Caller], bool] | None = None,
        picks_for: Callable[[Caller], ShownPicks | None] | None = None,
        monotonic: Callable[[], float] = time.monotonic,
        clocks: DraftClocks | None = None,
    ) -> None:
        """``clocks``: reads a slow Sleeper draft's nightly pause (none is told without it).
        ``advice=None``: a client that asks for advice is told there is none
        (``reports=None``: the same for the draft report).
        ``drafts``: how many drafts one account may follow (no limit without it).
        ``still_valid``: asked about an account's connection every ``tick_seconds``;
        once it says no (the key was rotated, the account disabled or deleted), the
        connection is closed with 4401. ``may_read``: whether a caller may watch a
        draft (ESPN feeds: only the account that started one); no means "not found".
        ``moved_to``: the id that took over a draft, if the caller may be told of one.
        ``is_owner``: whether a caller is the server's operator, which decides who gets
        the expert-rank mix (``ONTHECLOCK_ADVICE_CONSENSUS=owner``); without it, only a
        caller with no account (the shared token, or a local server with no keys).
        ``picks_for``: the average picks to show a caller in place of Sleeper's (``None``:
        the caller may see those, #2918); without it, an account is shown none."""
        self._may_read = may_read
        self._is_owner = is_owner
        self._picks_for = picks_for
        self._moved_to = moved_to
        self.limits = limits or ChannelLimits()
        self.hub = hub
        self.predictions = predictions
        self.advice = advice
        self.reports = reports
        self._token_check = token_check
        self.drafts = drafts
        self.still_valid = still_valid
        self.monotonic = monotonic
        self.clocks = clocks
        self._by_client: Counter[str] = Counter()
        self._by_account: Counter[str] = Counter()
        self._waiting: OrderedDict[int, tuple[str, Socket]] = OrderedDict()
        self._signed_in = 0
        self._closing = asyncio.Event()
        self._nobody = asyncio.Event()
        self._nobody.set()
        self.on_watch: Callable[[Caller], None] | None = None
        """Told of each caller let in to watch a draft (usage counts)."""
        # The board as text, per followed draft: serialised once per change, not once
        # per connection.
        self._frames: WeakKeyDictionary[DraftSession, tuple[object, str]] = WeakKeyDictionary()
        self.frames_built = 0
        """How many times a board was serialised (for tests)."""
        self._open: set[_Connection] = set()
        """Connections past their hello (see :meth:`drafts_under_way`)."""

    def is_owner(self, caller: Caller) -> bool:
        """Whether ``caller`` is the server's operator."""
        if self._is_owner is not None:
            return self._is_owner(caller)
        return caller.account is None

    def picks_for(self, caller: Caller) -> ShownPicks | None:
        if self._picks_for is not None:
            return self._picks_for(caller)
        return None if caller.account is None else ShownPicks(None, _no_list)

    def __len__(self) -> int:
        return sum(self._by_client.values())

    def advice_places_retry(self) -> float:
        """Seconds a draft without a place waits before asking again."""
        return self.advice.places.retry_seconds if self.advice is not None else 30.0

    def drafts_under_way(self) -> int:
        """Drafts someone is following right now that have started and not ended
        (drafting or paused). A deploy waits while there are any: a restart mid-draft
        costs every follower their board and advice for as long as it takes."""
        sessions = {connection.session for connection in self._open}
        return sum(1 for session in sessions if session.engine.status in UNDER_WAY)

    def on_screen(self, key: str, draft_id: str) -> bool:
        """Whether some page of this caller has the draft on a screen right now."""
        return any(c.shown and c.client == key and c.draft_id == draft_id for c in self._open)

    def connections_of(self, client: str) -> int:
        return self._by_client[client]

    def connections_of_account(self, key: str) -> int:
        return self._by_account[key]

    # ------------------------------------------------------------ connections

    async def serve(
        self,
        socket: Socket,
        draft_id: str,
        client: str,
        *,
        limited: bool = False,
        cookie_token: str | None = None,
    ) -> None:
        """Run one connection from accept to close. Returns when it is over; never
        raises for anything the client or the platform does.

        ``limited``: the client is over its request limit; it is told so and closed.
        ``cookie_token``: the session of a signed-in browser on one of this server's own
        pages (:func:`~ontheclock.api.security.websocket_session`), used when its hello
        has no token.
        """
        try:
            await socket.accept()
        except Exception:  # the client left during the handshake
            return
        if self._closing.is_set():
            await self.close_socket(socket, GOING_DOWN, "the server is going down")
            return
        limits = self.limits
        if limited:
            await self.close_socket(socket, TOO_MANY, "too many requests; try again in a minute")
            return
        if self._by_client[client] >= limits.per_client:
            await self.close_socket(socket, TOO_MANY, "too many connections")
            return
        self._by_client[client] += 1
        self._nobody.clear()
        self._waiting[id(socket)] = (client, socket)
        try:
            if len(self._waiting) > limits.max_waiting:
                held = Counter(who for who, _ in self._waiting.values())
                most = max(held.values())
                drop = next(k for k, (who, _) in self._waiting.items() if held[who] == most)
                oldest = self._waiting.pop(drop)[1]
                await self.close_socket(oldest, TOO_MANY, "too many connections")
            await self._serve(socket, draft_id, client, cookie_token)
        except _GoneError:
            pass
        except Exception as exc:  # one connection's bug must not become the server's
            log.exception("live channel for draft %s failed (%s)", draft_id, type(exc).__name__)
            await self.close_socket(socket, UNAVAILABLE, "something went wrong; connect again")
        finally:
            self._waiting.pop(id(socket), None)
            self._by_client[client] -= 1
            if self._by_client[client] <= 0:
                del self._by_client[client]
            if not self._by_client:
                self._nobody.set()

    async def _serve(
        self, socket: Socket, draft_id: str, client: str, cookie_token: str | None
    ) -> None:
        hello = await self._hello(socket)
        if hello is None:
            return
        # Off the event loop: a key lookup may read the accounts file.
        verdict = await asyncio.to_thread(self._token_check, hello.token or cookie_token, client)
        if not isinstance(verdict, Caller):
            status, detail = verdict
            code = {401: UNAUTHORIZED, 429: TOO_MANY}.get(status, UNAVAILABLE)
            await self.close_socket(socket, code, detail)
            return
        if self._waiting.pop(id(socket), None) is None:
            return  # closed while its key was being checked
        if self._signed_in >= self.limits.max_connections:
            await self.close_socket(socket, TOO_MANY, "too many connections")
            return
        self._signed_in += 1
        try:
            await self._serve_signed_in(socket, draft_id, hello, verdict)
        finally:
            self._signed_in -= 1

    async def _serve_signed_in(
        self, socket: Socket, draft_id: str, hello: Hello, verdict: Caller
    ) -> None:
        if self._may_read is not None and not self._may_read(verdict, draft_id):
            # The same answer as for a draft that doesn't exist: an id says nothing.
            await self.close_socket(socket, NOT_FOUND, "no such draft")
            return
        if await self.tell_moved(socket, verdict, draft_id):
            return
        if verdict.account is None:
            await self._serve_caller(socket, draft_id, hello, verdict, new=False)
            return
        if self._by_account[verdict.key] >= self.limits.per_account:
            await self.close_socket(socket, TOO_MANY, "too many connections for this account")
            return
        self._by_account[verdict.key] += 1
        try:
            if self.drafts is None:
                await self._serve_caller(socket, draft_id, hello, verdict, new=False)
                return
            new = not self.drafts.has(verdict, draft_id)
            with self.drafts.hold(verdict, draft_id) as refused:
                if refused is not None:
                    await self.close_socket(socket, TOO_MANY, refused)
                    return
                await self._serve_caller(socket, draft_id, hello, verdict, new=new)
        finally:
            self._by_account[verdict.key] -= 1
            if self._by_account[verdict.key] <= 0:
                del self._by_account[verdict.key]

    async def _serve_caller(
        self, socket: Socket, draft_id: str, hello: Hello, caller: Caller, *, new: bool
    ) -> None:
        """``new``: this connection is what put ``draft_id`` on the caller's account
        (it is given back if the draft can't be followed)."""
        try:
            session, engine = await self.hub.engine(draft_id, viewer=caller.key)
        except AdapterError as exc:
            if self.drafts is not None and caller.account is not None and new:
                self.drafts.forget(caller, draft_id, held=1)
            code = NOT_FOUND if isinstance(exc, NotFoundError) else UNAVAILABLE
            await self.close_socket(socket, code, str(exc))
            return
        if hello.advice and hello.slot is None:
            await self.close_socket(socket, BAD_HELLO, "advice is for a team: send its slot")
            return
        manager_id: str | None = None
        if hello.slot is not None:
            manager_id = engine.context.slot_to_manager_id.get(hello.slot)
            if manager_id is None:
                await self.close_socket(
                    socket, NOT_FOUND, f"no team in slot {hello.slot} of this draft"
                )
                return
        if self.on_watch is not None:
            self.on_watch(caller)
        await _Connection(self, socket, draft_id, session, manager_id, hello, caller).run()

    async def tell_moved(
        self, socket: Socket, caller: Caller, draft_id: str, manager_id: str | None = None
    ) -> bool:
        """If another draft took over ``draft_id``, say which (and where ``manager_id``'s
        team sits in it) and close. True if so."""
        newer = None if self._moved_to is None else self._moved_to(caller, draft_id, manager_id)
        if newer is None:
            return False
        new_id, slot = newer
        await self.send(socket, MovedMessage(draft_id=new_id, slot=slot).model_dump_json())
        await self.close_socket(socket, NOT_FOUND, "this draft moved to a new feed")
        return True

    async def _hello(self, socket: Socket) -> Hello | None:
        limits = self.limits
        try:
            message = await asyncio.wait_for(socket.receive(), limits.hello_seconds)
        except TimeoutError:
            await self.close_socket(socket, NO_HELLO, "no hello in time")
            return None
        except Exception:
            raise _GoneError from None
        if message.get("type") != "websocket.receive":
            raise _GoneError
        text = message.get("text")
        if isinstance(text, str) and len(text.encode()) <= limits.max_hello_bytes:
            with contextlib.suppress(ValidationError):
                return Hello.model_validate_json(text)
        await self.close_socket(
            socket, BAD_HELLO, 'the first message must be a hello: {"token": ..., "slot": ...}'
        )
        return None

    # ------------------------------------------------------------- sending

    async def send(self, socket: Socket, text: str) -> None:
        try:
            await asyncio.wait_for(socket.send_text(text), self.limits.send_seconds)
        except Exception:  # disconnected, or not reading (the timeout)
            raise _GoneError from None

    async def close_socket(self, socket: Socket, code: int, reason: str) -> None:
        with contextlib.suppress(Exception):
            await asyncio.wait_for(socket.close(code, _reason(reason)), self.limits.send_seconds)

    def live_frame(
        self, session: DraftSession, engine: DraftEngine, pause: Pause | None = None
    ) -> tuple[object, str]:
        """The board as a message, and a key that changes when it does."""
        feed = feed_state(session)
        error = None if session.error is None else str(session.error)
        key = (engine.version, feed, error, pause)
        cached = self._frames.get(session)
        if cached is None or cached[0] != key:
            message = LiveMessage(
                feed=feed,
                feed_error=error,
                snapshot=without_no_limit(engine.snapshot()),
                pause_start_minute=None if pause is None else pause[0],
                pause_end_minute=None if pause is None else pause[1],
                beat_seconds=self.limits.beat_seconds,
            )
            cached = (key, message.model_dump_json())
            self._frames[session] = cached
            self.frames_built += 1
        return cached

    # ------------------------------------------------------------- shutdown

    async def close(self, wait_seconds: float = 2.0) -> None:
        """Tell every connection the server is going down, and give them a moment to
        hear it. New connections are turned away from now on."""
        self._closing.set()
        with contextlib.suppress(TimeoutError):
            await asyncio.wait_for(self._nobody.wait(), wait_seconds)

    @property
    def closing(self) -> asyncio.Event:
        return self._closing


def _from_extension(socket: Socket) -> bool:
    headers: Mapping[str, str] = getattr(socket, "headers", {})
    return headers.get("origin", "").startswith(("chrome-extension://", "moz-extension://"))


class _Connection:
    """One client's channel after its hello: what it has been sent, and what next."""

    def __init__(
        self,
        channels: LiveChannels,
        socket: Socket,
        draft_id: str,
        session: DraftSession,
        manager_id: str | None,
        hello: Hello,
        caller: Caller,
    ) -> None:
        self.channels = channels
        self.caller = caller
        self.limits = channels.limits
        self.socket = socket
        self.draft_id = draft_id
        self.session = session
        self.manager_id = manager_id
        self.top = hello.top
        self.client = caller.key
        self.shown = not _from_extension(socket)
        """Until the page says it is hidden. The extension's panel doesn't count: it sits
        in an ESPN draft room that may be open with nobody at the computer."""
        check = channels.is_owner
        self.owner = check(caller)
        """Whether this caller is the operator: who gets the expert-rank mix."""
        self.sent_live: object = None
        self.sent_block: object = None
        """The session and the word on its auction block last sent."""
        self.sent_report: AvailabilityReport | None = None
        self.sent_refusal: object = None
        self.asking: asyncio.Task[AvailabilityReport] | None = None
        self.ask_after = 0.0
        self.advise = hello.advice
        self.advice_top = hello.advice_top
        self.wants_report = hello.report
        self.sent_advice: ServedAdvice | None = None
        self.sent_row_for: str | None = None
        """Whose auction row (the player up for bids) the advice last sent carried."""
        self.reasked_for: AvailabilityReport | None = None
        """The report advice was last asked again for (see :meth:`_advised`)."""
        self.replaced = 0
        """How many reports sent took the place of one for the same board (the past
        drafts were read, the user said who is picking for a team)."""
        self.advised_at_replaced = 0
        """``replaced`` when the advice last asked for was started."""
        self.sent_no_advice: object = None
        self.sent_news: tuple[DraftSession, int] | None = None
        """The session and the version of its news last sent."""
        self.advised_board: tuple[DraftSession, int] | None = None
        """The session and board version the advice last sent was for."""
        self.waiting_since: float | None = None
        """Since when the board shown has had no advice on it (``None``: it has, or
        none is asked for): how long the person waits is told to the advice service,
        for the server's monitor."""
        self.advising: asyncio.Task[ServedAdvice] | None = None
        self.advise_after = 0.0
        self.reopen_at = 0.0
        self.reopens = 0
        self.checked_at = 0.0
        """When the caller's key was last asked about (see :meth:`_out_of_time`)."""
        self.sent_at = channels.monotonic()
        """When this connection was last sent anything (see ``BEAT``)."""
        self.watching: DraftSession | None = None

    async def run(self) -> None:
        channels, limits, now = self.channels, self.limits, self.channels.monotonic
        deadline = now() + limits.max_seconds
        self.checked_at = now()
        channels._open.add(self)
        listening = asyncio.create_task(self._listen())
        closing = asyncio.create_task(channels.closing.wait())
        changed: asyncio.Task[bool] | None = None
        bidding: asyncio.Task[bool] | None = None
        watched: DraftSession | None = None
        try:
            while True:
                if await self._out_of_time(deadline):
                    return
                if await channels.tell_moved(
                    self.socket, self.caller, self.draft_id, self.manager_id
                ):
                    return
                # Subscribe, then look. Looking sends things, and a send can wait on a
                # slow client: a change made meanwhile must still wake the wait below.
                # (The wait is bound to this moment by the call, not by when the task
                # first runs.)
                if changed is None or watched is not self.session:
                    await stop_tasks(changed, bidding)
                    watched = self._watch(self.session)
                    changed = asyncio.create_task(watched.wait_changed())
                    bidding = asyncio.create_task(watched.wait_block_changed())
                elif bidding is None or bidding.done():
                    # The auction's block moved: watch for its next move, then send this.
                    bidding = asyncio.create_task(watched.wait_block_changed())
                if not await self._show():
                    return
                if channels.drafts is not None:
                    # A finished or lost draft must not keep holding a place of the
                    # account's limit just because its panel stays open.
                    if self.session.ended:
                        channels.drafts.end(self.caller, self.draft_id)
                    else:
                        channels.drafts.resume(self.caller, self.draft_id)
                if watched is not self.session:
                    continue  # the hub follows the draft as a new session: watch that one
                if now() - self.sent_at >= limits.beat_seconds:
                    await self.send(BEAT)
                waits: set[asyncio.Task[Any]] = {listening, closing, changed, bidding}
                if self.asking is not None:
                    waits.add(self.asking)
                if self.advising is not None:
                    waits.add(self.advising)
                beat_in = self.sent_at + limits.beat_seconds - now()
                pause = max(0.0, min(limits.tick_seconds, beat_in, deadline - now()))
                done, _ = await asyncio.wait(waits, timeout=pause, return_when="FIRST_COMPLETED")
                if await self._over(done, listening, closing):
                    return
                if changed.done():
                    # Something changed: predictions and advice may have too. Watch
                    # for the next change at once, before the sends below.
                    changed = asyncio.create_task(watched.wait_changed())
                    await self._board_changed()
                await self._collect()
        finally:
            channels._open.discard(self)
            self._unwatch()  # (nobody has this draft's panel open because of us)
            await stop_tasks(listening, closing, changed, bidding, self.asking, self.advising)

    def _watch(self, session: DraftSession) -> DraftSession:
        """Count this connection as a watcher of ``session`` (and of no other)."""
        self._unwatch()
        self.watching = session
        session.watchers += 1
        return session

    def _unwatch(self) -> None:
        if self.watching is not None:
            self.watching.watchers -= 1
            self.watching = None

    async def send(self, text: str) -> None:
        await self.channels.send(self.socket, text)
        self.sent_at = self.channels.monotonic()

    async def _out_of_time(self, deadline: float) -> bool:
        """Close the channel once its time is up, or once the caller's key no longer
        works (asked once a tick). True if it was closed."""
        channels, now = self.channels, self.channels.monotonic
        if now() >= deadline:
            await channels.close_socket(self.socket, TOO_OLD, "time limit; connect again")
            return True
        if (
            channels.still_valid is not None
            and self.caller.account is not None
            and now() - self.checked_at >= self.limits.tick_seconds
        ):
            self.checked_at = now()
            if not channels.still_valid(self.caller):
                await channels.close_socket(self.socket, UNAUTHORIZED, "this key no longer works")
                return True
        return False

    async def _over(
        self,
        done: set[asyncio.Task[Any]],
        listening: asyncio.Task[bool],
        closing: asyncio.Task[Any],
    ) -> bool:
        """Whether the wait ended the channel: the server is going down (it is closed),
        or the client left or said something it should not (it is closed)."""
        if closing in done:
            await self.channels.close_socket(self.socket, GOING_DOWN, "the server is going down")
            return True
        if listening in done:
            if listening.result():
                await self.channels.close_socket(
                    self.socket, SPOKE, "this channel only takes pick hints"
                )
            return True
        return False

    async def _board_changed(self) -> None:
        """Ask for the report and the advice again at once."""
        self.ask_after = self.advise_after = 0.0
        if self.asking is not None and not self.asking.done():
            # Waiting on the report for a board that has moved on: ask for the new one
            # now. (The service decides whether the simulation under way finishes
            # first; this only stops waiting on it.)
            asking, self.asking = self.asking, None
            await stop_tasks(asking)

    async def _collect(self) -> None:
        """Send on the report and the advice that have come in."""
        if self.asking is not None and self.asking.done():
            answer, self.asking = self.asking, None
            await self._answered(answer)
        if self.advising is not None and self.advising.done():
            advised, self.advising = self.advising, None
            await self._advised(advised)

    async def _listen(self) -> bool:
        """Wait for the client to leave (False), passing its pick hints on to the
        draft's feed. True if it said something else, or too many hints."""
        now = self.channels.monotonic
        tokens, at, ignored = float(HINT_BURST), now(), 0
        while True:
            try:
                message = await self.socket.receive()
            except Exception:
                return False
            if message.get("type") != "websocket.receive":
                return False
            shown = shown_hint(message.get("text"))
            if shown is None and not is_pick_seen(message.get("text")):
                return True
            if shown is not None:  # cheap, and the last word must count
                self.shown = shown
            tokens = min(float(HINT_BURST), tokens + (now() - at) * HINTS_PER_SECOND)
            at = now()
            if tokens < 1:
                ignored += 1
                if ignored > MAX_IGNORED_HINTS:
                    return True
                continue
            tokens -= 1
            if shown is None:
                self.session.look_now()

    async def _show(self) -> bool:
        """Send what is new and start what is needed. False once the channel is closed."""
        channels, now = self.channels, self.channels.monotonic
        session = self.session
        session.touch(self.client)  # a connected client is a reason to keep following the draft
        engine = session.engine
        clocks = channels.clocks
        pause = None if clocks is None else await clocks.pause(engine)
        key, frame = channels.live_frame(session, engine, pause)
        if (session, key) != self.sent_live:
            await self.send(sent_now(frame))
            self.sent_live = (session, key)
            # A new board waits for advice from here (one shown again, as when the feed
            # stops, does not; nor does a board that comes while one already waits:
            # the wait goes on from the first).
            if self.waiting_since is None and self.advised_board != (session, engine.version):
                self.waiting_since = now()
        await self._show_block(session)
        await self._show_news(session)
        feed = feed_state(session)
        if feed == "finished":
            if channels.advice is not None:
                channels.advice.places.release(self.draft_id)
            await self._send_report(session)
            await channels.close_socket(self.socket, DRAFT_OVER, "the draft is over")
            return False
        if feed == "stopped":
            return await self._reopen()
        self.reopens = 0
        if self.manager_id is not None and self.asking is None and now() >= self.ask_after:
            self.asking = asyncio.create_task(
                channels.predictions.availability(session, self.manager_id, client=self.client),
                name=f"channel-ask-{self.draft_id}",
            )
        if (
            self.advise
            and self.manager_id is not None
            and self.advising is None
            and now() >= self.advise_after
        ):
            self.advised_at_replaced = self.replaced
            self.advising = asyncio.create_task(
                self._advice(session, self.manager_id), name=f"channel-advise-{self.draft_id}"
            )
        return True

    async def _show_block(self, session: DraftSession) -> None:
        """Send the feed's latest word on the auction block, if this client hasn't had it."""
        news = session.block
        if news is None or (session, news) == self.sent_block:
            return
        message = BlockMessage(**dict(AuctionBlockNow.of(news)))
        await self.send(message.model_dump_json())
        self.sent_block = (session, news)
        await self._resend_for_block(session)

    @staticmethod
    def _block_key(session: DraftSession) -> str | None:
        news = session.block
        return None if news is None or news.block is None else news.block.player_key

    async def _send_advice(self, served: ServedAdvice) -> None:
        """Send ``served`` with the row of the player up for bids (an auction's)."""
        key = self._block_key(self.session)
        self.sent_row_for = key
        fields = dict(served.with_block(key).top(self.advice_top))
        await self.send(AdviceMessage(**fields).model_dump_json())

    async def _resend_for_block(self, session: DraftSession) -> None:
        """Someone else is up for bids and the advice sent has not got his row: send it
        again with it (the advice itself has not changed). Not while the board has moved
        past it: new advice is coming, and it will carry the row."""
        served = self.sent_advice
        if (
            served is None
            or served.advice.auction is None
            or session is not self.session
            or served.advice.engine_version != session.engine.version
            or self._block_key(session) == self.sent_row_for
        ):
            return
        await self._send_advice(served)

    def _news_key(self, session: DraftSession) -> str:
        return f"{session.engine.context.platform.value}:{self.draft_id}"

    async def _show_news(self, session: DraftSession) -> None:
        """Send the draft's news flags, if new ones have come in since the last send."""
        news = self.channels.advice.news if self.channels.advice is not None else None
        if news is None or not self.advise:
            return
        found = news.flags(self._news_key(session))
        if found.version == 0 or (session, found.version) == self.sent_news:
            return
        await self.send(NewsMessage(flags=found.flags).model_dump_json())
        self.sent_news = (session, found.version)

    async def _send_report(self, session: DraftSession) -> None:
        """The draft is over: send the report, if the client asked for one. Beats go on
        while it is worked out, so the client doesn't take the wait for a dead line."""
        if not self.wants_report:
            return
        self.wants_report = False  # once per connection, whatever comes of it
        detail = self._no_report_because()
        if detail is None:
            detail = await self._wait_for_report(session)
        if detail is not None:
            await self.send(ReportUnavailableMessage(detail=detail).model_dump_json())

    def _no_report_because(self) -> str | None:
        if self.channels.reports is None:
            return "draft reports are not set up on this server"
        return None

    async def _wait_for_report(self, session: DraftSession) -> str | None:
        """Send the report; or say why there is none (``None``: it was sent)."""
        channels, limits, now = self.channels, self.limits, self.channels.monotonic
        reports = channels.reports
        assert reports is not None  # noqa: S101 - _no_report_because made sure
        deadline = now() + limits.report_seconds
        while now() < deadline:
            asking = asyncio.create_task(
                reports.report(session, owner=self.owner, others=channels.picks_for(self.caller)),
                name=f"channel-report-{self.draft_id}",
            )
            try:
                while not asking.done():
                    pause = max(0.0, min(limits.beat_seconds, deadline - now()))
                    await asyncio.wait({asking}, timeout=pause)
                    if not asking.done():
                        if now() >= deadline:
                            break
                        await self.send(BEAT)
            finally:
                if not asking.done():
                    await stop_tasks(asking)
            if not asking.done() or asking.cancelled():
                break
            try:
                served = asking.result()
            except AdviceBusyError:
                await asyncio.sleep(min(limits.retry_seconds, max(0.0, deadline - now())))
                continue
            except (AdviceUnavailableError, ProjectionsUnavailableError) as exc:
                return str(exc)
            except Exception as exc:
                log.warning("no report for draft %s (%s)", self.draft_id, type(exc).__name__)
                return "the draft report could not be worked out"
            await self.send(ReportMessage(**dict(served)).model_dump_json())
            return None
        return "the draft report took too long; open the draft again to retry"

    async def _advice(self, session: DraftSession, manager_id: str) -> ServedAdvice:
        service = self.channels.advice
        if service is None:
            raise AdviceNotSetUpError("pick advice is not set up on this server")
        # Auctions cost the server next to nothing (no pick odds): no place needed.
        if session.engine.context.settings.draft_type is not DraftType.AUCTION and (
            not service.places.claim(self.draft_id, self.client)
        ):
            raise AdviceFullError("every place for advice is taken")
        return await service.advice(session, manager_id, client=self.client, owner=self.owner)

    async def _reopen(self) -> bool:
        """The feed gave up on the platform. Its last board has been sent; every so
        often, see whether the hub will follow the draft again."""
        channels, limits, now = self.channels, self.limits, self.channels.monotonic
        if now() < self.reopen_at:
            return True
        if self.reopens >= limits.max_reopens:
            await channels.close_socket(
                self.socket, UNAVAILABLE, "the draft can't be read right now"
            )
            return False
        self.reopens += 1
        self.reopen_at = now() + limits.reopen_seconds
        try:
            session, _engine = await channels.hub.engine(self.draft_id, viewer=self.client)
        except AdapterError:
            return True  # still down: the last board stands
        if session is not self.session:
            self.session = session
            asking, self.asking = self.asking, None
            advising, self.advising = self.advising, None
            await stop_tasks(asking, advising)
            self.ask_after = self.advise_after = 0.0
            return await self._show()
        return True

    async def _answered(self, task: asyncio.Task[AvailabilityReport]) -> None:
        """The predictions asked for have come back, one way or another."""
        limits, now = self.limits, self.channels.monotonic
        self.ask_after = now() + limits.tick_seconds
        try:
            report = task.result()
        except PredictionSupersededError:
            self.ask_after = 0.0  # stopped for the board as it is now: ask for that one
        except (PredictionBusyError, asyncio.CancelledError):
            self.ask_after = now() + limits.retry_seconds
        except PredictionsNotSetUpError as exc:
            await self._refuse(("server", str(exc)), str(exc))
        except PredictionUnavailableError as exc:
            await self._refuse((self.session, self.session.engine.version, str(exc)), str(exc))
        except KeyError:
            # The team is not in this draft any more (the feed restarted on a board
            # that has changed).
            self.manager_id = None
            await self._refuse(("team",), "this team is not in the draft any more")
        else:
            if report.engine_version != self.session.engine.version:
                self.ask_after = 0.0  # the board moved while it was worked out
            elif report is not self.sent_report:
                before, self.sent_report = self.sent_report, report
                same_board = before is not None and (before.engine_version == report.engine_version)
                if same_board:
                    self.replaced += 1
                shown = await odds_for_others(
                    report,
                    self.session.engine,
                    self.channels.picks_for(self.caller),
                    self.top,
                )
                message = AvailabilityMessage(report=shown)
                await self.send(message.model_dump_json())
                used = None if self.sent_advice is None else self.sent_advice.advice
                if used is not None and (
                    same_board
                    or used.odds_engine_version is None
                    or used.odds_engine_version < report.engine_version
                ):
                    # The advice sent used older odds, or odds for this board from
                    # before something changed: work it out again on these.
                    self.advise_after = 0.0

    async def _refuse(self, key: object, detail: str) -> None:
        if key != self.sent_refusal:
            self.sent_refusal = key
            message = UnavailableMessage(detail=detail)
            await self.send(message.model_dump_json())

    async def _advised(self, task: asyncio.Task[ServedAdvice]) -> None:
        """The advice asked for has come back, one way or another. Whatever went wrong
        with it, the board and the predictions carry on."""
        limits, now = self.limits, self.channels.monotonic
        self.advise_after = now() + limits.tick_seconds
        try:
            served = task.result()
        except PredictionSupersededError:
            self.advise_after = 0.0
        except AdviceFullError:
            self.advise_after = now() + self.channels.advice_places_retry()
            await self._busy()
        except (AdviceBusyError, PredictionBusyError, asyncio.CancelledError):
            self.advise_after = now() + limits.retry_seconds
        except AdviceNotSetUpError as exc:
            self.advise = False  # it will not be set up while this connection lasts
            await self._no_advice(("server",), str(exc))
        except AdviceUnavailableError as exc:
            self.advise_after = math.inf  # until the draft changes
            await self._no_advice((self.session, str(exc)), str(exc))
        except ProjectionsUnavailableError as exc:
            await self._no_advice(("projections",), str(exc))
        except KeyError:
            self.manager_id = None
            await self._refuse(("team",), "this team is not in the draft any more")
        except Exception as exc:
            # A fault in the advice is not a reason to take the board away. (The
            # service has logged it.) Nothing more is tried until the draft changes.
            log.warning(
                "no advice on the channel for draft %s (%s)", self.draft_id, type(exc).__name__
            )
            self.advise_after = math.inf
            await self._no_advice(
                (self.session, self.session.engine.version, "failed"),
                "the advice could not be worked out for this pick",
            )
        else:
            if served.advice.engine_version != self.session.engine.version:
                self.advise_after = 0.0  # the board moved while it was worked out
            elif served is not self.sent_advice and not self._outdone(served):
                self.sent_advice = served
                self.sent_no_advice = None
                await self._send_advice(served)
                # Checks for the next turn start in the background (never awaited).
                if self.channels.advice is not None and self.channels.advice.news is not None:
                    self.channels.advice.news.observe(
                        self._news_key(self.session), served.advice, self.caller.key
                    )
                self.advised_board = (self.session, served.advice.engine_version)
                if self.waiting_since is not None and self.channels.advice is not None:
                    self.channels.advice.waited(now() - self.waiting_since)
                    self.waiting_since = None
                odds = served.advice.odds_engine_version
                fresher = self.sent_report
                if (
                    fresher is not None
                    and fresher is not self.reasked_for
                    and fresher.engine_version == served.advice.engine_version
                    and (
                        odds is None
                        or odds < fresher.engine_version
                        or self.advised_at_replaced != self.replaced
                    )
                ):
                    # Odds for this board came while this advice was worked out on
                    # older ones (or on ones since replaced): work it out again on
                    # them now, not at the next tick.
                    # Once per report: if the advice still comes on older odds (the
                    # service may not hold the new report yet), the tick will do.
                    self.reasked_for = fresher
                    self.advise_after = 0.0

    def _outdone(self, served: ServedAdvice) -> bool:
        """Whether this is a quick answer and the advice last sent a finished one for the
        same team and board. Newer odds start the work again with a quick answer, which
        may name another player for a second and then go back: the finished one stands
        until the next finished one (at a tick)."""
        sent = self.sent_advice
        return (
            served.plan_pending
            and sent is not None
            and not sent.plan_pending
            and self.advised_board == (self.session, served.advice.engine_version)
            and sent.advice.engine_version == served.advice.engine_version
            and sent.advice.manager_id == served.advice.manager_id
        )

    async def _busy(self) -> None:
        """No place for advice yet: say so once (the panel keeps the board)."""
        self.waiting_since = None  # a wait for a place is not slow advice
        if self.sent_no_advice != "busy":
            self.sent_no_advice = "busy"
            await self.send(BusyMessage(detail=BUSY_TEXT).model_dump_json())

    async def _no_advice(self, key: object, detail: str) -> None:
        self.waiting_since = None  # no advice is coming: nobody is waiting for it
        if key != self.sent_no_advice:
            self.sent_no_advice = key
            message = AdviceUnavailableMessage(detail=detail)
            await self.send(message.model_dump_json())


# ------------------------------------------------------------------------ the route

router = APIRouter(prefix="/api/v1/sleeper", tags=["sleeper"])


@router.websocket("/drafts/{draft_id}/channel")
async def draft_channel(
    websocket: WebSocket, draft_id: Annotated[str, Path(pattern=r"^\d{1,25}$")]
) -> None:
    """The live channel for a draft (see this module's description for the messages)."""
    channels: LiveChannels = websocket.app.state.live_channels
    limit: ClientRateLimit = websocket.app.state.client_limit
    client = request_address(websocket)
    await channels.serve(
        websocket,
        draft_id,
        client,
        limited=limit.retry_after(client) is not None,
        cookie_token=websocket_session(websocket),
    )


def channels_for(
    hub: DraftHub,
    predictions: PredictionService,
    gate: Gate,
    limits: ChannelLimits | None = None,
    *,
    picks: Callable[[], ShownPicks | None],
    advice: AdviceService | None = None,
    reports: ReportService | None = None,
    drafts: DraftAllowance | None = None,
    may_read: Callable[[Caller, str], bool] | None = None,
    moved_to: MovedTo | None = None,
    clocks: DraftClocks | None = None,
) -> LiveChannels:
    """The channels of an app with this gate (its keys are the channel's). ``picks``: the
    app's average picks for people who may not see Sleeper's."""

    def picks_for(caller: Caller) -> ShownPicks | None:
        if gate.features.on_for_caller(caller, SITE_AVERAGE_PICKS):
            return None
        return picks() or ShownPicks(None, _no_list)

    return LiveChannels(
        hub,
        predictions,
        gate.check,
        limits,
        advice=advice,
        reports=reports,
        drafts=drafts,
        still_valid=gate.still_valid,
        may_read=may_read,
        moved_to=moved_to,
        is_owner=lambda caller: gate.features.on_for_caller(caller, EXPERT_MIX),
        picks_for=picks_for,
        clocks=clocks,
    )
