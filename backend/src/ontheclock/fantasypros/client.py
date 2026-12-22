"""A small, bounded reader for the FantasyPros v2 API.

FantasyPros' API terms allow personal, non-commercial use, one call a second and 100 calls
a day per key, and forbid redistributing the data and using historical player statistics.
So this client:

* reads the key from the ``FANTASYPROS_API_KEY`` environment variable only (never a
  file, never an argument, never printed or logged: error text carries a status code or
  an exception class, nothing else);
* talks to one host over https, refuses every redirect, and reads only the paths in
  :data:`ALLOWED_PATHS` (rankings, projections and news; the ``player-points`` and
  ``targets`` endpoints return historical player statistics and are never called);
* stops a body at ``MAX_BYTES`` and a call at ``TIMEOUT``;
* never retries (a retry would spend the daily quota).
"""

from __future__ import annotations

import json
import os
import re
from typing import Any

import httpx

KEY_VARIABLE = "FANTASYPROS_API_KEY"
BASE_URL = "https://api.fantasypros.com/v2/"
MAX_BYTES = 25_000_000
TIMEOUT = httpx.Timeout(connect=15.0, read=60.0, write=15.0, pool=15.0)
USER_AGENT = "ontheclock-fantasypros/1 (personal research)"

#: The only paths this module will request: ``json/nfl/<season>/<name>`` or ``json/nfl/news``.
ALLOWED_PATHS = re.compile(r"json/nfl/(?:\d{4}/(?:projections|consensus-rankings)|news)")
_KEY_SHAPE = re.compile(r"[A-Za-z0-9_\-]{8,128}")


class FantasyProsError(Exception):
    """A call that failed or was refused. The message never holds the key."""


class AuthError(FantasyProsError):
    """401 or 403: the key is wrong, or not approved for this use. Stops a run."""


class QuotaError(FantasyProsError):
    """429: a rate or daily limit was hit. Stops a run."""


def read_key(environ: dict[str, str] | os._Environ[str] | None = None) -> str:
    """The key from the environment, checked for shape. Raises :class:`FantasyProsError`
    (without echoing the value) if it is missing or odd."""
    source = os.environ if environ is None else environ
    key = source.get(KEY_VARIABLE, "").strip()
    if not key:
        raise FantasyProsError(
            f"{KEY_VARIABLE} is not set. Set it in your own PowerShell window "
            f"(`$env:{KEY_VARIABLE} = Read-Host`), never in chat or a file."
        )
    if not _KEY_SHAPE.fullmatch(key):
        raise FantasyProsError(f"{KEY_VARIABLE} does not look like an API key")
    return key


class FantasyProsClient:
    """Use as ``async with FantasyProsClient(key) as client``."""

    def __init__(self, key: str, *, transport: httpx.AsyncBaseTransport | None = None) -> None:
        if not _KEY_SHAPE.fullmatch(key):
            raise FantasyProsError("the API key does not look like a key")
        self._http = httpx.AsyncClient(
            base_url=BASE_URL,
            headers={"x-api-key": key, "user-agent": USER_AGENT, "accept": "application/json"},
            timeout=TIMEOUT,
            follow_redirects=False,
            transport=transport,
        )

    async def __aenter__(self) -> FantasyProsClient:
        return self

    async def __aexit__(self, *exc: object) -> None:
        await self._http.aclose()

    async def get(self, path: str, params: dict[str, str]) -> Any:
        """One GET. Returns the decoded JSON. Raises :class:`FantasyProsError` (or a
        subclass) for anything else, with a message that has no key in it."""
        if not ALLOWED_PATHS.fullmatch(path):
            raise FantasyProsError(f"path not allowed: {path!r}")
        try:
            async with self._http.stream("GET", path, params=params) as response:
                status = response.status_code
                if status in (401, 403):
                    raise AuthError(f"HTTP {status}: the key was refused (wrong, or not approved)")
                if status == 429:
                    raise QuotaError("HTTP 429: a rate or daily limit was hit")
                if status >= 300:
                    raise FantasyProsError(f"HTTP {status}")
                body = bytearray()
                async for chunk in response.aiter_bytes():
                    body += chunk
                    if len(body) > MAX_BYTES:
                        raise FantasyProsError(f"answer larger than {MAX_BYTES} bytes")
        except httpx.HTTPError as exc:
            # The exception class only: httpx messages can echo a URL.
            raise FantasyProsError(f"request failed ({type(exc).__name__})") from None
        try:
            return json.loads(body)
        except ValueError:
            raise FantasyProsError("answer was not JSON") from None
