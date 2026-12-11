"""FastAPI application entry point (``uvicorn ontheclock.main:app``)."""

from __future__ import annotations

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI

from ontheclock import __version__
from ontheclock.adapters.sleeper import SleeperClient
from ontheclock.api import sleeper
from ontheclock.config import Settings, get_settings


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()
    logging.basicConfig(
        level=settings.log_level.upper(),
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        async with SleeperClient(
            base_url=settings.sleeper_base_url,
            timeout_seconds=settings.sleeper_timeout_seconds,
        ) as client:
            app.state.sleeper_client = client
            yield

    app = FastAPI(title="OnTheClock", version=__version__, lifespan=lifespan)
    app.include_router(sleeper.router)

    @app.get("/healthz", tags=["ops"])
    async def healthz() -> dict[str, str]:
        """Liveness probe for Railway / Docker."""
        return {"status": "ok", "version": __version__, "environment": settings.environment}

    return app


app = create_app()
