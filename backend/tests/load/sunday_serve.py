"""The server for the Sunday load test, in its own process:

    python -m tests.load.sunday_serve PORT SLEEPER_URL MODELS_DIR

As ``tests.chaos.serve`` (the same app and uvicorn options), with accounts, phone alerts
and the pieces a Sunday needs, all pointed at stand-ins on this machine:

* ``ONTHECLOCK_SUNDAY_DATA``: the folder for the accounts file and what is kept;
* ``ONTHECLOCK_SUNDAY_PUSH``: the port of the stand-in push service (the one address
  alerts may be sent to in this process, ``http://127.0.0.1:PORT/...``);
* the alert loop's clock runs from ``ALERT_START`` (Sunday 10:50 a.m. in Chicago) at
  real speed, so the first kickoff is 40 minutes away when the run starts, and so does
  the schedule's (who can be added now). The lineup keeps the real clock;
* the NFL schedule file is the copy in ``tests/fixtures`` (no kickoffs, no alerts), and
  nothing else on the internet can be read (``tests/offline.py``).
"""

from __future__ import annotations

import os
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

ADMIN_TOKEN = "load-test-admin-token-0123456789abcdef"
DATA_KEY = "load-test-data-key-0123456789abcdef0123456789abcdef"


def main() -> None:
    import httpx
    import uvicorn

    from ontheclock.adapters.sleeper import client as sleeper_client
    from ontheclock.adapters.sleeper import whole
    from ontheclock.alerts_push import loop as alert_loop
    from ontheclock.alerts_push import webpush
    from ontheclock.api import waivers as espn_routes
    from ontheclock.config import Settings
    from ontheclock.main import create_app
    from ontheclock.waivers.matchup import GameLines
    from tests.conftest import FIXTURES
    from tests.load.sunday import ALERT_START
    from tests.load.sunday_live import ESPN_READ_AGO, schedule_with

    port, sleeper = int(sys.argv[1]), sys.argv[2]
    data = Path(os.environ["ONTHECLOCK_SUNDAY_DATA"])
    push = f"http://127.0.0.1:{os.environ['ONTHECLOCK_SUNDAY_PUSH']}/"

    # The push stand-in is the one address that is allowed here (it is http, local).
    webpush.allowed_endpoint = lambda url: url.startswith(push) and len(url) < 400

    whole.MIN_INJURED = 0  # nobody is hurt in the made-up season

    # Weekly projections are read from a fixed host: send them to the stand-in.
    original = sleeper_client.SleeperClient.__init__

    def init(self: object, *args: object, **kwargs: object) -> None:
        kwargs["weekly_projections_url"] = sleeper
        original(self, *args, **kwargs)  # type: ignore[arg-type]

    sleeper_client.SleeperClient.__init__ = init  # type: ignore[method-assign]

    # ``--live``: the games are on by the real clock, so nothing is shifted, and the ESPN
    # leagues were read a while before the run started.
    live = os.environ.get("ONTHECLOCK_SUNDAY_LIVE")
    shift = datetime.fromisoformat(ALERT_START) - datetime.now(UTC)
    schedule = (FIXTURES / "schedule-2026-venues.csv").read_bytes()
    if live:
        shift = timedelta(0)
        schedule = schedule_with(schedule, datetime.fromisoformat(live))
        keep = espn_routes.keep_espn_week  # type: ignore[attr-defined]

        def read_before(*args: Any, **kwargs: Any) -> None:
            app, caller, league, snapshot, read_at, *rest = args
            keep(app, caller, league, snapshot, read_at - ESPN_READ_AGO, *rest, **kwargs)

        espn_routes.keep_espn_week = read_before  # type: ignore[attr-defined]
    loop_init = alert_loop.AlertLoop.__init__

    def loop_started(self: object, *args: object, **kwargs: object) -> None:
        kwargs["clock"] = lambda: datetime.now(UTC) + shift
        loop_init(self, *args, **kwargs)  # type: ignore[arg-type]

    alert_loop.AlertLoop.__init__ = loop_started  # type: ignore[method-assign]

    lines_init = GameLines.__init__

    def lines_read(self: object, *args: object, **kwargs: object) -> None:
        # Who can be added now follows the Sunday's clock, as on the day.
        kwargs["clock"] = lambda: datetime.now(UTC) + shift
        kwargs["client"] = httpx.AsyncClient(
            transport=httpx.MockTransport(lambda _: httpx.Response(200, content=schedule))
        )
        lines_init(self, *args, **kwargs)  # type: ignore[arg-type]

    GameLines.__init__ = lines_read  # type: ignore[method-assign]

    settings = Settings(
        environment="test",
        api_requests_per_minute=100_000,
        sleeper_base_url=f"{sleeper}/v1",
        sleeper_projections_url=sleeper,
        sleeper_retry_backoff_seconds=0,
        advice_projections="off",
        accounts_db=data / "accounts.sqlite3",
        kept_dir=data / "kept",
        admin_token=ADMIN_TOKEN,  # type: ignore[arg-type]
        data_key=DATA_KEY,  # type: ignore[arg-type]
        log_level="WARNING",
    )
    uvicorn.run(
        create_app(settings),
        host="127.0.0.1",
        port=port,
        ws_max_size=4096,
        access_log=False,
        log_level="warning",
    )


if __name__ == "__main__":
    main()
