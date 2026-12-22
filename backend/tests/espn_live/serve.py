"""Run the server for the nightly ESPN mock draft test (clients/tests/espn-live).

    python -m tests.espn_live.serve PORT FEEDS_FILE live
    python -m tests.espn_live.serve PORT FEEDS_FILE rehearsal

The same app and uvicorn options as production, on 127.0.0.1 only. The extension in the
test's browser talks to it with the shared token in ``OTC_LIVE_TOKEN``; the test reads the
board it builds (``GET /api/v1/espn/feeds/{id}/live``) to check it against ESPN's page.
So that the test can find that board, every ESPN feed id the server is asked about is
written to FEEDS_FILE, one per line, as it is first seen.

``live``: real Sleeper (players, projections), as on Railway: tonight's code against
tonight's ESPN. ``rehearsal``: Sleeper is a fake answering from the recorded fixtures,
and today's date is pinned to when the recorded ESPN mock was drafted, so a rehearsal of
that mock gives the same board any day and needs nothing from the internet.
"""

from __future__ import annotations

import json
import os
import re
import sys
from datetime import date
from pathlib import Path
from typing import Any

import uvicorn
from pydantic import SecretStr

from ontheclock.config import Settings
from ontheclock.main import create_app
from ontheclock.sessions import advice as advice_module
from tests.espn_helpers import whole_list

FEED = re.compile(r"/api/v1/espn/feeds/(espn-[0-9a-f]{32})(?:/|$)")
FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "espn" / "replay"


class FeedIds:
    """ASGI middleware: notes each ESPN feed id a request names, once."""

    def __init__(self, app: Any, path: Path) -> None:
        self.app, self.path, self.seen = app, path, set[str]()

    async def __call__(self, scope: dict[str, Any], receive: Any, send: Any) -> None:
        if scope.get("type") in ("http", "websocket"):
            found = FEED.search(str(scope.get("path", "")))
            if found is not None and found.group(1) not in self.seen:
                self.seen.add(found.group(1))
                with self.path.open("a", encoding="utf-8") as out:
                    out.write(found.group(1) + "\n")
        await self.app(scope, receive, send)


def settings_for(mode: str, token: str, sleeper: str | None) -> Settings:
    common: dict[str, Any] = {
        "environment": "test",
        "api_token": SecretStr(token),
        "api_requests_per_minute": 100_000,
        "advice_projections": "sleeper",
        "prediction_workers": 1,
        "log_level": "WARNING",
    }
    if mode == "rehearsal":
        assert sleeper is not None
        common |= {
            "sleeper_base_url": f"{sleeper}/v1",
            "sleeper_projections_url": sleeper,
            "sleeper_retry_backoff_seconds": 0,
        }
    return Settings(**common)


def fake_sleeper() -> Any:
    """Sleeper's players and 2026 projections from the recorded fixtures."""
    from tests.chaos.fake_sleeper import FakeSleeper

    def load(name: str) -> Any:
        return json.loads((FIXTURES / name).read_text(encoding="utf-8"))

    fake = FakeSleeper()
    fake.set("/players/nfl", whole_list(load("sleeper_players.json")))
    projections = load("projections_2026.json")
    fake.projections["2026"] = projections
    return fake


def main() -> None:
    port, feeds, mode = int(sys.argv[1]), Path(sys.argv[2]), sys.argv[3]
    if mode not in ("live", "rehearsal"):
        raise SystemExit("mode is live or rehearsal")
    token = os.environ.get("OTC_LIVE_TOKEN", "")
    if len(token) < 16:
        raise SystemExit("set OTC_LIVE_TOKEN (16+ characters): the extension's key")
    feeds.write_text("", encoding="utf-8")
    sleeper = None
    if mode == "rehearsal":
        fake = fake_sleeper().__enter__()
        sleeper = f"http://127.0.0.1:{fake.port}"
        # The recorded mock was drafted in the off-season: 2026's projections stand in.
        advice_module._today = lambda: date(2026, 12, 12)
    app = FeedIds(create_app(settings_for(mode, token, sleeper)), feeds)
    uvicorn.run(
        app,
        host="127.0.0.1",
        port=port,
        ws_max_size=4096,
        access_log=False,
        log_level="warning",
    )


if __name__ == "__main__":
    main()
