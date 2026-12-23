"""The server's own read of ESPN's projections for one week (adapters/espn/projections.py).
No network: the read is a stub, or an httpx mock transport."""

from __future__ import annotations

import asyncio
import json
from collections.abc import Awaitable
from typing import Any

import httpx
import pytest

from ontheclock.adapters.espn import projections as proj
from ontheclock.adapters.espn.projections import EspnProjections, http_fetch, parse
from ontheclock.domain.enums import Position

SEASON, WEEK = 2026, 16


def _entry(total: float = 15.5, week: int = WEEK, **more: Any) -> dict[str, Any]:
    entry: dict[str, Any] = {
        "appliedTotal": total,
        "externalId": f"{SEASON}{week}",
        "scoringPeriodId": week,
        "seasonId": SEASON,
        "statSourceId": 1,
        "statSplitTypeId": 1,
        "stats": {"23": 14.0, "24": 62.0, "25": 0.5, "53": 3.0, "42": 21.0, "17": 1.0, "999": 7.0},
    }
    entry.update(more)
    return entry


def _row(pid: int, name: str, pos: int, entries: list[dict[str, Any]]) -> dict[str, Any]:
    return {
        "id": pid,
        "player": {"fullName": name, "defaultPositionId": pos, "proTeamId": 8, "stats": entries},
    }


async def _run[T](awaitable: Awaitable[T]) -> T:
    return await awaitable


def body(rows: list[dict[str, Any]]) -> bytes:
    return json.dumps({"players": rows}).encode()


GOOD = [
    _row(1, "Back One", 2, [_entry()]),
    _row(2, "Passer Two", 1, [_entry(20.0)]),
    _row(3, "Kicker Three", 5, [_entry(8.0)]),  # not a lineup position here
    _row(-16001, "Defense", 16, [_entry(9.0)]),
]


# ---------------------------------------------------------------------------- parse


def test_parse_keeps_qb_rb_wr_te_with_their_line_and_only_the_tested_stats() -> None:
    week = parse(body(GOOD), SEASON, WEEK)
    assert (week.season, week.week) == (SEASON, WEEK)
    assert set(week.players) == {1, 2}
    one = week.players[1]
    assert (one.name, one.position, one.total) == ("Back One", Position.RB, 15.5)
    assert one.team is not None
    # ESPN's 17 (a yardage bonus) and 999 are not carried: only the stats both sites project.
    assert dict(one.stats) == {23: 14.0, 24: 62.0, 25: 0.5, 53: 3.0, 42: 21.0}


def test_a_zero_total_is_not_known_not_worth_zero() -> None:
    rows = [_row(1, "Out Guy", 3, [_entry(0.0)]), _row(2, "Fine Guy", 3, [_entry(5.0)])]
    assert set(parse(body(rows), SEASON, WEEK).players) == {2}


@pytest.mark.parametrize(
    "entry",
    [
        _entry(week=15),  # another week's line
        _entry(seasonId=2025),
        _entry(statSourceId=0),  # ESPN's own actuals, not the projection
        _entry(statSplitTypeId=0),  # a season total
        _entry(total=-1.0),
        _entry(stats="oops"),
        _entry(appliedTotal=None),
        _entry(appliedTotal=float("inf")),
    ],
)
def test_a_line_for_another_week_source_or_shape_is_not_used(entry: dict[str, Any]) -> None:
    good = _row(9, "Good Guy", 4, [_entry()])
    week = parse(body([_row(1, "Bad Guy", 2, [entry]), good]), SEASON, WEEK)
    assert set(week.players) == {9}


@pytest.mark.parametrize(
    "payload",
    [b"{}", b'{"players": []}', b'{"players": "x"}', b"[]", b"null", b"not json", b""],
)
def test_an_answer_not_in_the_expected_shape_raises(payload: bytes) -> None:
    with pytest.raises(ValueError):  # noqa: PT011 (bad json and bad shape both raise it)
        parse(payload, SEASON, WEEK)


def test_an_answer_with_no_line_for_this_week_raises() -> None:
    rows = [_row(1, "A B", 2, [_entry(week=3)])]
    with pytest.raises(ValueError, match="no projection"):
        parse(body(rows), SEASON, WEEK)


def test_odd_rows_are_skipped_not_fatal() -> None:
    rows: list[Any] = [
        "x",
        {"id": "7"},
        {"id": 1, "player": "x"},
        {"id": 2, "player": {"fullName": " ", "defaultPositionId": 2, "stats": [_entry()]}},
        {"id": 3, "player": {"fullName": "No Pos", "stats": [_entry()]}},
        {"id": 4, "player": {"fullName": "Fine Guy", "defaultPositionId": 2, "stats": ["x", None]}},
        _row(5, "Fine Guy", 2, [_entry()]),
    ]
    assert set(parse(body(rows), SEASON, WEEK).players) == {5}


def test_stat_keys_are_the_tested_ones() -> None:
    assert len(proj.STAT_KEYS) == 22
    assert {17, 18, 37, 38, 56, 57}.isdisjoint(proj.STAT_KEYS)
    assert proj.STAT_KEYS[53] == "rec"
    assert proj.STAT_KEYS[211] == "pass_fd"


def test_the_filter_names_the_week_the_projection_and_a_sort() -> None:
    sent = json.loads(proj.filter_header(2026, 5))["players"]
    assert sent["filterStatsForExternalIds"] == {"value": ["20265"]}
    assert sent["filterStatsForSourceIds"] == {"value": [1]}
    assert sent["filterSlotIds"] == {"value": [0, 2, 4, 6]}
    assert sent["limit"] == 600
    assert "sortPercOwned" in sent


# ---------------------------------------------------------------------------- the read


def _transport(
    handler: Any,
) -> httpx.MockTransport:
    return httpx.MockTransport(handler)


def test_the_real_read_sends_the_filter_and_no_user_data() -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, content=body(GOOD))

    got = asyncio.run(_run(http_fetch(transport=_transport(handler))(SEASON, WEEK)))
    assert parse(got, SEASON, WEEK).players
    (request,) = seen
    assert request.url.path == f"/apis/v3/games/ffl/seasons/{SEASON}/segments/0/leaguedefaults/3"
    assert request.url.params["view"] == "kona_player_info"
    assert request.headers["x-fantasy-filter"] == proj.filter_header(SEASON, WEEK)
    assert not {"cookie", "authorization"} & set(request.headers)
    assert request.url.host == "lm-api-reads.fantasy.espn.com"


def test_the_real_read_refuses_an_error_and_an_oversized_answer(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fetch = http_fetch(transport=_transport(lambda r: httpx.Response(503)))
    with pytest.raises(httpx.HTTPStatusError):
        asyncio.run(_run(fetch(SEASON, WEEK)))
    monkeypatch.setattr(proj, "MAX_BYTES", 100)
    big = http_fetch(transport=_transport(lambda r: httpx.Response(200, content=b"x" * 500)))
    with pytest.raises(ValueError, match="too large"):
        asyncio.run(_run(big(SEASON, WEEK)))

    class _Stream(httpx.AsyncByteStream):
        async def __aiter__(self) -> Any:
            for _ in range(20):
                yield b"x" * 50

    streamed = http_fetch(transport=_transport(lambda r: httpx.Response(200, stream=_Stream())))
    with pytest.raises(ValueError, match="too large"):  # no content-length to go by
        asyncio.run(_run(streamed(SEASON, WEEK)))
    declared = http_fetch(
        transport=_transport(
            lambda r: httpx.Response(200, content=b"x", headers={"content-length": "5000"})
        )
    )
    with pytest.raises(ValueError, match="too large"):
        asyncio.run(_run(declared(SEASON, WEEK)))


# ------------------------------------------------------------- sharing, keeping, failing


class _Fetch:
    def __init__(self, answer: bytes = b"", delay: float = 0.0) -> None:
        self.answer = answer or body(GOOD)
        self.delay = delay
        self.calls: list[tuple[int, int]] = []
        self.fail = False

    async def __call__(self, season: int, week: int) -> bytes:
        self.calls.append((season, week))
        if self.delay:
            await asyncio.sleep(self.delay)
        if self.fail:
            raise httpx.ConnectError("down")
        return self.answer


class _Clock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


def test_many_leagues_asking_at_once_cause_one_read() -> None:
    fetch, clock = _Fetch(delay=0.05), _Clock()
    espn = EspnProjections(fetch, monotonic=clock)

    async def go() -> list[Any]:
        return await asyncio.gather(*(espn.week(SEASON, WEEK) for _ in range(40)))

    answers = asyncio.run(go())
    assert len(fetch.calls) == 1
    assert espn.reads == 1
    assert all(a is answers[0] and a is not None for a in answers)


def test_it_is_kept_ten_minutes_then_read_again() -> None:
    fetch, clock = _Fetch(), _Clock()
    espn = EspnProjections(fetch, monotonic=clock)

    async def go() -> None:
        assert await espn.week(SEASON, WEEK) is not None
        clock.now += proj.KEEP_SECONDS - 1
        await espn.week(SEASON, WEEK)
        assert len(fetch.calls) == 1
        clock.now += 2
        await espn.week(SEASON, WEEK)
        assert len(fetch.calls) == 2

    asyncio.run(go())


def test_another_week_is_its_own_read() -> None:
    fetch = _Fetch(body([_row(1, "A B", 2, [_entry(), _entry(week=17)])]))
    espn = EspnProjections(fetch)

    async def go() -> None:
        a, b = await espn.week(SEASON, WEEK), await espn.week(SEASON, 17)
        assert a is not None
        assert b is not None
        assert a is not b
        assert (a.week, b.week) == (WEEK, 17)

    asyncio.run(go())
    assert fetch.calls == [(SEASON, WEEK), (SEASON, 17)]


def test_a_slow_read_waits_three_seconds_at_most_and_serves_the_next_ask() -> None:
    fetch = _Fetch(delay=0.3)
    espn = EspnProjections(fetch, wait_seconds=0.05)

    async def go() -> None:
        started = asyncio.get_running_loop().time()
        assert await espn.week(SEASON, WEEK) is None
        assert asyncio.get_running_loop().time() - started < 0.2
        await asyncio.sleep(0.4)  # the read carries on
        assert await espn.week(SEASON, WEEK) is not None

    asyncio.run(go())
    assert len(fetch.calls) == 1


def test_the_default_wait_is_three_seconds() -> None:
    assert proj.WAIT_SECONDS == 3.0
    assert proj.RETRY_SECONDS == 60.0
    assert proj.KEEP_SECONDS == 600.0
    assert proj.USABLE_SECONDS == 6 * 3600.0


def test_a_failed_read_gives_none_and_is_not_retried_for_a_minute() -> None:
    fetch, clock = _Fetch(), _Clock()
    fetch.fail = True
    espn = EspnProjections(fetch, monotonic=clock)

    async def go() -> None:
        assert await espn.week(SEASON, WEEK) is None
        clock.now += proj.RETRY_SECONDS - 1
        assert await espn.week(SEASON, WEEK) is None
        assert len(fetch.calls) == 1
        clock.now += 2
        fetch.fail = False
        assert await espn.week(SEASON, WEEK) is not None
        assert len(fetch.calls) == 2

    asyncio.run(go())


@pytest.mark.parametrize("answer", [b"{}", b"not json", b'{"players": [1, 2]}'])
def test_a_changed_shape_is_a_failure_not_a_week_of_zeros(answer: bytes) -> None:
    fetch = _Fetch(answer)
    espn = EspnProjections(fetch)
    assert asyncio.run(espn.week(SEASON, WEEK)) is None


def test_a_read_that_hangs_is_cut_off() -> None:
    fetch = _Fetch(delay=5.0)
    espn = EspnProjections(fetch, wait_seconds=0.5, read_seconds=0.05)

    async def go() -> None:
        assert await espn.week(SEASON, WEEK) is None
        await asyncio.sleep(0.2)
        assert espn.held(SEASON, WEEK) is None

    asyncio.run(go())


def test_after_a_failure_the_last_good_copy_serves_until_six_hours_old() -> None:
    fetch, clock = _Fetch(), _Clock()
    espn = EspnProjections(fetch, monotonic=clock)

    async def go() -> None:
        good = await espn.week(SEASON, WEEK)
        assert good is not None
        fetch.fail = True
        clock.now += proj.KEEP_SECONDS + 1
        assert await espn.week(SEASON, WEEK) is good  # re-read failed, copy is young
        clock.now += proj.USABLE_SECONDS
        assert await espn.week(SEASON, WEEK) is None  # too old: Sleeper's alone

    asyncio.run(go())


def test_only_a_few_weeks_are_held() -> None:
    rows = [_row(1, "A B", 2, [_entry(week=w) for w in range(1, 9)])]
    fetch = _Fetch(body(rows))
    espn = EspnProjections(fetch)

    async def go() -> None:
        for w in range(1, 9):
            await espn.week(SEASON, w)

    asyncio.run(go())
    assert len(espn._kept) == proj.KEPT_WEEKS


def test_a_redirect_is_a_failed_read_not_followed() -> None:
    seen: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request.url.host)
        if request.url.host == "lm-api-reads.fantasy.espn.com":
            return httpx.Response(302, headers={"location": "https://elsewhere.example/x"})
        return httpx.Response(200, content=body(GOOD))

    with pytest.raises(httpx.HTTPStatusError):
        asyncio.run(_run(http_fetch(transport=_transport(handler))(SEASON, WEEK)))
    assert seen == ["lm-api-reads.fantasy.espn.com"]
