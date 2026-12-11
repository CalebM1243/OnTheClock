"""The live Sleeper event stream, driven against a fake Sleeper API.

A fake clock and ``sleep`` make the polling loop deterministic: each ``sleep`` advances
fake time, and the test schedules changes to what Sleeper returns at given times, just
like a draft progressing between polls. Default cadence: picks every 3 s while drafting,
draft re-checked every 30 s while drafting and every 15 s otherwise.
"""

from __future__ import annotations

import asyncio
import copy
from collections.abc import Callable
from typing import Any

import pytest

from ontheclock.adapters.base import DraftSource
from ontheclock.adapters.errors import NotFoundError, PlatformUnavailableError, WatchTimeoutError
from ontheclock.adapters.sleeper import PollingConfig, SleeperClient, SleeperDraftSource
from ontheclock.domain import DraftStatus
from ontheclock.domain.events import (
    ContextLoaded,
    DraftEvent,
    PickMade,
    PicksInvalidated,
    SourceDegraded,
    SourceRecovered,
    StatusChanged,
)
from tests.conftest import FIXED_NOW, FakeSleeperAPI, load_sleeper

SCENARIO = "league_snake_3rr"
DRAFT_ID = "1180000000000000101"
DRAFT = f"/draft/{DRAFT_ID}"
PICKS = f"/draft/{DRAFT_ID}/picks"


Change = Callable[[FakeSleeperAPI], None]


class Driver:
    """Fake time plus a schedule of changes to what Sleeper returns."""

    def __init__(self, fake: FakeSleeperAPI) -> None:
        self.fake = fake
        self.now = 0.0
        self.sleeps: list[float] = []
        self._schedule: list[tuple[float, Change]] = []

    def at(self, seconds: float, *changes: Change) -> None:
        """Apply ``changes`` once fake time reaches ``seconds``."""
        self._schedule.extend((seconds, change) for change in changes)
        self._schedule.sort(key=lambda item: item[0])

    def monotonic(self) -> float:
        return self.now

    async def sleep(self, seconds: float) -> None:
        self.sleeps.append(seconds)
        self.now += seconds
        while self._schedule and self._schedule[0][0] <= self.now:
            self._schedule.pop(0)[1](self.fake)
        if self.now > 3600:  # pragma: no cover - guard against a hung test
            raise AssertionError("polling loop did not finish")

    def source(
        self, client: SleeperClient, draft_id: str = DRAFT_ID, **config: Any
    ) -> SleeperDraftSource:
        return SleeperDraftSource(
            client,
            draft_id,
            config=PollingConfig(picks_seconds=3, draft_seconds=30, idle_seconds=15, **config),
            clock=lambda: FIXED_NOW,
            monotonic=self.monotonic,
            sleep=self.sleep,
        )


async def collect(source: SleeperDraftSource) -> list[DraftEvent]:
    return [event async for event in source.events()]


def picks_made(events: list[DraftEvent]) -> list[int]:
    return [e.pick.pick_no for e in events if isinstance(e, PickMade)]


def set_status(status: str) -> Change:
    def apply(fake: FakeSleeperAPI) -> None:
        fake.responses[DRAFT] = fake.responses[DRAFT] | {"status": status}

    return apply


def set_picks(picks: list[dict[str, Any]]) -> Change:
    def apply(fake: FakeSleeperAPI) -> None:
        fake.responses[PICKS] = picks

    return apply


@pytest.fixture
def all_picks() -> list[dict[str, Any]]:
    picks: list[dict[str, Any]] = load_sleeper(SCENARIO, "picks")
    return picks


@pytest.fixture
def driver(fake_sleeper: FakeSleeperAPI) -> Driver:
    fake_sleeper.load_scenario(SCENARIO)
    return Driver(fake_sleeper)


async def test_catches_up_then_streams_new_picks(
    driver: Driver, sleeper_client: SleeperClient, all_picks: list[dict[str, Any]]
) -> None:
    driver.fake.responses[PICKS] = all_picks[:10]
    driver.at(3, set_picks(all_picks[:12]))
    driver.at(9, set_picks(all_picks[:13]))
    driver.at(20, set_picks(all_picks), set_status("complete"))
    events = await collect(driver.source(sleeper_client))

    assert isinstance(events[0], ContextLoaded)
    assert events[0].context.status is DraftStatus.DRAFTING
    assert picks_made(events) == list(range(1, 31))  # each pick exactly once, in order
    status_changes = [e for e in events if isinstance(e, StatusChanged)]
    assert [(e.previous, e.current) for e in status_changes] == [
        (DraftStatus.DRAFTING, DraftStatus.COMPLETE)
    ]
    assert set(driver.sleeps) == {3}  # drafting cadence


async def test_final_picks_are_flushed_after_complete(
    driver: Driver, sleeper_client: SleeperClient, all_picks: list[dict[str, Any]]
) -> None:
    driver.fake.responses[PICKS] = all_picks[:10]
    # Status and the last picks change between two polls; the 30 s re-check sees
    # "complete" first, and the stream must still deliver the picks before ending.
    driver.at(28, set_picks(all_picks), set_status("complete"))
    events = await collect(driver.source(sleeper_client))
    assert [e.kind for e in events[-21:]] == ["status_changed"] + ["pick_made"] * 20
    assert picks_made(events) == list(range(1, 31))


async def test_draft_is_rechecked_every_30_seconds_while_drafting(
    driver: Driver, sleeper_client: SleeperClient
) -> None:
    driver.at(31, set_status("complete"))
    events = await collect(driver.source(sleeper_client))
    assert sum(isinstance(e, ContextLoaded) for e in events) == 1  # unchanged: not re-sent
    draft_checks = driver.fake.calls.count(DRAFT)
    pick_polls = driver.fake.calls.count(PICKS)
    assert draft_checks == 3  # initial load, t=30 (still drafting), t=60 (complete)
    assert pick_polls == 21  # t = 0, 3, ..., 60


async def test_full_board_triggers_an_immediate_status_check(
    fake_sleeper: FakeSleeperAPI, sleeper_client: SleeperClient
) -> None:
    fake_sleeper.load_scenario("mock_linear")
    draft_path = "/draft/1180000000000000202"
    fake_sleeper.responses[draft_path] = fake_sleeper.responses[draft_path] | {"status": "drafting"}
    driver = Driver(fake_sleeper)
    driver.at(1, set_status_for(draft_path, "complete"))
    events = await collect(driver.source(sleeper_client, "1180000000000000202"))
    assert events[-1].kind == "status_changed"
    assert driver.now == 3  # didn't wait for the 30 s re-check


def set_status_for(path: str, status: str) -> Change:
    def apply(fake: FakeSleeperAPI) -> None:
        fake.responses[path] = fake.responses[path] | {"status": status}

    return apply


async def test_undo_invalidates_and_resends(
    driver: Driver, sleeper_client: SleeperClient, all_picks: list[dict[str, Any]]
) -> None:
    changed = copy.deepcopy(all_picks[:12])
    changed[10]["player_id"] = "9999"  # commissioner swapped pick 11
    changed[10]["metadata"]["last_name"] = "Swapped"
    driver.fake.responses[PICKS] = all_picks[:12]
    driver.at(3, set_picks(all_picks[:9]))  # picks 10-12 undone
    driver.at(6, set_picks(all_picks[:12]))  # and re-made
    driver.at(9, set_picks(changed))  # then pick 11 changed in place
    driver.at(12, set_status("complete"))
    events = await collect(driver.source(sleeper_client))

    invalidations = [e.from_pick_no for e in events if isinstance(e, PicksInvalidated)]
    assert invalidations == [10, 11]
    assert picks_made(events) == [*range(1, 13), 10, 11, 12, 11, 12]
    last_11 = [e.pick for e in events if isinstance(e, PickMade) and e.pick.pick_no == 11][-1]
    assert last_11.player.platform_id == "9999"


async def test_waits_quietly_before_the_draft_starts(
    driver: Driver, sleeper_client: SleeperClient, all_picks: list[dict[str, Any]]
) -> None:
    draft = driver.fake.responses[DRAFT]
    driver.fake.responses[DRAFT] = draft | {
        "status": "pre_draft",
        "draft_order": None,
        "slot_to_roster_id": None,
    }
    driver.fake.responses[PICKS] = []

    def order_set(fake: FakeSleeperAPI) -> None:
        fake.responses[DRAFT] = fake.responses[DRAFT] | {
            "draft_order": draft["draft_order"],
            "slot_to_roster_id": draft["slot_to_roster_id"],
        }

    driver.at(30, order_set)
    driver.at(45, set_status("drafting"))
    driver.at(48, set_picks(all_picks[:2]))
    driver.at(70, set_status("complete"))
    events = await collect(driver.source(sleeper_client))

    first, second = events[0], events[1]
    assert isinstance(first, ContextLoaded)
    assert isinstance(second, ContextLoaded)  # order was set
    assert not first.context.has_pick_order
    assert second.context.has_pick_order
    assert driver.sleeps[:3] == [15, 15, 15]  # idle cadence until drafting
    first_pick_poll = driver.fake.calls.index(PICKS)
    assert driver.fake.calls[:first_pick_poll].count(DRAFT) == 5  # t = 0, 15, 30, 45 + refresh
    assert picks_made(events) == [1, 2]


async def test_paused_draft_stops_pick_polling(
    driver: Driver, sleeper_client: SleeperClient
) -> None:
    driver.at(10, set_status("paused"))
    driver.at(50, set_status("drafting"))
    driver.at(70, set_status("complete"))
    events = await collect(driver.source(sleeper_client))
    changes = [(e.previous, e.current) for e in events if isinstance(e, StatusChanged)]
    assert changes == [
        (DraftStatus.DRAFTING, DraftStatus.PAUSED),
        (DraftStatus.PAUSED, DraftStatus.DRAFTING),
        (DraftStatus.DRAFTING, DraftStatus.COMPLETE),
    ]
    assert driver.sleeps.count(15) == 2  # paused at t=30, 45; drafting again at t=60
    calls = [c for c in driver.fake.calls if c in (DRAFT, PICKS)]
    # t=30 sees "paused": no pick polls at t=30 or t=45; t=60 sees "drafting" again.
    assert calls[calls.index(DRAFT, 1) :][:4] == [DRAFT, DRAFT, DRAFT, PICKS]


async def test_trade_during_draft_reloads_context(
    driver: Driver, sleeper_client: SleeperClient
) -> None:
    traded_path = f"/draft/{DRAFT_ID}/traded_picks"

    def trade(fake: FakeSleeperAPI) -> None:
        fake.responses[traded_path] = [
            *fake.responses[traded_path],
            {"season": "2027", "round": 6, "roster_id": 3, "previous_owner_id": 3, "owner_id": 8},
        ]

    driver.at(5, trade)
    driver.at(40, set_status("complete"))
    events = await collect(driver.source(sleeper_client))
    contexts = [e.context for e in events if isinstance(e, ContextLoaded)]
    assert len(contexts) == 2
    assert len(contexts[1].traded_picks) == len(contexts[0].traded_picks) + 1
    assert (
        contexts[1].owner_of_pick(
            contexts[1].pick_no_at(6, contexts[1].manager("3").draft_slot or 0)
        )
        == "8"
    )


async def test_outage_is_reported_and_recovered(
    driver: Driver, sleeper_client: SleeperClient
) -> None:
    # Each failed poll uses up the client's 3 attempts; two failed polls in a row.
    driver.at(3, lambda f: f.failures.extend([503] * 6))
    driver.at(40, set_status("complete"))
    events = await collect(driver.source(sleeper_client))
    kinds = [e.kind for e in events]
    assert kinds.count("source_degraded") == 1
    assert kinds.count("source_recovered") == 1
    assert kinds.index("source_degraded") < kinds.index("source_recovered")
    degraded = next(e for e in events if isinstance(e, SourceDegraded))
    assert degraded.consecutive_failures == 2
    assert driver.sleeps[1:3] == [3, 6]  # backoff doubles
    assert picks_made(events) == list(range(1, 31))


async def test_single_blip_is_not_reported(driver: Driver, sleeper_client: SleeperClient) -> None:
    driver.at(3, lambda f: f.failures.extend([503] * 3))
    driver.at(31, set_status("complete"))
    events = await collect(driver.source(sleeper_client))
    assert not any(isinstance(e, SourceDegraded | SourceRecovered) for e in events)


async def test_completed_draft_replays_and_stops(
    fake_sleeper: FakeSleeperAPI, sleeper_client: SleeperClient
) -> None:
    fake_sleeper.load_scenario("mock_linear")
    driver = Driver(fake_sleeper)
    events = await collect(driver.source(sleeper_client, "1180000000000000202"))
    assert picks_made(events) == list(range(1, 25))
    assert driver.sleeps == []
    assert not any(c.startswith("/league") for c in fake_sleeper.calls)  # mock: no league
    assert "/draft/1180000000000000202/traded_picks" not in fake_sleeper.calls


async def test_unknown_draft_raises(
    fake_sleeper: FakeSleeperAPI, sleeper_client: SleeperClient
) -> None:
    with pytest.raises(NotFoundError):
        await collect(Driver(fake_sleeper).source(sleeper_client, "nope"))


async def test_league_data_is_loaded_once(driver: Driver, sleeper_client: SleeperClient) -> None:
    driver.at(100, set_status("complete"))
    await collect(driver.source(sleeper_client))
    assert driver.fake.calls.count("/league/1180000000000000001/users") == 1


async def test_for_league_picks_newest_draft(
    fake_sleeper: FakeSleeperAPI, sleeper_client: SleeperClient
) -> None:
    fake_sleeper.load_scenario(SCENARIO)
    source = await SleeperDraftSource.for_league(sleeper_client, "1180000000000000001")
    assert source.draft_id == DRAFT_ID
    context = await source.load_context()
    assert context.league_name == "Synthetic Keeper League"
    assert len(await source.fetch_picks(context)) == 30


async def test_for_league_without_drafts(
    fake_sleeper: FakeSleeperAPI, sleeper_client: SleeperClient
) -> None:
    fake_sleeper.responses["/league/empty/drafts"] = []
    with pytest.raises(NotFoundError, match="no drafts"):
        await SleeperDraftSource.for_league(sleeper_client, "empty")


def test_implements_draft_source_protocol(sleeper_client: SleeperClient) -> None:
    source: DraftSource = SleeperDraftSource(sleeper_client, DRAFT_ID)  # checked by mypy
    assert source is not None


# ------------------------------------------------------------- termination


async def test_gives_up_after_repeated_failures(
    driver: Driver, sleeper_client: SleeperClient
) -> None:
    driver.at(3, lambda f: f.failures.extend([503] * 10_000))  # Sleeper never comes back
    events: list[DraftEvent] = []

    async def consume() -> None:
        source = driver.source(sleeper_client, give_up_after_failures=8, max_backoff_seconds=20)
        async for event in source.events():
            events.append(event)

    with pytest.raises(PlatformUnavailableError, match=r"gave up .* after 8 failed polls"):
        await consume()
    assert sum(isinstance(e, SourceDegraded) for e in events) == 1
    backoffs = driver.sleeps[1:]
    assert backoffs == [3, 6, 12, 20, 20, 20, 20]  # doubles, then capped
    assert max(driver.sleeps) <= 20


async def test_stops_after_max_watch_time(driver: Driver, sleeper_client: SleeperClient) -> None:
    driver.fake.responses[DRAFT] = driver.fake.responses[DRAFT] | {"status": "pre_draft"}
    with pytest.raises(WatchTimeoutError, match="after 300s"):
        await collect(driver.source(sleeper_client, max_watch_seconds=300))
    assert driver.now == 300  # stopped on the first check past the deadline


async def test_consumer_can_stop_early(driver: Driver, sleeper_client: SleeperClient) -> None:
    events = driver.source(sleeper_client).events()
    async for event in events:
        if isinstance(event, PickMade):
            break
    await events.aclose()  # type: ignore[attr-defined]
    calls = len(driver.fake.calls)
    assert driver.sleeps == []  # never started waiting for the next poll
    assert len(driver.fake.calls) == calls


async def test_cancellation_stops_a_real_polling_loop(
    fake_sleeper: FakeSleeperAPI, sleeper_client: SleeperClient
) -> None:
    fake_sleeper.load_scenario(SCENARIO)  # drafting forever
    source = SleeperDraftSource(
        sleeper_client,
        DRAFT_ID,
        config=PollingConfig(picks_seconds=0.01, draft_seconds=0.05, idle_seconds=0.01),
    )
    seen: list[DraftEvent] = []

    async def consume() -> None:
        async for event in source.events():
            seen.append(event)

    task = asyncio.create_task(consume())
    await asyncio.sleep(0.2)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await asyncio.wait_for(task, timeout=2)
    assert task.cancelled()
    calls_after_cancel = len(fake_sleeper.calls)
    await asyncio.sleep(0.05)
    assert len(fake_sleeper.calls) == calls_after_cancel  # nothing still polling
    assert picks_made(seen) == list(range(1, 31))


async def test_real_time_draft_runs_to_completion(
    fake_sleeper: FakeSleeperAPI, sleeper_client: SleeperClient, all_picks: list[dict[str, Any]]
) -> None:
    """End to end with real asyncio.sleep: the draft finishes and the stream ends."""
    fake_sleeper.load_scenario(SCENARIO)
    fake_sleeper.responses[PICKS] = all_picks[:5]
    source = SleeperDraftSource(
        sleeper_client,
        DRAFT_ID,
        config=PollingConfig(picks_seconds=0.01, draft_seconds=0.03, idle_seconds=0.01),
    )

    async def advance() -> None:
        for n in range(6, 31):
            await asyncio.sleep(0.005)
            fake_sleeper.responses[PICKS] = all_picks[:n]
        fake_sleeper.responses[DRAFT] = fake_sleeper.responses[DRAFT] | {"status": "complete"}

    async with asyncio.timeout(5):
        drafter = asyncio.create_task(advance())
        events = await collect(source)
        await drafter
    assert picks_made(events) == list(range(1, 31))
    assert isinstance(events[-1], PickMade | StatusChanged)


@pytest.mark.parametrize(
    "overrides",
    [
        {"picks_seconds": 0},
        {"idle_seconds": -1},
        {"max_backoff_seconds": 0},
        {"max_watch_seconds": 0},
        {"degrade_after_failures": 0},
        {"degrade_after_failures": 5, "give_up_after_failures": 4},
    ],
)
def test_polling_config_rejects_values_that_could_spin_or_never_stop(
    overrides: dict[str, float],
) -> None:
    with pytest.raises(ValueError, match=r"must be|need"):
        PollingConfig(**overrides)  # type: ignore[arg-type]
