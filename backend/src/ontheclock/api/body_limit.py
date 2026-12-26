"""A ceiling and a deadline on every request body, applied before anything reads it.

FastAPI reads a route's whole JSON body (``request.json()``) *before* it runs the
route's dependencies, so a route with a body parameter (``body: Model``) buffers what
it is sent before the token check ever runs: an unauthenticated client could make the
server hold an unbounded body in memory (security review of the league features,
December 2026). Routes that read their body themselves (``espn._body``) cap it, but
only after authentication and only for those routes.

This middleware sits in front of every route: a body over :data:`DEFAULT_LIMIT`
(the largest any route takes) is refused with 413, by its ``Content-Length`` when it
declares one, else as it streams in, before the app sees more of it. Routes keep their
own, smaller caps. The bigger allowances are the operator's model and rewind-pack uploads
(:data:`LARGER`), which check their own token, size and time as the body streams.

Two more bounds, for the same reason (the app holds a body before it knows whose it is):

* a body must be complete within :data:`BODY_SECONDS`, or the request ends with 408;
* without a key or session that lets someone in, only :data:`UNKNOWN_LIMIT` is held. The
  rest is read and thrown away, and the answer is the 401 the route would have given, so
  a client whose key has ended still learns why.
"""

from __future__ import annotations

import asyncio
import json
from collections.abc import Awaitable, Callable, MutableMapping
from typing import Any

from ontheclock.model_upload import MAX_UPLOAD_BYTES
from ontheclock.rewind.data import MAX_PACK_BYTES

Scope = MutableMapping[str, Any]
Message = MutableMapping[str, Any]
Receive = Callable[[], Awaitable[Message]]
Send = Callable[[Message], Awaitable[None]]
ASGIApp = Callable[[Scope, Receive, Send], Awaitable[None]]

DEFAULT_LIMIT = 2_000_000
"""The largest body any route takes (an ESPN draft start, ``espn.MAX_START_BYTES``)."""

UNKNOWN_LIMIT = 16 * 1024
"""What is held of a body sent without a right key. The public routes (sign-in's code,
signing out) and the operator's forms and commands send well under this."""

BODY_SECONDS = 60.0
"""How long a whole body may take to arrive: 2 MB over a slow phone connection is well
under this. The operator's uploads (:data:`LARGER`) have their own, longer deadlines."""

LARGER: tuple[tuple[str, int], ...] = (
    ("/api/v1/admin/models", MAX_UPLOAD_BYTES),
    ("/api/v1/admin/rewind", MAX_PACK_BYTES),
)
"""Path prefixes allowed more than :data:`DEFAULT_LIMIT` (they cap the body themselves)."""

SMALLER: tuple[tuple[str, int], ...] = (
    ("/api/v1/problems", 12 * 1024),
    ("/api/v1/page-errors", 1024),
    ("/api/v1/account/league", 1024),
    ("/mcp", 12 * 1024),
)
"""Routes with a smaller ceiling: a problem report (open without a key: 2,000 characters and
a few short fields), a broken page's report (open without a key: a few short fields), a
followed league (three short fields), and Claude's connector (it checks its own token and is
sent a few hundred bytes)."""

_MAX_LENGTH_DIGITS = 18


def limit_for(path: str) -> int:
    for prefix, limit in SMALLER:
        if path == prefix or path.startswith(prefix + "/"):
            return limit
    for prefix, limit in LARGER:
        if path == prefix or path.startswith(prefix + "/"):
            return limit
    return DEFAULT_LIMIT


def _declared(scope: Scope) -> int | bool | None:
    """The declared ``Content-Length``: ``None`` when there is none, ``False`` when it
    is not a plain number (refused like an oversized one)."""
    for name, value in scope.get("headers", ()):
        if name.lower() == b"content-length":
            text = value.decode("latin-1").strip()
            if not text.isdecimal() or len(text) > _MAX_LENGTH_DIGITS:
                return False
            return int(text)
    return None


class BodyLimit:
    """Pure ASGI middleware (no buffering): see the module's docstring. ``known``: whether
    a request carries a key that lets someone in (asked only once its body has passed
    :data:`UNKNOWN_LIMIT`)."""

    def __init__(self, app: ASGIApp, known: Callable[[Scope], bool] = lambda scope: True) -> None:
        self.app = app
        self.known = known

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        limit = limit_for(scope.get("path", ""))
        declared = _declared(scope)
        if declared is False or (isinstance(declared, int) and declared > limit):
            await _answer(send, 413, _too_large(limit))
            return
        body = _Body(scope, receive, send, limit, self.known)
        try:
            await self.app(scope, body.receive, body.send)
        except Exception:
            if not body.refused:
                raise
            # The app failed on the body it was cut off from: the refusal is the answer.


class _Body:
    """One request's body on its way to the app."""

    def __init__(
        self,
        scope: Scope,
        receive: Receive,
        send: Send,
        limit: int,
        known: Callable[[Scope], bool],
    ) -> None:
        self._scope, self._receive, self._send = scope, receive, send
        self._limit = limit
        self._known = known
        own_bounds = limit > DEFAULT_LIMIT  # LARGER: the route checks token and time itself
        self._checked = own_bounds
        self._timed = not own_bounds
        self._deadline: float | None = None
        self._seen = 0
        self._complete = False
        self._started = False
        self.refused = False

    async def receive(self) -> Message:
        if self.refused:
            return {"type": "http.disconnect"}
        if self._complete:
            # The body is in: what is left to hear is the client leaving, at any time.
            return await self._receive()
        if self._timed and self._deadline is None:
            # From the first read: time the route spent before it is not the client's.
            self._deadline = asyncio.get_running_loop().time() + BODY_SECONDS
        try:
            async with asyncio.timeout_at(self._deadline):
                message = await self._next()
                if self._seen > self._limit:
                    return await self._refuse(413, _too_large(self._limit))
                if not self._checked and self._seen > UNKNOWN_LIMIT:
                    self._checked = True
                    if not self._known(self._scope):
                        return await self._turn_away(message)
        except TimeoutError:
            return await self._refuse(408, "the body took too long to arrive")
        if self._seen > self._limit:
            return await self._refuse(413, _too_large(self._limit))
        return message

    async def send(self, message: Message) -> None:
        if self.refused:
            return  # the refusal has been sent; the app's own answer is dropped
        if message["type"] == "http.response.start":
            self._started = True
        await self._send(message)

    async def _next(self) -> Message:
        message = await self._receive()
        if message["type"] == "http.request":
            self._seen += len(message.get("body", b""))
            self._complete = not message.get("more_body", False)
        else:
            self._complete = True
        return message

    async def _turn_away(self, message: Message) -> Message:
        """Read the rest without keeping it (a client still sending may never see an
        answer that comes before it is done), then say 401."""
        while not self._complete and self._seen <= self._limit:
            message["body"] = b""  # not even this piece, while waiting for the next
            message = await self._next()
        if message["type"] == "http.disconnect":
            return message
        if self._seen > self._limit:
            return await self._refuse(413, _too_large(self._limit))
        return await self._refuse(401, "Missing or wrong API key.")

    async def _refuse(self, status: int, detail: str) -> Message:
        """Answer for the app, unless it has begun to; to the app the client has gone."""
        self.refused = True
        if not self._started:
            await _answer(self._send, status, detail)
        return {"type": "http.disconnect"}


def _too_large(limit: int) -> str:
    return f"the body may be at most {limit} bytes"


async def _answer(send: Send, status: int, detail: str) -> None:
    body = json.dumps({"detail": detail}).encode()
    headers = [
        (b"content-type", b"application/json"),
        (b"content-length", str(len(body)).encode()),
        (b"connection", b"close"),
    ]
    if status == 401:
        headers.append((b"www-authenticate", b"Bearer"))
    await send({"type": "http.response.start", "status": status, "headers": headers})
    await send({"type": "http.response.body", "body": body})
