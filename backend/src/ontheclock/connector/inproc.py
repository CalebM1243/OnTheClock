"""Calling this app's own API as an account, from inside the process.

The connector's tools don't re-implement anything: each calls a route that already
exists, so its access checks, limits and validation are the ones already tested. The
call goes straight into the ASGI app (no network). Who it is for travels in a key of the
ASGI scope (:data:`ontheclock.api.security.CONNECTOR_SCOPE_KEY`) that
:func:`~ontheclock.api.security.require_token` accepts; the scope is built here, so
nothing from the network can set it.

Only calls on :data:`ALLOWED` (read-only routes, whole-path matches with strict
segments) are made. Anything else raises :class:`NotAllowedError` before a request is
built, however the path was arrived at.
"""

from __future__ import annotations

import asyncio
import json
import re
from collections.abc import MutableMapping
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlencode, urlsplit

from fastapi import FastAPI

from ontheclock.account_data import caller_key
from ontheclock.accounts import Account
from ontheclock.api.security import CONNECTOR_SCOPE_KEY, Caller, ConnectorGrant

_SEGMENT = r"[A-Za-z0-9_-]{1,64}"
_USER = r"[A-Za-z0-9_]{1,40}"
_API = "/api/v1"
ALLOWED: tuple[tuple[str, re.Pattern[str]], ...] = tuple(
    (method, re.compile(pattern))
    for method, pattern in (
        ("GET", rf"{_API}/espn/leagues"),
        ("GET", rf"{_API}/sleeper/users/{_USER}/leagues"),
        # The draft tools' own (:mod:`ontheclock.connector.draft_tools`).
        ("GET", rf"{_API}/board"),
        ("GET", rf"{_API}/board/notes"),
        ("GET", rf"{_API}/board/notes/order"),
        ("GET", rf"{_API}/practice/espn-leagues"),
        ("GET", rf"{_API}/sleeper/leagues/{_SEGMENT}/draft"),
        ("GET", rf"{_API}/sleeper/drafts/{_SEGMENT}/sheet"),
        ("POST", rf"{_API}/sheet"),
        *(
            ("GET", rf"{_API}/(?:sleeper|espn)/leagues/{_SEGMENT}/{tail}")
            for tail in (
                "lineup",
                "waivers",
                "trade-league",
                "playoff-odds",
                "power",
                "scouting",
                "rivalries",
                "transactions",
                "swap",
                "player",
                "players",
                "weeks-ahead",
            )
        ),
        ("POST", rf"{_API}/(?:sleeper|espn)/leagues/{_SEGMENT}/trade-analysis"),
    )
)
"""Every call a tool may make: method and whole path."""
MAX_ANSWER_BYTES = 8_000_000
CALL_SECONDS = 40.0
MAX_BODY_BYTES = 20_000


class NotAllowedError(ValueError):
    """The call is not on the list."""


class AnswerTooBigError(RuntimeError):
    pass


@dataclass(frozen=True)
class Answer:
    status: int
    data: Any
    """The JSON of the body (``None`` if it wasn't JSON)."""

    @property
    def detail(self) -> str | None:
        """The route's own ``detail`` text of an error, if it gave one."""
        if isinstance(self.data, dict) and isinstance(self.data.get("detail"), str):
            return str(self.data["detail"])
        return None


def allowed(method: str, path: str) -> bool:
    return any(m == method and pattern.fullmatch(path) for m, pattern in ALLOWED)


async def call_api(
    app: FastAPI,
    account: Account,
    method: str,
    path: str,
    *,
    query: dict[str, str | int] | None = None,
    body: Any = None,
) -> Answer:
    """Call one allowed route of ``app`` as ``account`` (already checked by the caller
    to be allowed to use the connector)."""
    if not allowed(method, path):
        raise NotAllowedError("that route is not one the connector may call")
    origin: str = app.state.settings.public_origin or "http://localhost"
    host = urlsplit(origin).netloc
    payload = b"" if body is None else json.dumps(body).encode()
    if len(payload) > MAX_BODY_BYTES:
        raise NotAllowedError("that request body is too big")
    headers = [(b"host", host.encode()), (b"accept", b"application/json")]
    if payload:
        headers += [
            (b"content-type", b"application/json"),
            (b"content-length", str(len(payload)).encode()),
        ]
    scope: dict[str, Any] = {
        "type": "http",
        "asgi": {"version": "3.0"},
        "http_version": "1.1",
        "method": method,
        "scheme": "https",
        "path": path,
        "raw_path": path.encode(),
        "root_path": "",
        "query_string": urlencode(query or {}).encode(),
        "headers": headers,
        "client": ("127.0.0.1", 0),
        "server": (host.split(":")[0], 443),
        "state": {},
        CONNECTOR_SCOPE_KEY: ConnectorGrant(Caller(caller_key(account.id), account)),
    }
    sent = False
    status = 500
    chunks: list[bytes] = []
    size = 0
    done = asyncio.Event()

    async def receive() -> MutableMapping[str, Any]:
        nonlocal sent
        if not sent:
            sent = True
            return {"type": "http.request", "body": payload, "more_body": False}
        await done.wait()
        return {"type": "http.disconnect"}

    async def send(message: MutableMapping[str, Any]) -> None:
        nonlocal status, size
        if message["type"] == "http.response.start":
            status = int(message["status"])
        elif message["type"] == "http.response.body":
            chunk = message.get("body", b"")
            size += len(chunk)
            if size > MAX_ANSWER_BYTES:
                raise AnswerTooBigError("the answer was too big")
            chunks.append(chunk)

    try:
        async with asyncio.timeout(CALL_SECONDS):
            await app(scope, receive, send)
    finally:
        done.set()
    raw = b"".join(chunks)
    try:
        data = json.loads(raw) if raw else None
    except ValueError:
        data = None
    return Answer(status, data)
