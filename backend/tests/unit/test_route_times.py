"""How long each page's answer takes, and the alert when one stays slow (#2178)."""

from __future__ import annotations

import asyncio
import json
import math
from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi import FastAPI, HTTPException
from fastapi.responses import PlainTextResponse
from fastapi.testclient import TestClient

from ontheclock import route_times
from ontheclock.api.admin_usage import _speed
from ontheclock.config import Settings
from ontheclock.main import create_app
from ontheclock.monitor import SLOW_PAGES, Monitor
from ontheclock.route_times import (
    NOT_FOUND,
    QUEUE,
    SLEEPER,
    RouteTimes,
    TimeRoutes,
    keeping,
    waiting,
)


class Clock:
    def __init__(self) -> None:
        self.now = 1_800_000_000.0

    def __call__(self) -> float:
        return self.now


def _times(path: Path | None = None) -> tuple[RouteTimes, Clock]:
    """Started long enough ago that answers count."""
    clock = Clock()
    times = RouteTimes(path, clock=clock)
    clock.now += route_times.STARTING_SECONDS + 1
    return times, clock


def _row(times: RouteTimes, route: str, hours: int = 24) -> route_times.Row:
    return next(row for row in times.table(hours) if row.route == route)


def test_a_slow_page_raises_the_alert_once_and_clears_it() -> None:
    times, clock = _times()
    monitor = Monitor()
    monitor.pages_slow = times.slow
    for _ in range(18):
        times.note("/slow", 0.2)
    times.note("/slow", 9.0)
    assert not times.slow()  # 19 answers say nothing yet
    times.note("/slow", 9.0)
    assert not times.slow()  # two in twenty is not more than one in ten
    times.note("/slow", 12.0)
    assert monitor.health().alerts == (SLOW_PAGES,)
    assert monitor.health().alerts == (SLOW_PAGES,)  # the same alert, not another
    clock.now += route_times.HOUR + 1
    assert monitor.health().alerts == ()


def test_eight_seconds_is_not_over_eight_seconds() -> None:
    times, _clock = _times()
    for _ in range(30):
        times.note("/edge", route_times.SLOW_SECONDS)
    assert not times.slow()
    assert _row(times, "/edge").over == 0


def test_the_table_has_the_usual_and_the_slow_time_slowest_first() -> None:
    times, _clock = _times()
    for seconds in [0.2] * 17 + [2.0] * 3:
        times.note("/mixed", seconds)
    for _ in range(30):
        times.note("/quick", 0.05)
    for _ in range(5):
        times.note("/seldom", 40.0)
    assert [row.route for row in times.table(24)] == ["/mixed", "/quick", "/seldom"]
    mixed = _row(times, "/mixed")
    assert (mixed.asked, mixed.usual, mixed.slow) == (20, 0.3, 3.0)
    seldom = _row(times, "/seldom")
    assert (seldom.asked, seldom.usual, seldom.slow, seldom.over) == (5, math.inf, None, 5)


def test_refused_cut_off_and_just_started_are_counted_apart() -> None:
    clock = Clock()
    times = RouteTimes(clock=clock)
    times.note("/a", 20.0)  # the first two minutes
    clock.now += route_times.STARTING_SECONDS + 1
    times.note("/a", 0.01, refused=True)
    times.note("/a", 50.0, cut=True)
    times.note("/a", 0.2, sleeper=0.15, queue=0.02)
    row = _row(times, "/a")
    assert (row.asked, row.refused, row.cut, row.starting) == (1, 1, 1, 1)
    assert (row.sleeper, row.queue, row.over) == (0.15, 0.02, 0)


def test_two_days_and_seven_days(tmp_path: Path) -> None:
    times, clock = _times(tmp_path / "t.json")
    times.note("/a", 0.2)
    clock.now += 48 * route_times.HOUR
    times.note("/a", 0.2)
    assert _row(times, "/a", 24).asked == 1
    assert _row(times, "/a", route_times.KEPT_HOURS).asked == 2
    clock.now += route_times.KEPT_HOURS * route_times.HOUR
    times.note("/a", 0.2)
    times.save()
    assert _row(times, "/a", route_times.KEPT_HOURS).asked == 1
    assert len(json.loads((tmp_path / "t.json").read_text())["hours"]) == 1


def test_the_counts_come_back_after_a_restart(tmp_path: Path) -> None:
    path = tmp_path / "t.json"
    times, clock = _times(path)
    times.note("/a", 0.2)
    times.save()
    again = RouteTimes(path, clock=clock)
    assert _row(again, "/a").asked == 1
    assert not (tmp_path / "t.json.new").exists()


@pytest.mark.parametrize(
    "damage",
    [
        b"",
        b"not json",
        b"[1, 2]",
        b'{"hours": 3}',
        b'{"hours": {"x": {}}}',
        b'{"hours": {"5": {"/a": [1, 2]}}}',
        b'{"hours": {"5": {"/a": [-1, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0]}}}',
        b'{"hours": {"5": {"/a": [NaN, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0]}}}',
        b"[" * 100_000,
    ],
)
def test_a_damaged_file_starts_the_counts_afresh(tmp_path: Path, damage: bytes) -> None:
    path = tmp_path / "t.json"
    path.write_bytes(damage)
    times, _clock = _times(path)
    assert times.table(route_times.KEPT_HOURS) == []
    times.note("/a", 0.2)
    times.save()
    assert json.loads(path.read_text())["hours"]


def test_a_file_that_cannot_be_written_is_only_logged(tmp_path: Path) -> None:
    times, _clock = _times(tmp_path / "missing" / "t.json")
    times.note("/a", 0.2)
    times.save()


def test_saved_once_more_as_the_server_stops(tmp_path: Path) -> None:
    times, _clock = _times(tmp_path / "t.json")

    async def run() -> None:
        async with keeping(times):
            times.note("/a", 0.2)

    asyncio.run(run())
    assert (tmp_path / "t.json").exists()


def test_the_rows_are_bounded() -> None:
    times, _clock = _times()
    for n in range(route_times.MAX_ROUTES + 50):
        times.note(f"/{n}", 0.1)
    rows = times.table(1)
    assert len(rows) == route_times.MAX_ROUTES + 1
    assert _row(times, route_times.OTHER, 1).asked == 50


def _app(tmp_path: Path) -> tuple[FastAPI, RouteTimes, Clock]:
    app = FastAPI()
    clock = Clock()
    times = app.state.route_times = RouteTimes(tmp_path / "t.json", clock=clock)
    clock.now += route_times.STARTING_SECONDS + 1

    @app.get("/league/{league_id}")
    async def league(league_id: str) -> dict[str, str]:
        with waiting(SLEEPER), waiting(SLEEPER):
            await asyncio.sleep(0.02)
        with waiting(QUEUE):
            await asyncio.sleep(0.01)
        return {"id": league_id}

    @app.get("/refused")
    async def refused() -> None:
        raise HTTPException(429)

    @app.get("/broken")
    async def broken() -> None:
        raise RuntimeError("no")

    @app.get("/file")
    async def file() -> PlainTextResponse:
        return PlainTextResponse("x", headers={"Content-Disposition": "attachment"})

    app.add_middleware(TimeRoutes)
    return app, times, clock


def test_a_request_is_counted_by_its_pattern_with_its_waiting(tmp_path: Path) -> None:
    app, times, _clock = _app(tmp_path)
    client = TestClient(app, raise_server_exceptions=False)
    for name in ("123456789012345678", "my-league"):
        assert client.get(f"/league/{name}", params={"user": "someone"}).status_code == 200
    client.get("/refused")
    client.get("/broken")
    client.get("/file")
    row = _row(times, "/league/{league_id}")
    assert row.asked == 2
    assert 0.015 < row.sleeper < 0.2  # side by side is once, not twice
    assert 0.005 < row.queue < 0.2
    assert _row(times, "/refused").refused == 1
    assert _row(times, "/broken").refused == 1
    assert [one.route for one in times.table(1) if one.route == "/file"] == []
    times.save()
    kept = (tmp_path / "t.json").read_text()
    for secret in ("123456789012345678", "my-league", "someone"):
        assert secret not in kept


def test_a_thousand_wrong_addresses_take_one_row(tmp_path: Path) -> None:
    app, times, _clock = _app(tmp_path)
    client = TestClient(app)
    for n in range(1_000):  # more than the routes kept apart (MAX_ROUTES)
        client.get(f"/nothing-{n}")
    assert [row.route for row in times.table(1)] == [NOT_FOUND]
    assert _row(times, NOT_FOUND, 1).refused == 1_000
    assert not times.slow()


def _served(tmp_path: Path) -> Iterator[tuple[TestClient, RouteTimes]]:
    built = tmp_path / "built"
    (built / "league").mkdir(parents=True)
    (built / "assets").mkdir()
    (built / "index.html").write_text("<html></html>")
    (built / "league" / "index.html").write_text("<html></html>")
    (built / "assets" / "a.js").write_text("1")
    settings = Settings(
        environment="test", dashboard_dir=built, accounts_db=tmp_path / "accounts.sqlite3"
    )
    with TestClient(create_app(settings)) as client:
        times: RouteTimes = client.app.state.route_times  # type: ignore[attr-defined]
        times._started -= route_times.STARTING_SECONDS
        yield client, times


def test_the_server_counts_its_pages_and_not_its_files(tmp_path: Path) -> None:
    for client, times in _served(tmp_path):
        for address in ("/app/league/", "/app//league/", "/app/league/?from=reddit"):
            assert client.get(address).status_code == 200
        assert client.get("/app/assets/a.js").status_code == 200
        assert client.get("/app/nothing/").status_code == 404
        assert client.get("/healthz").status_code == 200
        routes = {row.route: row.asked for row in times.table(1)}
        assert routes == {"/app/league/": 3, "/healthz": 1, NOT_FOUND: 0}
        for _ in range(20):
            times.note("/app/league/", 30.0)
        assert SLOW_PAGES in client.get("/healthz").json()["alerts"]
    assert (tmp_path / "route_times.json").exists()


def test_the_usage_page_shows_the_slowest_first(tmp_path: Path) -> None:
    times, _clock = _times()
    for _ in range(25):
        times.note("/api/v1/slow/{league_id}", 9.0, sleeper=6.0)
        times.note("/quick", 0.05)
    times.note("/seldom", 40.0)
    shown = _speed(times)
    assert shown.index("/api/v1/slow/{league_id}") < shown.index("/quick")
    assert "25 over 8 s, Sleeper 6.0 s" in shown
    assert "too few" in shown
    assert shown.count("<table>") == 2
    assert "Nothing timed yet" in _speed(_times()[0])
    assert _speed(None) == ""
