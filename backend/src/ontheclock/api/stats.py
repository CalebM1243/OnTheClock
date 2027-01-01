"""``GET /api/v1/stats``: the measured numbers the stats page (``/app/stats/``) shows,
and ``GET /api/v1/strategies``: the draft strategies the strategies page
(``/app/strategies/``) shows.

Closed like the rest of the API (an account's key or the shared token) unless
``ONTHECLOCK_STATS_PUBLIC=true``, which opens these two routes to anyone so the page can
be shown publicly. Either way it is counted against the per-client request limit, and
they only ever answer the checked-in ``showcase/scoreboard.json`` and
``showcase/strategies.json``: nothing about any account or draft.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, FastAPI, Request

from ontheclock.api import placed_by_hand
from ontheclock.api.security import limit_client, require_token
from ontheclock.config import Settings
from ontheclock.showcase import Scoreboard, load_scoreboard
from ontheclock.showcase.strategies import Strategies, load_strategies
from ontheclock.usage.features import ABOUT, not_counted

router = APIRouter(prefix="/api/v1", tags=["stats"])


def stats_gate(request: Request) -> None:
    """Let anyone in when the stats are public, else only a caller with a key."""
    settings: Settings = request.app.state.settings
    if not settings.stats_public:
        require_token(request)
    limit_client(request)


@router.get("/stats", response_model=Scoreboard, dependencies=[Depends(stats_gate)])
@not_counted(ABOUT)
async def stats() -> Scoreboard:
    """The scoreboard's headline numbers, each with what it means and its source."""
    return load_scoreboard()


@router.get("/strategies", response_model=Strategies, dependencies=[Depends(stats_gate)])
@not_counted(ABOUT)
async def strategies() -> Strategies:
    """Draft strategies tested on real drafts, best first, each with its verdict."""
    return load_strategies()


def add_routes(app: FastAPI) -> None:
    """Add the routes, reading the data now: a broken file stops the server at start
    (and the deploy's check), not the page."""
    load_scoreboard()
    load_strategies()
    app.include_router(router)


INCLUDE = placed_by_hand
