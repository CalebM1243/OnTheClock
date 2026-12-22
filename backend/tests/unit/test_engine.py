"""The draft engine: live state from adapter events, for every draft type."""

from __future__ import annotations

import json

import pytest

from ontheclock.domain import (
    DraftStatus,
    DraftType,
    Keeper,
    Position,
    RosterSlot,
    TradedPick,
)
from ontheclock.domain.events import (
    AuctionBlockChanged,
    ContextLoaded,
    PickMade,
    PicksInvalidated,
    SourceDegraded,
    SourceRecovered,
    StatusChanged,
)
from ontheclock.engine import DraftEngine
from tests.factories import STANDARD_LINEUP, make_context, make_pick, make_player


def picks_through(engine: DraftEngine, last: int, start: int = 1) -> None:
    for n in range(start, last + 1):
        assert engine.apply(PickMade(pick=make_pick(engine.context, n, f"p{n}")))


def order(engine: DraftEngine) -> list[str]:
    return [u.manager_id for u in engine.remaining_picks()]


# ---------------------------------------------------------------- pick order


class TestOrder:
    def test_snake(self) -> None:
        engine = DraftEngine(make_context(teams=3, rounds=3))
        assert order(engine) == ["m1", "m2", "m3", "m3", "m2", "m1", "m1", "m2", "m3"]

    def test_linear(self) -> None:
        engine = DraftEngine(make_context(teams=3, rounds=2, draft_type=DraftType.LINEAR))
        assert order(engine) == ["m1", "m2", "m3", "m1", "m2", "m3"]

    def test_third_round_reversal(self) -> None:
        engine = DraftEngine(make_context(teams=3, rounds=4, reversal_round=3))
        assert order(engine) == [
            "m1", "m2", "m3",
            "m3", "m2", "m1",
            "m3", "m2", "m1",
            "m1", "m2", "m3",
        ]  # fmt: skip

    def test_traded_pick(self) -> None:
        traded = (TradedPick(round=2, original_manager_id="m1", owner_manager_id="m3"),)
        engine = DraftEngine(make_context(teams=3, rounds=2, traded=traded))
        upcoming = list(engine.remaining_picks())
        assert [u.manager_id for u in upcoming] == ["m1", "m2", "m3", "m3", "m2", "m3"]
        assert upcoming[5].is_traded
        assert upcoming[5].original_manager_id == "m1"
        assert not upcoming[0].is_traded

    def test_on_the_clock_advances(self) -> None:
        engine = DraftEngine(make_context(teams=3, rounds=2))
        clock = engine.on_the_clock()
        assert clock is not None
        assert (clock.pick_no, clock.manager_id, clock.round, clock.round_pick) == (1, "m1", 1, 1)
        picks_through(engine, 4)
        clock = engine.on_the_clock()
        assert clock is not None
        assert (clock.pick_no, clock.manager_id, clock.round, clock.slot) == (5, "m2", 2, 2)

    def test_no_order_before_it_is_set(self) -> None:
        engine = DraftEngine(make_context(slot_to_manager_id={}, status=DraftStatus.PRE_DRAFT))
        assert engine.on_the_clock() is None
        assert list(engine.remaining_picks()) == []
        assert engine.picks_until_next_turn("m1").next_pick_no is None
        snap = engine.snapshot()
        assert snap.picks_left is None
        assert all(t.next_pick_no is None for t in snap.turns)


# ------------------------------------------------------------- picks until turn


class TestPicksUntilNextTurn:
    def test_at_the_turn_in_a_snake(self) -> None:
        engine = DraftEngine(make_context(teams=4, rounds=3))
        picks_through(engine, 1)  # m1 just picked; next m1 pick is #8
        until = engine.picks_until_next_turn("m1")
        assert until.next_pick_no == 8
        assert [p.manager_id for p in until.picks] == ["m2", "m3", "m4", "m4", "m3", "m2"]

    def test_back_to_back_picks_have_no_gap(self) -> None:
        engine = DraftEngine(make_context(teams=4, rounds=3))
        picks_through(engine, 4)  # m4 picked #4 and is on the clock again at #5
        until = engine.picks_until_next_turn("m4")
        assert until.next_pick_no == 5
        assert until.picks == ()

    def test_traded_pick_counts_for_the_new_owner(self) -> None:
        traded = (TradedPick(round=2, original_manager_id="m2", owner_manager_id="m1"),)
        engine = DraftEngine(make_context(teams=4, rounds=3, traded=traded))
        picks_through(engine, 1)
        until = engine.picks_until_next_turn("m1")
        assert until.next_pick_no == 7  # m2's round-2 pick now belongs to m1
        assert [p.manager_id for p in until.picks] == ["m2", "m3", "m4", "m4", "m3"]

    def test_manager_with_no_picks_left(self) -> None:
        engine = DraftEngine(make_context(teams=2, rounds=2))
        picks_through(engine, 3)  # order m1 m2 m2 m1: m2 is done after #3
        until = engine.picks_until_next_turn("m2")
        assert until.next_pick_no is None
        assert [p.pick_no for p in until.picks] == [4]

    def test_unknown_manager(self) -> None:
        engine = DraftEngine(make_context())
        with pytest.raises(KeyError):
            engine.picks_until_next_turn("nobody")

    def test_turns_for_every_manager(self) -> None:
        engine = DraftEngine(make_context(teams=4, rounds=3))
        picks_through(engine, 2)
        turns = {t.manager_id: (t.next_pick_no, t.picks_before) for t in engine.snapshot().turns}
        assert turns == {"m3": (3, 0), "m4": (4, 1), "m2": (7, 4), "m1": (8, 5)}

    def test_turns_when_draft_is_over(self) -> None:
        engine = DraftEngine(make_context(teams=2, rounds=1))
        picks_through(engine, 2)
        assert all(t.next_pick_no is None for t in engine.snapshot().turns)
        assert engine.is_complete()


# ------------------------------------------------------------------- pick events


class TestPickEvents:
    def test_picks_fill_rosters(self) -> None:
        ctx = make_context(
            teams=2, rounds=3, lineup=[RosterSlot.QB, RosterSlot.RB, RosterSlot.BENCH]
        )
        engine = DraftEngine(ctx)
        engine.apply(PickMade(pick=make_pick(ctx, 1, make_player("a", Position.QB))))
        engine.apply(PickMade(pick=make_pick(ctx, 4, make_player("b", Position.RB))))
        team = engine.team("m1")
        assert [e.player.platform_id for e in team.entries] == ["a", "b"]
        assert team.position_counts == {Position.QB: 1, Position.RB: 1}
        assert team.open_slots == {RosterSlot.BENCH: 1}
        assert team.open_starters == 0
        assert team.roster_spots_left == 1
        assert team.budget_left is None

    def test_out_of_order_pick_leaves_a_hole_on_the_clock(self) -> None:
        engine = DraftEngine(make_context(teams=3, rounds=2))
        engine.apply(PickMade(pick=make_pick(engine.context, 2, "x")))
        clock = engine.on_the_clock()
        assert clock is not None
        assert clock.pick_no == 1

    def test_same_pick_twice_is_a_no_op(self) -> None:
        engine = DraftEngine(make_context())
        pick = make_pick(engine.context, 1, "a")
        assert engine.apply(PickMade(pick=pick))
        version = engine.version
        assert not engine.apply(PickMade(pick=pick))
        assert engine.version == version

    def test_changed_pick_is_replaced_and_noted(self) -> None:
        engine = DraftEngine(make_context())
        engine.apply(PickMade(pick=make_pick(engine.context, 1, "a")))
        assert engine.apply(PickMade(pick=make_pick(engine.context, 1, "b")))
        assert [p.player.platform_id for p in engine.picks] == ["b"]
        assert "changed from" in engine.snapshot().anomalies[0]

    def test_player_drafted_twice_is_noted(self) -> None:
        engine = DraftEngine(make_context())
        engine.apply(PickMade(pick=make_pick(engine.context, 1, "a")))
        engine.apply(PickMade(pick=make_pick(engine.context, 2, "a")))
        assert "drafted twice" in engine.snapshot().anomalies[0]
        assert len(engine.picks) == 2

    def test_pick_past_the_board_is_ignored(self) -> None:
        engine = DraftEngine(make_context(teams=2, rounds=1))
        pick = make_pick(make_context(teams=2, rounds=2), 3, "a")
        assert not engine.apply(PickMade(pick=pick))
        assert engine.picks == []
        assert "past the last pick" in engine.snapshot().anomalies[0]

    def test_pick_for_another_draft_is_ignored(self) -> None:
        engine = DraftEngine(make_context())
        other = make_context(draft_id="other")
        assert not engine.apply(PickMade(pick=make_pick(other, 1, "a")))
        assert engine.picks == []

    def test_anomalies_are_capped(self) -> None:
        engine = DraftEngine(make_context(teams=2, rounds=1))
        far = make_context(teams=4, rounds=100)
        for n in range(3, 3 + DraftEngine.MAX_ANOMALIES + 20):
            engine.apply(PickMade(pick=make_pick(far, n, "a")))
        assert len(engine.snapshot().anomalies) == DraftEngine.MAX_ANOMALIES

    def test_undo_drops_later_picks(self) -> None:
        engine = DraftEngine(make_context(teams=3, rounds=2))
        picks_through(engine, 5)
        assert engine.apply(PicksInvalidated(from_pick_no=4))
        assert [p.pick_no for p in engine.picks] == [1, 2, 3]
        clock = engine.on_the_clock()
        assert clock is not None
        assert clock.pick_no == 4
        assert not engine.apply(PicksInvalidated(from_pick_no=10))

    def test_undo_then_redo_with_another_player(self) -> None:
        engine = DraftEngine(make_context(teams=3, rounds=2), player_pool=[make_player("p3")])
        picks_through(engine, 3)
        assert engine.available_players() == []
        engine.apply(PicksInvalidated(from_pick_no=3))
        assert [p.platform_id for p in engine.available_players()] == ["p3"]
        engine.apply(PickMade(pick=make_pick(engine.context, 3, "other")))
        assert [p.platform_id for p in engine.available_players()] == ["p3"]


# ------------------------------------------------------------- other events


class TestOtherEvents:
    def test_status_changes(self) -> None:
        engine = DraftEngine(make_context(status=DraftStatus.PRE_DRAFT))
        assert engine.apply(
            StatusChanged(previous=DraftStatus.PRE_DRAFT, current=DraftStatus.DRAFTING)
        )
        assert engine.status is DraftStatus.DRAFTING
        assert not engine.apply(
            StatusChanged(previous=DraftStatus.PRE_DRAFT, current=DraftStatus.DRAFTING)
        )
        engine.apply(StatusChanged(previous=DraftStatus.DRAFTING, current=DraftStatus.COMPLETE))
        assert engine.is_complete()

    def test_stale_flag(self) -> None:
        engine = DraftEngine(make_context())
        assert engine.apply(SourceDegraded(consecutive_failures=2, message="down"))
        assert engine.stale
        assert not engine.apply(SourceDegraded(consecutive_failures=3, message="down"))
        assert engine.apply(SourceRecovered())
        assert not engine.stale
        assert not engine.apply(SourceRecovered())

    def test_context_reload_applies_a_trade_mid_draft(self) -> None:
        ctx = make_context(teams=3, rounds=2)
        engine = DraftEngine(ctx)
        picks_through(engine, 2)
        traded = (TradedPick(round=2, original_manager_id="m3", owner_manager_id="m1"),)
        assert engine.apply(ContextLoaded(context=ctx.model_copy(update={"traded_picks": traded})))
        assert order(engine) == ["m3", "m1", "m2", "m1"]
        assert not engine.apply(ContextLoaded(context=engine.context))

    def test_context_reload_updates_status(self) -> None:
        ctx = make_context(status=DraftStatus.PAUSED)
        engine = DraftEngine(ctx)
        engine.apply(ContextLoaded(context=ctx.model_copy(update={"status": DraftStatus.DRAFTING})))
        assert engine.status is DraftStatus.DRAFTING

    def test_context_for_another_draft_is_rejected(self) -> None:
        engine = DraftEngine(make_context())
        with pytest.raises(ValueError, match="sent to engine"):
            engine.apply(ContextLoaded(context=make_context(draft_id="other")))

    def test_apply_all_counts_changes(self) -> None:
        engine = DraftEngine(make_context())
        pick = make_pick(engine.context, 1, "a")
        assert engine.apply_all([PickMade(pick=pick), PickMade(pick=pick), SourceRecovered()]) == 1


# ---------------------------------------------------------------- player pool


class TestAvailablePlayers:
    def test_pool_order_and_drafted_players_removed(self) -> None:
        pool = [make_player(str(i)) for i in range(5)]
        engine = DraftEngine(make_context(), player_pool=pool)
        engine.apply(PickMade(pick=make_pick(engine.context, 1, pool[2])))
        assert [p.platform_id for p in engine.available_players()] == ["0", "1", "3", "4"]

    def test_duplicate_pool_entries_are_ignored(self) -> None:
        engine = DraftEngine(make_context(), player_pool=[make_player("a"), make_player("a")])
        assert len(engine.available_players()) == 1

    def test_drafted_player_outside_the_pool_is_fine(self) -> None:
        engine = DraftEngine(make_context(), player_pool=[make_player("a")])
        engine.apply(PickMade(pick=make_pick(engine.context, 1, "zzz")))
        assert [p.platform_id for p in engine.available_players()] == ["a"]


# -------------------------------------------------------------------- keepers


class TestKeepers:
    def test_keeper_without_round_sits_on_roster_and_leaves_pool(self) -> None:
        pool = [make_player("k1", Position.WR), make_player("x")]
        ctx = make_context(keepers=(Keeper(manager_id="m2", player_platform_id="k1"),))
        engine = DraftEngine(ctx, player_pool=pool)
        assert [p.platform_id for p in engine.available_players()] == ["x"]
        team = engine.team("m2")
        assert team.entries[0].is_keeper
        assert team.entries[0].pick_no is None
        assert team.position_counts == {Position.WR: 1}
        assert order(engine) == ["m1", "m2", "m3", "m4"] + ["m4", "m3", "m2", "m1"] * 1 + [
            "m1", "m2", "m3", "m4",
        ]  # fmt: skip

    def test_keeper_with_round_occupies_that_pick(self) -> None:
        # m2 keeps a player in round 2: pick #7 in a 4-team snake.
        ctx = make_context(keepers=(Keeper(manager_id="m2", player_platform_id="k1", round=2),))
        engine = DraftEngine(ctx, player_pool=[make_player("k1")])
        assert 7 not in [u.pick_no for u in engine.remaining_picks()]
        assert engine.picks_until_next_turn("m2").next_pick_no == 2
        picks_through(engine, 2)
        assert engine.picks_until_next_turn("m2").next_pick_no == 10
        assert engine.available_players() == []
        assert engine.snapshot().picks_left == 9

    def test_keeper_pick_on_the_board_is_not_double_counted(self) -> None:
        ctx = make_context(keepers=(Keeper(manager_id="m2", player_platform_id="k1", round=2),))
        engine = DraftEngine(ctx, player_pool=[make_player("k1")])
        engine.apply(PickMade(pick=make_pick(ctx, 7, make_player("k1"), is_keeper=True)))
        team = engine.team("m2")
        assert len(team.entries) == 1
        assert team.entries[0].pick_no == 7
        assert team.entries[0].is_keeper

    def test_keeper_round_traded_away_falls_back_to_roster(self) -> None:
        traded = (TradedPick(round=2, original_manager_id="m2", owner_manager_id="m1"),)
        keeper = Keeper(manager_id="m2", player_platform_id="k1", round=2)
        engine = DraftEngine(make_context(traded=traded, keepers=(keeper,)))
        assert len(list(engine.remaining_picks())) == 12
        assert engine.team("m2").entries[0].player.player_key == "sleeper:k1"

    def test_keeper_round_past_the_draft_or_unknown_manager(self) -> None:
        keepers = (
            Keeper(manager_id="m1", player_platform_id="a", round=9),
            Keeper(manager_id="ghost", player_platform_id="b", round=1),
        )
        engine = DraftEngine(make_context(keepers=keepers))
        assert len(list(engine.remaining_picks())) == 12
        assert {p for p in engine.taken_player_keys()} == {"sleeper:a", "sleeper:b"}

    def test_two_keepers_same_round(self) -> None:
        keepers = (
            Keeper(manager_id="m1", player_platform_id="a", round=1),
            Keeper(manager_id="m1", player_platform_id="b", round=1),
        )
        engine = DraftEngine(make_context(keepers=keepers))
        assert len(list(engine.remaining_picks())) == 11
        assert len(engine.team("m1").entries) == 2

    def test_keeper_in_auction_stays_on_roster(self) -> None:
        keeper = Keeper(manager_id="m1", player_platform_id="a", round=1)
        engine = DraftEngine(make_context(draft_type=DraftType.AUCTION, keepers=(keeper,)))
        assert engine.team("m1").roster_spots_left == 2


# -------------------------------------------------------------------- auction


class TestAuction:
    def test_budgets_and_max_bid(self) -> None:
        ctx = make_context(teams=2, rounds=3, draft_type=DraftType.AUCTION, budget=100)
        engine = DraftEngine(ctx)
        engine.apply(PickMade(pick=make_pick(ctx, 1, "a", manager_id="m1", amount=60)))
        engine.apply(PickMade(pick=make_pick(ctx, 2, "b", manager_id="m2", amount=5)))
        m1 = engine.team("m1")
        assert (m1.budget_spent, m1.budget_left, m1.roster_spots_left, m1.max_bid) == (
            60,
            40,
            2,
            39,
        )
        m2 = engine.team("m2")
        assert (m2.budget_left, m2.max_bid) == (95, 94)

    def test_full_roster_has_zero_max_bid_and_draft_completes(self) -> None:
        ctx = make_context(teams=1, rounds=2, draft_type=DraftType.AUCTION, budget=10)
        engine = DraftEngine(ctx)
        engine.apply(PickMade(pick=make_pick(ctx, 1, "a", manager_id="m1", amount=3)))
        assert not engine.is_complete()
        engine.apply(PickMade(pick=make_pick(ctx, 2, "b", manager_id="m1", amount=7)))
        team = engine.team("m1")
        assert (team.budget_left, team.max_bid) == (0, 0)
        assert engine.is_complete()

    def test_no_pick_order(self) -> None:
        engine = DraftEngine(make_context(draft_type=DraftType.AUCTION))
        snap = engine.snapshot()
        assert snap.on_the_clock is None
        assert snap.picks_left is None
        assert all(t.picks_before is None for t in snap.turns)

    def test_missing_price_counts_as_zero(self) -> None:
        ctx = make_context(teams=1, rounds=2, draft_type=DraftType.AUCTION, budget=10)
        engine = DraftEngine(ctx)
        engine.apply(PickMade(pick=make_pick(ctx, 1, "a", manager_id="m1")))
        assert engine.team("m1").budget_left == 10


# ------------------------------------------------------------------- snapshot


class TestSnapshot:
    def test_snapshot_serializes_to_camel_case(self) -> None:
        ctx = make_context(lineup=STANDARD_LINEUP, rounds=15)
        engine = DraftEngine(ctx)
        picks_through(engine, 3)
        data = json.loads(engine.snapshot().model_dump_json())
        assert data["picksMade"] == 3
        assert data["picksLeft"] == 57
        assert data["onTheClock"]["managerId"] == "m4"
        assert data["teams"][0]["openStarters"] == 8
        assert data["turns"][0]["picksBefore"] is not None

    def test_version_increases_only_on_change(self) -> None:
        engine = DraftEngine(make_context())
        assert engine.snapshot().version == 0
        picks_through(engine, 2)
        assert engine.snapshot().version == 2

    def test_team_lookup_unknown(self) -> None:
        with pytest.raises(KeyError):
            DraftEngine(make_context()).team("ghost")

    def test_complete_board(self) -> None:
        engine = DraftEngine(make_context(teams=2, rounds=2))
        picks_through(engine, 4)
        snap = engine.snapshot()
        assert snap.on_the_clock is None
        assert snap.picks_left == 0
        assert engine.is_complete()


# ---------------------------------------------------------- review follow-ups


class TestKeeperReservations:
    def keeper_engine(self) -> DraftEngine:
        ctx = make_context(keepers=(Keeper(manager_id="m1", player_platform_id="K1", round=1),))
        return DraftEngine(ctx, player_pool=[make_player("K1"), make_player("p2")])

    def test_reserved_pick_filled_by_someone_else_keeps_the_keeper(self) -> None:
        engine = self.keeper_engine()
        engine.apply(PickMade(pick=make_pick(engine.context, 1, make_player("p2"))))
        assert engine.available_players() == []
        assert {e.player.platform_id for e in engine.team("m1").entries} == {"K1", "p2"}
        assert "expected to be keeper K1" in engine.snapshot().anomalies[0]

    def test_reservation_released_when_keeper_lands_elsewhere(self) -> None:
        engine = self.keeper_engine()
        clock = engine.on_the_clock()
        assert clock is not None
        assert clock.pick_no == 2  # pick 1 reserved for the keeper
        engine.apply(PickMade(pick=make_pick(engine.context, 8, make_player("K1"), is_keeper=True)))
        clock = engine.on_the_clock()
        assert clock is not None
        assert clock.pick_no == 1
        assert engine.picks_until_next_turn("m1").next_pick_no == 1
        assert len(engine.team("m1").entries) == 1


class TestReviewEdgeCases:
    def test_stale_context_cannot_move_status_backwards(self) -> None:
        ctx = make_context(status=DraftStatus.DRAFTING)
        engine = DraftEngine(ctx)
        engine.apply(StatusChanged(previous=DraftStatus.DRAFTING, current=DraftStatus.COMPLETE))
        assert not engine.apply(ContextLoaded(context=ctx))
        assert engine.status is DraftStatus.COMPLETE

    def test_status_changed_can_still_reopen(self) -> None:
        engine = DraftEngine(make_context(status=DraftStatus.COMPLETE))
        engine.apply(StatusChanged(previous=DraftStatus.COMPLETE, current=DraftStatus.DRAFTING))
        assert engine.status is DraftStatus.DRAFTING

    def test_pick_by_unknown_team_is_noted(self) -> None:
        base = make_context()
        engine = DraftEngine(base)
        bigger = make_context(teams=5)
        engine.apply(PickMade(pick=make_pick(bigger, 1, "a", manager_id="m5")))
        assert "unknown team 'm5'" in engine.snapshot().anomalies[0]

    def test_shrinking_board_drops_picks_past_it(self) -> None:
        ctx = make_context(teams=2, rounds=3)
        engine = DraftEngine(ctx)
        picks_through(engine, 6)
        smaller = make_context(teams=2, rounds=2)
        engine.apply(ContextLoaded(context=smaller))
        assert [p.pick_no for p in engine.picks] == [1, 2, 3, 4]
        assert "board shrank" in engine.snapshot().anomalies[0]


class TestCopy:
    """A copy is what another thread reads while the original keeps applying events."""

    def test_a_copy_is_the_same_draft(self) -> None:
        keeper = Keeper(manager_id="m2", player_platform_id="k1", round=2)
        engine = DraftEngine(make_context(teams=3, rounds=4, keepers=(keeper,)))
        picks_through(engine, 4)
        engine.apply(SourceDegraded(consecutive_failures=2, message="down"))
        twin = engine.copy()
        assert twin.snapshot() == engine.snapshot()
        assert twin.version == engine.version
        assert twin.stale
        assert order(twin) == order(engine)

    def test_changes_to_one_do_not_reach_the_other(self) -> None:
        engine = DraftEngine(make_context(teams=3, rounds=4))
        picks_through(engine, 4)
        twin = engine.copy()
        before = twin.snapshot()

        picks_through(engine, 7, start=5)
        engine.apply(PicksInvalidated(from_pick_no=2))
        engine.apply(StatusChanged(previous=DraftStatus.DRAFTING, current=DraftStatus.PAUSED))
        assert twin.snapshot() == before
        assert [p.pick_no for p in twin.picks] == [1, 2, 3, 4]

        # And the other way round.
        after = engine.snapshot()
        picks_through(twin, 6, start=5)
        twin.apply(ContextLoaded(context=make_context(teams=3, rounds=5)))
        assert engine.snapshot() == after

    def test_keeper_reservations_and_anomalies_are_copied_not_shared(self) -> None:
        keeper = Keeper(manager_id="m1", player_platform_id="K1", round=1)
        engine = DraftEngine(
            make_context(keepers=(keeper,)), player_pool=[make_player("K1"), make_player("p2")]
        )
        twin = engine.copy()
        # Someone else lands on the keeper's reserved pick, in the copy only.
        twin.apply(PickMade(pick=make_pick(twin.context, 1, make_player("p2"))))
        assert twin.snapshot().anomalies
        assert engine.snapshot().anomalies == ()
        clock = engine.on_the_clock()
        assert clock is not None
        assert clock.pick_no == 2  # pick 1 is still reserved in the original

    def test_a_copy_keeps_working_as_an_engine(self) -> None:
        engine = DraftEngine(make_context(teams=2, rounds=2))
        twin = engine.copy()
        picks_through(twin, 4)
        assert twin.is_complete()
        assert not engine.picks


def test_status_rank_covers_every_status() -> None:
    from ontheclock.engine.state import _STATUS_RANK

    assert set(_STATUS_RANK) == set(DraftStatus)


# ------------------------------------------ edges that mutation testing found unchecked


class TestMutationEdges:
    def test_a_reloaded_pre_draft_context_cannot_undo_a_started_draft(self) -> None:
        engine = DraftEngine(make_context(status=DraftStatus.PRE_DRAFT))
        engine.apply(StatusChanged(previous=DraftStatus.PRE_DRAFT, current=DraftStatus.DRAFTING))
        assert not engine.apply(ContextLoaded(context=make_context(status=DraftStatus.PRE_DRAFT)))
        assert engine.status is DraftStatus.DRAFTING

    def test_a_keeper_in_the_last_round_occupies_that_pick(self) -> None:
        # m1 keeps a player in round 3 of a 4-team, 3-round snake: pick #9.
        keeper = Keeper(manager_id="m1", player_platform_id="k1", round=3)
        engine = DraftEngine(make_context(keepers=(keeper,)))
        assert 9 not in [u.pick_no for u in engine.remaining_picks()]
        assert engine.snapshot().picks_left == 11

    def test_a_snake_draft_without_its_order_is_not_complete(self) -> None:
        engine = DraftEngine(make_context(slot_to_manager_id={}))
        assert not engine.is_complete()

    def test_the_auction_block_is_not_a_board_change(self) -> None:
        engine = DraftEngine(make_context(draft_type=DraftType.AUCTION))
        assert not engine.apply(AuctionBlockChanged(block=None, at=None))
        assert engine.snapshot().version == 0

    def test_a_snake_draft_with_a_budget_set_still_shows_no_money(self) -> None:
        ctx = make_context()
        ctx = ctx.model_copy(
            update={"settings": ctx.settings.model_copy(update={"auction_budget": 200})}
        )
        team = DraftEngine(ctx).team("m1")
        assert (team.budget_spent, team.budget_left, team.max_bid) == (None, None, None)

    def test_the_last_open_spot_can_take_all_the_money_left(self) -> None:
        ctx = make_context(teams=1, rounds=2, draft_type=DraftType.AUCTION, budget=10)
        engine = DraftEngine(ctx)
        engine.apply(PickMade(pick=make_pick(ctx, 1, "a", manager_id="m1", amount=3)))
        team = engine.team("m1")
        assert (team.roster_spots_left, team.budget_left, team.max_bid) == (1, 7, 7)

    def test_a_full_roster_bids_nothing_even_with_money_left(self) -> None:
        ctx = make_context(teams=1, rounds=2, draft_type=DraftType.AUCTION, budget=10)
        engine = DraftEngine(ctx)
        engine.apply(PickMade(pick=make_pick(ctx, 1, "a", manager_id="m1", amount=3)))
        engine.apply(PickMade(pick=make_pick(ctx, 2, "b", manager_id="m1", amount=2)))
        team = engine.team("m1")
        assert (team.roster_spots_left, team.budget_left, team.max_bid) == (0, 5, 0)

    def test_less_money_than_open_spots_bids_nothing(self) -> None:
        ctx = make_context(teams=1, rounds=3, draft_type=DraftType.AUCTION, budget=10)
        engine = DraftEngine(ctx)
        engine.apply(PickMade(pick=make_pick(ctx, 1, "a", manager_id="m1", amount=10)))
        team = engine.team("m1")
        assert (team.roster_spots_left, team.budget_left, team.max_bid) == (2, 0, 0)


def test_an_order_missing_a_column_is_no_order() -> None:
    """Found by the fuzz tests: Sleeper can name only some columns (``null`` for a
    roster that is gone). The snapshot raised KeyError looking up the empty column's
    team; now the draft just has no pick order yet."""
    context = make_context(teams=3, rounds=2, slot_to_manager_id={1: "m1", 3: "m3"})
    assert not context.has_pick_order
    engine = DraftEngine(context)
    engine.apply(PickMade(pick=make_pick(context, 1, "p1", manager_id="m1")))
    snapshot = engine.snapshot()
    assert snapshot.on_the_clock is None
    assert snapshot.picks_left is None
    with pytest.raises(ValueError, match="missing a team"):
        context.owner_of_pick(2)  # the empty column
    with pytest.raises(ValueError, match="missing a team"):
        context.picks_owned_by("m1")
