"""The real server with a clock moved from outside, for the short season (season.ts).

POST /_step?at=<ISO time> moves the clock forward. Google and the schedule file are
answered by the stand-in in season.ts, at STAND_IN (``http://127.0.0.1:<port>``). No
clock setting exists in the product: only this file moves time.
"""

from __future__ import annotations

import datetime as dt
import logging
import os
import time

_monotonic = time.monotonic
_offset = [0.0]
time.monotonic = lambda: _monotonic() + _offset[0]

import time_machine  # noqa: E402

START = dt.datetime.fromisoformat(os.environ["SEASON_START"])
travel = time_machine.travel(START, tick=True).start()

import uvicorn  # noqa: E402

import ontheclock.signin  # noqa: E402
import ontheclock.waivers.matchup  # noqa: E402
from ontheclock.adapters.sleeper import whole  # noqa: E402
from ontheclock.adapters.sleeper.client import SleeperClient  # noqa: E402

whole.MIN_PROJECTED = whole.MIN_INJURED = 0  # a made-up season has fewer players

STAND_IN = os.environ["STAND_IN"]
SleeperClient.__init__.__kwdefaults__["weekly_projections_url"] = STAND_IN
ontheclock.signin.GOOGLE_AUTH_URL = f"{STAND_IN}/google/auth"
ontheclock.signin.GOOGLE_TOKEN_URL = f"{STAND_IN}/google/token"
ontheclock.waivers.matchup.SOURCE_URL = f"{STAND_IN}/games.csv"

from ontheclock.main import app  # noqa: E402


@app.post("/_step")
async def step(at: str) -> dict[str, str]:
    now = dt.datetime.fromisoformat(at)
    ahead = (now - dt.datetime.now(dt.UTC)).total_seconds()
    if ahead > 0:
        _offset[0] += ahead
        travel.move_to(now)
    return {"now": dt.datetime.now(dt.UTC).isoformat()}


@app.post("/_allow")
async def allow() -> dict[str, bool]:
    """The made-up person may sign in (sign-up is by invitation for now)."""
    app.state.accounts.allow_email("casey@example.com")
    return {"ok": True}


# Ahead of the dashboard's catch-all route.
for _ in range(2):
    app.router.routes.insert(0, app.router.routes.pop())
logging.basicConfig(level=logging.WARNING)
uvicorn.run(app, host="127.0.0.1", port=int(os.environ["APP_PORT"]), log_level="warning")
