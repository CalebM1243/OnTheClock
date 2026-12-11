"""Who may call the API, and how often.

Each API request turns into several calls to a platform from this server's one IP
address, so an open, unlimited API would let anyone get that address blocked and break
every user's live draft. Three guards, all cheap:

* a **token** (``ONTHECLOCK_API_TOKEN``): when set, requests need
  ``Authorization: Bearer <token>``. In production the API refuses to work without one
  being configured, so a fresh deploy is closed, not open. A blank token counts as
  none, and production refuses to start with one shorter than 32 characters;
* a **per-client limit** on requests per minute, by client address. The address comes
  from the proxy's headers, which a client can forge unless the host overwrites them,
  so treat this one as a courtesy limit; the other two hold regardless;
* (in :mod:`ontheclock.adapters.ratelimit`) one budget for every platform call the
  process makes, so even valid clients together can't exceed the platform's limit.
"""

from __future__ import annotations

import secrets
import time
from collections import OrderedDict
from collections.abc import Callable

from fastapi import HTTPException, Request

from ontheclock.config import Settings

MAX_TRACKED_CLIENTS = 10_000
"""Memory bound: beyond this many client addresses, the ones seen longest ago are
forgotten (which only resets their allowance)."""


class ClientRateLimit:
    """A token bucket per client: ``per_minute`` requests a minute, bursts up to
    ``per_minute``."""

    def __init__(
        self,
        per_minute: int,
        *,
        max_clients: int = MAX_TRACKED_CLIENTS,
        monotonic: Callable[[], float] = time.monotonic,
    ) -> None:
        if per_minute < 1 or max_clients < 1:
            raise ValueError("per_minute and max_clients must be >= 1")
        self.per_minute = per_minute
        self._max_clients = max_clients
        self._monotonic = monotonic
        self._buckets: OrderedDict[str, tuple[float, float]] = OrderedDict()  # tokens, at

    def retry_after(self, client: str) -> float | None:
        """Count one request by ``client``. ``None`` if it may proceed, else the seconds
        until it may try again."""
        now = self._monotonic()
        tokens, at = self._buckets.pop(client, (float(self.per_minute), now))
        tokens = min(float(self.per_minute), tokens + (now - at) * self.per_minute / 60.0)
        allowed = tokens >= 1.0
        if allowed:
            tokens -= 1.0
        self._buckets[client] = (tokens, now)
        while len(self._buckets) > self._max_clients:
            self._buckets.popitem(last=False)
        return None if allowed else (1.0 - tokens) * 60.0 / self.per_minute

    def __len__(self) -> int:
        return len(self._buckets)


def token_problem(settings: Settings, sent: str | None) -> tuple[int, str] | None:
    """Why a caller who sent this token may not use the API, as an HTTP status and a
    message, or ``None`` if they may. One rule for requests and for the live channel."""
    if settings.api_token is None:
        if settings.environment == "production":
            return 503, "The API is closed: set ONTHECLOCK_API_TOKEN on the server."
        return None
    sent, expected = (sent or "").strip(), settings.api_token.get_secret_value()
    # An empty token never matches, whatever the settings hold (they turn a blank token
    # into "no token", so this is a second lock on the same door).
    matches = (
        bool(sent) and bool(expected) and secrets.compare_digest(sent.encode(), expected.encode())
    )
    return None if matches else (401, "Missing or wrong API token.")


def require_token(request: Request) -> None:
    """FastAPI dependency: enforce the API token."""
    scheme, _, sent = request.headers.get("Authorization", "").partition(" ")
    problem = token_problem(
        request.app.state.settings, sent if scheme.lower() == "bearer" else None
    )
    if problem is not None:
        status, detail = problem
        headers = {"WWW-Authenticate": "Bearer"} if status == 401 else None
        raise HTTPException(status_code=status, detail=detail, headers=headers)


def client_address(request: Request) -> str:
    """Who a request counts against, for the per-client limits."""
    return request.client.host if request.client else "unknown"


def limit_client(request: Request) -> None:
    """FastAPI dependency: enforce the per-client request limit."""
    limit: ClientRateLimit = request.app.state.client_limit
    client = client_address(request)
    wait = limit.retry_after(client)
    if wait is not None:
        raise HTTPException(
            status_code=429,
            detail="Too many requests; slow down.",
            headers={"Retry-After": str(max(int(wait + 0.999), 1))},
        )
