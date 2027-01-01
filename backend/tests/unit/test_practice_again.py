"""Going back to one of the person's picks in a finished draft."""

from __future__ import annotations

import pytest

from ontheclock.practice.drafts import (
    HandDraftsOpenError,
    PracticeDraft,
    PracticeDrafts,
    PracticeError,
    PracticeLimits,
)
from ontheclock.practice.league import PracticeSettings
from tests.unit.test_practice_drafts import SETTINGS, drafts, take_best

CLIENT = "a"


async def finished(held: PracticeDrafts, settings: PracticeSettings = SETTINGS) -> PracticeDraft:
    draft = await held.create(settings, owner=None, client=CLIENT)
    assert isinstance(draft, PracticeDraft)
    while not draft.complete:
        await take_best(draft)
    return draft


def board(draft: PracticeDraft) -> list[tuple[int, str, str]]:
    return [(p.pick_no, p.manager.platform_id, p.player.platform_id) for p in draft.engine.picks]


async def again(held: PracticeDrafts, draft: PracticeDraft, pick_no: int) -> PracticeDraft:
    return await held.again(draft, pick_no, owner=None, client=CLIENT)


def mine(draft: PracticeDraft) -> list[int]:
    return [no for no, manager, _ in board(draft) if manager == draft.me.platform_id]


@pytest.mark.parametrize("which", [0, 3, -1])
async def test_the_board_before_the_pick_is_the_same(which: int) -> None:
    held = drafts()
    first = await finished(held)
    before = board(first)
    pick_no = mine(first)[which]

    twin = await again(held, first, pick_no)

    assert twin.draft_id != first.draft_id
    assert board(twin) == before[: pick_no - 1]
    view = await twin.view()
    assert view.your_turn
    assert view.clock is not None
    assert view.clock.pick_no == pick_no
    assert view.slot == SETTINGS.slot
    sent = await twin.source.fetch_picks(twin.context)
    assert [p.pick_no for p in sent] == list(range(1, pick_no))
    assert board(first) == before
    assert first.complete
    assert held.get(first.draft_id) is first


async def test_the_same_luck_and_the_same_pick_give_the_same_draft() -> None:
    held = drafts()
    first = await finished(held)
    pick_no = mine(first)[1]
    boards = []
    for _ in range(2):
        twin = await again(held, first, pick_no)
        while not twin.complete:
            await take_best(twin)
        boards.append(board(twin))
    assert boards[0] == boards[1]


async def test_two_picks_in_a_row_can_be_gone_back_to() -> None:
    # Spot 4 of 4 picks twice at the turn.
    held = drafts()
    first = await finished(held, PracticeSettings(teams=4, bench=6, slot=4))
    one, two = mine(first)[:2]
    assert two == one + 1

    twin = await again(held, first, two)

    assert board(twin) == board(first)[: two - 1]
    view = await twin.view()
    assert view.clock is not None
    assert view.clock.pick_no == two
    assert view.can_undo
    back = await twin.undo()
    assert back.clock is not None
    assert back.clock.pick_no == one


async def test_the_new_draft_can_be_gone_back_into_too() -> None:
    held = drafts()
    first = await finished(held)
    twin = await again(held, first, mine(first)[2])
    while not twin.complete:
        await take_best(twin)
    third = await again(held, twin, mine(twin)[0])
    assert board(third) == board(first)[: mine(first)[0] - 1]
    assert held.get(twin.draft_id) is twin


async def test_the_draft_it_came_from_is_never_the_one_that_makes_room() -> None:
    held = drafts()
    first = await finished(held)  # the oldest of this person's two
    other = await held.create(SETTINGS, owner=None, client=CLIENT)

    twin = await again(held, first, mine(first)[0])

    assert held.get(first.draft_id) is first
    assert held.get(other.draft_id) is None
    assert held.get(twin.draft_id) is twin


async def test_a_board_being_entered_by_hand_is_not_ended_for_it() -> None:
    held = drafts()
    first = await finished(held)
    hand = await held.create(
        PracticeSettings(teams=4, bench=6, slot=2, mode="byHand"), owner=None, client=CLIENT
    )
    with pytest.raises(HandDraftsOpenError):
        await again(held, first, mine(first)[0])
    assert held.get(hand.draft_id) is hand
    assert held.get(first.draft_id) is first
    with pytest.raises(PracticeError, match="against computer teams"):
        await held.again(hand, 2, owner=None, client=CLIENT)


async def test_a_full_registry_still_has_room_for_it() -> None:
    held = drafts(limits=PracticeLimits(max_drafts=2))
    first = await finished(held)
    await held.create(SETTINGS, owner=None, client=CLIENT)
    await again(held, first, mine(first)[0])
    assert len(held) == 2


async def test_only_your_own_picks_in_a_finished_draft() -> None:
    held = drafts()
    draft = await held.create(SETTINGS, owner=None, client=CLIENT)
    assert isinstance(draft, PracticeDraft)
    with pytest.raises(PracticeError, match="finish this draft"):
        await again(held, draft, 2)
    while not draft.complete:
        await take_best(draft)
    for pick_no in (1, 999):
        with pytest.raises(PracticeError, match="not one of your picks"):
            await again(held, draft, pick_no)
    assert len(held) == 1


async def test_an_auction_is_not_offered() -> None:
    held = drafts()
    auction = await held.create(
        PracticeSettings(teams=4, bench=6, draft_type="auction"), owner=None, client=CLIENT
    )
    with pytest.raises(PracticeError, match="against computer teams"):
        await held.again(auction, 1, owner=None, client=CLIENT)
