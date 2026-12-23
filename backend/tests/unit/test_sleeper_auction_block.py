"""Who is up for bids in a Sleeper auction: read from the draft's ``metadata``, sent as
:class:`AuctionBlockChanged`, and what following an auction costs in calls to Sleeper.

Driven like ``test_sleeper_source``: fake time, and a schedule of changes to what the
fake Sleeper API returns. The metadata fields are the ones recorded from a live auction
mock (December 2026): numbers as strings, ``timer_end_at`` in ISO 8601, and no
``nominated_player_id`` between a sale and the next nomination.
"""

from __future__ import annotations

from collections import Counter
from datetime import UTC, datetime
from typing import Any

import pytest

from ontheclock.adapters.sleeper import PollingConfig, SleeperClient, SleeperDraftSource
from ontheclock.adapters.sleeper.mapping import map_block
from ontheclock.adapters.sleeper.schemas import SleeperDraft
from ontheclock.domain.events import AuctionBlock, AuctionBlockChanged, DraftEvent, PickMade
from tests.conftest import FIXED_NOW, FakeSleeperAPI, load_sleeper
from tests.unit.test_sleeper_source import DRAFT_ID as SNAKE_ID
from tests.unit.test_sleeper_source import SCENARIO as SNAKE
from tests.unit.test_sleeper_source import Change, Driver, collect
from tests.unit.test_sleeper_source import set_status as set_snake_status

SCENARIO = "league_auction"
DRAFT_ID = "1180000000000000303"
DRAFT = f"/draft/{DRAFT_ID}"
PICKS = f"{DRAFT}/picks"
TRADED = f"{DRAFT}/traded_picks"
T0 = 1_797_120_000_000
"""Sleeper's clock (epoch ms) at fake time 0."""


def ms(seconds: float) -> int:
    return T0 + round(seconds * 1000)


def iso(seconds: float) -> str:
    when = datetime.fromtimestamp(ms(seconds) / 1000, tz=UTC)
    return when.isoformat().replace("+00:00", "Z")


def _metadata(fake: FakeSleeperAPI, **fields: Any) -> None:
    draft = fake.responses[DRAFT]
    meta = {k: v for k, v in (draft.get("metadata") or {}).items() if k in ("name", "scoring_type")}
    fake.responses[DRAFT] = draft | {"metadata": meta | fields}


def up(player_id: str, bid: int, bidder: int, *, nominator: int, at: float, ends: float) -> Change:
    """Sleeper's draft says ``player_id`` is up, ``bidder`` holding ``bid``."""

    def apply(fake: FakeSleeperAPI) -> None:
        _metadata(
            fake,
            nominated_player_id=player_id,
            highest_offer=str(bid),
            offering_slot=str(bidder),
            nominating_slot=str(nominator),
            timer_end_at=iso(ends),
            last_action_at=str(ms(at)),
        )

    return apply


def sold(picks: list[dict[str, Any]], *, at: float, next_up: int, lag: bool = False) -> Change:
    """A sale: the draft names nobody up and a new ``last_picked``; the picks answer
    has the sale too, unless ``lag`` (Sleeper's picks answer a moment behind)."""

    def apply(fake: FakeSleeperAPI) -> None:
        _metadata(fake, nominating_slot=str(next_up), last_action_at=str(ms(at)))
        fake.responses[DRAFT] = fake.responses[DRAFT] | {"last_picked": ms(at)}
        if not lag:
            fake.responses[PICKS] = picks

    return apply


def set_status(status: str) -> Change:
    def apply(fake: FakeSleeperAPI) -> None:
        fake.responses[DRAFT] = fake.responses[DRAFT] | {"status": status}

    return apply


def set_picks(picks: list[dict[str, Any]]) -> Change:
    def apply(fake: FakeSleeperAPI) -> None:
        fake.responses[PICKS] = picks

    return apply


def hover(at: float) -> Change:
    """Someone looks at a player: only ``last_action_at`` moves."""

    def apply(fake: FakeSleeperAPI) -> None:
        draft = fake.responses[DRAFT]
        meta = dict(draft.get("metadata") or {})
        fake.responses[DRAFT] = draft | {"metadata": meta | {"last_action_at": str(ms(at))}}

    return apply


def source(driver: Driver, client: SleeperClient, **config: Any) -> SleeperDraftSource:
    settings = {
        "picks_seconds": 2.0,
        "draft_seconds": 30.0,
        "idle_seconds": 15.0,
        "max_watch_seconds": 3600.0,  # a stream that never ends fails fast
    } | config
    return SleeperDraftSource(
        client,
        DRAFT_ID,
        config=PollingConfig(**settings),
        clock=lambda: FIXED_NOW,
        monotonic=driver.monotonic,
        sleep=driver.sleep,
    )


def blocks(events: list[DraftEvent]) -> list[AuctionBlockChanged]:
    return [e for e in events if isinstance(e, AuctionBlockChanged)]


def reads(driver: Driver, path: str, since: int = 0) -> int:
    return sum(
        1
        for call in driver.fake.router.calls[since:]
        if call.request.url.path.removeprefix("/v1") == path
    )


@pytest.fixture
def picks() -> list[dict[str, Any]]:
    loaded: list[dict[str, Any]] = load_sleeper(SCENARIO, "picks")
    return loaded


@pytest.fixture
def driver(fake_sleeper: FakeSleeperAPI, picks: list[dict[str, Any]]) -> Driver:
    fake_sleeper.load_scenario(SCENARIO)
    fake_sleeper.responses[PICKS] = picks[:4]
    return Driver(fake_sleeper)


# ------------------------------------------------------------------ the block


async def test_an_auction_sends_who_is_up_and_each_new_high_bid(
    driver: Driver, sleeper_client: SleeperClient, picks: list[dict[str, Any]]
) -> None:
    # Pick 5 in the fixture is player 5004, bought by slot 3 for $9.
    driver.fake.router.calls.reset()
    up("5004", 1, 3, nominator=3, at=0, ends=90)(driver.fake)
    driver.at(5, hover(5))  # someone looks at a player: nothing to send
    driver.at(9, up("5004", 4, 6, nominator=3, at=9, ends=90))
    driver.at(15, up("5004", 9, 3, nominator=3, at=15, ends=90))
    driver.at(21, sold(picks[:5], at=21, next_up=4))
    driver.at(26, up("DAL", 1, 4, nominator=4, at=26, ends=116))
    driver.at(40, set_picks(picks), set_status("complete"))

    events = await collect(source(driver, sleeper_client))

    seen = [
        (b.block.platform_id, b.block.bid, b.block.bidder_slot) if b.block else None
        for b in blocks(events)
    ]
    assert seen == [("5004", 1, 3), ("5004", 4, 6), ("5004", 9, 3), None, ("DAL", 1, 4), None]
    first = blocks(events)[0]
    assert first.block == AuctionBlock(
        platform_id="5004",
        player_key="sleeper:5004",
        bid=1,
        bidder_slot=3,
        nominator_slot=3,
        ends_at=datetime.fromtimestamp(ms(90) / 1000, tz=UTC),
    )
    assert first.at == datetime.fromtimestamp(T0 / 1000, tz=UTC)
    # The sale and the empty block come from the same read of the draft.
    sale = next(i for i, e in enumerate(events) if isinstance(e, PickMade) and e.pick.pick_no == 5)
    # (and, with nobody up, Sleeper names the team that chooses next.)
    assert events[sale - 1] == AuctionBlockChanged(
        block=None, at=datetime.fromtimestamp(ms(21) / 1000, tz=UTC), nominating_slot=4
    )
    # Once the draft is over nobody is choosing.
    assert blocks(events)[-1].nominating_slot is None


async def test_a_snake_draft_sends_no_block_and_reads_as_before(
    fake_sleeper: FakeSleeperAPI, sleeper_client: SleeperClient
) -> None:
    fake_sleeper.load_scenario(SNAKE)
    snake_id = SNAKE_ID
    driver = Driver(fake_sleeper)
    draft = f"/draft/{snake_id}"
    meta = fake_sleeper.responses[draft].get("metadata") or {}
    fake_sleeper.responses[draft] = fake_sleeper.responses[draft] | {
        "metadata": meta | {"nominated_player_id": "4034", "highest_offer": "3"}
    }
    driver.at(20, set_snake_status("complete"))
    src = SleeperDraftSource(
        sleeper_client,
        snake_id,
        config=PollingConfig(
            picks_seconds=2, draft_seconds=30, idle_seconds=15, max_watch_seconds=3600
        ),
        clock=lambda: FIXED_NOW,
        monotonic=driver.monotonic,
        sleep=driver.sleep,
    )
    fake_sleeper.router.calls.reset()
    events = await collect(src)
    assert blocks(events) == []
    calls = Counter(c.request.url.path.removeprefix("/v1") for c in fake_sleeper.router.calls)
    # The picks every 2 s (and once more as it completes); the draft only at the start,
    # at the refreshes and for the time of the latest pick.
    assert calls[f"{draft}/picks"] >= 10
    assert calls[draft] <= 4


@pytest.mark.parametrize(
    ("status", "metadata"),
    [
        ("paused", {"nominated_player_id": "5004", "highest_offer": "3"}),
        ("pre_draft", {"nominated_player_id": "5004", "highest_offer": "3"}),
        ("drafting", {"highest_offer": "3"}),
        ("drafting", {"nominated_player_id": "", "highest_offer": "3"}),
        ("drafting", {"nominated_player_id": "50 04", "highest_offer": "3"}),
        ("drafting", {"nominated_player_id": "x" * 13, "highest_offer": "3"}),
        ("drafting", {"nominated_player_id": "5004"}),
        ("drafting", {"nominated_player_id": "5004", "highest_offer": "lots"}),
        ("drafting", {"nominated_player_id": "5004", "highest_offer": "2.5"}),
        ("drafting", {"nominated_player_id": "5004", "highest_offer": "-1"}),
        ("drafting", {"nominated_player_id": "5004", "highest_offer": "100001"}),
        ("drafting", {"nominated_player_id": {"id": 1}, "highest_offer": "3"}),
    ],
)
def test_nobody_is_up_unless_the_draft_runs_and_the_player_and_bid_read_right(
    status: str, metadata: dict[str, Any]
) -> None:
    raw = load_sleeper(SCENARIO, "draft") | {"status": status}
    raw["metadata"] = raw["metadata"] | metadata | {"last_action_at": str(T0)}
    news = map_block(SleeperDraft.model_validate(raw))
    assert news.block is None
    assert news.at == datetime.fromtimestamp(T0 / 1000, tz=UTC)


def _draft(status: str = "drafting", **metadata: Any) -> SleeperDraft:
    raw = load_sleeper(SCENARIO, "draft") | {"status": status}
    raw["metadata"] = raw["metadata"] | {"last_action_at": str(T0)} | metadata
    return SleeperDraft.model_validate(raw)


def _news(status: str = "drafting", **metadata: Any) -> AuctionBlockChanged:
    return map_block(_draft(status, **metadata))


NOBODY: dict[str, Any] = {"nominated_player_id": None, "highest_offer": None}


def test_a_change_of_the_choosing_team_alone_is_news(
    fake_sleeper: FakeSleeperAPI, sleeper_client: SleeperClient
) -> None:
    """At the start of an auction the block goes from "nobody" to "nobody, team N is
    choosing"; without the slot in the comparison the panel would never hear of it."""
    src = source(Driver(fake_sleeper), sleeper_client)
    heard: list[int | None] = []

    def read(slot: str | None) -> None:
        src._note_block(_draft(**NOBODY, nominating_slot=slot))
        heard.extend(e.nominating_slot for e in src._pending if isinstance(e, AuctionBlockChanged))
        src._pending.clear()

    read(None)  # nothing said, nothing known: nothing new
    read("3")
    read("3")  # the same read again
    read("4")  # only the slot changed
    read(None)  # no longer known
    assert heard == [3, 4, None]


def test_the_team_choosing_is_named_while_nobody_is_up() -> None:
    nobody = NOBODY
    news = _news(**nobody, nominating_slot="4")
    assert (news.block, news.nominating_slot) == (None, 4)
    # A slot that doesn't read right is not guessed; no word means not known.
    assert _news(**nobody, nominating_slot="65").nominating_slot is None
    assert _news(**nobody, nominating_slot="zero").nominating_slot is None
    assert _news(**nobody, nominating_slot=None).nominating_slot is None


def test_the_choosing_team_is_cleared_when_a_player_goes_up_or_the_draft_is_not_running() -> None:
    up_now = _news(nominated_player_id="5004", highest_offer="1", nominating_slot="4")
    assert up_now.block is not None
    assert up_now.nominating_slot is None  # the block says who put him up
    for status in ("pre_draft", "paused", "complete"):
        news = _news(status, nominated_player_id=None, nominating_slot="4")
        assert (news.block, news.nominating_slot) == (None, None)
    bad_bid = _news(nominated_player_id="5004", highest_offer="-1", nominating_slot="4")
    assert (bad_bid.block, bad_bid.nominating_slot) == (None, None)


def test_odd_slots_and_times_are_left_out_not_guessed() -> None:
    raw = load_sleeper(SCENARIO, "draft")
    raw["metadata"] = raw["metadata"] | {
        "nominated_player_id": 4034,  # a number id reads as text
        "highest_offer": 12,
        "offering_slot": "65",
        "nominating_slot": "zero",
        "timer_end_at": "2026-12-13T00:11:17",  # no zone: not a time we can place
        "last_action_at": "yesterday",
    }
    news = map_block(SleeperDraft.model_validate(raw))
    assert news.block == AuctionBlock(
        platform_id="4034",
        player_key="sleeper:4034",
        bid=12,
        bidder_slot=None,
        nominator_slot=None,
        ends_at=None,
    )
    assert news.at is None
    raw["metadata"] |= {"timer_end_at": "2026-12-13T00:11:17.835634Z", "offering_slot": "10"}
    later = map_block(SleeperDraft.model_validate(raw)).block
    assert later is not None
    assert later.bidder_slot == 10
    assert later.ends_at == datetime(2026, 12, 13, 0, 11, 17, 835634, tzinfo=UTC)


def test_odd_auction_fields_never_stop_the_draft_from_being_read() -> None:
    raw = load_sleeper(SCENARIO, "draft")
    raw["metadata"] = raw["metadata"] | {
        "nominated_player_id": ["5004"],
        "highest_offer": {"amount": 3},
        "offering_slot": True,
        "timer_end_at": 12,
        "last_action_at": None,
    }
    draft = SleeperDraft.model_validate(raw)
    assert draft.metadata is not None
    assert draft.metadata.scoring_type == "half_ppr"
    assert map_block(draft).block is None


# ---------------------------------------------------------------- the picks


async def test_an_auction_reads_the_picks_after_a_sale_and_at_the_refresh_only(
    driver: Driver, sleeper_client: SleeperClient, picks: list[dict[str, Any]]
) -> None:
    up("5004", 1, 3, nominator=3, at=0, ends=90)(driver.fake)
    driver.at(21, sold(picks[:5], at=21, next_up=4))
    driver.at(26, up("5005", 1, 4, nominator=4, at=26, ends=116))
    driver.at(51, sold(picks[:6], at=51, next_up=5))
    driver.at(57, set_picks(picks), set_status("complete"))
    driver.fake.router.calls.reset()

    events = await collect(source(driver, sleeper_client))

    # The first read, the sales at 21 s and 51 s, the refresh at 30 s, and the last read
    # as it completes: five picks reads in about a minute, not one every 2 s.
    assert reads(driver, PICKS) == 5
    made = [e for e in events if isinstance(e, PickMade)]
    assert [p.pick.pick_no for p in made] == list(range(1, 13))
    # The draft is read every 2 s instead: about 30 times, plus once to load the context
    # and once for the time of the latest pick on the first read.
    assert 30 <= reads(driver, DRAFT) <= 34


async def test_a_sale_the_picks_answer_doesnt_have_yet_is_read_once_more(
    driver: Driver, sleeper_client: SleeperClient, picks: list[dict[str, Any]]
) -> None:
    up("5004", 1, 3, nominator=3, at=0, ends=90)(driver.fake)
    driver.at(21, sold(picks[:5], at=21, next_up=4, lag=True))
    driver.at(23, set_picks(picks[:5]))  # in Sleeper's picks answer by the next read
    driver.at(28, set_status("complete"), set_picks(picks))
    driver.fake.router.calls.reset()
    stream = source(driver, sleeper_client)
    events = await collect(stream)
    assert [e.pick.pick_no for e in events if isinstance(e, PickMade)] == list(range(1, 13))
    # First read, the sale (missed), once more (found), and the last read.
    assert reads(driver, PICKS) == 4


async def test_a_sale_never_seen_in_the_picks_costs_two_reads_then_waits(
    driver: Driver, sleeper_client: SleeperClient, picks: list[dict[str, Any]]
) -> None:
    driver.at(5, sold(picks[:4], at=5, next_up=4, lag=True))  # last_picked moves alone
    driver.at(25, set_status("complete"))
    driver.fake.router.calls.reset()
    await collect(source(driver, sleeper_client))
    # First read, two for the sale, and the last read: no read every 2 s after it.
    assert reads(driver, PICKS) == 4


async def test_an_auction_takes_no_hints_and_pays_for_sales_from_their_allowance(
    driver: Driver, sleeper_client: SleeperClient, picks: list[dict[str, Any]]
) -> None:
    stream = source(driver, sleeper_client, nudged_polls_per_minute=0)
    driver.at(5, sold(picks[:5], at=5, next_up=4))
    driver.at(12, set_status("complete"), set_picks(picks))
    seen: list[bool] = []
    events: list[DraftEvent] = []
    async for event in stream.events():
        events.append(event)
        seen.append(stream.look_now())
    assert not any(seen)
    # With no allowance the sale waits for the regular refresh, as a hint would.
    assert reads(driver, PICKS) == 2


# ------------------------------------------------------------------ the cost


async def test_following_an_auction_costs_no_more_than_a_snake(
    fake_sleeper: FakeSleeperAPI, sleeper_client: SleeperClient, picks: list[dict[str, Any]]
) -> None:
    """Ten minutes of a busy auction: a sale every 20 s, a bid every 4 s in between.
    Before this change an auction was followed like a snake (the picks every 2 s, the
    draft and traded picks every 30 s): about 34 calls a minute. Now the draft is read
    every 2 s instead of the picks, and the picks after each sale: about the same."""
    fake_sleeper.load_scenario(SCENARIO)
    roster = (picks * 13)[:120]
    board: list[dict[str, Any]] = []
    for n, pick in enumerate(roster, start=1):
        board.append(pick | {"pick_no": n, "player_id": f"{6000 + n}"})
    fake_sleeper.responses[PICKS] = []
    driver = Driver(fake_sleeper)
    minutes = 10
    for sale in range(minutes * 3):
        start = sale * 20.0
        player = f"{6001 + sale}"
        driver.at(
            start + 0.5,
            up(player, 1, 1 + sale % 10, nominator=1 + sale % 10, at=start + 0.5, ends=start + 19),
        )
        for k, bid_at in enumerate((4.0, 8.0, 12.0, 16.0), start=2):
            driver.at(
                start + bid_at,
                up(
                    player,
                    k,
                    1 + (sale + k) % 10,
                    nominator=1 + sale % 10,
                    at=start + bid_at,
                    ends=start + 19,
                ),
            )
        driver.at(
            start + 19.5, sold(board[: sale + 1], at=start + 19.5, next_up=1 + (sale + 1) % 10)
        )
    driver.at(minutes * 60.0, set_status("complete"), set_picks(board[: minutes * 3]))
    fake_sleeper.router.calls.reset()

    events = await collect(source(driver, sleeper_client))

    calls = Counter(c.request.url.path.removeprefix("/v1") for c in fake_sleeper.router.calls)
    per_minute = {path: count / minutes for path, count in calls.items()}
    total = sum(per_minute.values())
    assert len([e for e in events if isinstance(e, PickMade)]) == minutes * 3
    assert len(blocks(events)) >= minutes * 3 * 5  # each nomination, each bid, each sale
    # 30 draft reads a minute, 2 traded picks, 2 refresh picks reads and one per sale.
    assert per_minute[DRAFT] == pytest.approx(30, abs=1)
    assert per_minute[PICKS] == pytest.approx(2 + 3, abs=1)
    assert per_minute[TRADED] == pytest.approx(2, abs=0.5)
    assert total <= 34 + 3 + 1  # the snake's 34, plus a read per sale
    assert total <= PollingConfig().calls_per_minute


def test_the_watch_command_says_who_is_up() -> None:
    from ontheclock.sleeper_cli import _describe

    block = AuctionBlock(platform_id="4034", player_key="sleeper:4034", bid=3, bidder_slot=2)
    assert _describe(AuctionBlockChanged(block=block, at=None)) == (
        "[block] 4034 up for bids: $3 by slot 2"
    )
    assert _describe(AuctionBlockChanged(block=None, at=None)) == "[block] nobody up for bids"


def _block(**metadata: Any) -> AuctionBlock | None:
    raw = load_sleeper(SCENARIO, "draft")
    raw["metadata"] = raw["metadata"] | {"nominated_player_id": "5004"} | metadata
    return map_block(SleeperDraft.model_validate(raw)).block


@pytest.mark.parametrize("bid", ["0", "100000"])
def test_a_bid_from_nothing_to_the_most_there_can_be_is_read(bid: str) -> None:
    block = _block(highest_offer=bid)
    assert block is not None
    assert block.bid == int(bid)


@pytest.mark.parametrize(("slot", "read"), [("0", None), ("1", 1), ("64", 64), ("65", None)])
def test_a_slot_is_read_from_1_to_64(slot: str, read: int | None) -> None:
    block = _block(highest_offer="3", offering_slot=slot, nominating_slot=slot)
    assert block is not None
    assert (block.bidder_slot, block.nominator_slot) == (read, read)


def test_an_end_time_is_read_up_to_40_characters() -> None:
    block = _block(highest_offer="3")
    assert block is not None
    assert block.ends_at is None
    # Both valid times; the second is one character longer than any Sleeper sends.
    forty = _block(highest_offer="3", timer_end_at="2026-12-13T00:11:17.8356+00:00:00.000000")
    assert forty is not None
    assert forty.ends_at == datetime(2026, 12, 13, 0, 11, 17, 835600, tzinfo=UTC)
    longer = _block(highest_offer="3", timer_end_at="2026-12-13T00:11:17.83563+00:00:00.000000")
    assert longer is not None
    assert longer.ends_at is None
