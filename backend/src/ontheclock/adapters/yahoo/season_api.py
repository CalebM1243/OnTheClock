"""Reads from Yahoo's Fantasy API with one person's sign-in. **Reads only**: this client
can send nothing but GET, and only to the address it was made with.

Every call takes a turn at the server's one limiter for Yahoo. When Yahoo says it has been
asked too often (HTTP 999, its own code for that, or 429) nobody's call goes out for
:data:`PAUSE_SECONDS`. An answer is never logged, and neither is the token or the address
(a league's number is in it).
"""

from __future__ import annotations

import asyncio
import json
import logging
import time
from collections.abc import Awaitable, Callable
from typing import Any

import httpx

from ontheclock import __version__, outside
from ontheclock.adapters.errors import (
    NotFoundError,
    PlatformUnavailableError,
    RequestBudgetExceededError,
    UnexpectedPayloadError,
)
from ontheclock.adapters.ratelimit import Limiter
from ontheclock.adapters.yahoo.answers import content

log = logging.getLogger(__name__)

API_URL = "https://fantasysports.yahooapis.com/fantasy/v2"
MAX_BYTES = 3_000_000
"""A 20-team league's rosters with a week's stats are about half of this (our estimate)."""
TIMEOUT_SECONDS = 15.0
PAUSE_SECONDS = 150.0
"""How long nobody asks Yahoo anything once it says "too often"."""
TOO_OFTEN = frozenset({429, 999})
ATTEMPTS = 2

Token = Callable[[bool], Awaitable[str]]
"""The person's access token; ``True`` asks for a new one (the last was refused)."""


class YahooError(Exception):
    """Marks an error as Yahoo's, so that a page names the right place."""


class YahooUnavailableError(YahooError, PlatformUnavailableError):
    """Yahoo could not be reached, kept failing, or asked for a pause."""


class YahooBusyError(YahooUnavailableError, RequestBudgetExceededError):
    """Nobody asked Yahoo: too many of our own questions to it are waiting already."""


class YahooPayloadError(YahooError, UnexpectedPayloadError):
    """Yahoo answered with something that can't be read."""


class YahooNotFoundError(YahooError, NotFoundError):
    """No such league, or not one this person is in."""


class YahooSignedOutError(YahooError, PlatformUnavailableError):
    """The person has not connected Yahoo, or has taken the permission back."""


class YahooRefusedError(YahooError, PlatformUnavailableError):
    """Yahoo does not let this server use its Fantasy API."""


class YahooApi:
    """One for the server; every call says whose token it uses."""

    def __init__(
        self,
        *,
        base_url: str = API_URL,
        limiter: Limiter | None = None,
        transport: httpx.AsyncBaseTransport | None = None,
        monotonic: Callable[[], float] = time.monotonic,
        backoff_seconds: float = 0.5,
    ) -> None:
        self._base_url = base_url.rstrip("/")
        self._limiter = limiter
        self._monotonic = monotonic
        self._backoff = backoff_seconds
        self._paused_until = float("-inf")
        self._http = httpx.AsyncClient(
            timeout=TIMEOUT_SECONDS,
            transport=transport,
            follow_redirects=False,
            headers={"User-Agent": f"OnTheClock/{__version__}", "Accept": "application/json"},
        )
        self.calls = 0

    async def aclose(self) -> None:
        await self._http.aclose()

    @property
    def paused(self) -> bool:
        return self._monotonic() < self._paused_until

    async def get(self, path: str, token: Token, attempts: int = ATTEMPTS) -> dict[str, Any]:
        """What Yahoo has at ``path``, tidied (:func:`~.answers.content`)."""
        bearer = await token(False)
        renewed = False
        for attempt in range(1, attempts + 1):
            status, body = await self._send(path, bearer)
            if status == 401 and not renewed and not _not_a_member(body):
                bearer, renewed = await token(True), True
                status, body = await self._send(path, bearer)
            if status == 200:
                try:
                    content = await _read(body)
                except YahooPayloadError:
                    outside.bad(outside.YAHOO)
                    raise
                outside.good(outside.YAHOO)
                return content
            if status == 0 or status >= 500 or status in TOO_OFTEN:
                outside.bad(outside.YAHOO)
            self._refuse(status, body)
            if attempt < attempts:
                await asyncio.sleep(self._backoff * attempt)
        raise YahooUnavailableError("Yahoo kept failing")

    async def _send(self, path: str, bearer: str) -> tuple[int, bytes]:
        """``(status, body)``; status 0 when Yahoo could not be reached."""
        if self.paused:
            raise YahooUnavailableError("Yahoo asked for a pause")
        if self._limiter is not None:
            try:
                await self._limiter.acquire()
            except RequestBudgetExceededError as exc:
                raise YahooBusyError(str(exc)) from exc
        self.calls += 1
        try:
            async with self._http.stream(
                "GET",
                f"{self._base_url}{path}",
                params={"format": "json"},
                headers={"Authorization": f"Bearer {bearer}"},
            ) as answer:
                body = bytearray()
                async for part in answer.aiter_bytes():
                    body += part
                    if len(body) > MAX_BYTES:
                        raise YahooPayloadError("Yahoo's answer is too long")
                return answer.status_code, bytes(body)
        except httpx.TransportError as exc:
            log.warning("Yahoo could not be reached (%s)", type(exc).__name__)
            return 0, b""

    def _refuse(self, status: int, body: bytes) -> None:
        """Raise for an answer that asking again won't change."""
        if status in TOO_OFTEN:
            self._paused_until = self._monotonic() + PAUSE_SECONDS
            log.warning("Yahoo says it is asked too often (HTTP %d): pausing", status)
            raise YahooUnavailableError("Yahoo asked for a pause")
        if status in (400, 404) or (status in (401, 403) and _not_a_member(body)):
            raise YahooNotFoundError("Yahoo has no such league for this account")
        if status == 401:
            raise YahooSignedOutError("Yahoo no longer accepts this sign-in")
        if status == 403:
            outside.bad(outside.YAHOO)
            log.warning("Yahoo refuses this server's app (HTTP 403)")
            raise YahooRefusedError("Yahoo does not let this server read leagues")
        if 200 < status < 500:
            raise YahooUnavailableError(f"Yahoo answered HTTP {status}")


def _not_a_member(body: bytes) -> bool:
    """Whether a refusal is about the league (someone else's private one)."""
    return b"not in this league" in body[:4000].lower()


async def _read(body: bytes) -> dict[str, Any]:
    def work() -> dict[str, Any]:
        try:
            return content(json.loads(body))
        except (ValueError, RecursionError):
            raise YahooPayloadError("Yahoo's answer is not JSON") from None
        except UnexpectedPayloadError as exc:
            raise YahooPayloadError(str(exc)) from None

    # A league's rosters are up to a couple of megabytes.
    return await asyncio.to_thread(work) if len(body) > 100_000 else work()
