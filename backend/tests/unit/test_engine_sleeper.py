"""The engine fed by the real Sleeper adapter, from the fixture drafts."""

from __future__ import annotations

import pytest

from ontheclock.adapters.sleeper import PollingConfig, SleeperClient, SleeperDraftSource
from ontheclock.domain import DraftStatus, DraftType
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
