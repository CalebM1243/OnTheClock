"""The live mode of the Sunday load test (issue #1929): its pace is the page's own, its
stand-ins do what the pages need, and what a page read again costs Sleeper is held."""

from __future__ import annotations

import json
import re
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient

from ontheclock.adapters.sleeper import client as sleeper_client
from ontheclock.adapters.sleeper.shared import SharedSleeperClient
from ontheclock.config import Settings
from ontheclock.main import create_app
from ontheclock.waivers.matchup import GameLines
from tests.conftest import FIXTURES
from tests.load import sunday, sunday_live

REPO = Path(__file__).parents[3]
# Whole paths, so .github/scripts/affected.py's test sees which files are read here.
LIVE_PACE = "clients/src/league/live-pace.ts"
KEEP_CURRENT = "clients/src/league/keep-current.tsx"


def _milliseconds(file: str, name: str) -> float:
    found = re.search(rf"export const {name} = ([0-9_ *]+);", (REPO / file).read_text())
    assert found is not None, f"{name} is not in {file}"
    product = 1
    for part in found[1].split("*"):
        product *= int(part.strip())
    return product


def test_the_tool_reads_at_the_pace_of_the_page() -> None:
    assert _milliseconds(LIVE_PACE, "LIVE_MS") == sunday_live.LIVE_SECONDS * 1000
    assert _milliseconds(KEEP_CURRENT, "POLL_MS") == sunday_live.USUAL_SECONDS * 1000


class _Answer:
    status_code = 200
    text = ""

    def json(self) -> dict[str, Any]:
        return {}


class _Http:
    def __init__(self) -> None:
        self.asked: list[str] = []

    async def get(self, path: str, **_: Any) -> _Answer:
        self.asked.append(path)
        return _Answer()


async def test_an_open_page_reads_again_at_the_pace_until_the_stay_is_over() -> None:
    http, out = _Http(), list[dict[str, Any]]()
    await sunday._person(
        http, 0, "key", 0.0, time.monotonic(), out, stay=0.5, pace=0.15, this_week=True
    )
    steps = [r["step"] for r in out]
    assert steps == ["leagues", "lineup", "thisWeek", "again", "again", "again"]
    assert sum("/lineup" in path for path in http.asked) == 5  # opened twice, read again 3 times


def test_the_stats_and_points_move_every_half_minute() -> None:
    start = datetime.now(UTC)
    clock = [start.timestamp() // 30 * 30]
    with sunday_live.LiveSleeper(1, start, now=lambda: clock[0]) as fake:

        def read() -> tuple[bytes, bytes]:
            stats = fake._route(f"/stats/nfl/{sunday.SEASON}/{sunday.WEEK}")
            points = fake._league_part(0, f"matchups/{sunday.WEEK}")
            assert stats is not None
            return stats, points

        first = read()
        clock[0] += 29
        assert read() == first
        clock[0] += 1
        later = read()
        assert later[0] != first[0]
        assert later[1] != first[1]
        assert 250_000 < len(first[0]) < 400_000  # about the real feed's 300 KB
        under_way = [g for g in fake.scores() if g["metadata"]["is_in_progress"]]
        assert len(under_way) == 14


@pytest.fixture
def live_server(monkeypatch: pytest.MonkeyPatch) -> Any:
    """The server over a live Sunday's stand-ins, its short-lived keeps on a clock the
    test can move."""
    start = datetime.now(UTC)
    later = [0.0]
    schedule = sunday_live.schedule_with(
        (FIXTURES / "schedule-2026-venues.csv").read_bytes(), start
    )
    monkeypatch.setenv("ONTHECLOCK_SLEEPER_SHARE_READS", "true")
    share_init, lines_init = SharedSleeperClient.__init__, GameLines.__init__
    client_init = sleeper_client.SleeperClient.__init__

    def shared(self: Any, *args: Any, **kwargs: Any) -> None:
        kwargs["clock"] = lambda: time.monotonic() + later[0]
        share_init(self, *args, **kwargs)

    def lines(self: Any, *args: Any, **kwargs: Any) -> None:
        kwargs["client"] = httpx.AsyncClient(
            transport=httpx.MockTransport(lambda _: httpx.Response(200, content=schedule))
        )
        lines_init(self, *args, **kwargs)

    monkeypatch.setattr(SharedSleeperClient, "__init__", shared)
    monkeypatch.setattr(GameLines, "__init__", lines)
    with sunday_live.LiveSleeper(1, start, latency=0.001) as fake:
        stand_in = f"http://127.0.0.1:{fake.port}"

        def projections_here(self: Any, *args: Any, **kwargs: Any) -> None:
            kwargs["weekly_projections_url"] = stand_in
            client_init(self, *args, **kwargs)

        monkeypatch.setattr(sleeper_client.SleeperClient, "__init__", projections_here)
        app = create_app(
            Settings(
                environment="test",
                api_requests_per_minute=100_000,
                sleeper_base_url=f"{stand_in}/v1",
                sleeper_projections_url=stand_in,
                advice_projections="off",
            )
        )

        def half_a_minute_passes() -> None:
            later[0] += 31
            ahead = lambda: datetime.now(UTC) + timedelta(seconds=later[0])  # noqa: E731
            app.state.stat_lines._now = ahead
            app.state.game_clock._now = ahead

        with TestClient(app) as api:
            yield api, fake, half_a_minute_passes


def test_what_a_page_read_again_asks_of_sleeper(live_server: Any) -> None:
    api, fake, half_a_minute_passes = live_server
    path = f"/api/v1/sleeper/leagues/{sunday.league_id(0)}/lineup?user={sunday.username(0)}"

    def read() -> dict[str, int]:
        fake.by_kind.clear()
        answer = api.get(path)
        assert answer.status_code == 200, answer.text
        body = json.loads(answer.text)
        assert body["live"]["minutesLeft"] > 0
        assert any(seat["player"].get("line") for seat in body["best"] if seat["player"])
        return dict(fake.by_kind)

    read()
    assert read() == {}  # asked again at once: everything is still kept
    half_a_minute_passes()
    # One league's page, half a minute on. The week's stats and the scores are one call
    # each for the whole server; the rest is this league's. A new call here is paid by
    # every open page twice a minute: count it before raising this.
    assert read() == {"rosters": 1, "matchups": 1, "stats week": 1, "scores": 1}
