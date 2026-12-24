"""ESPN's named analysts' own pre-season ranks, saved daily in August (``espn-rankers``,
issue #877). Every answer is made up in the shape of ESPN's ``kona_player_info``."""

from __future__ import annotations

import asyncio
import json
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import httpx
import pytest

from ontheclock.adapters.espn import rankers
from ontheclock.adapters.espn.rankers import parse
from ontheclock.inseason.capture import (
    Gaps,
    capture_once,
    check_rankers,
    rankers_open,
)
from ontheclock.inseason.health import judge
from ontheclock.inseason.service import CaptureLoop
from ontheclock.inseason.store import CaptureError, CaptureStore
from tests.unit.test_inseason_captures import Clock, Reader, state

AUG1 = datetime(2027, 8, 1, 14, 0, tzinfo=UTC)
KICKOFF = datetime(2027, 9, 10, 0, 20, tzinfo=UTC)
ANALYSTS = (3, 5, 6, 7, 9, 10, 11, 12)


def entry(
    source: int, rank: int, *, kind: str = "PPR", slot: int = 2, **extra: Any
) -> dict[str, Any]:
    return {
        "rankType": kind,
        "slotId": slot,
        "rankSourceId": source,
        "rank": rank,
        "averageRank": None if source else 12.5,
        "published": True,  # not kept
    } | extra


def answer(n: int = 200, sources: tuple[int, ...] = ANALYSTS, *, other_weeks: bool = True) -> bytes:
    players = []
    for i in range(n):
        ranks = [entry(0, 0)] + [entry(s, i + 1) for s in sources]
        player: dict[str, Any] = {
            "defaultPositionId": 2,
            "fullName": f"Made Up {i}",  # never kept
            "rankings": {"0": ranks},
        }
        if other_weeks:
            player["rankings"]["1"] = [entry(3, 5)]
        players.append({"id": 4_000_000 + i, "player": player})
    return json.dumps({"players": players}).encode()


class Fetch:
    def __init__(self, body: Any = None) -> None:
        self.body = answer() if body is None else body
        self.seasons: list[int] = []

    async def __call__(self, season: int) -> bytes:
        self.seasons.append(season)
        if isinstance(self.body, BaseException):
            raise self.body
        return self.body


def read(fetch: rankers.Fetch) -> bytes:
    async def once() -> bytes:
        return await fetch(2027)

    return asyncio.run(once())


def kickoffs(found: list[datetime] | BaseException) -> Any:
    async def read(season: int, week: int) -> list[datetime]:
        assert week == 1
        if isinstance(found, BaseException):
            raise found
        return found

    return read


def go(store: CaptureStore, clock: Clock, fetch: Fetch, **kwargs: Any) -> list[str]:
    reader = Reader(state=state("pre", 1))
    done = asyncio.run(capture_once(reader, store, clock=clock, rankers=fetch, **kwargs))
    return [o.line() for o in done if o.kind == "espn-rankers"]


@pytest.fixture
def store(tmp_path: Path) -> CaptureStore:
    return CaptureStore(tmp_path / "caps")


# ---------------------------------------------------------------------------- shape


def test_only_ids_places_and_week_zero_are_kept() -> None:
    kept, info = parse(answer())
    assert info == "8 analysts"
    assert len(kept) == 200
    first = kept[0]
    assert set(first) == {"id", "pos", "ranks"}
    assert "Made Up" not in json.dumps(kept)
    assert all(
        set(e) == {"rankType", "slotId", "rankSourceId", "rank", "averageRank"}
        for e in first["ranks"]
    )
    assert len(first["ranks"]) == 9  # week "1" is dropped


def test_the_average_with_place_zero_survives_and_unknown_analysts_are_kept() -> None:
    kept, _ = parse(answer(sources=(3, 5, 6, 99)))
    ranks = kept[0]["ranks"]
    average = [e for e in ranks if e["rankSourceId"] == 0]
    assert average == [
        {"rankType": "PPR", "slotId": 2, "rankSourceId": 0, "rank": 0, "averageRank": 12.5}
    ]
    assert any(e["rankSourceId"] == 99 for e in ranks)


def test_players_past_the_cap_are_not_kept() -> None:
    body = json.loads(answer(n=rankers.MAX_PLAYERS))
    last = json.loads(answer(n=1))["players"][0]
    last["id"] = 9_999_999
    body["players"].append(last)  # the 1,001st player
    kept, _ = parse(json.dumps(body).encode())
    assert len(kept) == rankers.MAX_PLAYERS
    assert all(p["id"] != 9_999_999 for p in kept)


def test_the_average_alone_is_not_an_analyst() -> None:
    with pytest.raises(ValueError, match="only 0 analysts"):
        parse(answer(sources=()))


@pytest.mark.parametrize(
    "body",
    [
        answer(sources=(3, 5)),  # two analysts
        answer(n=149),  # nobody ranks 150
        b"not json",
        b"[]",
        json.dumps({"players": []}).encode(),
        json.dumps({"players": [{"id": 1}]}).encode(),
    ],
)
def test_a_wrong_shape_or_too_few_analysts_is_refused(body: bytes) -> None:
    with pytest.raises(ValueError, match=r"."):
        parse(body)
    with pytest.raises(CaptureError):
        check_rankers(body)


def test_ranks_in_other_rank_types_do_not_count_toward_the_check() -> None:
    players = []
    for i in range(200):
        ranks = [entry(s, i + 1, kind="STANDARD") for s in ANALYSTS]
        players.append({"id": i + 1, "player": {"defaultPositionId": 2, "rankings": {"0": ranks}}})
    with pytest.raises(ValueError, match="in PPR"):
        parse(json.dumps({"players": players}).encode())


def test_malformed_entries_are_dropped_not_kept() -> None:
    body = json.loads(answer())
    bad = [{"rankType": "PPR"}, "x", entry(3, 1) | {"rank": "1"}, entry(3, 1) | {"slotId": True}]
    body["players"][0]["player"]["rankings"]["0"] += bad
    kept, _ = parse(json.dumps(body).encode())
    assert len(kept[0]["ranks"]) == 9


# -------------------------------------------------------------------------- the days


@pytest.mark.parametrize(
    ("now", "first", "open_"),
    [
        (datetime(2027, 7, 31, 23, 0, tzinfo=UTC), [KICKOFF], False),
        (AUG1, [KICKOFF], True),
        (datetime(2027, 9, 9, 23, 0, tzinfo=UTC), [KICKOFF], True),
        (KICKOFF, [KICKOFF], False),
        (KICKOFF + timedelta(hours=3), [KICKOFF], False),
        (datetime(2027, 9, 10, 12, 0, tzinfo=UTC), [], True),
        (datetime(2027, 9, 11, 0, 0, tzinfo=UTC), [], False),
        (datetime(2027, 8, 1, tzinfo=UTC), None, True),
    ],
)
def test_the_days_it_is_read(now: datetime, first: list[datetime] | None, open_: bool) -> None:
    assert rankers_open(now, first) is open_


def test_read_on_1_august_not_twice_in_a_day_and_again_the_next(store: CaptureStore) -> None:
    clock, fetch = Clock(AUG1), Fetch()
    first = go(store, clock, fetch, kickoffs=kickoffs([KICKOFF]))
    assert first[0].startswith("espn-rankers 2027: saved (200 rows")
    assert fetch.seasons == [2027]
    clock.now += timedelta(hours=1)
    assert "too soon" in go(store, clock, fetch, kickoffs=kickoffs([KICKOFF]))[0]
    clock.now = AUG1 + timedelta(hours=22)
    assert "too soon" in go(store, clock, fetch, kickoffs=kickoffs([KICKOFF]))[0]
    assert fetch.seasons == [2027]
    clock.now = AUG1 + timedelta(hours=24)
    assert go(store, clock, fetch, kickoffs=kickoffs([KICKOFF]))[0].startswith(
        "espn-rankers 2027: unchanged"
    )
    assert fetch.seasons == [2027, 2027]


def test_not_read_on_31_july(store: CaptureStore) -> None:
    clock, fetch = Clock(datetime(2027, 7, 31, 23, 0, tzinfo=UTC)), Fetch()
    assert go(store, clock, fetch, kickoffs=kickoffs([KICKOFF]), window=None) == []
    assert fetch.seasons == []


def test_not_read_after_the_first_kickoff(store: CaptureStore) -> None:
    clock, fetch = Clock(datetime(2027, 9, 8, 16, 0, tzinfo=UTC)), Fetch()
    assert go(store, clock, fetch, kickoffs=kickoffs([KICKOFF])) != []
    clock.now = KICKOFF + timedelta(hours=1)
    fetch.seasons.clear()
    assert go(store, clock, fetch, kickoffs=kickoffs([KICKOFF])) == []
    assert fetch.seasons == []


def test_without_a_schedule_it_stops_after_10_september(store: CaptureStore) -> None:
    fetch = Fetch()
    clock = Clock(datetime(2027, 9, 10, 0, 0, tzinfo=UTC))
    assert go(store, clock, fetch, kickoffs=kickoffs(OSError("down"))) != []
    assert fetch.seasons == [2027]
    clock.now = datetime(2027, 9, 11, 3, 0, tzinfo=UTC)
    assert go(store, clock, fetch, kickoffs=kickoffs(OSError("down"))) == []
    assert go(store, clock, fetch, kickoffs=None) == []
    assert fetch.seasons == [2027]


def test_it_is_read_whatever_sleepers_calendar_says(store: CaptureStore) -> None:
    clock, fetch = Clock(AUG1), Fetch()
    reader = Reader(state=state("off", 0, season="2026"))
    done = asyncio.run(capture_once(reader, store, clock=clock, rankers=fetch))
    assert [o.status for o in done if o.kind == "espn-rankers"] == ["saved"]


def test_nothing_is_read_without_a_fetch(store: CaptureStore) -> None:
    reader = Reader(state=state("pre", 1))
    done = asyncio.run(capture_once(reader, store, clock=Clock(AUG1)))
    assert all(o.kind != "espn-rankers" for o in done)


# ------------------------------------------------------------------------ failures


@pytest.mark.parametrize(
    "body",
    [
        answer(sources=(3, 5)),
        b"<html>moved</html>",
        b"x" * 10,
        OSError("ESPN is down"),
        httpx.ReadTimeout("slow"),
        ValueError("ESPN's answer is too large"),
    ],
)
def test_a_bad_answer_saves_nothing_and_other_kinds_still_run(
    store: CaptureStore, body: Any
) -> None:
    clock, fetch = Clock(AUG1), Fetch(body)
    reader = Reader(state=state("pre", 1))
    done = asyncio.run(capture_once(reader, store, clock=clock, rankers=fetch))
    mine = [o for o in done if o.kind == "espn-rankers"]
    assert [o.status for o in mine] == ["failed"]
    assert store.entries("espn-rankers") == []
    assert {o.kind for o in done} >= {"state", "season-projections", "players"}
    assert store.entries("season-projections") != []


def test_a_slow_answer_times_out(store: CaptureStore) -> None:
    async def hang(season: int) -> bytes:
        await asyncio.sleep(3600)
        return b""

    done = asyncio.run(
        capture_once(
            Reader(state=state("pre", 1)),
            store,
            clock=Clock(AUG1),
            rankers=hang,
            timeout_seconds=0.05,
        )
    )
    mine = [o for o in done if o.kind == "espn-rankers"]
    assert mine[0].status == "failed"
    assert "no answer within" in mine[0].detail


def test_a_failing_schedule_does_not_stop_the_read(store: CaptureStore) -> None:
    fetch = Fetch()
    assert go(store, Clock(AUG1), fetch, kickoffs=kickoffs(RuntimeError("x")))[0].find("saved") > 0


def test_a_failure_is_retried_next_run_and_health_stays_ok(store: CaptureStore) -> None:
    clock = Clock(AUG1)
    bad = Fetch(OSError("down"))
    for hours in range(0, 72, 1):
        clock.now = AUG1 + timedelta(hours=hours)
        asyncio.run(capture_once(Reader(state=state("pre", 1)), store, clock=clock, rankers=bad))
    assert len(bad.seasons) == 72  # tried every hour, saved never
    assert store.entries("espn-rankers") == []
    good = Fetch()
    clock.now += timedelta(hours=1)
    assert go(store, clock, good)[0].startswith("espn-rankers 2027: saved")


def test_health_ignores_the_rankers_kind(store: CaptureStore) -> None:
    clock = Clock(AUG1)
    asyncio.run(
        capture_once(
            Reader(state=state("regular", 1)), store, clock=clock, rankers=Fetch(OSError())
        )
    )
    without = judge(store.entries(), clock.now)
    asyncio.run(
        capture_once(Reader(state=state("regular", 1)), store, clock=clock, rankers=Fetch())
    )
    assert judge(store.entries(), clock.now) == without
    assert store.entries("espn-rankers")


# ------------------------------------------------------------- store, loop, reading


def test_as_of_gives_the_last_copy_at_or_before_a_moment(store: CaptureStore) -> None:
    clock = Clock(AUG1)
    for day, rank_shift in enumerate((0, 1, 2)):
        clock.now = AUG1 + timedelta(days=day)
        body = json.loads(answer())
        body["players"][0]["player"]["rankings"]["0"][1]["rank"] = 50 + rank_shift
        go(store, clock, Fetch(json.dumps(body).encode()))
    got = store.as_of("espn-rankers", "2027", AUG1 + timedelta(days=1, hours=5))
    assert got is not None
    assert got.taken_at == AUG1 + timedelta(days=1)
    first_entry = store.load(got)[0]["ranks"][1]
    assert first_entry["rank"] == 51
    assert store.as_of("espn-rankers", "2027", AUG1 - timedelta(seconds=1)) is None


def test_the_loop_shows_when_the_rankers_were_last_read(store: CaptureStore) -> None:
    clock = Clock(AUG1)
    loop = CaptureLoop(Reader(state=state("pre", 1)), store, clock=clock, rankers=Fetch())
    assert loop.rankers_at == ""
    asyncio.run(loop.tick())
    loop._health = None  # the cache is a minute long
    assert loop.rankers_at == "2027-08-01T14:00+00:00"


def test_the_gap_default_is_a_day_less_an_hour() -> None:
    assert Gaps().rankers == timedelta(hours=23)


def test_the_real_read_asks_for_the_open_address_with_its_filter() -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, content=answer(5))

    fetch = rankers.http_fetch(transport=httpx.MockTransport(handler))
    body = read(fetch)
    assert json.loads(body)["players"]
    request = seen[0]
    assert request.url.path == "/apis/v3/games/ffl/seasons/2027/segments/0/leaguedefaults/3"
    assert request.url.params["view"] == "kona_player_info"
    assert request.url.params["scoringPeriodId"] == "0"
    assert json.loads(request.headers["X-Fantasy-Filter"])["players"]["limit"] == 700
    assert "authorization" not in request.headers
    assert "cookie" not in request.headers


def test_an_answer_over_the_limit_is_refused(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(rankers, "MAX_BYTES", 1_000)

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content=b"x" * 5_000)

    fetch = rankers.http_fetch(transport=httpx.MockTransport(handler))
    with pytest.raises(ValueError, match="too large"):
        read(fetch)


def test_the_limit_is_forty_megabytes_and_the_filter_asks_for_700() -> None:
    assert rankers.MAX_BYTES == 40_000_000
    assert json.loads(rankers.FILTER)["players"]["limit"] == 700
