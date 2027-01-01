"""The Sleeper reader behind the power rankings: what it reads, its cache, shared
reads, and the payloads it refuses."""

from __future__ import annotations

import asyncio
from typing import Any, cast

import pytest

from ontheclock.adapters.errors import UnexpectedPayloadError
from ontheclock.adapters.sleeper.team_names import MAX_NAME
from ontheclock.powerrank import service as service_module
from ontheclock.powerrank.service import KEEP_SECONDS, PowerService, weeks_from_sleeper


class FakeClient:
    def __init__(self, season: str = "2026", state: dict[str, Any] | None = None) -> None:
        self.paths: list[str] = []
        self.season = season
        self.state = state or {"season": season, "season_type": "regular", "week": 3}
        self.gate: asyncio.Event | None = None
        self.fail: Exception | None = None
        self.weeks: Any = None

    async def get_raw_nfl_state(self) -> Any:
        return self.state

    async def get_raw(self, path: str) -> Any:
        self.paths.append(path)
        if self.gate is not None:
            await self.gate.wait()
        if self.fail is not None:
            raise self.fail
        if path.endswith("/users"):
            return [{"user_id": "a", "metadata": {"team_name": "X" * 80}}]
        if path.endswith("/rosters"):
            return [{"roster_id": 1, "owner_id": "a"}, {"roster_id": 2, "owner_id": "b"}]
        if "/matchups/" in path:
            if self.weeks is not None:
                return self.weeks
            return [{"roster_id": 1, "points": 10.0}, {"roster_id": 2, "points": 5.0}]
        return {"season": self.season, "settings": {"last_scored_leg": 4}}


def _service(client: FakeClient, clock: list[float] | None = None) -> PowerService:
    now = clock if clock is not None else [0.0]
    return PowerService(client, monotonic=lambda: now[0])  # type: ignore[arg-type]


def _weeks(client: FakeClient) -> list[str]:
    return [p for p in client.paths if "/matchups/" in p]


def test_reads_each_week_up_to_the_current_one_and_cuts_long_names() -> None:
    client = FakeClient()
    league = asyncio.run(_service(client).league("1"))
    assert _weeks(client) == ["/league/1/matchups/1", "/league/1/matchups/2"]
    assert league.weekly == {1: {1: 10.0, 2: 5.0}, 2: {1: 10.0, 2: 5.0}}
    assert league.names == {1: "X" * MAX_NAME}


@pytest.mark.parametrize(
    "state",
    [
        {"season": "2027", "season_type": "regular", "week": 2},  # a later season
        {"season": "2026", "season_type": "post", "week": 2},  # playoffs: read all scored
        {"season": "2026", "season_type": "regular", "week": None},
    ],
)
def test_outside_this_regular_season_every_scored_week_is_read(state: dict[str, Any]) -> None:
    client = FakeClient(state=state)
    asyncio.run(_service(client).league("1"))
    assert len(_weeks(client)) == 4


def test_a_league_without_a_season_is_refused() -> None:
    with pytest.raises(UnexpectedPayloadError, match="season"):
        asyncio.run(_service(FakeClient(season="next")).league("1"))


def test_a_week_that_is_not_a_list_is_refused() -> None:
    client = FakeClient()
    client.weeks = {"oops": 1}
    with pytest.raises(UnexpectedPayloadError, match="week"):
        asyncio.run(_service(client).league("1"))


def test_a_read_is_kept_for_a_while_then_read_again() -> None:
    client = FakeClient()
    clock = [0.0]
    service = _service(client, clock)

    async def go() -> None:
        await service.league("1")
        clock[0] = KEEP_SECONDS - 1
        await service.league("1")
        assert len(_weeks(client)) == 2
        clock[0] = KEEP_SECONDS
        await service.league("1")
        assert len(_weeks(client)) == 4

    asyncio.run(go())


def test_the_oldest_league_is_dropped_when_the_cache_is_full(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(service_module, "MAX_KEPT", 2)
    client = FakeClient()
    service = _service(client)

    async def go() -> None:
        for league in ("1", "2", "3"):
            await service.league(league)
        reads = len(client.paths)
        await service.league("3")
        await service.league("2")
        assert len(client.paths) == reads  # both still kept
        await service.league("1")
        assert len(client.paths) > reads  # the oldest was dropped

    asyncio.run(go())


def test_two_readers_share_one_read_and_one_failure() -> None:
    client = FakeClient()
    client.gate = asyncio.Event()
    service = _service(client)

    async def go() -> None:
        first = asyncio.create_task(service.league("1"))
        await asyncio.sleep(0)
        second = asyncio.create_task(service.league("1"))
        await asyncio.sleep(0)
        client.fail = UnexpectedPayloadError("boom")
        client.gate.set()  # type: ignore[union-attr]
        results = await asyncio.gather(first, second, return_exceptions=True)
        assert all(isinstance(r, UnexpectedPayloadError) for r in results)
        assert client.paths.count("/league/1") == 1
        client.fail = None
        assert (await service.league("1")).weekly  # a failure is not kept

    asyncio.run(go())


def test_one_who_leaves_does_not_stop_the_read_for_the_others() -> None:
    client = FakeClient()
    client.gate = asyncio.Event()
    service = _service(client)

    async def go() -> None:
        first = asyncio.create_task(service.league("1"))
        await asyncio.sleep(0)
        second = asyncio.create_task(service.league("1"))
        await asyncio.sleep(0)
        first.cancel()
        async with asyncio.timeout(5):
            with pytest.raises(asyncio.CancelledError):
                await first
            cast(asyncio.Event, client.gate).set()
            assert (await second).weekly
        assert client.paths.count("/league/1") == 1

    asyncio.run(go())


def test_names_come_only_from_a_team_name() -> None:
    league = weeks_from_sleeper(
        {},
        [
            {"user_id": "a", "display_name": "alice", "metadata": {"team_name": " Aces "}},
            {"user_id": "b", "display_name": "bob", "metadata": {"team_name": ""}},
            {"user_id": "c", "display_name": "carl"},
        ],
        [{"roster_id": i, "owner_id": o} for i, o in ((1, "a"), (2, "b"), (3, "c"))],
    )
    assert league.names == {1: "Aces"}


def _state(season_type: str, week: Any, season: str = "2026") -> dict[str, Any]:
    return {"season": season, "season_type": season_type, "week": week}


@pytest.mark.parametrize(
    "state",
    [
        _state("pre", 1),
        _state("pre", 0),
        _state("regular", 1),  # week 1 before or during its games
        _state("regular", 0),
        _state("regular", 5, season="2025"),  # the state is in an earlier season
    ],
)
def test_nothing_is_read_for_a_league_without_a_finished_week(state: dict[str, Any]) -> None:
    client = FakeClient(state=state)
    league = asyncio.run(_service(client).league("1"))
    assert _weeks(client) == []
    assert league.weekly == {}


def test_without_a_scored_week_the_running_week_is_not_read() -> None:
    client = FakeClient(state=_state("regular", 2))
    client_league = client.get_raw

    async def no_scored(path: str) -> Any:
        found = await client_league(path)
        if path == "/league/1":
            return {"season": "2026", "settings": {}}
        return found

    client.get_raw = no_scored  # type: ignore[method-assign]
    asyncio.run(_service(client).league("1"))
    assert _weeks(client) == ["/league/1/matchups/1"]


def test_week_ten_reads_the_nine_scored_weeks() -> None:
    client = FakeClient(state=_state("regular", 10))
    client_league = client.get_raw

    async def nine(path: str) -> Any:
        found = await client_league(path)
        return (
            {"season": "2026", "settings": {"last_scored_leg": 9}} if path == "/league/1" else found
        )

    client.get_raw = nine  # type: ignore[method-assign]
    asyncio.run(_service(client).league("1"))
    assert len(_weeks(client)) == 9


def test_a_team_with_nobody_on_it_has_no_score() -> None:
    rows = [
        {"roster_id": 1, "points": 10.0, "players": ["a"]},
        {"roster_id": 2, "points": 0.0, "players": ["b"]},
        {"roster_id": 3, "points": 0.0, "players": []},
        {"roster_id": 4, "points": 0.0, "players": None},
    ]
    league = weeks_from_sleeper({1: rows}, [], [])
    assert league.weekly == {1: {1: 10.0, 2: 0.0}}


def test_no_week_before_the_league_began_is_ranked() -> None:
    class Late(FakeClient):
        async def get_raw(self, path: str) -> Any:
            got = await super().get_raw(path)
            if "settings" in got and isinstance(got, dict):
                return {**got, "settings": {"last_scored_leg": 4, "start_week": 2}}
            return got

    league = asyncio.run(_service(Late()).league("1"))
    assert list(league.weekly) == [2]
