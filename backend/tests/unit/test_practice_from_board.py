"""Going on by hand from a board that is being followed: the same settings, teams, order
and picks, and the same advice, without typing a pick again."""

from __future__ import annotations

from datetime import date
from typing import cast

import pytest

from ontheclock.domain.enums import DraftStatus, Platform
from ontheclock.domain.models import DraftPick, Keeper, PlayerRef, TradedPick
from ontheclock.practice.drafts import (
    HandDraft,
    PracticeDraft,
    PracticeDrafts,
    PracticeError,
    PracticeLimits,
    TooManyPracticeDraftsError,
)
from ontheclock.practice.league import PracticeSettings
from ontheclock.prediction.live import LivePredictor
from ontheclock.sessions import DraftSession
from ontheclock.sessions.advice import AdviceLimits, AdviceService, ProjectionStore
from ontheclock.sessions.predictions import PredictionLimits, PredictionService
from tests.prediction_helpers import follower, make_table
from tests.unit.test_practice_by_hand import board, pinned_seed, same_advice  # noqa: F401
from tests.unit.test_practice_drafts import drafts
from tests.unit.test_practice_follows_advice import projections

QUICK = AdviceLimits(timeout_seconds=30.0)
LIVE = PracticeSettings(teams=4, bench=6, slot=2)


async def live_board(held: PracticeDrafts, picks: int = 9) -> PracticeDraft:
    """A draft with some picks on it, standing in for a followed draft."""
    draft = await held.create(LIVE, owner=None, client="live")
    assert isinstance(draft, PracticeDraft)
    while len(draft.engine.picks) < picks:
        (best,) = await draft.available(limit=1)
        await draft.pick(best.player_id)
    return draft


async def carried(
    held: PracticeDrafts, live: PracticeDraft, picks: list[DraftPick] | None = None
) -> HandDraft:
    return await held.from_board(
        live.context,
        live.engine.picks if picks is None else picks,
        live.me.platform_id,
        owner=None,
        client="c",
    )


async def test_the_copy_has_the_same_picks_teams_order_and_clock() -> None:
    held = drafts()
    live = await live_board(held)
    copy = await carried(held, live)
    assert [p[1:] for p in board(copy)] == [p[1:] for p in board(live)]
    assert copy.context.draft_id != live.context.draft_id
    assert copy.context.draft_id.startswith("practice-")
    assert copy.context.slot_to_manager_id == live.context.slot_to_manager_id
    assert copy.context.settings == live.context.settings
    assert copy.context.status is DraftStatus.DRAFTING
    assert copy.engine.on_the_clock() == live.engine.on_the_clock()
    assert copy.me.platform_id == live.me.platform_id
    view = await copy.view()
    assert view.picks_made == 9
    assert view.can_undo
    assert held.get(live.draft_id) is live  # the followed draft is not touched


async def test_traded_picks_stay_with_their_new_owner() -> None:
    held = drafts()
    live = await live_board(held, picks=2)
    # Team 1's second-round pick belongs to the team in slot 3 (a trade).
    traded = TradedPick(
        round=2,
        original_manager_id=live.context.slot_to_manager_id[1],
        owner_manager_id=live.context.slot_to_manager_id[3],
    )
    context = live.context.model_copy(update={"traded_picks": (traded,)})
    plain = await held.from_board(
        live.context, live.engine.picks[:2], live.me.platform_id, owner=None, client="a"
    )
    moved = await held.from_board(
        context, live.engine.picks[:2], live.me.platform_id, owner=None, client="b"
    )
    assert moved.context.traded_picks == (traded,)
    # Pick 8 (round 2 reversed: slot 4, 3, 2, 1 -> pick 8 is slot 1's) goes to slot 3's team.
    plain_owner = {u.pick_no: u.manager_id for u in plain.engine.remaining_picks()}
    moved_owner = {u.pick_no: u.manager_id for u in moved.engine.remaining_picks()}
    assert plain_owner[8] != moved_owner[8]
    assert moved_owner[8] == live.context.slot_to_manager_id[3]


async def test_a_pick_the_list_doesnt_have_goes_in_as_someone_not_on_it() -> None:
    held = drafts()
    live = await live_board(held, picks=4)
    stranger = PlayerRef(
        platform_id="999999", player_key="sleeper:999999", name="Nobody Known", position=None,
        nfl_team=None,
    )  # fmt: skip
    picks = [*live.engine.picks[:3], live.engine.picks[3].model_copy(update={"player": stranger})]
    copy = await carried(held, live, picks)
    assert (await copy.view()).picks_made == 4  # the count stays right
    assert copy.engine.picks[3].player.player_key == "unlisted:4"
    assert [p.player.platform_id for p in copy.engine.picks[:3]] == [
        p.player.platform_id for p in live.engine.picks[:3]
    ]
    assert (await copy.view()).entered[3] == "unlisted"


async def test_what_cant_be_entered_by_hand_is_refused_and_leaves_nothing() -> None:
    held = drafts(limits=PracticeLimits(per_client=5))
    live = await live_board(held, picks=3)
    count = len(held)
    auction = live.context.model_copy(
        update={
            "settings": live.context.settings.model_copy(
                update={"draft_type": "auction", "auction_budget": 200}
            )
        }
    )
    with pytest.raises(PracticeError, match="only snake"):
        await held.from_board(auction, [], live.me.platform_id, owner=None, client="c")
    kept = Keeper(manager_id=live.me.platform_id, player_platform_id="p001")
    keepers = live.context.model_copy(update={"keepers": (kept,)})
    with pytest.raises(PracticeError, match="keepers"):
        await held.from_board(keepers, [], live.me.platform_id, owner=None, client="c")
    with pytest.raises(PracticeError, match="not in this draft"):
        await held.from_board(live.context, [], "nobody", owner=None, client="c")
    gap = [p for p in live.engine.picks if p.pick_no != 2]
    with pytest.raises(PracticeError, match="gaps"):
        await carried(held, live, gap)
    unordered = live.context.model_copy(update={"slot_to_manager_id": {}})
    with pytest.raises(PracticeError, match="order"):
        await held.from_board(unordered, [], live.me.platform_id, owner=None, client="c")
    assert len(held) == count


async def test_an_ended_draft_has_nothing_left_to_enter() -> None:
    held = drafts()
    live = await live_board(held, picks=0)
    total = live.context.settings.total_picks
    while len(live.engine.picks) < total:
        await live.pick((await live.available(limit=1))[0].player_id)
    with pytest.raises(PracticeError, match="every pick is already in"):
        await carried(held, live)


async def test_a_full_registry_or_other_hand_drafts_make_room_as_for_a_new_by_hand_draft() -> None:
    held = drafts(limits=PracticeLimits(per_client=1, max_drafts=1))
    live = await held.create(LIVE, owner=None, client="other")
    assert isinstance(live, PracticeDraft)
    with pytest.raises(TooManyPracticeDraftsError):
        await carried(held, live)


async def test_a_league_context_from_espn_is_carried_as_a_sleeper_board() -> None:
    held = drafts()
    live = await live_board(held, picks=3)
    espn = live.context.model_copy(update={"platform": Platform.ESPN, "league_id": "424242"})
    copy = await held.from_board(
        espn, live.engine.picks, live.me.platform_id, owner=None, client="c"
    )
    assert copy.context.platform is Platform.SLEEPER
    assert copy.context.league_id is None


async def test_the_first_advice_on_the_copy_equals_the_followed_drafts(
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
        live = await live_board(held, picks=8)
        copy = await carried(held, live)
        me = live.me.platform_id
        mine = await advice.advice(cast(DraftSession, live), me)
        theirs = await advice.advice(cast(DraftSession, copy), me)
        same_advice(mine, theirs)
    finally:
        await advice.close()
        await odds.close()


async def test_a_keeper_pick_on_the_board_is_refused_even_if_the_league_lists_none() -> None:
    held = drafts()
    live = await live_board(held, picks=3)
    picks = [*live.engine.picks[:2], live.engine.picks[2].model_copy(update={"is_keeper": True})]
    with pytest.raises(PracticeError, match="keepers"):
        await carried(held, live, picks)


async def test_a_board_past_the_limit_is_refused(monkeypatch: pytest.MonkeyPatch) -> None:
    held = drafts()
    live = await live_board(held, picks=6)
    monkeypatch.setattr("ontheclock.practice.drafts.MAX_HAND_PICKS", 5)
    with pytest.raises(PracticeError, match="too many picks"):
        await carried(held, live)
    monkeypatch.setattr("ontheclock.practice.drafts.MAX_HAND_PICKS", 6)
    assert (await (await carried(held, live)).view()).picks_made == 6


async def test_you_is_the_name_of_the_team_the_copy_is_for() -> None:
    held = drafts()
    live = await live_board(held, picks=3)
    named = live.context.model_copy(
        update={
            "managers": tuple(
                m.model_copy(update={"display_name": f"Team {m.platform_id}"})
                for m in live.context.managers
            )
        }
    )
    assert all(m.display_name != "You" for m in named.managers)
    copy = await held.from_board(
        named, live.engine.picks, live.me.platform_id, owner=None, client="c"
    )
    assert [m.platform_id for m in copy.context.managers if m.display_name == "You"] == [
        live.me.platform_id
    ]


async def test_the_oldest_copy_makes_room_for_a_new_one_from_the_same_browser() -> None:
    held = drafts(limits=PracticeLimits(per_client=2))
    live = await live_board(held, picks=3)
    first = await carried(held, live)
    second = await carried(held, live)
    assert held.get(first.draft_id) is first
    third = await carried(held, live)
    assert held.get(first.draft_id) is None  # an account holds two: the oldest goes
    assert held.get(second.draft_id) is second
    assert held.get(third.draft_id) is third
