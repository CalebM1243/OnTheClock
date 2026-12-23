"""What ``/healthz`` says about the two reads that fail without a sign: NOAA's rain
forecast and ESPN's projections (adapters/read_status.py, ``Hrrr.probe``, main.py)."""

from __future__ import annotations

import asyncio
import time
from collections.abc import Callable
from datetime import UTC, datetime
from types import SimpleNamespace
from typing import Any

import pytest
from fastapi.testclient import TestClient

from ontheclock import main
from ontheclock.adapters.espn.projections import EspnProjections
from ontheclock.adapters.hrrr import Hrrr
from ontheclock.adapters.read_status import NOT_TRIED, ReadStatus
from ontheclock.api import waivers
from ontheclock.config import Settings
from ontheclock.lineups.rain import PLACES
from ontheclock.main import create_app
from tests.hrrr_helpers import Archive
from tests.unit.test_hrrr import KICK, NOW, RUN, archive, make


def test_a_read_status_starts_untried_then_follows_the_last_try() -> None:
    at = [datetime(2026, 12, 27, 9, 30, 5, tzinfo=UTC)]
    status = ReadStatus(lambda: at[0])
    assert (status.state, status.last_ok) == (NOT_TRIED, "")
    status.bad()
    assert (status.state, status.last_ok) == ("failed", "")
    status.good()
    assert (status.state, status.last_ok) == ("ok", "2026-12-27T09:30:05Z")
    at[0] = datetime(2026, 12, 27, 10, tzinfo=UTC)
    status.bad()  # the time of the last GOOD read stays
    assert (status.state, status.last_ok) == ("failed", "2026-12-27T09:30:05Z")


async def test_the_probe_reads_one_small_field_and_says_ok() -> None:
    a = archive()
    read, _ = make(a)
    assert read.status.state == NOT_TRIED
    await read.probe()
    assert read.status.state == "ok"
    assert read.status.last_ok == "2026-12-27T17:40:00Z"
    spans = [s for _, s in a.calls if s is not None]
    assert len(spans) == 1  # one field, not a whole forecast


async def test_the_probe_goes_back_to_an_older_complete_run() -> None:
    a = Archive({"CHI98": 0.25}, {"CHI98": 40.0})
    a.has(RUN, 48)  # the 17 UTC run (now is 17:40) isn't there yet
    read, _ = make(a)
    await read.probe()
    assert read.status.state == "ok"


async def test_the_probe_with_no_complete_run_says_failed_and_does_not_raise() -> None:
    read, _ = make(Archive({}, {}))
    await read.probe()
    assert read.status.state == "failed"
    assert read.status.last_ok == ""


async def test_the_probe_with_noaa_down_or_a_cut_off_field_says_failed() -> None:
    a = archive()
    a.fail = True
    read, _ = make(a)
    await read.probe()
    assert read.status.state == "failed"
    b = archive()
    b.cut_off = True
    other, _ = make(b)
    await other.probe()
    assert other.status.state == "failed"


async def test_a_slow_probe_is_a_failure_after_the_time_limit() -> None:
    a = archive()
    a.delay = 5.0
    read, _ = make(a, read_seconds=0.05)
    await read.probe()
    assert read.status.state == "failed"


async def test_a_real_read_sets_the_status_too() -> None:
    a = archive()
    read, _ = make(a)
    assert await read.weather(KICK, wait=5) is not None
    assert read.status.state == "ok"
    a.fail = True
    read2, clock = make(a)
    assert await read2.weather(KICK, wait=5) is None
    assert read2.status.state == "failed"
    assert clock.utc() == NOW


def test_the_espn_read_sets_its_status() -> None:
    from tests.unit.test_espn_projections import SEASON, WEEK, _Fetch

    espn = EspnProjections(_Fetch())
    assert espn.status.state == NOT_TRIED
    asyncio.run(espn.week(SEASON, WEEK))
    assert espn.status.state == "ok"
    assert espn.status.last_ok.endswith("Z")
    broken = EspnProjections(_Fetch(b"not json"))
    asyncio.run(broken.week(SEASON, WEEK))
    assert broken.status.state == "failed"


# ---------------------------------------------------------------- /healthz


def health(settings: Settings, setup: Callable[[Any], None] | None = None) -> dict[str, Any]:
    with TestClient(create_app(settings)) as client:
        if setup is not None:
            setup(client.app)
        answer: dict[str, Any] = client.get("/healthz").json()
        return answer


def test_healthz_says_off_when_the_switches_are_off() -> None:
    body = health(Settings(rain=False, sleeper_projection_average=False))
    assert body["rain"] == "off"
    assert body["espnProjections"] == "off"
    assert body["rainLastOk"] == ""


def test_healthz_says_not_tried_yet_before_anything_has_read() -> None:
    body = health(Settings(rain=True, sleeper_projection_average=True))
    assert body["rain"] == NOT_TRIED
    assert body["espnProjections"] == NOT_TRIED
    assert body["espnProjectionsLastOk"] == ""


def test_healthz_shows_the_last_read_of_each() -> None:
    def setup(app: Any) -> None:
        forecast = Hrrr(PLACES)
        forecast.status.good()
        app.state.hrrr = forecast
        espn = EspnProjections()
        espn.status.bad()
        app.state.espn_projections = espn

    body = health(Settings(rain=True, sleeper_projection_average=True), setup)
    assert body["rain"] == "ok"
    assert body["rainLastOk"].endswith("Z")
    assert body["espnProjections"] == "failed"
    assert body["espnProjectionsLastOk"] == ""


async def test_the_start_up_probe_tries_the_rain_read_and_never_raises(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(main, "PROBE_DELAY_SECONDS", 0.0)
    settings = Settings(rain=True, sleeper_projection_average=False)
    app = create_app(settings)
    tried: list[str] = []

    class Forecast:
        async def probe(self) -> None:
            tried.append("rain")
            raise RuntimeError("boom")  # an escaped error is swallowed, not fatal

    monkeypatch.setattr(main, "hrrr_of", lambda _app: Forecast())
    async with main._probing(app, settings):
        await asyncio.sleep(0.05)
    assert tried == ["rain"]


async def test_the_start_up_probe_asks_espn_for_the_upcoming_week(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(main, "PROBE_DELAY_SECONDS", 0.0)
    settings = Settings(rain=False, sleeper_projection_average=True)
    app = create_app(settings)
    asked: list[tuple[int, int]] = []

    class Espn:
        async def week(self, season: int, week: int) -> None:
            asked.append((season, week))

    class Lines:
        async def upcoming(self) -> Any:
            return SimpleNamespace(season=2026, week=17)

    app.state.espn_projections = Espn()
    monkeypatch.setattr(waivers, "get_waivers_of", lambda _app: None)
    monkeypatch.setattr(waivers, "game_lines_of", lambda _app: Lines())
    async with main._probing(app, settings):
        await asyncio.sleep(0.05)
    assert asked == [(2026, 17)]


async def test_leaving_at_once_cancels_the_wait_without_error() -> None:
    settings = Settings(rain=True)
    async with main._probing(create_app(settings), settings):
        pass


def test_the_app_start_runs_the_probe_and_the_espn_reader_is_on_app_state(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(main, "PROBE_DELAY_SECONDS", 0.0)
    ran: list[str] = []

    async def probe(self: Hrrr) -> None:
        ran.append("rain")

    monkeypatch.setattr(Hrrr, "probe", probe)
    with TestClient(create_app(Settings(rain=True, sleeper_projection_average=True))) as client:
        for _ in range(100):
            if ran:
                break
            time.sleep(0.02)
        assert ran == ["rain"]
        assert isinstance(client.app.state.espn_projections, EspnProjections)  # type: ignore[attr-defined]


async def test_with_no_upcoming_week_espn_is_not_asked(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(main, "PROBE_DELAY_SECONDS", 0.0)
    settings = Settings(rain=False, sleeper_projection_average=True)
    app = create_app(settings)
    asked: list[int] = []

    class Espn:
        async def week(self, season: int, week: int) -> None:
            asked.append(week)

    class Lines:
        async def upcoming(self) -> None:
            return None

    app.state.espn_projections = Espn()
    monkeypatch.setattr(waivers, "get_waivers_of", lambda _app: None)
    monkeypatch.setattr(waivers, "game_lines_of", lambda _app: Lines())
    async with main._probing(app, settings):
        await asyncio.sleep(0.05)
    assert asked == []


def test_the_reader_on_app_state_is_the_one_the_sleeper_average_uses() -> None:
    with TestClient(create_app(Settings(sleeper_projection_average=True))) as client:
        app = client.app
        waivers.get_waivers_of(app)  # type: ignore[arg-type]
        average = app.state.waivers._average  # type: ignore[attr-defined]
        assert app.state.espn_projections is average._espn  # type: ignore[attr-defined]


def test_healthz_shows_the_schedule_file_read() -> None:
    body = health(Settings())
    assert body["schedule"] == NOT_TRIED
    assert body["scheduleLastOk"] == ""

    def setup(app: Any) -> None:
        lines = waivers.game_lines_of(app)
        lines.status.good()
        lines.status.bad()

    body = health(Settings(), setup)
    assert body["schedule"] == "failed"
    assert body["scheduleLastOk"].endswith("Z")
