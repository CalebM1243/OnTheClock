"""The shared reader: repeated answers are one call; errors, Refresh and age."""

from __future__ import annotations

import asyncio
from collections.abc import Iterator

import httpx
import pytest
import respx

from ontheclock.adapters.errors import NotFoundError, PlatformUnavailableError
from ontheclock.adapters.sleeper import SharedSleeperClient, SleeperClient, reading_fresh
from ontheclock.adapters.sleeper.client import DEFAULT_BASE_URL
from ontheclock.adapters.sleeper.shared import UNKNOWN_LEAGUES, rule_for

BASE = DEFAULT_BASE_URL
LEAGUE = "1180000000000000001"


class Clock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


async def _no_sleep(_: float) -> None:
    return None


def _client(clock: Clock, **kw: object) -> SharedSleeperClient:
    return SharedSleeperClient(sleep=_no_sleep, backoff_seconds=0, clock=clock, **kw)  # type: ignore[arg-type]


@pytest.fixture
def router() -> Iterator[respx.MockRouter]:
    with respx.mock(assert_all_called=False) as r:
        yield r


def test_rules_cover_only_what_may_be_shared() -> None:
    assert rule_for("/state/nfl") is not None
    assert rule_for("/user/CalebM1243") is not None
    assert rule_for(f"/league/{LEAGUE}/rosters") is not None
    assert rule_for(f"/league/{LEAGUE}/transactions/3") is not None
    for live in (f"/draft/{LEAGUE}", f"/draft/{LEAGUE}/picks", f"/league/{LEAGUE}/drafts"):
        assert rule_for(live) is None


async def test_two_requests_at_once_make_one_call(router: respx.MockRouter) -> None:
    gate = asyncio.Event()

    async def slow(_: httpx.Request) -> httpx.Response:
        await gate.wait()
        return httpx.Response(200, json={"season": "2026", "season_type": "pre", "week": 3})

    route = router.get(f"{BASE}/state/nfl").mock(side_effect=slow)
    async with _client(Clock()) as client:
        first = asyncio.create_task(client.get_raw_nfl_state())
        second = asyncio.create_task(client.get_raw_nfl_state())
        await asyncio.sleep(0.01)
        gate.set()
        assert await first == await second == {"season": "2026", "season_type": "pre", "week": 3}
    assert route.call_count == 1


async def test_an_answer_is_kept_for_its_time_then_read_again(router: respx.MockRouter) -> None:
    route = router.get(f"{BASE}/league/{LEAGUE}/rosters").mock(
        return_value=httpx.Response(200, json=[{"roster_id": 1, "players": []}])
    )
    clock = Clock()
    async with _client(clock) as client:
        await client.get_raw(f"/league/{LEAGUE}/rosters")
        clock.now += 19.9
        await client.get_raw(f"/league/{LEAGUE}/rosters")
        assert route.call_count == 1
        clock.now += 0.2  # a roster more than 20 s old is never used
        await client.get_raw(f"/league/{LEAGUE}/rosters")
        assert route.call_count == 2


async def test_state_and_user_are_kept_longer(router: respx.MockRouter) -> None:
    state = router.get(f"{BASE}/state/nfl").mock(
        return_value=httpx.Response(200, json={"season": "2026", "season_type": "pre", "w": 1})
    )
    user = router.get(f"{BASE}/user/Caleb").mock(
        return_value=httpx.Response(200, json={"user_id": "1", "username": "caleb"})
    )
    clock = Clock()
    async with _client(clock) as client:
        for _ in range(2):
            await client.get_raw_nfl_state()
            assert (await client.get_user("Caleb")).user_id == "1"
            assert (await client.get_user("caleb")).user_id == "1"  # same name, any case
            clock.now += 30
        clock.now += 40  # 100 s: state expired, the id (an hour) has not
        await client.get_raw_nfl_state()
        await client.get_user("CALEB")
    assert state.call_count == 2
    assert user.call_count == 1


async def test_an_error_is_not_kept(router: respx.MockRouter) -> None:
    route = router.get(f"{BASE}/state/nfl").mock(
        side_effect=[
            httpx.Response(500),
            httpx.Response(200, json={"season": "2026", "season_type": "pre", "w": 2}),
        ]
    )
    async with _client(Clock(), max_attempts=1) as client:
        with pytest.raises(PlatformUnavailableError):
            await client.get_raw_nfl_state()
        assert await client.get_raw_nfl_state() == {"season": "2026", "season_type": "pre", "w": 2}
    assert route.call_count == 2


async def test_everyone_waiting_gets_the_error(router: respx.MockRouter) -> None:
    gate = asyncio.Event()

    async def fail(_: httpx.Request) -> httpx.Response:
        await gate.wait()
        return httpx.Response(500)

    route = router.get(f"{BASE}/state/nfl").mock(side_effect=fail)
    async with _client(Clock(), max_attempts=1) as client:
        tasks = [asyncio.create_task(client.get_raw_nfl_state()) for _ in range(3)]
        await asyncio.sleep(0.01)
        gate.set()
        results = await asyncio.gather(*tasks, return_exceptions=True)
    assert all(isinstance(r, PlatformUnavailableError) for r in results)
    assert route.call_count == 1


async def test_one_caller_leaving_does_not_fail_the_others(router: respx.MockRouter) -> None:
    gate = asyncio.Event()

    async def slow(_: httpx.Request) -> httpx.Response:
        await gate.wait()
        return httpx.Response(200, json={"season": "2026", "season_type": "pre", "w": 3})

    route = router.get(f"{BASE}/state/nfl").mock(side_effect=slow)
    async with _client(Clock()) as client:
        leaver = asyncio.create_task(client.get_raw_nfl_state())
        stayer = asyncio.create_task(client.get_raw_nfl_state())
        await asyncio.sleep(0.01)
        leaver.cancel()
        await asyncio.sleep(0)
        gate.set()
        assert await stayer == {"season": "2026", "season_type": "pre", "w": 3}
        # and the answer was kept for the next one
        assert await client.get_raw_nfl_state() == {"season": "2026", "season_type": "pre", "w": 3}
    assert route.call_count == 1


async def test_refresh_reads_again_and_keeps_the_new_answer(router: respx.MockRouter) -> None:
    route = router.get(f"{BASE}/league/{LEAGUE}").mock(
        side_effect=[
            httpx.Response(200, json={"season": "2026", "season_type": "pre", "n": 1}),
            httpx.Response(200, json={"season": "2026", "season_type": "pre", "n": 2}),
        ]
    )
    async with _client(Clock()) as client:
        assert await client.get_raw(f"/league/{LEAGUE}") == {
            "season": "2026",
            "season_type": "pre",
            "n": 1,
        }
        with reading_fresh():
            assert await client.get_raw(f"/league/{LEAGUE}") == {
                "season": "2026",
                "season_type": "pre",
                "n": 2,
            }
        assert await client.get_raw(f"/league/{LEAGUE}") == {
            "season": "2026",
            "season_type": "pre",
            "n": 2,
        }
    assert route.call_count == 2


async def test_a_caller_cannot_change_what_another_gets(router: respx.MockRouter) -> None:
    router.get(f"{BASE}/league/{LEAGUE}/rosters").mock(
        return_value=httpx.Response(200, json=[{"roster_id": 1, "players": []}])
    )
    async with _client(Clock()) as client:
        first = await client.get_raw(f"/league/{LEAGUE}/rosters")
        first.append("junk")
        first[0]["roster_id"] = 99
        assert await client.get_raw(f"/league/{LEAGUE}/rosters") == [
            {"roster_id": 1, "players": []}
        ]


async def test_live_draft_reads_are_not_shared(router: respx.MockRouter) -> None:
    route = router.get(f"{BASE}/draft/{LEAGUE}/picks").mock(
        return_value=httpx.Response(200, json=[])
    )
    async with _client(Clock()) as client:
        await client.get_raw(f"/draft/{LEAGUE}/picks")
        await client.get_raw(f"/draft/{LEAGUE}/picks")
    assert route.call_count == 2
    assert client.calls == {"other": 2}


async def test_the_plain_client_is_unchanged(router: respx.MockRouter) -> None:
    route = router.get(f"{BASE}/state/nfl").mock(
        return_value=httpx.Response(200, json={"season": "2026", "season_type": "pre"})
    )
    async with SleeperClient(sleep=_no_sleep, backoff_seconds=0) as client:
        await client.get_raw_nfl_state()
        await client.get_raw_nfl_state()
    assert route.call_count == 2


async def test_the_number_kept_is_bounded_and_the_oldest_go(router: respx.MockRouter) -> None:
    router.get(url__regex=rf"{BASE}/league/\d+").mock(
        return_value=httpx.Response(200, json={"season": "2026", "season_type": "pre", "a": 1})
    )
    async with _client(Clock(), max_kept=3) as client:
        for n in range(5):
            await client.get_raw(f"/league/{n}")
        assert len(client._kept) == 3
        assert "/league/0" not in client._kept
        assert "/league/4" in client._kept


async def test_answers_past_their_time_are_dropped_and_the_total_by_size_holds(
    router: respx.MockRouter,
) -> None:
    router.get(url__regex=rf"{BASE}/league/\d+/matchups/1$").mock(
        return_value=httpx.Response(200, json=[{"players": [], "pad": "x" * 1000}])
    )
    clock = Clock()
    async with _client(clock, max_kept_bytes=50_000) as client:
        for n in range(5000):
            await client.get_raw(f"/league/{n}/matchups/1")
            clock.now += 0.25  # 20 minutes in all; an answer lives 20 s
            assert client._bytes <= 50_000
            live = [k for k, kept in client._kept.items() if kept[0] > clock.now]
            assert len(client._kept) <= len(live) + 5  # at most a second's worth past time
        assert len(client._kept) < 100
        assert client._bytes == sum(kept[2] for kept in client._kept.values())


async def test_a_slow_older_call_does_not_overwrite_what_refresh_read(
    router: respx.MockRouter,
) -> None:
    release = asyncio.Event()
    answers = iter(["old", "new"])

    async def reply(_: httpx.Request) -> httpx.Response:
        mine = next(answers)
        if mine == "old":
            await release.wait()
        return httpx.Response(200, json={"season": "2026", "season_type": "pre", "v": mine})

    router.get(f"{BASE}/league/{LEAGUE}/rosters").mock(side_effect=reply)
    async with _client(Clock()) as client:
        slow = asyncio.create_task(client.get_raw(f"/league/{LEAGUE}/rosters"))
        await asyncio.sleep(0.01)
        with reading_fresh():
            assert await client.get_raw(f"/league/{LEAGUE}/rosters") == {
                "season": "2026",
                "season_type": "pre",
                "v": "new",
            }
        release.set()
        assert await slow == {
            "season": "2026",
            "season_type": "pre",
            "v": "old",
        }  # the caller who asked first still gets its own
        assert await client.get_raw(f"/league/{LEAGUE}/rosters") == {
            "season": "2026",
            "season_type": "pre",
            "v": "new",
        }


async def test_an_empty_list_of_members_is_not_kept(router: respx.MockRouter) -> None:
    route = router.get(f"{BASE}/league/{LEAGUE}/users").mock(
        side_effect=[httpx.Response(200, json=[]), httpx.Response(200, json=[{"user_id": "1"}])]
    )
    async with _client(Clock()) as client:
        assert await client.get_raw(f"/league/{LEAGUE}/users") == []
        assert await client.get_raw(f"/league/{LEAGUE}/users") == [{"user_id": "1"}]
        assert await client.get_raw(f"/league/{LEAGUE}/users") == [{"user_id": "1"}]
    assert route.call_count == 2


async def test_an_answers_age_counts_from_when_the_call_was_sent_not_asked(
    router: respx.MockRouter,
) -> None:
    clock = Clock()

    class Slow:
        async def acquire(self) -> None:
            clock.now += 30  # a long wait for a turn

    router.get(f"{BASE}/league/{LEAGUE}/rosters").mock(
        return_value=httpx.Response(200, json=[{"roster_id": 1, "players": []}])
    )
    async with _client(clock, limiter=Slow()) as client:
        await client.get_raw(f"/league/{LEAGUE}/rosters")
        await client.get_raw(f"/league/{LEAGUE}/rosters")
        assert len(router.calls) == 1  # kept although asked 30 s before it landed
        clock.now += 21
        await client.get_raw(f"/league/{LEAGUE}/rosters")
        assert len(router.calls) == 2


async def test_an_alerts_missing_leagues_do_not_count_against_it(
    router: respx.MockRouter,
) -> None:
    from ontheclock.adapters.fair import alert_turn

    router.get(url__regex=rf"{BASE}/league/\d+$").mock(
        return_value=httpx.Response(200, content=b"null")
    )
    async with _client(Clock()) as client:
        with alert_turn(7):
            for n in range(UNKNOWN_LEAGUES + 5):
                with pytest.raises(NotFoundError):
                    await client.get_raw(f"/league/{n}")


def _listed(**changes: object) -> dict[str, object]:
    return {
        "league_id": LEAGUE,
        "status": "in_season",
        "settings": {"waiver_type": 2},
        "scoring_settings": {"rec": 1.0},
        "roster_positions": ["QB", "BN"],
        **changes,
    }


@pytest.mark.parametrize(("status", "kept"), [("in_season", 600), ("pre_draft", 20)])
async def test_a_league_that_is_playing_is_kept_ten_minutes(
    router: respx.MockRouter, status: str, kept: int
) -> None:
    route = router.get(f"{BASE}/league/{LEAGUE}").mock(
        return_value=httpx.Response(200, json=_listed(status=status))
    )
    clock = Clock()
    async with _client(clock) as client:
        await client.get_raw(f"/league/{LEAGUE}")
        clock.now += kept - 0.1
        await client.get_raw(f"/league/{LEAGUE}")
        assert route.call_count == 1
        clock.now += 0.2
        await client.get_raw(f"/league/{LEAGUE}")
        assert route.call_count == 2
        with reading_fresh():
            await client.get_raw(f"/league/{LEAGUE}")
        assert route.call_count == 3


@pytest.mark.parametrize(
    ("listed", "calls"),
    [
        (_listed(), 0),
        (_listed(status="pre_draft"), 1),
        (_listed(scoring_settings=None), 1),
        (_listed(league_id="../state/nfl"), 1),
    ],
)
async def test_the_league_list_saves_the_call_for_a_league_that_is_playing(
    router: respx.MockRouter, listed: dict[str, object], calls: int
) -> None:
    router.get(f"{BASE}/user/1/leagues/nfl/2026").mock(
        return_value=httpx.Response(200, json=[listed, "odd", {}])
    )
    route = router.get(f"{BASE}/league/{LEAGUE}").mock(
        return_value=httpx.Response(200, json=_listed(settings={"waiver_type": 0}))
    )
    async with _client(Clock()) as client:
        await client.get_raw("/user/1/leagues/nfl/2026")
        league = await client.get_raw(f"/league/{LEAGUE}")
    assert route.call_count == calls
    assert league["settings"]["waiver_type"] == (0 if calls else 2)


async def test_a_list_asked_before_a_refresh_does_not_undo_it(router: respx.MockRouter) -> None:
    gate = asyncio.Event()

    async def slow(_: httpx.Request) -> httpx.Response:
        await gate.wait()
        return httpx.Response(200, json=[_listed(settings={"waiver_type": 1})])

    router.get(f"{BASE}/user/1/leagues/nfl/2026").mock(side_effect=slow)
    router.get(f"{BASE}/league/{LEAGUE}").mock(
        return_value=httpx.Response(200, json=_listed(settings={"waiver_type": 2}))
    )
    async with _client(Clock()) as client:
        listing = asyncio.create_task(client.get_raw("/user/1/leagues/nfl/2026"))
        await asyncio.sleep(0.01)
        with reading_fresh():
            await client.get_raw(f"/league/{LEAGUE}")
        gate.set()
        await listing
        league = await client.get_raw(f"/league/{LEAGUE}")
    assert league["settings"]["waiver_type"] == 2


async def test_a_league_refresh_gets_past_sleepers_own_copy(router: respx.MockRouter) -> None:
    route = router.get(url__startswith=f"{BASE}/league/{LEAGUE}/rosters").mock(
        return_value=httpx.Response(200, json=[{"roster_id": 1, "players": []}])
    )
    state = router.get(url__startswith=f"{BASE}/players/nfl").mock(
        return_value=httpx.Response(200, json={"1": {}})
    )
    clock = Clock()
    async with _client(clock) as client:
        await client.get_raw(f"/league/{LEAGUE}/rosters")
        with reading_fresh():
            await client.get_raw(f"/league/{LEAGUE}/rosters")
            await client.get_raw("/players/nfl")
    plain, refreshed = (call.request.url.query for call in route.calls)
    assert plain == b""
    assert refreshed.startswith(b"_=")
    assert state.calls.last.request.url.query == b""  # only a league's own reads
