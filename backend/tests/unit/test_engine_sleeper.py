"""The engine fed by the real Sleeper adapter, from the fixture drafts."""

from __future__ import annotations

from dataclasses import dataclass

import pytest

from ontheclock.adapters.sleeper import PollingConfig, SleeperClient, SleeperDraftSource
from ontheclock.domain import DraftStatus, DraftType, Position
from ontheclock.domain.events import ContextLoaded, PickMade
from ontheclock.engine import DraftEngine
from tests.conftest import FIXED_NOW, FakeSleeperAPI, load_sleeper


async def _no_sleep(_: float) -> None:
    return None


async def engine_for(fake: FakeSleeperAPI, client: SleeperClient, scenario: str) -> DraftEngine:
    fake.load_scenario(scenario)
    draft_id = load_sleeper(scenario, "draft")["draft_id"]
    source = SleeperDraftSource(client, draft_id, clock=lambda: FIXED_NOW, sleep=_no_sleep)
    context = await source.load_context()
    engine = DraftEngine(context)
    for pick in await source.fetch_picks(context):
        engine.apply(PickMade(pick=pick))
    return engine


async def test_snake_3rr_league(
    fake_sleeper: FakeSleeperAPI, sleeper_client: SleeperClient
) -> None:
    engine = await engine_for(fake_sleeper, sleeper_client, "league_snake_3rr")
    snap = engine.snapshot()
    ctx = engine.context
    assert ctx.settings.draft_type is DraftType.SNAKE
    assert snap.picks_made == len(load_sleeper("league_snake_3rr", "picks"))
    assert snap.anomalies == ()
    clock = snap.on_the_clock
    assert clock is not None
    assert clock.manager_id == ctx.owner_of_pick(clock.pick_no)
    # Every manager's next pick is in the future and the gaps are consistent.
    for turn in snap.turns:
        if turn.next_pick_no is not None:
            assert turn.next_pick_no >= clock.pick_no
            until = engine.picks_until_next_turn(turn.manager_id)
            assert len(until.picks) == turn.picks_before
    # Rosters hold exactly the picks (+ keepers that aren't on the board).
    on_rosters = sum(len(t.entries) for t in snap.teams)
    board_keepers = {p.player.platform_id for p in snap.picks}
    off_board = [k for k in ctx.keepers if k.player_platform_id not in board_keepers]
    assert on_rosters == snap.picks_made + len(off_board)


async def test_auction_league(fake_sleeper: FakeSleeperAPI, sleeper_client: SleeperClient) -> None:
    engine = await engine_for(fake_sleeper, sleeper_client, "league_auction")
    snap = engine.snapshot()
    assert snap.on_the_clock is None
    budget = engine.context.settings.auction_budget
    assert budget is not None
    for team in snap.teams:
        assert team.budget_left is not None
        assert team.budget_spent is not None
        assert team.budget_left == budget - team.budget_spent
        assert team.max_bid is not None
        assert 0 <= team.max_bid <= team.budget_left


async def test_completed_mock_linear(
    fake_sleeper: FakeSleeperAPI, sleeper_client: SleeperClient
) -> None:
    engine = await engine_for(fake_sleeper, sleeper_client, "mock_linear")
    assert engine.status is DraftStatus.COMPLETE
    assert engine.is_complete()
    snap = engine.snapshot()
    assert snap.picks_left == 0
    assert {len(t.entries) for t in snap.teams} == {engine.context.settings.rounds}


@pytest.mark.parametrize("scenario", ["league_snake_3rr", "league_auction", "mock_linear"])
async def test_live_stream_drives_the_engine(
    fake_sleeper: FakeSleeperAPI, sleeper_client: SleeperClient, scenario: str
) -> None:
    """Feed the polling source's event stream straight into the engine."""
    fake_sleeper.load_scenario(scenario)
    draft = load_sleeper(scenario, "draft")
    draft["status"] = "complete"  # so the stream ends after one poll
    fake_sleeper.responses[f"/draft/{draft['draft_id']}"] = draft
    source = SleeperDraftSource(
        sleeper_client,
        draft["draft_id"],
        config=PollingConfig(max_watch_seconds=60),
        clock=lambda: FIXED_NOW,
        sleep=_no_sleep,
    )
    engine: DraftEngine | None = None
    async for event in source.events():
        if engine is None:
            assert isinstance(event, ContextLoaded)
            engine = DraftEngine(event.context)
        else:
            engine.apply(event)
    assert engine is not None
    assert engine.status is DraftStatus.COMPLETE
    assert len(engine.picks) == len(load_sleeper(scenario, "picks"))


# ------------------------------------------------------- two-way players (#1217)


@dataclass(frozen=True)
class Listed:
    position: Position | None


async def test_the_player_list_arriving_later_corrects_the_board_once(
    fake_sleeper: FakeSleeperAPI, sleeper_client: SleeperClient
) -> None:
    fake_sleeper.load_scenario("league_snake_3rr")
    draft_id = load_sleeper("league_snake_3rr", "draft")["draft_id"]
    picks = load_sleeper("league_snake_3rr", "picks")[:10]
    picks[0]["metadata"]["position"] = "DB"
    fake_sleeper.responses[f"/draft/{draft_id}/picks"] = picks
    hunter = picks[0]["player_id"]
    held: list[dict[str, Listed] | None] = [None]
    reads = 0

    async def sleep(_: float) -> None:
        nonlocal reads
        reads += 1
        if reads == 3:
            held[0] = {}  # (a list without him changes nothing)
        if reads == 6:
            held[0] = {hunter: Listed(Position.WR)}
        if reads == 20:
            draft = fake_sleeper.responses[f"/draft/{draft_id}"]
            fake_sleeper.responses[f"/draft/{draft_id}"] = draft | {"status": "complete"}

    source = SleeperDraftSource(
        sleeper_client,
        draft_id,
        clock=lambda: FIXED_NOW,
        monotonic=lambda: reads * 2.0,
        sleep=sleep,
        players=lambda: held[0],
    )
    events = [event async for event in source.events()]
    engine = DraftEngine(events[0].context)  # type: ignore[union-attr]
    engine.apply_all(events[1:])

    sent = [
        e.pick.player.position for e in events if isinstance(e, PickMade) and e.pick.pick_no == 1
    ]
    assert sent == [Position.DB, Position.WR]
    assert engine.snapshot().anomalies == ()
    first = next(p for p in engine.snapshot().picks if p.pick_no == 1)
    assert first.player.position is Position.WR


async def test_a_short_auction_shows_the_right_spots_and_top_bid(
    fake_sleeper: FakeSleeperAPI, sleeper_client: SleeperClient
) -> None:
    """15 roster spots, 13 rounds: 12 bought leaves one, for all the money left."""
    fake_sleeper.load_scenario("league_auction")
    draft = load_sleeper("league_auction", "draft")
    path = f"/draft/{draft['draft_id']}"
    budget = draft["settings"]["budget"]
    fake_sleeper.responses[path] = draft | {"settings": draft["settings"] | {"rounds": 13}}
    league = load_sleeper("league_auction", "league")
    positions = ["QB", "RB", "RB", "WR", "WR", "TE", "FLEX", "K", "DEF", *["BN"] * 6]
    fake_sleeper.responses[f"/league/{draft['league_id']}"] = league | {
        "roster_positions": positions
    }
    sale = load_sleeper("league_auction", "picks")[0]
    teams = draft["settings"]["teams"]

    def sold(count: int) -> list[dict[str, object]]:
        """``count`` players to each team, $1 each."""
        return [
            sale
            | {
                "pick_no": n + 1,
                "player_id": str(7000 + n),
                "roster_id": n % teams + 1,
                "draft_slot": n % teams + 1,
                "metadata": sale["metadata"] | {"amount": "1"},
            }
            for n in range(count * teams)
        ]

    source = SleeperDraftSource(sleeper_client, draft["draft_id"], clock=lambda: FIXED_NOW)
    context = await source.load_context()
    for bought in (12, 13):
        fake_sleeper.responses[f"{path}/picks"] = sold(bought)
        engine = DraftEngine(context)
        for pick in await source.fetch_picks(context):
            engine.apply(PickMade(pick=pick))
        team = engine.snapshot().teams[0]
        assert team.roster_spots_left == 13 - bought
        if bought == 12:
            assert team.max_bid == budget - 12
    assert engine.is_complete()


async def test_a_pick_undone_before_the_list_arrives_is_not_sent_again(
    fake_sleeper: FakeSleeperAPI, sleeper_client: SleeperClient
) -> None:
    fake_sleeper.load_scenario("league_snake_3rr")
    draft_id = load_sleeper("league_snake_3rr", "draft")["draft_id"]
    path = f"/draft/{draft_id}"
    picks = load_sleeper("league_snake_3rr", "picks")[:10]
    picks[9]["metadata"]["position"] = "DB"
    fake_sleeper.responses[f"{path}/picks"] = picks
    held: list[dict[str, Listed] | None] = [None]
    reads = 0

    async def sleep(_: float) -> None:
        nonlocal reads
        reads += 1
        if reads == 3:
            fake_sleeper.responses[f"{path}/picks"] = picks[:9]
        if reads == 8:
            held[0] = {picks[9]["player_id"]: Listed(Position.WR)}
        if reads == 25:
            draft = fake_sleeper.responses[path]
            fake_sleeper.responses[path] = draft | {"status": "complete"}

    source = SleeperDraftSource(
        sleeper_client,
        draft_id,
        clock=lambda: FIXED_NOW,
        monotonic=lambda: reads * 2.0,
        sleep=sleep,
        players=lambda: held[0],
    )
    events = [event async for event in source.events()]

    made = [e for e in events if isinstance(e, PickMade) and e.pick.pick_no == 10]
    assert len(made) == 1
