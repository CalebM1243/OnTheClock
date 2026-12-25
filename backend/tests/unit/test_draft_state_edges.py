"""Turn order and money: mistakes in the draft's state that no other test noticed.

Found by breaking the engine on purpose (24 December 2026) and looking at which breaks
every test let through.
"""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from ontheclock.domain import (
    DraftStatus,
    DraftType,
    Keeper,
    LeagueKind,
    RosterRequirements,
    RosterSlot,
    TradedPick,
)
from ontheclock.domain.enums import DynastyDraftKind
from ontheclock.domain.events import ContextLoaded, PickMade, StatusChanged
from ontheclock.domain.models import SeasonSettings
from ontheclock.engine import DraftEngine
from tests.factories import make_context, make_pick


def an_auction() -> DraftEngine:
    return DraftEngine(make_context(teams=2, rounds=2, draft_type=DraftType.AUCTION))


class TestAuctionSales:
    """An auction has no last pick number: a sale re-opened and sold again takes a new one."""

    def test_a_sale_past_the_number_of_roster_spots_still_counts(self) -> None:
        engine = an_auction()
        assert engine.apply(
            PickMade(pick=make_pick(engine.context, 5, "late", manager_id="m1", amount=40))
        )
        team = engine.team("m1")
        assert (team.budget_spent, team.budget_left, team.max_bid) == (40, 160, 160)
        assert "sleeper:late" in engine.taken_player_keys()
        assert engine.snapshot().anomalies == ()

    def test_a_reread_of_the_league_keeps_every_sale(self) -> None:
        engine = an_auction()
        for pick_no in (1, 5):
            sale = make_pick(engine.context, pick_no, f"p{pick_no}", manager_id="m2", amount=30)
            assert engine.apply(PickMade(pick=sale))
        reread = make_context(
            teams=2, rounds=2, draft_type=DraftType.AUCTION, season="2028"
        )  # anything that makes it a different context
        assert engine.apply(ContextLoaded(context=reread))
        assert [p.pick_no for p in engine.picks] == [1, 5]
        assert engine.team("m2").budget_left == 140
        assert engine.snapshot().anomalies == ()

    def test_an_auction_never_says_how_many_picks_are_left(self) -> None:
        # Its columns name the teams, so only the draft type tells it from a snake draft.
        engine = an_auction()
        snapshot = engine.snapshot()
        assert snapshot.picks_left is None
        assert snapshot.on_the_clock is None


class TestNothingToReport:
    """The notes under a draft are for things that don't add up. A usual draft has none."""

    def test_a_keeper_taken_at_his_own_pick_is_no_surprise(self) -> None:
        keeper = Keeper(manager_id="m1", player_platform_id="kept", round=2)
        engine = DraftEngine(make_context(keepers=(keeper,)))
        engine.apply(PickMade(pick=make_pick(engine.context, 8, "kept", is_keeper=True)))
        assert engine.snapshot().anomalies == ()

    def test_a_pick_sent_again_with_more_detail_is_no_change_of_player(self) -> None:
        engine = DraftEngine(make_context())
        engine.apply(PickMade(pick=make_pick(engine.context, 1, "a")))
        assert engine.apply(PickMade(pick=make_pick(engine.context, 1, "a", is_keeper=True)))
        assert engine.snapshot().anomalies == ()
        assert engine.team("m1").entries[0].is_keeper

    def test_a_pick_of_another_draft_is_refused_and_said(self) -> None:
        engine = DraftEngine(make_context())
        other = make_context(draft_id="another")
        assert not engine.apply(PickMade(pick=make_pick(other, 1, "a")))
        assert engine.picks == []
        assert "for draft another" in engine.snapshot().anomalies[0]


def test_a_reread_that_says_paused_pauses_a_draft_the_feed_thought_running() -> None:
    paused = make_context(status=DraftStatus.PAUSED)
    engine = DraftEngine(paused)
    engine.apply(StatusChanged(previous=DraftStatus.PAUSED, current=DraftStatus.DRAFTING))
    assert engine.apply(ContextLoaded(context=paused))
    assert engine.status is DraftStatus.PAUSED


class TestPickOwnersNeedTheWholeOrder:
    def test_a_missing_column_is_refused_even_where_the_answer_could_be_guessed(self) -> None:
        context = make_context(teams=3, rounds=2, slot_to_manager_id={1: "m1", 3: "m3"})
        with pytest.raises(ValueError, match="missing a team"):
            context.pick_no_at(1, 1)
        with pytest.raises(ValueError, match="missing a team for some"):
            context.picks_owned_by("m1")

    def test_an_auction_has_no_pick_numbers_to_give(self) -> None:
        context = make_context(draft_type=DraftType.AUCTION)
        with pytest.raises(ValueError, match="auction drafts have no pick order"):
            context.pick_no_at(1, 1)
        with pytest.raises(ValueError, match="auction drafts have no pick order"):
            context.picks_owned_by("m1")


@pytest.mark.parametrize(
    ("original", "owner"), [("nobody", "m1"), ("m1", "nobody"), ("nobody", "nobody")]
)
def test_a_trade_with_a_team_not_in_the_league_is_refused(original: str, owner: str) -> None:
    trade = TradedPick(round=1, original_manager_id=original, owner_manager_id=owner)
    with pytest.raises(ValidationError, match="traded pick references unknown manager"):
        make_context(traded=(trade,))


def test_a_mock_with_no_bench_listed_gets_one_for_each_round_past_the_starters() -> None:
    starters = RosterRequirements(slots={RosterSlot.QB: 1, RosterSlot.RB: 2})
    assert starters.for_rounds(8).slots == {
        RosterSlot.QB: 1,
        RosterSlot.RB: 2,
        RosterSlot.BENCH: 5,
    }
    some = RosterRequirements(slots={RosterSlot.QB: 1, RosterSlot.BENCH: 2})
    assert some.for_rounds(4).slots == {RosterSlot.QB: 1, RosterSlot.BENCH: 3}


def test_a_dynasty_draft_long_enough_for_the_starters_is_a_startup() -> None:
    lineup = [RosterSlot.QB, RosterSlot.RB, RosterSlot.WR]
    kinds = [
        make_context(rounds=rounds, lineup=lineup, league_kind=LeagueKind.DYNASTY).dynasty_kind
        for rounds in (2, 3)
    ]
    assert kinds == [DynastyDraftKind.ROOKIE, DynastyDraftKind.STARTUP]


def test_a_playoff_round_may_last_four_weeks_and_no_more() -> None:
    assert SeasonSettings(regular_weeks=14, playoff_teams=2, round_weeks=(4,)).weeks == 18
    with pytest.raises(ValidationError, match="1 to 4 weeks"):
        SeasonSettings(regular_weeks=10, playoff_teams=2, round_weeks=(5,))
