"""Thin async HTTP client for Sleeper's public, read-only API.

No auth is needed. Sleeper's only published limit is "stay under 1,000 calls a minute per
IP"; one live draft polled every 3 seconds costs about 22 calls a minute, so the client
does not rate limit on its own yet. It does retry transient failures (timeouts, 429, 5xx)
with exponential backoff, and turns everything else into adapter errors.
"""

from __future__ import annotations

import asyncio
import logging
import re
from collections.abc import Awaitable, Callable
from types import TracebackType
from typing import Any, Self

import httpx
from pydantic import BaseModel, TypeAdapter, ValidationError

from ontheclock import __version__
from ontheclock.adapters.errors import (
    NotFoundError,
    PlatformUnavailableError,
    UnexpectedPayloadError,
)
from ontheclock.adapters.ratelimit import RateLimiter
from ontheclock.adapters.sleeper.schemas import (
    SleeperDraft,
    SleeperDraftSummary,
    SleeperLeague,
    SleeperPick,
    SleeperRoster,
    SleeperTradedPick,
    SleeperUser,
)

log = logging.getLogger(__name__)

DEFAULT_BASE_URL = "https://api.sleeper.app/v1"
_RETRY_STATUS = frozenset({429, 500, 502, 503, 504})
_LONG_ID = re.compile(r"\d{6,}")


def redact_ids(text: str) -> str:
    """Replace Sleeper ids (long digit runs: user, league, draft ids) with ``<id>``."""
    return _LONG_ID.sub("<id>", text)


_DRAFTS = TypeAdapter(list[SleeperDraft])
_DRAFT_SUMMARIES = TypeAdapter(list[SleeperDraftSummary])
_LEAGUES = TypeAdapter(list[SleeperLeague])
_PICKS = TypeAdapter(list[SleeperPick])
_TRADED = TypeAdapter(list[SleeperTradedPick])
_USERS = TypeAdapter(list[SleeperUser])
_ROSTERS = TypeAdapter(list[SleeperRoster])


class SleeperClient:
    """Typed access to the Sleeper endpoints the draft assistant needs.

    Use as an async context manager, or pass in a shared ``httpx.AsyncClient`` (the
    caller then owns its lifetime).
    """

    def __init__(
        self,
        *,
        base_url: str = DEFAULT_BASE_URL,
        http: httpx.AsyncClient | None = None,
        timeout_seconds: float = 10.0,
        max_attempts: int = 3,
        backoff_seconds: float = 0.5,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
        redact_logs: bool = False,
        limiter: RateLimiter | None = None,
    ) -> None:
        """``redact_logs`` keeps account ids out of logs and error messages (crawling).
        ``limiter`` is asked before every request, retries included; share one between
        everything in the process that talks to Sleeper."""
        if max_attempts < 1:
            raise ValueError("max_attempts must be >= 1")
        self._owns_http = http is None
        self._http = http or httpx.AsyncClient(
            timeout=timeout_seconds,
            headers={"User-Agent": f"OnTheClock/{__version__}"},
        )
        self._base_url = base_url.rstrip("/")
        self._max_attempts = max_attempts
        self._backoff_seconds = backoff_seconds
        self._sleep = sleep
        self._redact = redact_logs
        self._limiter = limiter

    async def __aenter__(self) -> Self:
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        await self.aclose()

    async def aclose(self) -> None:
        if self._owns_http:
            await self._http.aclose()

    # --------------------------------------------------------------- endpoints

    async def get_league(self, league_id: str) -> SleeperLeague:
        return _parse_one(SleeperLeague, await self._get_json(f"/league/{league_id}"), "league")

    async def get_league_users(self, league_id: str) -> list[SleeperUser]:
        return _parse_list(_USERS, await self._get_json(f"/league/{league_id}/users"), "users")

    async def get_league_rosters(self, league_id: str) -> list[SleeperRoster]:
        data = await self._get_json(f"/league/{league_id}/rosters")
        return _parse_list(_ROSTERS, data, "rosters")

    async def get_league_drafts(self, league_id: str) -> list[SleeperDraft]:
        data = await self._get_json(f"/league/{league_id}/drafts")
        return _parse_list(_DRAFTS, data, "drafts")

    async def get_draft(self, draft_id: str) -> SleeperDraft:
        return _parse_one(SleeperDraft, await self._get_json(f"/draft/{draft_id}"), "draft")

    async def get_draft_picks(self, draft_id: str) -> list[SleeperPick]:
        data = await self._get_json(f"/draft/{draft_id}/picks")
        return _parse_list(_PICKS, data, "picks")

    async def get_traded_picks(self, draft_id: str) -> list[SleeperTradedPick]:
        data = await self._get_json(f"/draft/{draft_id}/traded_picks")
        return _parse_list(_TRADED, data, "traded picks")

    async def get_user(self, username_or_id: str) -> SleeperUser:
        data = await self._get_json(f"/user/{username_or_id}")
        return _parse_one(SleeperUser, data, "user")

    async def get_user_drafts(self, user_id: str, season: str) -> list[SleeperDraftSummary]:
        """Every NFL draft the user was in for a season (league drafts and mocks)."""
        data = await self._get_json(f"/user/{user_id}/drafts/nfl/{season}")
        return _parse_list(_DRAFT_SUMMARIES, data, "user drafts")

    async def get_user_leagues(self, user_id: str, season: str) -> list[SleeperLeague]:
        data = await self._get_json(f"/user/{user_id}/leagues/nfl/{season}")
        return _parse_list(_LEAGUES, data, "user leagues")

    async def get_raw(self, path: str) -> Any:
        """Unparsed JSON for ``path``. Used to record test fixtures."""
        return await self._get_json(path)

    # --------------------------------------------------------------- transport

    async def _get_json(self, path: str) -> Any:
        url = f"{self._base_url}{path}"
        shown = redact_ids(path) if self._redact else path
        last_error = "no attempts made"
        for attempt in range(1, self._max_attempts + 1):
            if self._limiter is not None:
                await self._limiter.acquire()
            try:
                response = await self._http.get(url)
            except httpx.TransportError as exc:
                last_error = f"{type(exc).__name__}: {exc}"
                if self._redact:
                    last_error = redact_ids(last_error)
            else:
                if response.status_code == 404:
                    raise NotFoundError(f"Sleeper returned 404 for {shown}")
                if response.status_code in _RETRY_STATUS:
                    last_error = f"HTTP {response.status_code}"
                elif response.is_error:
                    raise PlatformUnavailableError(
                        f"Sleeper returned HTTP {response.status_code} for {shown}"
                    )
                else:
                    try:
                        data = response.json()
                    except ValueError as exc:
                        raise UnexpectedPayloadError(f"non-JSON response for {shown}") from exc
                    # Sleeper answers unknown ids with 200 and a literal ``null`` body.
                    if data is None:
                        raise NotFoundError(f"Sleeper has nothing at {shown}")
                    return data

            if attempt < self._max_attempts:
                delay = self._backoff_seconds * 2 ** (attempt - 1)
                log.warning(
                    "Sleeper GET %s failed (%s); retry %d/%d in %.1fs",
                    shown, last_error, attempt, self._max_attempts - 1, delay,
                )  # fmt: skip
                await self._sleep(delay)

        raise PlatformUnavailableError(
            f"Sleeper GET {shown} failed after {self._max_attempts} attempts: {last_error}"
        )


def _parse_one[M: BaseModel](model: type[M], data: Any, what: str) -> M:
    try:
        return model.model_validate(data)
    except ValidationError as exc:
        raise UnexpectedPayloadError(f"could not parse Sleeper {what}: {exc}") from exc


def _parse_list[T](adapter: TypeAdapter[list[T]], data: Any, what: str) -> list[T]:
    try:
        return adapter.validate_python(data)
    except ValidationError as exc:
        raise UnexpectedPayloadError(f"could not parse Sleeper {what}: {exc}") from exc
