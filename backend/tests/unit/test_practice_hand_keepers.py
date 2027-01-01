"""Entering a draft by hand in a league with kept players and traded picks: the same clock,
teams and advice as a practice draft, undo across a kept pick, and carrying a board on."""

from __future__ import annotations

from datetime import date
from typing import cast

import numpy as np
import pytest

from ontheclock.domain.models import DraftContext, DraftPick, Keeper, TradedPick
from ontheclock.practice.drafts import (
    HandDraft,
    PlayerUnavailableError,
    PracticeDraft,
    PracticeDrafts,
    PracticeError,
    _hand_notes,
)
from ontheclock.practice.league import LeftOut, PracticeSettings, manager_id
from ontheclock.prediction.live import LivePredictor
from ontheclock.sessions import DraftSession
from ontheclock.sessions.advice import AdviceLimits, AdviceService, ProjectionStore
from ontheclock.sessions.predictions import PredictionLimits, PredictionService
from tests.prediction_helpers import follower, make_table
from tests.unit.test_practice_by_hand import board, pinned_seed, same_advice  # noqa: F401
from tests.unit.test_practice_drafts import drafts
from tests.unit.test_practice_follows_advice import projections

QUICK = AdviceLimits(timeout_seconds=30.0)
SETTINGS = PracticeSettings(teams=4, bench=6, slot=2)


async def league_context(held: PracticeDrafts) -> tuple[DraftContext, str]:
    """A four team league: team 1 keeps a player who costs a round 3 pick, team 3 one who
    costs round 9, team 4 one who costs none, and team 3 has team 1's round 2 pick."""
    draft = await held.create(SETTINGS, owner=None, client="seed")
    assert isinstance(draft, PracticeDraft)
    ids = [p.platform_id for p in draft.everyone()]
    context = draft.context.model_copy(
        update={
            "keepers": (
                Keeper(manager_id=manager_id(1), player_platform_id=ids[40], round=3),
                Keeper(manager_id=manager_id(3), player_platform_id=ids[41], round=9),
                Keeper(manager_id=manager_id(4), player_platform_id=ids[42]),
            ),
            "traded_picks": (
                TradedPick(
                    round=2, original_manager_id=manager_id(1), owner_manager_id=manager_id(3)
                ),
            ),
        }
    )
    held.end(draft.draft_id)
    return context, manager_id(2)


async def followed(held: PracticeDrafts, picks: int) -> PracticeDraft:
    """A practice draft of that league with ``picks`` chosen, every seat taking the best."""
    context, me = await league_context(held)
    draft = await held._snake(context, context.manager(me), None, "live", np.random.default_rng(1))
    while sum(not p.is_keeper for p in draft.engine.picks) < picks:
        clock = draft.engine.on_the_clock()
        assert clock is not None
        (best,) = await draft.available(limit=1)
        draft._apply(clock, draft._find(best.player_id))
    return draft


async def carry(
    held: PracticeDrafts, live: PracticeDraft, picks: list[DraftPick] | None = None
) -> HandDraft:
    copy = await held.from_board(
        live.context,
        live.engine.picks if picks is None else picks,
        live.me.platform_id,
        owner=None,
        client="c",
    )
    assert isinstance(copy, HandDraft)
    return copy


async def take(draft: HandDraft) -> None:
    (best,) = await draft.available(limit=1)
    await draft.pick(best.player_id, expected=draft.engine.current_pick_no())


def owners(draft: HandDraft | PracticeDraft) -> dict[int, str]:
    return {u.pick_no: u.manager_id for u in draft.engine.remaining_picks()}


async def test_a_carried_keeper_draft_keeps_players_and_traded_picks() -> None:
    held = drafts()
    live = await followed(held, picks=16)  # round 5, the round 3 keeper behind
    copy = await carry(held, live)
    assert board(copy) == board(live)
    assert copy.engine.on_the_clock() == live.engine.on_the_clock()
    assert owners(copy) == owners(live)
    view = await copy.view()
    assert len(view.entered) == 16  # the kept ones are not picks the person entered
    assert view.picks_made == 18  # both keepers that cost a pick are on the board
    left = {p.player_id for p in await copy.available(limit=300)}
    kept = {k.player_platform_id for k in live.context.keepers}
    assert not kept & left
    assert any("3 kept players" in n for n in view.notes)


async def test_keeper_picks_listed_ahead_are_not_a_gap() -> None:
    held = drafts()
    live = await followed(held, picks=2)
    # ESPN lists a kept player at his later pick, with no keeper list in the context.
    context = live.context.model_copy(update={"keepers": ()})
    copy = await held.from_board(
        context, live.engine.picks, live.me.platform_id, owner=None, client="c"
    )
    assert isinstance(copy, HandDraft)
    assert board(copy) == board(live)
    assert len((await copy.view()).entered) == 2


async def test_undo_steps_over_a_kept_pick() -> None:
    held = drafts()
    live = await followed(held, picks=0)
    copy = await carry(held, live)
    keeper_pick = next(p.pick_no for p in copy.engine.picks if p.is_keeper)
    while (copy.engine.current_pick_no() or 0) < keeper_pick + 2:
        await take(copy)
    entered = len((await copy.view()).entered)
    for back in range(1, 4):
        view = await copy.undo(expected=len(copy.engine.picks))
        assert len(view.entered) == entered - back
        assert sum(p.is_keeper for p in copy.engine.picks) == 2  # they stay
    assert view.clock is not None
    assert view.clock.pick_no == copy.engine.current_pick_no()
    assert view.clock.pick_no < keeper_pick
    while view.entered:
        view = await copy.undo()
    assert not view.can_undo


async def test_a_kept_player_cant_be_entered_and_a_whole_board_fills() -> None:
    held = drafts()
    live = await followed(held, picks=0)
    copy = await carry(held, live)
    kept = live.context.keepers[0].player_platform_id
    with pytest.raises(PlayerUnavailableError, match="already taken"):
        await copy.pick(kept)
    total = copy.context.settings.total_picks
    await copy.enter(["unlisted"] * (total - 2))
    assert copy.engine.is_complete()
    assert copy.engine.current_pick_no() is None


async def test_by_hand_and_practice_give_the_same_advice_at_three_points(
    pinned_seed: None,  # noqa: F811
) -> None:
    table = make_table(300, key="2027/ppr")
    odds = PredictionService(
        lambda _c: LivePredictor(follower(6.0), table, runs=50, max_rounds=None, team_range=None),
        PredictionLimits(runs=50, workers=1),
    )

    async def fetch(_season: str) -> list:  # type: ignore[type-arg]
        return projections()

    advice = AdviceService(
        ProjectionStore(fetch, QUICK), odds, QUICK, today=lambda: date(2027, 9, 5)
    )
    held = PracticeDrafts(
        odds, None, season=lambda: "2027", seed=3, extra_players=advice.projected_players
    )
    try:
        for picks in (0, 5, 17):
            live = await followed(held, picks=picks)
            copy = await carry(held, live)
            assert copy.engine.on_the_clock() == live.engine.on_the_clock()
            me = live.me.platform_id
            mine = await advice.advice(cast(DraftSession, live), me)
            theirs = await advice.advice(cast(DraftSession, copy), me)
            same_advice(mine, theirs)
    finally:
        await advice.close()
        await odds.close()


async def test_a_list_kept_from_before_may_name_a_kept_player() -> None:
    held = drafts()
    live = await followed(held, picks=0)
    copy = await carry(held, live)
    ids = copy.kept_ids()
    assert ids == {k.player_platform_id for k in live.context.keepers}


async def test_a_board_with_a_gap_is_still_refused() -> None:
    held = drafts()
    live = await followed(held, picks=6)
    gap = [p for p in live.engine.picks if p.pick_no != 2]
    with pytest.raises(PracticeError, match="gaps"):
        await carry(held, live, gap)


def test_the_notes_say_only_what_is_left_out() -> None:
    (only,) = _hand_notes(LeftOut(), 0, carried=False)
    assert "every team's pick" in only
    assert "couldn't read 2" in " ".join(_hand_notes(LeftOut(unread_keepers=2), 1, carried=False))
    assert "found no kept players" in " ".join(
        _hand_notes(LeftOut(keeper_league=True), 0, carried=False)
    )
    assert "not used" in " ".join(_hand_notes(LeftOut(traded_picks=True), 0, carried=False))
