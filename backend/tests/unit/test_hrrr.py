"""The shared read of NOAA's forecast (adapters/hrrr.py): which run, which hours, what it
does when files are missing, slow, cut off or old. A clock and a stand-in archive."""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import httpx
import pytest

from ontheclock.adapters.hrrr import (
    MAX_FIELD_BYTES,
    Hrrr,
    HrrrError,
    _decode,
    candidate_runs,
    field_range,
    file_url,
    http_get,
    kickoff_hour,
    parse_idx,
    reach,
)
from ontheclock.lineups.rain import PLACES
from tests.hrrr_helpers import POINT, Archive, grib

EASTERN = ZoneInfo("America/New_York")
RUN = datetime(2026, 12, 27, 16, tzinfo=UTC)
"""The 16 UTC run."""
KICK = datetime(2026, 12, 27, 13, 25, tzinfo=EASTERN)
"""18:25 UTC: K = 18, so the rain hours end at 19, 20, 21 and 22 UTC = f03 to f06."""
NOW = datetime(2026, 12, 27, 17, 40, tzinfo=UTC)


class Clock:
    def __init__(self, at: datetime = NOW) -> None:
        self.at = at
        self.tick = 0.0

    def utc(self) -> datetime:
        return self.at

    def mono(self) -> float:
        return self.tick


def make(archive: Archive, clock: Clock | None = None, **kw: float) -> tuple[Hrrr, Clock]:
    clock = clock or Clock()
    return Hrrr(PLACES, archive.get, clock=clock.utc, monotonic=clock.mono, **kw), clock


def archive() -> Archive:
    a = Archive({"CHI98": 0.25, "MIA00": 0.0}, {"CHI98": 40.0, "MIA00": 80.0})
    a.has(RUN, 48)
    return a


def test_the_url_is_noaas_file_for_the_run_and_hour() -> None:
    assert file_url(RUN, 6) == (
        "https://noaa-hrrr-bdp-pds.s3.amazonaws.com/hrrr.20261227/conus/hrrr.t16z.wrfsfcf06.grib2"
    )


def test_the_kickoff_hour_is_rounded_down_in_utc_whatever_the_clocks_do() -> None:
    assert kickoff_hour(KICK) == datetime(2026, 12, 27, 18, tzinfo=UTC)
    summer = datetime(2026, 9, 13, 13, 0, tzinfo=EASTERN)  # 17:00 UTC
    assert kickoff_hour(summer) == datetime(2026, 9, 13, 17, tzinfo=UTC)
    fall = datetime(2026, 11, 1, 13, 0, tzinfo=EASTERN)  # the clocks went back: 18:00 UTC
    assert kickoff_hour(fall) == datetime(2026, 11, 1, 18, tzinfo=UTC)
    spring = datetime(2027, 3, 14, 20, 20, tzinfo=EASTERN)  # after they went forward: 00:00 UTC
    assert kickoff_hour(spring) == datetime(2027, 3, 15, 0, tzinfo=UTC)


@pytest.mark.parametrize(
    ("kickoff", "ends"),
    [
        (datetime(2026, 12, 27, 13, 0, tzinfo=EASTERN), (19, 20, 21, 22)),  # 1:00 PM
        (datetime(2026, 12, 27, 13, 25, tzinfo=EASTERN), (19, 20, 21, 22)),  # 1:25 PM
        (datetime(2026, 12, 27, 16, 25, tzinfo=EASTERN), (22, 23, 0, 1)),  # 4:25 PM
        (
            datetime(2026, 12, 27, 20, 20, tzinfo=EASTERN),
            (2, 3, 4, 5),
        ),  # 8:20 PM, past midnight UTC
        (datetime(2026, 9, 13, 13, 0, tzinfo=EASTERN), (18, 19, 20, 21)),  # summer time
        (
            datetime(2026, 11, 1, 13, 0, tzinfo=EASTERN),
            (19, 20, 21, 22),
        ),  # the day the clocks go back
    ],
)
def test_the_four_hours_end_one_to_four_hours_after_the_kickoff_hour(
    kickoff: datetime, ends: tuple[int, ...]
) -> None:
    now = kickoff.astimezone(UTC) - timedelta(hours=2)
    run, first = candidate_runs(now, kickoff)[0]
    got = tuple((run + timedelta(hours=h)).hour for h in range(first, first + 4))
    assert got == ends


def test_one_pm_reads_f03_to_f06_of_the_16_utc_run() -> None:
    now = datetime(2026, 12, 27, 16, 30, tzinfo=UTC)
    runs = candidate_runs(now, KICK)
    assert runs[0] == (RUN, 3)
    assert [r for r, _ in runs][:2] == [RUN, RUN - timedelta(hours=1)]


def test_a_run_too_short_for_the_game_is_skipped() -> None:
    # 8:20 PM Eastern = 01:20 UTC next day, K = 1; the 17 UTC run needs f09..f12: fine
    # (18 hours); a run at 00 UTC reaches 48. A kickoff 23 hours out needs the long runs.
    now = datetime(2026, 12, 27, 17, 40, tzinfo=UTC)
    far = datetime(2026, 12, 28, 16, 0, tzinfo=UTC)  # 22 hours on
    runs = candidate_runs(now, far)
    assert all(run.hour % 6 == 0 for run, _ in runs)
    assert runs[0][0] == datetime(2026, 12, 27, 12, tzinfo=UTC)


def test_a_run_started_more_than_nine_hours_ago_is_not_a_candidate() -> None:
    now = datetime(2026, 12, 27, 23, 59, tzinfo=UTC)
    kick = datetime(2026, 12, 28, 3, 0, tzinfo=UTC)
    assert all(now - run <= timedelta(hours=9) for run, _ in candidate_runs(now, kick))


def test_idx_lines_give_each_fields_byte_range() -> None:
    text = (
        "1:0:d=2026122716:TMP:2 m above ground:3 hour fcst:\n"
        "2:1000:d=2026122716:APCP:surface:2-3 hour acc fcst:\n"
        "3:2500:d=2026122716:WEASD:surface:2-3 hour acc fcst:\n"
    )
    rows = parse_idx(text, RUN)
    assert field_range(rows, "APCP", "surface", "2-3 hour acc fcst") == (1000, 2499)
    assert field_range(rows, "TMP", "2 m above ground", "3 hour fcst") == (0, 999)
    with pytest.raises(HrrrError, match="no APCP"):
        field_range(rows, "APCP", "surface", "9-10 hour acc fcst")
    with pytest.raises(HrrrError, match="last line"):
        field_range(rows, "WEASD", "surface", "2-3 hour acc fcst")


@pytest.mark.parametrize(
    "text",
    [
        "",
        "garbage",
        "1:x:d=2026122716:TMP:a:b:",
        "1:5:d=2026122715:TMP:a:b:",
        "1:9:d=2026122716:T:a:b:\n2:3:d=2026122716:T:a:b:",
    ],
)
def test_a_bad_idx_is_refused(text: str) -> None:
    with pytest.raises(HrrrError):
        parse_idx(text, RUN)


def test_the_real_idx_of_a_noaa_run_parses() -> None:
    real = Path(__file__).parent.parent / "fixtures" / "hrrr" / "t12z-f03.idx"
    rows = parse_idx(real.read_text(), datetime(2026, 12, 23, 12, tzinfo=UTC))
    start, end = field_range(rows, "APCP", "surface", "2-3 hour acc fcst")
    assert (start, end) == (65801029, 66401038)
    assert field_range(rows, "TMP", "2 m above ground", "3 hour fcst")[0] == 47976630


async def test_it_reads_rain_and_temperature_for_the_kickoff_hour() -> None:
    a = archive()
    read, _ = make(a)
    found = await read.weather(KICK, wait=5)
    assert found is not None
    mm, degrees = found["CHI98"]
    assert mm == pytest.approx(1.0)  # four hours at 0.25
    assert degrees == pytest.approx(40.0, abs=0.01)
    assert found["MIA00"][0] == 0.0
    # f03..f06 of the 16 UTC run: four rain fields and one temperature, by byte range.
    asked = [u for u, span in a.calls if span is not None]
    hours = sorted(u.split("wrfsfcf")[1][:2] for u in asked)
    assert hours == ["03", "04", "04", "05", "06"]
    assert all(u.endswith(".grib2") for u in asked)


async def test_the_newest_run_isnt_complete_so_the_one_before_is_used() -> None:
    a = archive()
    newer = RUN + timedelta(hours=1)
    a.has(newer, 2)  # written only up to f02: the game needs f03..f06 from this run
    clock = Clock(datetime(2026, 12, 27, 18, 5, tzinfo=UTC))
    read, _ = make(a, clock)
    assert await read.weather(datetime(2026, 12, 27, 14, 0, tzinfo=EASTERN), wait=5) is not None
    runs = {u.split("/")[-1][:9] for u, _ in a.calls}
    assert runs == {"hrrr.t18z", "hrrr.t17z", "hrrr.t16z"}  # 18z isn't there at all
    assert {u.split("/")[-1][:9] for u, span in a.calls if span} == {"hrrr.t16z"}


async def test_nothing_complete_is_no_forecast() -> None:
    a = Archive({}, {})
    read, _ = make(a)
    assert await read.weather(KICK, wait=5) is None


async def test_a_run_over_nine_hours_old_is_not_used() -> None:
    a = Archive({"CHI98": 1.0}, {"CHI98": 40.0})
    a.has(RUN - timedelta(hours=10), 48)
    read, _ = make(a)
    assert await read.weather(KICK, wait=5) is None


async def test_a_field_cut_off_by_the_connection_is_no_forecast() -> None:
    a = archive()
    a.cut_off = True
    read, _ = make(a)
    assert await read.weather(KICK, wait=5) is None


async def test_a_failure_gives_none_and_is_not_tried_again_for_a_minute() -> None:
    a = archive()
    a.fail = True
    read, clock = make(a)
    assert await read.weather(KICK, wait=5) is None
    asked = len(a.calls)
    clock.tick = 30
    assert await read.weather(KICK, wait=5) is None
    assert len(a.calls) == asked
    a.fail = False
    clock.tick = 61
    assert await read.weather(KICK, wait=5) is not None


async def test_a_slow_read_is_not_waited_for_but_carries_on() -> None:
    a = archive()
    a.delay = 0.05
    read, _ = make(a)
    started = asyncio.get_running_loop().time()
    assert await read.weather(KICK, wait=0.01) is None
    assert asyncio.get_running_loop().time() - started < 0.04
    await asyncio.sleep(1.0)
    assert await read.weather(KICK, wait=0.01) is not None
    assert read.reads == 1


async def test_ten_leagues_asking_at_once_cause_one_read() -> None:
    a = archive()
    a.delay = 0.01
    read, _ = make(a)
    got = await asyncio.gather(*(read.weather(KICK, wait=5) for _ in range(10)))
    assert all(g is not None for g in got)
    assert read.reads == 1


async def test_a_copy_is_kept_twenty_minutes_then_a_newer_run_is_looked_for() -> None:
    a = archive()
    read, clock = make(a)
    await read.weather(KICK, wait=5)
    asked = len(a.calls)
    clock.tick = 19 * 60
    await read.weather(KICK, wait=5)
    assert len(a.calls) == asked
    clock.tick = 21 * 60
    await read.weather(KICK, wait=5)
    assert len(a.calls) > asked
    assert read.reads == 2


async def test_a_copy_from_a_run_that_has_become_too_old_is_not_served() -> None:
    a = archive()
    read, clock = make(a)
    assert await read.weather(KICK, wait=5) is not None
    clock.at = RUN + timedelta(hours=9, minutes=1)
    a.fail = True
    clock.tick = 25 * 60
    assert await read.weather(KICK, wait=5) is None


# ----------------------------------------------------------- the review's gaps (PR 889)


def mock(handler: Any) -> Any:
    return http_get(transport=httpx.MockTransport(handler))


async def test_http_get_a_404_is_not_there_and_a_range_is_asked_for() -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        if request.url.path.endswith("missing.idx"):
            return httpx.Response(404)
        return httpx.Response(206, content=b"abc", headers={"Content-Range": "bytes 5-7/9"})

    get = mock(handler)
    assert await get("https://noaa.example/x/missing.idx", None) is None
    assert await get("https://noaa.example/x/f.grib2", (5, 7)) == b"abc"
    assert seen[1].headers["range"] == "bytes=5-7"
    assert "authorization" not in seen[1].headers
    assert "cookie" not in seen[1].headers


async def test_http_get_refuses_a_whole_file_answer_to_a_range_and_a_big_field() -> None:
    whole = mock(lambda r: httpx.Response(200, content=b"x" * 10))
    with pytest.raises(HrrrError, match="range"):
        await whole("https://noaa.example/f.grib2", (0, 9))
    big = mock(lambda r: httpx.Response(206, content=b"x" * (MAX_FIELD_BYTES + 1)))
    with pytest.raises(HrrrError, match="too large"):
        await big("https://noaa.example/f.grib2", (0, MAX_FIELD_BYTES))
    down = mock(lambda r: httpx.Response(503))
    with pytest.raises(httpx.HTTPStatusError):
        await down("https://noaa.example/f.idx", None)


async def test_http_get_reuses_one_client_for_every_request(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    made: list[int] = []
    real = httpx.AsyncClient

    def counting(*args: Any, **kwargs: Any) -> httpx.AsyncClient:
        made.append(1)
        return real(*args, **kwargs)

    monkeypatch.setattr(httpx, "AsyncClient", counting)
    get = mock(lambda r: httpx.Response(200, content=b"ok"))
    for _ in range(3):
        await get("https://noaa.example/a.idx", None)
    assert len(made) == 1


def test_only_the_runs_of_00_06_12_and_18_reach_48_hours_and_the_last_hour_counts() -> None:
    assert [reach(datetime(2026, 12, 27, h, tzinfo=UTC)) for h in (0, 5, 6, 12, 13, 18, 23)] == [
        48, 18, 48, 48, 18, 48, 18,
    ]  # fmt: skip
    # The 07 UTC run reaches 18 hours: a game 20 hours on needs hours it hasn't got.
    now = datetime(2026, 12, 27, 7, 30, tzinfo=UTC)
    far = datetime(2026, 12, 28, 3, 30, tzinfo=UTC)  # K = 03 next day, 20 hours on
    runs = candidate_runs(now, far)
    assert datetime(2026, 12, 27, 7, tzinfo=UTC) not in [r for r, _ in runs]
    assert datetime(2026, 12, 27, 6, tzinfo=UTC) in [r for r, _ in runs]
    # a kickoff whose last hour is exactly f18 is fine from a short run
    edge = datetime(2026, 12, 27, 7, tzinfo=UTC) + timedelta(hours=14, minutes=30)
    assert datetime(2026, 12, 27, 7, tzinfo=UTC) in [r for r, _ in candidate_runs(now, edge)]


def test_a_negative_rain_value_leaves_the_stadium_out() -> None:
    chicago = POINT["CHI98"]
    wet = grib(((chicago, -0.5),), reference=-1000.0)
    dry = grib(((chicago, 0.0),), reference=-1000.0)
    warm = grib(((chicago, 280.0),), decimal=2)
    got = _decode([wet, dry, dry, dry], warm, [("CHI98", chicago)])
    assert got == {}
    ok = _decode([dry, dry, dry, dry], warm, [("CHI98", chicago)])
    assert ok["CHI98"][0] == 0.0


async def test_a_young_copy_is_still_used_when_a_newer_read_fails() -> None:
    a = archive()
    read, clock = make(a)
    first = await read.weather(KICK, wait=5)
    assert first is not None
    a.fail = True
    clock.tick = 21 * 60
    assert await read.weather(KICK, wait=5) == first


async def test_a_whole_read_has_a_time_limit_and_is_then_a_failure() -> None:
    a = archive()
    a.delay = 1.0
    read, clock = make(a, read_seconds=0.05)
    assert await read.weather(KICK, wait=2) is None
    assert not read.pending(KICK)
    asked = len(a.calls)
    clock.tick = 5
    assert await read.weather(KICK, wait=2) is None
    assert len(a.calls) == asked, "not tried again within the minute"


async def test_decoding_is_off_the_event_loop_and_one_set_at_a_time(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import threading
    import time as clock_module

    from ontheclock.adapters import hrrr as module

    inside: dict[str, Any] = {"now": 0, "most": 0, "threads": set()}
    lock = threading.Lock()
    real = module._decode

    def watched(*args: Any) -> Any:
        with lock:
            inside["now"] += 1
            inside["most"] = max(inside["most"], inside["now"])
            inside["threads"].add(threading.get_ident())
        clock_module.sleep(0.05)
        try:
            return real(*args)
        finally:
            with lock:
                inside["now"] -= 1

    monkeypatch.setattr(module, "_decode", watched)
    a = archive()
    a.has(RUN + timedelta(hours=1), 48)
    read, _ = make(a, Clock(datetime(2026, 12, 27, 18, 5, tzinfo=UTC)))
    other = KICK + timedelta(hours=3)
    got = await asyncio.gather(read.weather(KICK, wait=5), read.weather(other, wait=5))
    assert all(g is not None for g in got)
    assert inside["most"] == 1
    assert threading.get_ident() not in inside["threads"]


async def test_a_read_that_runs_on_is_pending_and_a_failed_one_is_not() -> None:
    a = archive()
    a.delay = 0.1
    read, _ = make(a)
    assert not read.pending(KICK)
    assert await read.weather(KICK, wait=0.01) is None
    assert read.pending(KICK)
    await asyncio.sleep(1.5)
    assert not read.pending(KICK)
    assert await read.weather(KICK, wait=0.01) is not None
    bad = archive()
    bad.fail = True
    broken, _ = make(bad)
    assert await broken.weather(KICK, wait=5) is None
    assert not broken.pending(KICK)


async def test_the_last_hours_idx_is_fetched_once() -> None:
    a = archive()
    read, _ = make(a)
    await read.weather(KICK, wait=5)
    last = [u for u, span in a.calls if span is None and "wrfsfcf06" in u]
    assert len(last) == 1
