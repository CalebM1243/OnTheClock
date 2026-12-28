"""Whether the sites we depend on work for us (#1663): what counts, what is kept, and
what the server asks for itself. No network."""

from __future__ import annotations

import asyncio
import json
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient

from ontheclock import outside, outside_ask
from ontheclock.adapters.read_status import ReadStatus
from ontheclock.adapters.sleeper import SleeperClient
from ontheclock.config import Settings
from ontheclock.main import create_app
from ontheclock.outside import FILE, GOOGLE, NUMBERS, SCHEDULE, SLEEPER, Outside, listening
from ontheclock.signin import Flow, SignIn, SignInError
from tests.unit.test_signin import settings


class Clock:
    def __init__(self, month: int = 10) -> None:
        self.now = datetime(2027, month, 5, 12, tzinfo=UTC)

    def __call__(self) -> datetime:
        return self.now


def state(keeper: Outside, name: str = SLEEPER) -> str:
    return keeper.shown()[name]["state"]


def test_one_hiccup_among_good_reads_is_nothing_and_mostly_bad_is_failing() -> None:
    clock = Clock()
    keeper = Outside(None, clock)
    assert state(keeper) == "not tried yet"
    for _ in range(3):
        keeper.note(SLEEPER, True)
    keeper.note(SLEEPER, False)
    assert state(keeper) == "ok"
    clock.now += timedelta(hours=1)
    keeper.note(SLEEPER, False)
    since = keeper.shown()[SLEEPER]["failingSince"]
    clock.now += timedelta(hours=2)
    keeper.note(SLEEPER, False)
    shown = keeper.shown()[SLEEPER]
    assert (shown["state"], shown["failingSince"]) == ("failed", since)
    assert shown["failedAt"] > since
    clock.now += timedelta(hours=1)
    keeper.note(SLEEPER, True)
    assert keeper.shown()[SLEEPER] == {
        "state": "ok",
        "lastOk": "2027-10-05T16:00:00Z",
        "failingSince": "",
        "failedAt": "",
    }


def test_a_deploy_does_not_start_the_hours_again(tmp_path: Path) -> None:
    Outside(tmp_path, Clock()).note(SCHEDULE, False)
    assert state(Outside(tmp_path, Clock()), SCHEDULE) == "failed"
    for text in ("not json", "[1]", '{"schedule": 3, "other": {}}'):
        (tmp_path / FILE).write_text(text)
        assert state(Outside(tmp_path, Clock()), SCHEDULE) == "not tried yet"
    Outside(tmp_path / "gone", Clock()).note(SCHEDULE, False)  # not written: no harm


def test_only_a_listening_server_keeps_reads() -> None:
    keeper = Outside(None)
    status = ReadStatus(source=SCHEDULE)
    status.bad()
    assert state(keeper, SCHEDULE) == "not tried yet"
    with listening(keeper):
        status.bad()
    assert state(keeper, SCHEDULE) == "failed"


def client(answer: Callable[[httpx.Request], httpx.Response]) -> SleeperClient:
    async def no_wait(_seconds: float) -> None:
        return None

    return SleeperClient(
        http=httpx.AsyncClient(transport=httpx.MockTransport(answer)), sleep=no_wait
    )


def read(answer: httpx.Response, times: int = 1) -> Outside:
    keeper = Outside(None, Clock())
    sleeper = client(lambda _request: answer)

    async def go() -> None:
        for _ in range(times):
            with pytest.raises(Exception):  # noqa: B017, PT011 (any of the client's)
                await sleeper.get_league("1")

    with listening(keeper):
        asyncio.run(go())
    return keeper


@pytest.mark.parametrize(
    "answer",
    [
        httpx.Response(500),
        httpx.Response(429),
        httpx.Response(403),
        httpx.Response(200, text="<html>"),
    ],
)
def test_an_answer_that_is_sleepers_fault_counts(answer: httpx.Response) -> None:
    assert state(read(answer)) == "failed"


@pytest.mark.parametrize(
    "answer", [httpx.Response(404), httpx.Response(200, text="null"), httpx.Response(400)]
)
def test_one_private_league_read_fifty_times_is_quiet(answer: httpx.Response) -> None:
    assert state(read(answer, 50)) == "not tried yet"


def sleeper(rows: int = 300, calendar: Any = None) -> tuple[SleeperClient, list[str]]:
    asked: list[str] = []
    if calendar is None:
        calendar = {"season": "2027", "season_type": "regular", "week": 5}

    def answer(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        asked.append(path)
        if path.endswith("/state/nfl"):
            if calendar == 404:
                return httpx.Response(404)
            return httpx.Response(200, json=calendar)
        if "research" in path:
            return httpx.Response(200, json={str(n): {"owned": 1.0} for n in range(rows)})
        row = {"player_id": "1", "stats": {"pts_ppr": 3.5}}
        return httpx.Response(200, content=json.dumps([row] * rows))

    return client(answer), asked


def ask(month: int, **given: Any) -> tuple[Outside, list[str]]:
    keeper = Outside(None, Clock(month))
    reader, asked = sleeper(**given)
    with listening(keeper):
        asyncio.run(outside_ask.ask(reader, Clock(month).now))
    return keeper, asked


def test_in_season_the_weeks_projections_are_asked_for_and_must_be_full() -> None:
    keeper, asked = ask(10)
    assert state(keeper, NUMBERS) == state(keeper) == "ok"
    assert asked[0].endswith("/state/nfl")
    assert asked[1].endswith("/2027/5")
    assert asked[2].endswith("/research/regular/2027/5")
    assert len(asked) == 3
    assert state(ask(10, rows=12)[0], NUMBERS) == "failed"


def test_in_summer_the_seasons_and_in_spring_an_empty_list_is_normal() -> None:
    calendar = {"season": "2027", "season_type": "off", "week": 0}
    keeper, asked = ask(8, calendar=calendar)
    assert asked[1].endswith("/nfl/2027")
    assert state(keeper, NUMBERS) == "ok"
    keeper, asked = ask(3, rows=0, calendar=calendar)
    assert len(asked) == 1
    assert state(keeper, NUMBERS) == "ok"


@pytest.mark.parametrize("calendar", [404, {"season": "2027", "season_type": "regular"}, [1]])
def test_a_calendar_that_is_gone_or_has_no_week_is_wrong(calendar: Any) -> None:
    assert state(ask(10, calendar=calendar)[0], NUMBERS) == "failed"


def test_a_day_with_no_visitors_still_asks_and_trouble_is_retried_sooner() -> None:
    clock = Clock()
    keeper = Outside(None, clock)
    reader, asked = sleeper()
    stop = clock.now + timedelta(hours=24)

    async def sleep(seconds: float) -> None:
        clock.now += timedelta(seconds=seconds)
        if clock.now >= stop:
            raise asyncio.CancelledError

    def day(who: SleeperClient) -> None:
        with listening(keeper), pytest.raises(asyncio.CancelledError):
            asyncio.run(outside_ask.keep_asking(keeper, lambda: who, sleep=sleep, clock=clock))

    day(reader)
    assert sum(path.endswith("/state/nfl") for path in asked) == 8
    assert state(keeper) == "ok"
    clock.now += timedelta(hours=1)
    stop = clock.now + timedelta(hours=2)
    down: list[str] = []

    def refuse(request: httpx.Request) -> httpx.Response:
        down.append(request.url.path)
        return httpx.Response(500)

    day(client(refuse))
    assert len(down) > 20  # every ten minutes, each with its retries
    assert state(keeper) == "failed"


def test_projections_that_are_refused_count_while_people_read_their_leagues() -> None:
    clock = Clock()
    keeper = Outside(None, clock)
    end = clock.now + timedelta(hours=9)

    def answer(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/state/nfl"):
            return httpx.Response(200, json={"season": "2027", "season_type": "regular", "week": 5})
        return httpx.Response(403 if "projections" in request.url.path else 200, json={})

    reader = client(answer)

    async def sleep(seconds: float) -> None:
        clock.now += timedelta(seconds=seconds)
        for _ in range(5):
            await reader.get_raw("/league/1")
        if clock.now >= end:
            raise asyncio.CancelledError

    with listening(keeper), pytest.raises(asyncio.CancelledError):
        asyncio.run(outside_ask.keep_asking(keeper, lambda: reader, sleep=sleep, clock=clock))
    shown = keeper.shown()
    assert shown[SLEEPER]["state"] == "ok"
    assert shown[NUMBERS]["state"] == "failed"
    assert shown[NUMBERS]["failedAt"] > "2027-10-05T20"


def test_healthz_shows_each_site_and_no_more() -> None:
    with TestClient(create_app(Settings(environment="test"))) as api:
        outside.bad(GOOGLE)
        shown = api.get("/healthz").json()["outside"]
    assert set(shown) == set(outside.SOURCES)
    assert shown[GOOGLE]["state"] == "failed"
    assert set(shown[GOOGLE]) == {"state", "lastOk", "failingSince", "failedAt"}


@pytest.mark.parametrize(
    ("status", "error", "told"),
    [
        (401, "invalid_client", True),
        (400, "unauthorized_client", False),
        (401, "deleted_client", True),
        (400, "invalid_grant", False),
        (500, None, False),
        (503, {"code": 503}, False),
    ],
)
def test_only_googles_no_to_our_client_counts(
    status: int, error: object, told: bool, tmp_path: Path
) -> None:
    def answer(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(status, json={"error": error})

    signin = SignIn(settings(tmp_path), transport=httpx.MockTransport(answer))
    keeper = Outside(None)
    with listening(keeper), pytest.raises(SignInError):
        asyncio.run(signin.google_user("4/code", Flow("verifier", "nonce", 0.0)))
    assert (state(keeper, GOOGLE) == "failed") is told


def test_the_scores_and_depth_charts_are_kept_and_shown(tmp_path: Path) -> None:
    keeper = Outside(tmp_path, Clock())
    with listening(keeper):
        ReadStatus(Clock(), source=outside.SCORES).bad()
        ReadStatus(Clock(), source=outside.DEPTH_CHARTS).bad()
    again = Outside(tmp_path, Clock())
    assert state(again, outside.SCORES) == "failed"
    assert state(again, outside.DEPTH_CHARTS) == "failed"
