"""The live Sleeper event stream, driven against a fake Sleeper API.

A fake clock and ``sleep`` make the polling loop deterministic: each ``sleep`` advances
fake time, and the test schedules changes to what Sleeper returns at given times, just
like a draft progressing between polls. Default cadence: picks every 3 s while drafting,
draft re-checked every 30 s while drafting and every 15 s otherwise.
"""

from __future__ import annotations

import asyncio
import copy
import itertools
from collections.abc import Callable
from contextlib import suppress
from datetime import datetime, timedelta
from typing import Any

import pytest

from ontheclock.adapters.base import DraftSource
from ontheclock.adapters.errors import (
    NotFoundError,
    PlatformUnavailableError,
    UnexpectedPayloadError,
    WatchTimeoutError,
)
from ontheclock.adapters.sleeper import PollingConfig, SleeperClient, SleeperDraftSource
from ontheclock.adapters.sleeper.client import FRESH_PARAM
from ontheclock.domain import DraftStatus
from ontheclock.domain.enums import RosterSlot
from ontheclock.domain.events import (
    ContextLoaded,
    DraftEvent,
    PickMade,
    PicksInvalidated,
    SourceDegraded,
    SourceRecovered,
    StatusChanged,
)
from ontheclock.domain.models import DraftContext
from ontheclock.engine import DraftEngine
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
        self.limit = 3600.0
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
        if self.now > self.limit:  # pragma: no cover - guard against a hung test
            raise AssertionError("polling loop did not finish")

    def source(
        self, client: SleeperClient, draft_id: str = DRAFT_ID, **config: Any
    ) -> SleeperDraftSource:
        return SleeperDraftSource(
            client,
            draft_id,
            config=PollingConfig(
                **{
                    "picks_seconds": 3,
                    "draft_seconds": 30,
                    "idle_seconds": 15,
                    "pre_draft_seconds": 15,  # (the default, 60, has its own test)
                    **config,
                }
            ),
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


def redraft(fake: FakeSleeperAPI) -> None:
    """The recorded league keeps players; now it doesn't."""
    league = fake.responses[LEAGUE]
    fake.responses[LEAGUE] = league | {"settings": league["settings"] | {"type": 0}}
    fake.responses[ROSTERS] = [r | {"keepers": None} for r in fake.responses[ROSTERS]]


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


async def test_every_read_of_a_live_draft_skips_sleepers_cache(
    driver: Driver, sleeper_client: SleeperClient, all_picks: list[dict[str, Any]]
) -> None:
    """Sleeper's draft endpoints are cached for 15-30 s (and served stale while the
    cache refreshes); in a real mock that put the board 12 s behind a run of CPU
    picks. Every read the live source makes asks for a fresh answer."""
    driver.fake.responses[PICKS] = all_picks[:10]
    driver.at(3, set_picks(all_picks[:12]))
    driver.at(40, set_picks(all_picks), set_status("complete"))
    await collect(driver.source(sleeper_client))
    calls = driver.fake.router.calls
    assert {call.request.url.path.removeprefix("/v1") for call in calls} == {
        DRAFT,
        PICKS,
        f"{DRAFT}/traded_picks",
        "/league/1180000000000000001",
        "/league/1180000000000000001/users",
        "/league/1180000000000000001/rosters",
    }
    draft_reads = [c for c in calls if c.request.url.path.startswith(f"/v1{DRAFT}")]
    assert len(draft_reads) > 5
    tokens = [c.request.url.params.get(FRESH_PARAM) for c in draft_reads]
    assert None not in tokens
    assert len(set(tokens)) == len(tokens)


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
    # Initial load, once after the first picks read (the latest pick's time), t=30
    # (still drafting), t=60 (complete).
    assert draft_checks == 4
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


async def test_a_draft_that_has_not_started_is_read_once_a_minute_and_then_at_the_pace(
    driver: Driver, sleeper_client: SleeperClient, all_picks: list[dict[str, Any]]
) -> None:
    driver.fake.responses[DRAFT] = driver.fake.responses[DRAFT] | {
        "status": "pre_draft",
        "draft_order": None,
        "slot_to_roster_id": None,
    }
    driver.fake.responses[PICKS] = []
    driver.at(130, set_status("drafting"))
    driver.at(140, set_picks(all_picks[:2]))
    driver.at(150, set_status("complete"))
    events = await collect(driver.source(sleeper_client, pre_draft_seconds=60))
    assert driver.sleeps[:2] == [60, 60]  # not every 15 s before the start
    assert max(driver.sleeps[:3]) <= 60
    assert picks_made(events)[:2] == [1, 2]  # and it is picked up once it starts


async def test_a_source_told_to_slow_down_reads_the_picks_that_much_less_often(
    driver: Driver, sleeper_client: SleeperClient, all_picks: list[dict[str, Any]]
) -> None:
    driver.fake.responses[PICKS] = all_picks[:2]
    driver.at(40, set_picks(all_picks[:3]))
    driver.at(50, set_status("complete"))
    source = driver.source(sleeper_client)
    source.slow_by(4.0)
    await collect(source)
    assert driver.sleeps[0] == 12  # 3 s, four times less often
    assert min(driver.sleeps[:3]) >= 12


async def test_a_source_is_never_told_to_read_faster_than_usual(
    driver: Driver, sleeper_client: SleeperClient
) -> None:
    source = driver.source(sleeper_client)
    source.slow_by(0.25)
    assert source._slowdown == 1.0


async def test_thirty_drafts_slowed_to_the_share_stay_inside_the_live_calls_a_minute(
    driver: Driver, sleeper_client: SleeperClient
) -> None:
    """Worst case: every pick read, every hint allowed and the draft read as often as
    allowed, for 30 drafts the server reads while its share is 7 and 420 calls a minute."""
    config = PollingConfig()  # the defaults: picks 2 s, draft 30 s, 20 hinted reads a minute
    factor = 30 / 7
    calls = 0.0
    for draft in range(30):
        source = driver.source(
            sleeper_client,
            draft_id=f"d{draft}",
            picks_seconds=config.picks_seconds,
            draft_seconds=config.draft_seconds,
            nudged_polls_per_minute=config.nudged_polls_per_minute,
        )
        source.slow_by(factor)
        hints = 0
        source._tokens = 0.0
        for _ in range(600):  # ten minutes, a hint every second
            driver.now += 1
            hints += source._take_token()
        calls += 60 / (config.picks_seconds * factor) + hints / 10 + 60 / source._draft_interval()
    assert source._draft_interval() == pytest.approx(config.draft_seconds * factor)
    assert calls < 420


async def test_waits_quietly_before_the_draft_starts(
    driver: Driver, sleeper_client: SleeperClient, all_picks: list[dict[str, Any]]
) -> None:
    redraft(driver.fake)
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


async def test_a_paused_draft_reads_the_picks_at_the_idle_pace(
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
    # t=30 sees "paused": the draft and the picks then, and again at t=45.
    # t=30 sees "paused" (draft, picks), t=45 the same, t=60 the draft says drafting.
    pattern = [DRAFT, PICKS, DRAFT, PICKS, DRAFT, PICKS]
    assert any(calls[i : i + 6] == pattern for i in range(3, len(calls)))


async def test_a_draft_opened_while_paused_has_every_pick_before_it_is_synced(
    driver: Driver, sleeper_client: SleeperClient, all_picks: list[dict[str, Any]]
) -> None:
    driver.fake.responses[PICKS] = all_picks[:10]
    set_status("paused")(driver.fake)
    driver.at(20, set_status("complete"))
    source = driver.source(sleeper_client)
    made: list[int] = []
    async for event in source.events():
        if isinstance(event, PickMade):
            assert not source.synced
            made.append(event.pick.pick_no)
    assert made[:10] == list(range(1, 11))


async def test_picks_undone_while_paused_leave_the_board(
    driver: Driver, sleeper_client: SleeperClient, all_picks: list[dict[str, Any]]
) -> None:
    driver.fake.responses[PICKS] = all_picks[:10]
    driver.at(10, set_status("paused"))
    driver.at(40, set_picks(all_picks[:7]))
    driver.at(90, set_status("complete"))
    removed: list[tuple[float, int]] = []
    async for event in driver.source(sleeper_client).events():
        if isinstance(event, PicksInvalidated):
            removed.append((driver.now, event.from_pick_no))
    assert removed[0][1] == 8
    assert removed[0][0] <= 40 + 15


async def test_an_auction_opened_while_paused_has_every_sale(
    fake_sleeper: FakeSleeperAPI, sleeper_client: SleeperClient
) -> None:
    fake_sleeper.load_scenario("league_auction")
    draft_id = load_sleeper("league_auction", "draft")["draft_id"]
    path = f"/draft/{draft_id}"
    fake_sleeper.responses[path] = fake_sleeper.responses[path] | {"status": "paused"}
    sales = load_sleeper("league_auction", "picks")
    driver = Driver(fake_sleeper)
    driver.at(
        20, lambda f: f.responses.__setitem__(path, f.responses[path] | {"status": "complete"})
    )
    events: list[DraftEvent] = []
    async for event in driver.source(sleeper_client, draft_id).events():
        if driver.now == 0:
            events.append(event)
    context = events[0]
    assert isinstance(context, ContextLoaded)
    engine = DraftEngine(context.context)
    engine.apply_all(events[1:])
    assert engine.snapshot().picks_made == len(sales)
    spent = sum(int(p["metadata"]["amount"]) for p in sales)
    budget = context.context.settings.auction_budget
    assert budget is not None
    left = sum(team.budget_left or 0 for team in engine.snapshot().teams)
    assert left == budget * context.context.settings.teams - spent


async def test_a_keeper_is_not_given_the_time_of_the_latest_pick(
    driver: Driver, sleeper_client: SleeperClient, all_picks: list[dict[str, Any]]
) -> None:
    keeper = all_picks[29] | {"is_keeper": True}
    driver.fake.responses[PICKS] = [*all_picks[:10], keeper]
    set_last_picked(epoch_ms(-60))(driver.fake)
    driver.at(5, set_status("complete"))
    times = picked_at(await collect(driver.source(sleeper_client)))
    assert times[10] == FIXED_NOW - timedelta(seconds=60)
    assert times[30] is None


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


# ------------------------------------------------------------- caught up or not


async def test_synced_only_after_the_consumer_has_the_whole_board(
    driver: Driver, sleeper_client: SleeperClient, all_picks: list[dict[str, Any]]
) -> None:
    """A consumer that joins mid-draft gets the picks so far one event at a time. Its
    board is not the draft's board until it has handled the last of them."""
    driver.fake.responses[PICKS] = all_picks[:10]
    driver.at(3, set_picks(all_picks[:12]))
    driver.at(6, set_picks(all_picks), set_status("complete"))
    source = driver.source(sleeper_client)
    assert not source.synced
    seen_when_synced: list[int] = []
    handled = 0
    async for event in source.events():
        if source.synced and not seen_when_synced:
            seen_when_synced.append(handled)
        handled += isinstance(event, PickMade)
    # The first ten picks were all handled before the source called itself synced.
    assert seen_when_synced == [10]
    assert source.synced  # and a finished draft stays synced
    await asyncio.wait_for(source.wait_synced(), timeout=1)


async def test_a_draft_with_no_picks_yet_is_synced_after_the_first_look(
    driver: Driver, sleeper_client: SleeperClient
) -> None:
    driver.fake.responses[DRAFT] = driver.fake.responses[DRAFT] | {"status": "pre_draft"}
    driver.fake.responses[PICKS] = []
    source_events: list[DraftEvent] = []

    async def consume(source: SleeperDraftSource) -> None:
        async for event in source.events():
            source_events.append(event)

    source = driver.source(sleeper_client, max_watch_seconds=60)
    waiter = asyncio.create_task(source.wait_synced())
    with pytest.raises(WatchTimeoutError):
        await consume(source)
    await asyncio.wait_for(waiter, timeout=1)
    assert source.synced
    assert [type(e) for e in source_events] == [ContextLoaded]


async def test_not_synced_while_the_first_poll_keeps_failing(
    driver: Driver, sleeper_client: SleeperClient
) -> None:
    """The context loads, then picks can't be read: the board is empty, not known."""
    driver.fake.broken[PICKS] = 503
    source = driver.source(sleeper_client, give_up_after_failures=3)
    with pytest.raises(PlatformUnavailableError, match="gave up"):
        await collect(source)
    assert not source.synced
    with pytest.raises(TimeoutError):
        await asyncio.wait_for(source.wait_synced(), timeout=0.01)


async def test_a_new_stream_starts_unsynced_again(
    driver: Driver, sleeper_client: SleeperClient, all_picks: list[dict[str, Any]]
) -> None:
    driver.fake.responses[PICKS] = all_picks
    driver.fake.responses[DRAFT] = driver.fake.responses[DRAFT] | {"status": "complete"}
    source = driver.source(sleeper_client)
    await collect(source)
    assert source.synced
    again = source.events()
    assert isinstance(await anext(again), ContextLoaded)
    assert not source.synced  # the consumer of this stream has only the context so far
    await again.aclose()


def test_what_following_one_draft_costs() -> None:
    # Defaults: picks every 2 s (30 a minute), draft and traded picks every 30 s (4),
    # and up to 20 picks reads a minute on hints from the draft page.
    assert PollingConfig().calls_per_minute == pytest.approx(54)
    no_hints = PollingConfig(picks_seconds=1, draft_seconds=60, nudged_polls_per_minute=0)
    assert no_hints.calls_per_minute == pytest.approx(62)
    # A slow picks cadence: waiting is then the dearer state (a paused draft reads the
    # draft, its traded picks and its picks), and a hint there reads the first two.
    slow = PollingConfig(picks_seconds=60, draft_seconds=600, idle_seconds=10)
    assert slow.calls_per_minute == pytest.approx(18 + 40)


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
    with pytest.raises(WatchTimeoutError, match="for a long time"):
        await collect(driver.source(sleeper_client, max_watch_seconds=300))
    assert driver.now == 300  # stopped on the first check past the deadline


async def test_every_pick_starts_the_watch_again(
    driver: Driver, sleeper_client: SleeperClient, all_picks: list[dict[str, Any]]
) -> None:
    """A slow draft goes on for weeks: the time runs from its last pick."""
    driver.fake.responses[PICKS] = all_picks[:10]
    for at, count in ((250, 11), (500, 12), (750, 13)):
        driver.at(at, set_picks(all_picks[:count]))
    with pytest.raises(WatchTimeoutError):
        await collect(driver.source(sleeper_client, max_watch_seconds=300))
    assert 1050 <= driver.now < 1100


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


# ------------------------------------------------------------- data that doesn't fit


def set_rounds(rounds: int) -> Change:
    def apply(fake: FakeSleeperAPI) -> None:
        draft = copy.deepcopy(fake.responses[DRAFT])
        draft["settings"]["rounds"] = rounds
        fake.responses[DRAFT] = draft

    return apply


async def test_picks_past_the_board_wait_for_the_draft_to_be_reread(
    driver: Driver,
    sleeper_client: SleeperClient,
    all_picks: list[dict[str, Any]],
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Our copy of the draft says 2 rounds (24 picks) but the commissioner has just
    added rounds and Sleeper already shows picks 25 to 30. The stream must not die: it
    sends what fits, re-reads the draft at once, then sends the rest."""
    set_rounds(2)(driver.fake)
    driver.fake.responses[PICKS] = all_picks[:20]
    driver.at(3, set_picks(all_picks), set_rounds(16))  # 6 s: first poll that sees them
    driver.at(15, set_status("complete"))
    events: list[DraftEvent] = []
    seen_at: list[float] = []
    with caplog.at_level("WARNING"):
        async for event in driver.source(sleeper_client).events():
            events.append(event)
            seen_at.append(driver.now)

    assert picks_made(events) == list(range(1, 31))  # every pick once, none lost
    contexts = [e.context.settings.rounds for e in events if isinstance(e, ContextLoaded)]
    assert contexts == [2, 16]
    reread = next(i for i, e in enumerate(events) if isinstance(e, ContextLoaded) and i > 0)
    last_before = max(e.pick.pick_no for e in events[:reread] if isinstance(e, PickMade))
    assert last_before == 24  # picks 25+ were held back until the board had room
    # The draft was re-read on the very next poll (6 s), not at the regular 30 s check.
    assert seen_at[reread] == 6
    # Start, the latest pick's time, the forced re-read, "complete".
    assert driver.fake.calls.count(DRAFT) == 4
    warnings = [r.message for r in caplog.records if "does not fit draft" in r.message]
    assert len(warnings) == 1  # one line for the six held-back picks
    assert "pick 25" in warnings[0]
    assert "5 more" in warnings[0]


async def test_a_pick_that_never_fits_is_reported_missing_without_ending_the_stream(
    driver: Driver,
    sleeper_client: SleeperClient,
    all_picks: list[dict[str, Any]],
    caplog: pytest.LogCaptureFixture,
) -> None:
    bad = copy.deepcopy(all_picks[0]) | {"pick_no": 999, "player_id": "7777", "round": 84}
    driver.fake.responses[PICKS] = [*all_picks[:5], bad]
    driver.at(9, set_picks([*all_picks[:8], bad]))
    driver.at(40, set_status("complete"))
    with caplog.at_level("WARNING"):
        events = await collect(driver.source(sleeper_client))

    assert picks_made(events) == list(range(1, 9))  # the picks after it keep flowing
    assert not [e for e in events if isinstance(e, PicksInvalidated | SourceRecovered)]
    # Once re-reading the draft hasn't helped, the consumer is told its board is missing
    # a pick: once, not on every poll.
    degraded = [e for e in events if isinstance(e, SourceDegraded)]
    assert len(degraded) == 1
    assert "pick 999 does not fit draft" in degraded[0].message
    assert "missing this pick" in degraded[0].message
    assert events.index(degraded[0]) < next(
        i for i, e in enumerate(events) if isinstance(e, PickMade) and e.pick.pick_no == 6
    )
    warnings = [r.message for r in caplog.records if "does not fit draft" in r.message]
    assert len(warnings) == 2  # when first seen, and when the re-read didn't help
    assert all("pick 999" in w for w in warnings)
    # One extra read of the draft right away; after that only the regular 30 s checks.
    assert driver.fake.calls.count(DRAFT) == 4  # start, forced, 30 s, 60 s (complete at 40)


async def test_a_missing_pick_that_goes_away_or_fits_later_is_a_recovery(
    driver: Driver, sleeper_client: SleeperClient, all_picks: list[dict[str, Any]]
) -> None:
    bad = copy.deepcopy(all_picks[0]) | {"pick_no": 999, "player_id": "7777", "round": 84}
    driver.fake.responses[PICKS] = [*all_picks[:5], bad]
    driver.at(12, set_picks(all_picks[:7]))  # Sleeper drops the stray pick
    driver.at(20, set_status("complete"))
    events = await collect(driver.source(sleeper_client))
    kinds = [type(e).__name__ for e in events if isinstance(e, SourceDegraded | SourceRecovered)]
    assert kinds == ["SourceDegraded", "SourceRecovered"]
    assert picks_made(events) == list(range(1, 8))
    assert not [e for e in events if isinstance(e, PicksInvalidated)]  # it was never sent


async def test_an_outage_ending_does_not_hide_a_pick_that_is_still_missing(
    driver: Driver, sleeper_client: SleeperClient, all_picks: list[dict[str, Any]]
) -> None:
    """Two reasons to distrust the board at once: "recovered" is only said when both are
    gone."""
    bad = copy.deepcopy(all_picks[0]) | {"pick_no": 999, "player_id": "7777", "round": 84}
    driver.fake.responses[PICKS] = [*all_picks[:5], bad]

    def outage(fake: FakeSleeperAPI) -> None:
        fake.failures.extend([503] * 6)  # two polls fail (3 attempts each)

    driver.at(9, outage)
    driver.at(40, set_picks(all_picks[:6]))  # the stray pick is gone
    driver.at(50, set_status("complete"))
    events = await collect(driver.source(sleeper_client))
    marks = [e for e in events if isinstance(e, SourceDegraded | SourceRecovered)]
    assert [type(e).__name__ for e in marks] == [
        "SourceDegraded",  # the pick that doesn't fit
        "SourceDegraded",  # Sleeper unreachable
        "SourceRecovered",  # only once the stray pick is gone too
    ]
    assert "pick 999" in marks[0].message  # type: ignore[union-attr]
    recovered_at = events.index(marks[2])
    assert picks_made(events[recovered_at:]) == [6]


async def test_one_shot_reads_report_data_that_does_not_fit(
    fake_sleeper: FakeSleeperAPI, sleeper_client: SleeperClient
) -> None:
    fake_sleeper.load_scenario("mock_linear")
    draft_id = load_sleeper("mock_linear", "draft")["draft_id"]
    source = SleeperDraftSource(sleeper_client, draft_id)
    context = await source.load_context()
    picks = copy.deepcopy(load_sleeper("mock_linear", "picks"))
    picks[3]["draft_slot"] = 99  # a team that isn't in the draft
    fake_sleeper.responses[f"/draft/{draft_id}/picks"] = picks
    # The pick number says whose turn it was, so the board's owner of pick 4 gets it.
    mapped = await source.fetch_picks(context)
    assert mapped[3].manager.platform_id == context.owner_of_pick(4)
    picks[3] = picks[3] | {"draft_slot": 4, "pick_no": 400}
    with pytest.raises(UnexpectedPayloadError, match="pick 400 does not fit draft"):
        await source.fetch_picks(context)
    # Settings no league could have are refused too (they bound every loop we run).
    huge = copy.deepcopy(fake_sleeper.responses[f"/draft/{draft_id}"])
    huge["settings"]["rounds"] = 5000
    fake_sleeper.responses[f"/draft/{draft_id}"] = huge
    with pytest.raises(UnexpectedPayloadError, match="settings we can't use"):
        await source.load_context()


async def test_an_unreadable_answer_mid_draft_is_retried(
    driver: Driver, sleeper_client: SleeperClient, all_picks: list[dict[str, Any]]
) -> None:
    driver.fake.responses[PICKS] = all_picks[:10]
    driver.at(3, set_picks({"error": "not a list"}))  # type: ignore[arg-type]
    driver.at(6, set_picks(all_picks[:12]))
    driver.at(20, set_status("complete"))
    events = await collect(driver.source(sleeper_client))
    assert picks_made(events) == list(range(1, 13))
    assert not [e for e in events if isinstance(e, SourceDegraded | PicksInvalidated)]


async def test_unreadable_answers_that_never_stop_give_up(
    driver: Driver, sleeper_client: SleeperClient, all_picks: list[dict[str, Any]]
) -> None:
    driver.fake.responses[PICKS] = all_picks[:10]
    driver.at(3, set_picks({"error": "not a list"}))  # type: ignore[arg-type]
    events: list[DraftEvent] = []

    async def watch() -> None:
        async for event in driver.source(sleeper_client, give_up_after_failures=4).events():
            events.append(event)

    with pytest.raises(PlatformUnavailableError, match="gave up on draft"):
        await watch()
    assert picks_made(events) == list(range(1, 11))
    assert sum(isinstance(e, SourceDegraded) for e in events) == 1


# ------------------------------------------------------------------- empty glitches


async def test_one_empty_answer_does_not_wipe_the_board(
    driver: Driver, sleeper_client: SleeperClient, all_picks: list[dict[str, Any]]
) -> None:
    driver.fake.responses[PICKS] = all_picks[:12]
    driver.at(3, set_picks([]))  # a glitch
    driver.at(6, set_picks(all_picks[:13]))
    driver.at(20, set_status("complete"))
    events = await collect(driver.source(sleeper_client))
    assert not [e for e in events if isinstance(e, PicksInvalidated)]
    assert picks_made(events) == list(range(1, 14))


async def test_a_board_that_stays_empty_is_a_real_reset(
    driver: Driver, sleeper_client: SleeperClient, all_picks: list[dict[str, Any]]
) -> None:
    driver.fake.responses[PICKS] = all_picks[:12]
    driver.at(3, set_picks([]))  # the commissioner reset the draft
    driver.at(12, set_picks(all_picks[:2]))
    driver.at(20, set_status("complete"))
    events = await collect(driver.source(sleeper_client))
    assert [e.from_pick_no for e in events if isinstance(e, PicksInvalidated)] == [1]
    assert picks_made(events) == [*range(1, 13), 1, 2]
    reset = next(i for i, e in enumerate(events) if isinstance(e, PicksInvalidated))
    assert picks_made(events[:reset]) == list(range(1, 13))


async def test_a_single_pick_undone_is_believed_at_once(
    driver: Driver, sleeper_client: SleeperClient, all_picks: list[dict[str, Any]]
) -> None:
    """An empty answer when only one pick was on the board is an ordinary undo."""
    driver.fake.responses[PICKS] = all_picks[:1]
    driver.at(3, set_picks([]))
    driver.at(9, set_status("complete"))
    events = await collect(driver.source(sleeper_client))
    assert [e.from_pick_no for e in events if isinstance(e, PicksInvalidated)] == [1]


# ----------------------------------------------------------------- a league's draft


@pytest.mark.parametrize(
    ("drafts", "chosen"),
    [
        ([("1", "complete", "2026", 10), ("2", "drafting", "2027", 5)], "2"),
        ([("2", "drafting", "2027", 5), ("1", "complete", "2026", 10)], "2"),
        ([("1", "complete", "2027", 10), ("2", "pre_draft", "2027", None)], "2"),
        ([("1", "paused", "2027", 1), ("2", "pre_draft", "2027", 2)], "1"),
        ([("1", "complete", "2026", 99), ("2", "complete", "2027", 1)], "2"),
        ([("1", "complete", "2027", 5), ("2", "complete", "2027", 9)], "2"),
        ([("1", "something_new", "2027", 5), ("2", "complete", "2026", 9)], "2"),
    ],
)
async def test_for_league_chooses_the_current_draft_whatever_the_order(
    fake_sleeper: FakeSleeperAPI,
    sleeper_client: SleeperClient,
    drafts: list[tuple[str, str, str, int | None]],
    chosen: str,
) -> None:
    template = load_sleeper(SCENARIO, "draft")
    fake_sleeper.responses["/league/77/drafts"] = [
        template | {"draft_id": draft_id, "status": status, "season": season, "start_time": start}
        for draft_id, status, season, start in drafts
    ]
    source = await SleeperDraftSource.for_league(sleeper_client, "77")
    assert source.draft_id == chosen


async def test_events_from_a_poll_that_then_fails_are_not_lost(
    driver: Driver, sleeper_client: SleeperClient, all_picks: list[dict[str, Any]]
) -> None:
    """The 30 s check sees "complete", then the picks answer in the same poll is
    unreadable: the status change is still delivered (once), and the stream finishes on
    the retry."""
    driver.fake.responses[PICKS] = all_picks[:10]
    driver.at(30, set_status("complete"), set_picks({"error": "not a list"}))  # type: ignore[arg-type]
    driver.at(31, set_picks(all_picks[:11]))
    events = await collect(driver.source(sleeper_client))
    changes = [e for e in events if isinstance(e, StatusChanged)]
    assert [(e.previous, e.current) for e in changes] == [
        (DraftStatus.DRAFTING, DraftStatus.COMPLETE)
    ]
    assert picks_made(events) == list(range(1, 12))
    assert events.index(changes[0]) < len(events) - 1  # sent before the last pick arrived
    assert not [e for e in events if isinstance(e, SourceDegraded)]


# ------------------------------------------------ when the latest pick was made


def epoch_ms(seconds_after_fixed_now: float) -> int:
    return int((FIXED_NOW.timestamp() + seconds_after_fixed_now) * 1000)


def set_last_picked(value: int | None) -> Change:
    def apply(fake: FakeSleeperAPI) -> None:
        fake.responses[DRAFT] = fake.responses[DRAFT] | {"last_picked": value}

    return apply


def walking_source(driver: Driver, client: SleeperClient) -> SleeperDraftSource:
    """A source whose wall clock moves with the driver's fake time."""
    return SleeperDraftSource(
        client,
        DRAFT_ID,
        config=PollingConfig(picks_seconds=3, draft_seconds=30, idle_seconds=15),
        clock=lambda: FIXED_NOW + timedelta(seconds=driver.now),
        monotonic=driver.monotonic,
        sleep=driver.sleep,
    )


def picked_at(events: list[DraftEvent]) -> dict[int, datetime | None]:
    return {e.pick.pick_no: e.pick.picked_at for e in events if isinstance(e, PickMade)}


async def test_joining_mid_draft_the_latest_pick_carries_sleepers_time_for_it(
    driver: Driver, sleeper_client: SleeperClient, all_picks: list[dict[str, Any]]
) -> None:
    # Pick 10 was made 40 s before the server first looked.
    driver.fake.responses[PICKS] = all_picks[:10]
    set_last_picked(epoch_ms(-40))(driver.fake)
    # Picks seen live only say when they were seen, whatever the draft says: a poll
    # sees them within one interval of being made.
    driver.at(4, set_picks(all_picks[:11]), set_last_picked(epoch_ms(4)))
    driver.at(28, set_picks(all_picks[:12]), set_last_picked(epoch_ms(28)))
    driver.at(70, set_picks(all_picks), set_status("complete"))
    events = await collect(walking_source(driver, sleeper_client))

    times = picked_at(events)
    assert times[10] == FIXED_NOW - timedelta(seconds=40)
    assert all(times[n] is None for n in range(1, 10))
    assert all(times[n] is None for n in range(11, 31))
    seen = {e.pick.pick_no: e.pick.observed_at for e in events if isinstance(e, PickMade)}
    assert seen[10] == FIXED_NOW
    assert seen[12] == FIXED_NOW + timedelta(seconds=30)
    # The time comes from a read of the draft made after the picks were read.
    calls = [c for c in driver.fake.calls if c in (DRAFT, PICKS)]
    assert calls[:3] == [DRAFT, PICKS, DRAFT]


async def test_a_pick_made_between_the_picks_read_and_the_draft_read_is_not_timed(
    driver: Driver, sleeper_client: SleeperClient, all_picks: list[dict[str, Any]]
) -> None:
    """Picks 1 to 5 are read; pick 6 is made before the draft is read, so the draft's
    time is pick 6's, after the picks were read. Giving it to pick 5 would make the
    clock start late; pick 5 gets no time instead."""
    driver.fake.responses[PICKS] = all_picks[:5]
    set_last_picked(epoch_ms(-60))(driver.fake)
    reads = 0
    original = sleeper_client.get_draft

    async def get_draft(draft_id: str, **kwargs: Any) -> Any:
        nonlocal reads
        reads += 1
        if reads == 2:  # the read after the picks: pick 6 has just been made
            set_picks(all_picks[:6])(driver.fake)
            set_last_picked(epoch_ms(0.5))(driver.fake)
        return await original(draft_id, **kwargs)

    sleeper_client.get_draft = get_draft  # type: ignore[method-assign]
    driver.at(1, set_picks(all_picks), set_status("complete"))
    times = picked_at(await collect(walking_source(driver, sleeper_client)))
    assert times[5] is None
    assert times[6] is None  # seen live, on the next poll


@pytest.mark.parametrize("value", [None, 0, -5, 10**20])
async def test_no_time_or_a_time_that_is_not_one_is_left_out(
    driver: Driver,
    sleeper_client: SleeperClient,
    all_picks: list[dict[str, Any]],
    value: int | None,
) -> None:
    driver.fake.responses[PICKS] = all_picks[:5]
    set_last_picked(value)(driver.fake)
    driver.at(1, set_picks(all_picks), set_status("complete"))
    events = await collect(walking_source(driver, sleeper_client))
    assert picked_at(events)[5] is None


async def test_a_failed_draft_read_only_costs_the_time(
    driver: Driver, sleeper_client: SleeperClient, all_picks: list[dict[str, Any]]
) -> None:
    driver.fake.responses[PICKS] = all_picks[:5]
    set_last_picked(epoch_ms(-30))(driver.fake)
    reads = 0
    original = sleeper_client.get_draft

    async def get_draft(draft_id: str, **kwargs: Any) -> Any:
        nonlocal reads
        reads += 1
        if reads == 2:
            raise PlatformUnavailableError("Sleeper is down for a moment")
        return await original(draft_id, **kwargs)

    sleeper_client.get_draft = get_draft  # type: ignore[method-assign]
    driver.at(1, set_picks(all_picks), set_status("complete"))
    events = await collect(walking_source(driver, sleeper_client))
    assert picks_made(events) == list(range(1, 31))
    assert picked_at(events)[5] is None
    assert not any(isinstance(e, SourceDegraded) for e in events)


async def test_a_new_stream_times_its_own_latest_pick(
    driver: Driver, sleeper_client: SleeperClient, all_picks: list[dict[str, Any]]
) -> None:
    driver.fake.responses[PICKS] = all_picks
    set_status("complete")(driver.fake)
    set_last_picked(epoch_ms(-600))(driver.fake)
    source = walking_source(driver, sleeper_client)
    assert picked_at(await collect(source))[30] == FIXED_NOW - timedelta(seconds=600)
    driver.now += 1200  # twenty minutes on, the same source streams the draft again
    assert picked_at(await collect(source))[30] == FIXED_NOW - timedelta(seconds=600)


# ------------------------------------------------------------ hints from the page


class HintDriver(Driver):
    """Fake time as above, plus hints from the draft page (``look_now``) at given
    times. A hint that falls inside a wait cuts it short, as a real one would: the
    clock stops at the hint and that sleep never finishes."""

    def __init__(self, fake: FakeSleeperAPI) -> None:
        super().__init__(fake)
        self.hints: list[float] = []
        self.taken: list[bool] = []
        self.reads: list[float] = []
        """When each picks read was made."""
        self.made: SleeperDraftSource | None = None
        calls = fake.calls
        driver = self

        class Timed(list[str]):
            def append(self, path: str) -> None:
                if path == PICKS:
                    driver.reads.append(driver.now)
                super().append(path)

        fake.calls = Timed(calls)

    def hint_at(self, *seconds: float) -> None:
        self.hints = sorted([*self.hints, *seconds])

    def source(
        self, client: SleeperClient, draft_id: str = DRAFT_ID, **config: Any
    ) -> SleeperDraftSource:
        self.made = super().source(client, draft_id, **config)
        return self.made

    async def sleep(self, seconds: float) -> None:
        start = self.now
        if self.hints and self.hints[0] <= self.now + seconds:
            at = self.hints.pop(0)
            await super().sleep(max(0.0, at - self.now))
            assert self.made is not None
            already = self.made._wake.is_set()  # a read is coming: this wait is the gap
            self.taken.append(self.made.look_now())
            if not already and self.made._wake.is_set():
                await asyncio.Event().wait()  # cut short: the source stops waiting
            # Turned down: the wait goes on to its end.
            await self.sleep(max(0.0, seconds - (at - start)))
            return
        await super().sleep(seconds)


@pytest.fixture
def hinted(fake_sleeper: FakeSleeperAPI) -> HintDriver:
    fake_sleeper.load_scenario(SCENARIO)
    return HintDriver(fake_sleeper)


async def timed_picks(driver: HintDriver, source: SleeperDraftSource) -> dict[int, float]:
    """When (fake time) each pick came out of the stream."""
    seen: dict[int, float] = {}
    async for event in source.events():
        if isinstance(event, PickMade):
            seen[event.pick.pick_no] = driver.now
    return seen


async def test_a_hint_reads_the_picks_at_once(
    hinted: HintDriver, sleeper_client: SleeperClient, all_picks: list[dict[str, Any]]
) -> None:
    hinted.fake.responses[PICKS] = all_picks[:10]
    hinted.at(1.0, set_picks(all_picks[:11]))
    hinted.hint_at(1.0)
    hinted.at(20, set_picks(all_picks), set_status("complete"))
    seen = await timed_picks(hinted, hinted.source(sleeper_client))

    assert seen[11] == pytest.approx(1.0)  # not at the next poll, at t = 3
    assert hinted.taken == [True]
    assert sorted(seen) == list(range(1, 31))
    # Back to the regular cadence from the hinted read.
    assert hinted.reads[:4] == pytest.approx([0.0, 1.0, 4.0, 7.0])


async def test_a_pick_not_yet_on_sleepers_answer_is_read_again_shortly(
    hinted: HintDriver, sleeper_client: SleeperClient, all_picks: list[dict[str, Any]]
) -> None:
    hinted.fake.responses[PICKS] = all_picks[:10]
    hinted.hint_at(1.0)  # the page hears the pick before the picks answer has it
    hinted.at(1.5, set_picks(all_picks[:11]))
    hinted.at(20, set_picks(all_picks), set_status("complete"))
    seen = await timed_picks(hinted, hinted.source(sleeper_client))

    assert seen[11] == pytest.approx(1.6)  # the first follow-up, 0.6 s on
    # Found: no second follow-up, the regular cadence again.
    assert hinted.reads[:4] == pytest.approx([0.0, 1.0, 1.6, 4.6])


async def test_follow_ups_stop_after_two(
    hinted: HintDriver, sleeper_client: SleeperClient, all_picks: list[dict[str, Any]]
) -> None:
    hinted.fake.responses[PICKS] = all_picks[:10]
    hinted.hint_at(1.0)  # nothing comes of it
    hinted.at(20, set_picks(all_picks), set_status("complete"))
    await timed_picks(hinted, hinted.source(sleeper_client))
    assert hinted.reads[:5] == pytest.approx([0.0, 1.0, 1.6, 2.8, 5.8])


async def test_hints_right_after_a_read_wait_for_the_least_gap(
    hinted: HintDriver, sleeper_client: SleeperClient, all_picks: list[dict[str, Any]]
) -> None:
    hinted.fake.responses[PICKS] = all_picks[:10]
    hinted.hint_at(0.1)
    hinted.at(20, set_picks(all_picks), set_status("complete"))
    await timed_picks(hinted, hinted.source(sleeper_client))
    assert hinted.reads[:2] == pytest.approx([0.0, 0.4])


async def test_what_hints_can_cost_is_capped(
    hinted: HintDriver, sleeper_client: SleeperClient, all_picks: list[dict[str, Any]]
) -> None:
    # A page that says "look now" five times a second for two minutes.
    hinted.fake.responses[PICKS] = all_picks[:10]
    hinted.hint_at(*(0.2 * n for n in range(1, 600)))
    hinted.at(120, set_picks(all_picks), set_status("complete"))
    await timed_picks(hinted, hinted.source(sleeper_client))

    reads = [t for t in hinted.reads if t < 120]
    gaps = [b - a for a, b in itertools.pairwise(reads)]
    assert min(gaps) >= 0.4 - 1e-9
    # Two minutes: 40 regular reads at most, and 20 a minute on hints, plus the burst.
    assert len(reads) <= 40 + 40 + 3
    assert False in hinted.taken  # most of them were turned down


@pytest.mark.parametrize("status", ["drafting", "pre_draft"])
async def test_a_hint_is_refused_before_the_stream_starts_and_after_the_draft_ends(
    hinted: HintDriver, sleeper_client: SleeperClient, status: str
) -> None:
    hinted.fake.responses[DRAFT] = hinted.fake.responses[DRAFT] | {"status": status}
    source = hinted.source(sleeper_client)
    assert source.look_now() is False  # nothing loaded yet
    hinted.at(5, set_status("complete"))
    await collect(source)
    assert source.look_now() is False


async def test_hints_can_be_turned_off(
    hinted: HintDriver, sleeper_client: SleeperClient, all_picks: list[dict[str, Any]]
) -> None:
    hinted.fake.responses[PICKS] = all_picks[:10]
    hinted.hint_at(1.0)
    hinted.at(1.0, set_picks(all_picks[:11]))
    hinted.at(20, set_picks(all_picks), set_status("complete"))
    seen = await timed_picks(hinted, hinted.source(sleeper_client, nudged_polls_per_minute=0))
    assert hinted.taken == [False]
    assert seen[11] == pytest.approx(3.0)  # the next regular read


async def test_a_hint_before_the_draft_starts_checks_the_draft(
    hinted: HintDriver, sleeper_client: SleeperClient, all_picks: list[dict[str, Any]]
) -> None:
    redraft(hinted.fake)
    hinted.fake.responses[DRAFT] = hinted.fake.responses[DRAFT] | {"status": "pre_draft"}
    hinted.fake.responses[PICKS] = []
    hinted.at(2.0, set_status("drafting"))
    hinted.hint_at(2.0)  # the page hears the draft start
    hinted.at(30, set_picks(all_picks), set_status("complete"))
    events = await collect(hinted.source(sleeper_client))
    assert hinted.reads[0] == pytest.approx(2.0)  # not after the 15 s idle wait
    assert next(e.current for e in events if isinstance(e, StatusChanged)) is DraftStatus.DRAFTING


async def test_a_stream_closed_while_waiting_leaves_nothing_running(
    hinted: HintDriver, sleeper_client: SleeperClient
) -> None:
    napping = asyncio.Event()

    async def slow(_seconds: float) -> None:
        napping.set()
        await asyncio.Event().wait()

    source = SleeperDraftSource(
        sleeper_client, DRAFT_ID, config=PollingConfig(), sleep=slow, monotonic=hinted.monotonic
    )
    before = len(asyncio.all_tasks())
    following = asyncio.ensure_future(collect(source))
    await asyncio.wait_for(napping.wait(), 5.0)
    # Napping: the stream, a sleep and a wait for a hint.
    assert len(asyncio.all_tasks()) == before + 3
    following.cancel()
    with pytest.raises(asyncio.CancelledError):
        await following
    await asyncio.sleep(0)
    assert len(asyncio.all_tasks()) == before


def test_the_hint_budget_is_bounded() -> None:
    with pytest.raises(ValueError, match="nudged_polls_per_minute"):
        PollingConfig(nudged_polls_per_minute=-1)
    with pytest.raises(ValueError, match="nudged_polls_per_minute"):
        PollingConfig(nudged_polls_per_minute=10_000)


# ------------------------------------------- league settings and changed picks (#1214)

LEAGUE_ID = "1180000000000000001"
LEAGUE = f"/league/{LEAGUE_ID}"
ROSTERS = f"{LEAGUE}/rosters"
USERS = f"{LEAGUE}/users"


def contexts(events: list[DraftEvent]) -> list[DraftContext]:
    return [e.context for e in events if isinstance(e, ContextLoaded)]


def late_changes(fake: FakeSleeperAPI) -> None:
    """A commissioner's late edits: scoring, lineup spots, a manager and a keeper."""
    league = fake.responses[LEAGUE]
    fake.responses[LEAGUE] = league | {
        "scoring_settings": league["scoring_settings"] | {"rec": 0.0},
        "roster_positions": ["QB", "QB", *league["roster_positions"][2:]],
    }
    users = fake.responses[USERS]
    fake.responses[USERS] = [users[0] | {"display_name": "New Manager"}, *users[1:]]
    rosters = fake.responses[ROSTERS]
    fake.responses[ROSTERS] = [rosters[0] | {"keepers": ["5020"]}, *rosters[1:]]


def pre_draft(driver: Driver) -> None:
    set_status("pre_draft")(driver.fake)
    driver.fake.responses[PICKS] = []


async def test_late_league_changes_arrive_when_the_draft_starts(
    driver: Driver, sleeper_client: SleeperClient
) -> None:
    pre_draft(driver)
    driver.at(20, late_changes)
    driver.at(40, set_status("drafting"))
    driver.at(70, set_status("complete"))
    events = await collect(driver.source(sleeper_client))

    first, last = contexts(events)[0], contexts(events)[-1]
    assert first.scoring.points_per_reception == 1.0
    assert last.scoring.points_per_reception == 0.0
    assert last.roster.slots[RosterSlot.QB] == 2
    assert "5020" in [k.player_platform_id for k in last.keepers]
    owner = driver.fake.responses[ROSTERS][0]
    assert last.manager(str(owner["roster_id"])).display_name == "New Manager"


async def test_kept_players_are_on_the_board_before_a_keeper_draft_starts(
    driver: Driver, sleeper_client: SleeperClient, all_picks: list[dict[str, Any]]
) -> None:
    pre_draft(driver)
    league = driver.fake.responses[LEAGUE]
    driver.fake.responses[LEAGUE] = league | {"settings": league["settings"] | {"type": 1}}
    kept = [all_picks[n] | {"is_keeper": True} for n in (13, 29)]
    driver.fake.responses[PICKS] = kept[:1]
    driver.at(100, set_picks(kept))  # the commissioner places another
    driver.at(400, set_status("drafting"))
    driver.at(430, set_picks([*all_picks[:1], *kept]))
    driver.at(500, set_status("complete"))
    events = await collect(driver.source(sleeper_client))

    started = next(n for n, e in enumerate(events) if isinstance(e, StatusChanged))
    assert picks_made(events[:started]) == [14, 30]
    assert picks_made(events) == [14, 30, 1]


async def test_a_draft_without_keepers_reads_no_picks_before_it_starts(
    driver: Driver, sleeper_client: SleeperClient
) -> None:
    pre_draft(driver)
    redraft(driver.fake)
    reads: list[int] = []
    driver.at(600, lambda f: reads.append(f.calls.count(PICKS)))
    driver.at(610, set_status("complete"))
    await collect(driver.source(sleeper_client))
    assert reads == [0]


async def test_a_failed_league_read_at_the_start_keeps_the_old_copy_and_tries_again(
    driver: Driver, sleeper_client: SleeperClient
) -> None:
    pre_draft(driver)
    good = driver.fake.responses[LEAGUE]
    changed: list[Any] = []

    def break_it(fake: FakeSleeperAPI) -> None:
        late_changes(fake)
        changed.append(fake.responses[LEAGUE])
        fake.responses[LEAGUE] = "not a league"

    def mend_it(fake: FakeSleeperAPI) -> None:
        fake.responses[LEAGUE] = changed[0]

    driver.at(20, break_it)
    driver.at(30, set_status("drafting"))
    driver.at(100, mend_it)
    driver.at(160, set_status("complete"))
    events = await collect(driver.source(sleeper_client))

    assert not [e for e in events if isinstance(e, SourceDegraded)]
    status = next(e.current for e in events if isinstance(e, StatusChanged))
    assert status is DraftStatus.DRAFTING
    assert good["scoring_settings"]["rec"] == 1.0
    assert contexts(events)[-1].scoring.points_per_reception == 0.0


async def test_league_data_is_read_again_every_few_minutes_before_the_start_only(
    driver: Driver, sleeper_client: SleeperClient
) -> None:
    pre_draft(driver)
    driver.limit = 8000
    driver.at(3600, late_changes)
    reads: list[int] = []
    driver.at(7200, lambda f: reads.append(f.calls.count(LEAGUE)))
    driver.at(7210, set_status("complete"))
    events = await collect(driver.source(sleeper_client))

    assert 15 <= reads[0] < 30
    assert contexts(events)[-1].scoring.points_per_reception == 0.0


async def test_a_changed_draft_order_reads_the_league_again(
    driver: Driver, sleeper_client: SleeperClient
) -> None:
    def reorder(fake: FakeSleeperAPI) -> None:
        late_changes(fake)
        order = fake.responses[DRAFT]["draft_order"]
        (a, x), (b, y) = list(order.items())[:2]
        fake.responses[DRAFT] = fake.responses[DRAFT] | {"draft_order": order | {a: y, b: x}}

    driver.at(5, reorder)
    driver.at(70, set_status("complete"))
    events = await collect(driver.source(sleeper_client))
    assert contexts(events)[-1].scoring.points_per_reception == 0.0


@pytest.mark.parametrize("league_answers", [True, False])
async def test_the_league_is_read_no_more_than_once_in_a_while(
    fake_sleeper: FakeSleeperAPI, sleeper_client: SleeperClient, league_answers: bool
) -> None:
    fake_sleeper.load_scenario(SCENARIO)
    driver = Wakeable(fake_sleeper)
    source = driver.source(sleeper_client)

    def change(fake: FakeSleeperAPI) -> None:
        settings = fake.responses[DRAFT]["settings"]
        fake.responses[DRAFT] = fake.responses[DRAFT] | {
            "status": "paused",  # read at every wake, not only every draft_seconds
            "settings": settings | {"pick_timer": settings["pick_timer"] + 1},
        }
        if not league_answers:
            fake.responses[LEAGUE] = "not a league"
        source.look_now()

    for at in range(5, 125):
        driver.at(at, change)
    reads: list[int] = []
    driver.at(5, lambda f: reads.append(f.calls.count(LEAGUE)))
    driver.at(125, lambda f: reads.append(f.calls.count(LEAGUE)))
    driver.at(130, set_status("complete"))
    await collect(source)
    assert reads[1] - reads[0] <= 5  # two minutes, one read in 30 s


def edit_pick(pick_no: int, **changes: Any) -> Change:
    def apply(fake: FakeSleeperAPI) -> None:
        picks = copy.deepcopy(fake.responses[PICKS])
        picks[pick_no - 1] |= changes
        fake.responses[PICKS] = picks

    return apply


async def test_a_pick_moved_to_another_team_is_sent_again(
    driver: Driver, sleeper_client: SleeperClient, all_picks: list[dict[str, Any]]
) -> None:
    driver.fake.responses[PICKS] = all_picks[:10]
    moved_to = next(
        p["roster_id"] for p in all_picks[:10] if p["roster_id"] != all_picks[3]["roster_id"]
    )
    driver.at(5, edit_pick(4, roster_id=moved_to))
    driver.at(70, set_status("complete"))
    events = await collect(driver.source(sleeper_client))

    assert [e.from_pick_no for e in events if isinstance(e, PicksInvalidated)] == [4]
    last = [e.pick for e in events if isinstance(e, PickMade) and e.pick.pick_no == 4][-1]
    assert last.manager.platform_id == str(moved_to)


async def test_an_auction_sale_given_to_another_team_at_another_price(
    fake_sleeper: FakeSleeperAPI, sleeper_client: SleeperClient
) -> None:
    fake_sleeper.load_scenario("league_auction")
    draft_id = load_sleeper("league_auction", "draft")["draft_id"]
    path = f"/draft/{draft_id}"
    sales = load_sleeper("league_auction", "picks")[:8]
    fake_sleeper.responses[f"{path}/picks"] = sales
    fake_sleeper.responses[path] = fake_sleeper.responses[path] | {"status": "drafting"}
    driver = Driver(fake_sleeper)
    edited = copy.deepcopy(sales)
    edited[3]["roster_id"] = 5
    edited[3]["metadata"]["amount"] = "17"
    driver.at(5, lambda f: f.responses.__setitem__(f"{path}/picks", edited))
    driver.at(
        70, lambda f: f.responses.__setitem__(path, f.responses[path] | {"status": "complete"})
    )
    events = await collect(driver.source(sleeper_client, draft_id))

    assert [e.from_pick_no for e in events if isinstance(e, PicksInvalidated)] == [4]
    last = [e.pick for e in events if isinstance(e, PickMade) and e.pick.pick_no == 4][-1]
    assert (last.manager.platform_id, last.auction_amount) == ("5", 17)


class Wakeable(Driver):
    """Time passes a second at a time, so a wake in the middle of a wait is heard."""

    async def sleep(self, seconds: float) -> None:
        end = self.now + seconds
        while self.now < end:
            self.now = min(self.now + 1.0, end)
            while self._schedule and self._schedule[0][0] <= self.now:
                self._schedule.pop(0)[1](self.fake)
            for _ in range(3):
                await asyncio.sleep(0)


async def test_a_paused_stream_woken_often_reads_the_picks_at_the_idle_pace(
    fake_sleeper: FakeSleeperAPI, sleeper_client: SleeperClient
) -> None:
    fake_sleeper.load_scenario(SCENARIO)
    driver = Wakeable(fake_sleeper)
    source = driver.source(sleeper_client)
    driver.at(5, set_status("paused"))

    def wake(_fake: FakeSleeperAPI) -> None:
        source.look_now()

    for at in range(40, 100):
        driver.at(at, wake)
    reads: list[int] = []
    # (The pause is seen at the regular read, by t=35.)
    driver.at(40, lambda f: reads.append(f.calls.count(PICKS)))
    driver.at(100, lambda f: reads.append(f.calls.count(PICKS)))
    driver.at(110, set_status("complete"))
    await collect(source)
    assert reads[1] - reads[0] <= 5  # a minute of 15 s turns


async def test_league_settings_that_cannot_be_used_leave_the_old_ones_and_are_read_again(
    driver: Driver, sleeper_client: SleeperClient
) -> None:
    pre_draft(driver)
    good = driver.fake.responses[LEAGUE]

    def spoil(fake: FakeSleeperAPI) -> None:
        fake.responses[LEAGUE] = good | {"roster_positions": ["QB"] * 500}

    def mend(fake: FakeSleeperAPI) -> None:
        fake.responses[LEAGUE] = good | {
            "scoring_settings": good["scoring_settings"] | {"rec": 0.0}
        }

    driver.at(20, spoil)
    driver.at(30, set_status("drafting"))
    driver.at(100, mend)
    driver.at(170, set_status("complete"))
    events = await collect(driver.source(sleeper_client))

    assert not [e for e in events if isinstance(e, SourceDegraded)]
    assert any(isinstance(e, StatusChanged) for e in events)
    assert contexts(events)[-1].scoring.points_per_reception == 0.0


def waiting(driver: Driver, client: SleeperClient, to_start: float | None) -> SleeperDraftSource:
    """A source waiting for a draft whose start time is ``to_start`` seconds away."""
    start = None if to_start is None else int((FIXED_NOW.timestamp() + to_start) * 1000)
    driver.fake.responses[DRAFT] = driver.fake.responses[DRAFT] | {
        "status": "pre_draft",
        "start_time": start,
    }
    driver.fake.responses[PICKS] = []
    source = driver.source(client, pre_draft_seconds=60)
    source._clock = lambda: FIXED_NOW + timedelta(seconds=driver.now)
    return source


def stop_at(driver: Driver, seconds: float) -> None:
    driver.at(seconds, set_status("complete"))


@pytest.mark.parametrize(
    ("to_start", "first_wait"),
    [
        (6 * 60, 60),  # not yet close
        (5 * 60 + 20, 20),  # no sleeping past the opening
        (4 * 60, 5),
        (0, 5),
        (-59 * 60, 5),  # a league that starts late
        (-61 * 60, 60),  # waiting for the commissioner
        (None, 60),
    ],
)
async def test_how_often_a_waiting_draft_is_read(
    driver: Driver, sleeper_client: SleeperClient, to_start: float | None, first_wait: float
) -> None:
    source = waiting(driver, sleeper_client, to_start)
    stop_at(driver, 1)
    await collect(source)
    assert driver.sleeps[0] == first_wait


async def test_a_start_is_noticed_within_five_seconds(
    driver: Driver, sleeper_client: SleeperClient
) -> None:
    source = waiting(driver, sleeper_client, 30)
    driver.at(31, set_status("drafting"))
    stop_at(driver, 90)
    seen: list[float] = []
    async for event in source.events():
        if isinstance(event, StatusChanged) and event.current is DraftStatus.DRAFTING:
            seen.append(driver.now)
    assert seen
    assert seen[0] <= 36


async def test_near_the_start_only_the_draft_is_read_most_times(
    driver: Driver, sleeper_client: SleeperClient
) -> None:
    source = waiting(driver, sleeper_client, 0)
    stop_at(driver, 120)
    await collect(source)
    reads = [c for c in driver.fake.calls if c.startswith(DRAFT)]
    assert reads.count(DRAFT) <= 28  # every 5 s, plus one for each full read
    assert reads.count(f"{DRAFT}/traded_picks") <= 4  # still about once a minute


async def test_a_start_moved_while_waiting_is_followed(
    driver: Driver, sleeper_client: SleeperClient
) -> None:
    source = waiting(driver, sleeper_client, 60)

    def later(fake: FakeSleeperAPI) -> None:
        moved = int((FIXED_NOW.timestamp() + 3600) * 1000)
        fake.responses[DRAFT] = fake.responses[DRAFT] | {"start_time": moved}

    driver.at(10, later)
    stop_at(driver, 200)
    await collect(source)
    assert driver.sleeps[:2] == [5, 5]
    assert driver.sleeps[2:4] == [60, 60]


async def test_the_start_is_looked_for_less_often_when_told_to(
    driver: Driver, sleeper_client: SleeperClient
) -> None:
    source = waiting(driver, sleeper_client, 0)
    source.slow_start_by(3)
    stop_at(driver, 1)
    await collect(source)
    assert driver.sleeps[0] == 15
    source.slow_start_by(100)
    driver.sleeps.clear()
    waiting(driver, sleeper_client, 0)  # waiting again
    stop_at(driver, driver.now + 1)
    await collect(source)
    assert driver.sleeps[0] == 60  # never slower than the waiting pace


@pytest.mark.parametrize("to_start", [0, 60 * 60 - 600])
async def test_settings_that_cant_be_used_near_the_start_are_reported(
    driver: Driver, sleeper_client: SleeperClient, to_start: int
) -> None:
    source = waiting(driver, sleeper_client, to_start)

    def broken(*_: Any) -> DraftContext:
        raise ValueError("settings we can't use")

    driver.at(1, lambda _: setattr(source, "_build", broken))
    stop_at(driver, 500)
    events: list[DraftEvent] = []
    with suppress(PlatformUnavailableError):
        async for event in source.events():
            events.append(event)
            if isinstance(event, SourceDegraded):
                break
    assert any(isinstance(e, SourceDegraded) for e in events)


@pytest.mark.parametrize(
    ("named", "live", "chosen"),
    [
        ("11", False, "11"),  # the league's own draft, not the one set up and never used
        ("22", False, "22"),  # a dynasty league's next rookie draft is its own
        (None, False, "22"),
        ("11", True, "33"),  # a draft under way comes first
    ],
)
async def test_for_league_takes_the_leagues_own_draft(
    fake_sleeper: FakeSleeperAPI,
    sleeper_client: SleeperClient,
    named: str | None,
    live: bool,
    chosen: str,
) -> None:
    def draft(draft_id: str, status: str) -> dict[str, object]:
        return {
            "draft_id": draft_id,
            "status": status,
            "type": "snake",
            "season": "2026",
            "sport": "nfl",
            "settings": {"teams": 12, "rounds": 15},
        }

    drafts = [draft("11", "complete"), draft("22", "pre_draft")]
    if live:
        drafts.append(draft("33", "drafting"))
    fake_sleeper.responses["/league/9/drafts"] = drafts
    fake_sleeper.responses["/league/9"] = {"league_id": "9", "season": "2026", "draft_id": named}
    source = await SleeperDraftSource.for_league(sleeper_client, "9")
    assert source.draft_id == chosen
