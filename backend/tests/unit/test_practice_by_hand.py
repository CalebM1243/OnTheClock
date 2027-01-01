"""A draft entered by hand (the backup for a room the page can't read): the board, the
undo, the restart, the registry, and the advice matching a practice draft's."""

from __future__ import annotations

import time
from datetime import date
from typing import cast

import pytest

from ontheclock.adapters.sleeper.client import SleeperClient
from ontheclock.practice.drafts import (
    DraftFullError,
    HandDraft,
    NothingToUndoError,
    PlayerUnavailableError,
    PracticeDraft,
    PracticeDrafts,
    PracticeError,
    PracticeLimits,
    StaleBoardError,
)
from ontheclock.practice.league import MAX_HAND_PICKS, HandSale, PracticeSettings
from ontheclock.prediction.live import LivePredictor
from ontheclock.report.simulate import SimSettings
from ontheclock.sessions import DraftSession
from ontheclock.sessions.advice import AdviceLimits, AdviceService, ProjectionStore, ServedAdvice
from ontheclock.sessions.predictions import PredictionLimits, PredictionService
from ontheclock.sessions.report import ReportService
from tests.conftest import FakeSleeperAPI
from tests.prediction_helpers import follower, make_table
from tests.unit.test_practice_drafts import LEAGUE, drafts, service
from tests.unit.test_practice_follows_advice import projections

HAND = PracticeSettings(teams=4, bench=6, slot=2, mode="byHand")
QUICK = AdviceLimits(timeout_seconds=30.0)


def same_advice(a: ServedAdvice, b: ServedAdvice) -> None:
    """The advice of two drafts with the same board: every option, in order, with every
    number (the odds' random seed is pinned by the ``pinned_seed`` fixture)."""
    assert a.advice.advice.options == b.advice.advice.options


@pytest.fixture
def pinned_seed(monkeypatch: pytest.MonkeyPatch) -> None:
    """The pick odds are drawn from a seed made from the draft's id and the board's
    version, so two drafts with one board differ by noise in the odds. Pinned here, the
    advice must be exactly equal."""
    monkeypatch.setattr(
        "ontheclock.sessions.predictions._seed", lambda draft_id, manager_id, version: 7
    )


async def hand(held: PracticeDrafts, settings: PracticeSettings = HAND) -> HandDraft:
    draft = await held.create(settings, owner=None, client="c")
    assert isinstance(draft, HandDraft)
    return draft


async def best(draft: HandDraft, skip: int = 0) -> str:
    return (await draft.available(limit=skip + 1))[skip].player_id


def board(draft: HandDraft | PracticeDraft) -> list[tuple[int, str, str]]:
    return [(p.pick_no, p.manager.platform_id, p.player.platform_id) for p in draft.engine.picks]


# ------------------------------------------------------------------ entering picks


async def test_a_pick_goes_to_whoever_is_on_the_clock() -> None:
    draft = await hand(drafts())
    view = await draft.view()
    assert view.by_hand
    assert not view.can_undo
    assert view.picks_made == 0
    assert view.clock is not None
    assert view.clock.slot == 1
    assert not view.your_turn
    assert view.clock_team == "Team 1"
    for _ in range(5):
        view = await draft.pick(await best(draft))
    # 4 teams snake: picks 1-4 slots 1-4, pick 5 slot 4 again.
    assert [p[1] for p in board(draft)] == ["m1", "m2", "m3", "m4", "m4"]
    assert view.picks_made == 5
    assert view.can_undo
    assert view.clock is not None
    assert view.clock.slot == 3
    assert [p.is_you for p in view.mine] == [True]
    assert not view.complete
    assert draft.source is not None


async def test_the_whole_draft_can_be_entered_and_then_it_is_over() -> None:
    draft = await hand(drafts())
    total = draft.context.settings.total_picks
    for _ in range(total):
        view = await draft.pick(await best(draft))
    assert view.complete
    assert view.picks_made == total
    assert not view.can_undo
    with pytest.raises(DraftFullError):
        await draft.pick("p001")
    with pytest.raises(NothingToUndoError, match="over"):
        await draft.undo()


async def test_a_player_cant_be_taken_twice_or_made_up() -> None:
    draft = await hand(drafts())
    first = await best(draft)
    await draft.pick(first)
    with pytest.raises(PlayerUnavailableError, match="already taken"):
        await draft.pick(first)
    with pytest.raises(PlayerUnavailableError, match="not on the list"):
        await draft.pick("nobody")
    assert (await draft.view()).picks_made == 1
    assert first not in {p.player_id for p in await draft.available(limit=300)}


async def test_a_batch_is_all_or_nothing_and_says_which_pick_failed() -> None:
    draft = await hand(drafts())
    ids = [p.player_id for p in await draft.available(limit=10)]
    with pytest.raises(PlayerUnavailableError, match=r"pick 4: .* already taken"):
        await draft.enter([*ids[:3], ids[0]])
    assert (await draft.view()).picks_made == 0
    with pytest.raises(PlayerUnavailableError, match="pick 2: that player is not on the list"):
        await draft.enter([ids[0], "nobody"])
    assert (await draft.view()).picks_made == 0
    too_many = [p.player_id for p in await draft.available(limit=300)][
        : draft.context.settings.total_picks + 1
    ]
    with pytest.raises(DraftFullError):
        await draft.enter(too_many)
    view = await draft.enter(ids[:6])
    assert view.picks_made == 6


# ------------------------------------------------------------------------- undo


async def test_undo_takes_the_last_pick_back_and_the_player_returns() -> None:
    draft = await hand(drafts())
    with pytest.raises(NothingToUndoError, match="no pick to take back"):
        await draft.undo()
    first, second = await best(draft), await best(draft, 1)
    await draft.pick(first)
    await draft.pick(second)
    view = await draft.undo()
    assert view.picks_made == 1
    assert view.can_undo
    assert second in {p.player_id for p in await draft.available(limit=300)}
    view = await draft.undo()
    assert view.picks_made == 0
    assert not view.can_undo
    assert view.clock is not None
    assert view.clock.pick_no == 1


async def test_the_source_follows_an_undo_for_a_late_reader() -> None:
    draft = await hand(drafts())
    a, b, c = [p.player_id for p in await draft.available(limit=3)]
    await draft.pick(a)
    await draft.pick(b)
    await draft.undo()
    await draft.pick(c)
    # fetch_picks is what a reader that joins now sees: pick 2 is c, not b.
    now = await draft.source.fetch_picks(draft.context)
    assert [(p.pick_no, p.player.platform_id) for p in now] == [(1, a), (2, c)]
    kinds = []
    draft.source.close()
    async for event in draft.source.events():
        kinds.append(event.kind)
    assert kinds == [
        "context_loaded", "pick_made", "pick_made", "picks_invalidated", "pick_made"
    ]  # fmt: skip


async def test_pick_undo_other_pick_equals_a_draft_that_never_had_the_first_pick() -> None:
    held = drafts()
    with_undo = await hand(held)
    other = await hand(held)
    ids = [p.player_id for p in await with_undo.available(limit=10)]
    await with_undo.pick(ids[0])
    await with_undo.undo()
    await with_undo.pick(ids[1])
    await other.pick(ids[1])
    assert [p[1:] for p in board(with_undo)] == [p[1:] for p in board(other)]
    assert with_undo.engine.taken_player_keys() == other.engine.taken_player_keys()
    assert with_undo.engine.on_the_clock() == other.engine.on_the_clock()
    assert (await with_undo.available(limit=300)) == (await other.available(limit=300))
    assert {p.player_id for p in await with_undo.available(limit=300)} >= {ids[0]}


# --------------------------------------------------------- same advice as a practice draft


async def test_advice_equals_a_practice_drafts_for_the_same_picks_and_after_an_undo(
    pinned_seed: None,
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
        practice = await held.create(
            PracticeSettings(teams=4, bench=6, slot=2), owner=None, client="a"
        )
        by_hand = await hand(held, HAND)
        assert isinstance(practice, PracticeDraft)
        me = practice.me.platform_id
        seen = 0
        view = await practice.view()
        turns = 0
        while not view.complete and turns < 4:
            # The by-hand draft is given every pick the practice draft has on its board.
            done = practice.engine.picks
            await by_hand.enter([p.player.platform_id for p in done[seen:]])
            seen = len(done)
            assert board(by_hand) == board(practice)
            mine = await advice.advice(cast(DraftSession, practice), me)
            theirs = await advice.advice(cast(DraftSession, by_hand), me)
            same_advice(mine, theirs)
            choice = mine.advice.advice.options[0].player_id.removeprefix("sleeper:")
            view = await practice.pick(choice)
            turns += 1
        # Pick, undo, a different pick: the same advice as a draft that never had the first.
        clean = await hand(held, HAND.model_copy(update={"slot": 2}))
        ids = [p.player_id for p in await by_hand.available(limit=40)]
        await clean.enter([p.player.platform_id for p in by_hand.engine.picks])
        await by_hand.pick(ids[0])
        await by_hand.undo()
        await by_hand.pick(ids[1])
        await clean.pick(ids[1])
        again = await advice.advice(cast(DraftSession, by_hand), me)
        never = await advice.advice(cast(DraftSession, clean), me)
        same_advice(again, never)
    finally:
        await advice.close()
        await odds.close()


# ----------------------------------------------------------- starting from a copy


async def test_started_again_from_the_pages_picks_the_board_is_the_same() -> None:
    held = drafts()
    first = await hand(held)
    for _n in range(7):
        await first.pick(await best(first))
    copy = [p.player.platform_id for p in first.engine.picks]
    again = await hand(held, HAND.model_copy(update={"picks": copy}))
    assert [p[1:] for p in board(again)] == [p[1:] for p in board(first)]
    assert (await again.view()).picks_made == 7


async def test_a_bad_copy_makes_no_draft_and_ends_none() -> None:
    held = drafts(limits=PracticeLimits(per_client=1))
    old = await hand(held)
    ids = [p.player_id for p in await old.available(limit=5)]
    for bad in ([ids[0], ids[0]], [ids[0], "nobody"]):
        with pytest.raises(PracticeError):
            await held.create(HAND.model_copy(update={"picks": bad}), owner=None, client="c")
        assert held.get(old.draft_id) is old
        assert len(held) == 1


def test_settings_that_cant_be_entered_by_hand_are_refused() -> None:
    with pytest.raises(ValueError, match="sales go with byHand"):
        PracticeSettings(teams=8, sales=[HandSale(player="a", slot=1, price=1)])
    with pytest.raises(ValueError, match="byHand"):
        PracticeSettings(teams=8, picks=["a"])


async def test_by_hand_needs_your_place_in_the_first_round() -> None:
    with pytest.raises(PracticeError, match="Choose your draft spot first"):
        await drafts().create(
            PracticeSettings(teams=4, bench=6, mode="byHand"), owner=None, client="c"
        )


# ------------------------------------------------------------------------ registry


async def test_a_practice_draft_never_ends_a_by_hand_draft() -> None:
    held = drafts(limits=PracticeLimits(per_client=2))
    mine = await hand(held)
    p1 = await held.create(PracticeSettings(teams=4, bench=6, slot=2), owner=None, client="c")
    p2 = await held.create(PracticeSettings(teams=4, bench=6, slot=2), owner=None, client="c")
    assert held.get(mine.draft_id) is mine
    assert held.get(p1.draft_id) is None
    assert held.get(p2.draft_id) is p2


async def test_a_practice_draft_is_refused_when_only_by_hand_drafts_would_make_room() -> None:
    held = drafts(limits=PracticeLimits(per_client=1))
    mine = await hand(held)
    with pytest.raises(PracticeError, match="entering another draft by hand"):
        await held.create(PracticeSettings(teams=4, bench=6, slot=2), owner=None, client="c")
    assert held.get(mine.draft_id) is mine


async def test_a_new_by_hand_draft_replaces_a_practice_draft_first_then_the_oldest_by_hand() -> (
    None
):
    held = drafts(limits=PracticeLimits(per_client=2))
    h1 = await hand(held)
    p = await held.create(PracticeSettings(teams=4, bench=6, slot=2), owner=None, client="c")
    h2 = await hand(held)
    assert held.get(p.draft_id) is None
    assert held.get(h1.draft_id) is h1
    h3 = await hand(held)
    assert held.get(h1.draft_id) is None
    assert held.get(h2.draft_id) is h2
    assert held.get(h3.draft_id) is h3


async def test_an_auction_cant_undo() -> None:
    auction = await drafts().create(
        PracticeSettings(teams=4, bench=6, slot=2, draft_type="auction"),
        owner=None,
        client="c",
    )
    with pytest.raises(PracticeError, match="auction"):
        await auction.undo()
    assert not (await auction.view()).can_undo


# ------------------------------------------------------ a recorded 12-team draft


async def test_a_recorded_twelve_team_draft_entered_by_hand_gives_the_same_board() -> None:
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
        odds, None, season=lambda: "2027", seed=11, extra_players=advice.projected_players
    )
    twelve = PracticeSettings(teams=12, bench=4, slot=7)
    try:
        recorded = await held.create(twelve, owner=None, client="a")
        assert isinstance(recorded, PracticeDraft)
        view = await recorded.view()
        while not view.complete:
            view = await recorded.pick((await recorded.available(limit=1))[0].player_id)
        recording = [p.player.platform_id for p in recorded.engine.picks]
        assert len(recording) == 12 * view.rounds
        entered = await held.create(
            twelve.model_copy(update={"mode": "byHand"}), owner=None, client="b"
        )
        assert isinstance(entered, HandDraft)
        me = entered.me.platform_id
        advised = 0
        for player_id in recording:
            clock = entered.engine.on_the_clock()
            assert clock is not None
            if clock.manager_id == me:
                served = await advice.advice(cast(DraftSession, entered), me)
                assert served.advice.advice.options  # advice at every one of the person's turns
                advised += 1
            await entered.pick(player_id)
        assert advised == view.rounds
        assert board(entered) == board(recorded)
        assert (await entered.view()).complete
    finally:
        await advice.close()
        await odds.close()


async def test_sixty_picks_sent_at_once_have_advice_in_under_ten_seconds() -> None:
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
        odds, None, season=lambda: "2027", seed=5, extra_players=advice.projected_players
    )
    try:
        twelve = PracticeSettings(teams=12, bench=6, slot=3, mode="byHand")
        probe = await held.create(twelve, owner=None, client="a")
        assert isinstance(probe, HandDraft)
        ids = [p.player_id for p in await probe.available(limit=60)]
        started = time.monotonic()
        draft = await held.create(twelve.model_copy(update={"picks": ids}), owner=None, client="b")
        assert isinstance(draft, HandDraft)
        served = await advice.advice(cast(DraftSession, draft), draft.me.platform_id)
        assert served.advice.advice.options
        assert (await draft.view()).picks_made == 60
        assert time.monotonic() - started < 10
    finally:
        await advice.close()
        await odds.close()


async def test_advice_still_works_after_someone_not_on_the_list_is_entered() -> None:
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
        odds, None, season=lambda: "2027", seed=2, extra_players=advice.projected_players
    )
    try:
        draft = await hand(held)
        ids = [p.player_id for p in await draft.available(limit=3)]
        await draft.enter([ids[0], "unlisted", ids[1]])
        view = await draft.view()
        assert view.entered == (ids[0], "unlisted", ids[1])
        served = await advice.advice(cast(DraftSession, draft), draft.me.platform_id)
        assert served.advice.advice.options
        with pytest.raises(StaleBoardError):
            await draft.pick(ids[2], expected=2)
        with pytest.raises(StaleBoardError):
            await draft.undo(expected=2)
        assert (await draft.undo(expected=3)).picks_made == 2
    finally:
        await advice.close()
        await odds.close()


async def test_the_draft_report_works_with_someone_not_on_the_list_on_the_persons_team() -> None:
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
    reports = ReportService(advice, None, sim=SimSettings(seasons=200, schedules=20))
    held = PracticeDrafts(
        odds, None, season=lambda: "2027", seed=4, extra_players=advice.projected_players
    )
    try:
        draft = await hand(held)
        total = draft.context.settings.total_picks
        ids = [p.player_id for p in await draft.available(limit=total)]
        order = [ids[n] for n in range(total)]
        # Three of the person's picks (slot 2) are someone the list doesn't have.
        for pick in draft.engine.remaining_picks():
            if pick.manager_id == draft.me.platform_id and pick.round in (2, 3, 4):
                order[pick.pick_no - 1] = "unlisted"
        await draft.enter(order)
        assert (await draft.view()).complete
        served = await reports.report(cast(DraftSession, draft), others=None)
        mine = next(t for t in served.report.teams if t.manager_id == draft.me.platform_id)
        assert mine is not None
        assert {t.manager_id for t in served.report.teams} == {
            m.platform_id for m in draft.context.managers
        }
    finally:
        await reports.close()
        await advice.close()
        await odds.close()


async def test_fetch_picks_right_after_an_undo_has_no_pick_at_the_undone_number() -> None:
    draft = await hand(drafts())
    a, b = [p.player_id for p in await draft.available(limit=2)]
    await draft.pick(a)
    await draft.pick(b)
    await draft.undo()  # no new pick after it
    now = await draft.source.fetch_picks(draft.context)
    assert [(p.pick_no, p.player.platform_id) for p in now] == [(1, a)]


async def test_the_source_says_the_draft_is_complete_after_the_final_pick_and_not_before() -> None:
    draft = await hand(drafts())
    total = draft.context.settings.total_picks
    ids = [p.player_id for p in await draft.available(limit=total)]
    await draft.enter(ids[: total - 1])
    assert not draft.source._done
    await draft.enter(ids[total - 1 :])
    draft.source.close()
    statuses = [e.current.value async for e in draft.source.events() if e.kind == "status_changed"]
    assert statuses == ["complete"]


async def test_the_traded_picks_note_is_there_for_a_league_and_not_for_typed_settings(
    fake_sleeper: FakeSleeperAPI, sleeper_client: SleeperClient
) -> None:
    typed = await hand(drafts())
    assert not any("Traded picks" in n for n in typed.notes)
    assert typed.notes  # the by-hand note itself is always there
    fake_sleeper.load_scenario("league_snake_3rr")
    held = drafts(sleeper=sleeper_client)
    league = await held.create(
        PracticeSettings(sleeper_league=LEAGUE, team="5", mode="byHand"), owner=None, client="c"
    )
    assert not any("not used" in n for n in league.notes)  # they are used now


async def test_the_largest_draft_can_be_started_again_from_its_picks() -> None:
    # 16 teams with 20 on the bench is the largest board; its picks must fit the copy.
    big = PracticeSettings(teams=16, bench=20, slot=3, mode="byHand")
    held = drafts(service(players=700))
    first = await held.create(big, owner=None, client="c")
    assert isinstance(first, HandDraft)
    total = first.context.settings.total_picks
    assert total <= MAX_HAND_PICKS
    ids = [p.player_id for p in await first.available(limit=total)]
    ids += ["unlisted"] * (total - len(ids))  # the list shows at most 300 at a time
    again = await held.create(big.model_copy(update={"picks": ids}), owner=None, client="c")
    assert isinstance(again, HandDraft)
    assert (await again.view()).picks_made == total


async def test_the_undo_log_is_capped_and_recent_undos_work_up_to_it(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr("ontheclock.practice.drafts.MAX_UNDOS", 5)
    draft = await hand(drafts())
    first = await best(draft)
    for _ in range(5):
        await draft.pick(first)
        await draft.undo()
    await draft.pick(first)
    with pytest.raises(NothingToUndoError, match="too many"):
        await draft.undo()
    assert (await draft.view()).picks_made == 1  # the pick stays
