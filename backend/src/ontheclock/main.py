"""FastAPI application entry point (``uvicorn ontheclock.main:app``)."""

from __future__ import annotations

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI

from ontheclock import __version__
from ontheclock.adapters.ratelimit import RateLimiter
from ontheclock.adapters.sleeper import SleeperClient
from ontheclock.api import sleeper
from ontheclock.api.security import ClientRateLimit
from ontheclock.config import Settings, get_settings


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()
    logging.basicConfig(
        level=settings.log_level.upper(),
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    # httpx logs every outgoing URL at INFO: one line per poll, and some URLs hold
    # account ids. The Sleeper client redacts those lines; the server doesn't want the
    # rest either.
    for noisy in ("httpx", "httpcore"):
        logging.getLogger(noisy).setLevel(max(logging.WARNING, logging.getLogger().level))

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        # One budget for every Sleeper call this process makes, whoever asked for it.
        limiter = RateLimiter(
            settings.sleeper_calls_per_minute,
            max_wait_seconds=settings.sleeper_max_wait_seconds,
        )
        async with SleeperClient(
            base_url=settings.sleeper_base_url,
            timeout_seconds=settings.sleeper_timeout_seconds,
            limiter=limiter,
        ) as client:
            app.state.sleeper_client = client
            app.state.sleeper_limiter = limiter
            yield

    if problem := settings.api_token_problem:
        # Refuse to start with a token that could be guessed; the message has no token.
        raise RuntimeError(problem)
    app = FastAPI(title="OnTheClock", version=__version__, lifespan=lifespan)
    app.state.settings = settings
    app.state.client_limit = ClientRateLimit(settings.api_requests_per_minute)
    if settings.environment == "production" and settings.api_token is None:
        logging.getLogger(__name__).warning(
            "ONTHECLOCK_API_TOKEN is not set: the API answers 503 until it is"
        )
    app.include_router(sleeper.router)

    @app.get("/healthz", tags=["ops"])
    async def healthz() -> dict[str, str]:
        """Liveness probe for Railway / Docker."""
        return {"status": "ok", "version": __version__, "environment": settings.environment}

    return app


app = create_app()
