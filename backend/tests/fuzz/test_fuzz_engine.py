"""Property tests: the draft engine never crashes and never reports an impossible board,
whatever order, repeats, undos and reloads the feed sends."""

from __future__ import annotations

from hypothesis import given, settings
from hypothesis import strategies as st

from ontheclock.domain import DraftContext, DraftType
from ontheclock.domain.events import PickMade, PicksInvalidated
from ontheclock.engine.state import DraftEngine, DraftSnapshot
from tests.fuzz.strategies import POOL, POOL_SIZE, contexts, events_for, examples, pick_for


def check_invariants(engine: DraftEngine) -> None:
    snap = engine.snapshot()
    assert DraftSnapshot.model_validate_json(snap.model_dump_json()) == snap
    ctx = engine.context
    made = {p.pick_no for p in snap.picks}
    assert [p.pick_no for p in snap.picks] == sorted(made)
    assert snap.picks_made == len(made)
    if ctx.settings.draft_type is not DraftType.AUCTION:
        assert all(n <= ctx.settings.total_picks for n in made)
    remaining = list(engine.remaining_picks())
    numbers = [u.pick_no for u in remaining]
    assert numbers == sorted(set(numbers))
    assert not set(numbers) & made
    if engine.has_pick_order:
        assert snap.picks_left == len(remaining)
        expected = remaining[0].pick_no if remaining else None
        assert snap.on_the_clock is None or snap.on_the_clock.pick_no == expected
        for turn in snap.turns:
            until = engine.picks_until_next_turn(turn.manager_id)
            assert until.next_pick_no == turn.next_pick_no
            if turn.next_pick_no is not None:
                assert turn.picks_before == len(until.picks)
    else:
        assert snap.on_the_clock is None
    taken = engine.taken_player_keys()
    available = engine.available_players()
    assert not {p.player_key for p in available} & taken
    assert {p.player.player_key for p in snap.picks} <= taken
    on_rosters = sum(len(t.entries) for t in snap.teams)
    assert on_rosters >= len(snap.picks)
    for team in snap.teams:
        assert team.roster_spots_left >= 0
        assert team.open_starters >= 0
        if team.budget_left is not None:
            budget = ctx.settings.auction_budget
            assert budget is not None
            assert team.budget_spent is not None
            assert team.budget_left == budget - team.budget_spent
            assert team.max_bid is not None
            assert team.max_bid >= 0
    assert engine.is_complete() in {True, False}


@settings(max_examples=examples(300))
@given(data=st.data())
def test_any_feed_leaves_a_consistent_board(data: st.DataObject) -> None:
    context = data.draw(contexts())
    engine = DraftEngine(context, player_pool=POOL)
    check_invariants(engine)
    for event in data.draw(events_for(context)):
        before = engine.version
        changed = engine.apply(event)
        assert engine.version == before + (1 if changed else 0)
        check_invariants(engine)


@settings(max_examples=examples(200))
@given(data=st.data())
def test_pick_order_does_not_matter(data: st.DataObject) -> None:
    """The same distinct picks, delivered in any order, give the same board."""
    context: DraftContext = data.draw(contexts())
    total = context.settings.total_picks
    numbers = data.draw(st.lists(st.integers(1, total), unique=True, max_size=min(total, 30)))
    players = data.draw(st.permutations(range(POOL_SIZE)))[: len(numbers)]
    picks = [
        PickMade(
            pick=pick_for(
                context, n, POOL[i], manager_id="m1" if not context.has_pick_order else None
            )
        )
        for n, i in zip(numbers, players, strict=False)
    ]
    shuffled = data.draw(st.permutations(picks))
    a = DraftEngine(context, player_pool=POOL)
    b = DraftEngine(context, player_pool=POOL)
    a.apply_all(picks)
    b.apply_all(shuffled)
    sa, sb = a.snapshot(), b.snapshot()
    assert sa.picks == sb.picks
    assert sa.teams == sb.teams
    assert sa.on_the_clock == sb.on_the_clock
    assert sa.turns == sb.turns


@settings(max_examples=examples(200))
@given(data=st.data())
def test_undo_then_resend_restores_the_board(data: st.DataObject) -> None:
    context: DraftContext = data.draw(contexts())
    engine = DraftEngine(context, player_pool=POOL)
    engine.apply_all(data.draw(events_for(context, max_size=25)))
    before = engine.snapshot()
    cut = data.draw(st.integers(1, context.settings.total_picks + 1))
    later = [p for p in before.picks if p.pick_no >= cut]
    twin = engine.copy()
    engine.apply(PicksInvalidated(from_pick_no=cut))
    assert all(p.pick_no < cut for p in engine.picks)
    assert twin.snapshot().picks == before.picks  # the copy is independent
    engine.apply_all(PickMade(pick=p) for p in later)
    after = engine.snapshot()
    assert after.picks == before.picks
    assert after.teams == before.teams
    assert after.on_the_clock == before.on_the_clock
