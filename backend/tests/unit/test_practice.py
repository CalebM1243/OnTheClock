"""Practice drafts: the computer seats, the person's picks, the limits."""

from __future__ import annotations

import asyncio
from collections import Counter

import numpy as np
import pytest

from ontheclock.domain.enums import DraftStatus
from ontheclock.domain.events import ContextLoaded, PickMade, StatusChanged
from ontheclock.domain.models import DraftContext, Manager
from ontheclock.practice.drafts import (
    HeldDraft,
    NotYourTurnError,
    PlayerUnavailableError,
    PracticeDraft,
    PracticeDrafts,
    PracticeError,
    PracticeLimits,
    TooManyPracticeDraftsError,
)
from ontheclock.practice.league import PracticeSettings, context_for
from ontheclock.practice.source import PracticeSource
from ontheclock.prediction.live import LivePredictor
from ontheclock.prediction.priors import Starts
from ontheclock.prediction.universe import Universe
from ontheclock.sessions.predictions import PredictionLimits, PredictionService
from tests.prediction_helpers import follower, make_table

SETTINGS = PracticeSettings(teams=4, bench=6, slot=2)


def service(strength: float = 6.0) -> PredictionService:
    table = make_table(300, key="2027/ppr")
    model = follower(strength)

    def predictor_for(_context: object) -> LivePredictor:
        return LivePredictor(model, table, runs=50, max_rounds=None, team_range=None)

    return PredictionService(predictor_for, PredictionLimits(runs=50, workers=1))


def drafts(**kwargs: object) -> PracticeDrafts:
    values: dict[str, object] = {"season": lambda: "2027", "seed": 7, **kwargs}
    return PracticeDrafts(service(), None, **values)  # type: ignore[arg-type]


async def play(draft: HeldDraft) -> None:
    """The person takes the best player left every time they are on the clock."""
    view = await draft.view()
    while not view.complete:
        assert view.your_turn, "the computer seats must stop at the person's turn"
        (best,) = await draft.available(limit=1)
        view = await draft.pick(best.player_id)


async def test_a_whole_draft_fills_every_roster_without_repeats() -> None:
    held = drafts()
    draft = await held.create(SETTINGS, owner=None, client="c")
    view = await draft.view()
    assert view.slot == 2
    assert view.your_turn
    assert view.picks_made == 1
    await play(draft)
    final = await draft.view()
    assert final.complete
    assert final.picks_made == final.total_picks == 4 * final.rounds
    picks = draft.engine.picks
    assert len({p.player.platform_id for p in picks}) == len(picks)
    assert Counter(p.manager.platform_id for p in picks) == Counter(
        {f"m{s}": 15 for s in (1, 2, 3, 4)}
    )
    assert len(final.mine) == 15


async def test_the_person_is_never_picked_for() -> None:
    draft = await drafts().create(SETTINGS, owner=None, client="c")
    first = await draft.available(limit=3)
    view = await draft.pick(first[0].player_id)
    assert view.your_turn
    assert all(p.is_you for p in view.mine)
    assert view.mine[0].name == first[0].name


async def test_a_pick_out_of_turn_or_of_a_taken_player_is_refused() -> None:
    draft = await drafts().create(SETTINGS, owner=None, client="c")
    taken = draft.engine.picks[0].player.platform_id
    with pytest.raises(PlayerUnavailableError):
        await draft.pick(taken)
    with pytest.raises(PlayerUnavailableError):
        await draft.pick("nobody")
    (best,) = await draft.available(limit=1)
    await draft.pick(best.player_id)
    # The computer seats ran on to the person's next turn: that is a fresh turn, but a
    # draft that is over has no turn at all.
    await play(draft)
    with pytest.raises(NotYourTurnError):
        await draft.pick(best.player_id)


async def test_the_available_list_filters_and_leaves_out_the_taken() -> None:
    draft = await drafts().create(SETTINGS, owner=None, client="c")
    taken = {p.player.platform_id for p in draft.engine.picks}
    everyone = await draft.available(limit=300)
    assert taken.isdisjoint(p.player_id for p in everyone)
    assert [p.adp for p in everyone] == sorted(p.adp for p in everyone)
    only_wr = await draft.available(position="WR", limit=300)
    assert only_wr
    assert {p.position for p in only_wr} == {"WR"}
    named = await draft.available(query="player 1", limit=300)
    assert named
    assert all("player 1" in p.name.casefold() for p in named)


async def test_computer_seats_follow_the_model() -> None:
    """With a model that takes the best player left and the room's taste off, a
    computer seat's pick is among the first few by ADP."""
    draft = await drafts(limits=PracticeLimits(room_shift=0)).create(
        SETTINGS, owner=None, client="c"
    )
    (first,) = draft.engine.picks
    assert int(first.player.platform_id.removeprefix("p")) < 8


async def test_the_source_replays_every_event_each_time() -> None:
    draft = await drafts().create(SETTINGS, owner=None, client="c")
    await play(draft)

    async def read(source: PracticeSource) -> list[object]:
        return [event async for event in source.events()]

    one, two = await read(draft.source), await read(draft.source)
    assert len(one) == 1 + draft.context.settings.total_picks + 1 == len(two)
    assert isinstance(one[0], ContextLoaded)
    # A full board ends with the draft over, as a platform says it.
    assert isinstance(one[-1], StatusChanged)
    assert one[-1].current is DraftStatus.COMPLETE
    assert [e.pick.pick_no for e in one[1:] if isinstance(e, PickMade)] == list(
        range(1, draft.context.settings.total_picks + 1)
    )


async def test_the_source_follows_picks_made_while_it_is_read() -> None:
    source = PracticeSource(context_for(SETTINGS, draft_id="practice-x", season="2027", slot=1))
    seen: list[object] = []

    async def reader() -> None:
        async for event in source.events():
            seen.append(event)

    task = asyncio.create_task(reader())
    await asyncio.sleep(0)
    assert len(seen) == 1
    source.close()
    await asyncio.wait_for(task, 1)


async def test_time_up_for_the_computer_seats_still_ends_in_a_full_draft() -> None:
    """Past the cut-off every computer pick is the best player left on the room's
    board: with the person also taking the best, the board fills in board order."""
    clock = iter(range(0, 10_000_000, 100))
    limits = PracticeLimits(cpu_seconds=1.0, room_shift=0, idle_seconds=1e12, max_seconds=1e12)
    held = PracticeDrafts(
        PredictionService(lambda _c: LivePredictor(follower(-8.0), make_table(300, key="2027/ppr"),
                                                  runs=50, max_rounds=None, team_range=None),
                          PredictionLimits(runs=50, workers=1)),
        None, season=lambda: "2027", seed=7, limits=limits,
        monotonic=lambda: float(next(clock)),
    )  # fmt: skip
    draft = await held.create(SETTINGS, owner=None, client="c")
    await play(draft)
    assert (await draft.view()).complete
    order = [int(p.player.platform_id.removeprefix("p")) for p in draft.engine.picks]
    # A model that takes the worst player left, cut off at once: best-by-ADP instead.
    assert order == sorted(order)


async def test_the_computer_seats_draw_from_the_model_before_the_cut_off() -> None:
    held = PracticeDrafts(
        PredictionService(lambda _c: LivePredictor(follower(-8.0), make_table(300, key="2027/ppr"),
                                                  runs=50, max_rounds=None, team_range=None),
                          PredictionLimits(runs=50, workers=1)),
        None, season=lambda: "2027", seed=7, limits=PracticeLimits(room_shift=0),
    )  # fmt: skip
    draft = await held.create(SETTINGS, owner=None, client="c")
    (first,) = draft.engine.picks
    assert int(first.player.platform_id.removeprefix("p")) > 100  # the worst, as drawn


async def test_a_client_has_a_few_drafts_and_the_oldest_is_replaced() -> None:
    held = drafts(limits=PracticeLimits(per_client=2, max_drafts=5))
    first = await held.create(SETTINGS, owner=None, client="c")
    second = await held.create(SETTINGS, owner=None, client="c")
    third = await held.create(SETTINGS, owner=None, client="c")
    assert held.get(first.draft_id) is None
    assert held.get(second.draft_id) is second
    assert held.get(third.draft_id) is third
    other = await held.create(SETTINGS, owner=None, client="d")
    assert len(held) == 3
    assert held.get(other.draft_id) is other


async def test_the_registry_is_full_at_its_limit() -> None:
    held = drafts(limits=PracticeLimits(per_client=5, max_drafts=2))
    await held.create(SETTINGS, owner=None, client="a")
    await held.create(SETTINGS, owner=None, client="b")
    with pytest.raises(TooManyPracticeDraftsError):
        await held.create(SETTINGS, owner=None, client="c")


async def test_an_idle_draft_is_dropped_and_its_source_closed() -> None:
    now = [0.0]
    held = drafts(limits=PracticeLimits(idle_seconds=60), monotonic=lambda: now[0])
    draft = await held.create(SETTINGS, owner=None, client="c")
    now[0] = 59
    assert held.get(draft.draft_id) is draft
    now[0] = 59 + 61
    assert held.get(draft.draft_id) is None
    assert len(held) == 0
    assert [e async for e in draft.source.events()]  # closed: it ends instead of waiting


async def test_idle_ends_exactly_at_the_limit_and_use_keeps_a_draft_alive() -> None:
    now = [0.0]
    held = drafts(
        limits=PracticeLimits(idle_seconds=60, max_seconds=1000), monotonic=lambda: now[0]
    )
    draft = await held.create(SETTINGS, owner=None, client="c")
    now[0] = 50
    await draft.available(limit=1)  # used: the idle clock starts again
    now[0] = 109.9
    assert held.get(draft.draft_id) is draft
    now[0] = 110
    assert held.get(draft.draft_id) is None


async def test_a_draft_in_use_still_ends_after_its_longest_life() -> None:
    now = [0.0]
    held = drafts(limits=PracticeLimits(idle_seconds=60, max_seconds=200), monotonic=lambda: now[0])
    draft = await held.create(SETTINGS, owner=None, client="c")
    for t in (50.0, 100.0, 150.0, 199.0):
        now[0] = t
        await draft.available(limit=1)
        assert held.get(draft.draft_id) is draft
    now[0] = 200
    assert held.get(draft.draft_id) is None


async def test_ending_a_clients_drafts_tells_on_end() -> None:
    ended: list[str] = []
    held = drafts(on_end=lambda d: ended.append(d.draft_id))
    draft = await held.create(SETTINGS, owner=None, client="c")
    assert held.end_client("c") == 1
    assert held.end_client("c") == 0
    assert ended == [draft.draft_id]


async def test_a_random_slot_is_drawn_when_none_is_asked_for() -> None:
    slots = set()
    for seed in range(8):
        held = PracticeDrafts(service(), None, season=lambda: "2027", seed=seed)
        draft = await held.create(PracticeSettings(teams=4), owner=None, client=f"c{seed}")
        slots.add((await draft.view()).slot)
    assert len(slots) > 1


async def test_a_sleeper_league_needs_a_client_and_a_team() -> None:
    with pytest.raises(PracticeError):
        await drafts().create(
            PracticeSettings(sleeper_league="1180000000000000001", team="1"), owner=None, client="c"
        )


async def test_the_room_drafts_from_its_own_board_but_the_person_sees_the_public_adp() -> None:
    plain = await drafts(limits=PracticeLimits(room_shift=0)).create(
        SETTINGS, owner=None, client="c"
    )
    shifted = await drafts(limits=PracticeLimits(room_shift=2.0)).create(
        SETTINGS, owner=None, client="c"
    )
    public = {p.player_id: p.adp for p in await plain.available(limit=300)}
    shown = await shifted.available(limit=300)
    assert all(public[p.player_id] == p.adp for p in shown if p.player_id in public)
    assert [p.adp for p in shown] == sorted(p.adp for p in shown)
    assert isinstance(shifted, PracticeDraft)
    room = shifted._live.universe.player_ids
    assert list(room) != sorted(room, key=lambda pid: int(pid.removeprefix("p")))


async def test_the_rooms_board_stays_shifted_for_the_whole_draft() -> None:
    draft = await drafts(limits=PracticeLimits(room_shift=2.0)).create(
        SETTINGS, owner=None, client="c"
    )
    assert isinstance(draft, PracticeDraft)
    board = draft._live.universe
    await play(draft)
    assert draft._live.universe is board


async def test_no_shift_keeps_the_public_board() -> None:
    draft = await drafts(limits=PracticeLimits(room_shift=0)).create(
        SETTINGS, owner=None, client="c"
    )
    assert isinstance(draft, PracticeDraft)
    room = draft._live.universe
    public = Universe.from_adp(make_table(300, key="2027/ppr"), size=room.size)
    assert room.player_ids == public.player_ids
    assert np.array_equal(room.adp, public.adp)


async def test_the_persons_own_seat_never_gets_a_computer_prior(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """In a league practice the person's own past drafts are not used for their seat:
    it is not a computer seat."""
    held = drafts()
    league = context_for(SETTINGS, draft_id="practice-" + "0" * 32, season="2027", slot=2)
    league = league.model_copy(update={"league_id": "1180000000000000001"})

    async def league_context(
        _settings: object, draft_id: str, *_rest: object, **_named: object
    ) -> tuple[DraftContext, Manager]:
        mine = league.model_copy(update={"draft_id": draft_id})
        return mine, mine.manager("m2")

    seen: list[set[str]] = []

    async def styles(_context: DraftContext) -> tuple[dict[str, np.ndarray], str]:
        return {m.platform_id: np.zeros(1) for m in league.managers}, "every seat's history"

    real_rebuild = LivePredictor.rebuild

    def rebuild(self: LivePredictor, engine: object, priors: object = None, room: object = None):  # type: ignore[no-untyped-def]
        seen.append(set(priors or {}))  # type: ignore[call-overload]
        return real_rebuild(self, engine, priors, room)  # type: ignore[arg-type]

    monkeypatch.setattr(held, "_league_context", league_context)
    monkeypatch.setattr(held._predictions, "starting_styles", styles)
    monkeypatch.setattr(LivePredictor, "rebuild", rebuild)
    draft = await held.create(
        PracticeSettings(sleeper_league="1180000000000000001", team="m2"), owner=None, client="c"
    )
    assert seen == [{"m1", "m3", "m4"}]
    assert "every seat's history" in draft.notes


async def test_a_league_practice_keeps_whose_history_is_the_leagues_own(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Leaving the person's seat out must not turn the priors into a plain dict: the
    room would then play from another belief than the live report shows."""
    held = drafts()
    league = context_for(SETTINGS, draft_id="practice-" + "0" * 32, season="2027", slot=2)
    league = league.model_copy(update={"league_id": "1180000000000000001"})

    async def league_context(
        _settings: object, draft_id: str, *_rest: object, **_named: object
    ) -> tuple[DraftContext, Manager]:
        mine = league.model_copy(update={"draft_id": draft_id})
        return mine, mine.manager("m2")

    async def styles(_context: DraftContext) -> tuple[dict[str, np.ndarray], str]:
        priors = {m.platform_id: np.zeros(1) for m in league.managers}
        return Starts(priors, {"m1", "m2", "m3"}), "every seat's history"

    seen: list[object] = []
    real_rebuild = LivePredictor.rebuild

    def rebuild(self: LivePredictor, engine: object, priors: object = None, room: object = None):  # type: ignore[no-untyped-def]
        seen.append(priors)
        return real_rebuild(self, engine, priors, room)  # type: ignore[arg-type]

    monkeypatch.setattr(held, "_league_context", league_context)
    monkeypatch.setattr(held._predictions, "starting_styles", styles)
    monkeypatch.setattr(LivePredictor, "rebuild", rebuild)
    await held.create(
        PracticeSettings(sleeper_league="1180000000000000001", team="m2"), owner=None, client="c"
    )
    (priors,) = seen
    assert isinstance(priors, Starts)
    assert set(priors) == {"m1", "m3", "m4"}
    assert priors.same_league == {"m1", "m3"}
