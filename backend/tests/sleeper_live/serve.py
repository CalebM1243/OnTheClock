"""Run the server for the nightly Sleeper mock draft test (clients/tests/sleeper-live).

    python -m tests.sleeper_live.serve PORT SLEEPER_URL   # a rehearsal
    python -m tests.sleeper_live.serve PORT live          # the nightly live check

The same app and uvicorn options as production, on 127.0.0.1 only. The extension in the
test's browser talks to it with the shared token in ``OTC_LIVE_TOKEN``.

A rehearsal reads Sleeper at ``SLEEPER_URL`` (the test's stand-in Sleeper: ``/v1/...`` for
the draft API and ``/projections/nfl/...`` for projections) instead of Sleeper itself, and
today's date is pinned to when the recorded mocks were drafted (December 2026, the
off-season: 2026's projections stand in for 2027's), so it gives the same advice any day
and needs nothing from the internet. ``live`` reads Sleeper itself, as on Railway.
"""

from __future__ import annotations

import os
import sys
from datetime import date
from typing import Any

import uvicorn
from pydantic import SecretStr

from ontheclock.config import Settings
from ontheclock.main import create_app
from ontheclock.sessions import advice as advice_module


def settings_for(token: str, sleeper: str | None) -> Settings:
    """``sleeper``: the stand-in's address, or None for Sleeper itself."""
    common: dict[str, Any] = {
        "environment": "test",
        "api_token": SecretStr(token),
        "api_requests_per_minute": 100_000,
        "advice_projections": "sleeper",
        "prediction_workers": 1,
        "log_level": "WARNING",
    }
    if sleeper is not None:
        common |= {
            "sleeper_base_url": f"{sleeper}/v1",
            "sleeper_projections_url": sleeper,
            "sleeper_retry_backoff_seconds": 0,
        }
    return Settings(**common)


def main() -> None:
    port, where = int(sys.argv[1]), sys.argv[2].rstrip("/")
    sleeper = None if where == "live" else where
    if sleeper is not None and not sleeper.startswith("http://127.0.0.1:"):
        raise SystemExit("SLEEPER_URL is the stand-in on this machine (http://127.0.0.1:PORT)")
    token = os.environ.get("OTC_LIVE_TOKEN", "")
    if len(token) < 16:
        raise SystemExit("set OTC_LIVE_TOKEN (16+ characters): the extension's key")
    if sleeper is not None:
        # The recorded mocks were drafted in the off-season: 2026's projections stand in.
        advice_module._today = lambda: date(2026, 12, 12)
    uvicorn.run(
        create_app(settings_for(token, sleeper)),
        host="127.0.0.1",
        port=port,
        ws_max_size=4096,
        access_log=False,
        log_level="warning",
    )


if __name__ == "__main__":
    main()
