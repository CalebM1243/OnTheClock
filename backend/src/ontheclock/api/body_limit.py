"""A ceiling on every request body, applied before anything reads it.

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
(:data:`LARGER`), which check its own token and size as it streams.
"""

from __future__ import annotations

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

LARGER: tuple[tuple[str, int], ...] = (
    ("/api/v1/admin/models", MAX_UPLOAD_BYTES),
    ("/api/v1/admin/rewind", MAX_PACK_BYTES),
)
"""Path prefixes allowed more than :data:`DEFAULT_LIMIT` (they cap the body themselves)."""

_MAX_LENGTH_DIGITS = 18


def limit_for(path: str) -> int:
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
    """Pure ASGI middleware (no buffering): see the module's docstring."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        limit = limit_for(scope.get("path", ""))
        declared = _declared(scope)
        if declared is False or (isinstance(declared, int) and declared > limit):
            await _refuse(send, limit)
            return

        seen = 0
        refused = False
        started = False

        async def limited_receive() -> Message:
            nonlocal seen, refused
            if refused:
                return {"type": "http.disconnect"}
            message = await receive()
            if message["type"] == "http.request":
                seen += len(message.get("body", b""))
                if seen > limit:
                    refused = True
                    if not started:
                        await _refuse(send, limit)
                    # The app stops reading: to it the client has gone.
                    return {"type": "http.disconnect"}
            return message

        async def guarded_send(message: Message) -> None:
            nonlocal started
            if refused:
                return  # the 413 has been sent; the app's own answer is dropped
            if message["type"] == "http.response.start":
                started = True
            await send(message)

        try:
            await self.app(scope, limited_receive, guarded_send)
        except Exception:
            if not refused:
                raise
            # The app failed on the body it was cut off from: the 413 is the answer.


async def _refuse(send: Send, limit: int) -> None:
    body = json.dumps({"detail": f"the body may be at most {limit} bytes"}).encode()
    await send(
        {
            "type": "http.response.start",
            "status": 413,
            "headers": [
                (b"content-type", b"application/json"),
                (b"content-length", str(len(body)).encode()),
                (b"connection", b"close"),
            ],
        }
    )
    await send({"type": "http.response.body", "body": body})
