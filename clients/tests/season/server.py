"""The real server with a clock moved from outside, for the short season (season.ts).

POST /_step?at=<ISO time> moves the clock forward. Google and the schedule file are
answered by the stand-in in season.ts, at STAND_IN (``http://127.0.0.1:<port>``). No
clock setting exists in the product: only this file moves time.
"""

from __future__ import annotations

import datetime as dt
import json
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
from fastapi import Request  # noqa: E402
from pydantic import ValidationError  # noqa: E402

import ontheclock.signin  # noqa: E402
import ontheclock.waivers.matchup  # noqa: E402
from ontheclock.adapters.sleeper import whole  # noqa: E402
from ontheclock.adapters.sleeper.client import SleeperClient  # noqa: E402
from ontheclock.api import injury_luck  # noqa: E402
from ontheclock.api.waivers import EspnWeekUpload, _LeagueKeepers, _LeagueName  # noqa: E402
from ontheclock.luck.health import Files, HealthStore  # noqa: E402
from ontheclock.luck.injuries import Health  # noqa: E402
from ontheclock.practice.espn import EspnPracticeSnapshot  # noqa: E402
from ontheclock.rivalry.espn import EspnRivalrySnapshot  # noqa: E402
from ontheclock.sessions import espn_players  # noqa: E402
from ontheclock.transactions.espn import EspnHistorySnapshot  # noqa: E402

UPLOADS = {
    # The league's name and keeper count are read apart from the snapshot.
    "waivers": (EspnWeekUpload, _LeagueName, _LeagueKeepers),
    "transactions": (EspnHistorySnapshot,),
    "rivalries": (EspnRivalrySnapshot,),
    "practice": (EspnPracticeSnapshot,),
}

whole.MIN_PROJECTED = whole.MIN_INJURED = 0  # a made-up season has fewer players
# So is its player list, which ESPN's players are matched by.
limits = espn_players.PlayerListLimits.__init__
names = limits.__code__.co_varnames[1 : limits.__code__.co_argcount]
limits.__defaults__ = tuple(
    1 if name == "min_players" else value
    for name, value in zip(names, limits.__defaults__ or (), strict=True)
)

STAND_IN = os.environ["STAND_IN"]
SleeperClient.__init__.__kwdefaults__["weekly_projections_url"] = STAND_IN
ontheclock.signin.GOOGLE_AUTH_URL = f"{STAND_IN}/google/auth"
ontheclock.signin.GOOGLE_TOKEN_URL = f"{STAND_IN}/google/token"
ontheclock.waivers.matchup.SOURCE_URL = f"{STAND_IN}/games.csv"
# Injury luck downloads nflverse files: the made-up season has nobody hurt.
HEALTHY = Health({}, frozenset(), frozenset(range(1, 19)))
injury_luck.HealthStore = lambda: HealthStore(lambda _season: Files(HEALTHY, HEALTHY))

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


def unknown(sent: object, read: object, at: str) -> list[str]:
    """The fields of an upload that the server's model let fall (it ignores those)."""
    if isinstance(sent, dict) and isinstance(read, dict):
        kept = {str(key): value for key, value in read.items()}
        return [
            name
            for key, value in sent.items()
            for name in (
                unknown(value, kept[key], f"{at}.{key}") if key in kept else [f"{at}.{key}"]
            )
        ]
    if isinstance(sent, list) and isinstance(read, list):
        return [name for a, b in zip(sent, read, strict=True) for name in unknown(a, b, at)]
    return []


@app.post("/_model")
async def model(route: str, request: Request) -> dict[str, list[str]]:
    """What the server's own model of an ESPN upload says against a made-up one."""
    sent = json.loads(await request.body())
    read: dict[str, object] = {}
    try:
        for one in UPLOADS[route]:
            found = one.model_validate(sent)
            read |= found.model_dump(mode="json", by_alias=True, exclude_unset=True)
    except ValidationError as error:
        wrong = [f"{'.'.join(map(str, e['loc']))}: {e['msg']}" for e in error.errors()[:5]]
        return {"faults": wrong}
    lost = unknown(sent, read, route)
    return {"faults": [f"the server has no field {name}" for name in sorted(set(lost))]}


# Ahead of the dashboard's catch-all route.
for _ in range(3):
    app.router.routes.insert(0, app.router.routes.pop())
logging.basicConfig(level=logging.WARNING)
uvicorn.run(app, host="127.0.0.1", port=int(os.environ["APP_PORT"]), log_level="warning")
