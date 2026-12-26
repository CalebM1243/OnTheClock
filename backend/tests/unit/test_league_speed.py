"""League pages' speed (issue 784): stats kept while the rows stay equal, reads side by
side with the same error winning as before, and the warm-up after a start."""

from __future__ import annotations

import asyncio
import contextlib
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest

from ontheclock.adapters.errors import (
    NotFoundError,
    PlatformUnavailableError,
    UnexpectedPayloadError,
)
from ontheclock.adapters.sleeper.projections import SleeperStatRow
from ontheclock.domain.models import ScoringSettings
from ontheclock.lineups.sleeper import LineupService
from ontheclock.trades.sleeper import TradeService
from ontheclock.waivers import service as service_module
from ontheclock.waivers.service import (
    LeagueNotReadyError,
    WaiverService,
    settled,
    value,
)

SEASON, WEEK = "2026", 8
ROWS = [{"player_id": "1", "stats": {"pts_std": 10.0}, "player": {"position": "RB"}}]


class _User:
    user_id = "u1"


class _Client:
    """Sleeper as the pages see it. ``fail`` maps a read's name to the error it raises;
    ``calls`` counts what was asked."""

    def __init__(self, fail: dict[str, Exception] | None = None, state: Any = None) -> None:
        self.fail = fail or {}
        self.calls: list[str] = []
        self.live = 0
        self.peak = 0
        self.state = state or {"season": SEASON, "season_type": "regular", "week": WEEK}
        self.rows: Any = ROWS
        self.league: Any = {"season": SEASON}

    async def _read(self, name: str, answer: Any) -> Any:
        self.calls.append(name)
        self.live += 1
        self.peak = max(self.peak, self.live)
        try:
            await asyncio.sleep(0.005)  # reads overlap here
            if name in self.fail:
                raise self.fail[name]
            return answer
        finally:
            self.live -= 1

    async def get_raw(self, path: str) -> Any:
        kind = path.rsplit("/", 1)[-1]
        if kind.isdigit():
            kind = path.split("/")[-2]
        name = "league" if path.count("/") == 2 else kind
        return await self._read(name, self.league if name == "league" else [])

    async def get_raw_nfl_state(self) -> Any:
        return await self._read("state", self.state)

    async def get_user(self, username: str) -> _User:
        user: _User = await self._read("user", _User())
        return user

    async def get_raw_trending(self, kind: str, **_: Any) -> Any:
        return await self._read("trending", [])

    async def get_week_projections(self, season: str, week: int) -> Any:
        return await self._read(f"week{week}", self.rows)

    async def get_season_projections(self, season: str) -> Any:
        return await self._read("season", self.rows)

    async def get_week_stats(self, season: str, week: int, **_: Any) -> Any:
        return await self._read(f"stats{week}", self.rows)


def _service(client: _Client, now: list[float] | None = None, **kw: Any) -> WaiverService:
    clock = now or [0.0]
    return WaiverService(
        client,  # type: ignore[arg-type]
        monotonic=lambda: clock[0],
        clock=lambda: datetime(2026, 12, 23, tzinfo=UTC) + timedelta(seconds=clock[0]),
        **kw,
    )


# ------------------------------------------------------ equal rows keep what was built


def test_equal_rows_read_again_keep_the_stats_but_move_read_at() -> None:
    client, now = _Client(), [0.0]
    service = _service(client, now)

    async def run() -> None:
        first = await service._rows(SEASON, 0)
        now[0] = 31 * 60
        client.rows = [dict(r) for r in ROWS]  # a new list, the same rows
        second = await service._rows(SEASON, 0)
        assert client.calls.count("season") == 2  # it was read again
        assert second.rows is first.rows  # and the old rows kept
        assert second.stable_at == first.stable_at == 0.0
        assert second.at == 31 * 60
        assert second.read_at > first.read_at  # it says the rows were read just now
        now[0] = 62 * 60
        client.rows = [{**ROWS[0], "stats": {"pts_std": 11.0}}]
        third = await service._rows(SEASON, 0)
        assert third.rows is not first.rows
        assert third.stable_at == third.at == 62 * 60

    asyncio.run(run())


class _Weekly:
    generation = 3

    def held(self, week: int) -> tuple[Any, ...]:
        return ()


def test_the_season_stats_are_built_once_while_the_rows_stay_the_same(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    built: list[int] = []
    monkeypatch.setattr(
        service_module,
        "form_stats_of",
        lambda week, held, rows, scoring: built.append(1) or {},  # type: ignore[func-returns-value]
    )
    client, now = _Client(), [0.0]
    service = _service(client, now)
    scoring = ScoringSettings()

    async def run() -> None:
        weekly: Any = _Weekly()
        rows = await service._rows(SEASON, 0)
        await service._season_stats(weekly, SEASON, WEEK, rows, scoring)
        now[0] = 31 * 60  # the projections are read again, equal
        rows = await service._rows(SEASON, 0)
        await service._season_stats(weekly, SEASON, WEEK, rows, scoring)
        assert built == [1]
        now[0] = 62 * 60  # one number changed: rebuilt
        client.rows = [{**ROWS[0], "stats": {"pts_std": 12.0}}]
        rows = await service._rows(SEASON, 0)
        await service._season_stats(weekly, SEASON, WEEK, rows, scoring)
        assert built == [1, 1]

    asyncio.run(run())


# ------------------------------------------------- side by side, the same error wins


def test_settled_waits_for_every_read_and_value_raises_the_first_asked() -> None:
    done: list[str] = []

    async def read(name: str, error: Exception | None, wait: float) -> str:
        await asyncio.sleep(wait)
        done.append(name)
        if error is not None:
            raise error
        return name

    async def run() -> None:
        answers = await settled(
            read("a", NotFoundError("a"), 0.0), read("b", None, 0.02), read("c", None, 0.0)
        )
        assert sorted(done) == ["a", "b", "c"]  # nothing left running
        with pytest.raises(NotFoundError):
            value(answers[0])
        assert value(answers[1]) == "b"

    asyncio.run(run())


def _advice(service: WaiverService) -> Any:
    return service.advice("7", "me")


def _lineup(service: WaiverService) -> Any:
    return LineupService(service).week("7", "me")


def _trade(service: WaiverService) -> Any:
    return TradeService(service).league("7", "me")


PAGES = [_advice, _lineup, _trade]
GONE, DOWN, ODD = (
    NotFoundError("gone"),
    PlatformUnavailableError("down"),
    UnexpectedPayloadError("odd"),
)


@pytest.mark.parametrize("page", PAGES)
@pytest.mark.parametrize(
    ("fail", "expected"),
    [
        ({"league": GONE}, NotFoundError),
        ({"league": GONE, "state": DOWN}, NotFoundError),  # the league's, as before
        ({"rosters": DOWN, "state": ODD}, PlatformUnavailableError),
        ({"state": DOWN, "user": GONE}, PlatformUnavailableError),
        ({"user": GONE}, NotFoundError),
    ],
)
def test_the_error_that_won_before_still_wins(
    page: Any, fail: dict[str, Exception], expected: type[Exception]
) -> None:
    service = _service(_Client(fail))
    with pytest.raises(expected):
        asyncio.run(page(service))


@pytest.mark.parametrize("page", PAGES)
def test_out_of_season_wins_over_a_failed_user_lookup(page: Any) -> None:
    client = _Client({"user": GONE}, state={"season": SEASON, "season_type": "off", "week": 0})
    with pytest.raises(LeagueNotReadyError):
        asyncio.run(page(_service(client)))


@pytest.mark.parametrize("page", PAGES)
def test_a_failed_read_leaves_no_other_read_running(page: Any) -> None:
    client = _Client({"league": GONE})
    with pytest.raises(NotFoundError):
        asyncio.run(page(_service(client)))
    assert client.live == 0


def test_at_most_six_reads_at_once_on_a_page() -> None:
    for page in PAGES:
        client = _Client()
        with contextlib.suppress(Exception):  # the fake is not a full league
            asyncio.run(page(_service(client)))
        assert client.peak <= 6


# --------------------------------------------------------------------------- _numbers


class _StandIn:
    mode = "auto"

    def __init__(self) -> None:
        self.asked = 0

    async def week(self, season: str, week: int) -> Any:
        self.asked += 1

        class Made:
            source = "own"
            read_at = None

        return Made()

    async def kept_season_rows(self, season: str) -> Any:
        return None


def test_numbers_errors_come_in_the_old_order() -> None:
    async def numbers(fail: dict[str, Exception]) -> Any:
        return await _service(_Client(fail))._numbers(SEASON, WEEK, owner=False)

    with pytest.raises(NotFoundError):  # this week's first
        asyncio.run(numbers({f"week{WEEK}": GONE, f"week{WEEK + 1}": DOWN, "season": ODD}))
    with pytest.raises(PlatformUnavailableError):  # then next week's
        asyncio.run(numbers({f"week{WEEK + 1}": DOWN, "season": ODD}))
    with pytest.raises(UnexpectedPayloadError):  # then the season's
        asyncio.run(numbers({"season": ODD}))


def test_this_weeks_failure_alone_decides_the_owners_stand_in(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(service_module, "projected", lambda rows: 10_000)
    stand_in = _StandIn()

    async def run(fail: dict[str, Exception]) -> Any:
        service = _service(_Client(fail), stand_in=stand_in)
        return await service._numbers(SEASON, WEEK, owner=True)

    made = asyncio.run(run({f"week{WEEK}": DOWN}))
    assert made.stand_in is not None  # this week failed: the stand-in takes over
    assert stand_in.asked == 1
    with pytest.raises(PlatformUnavailableError):  # next week failing is not its cue
        asyncio.run(run({f"week{WEEK + 1}": DOWN}))
    assert stand_in.asked == 1


# ------------------------------------------------------------------------ the warm-up


class _Store:
    def __init__(self) -> None:
        self.reads: list[tuple[str, int]] = []

    async def read(self, season: str, week: int) -> None:
        self.reads.append((season, week))


def test_warm_up_reads_once_in_the_regular_season_and_pages_then_read_nothing_new() -> None:
    client = _Client()
    client.rows = [SleeperStatRow.model_validate(row) for row in ROWS]
    service = _service(client)
    store = _Store()
    service._weekly = store  # type: ignore[assignment]

    async def run() -> None:
        await service.warm()
        assert sorted(c for c in client.calls if c.startswith(("week", "season"))) == [
            "season",
            f"week{WEEK}",
            f"week{WEEK + 1}",
        ]
        assert store.reads == [(SEASON, WEEK)]
        before = list(client.calls)
        await service.week_rows(SEASON, WEEK, max_age=1800)  # a page's reads
        await service.season_rows(SEASON)
        assert client.calls == before

    asyncio.run(run())


def test_warm_up_does_nothing_outside_the_regular_season() -> None:
    client = _Client(state={"season": SEASON, "season_type": "off", "week": 1})
    service = _service(client)
    store = _Store()
    service._weekly = store  # type: ignore[assignment]
    asyncio.run(service.warm())
    assert client.calls == ["state"]
    assert store.reads == []


def test_warm_up_survives_every_read_failing() -> None:
    names = ["state", f"week{WEEK}", f"week{WEEK + 1}", "season"]
    for failing in ([n for n in names if n != "state"], names):
        client = _Client({n: PlatformUnavailableError("down") for n in failing})
        service = _service(client)

        class Broken(_Store):
            async def read(self, season: str, week: int) -> None:
                raise PlatformUnavailableError("down")

        service._weekly = Broken()  # type: ignore[assignment]
        asyncio.run(service.warm())  # does not raise


def test_the_server_warms_up_once_and_stops_it_at_shutdown(
    fake_sleeper: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    from fastapi.testclient import TestClient

    from ontheclock.config import Settings
    from ontheclock.main import create_app

    monkeypatch.setenv("ONTHECLOCK_LEAGUE_WARM_UP", "true")
    runs: list[int] = []
    cancelled: list[bool] = []

    async def warm(self: WaiverService) -> None:
        runs.append(1)
        try:
            await asyncio.sleep(3600)
        except asyncio.CancelledError:
            cancelled.append(True)
            raise

    monkeypatch.setattr(WaiverService, "warm", warm)
    with TestClient(create_app(Settings(environment="test"))) as api:
        assert api.get("/healthz").status_code == 200  # not held up by the warm-up
        assert runs == [1]
    assert cancelled == [True]

    monkeypatch.setenv("ONTHECLOCK_LEAGUE_WARM_UP", "false")
    runs.clear()
    with TestClient(create_app(Settings(environment="test"))) as api:
        api.get("/healthz")
    assert runs == []
