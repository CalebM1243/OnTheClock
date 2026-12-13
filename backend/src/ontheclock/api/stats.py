"""``GET /api/v1/stats``: the measured numbers the stats page (``/app/stats/``) shows.

Closed like the rest of the API (an account's key or the shared token) unless
``ONTHECLOCK_STATS_PUBLIC=true``, which opens this one route to anyone so the page can
be shown publicly. Either way it is counted against the per-client request limit, and
it only ever answers the checked-in ``showcase/scoreboard.json``: nothing about any
account or draft.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, FastAPI, Request

from ontheclock.api.security import limit_client, require_token
from ontheclock.config import Settings
from ontheclock.showcase import Scoreboard, load_scoreboard

router = APIRouter(prefix="/api/v1", tags=["stats"])


def stats_gate(request: Request) -> None:
    """Let anyone in when the stats are public, else only a caller with a key."""
    settings: Settings = request.app.state.settings
    if not settings.stats_public:
        require_token(request)
    limit_client(request)


@router.get("/stats", response_model=Scoreboard, dependencies=[Depends(stats_gate)])
async def stats() -> Scoreboard:
    """The scoreboard's headline numbers, each with what it means and its source."""
    return load_scoreboard()


def add_routes(app: FastAPI) -> None:
    """Add the route, reading the data now: a broken file stops the server at start
    (and the deploy's check), not the page."""
    load_scoreboard()
    app.include_router(router)
