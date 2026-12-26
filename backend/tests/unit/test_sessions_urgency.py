"""A free worker goes to the person whose pick is nearest, and a full queue makes room for
him (:mod:`ontheclock.sessions.urgency`)."""

from __future__ import annotations

import asyncio
from collections import Counter

import pytest

from ontheclock.config import Settings
from ontheclock.domain.enums import DraftType
from ontheclock.engine import DraftEngine
from ontheclock.sessions.advice import AdviceBusyError, AdviceLimits
from ontheclock.sessions.predictions import (
    PredictionBusyError,
    PredictionLimits,
    PredictionService,
    PredictionSupersededError,
)
from ontheclock.sessions.urgency import (
    EVERY,
    HELD_EVERY,
    LONG_WAIT,
    NEAR,
    NO_MORE_PICKS,
    UrgentGate,
    picks_away,
)
from tests.unit import test_sessions_advice as advised
from tests.unit.test_predictions_service import Followed, Workshop, settle
from tests.unit.test_sessions_advice import Hold, hold  # noqa: F401


def test_picks_away_counts_the_picks_of_others_before_mine() -> None:
    draft = Followed()  # four teams, a snake: m1 m2 m3 m4 m4 m3 ...
    assert [picks_away(draft.engine, f"m{n}") for n in (1, 2, 3, 4)] == [0, 1, 2, 3]
    draft.pick()
    assert [picks_away(draft.engine, f"m{n}") for n in (1, 2, 3, 4)] == [6, 0, 1, 2]
    assert picks_away(draft.engine, "nobody") == NO_MORE_PICKS
    assert picks_away(Followed(draft_type=DraftType.AUCTION).engine, "m4") == 0
    unset = draft.context.model_copy(update={"slot_to_manager_id": {}})
    assert not DraftEngine(unset).has_pick_order
    assert picks_away(DraftEngine(unset), "m4") == 0  # nobody can say: he may be next


async def test_the_most_urgent_waits_least_and_urgency_is_read_when_a_place_is_free() -> None:
    gate, order = UrgentGate(1), list[str]()
    away = {"a": 5, "b": 3, "c": 3, "d": 9}

    async def one(name: str) -> None:
        await gate.acquire(lambda: away[name])
        order.append(name)

    await gate.acquire(lambda: 0)
    tasks = [asyncio.create_task(one(name)) for name in away]
    await settle()
    assert order == []
    away["d"] = 1  # picks were made while it waited
    for _ in tasks:
        gate.release()
        await settle()
    assert order == ["d", "b", "c", "a"]
    gate.release()
    await asyncio.wait_for(gate.acquire(lambda: 9), 1)  # the place came back


async def test_a_place_given_to_one_who_has_just_left_is_passed_on() -> None:
    gate = UrgentGate(1)
    await gate.acquire(lambda: 0)
    leaving = asyncio.create_task(gate.acquire(lambda: 0))
    staying = asyncio.create_task(gate.acquire(lambda: 1))
    await settle()
    gate.release()
    leaving.cancel()
    with pytest.raises(asyncio.CancelledError):
        await leaving
    await asyncio.wait_for(staying, 1)


async def test_a_full_queue_makes_room_for_the_team_on_the_clock_only() -> None:
    workshop = Workshop()
    limits = PredictionLimits(runs=200, workers=1, timeout_seconds=5.0, max_queued=2)
    service = PredictionService(workshop.predictor_for, limits)
    drafts = [Followed(f"d{n}") for n in range(5)]
    try:
        workshop.hold()

        def ask(n: int, team: str) -> asyncio.Task[object]:
            return asyncio.create_task(
                service.availability(drafts[n].session, team, client=f"c{n}")
            )

        running = ask(0, "m4")
        await workshop.wait_started()
        near, far = ask(1, "m2"), ask(2, "m4")
        await settle()
        as_far = ask(3, "m4")
        await settle()
        with pytest.raises(PredictionBusyError, match="busy with other"):
            await as_far  # no more urgent than the one that waits
        assert not far.done()
        on_the_clock = ask(4, "m1")
        await settle()
        with pytest.raises(PredictionBusyError, match="busy with other"):
            await far
        assert service.pending == 3
        workshop.gate.set()
        reports = await asyncio.gather(running, near, on_the_clock)
        assert len(reports) == 3
        await settle()
        assert [engine.context.draft_id for engine in workshop.engines] in ([], ["d0", "d4", "d1"])
        assert service.pending == 0
    finally:
        workshop.gate.set()
        await service.close()


async def test_advice_goes_to_the_team_on_the_clock_and_none_is_spent_on_an_old_board(
    hold: Hold,  # noqa: F811
) -> None:
    limits = AdviceLimits(workers=1, max_queued=2, timeout_seconds=5.0)
    service = advised.service_with(advised.Sleeper(), limits=limits)
    drafts = [advised.Followed(f"d{n}") for n in range(4)]
    drafts[2].pick()  # two teams, a snake: m1 waits for both of m2's picks
    done: list[str] = []

    async def ask(n: int, team: str) -> None:
        await service.advice(drafts[n].session, team, client=f"c{n}")
        done.append(f"d{n}")

    try:
        hold.hold()
        running = asyncio.create_task(ask(0, "m2"))
        await hold.wait_started()
        moved, far = asyncio.create_task(ask(1, "m2")), asyncio.create_task(ask(2, "m1"))
        await asyncio.sleep(0.05)
        on_the_clock = asyncio.create_task(ask(3, "m1"))
        with pytest.raises(AdviceBusyError, match="busy with other advice"):
            await far
        drafts[1].pick()  # while its advice waits for a worker
        hold.gate.set()
        await asyncio.gather(running, on_the_clock)
        with pytest.raises(PredictionSupersededError):
            await moved
        assert done == ["d0", "d3"]
        assert (service.calculations, service.pending()) == (2, 0)
    finally:
        hold.gate.set()
        await service.close()


async def test_a_held_gate_gives_a_free_place_to_a_near_team_only() -> None:
    held = True
    gate, order = UrgentGate(2, held=lambda: held), list[str]()

    async def one(name: str, away: int) -> None:
        await gate.acquire(lambda: away)
        order.append(name)

    far, farther = asyncio.create_task(one("far", 2)), asyncio.create_task(one("farther", 9))
    await settle()
    assert order == []  # both places are free
    near = asyncio.create_task(one("near", NEAR))
    await settle()
    assert order == ["near"]
    held = False
    gate.release()  # two places are free again
    await settle()
    assert order == ["near", "far", "farther"]
    await asyncio.wait_for(asyncio.gather(near, far, farther), 1)


async def test_the_end_of_a_hold_serves_who_waited_the_most_urgent_first() -> None:
    held = True
    gate, order = UrgentGate(3, held=lambda: held), list[str]()

    async def one(name: str, away: int) -> None:
        await gate.acquire(lambda: away)
        order.append(name)

    tasks = [asyncio.create_task(one(name, away)) for name, away in (("c", 7), ("a", 2), ("b", 5))]
    leaving = asyncio.create_task(one("gone", 3))
    await settle()
    leaving.cancel()
    with pytest.raises(asyncio.CancelledError):
        await leaving
    gate.wake()  # still held: nothing moves
    await settle()
    assert order == []
    held = False
    gate.wake()
    await asyncio.wait_for(asyncio.gather(*tasks), 1)
    assert order == ["a", "b", "c"]
    for _ in tasks:
        gate.release()
    for _ in range(3):  # the cancelled one took no place with it
        await asyncio.wait_for(gate.acquire(lambda: 9), 1)


async def test_odds_for_a_far_team_wait_while_a_final_answer_is_wanted() -> None:
    workshop = Workshop()
    service = PredictionService(workshop.predictor_for, PredictionLimits(runs=200, workers=2))
    wanted = True
    service.hold_while(lambda: wanted)
    near, far = Followed("d1"), Followed("d2")
    try:
        waiting = asyncio.create_task(service.availability(far.session, "m4"))
        await asyncio.wait_for(service.availability(near.session, "m1"), 5)  # not held up
        assert [engine.context.draft_id for engine in workshop.engines] in ([], ["d1"])
        assert (workshop.calls, waiting.done()) == (1, False)
        wanted = False
        service.wake()
        await asyncio.wait_for(waiting, 5)
        assert workshop.calls == 2
    finally:
        await service.close()


async def test_a_team_that_has_come_near_starts_when_it_is_asked_for_again() -> None:
    workshop = Workshop()
    service = PredictionService(workshop.predictor_for, PredictionLimits(runs=200, workers=1))
    service.hold_while(lambda: True)
    draft = Followed()
    try:
        first = asyncio.create_task(service.availability(draft.session, "m3"))
        await asyncio.sleep(0.05)
        assert workshop.calls == 0
        draft.pick()
        draft.pick()  # m3 is on the clock
        again = service.availability(draft.session, "m3")
        reports = await asyncio.wait_for(asyncio.gather(first, again), 5)
        assert reports[0] is reports[1]
        assert workshop.calls == 1
    finally:
        await service.close()


async def test_among_equally_near_the_account_with_fewest_running_goes_first() -> None:
    gate, order = UrgentGate(3), list[str]()

    async def one(who: str) -> None:
        await gate.acquire(lambda: 0, who)
        order.append(who)

    await gate.acquire(lambda: 0, "many")
    await gate.acquire(lambda: 0, "many")
    await gate.acquire(lambda: 0, "other")
    tasks = [asyncio.create_task(one(who)) for who in ("many", "new")]
    await settle()
    gate.release("other")
    await settle()
    assert order == ["new"]  # though "many" asked first
    gate.release("many")
    await asyncio.wait_for(asyncio.gather(*tasks), 1)


async def test_an_account_that_is_always_on_the_clock_gets_no_more_than_the_others() -> None:
    gate = UrgentGate(1)
    turns: Counter[str] = Counter()

    async def keep_asking(who: str) -> None:
        while sum(turns.values()) < 120:
            await gate.acquire(lambda: 0, who)
            turns[who] += 1
            await asyncio.sleep(0)
            gate.release(who)

    askers = ["many"] * 4 + ["ann", "bob"]
    async with asyncio.timeout(10):
        await asyncio.gather(*(keep_asking(who) for who in askers))
    assert max(turns.values()) - min(turns.values()) <= 4, turns


async def test_every_fifth_place_goes_to_one_who_has_waited_long() -> None:
    now = 0.0
    gate = UrgentGate(1, clock=lambda: now)
    far_done = asyncio.Event()

    async def far() -> None:
        await gate.acquire(lambda: 9, "far")
        far_done.set()

    await gate.acquire(lambda: 0, "near")
    waiting = asyncio.create_task(far())
    await settle()
    now = LONG_WAIT  # waited long enough
    places = 1
    while not far_done.is_set() and places < 3 * EVERY:
        # Somebody on the clock is always waiting when the place comes free.
        near = asyncio.create_task(gate.acquire(lambda: 0, "near"))
        await settle()
        gate.release("near")
        await settle()
        places += 1
        if not near.done():
            near.cancel()
    await asyncio.wait_for(waiting, 1)
    assert places == EVERY


async def test_a_hold_lets_one_who_has_waited_long_through_now_and_then() -> None:
    now = 0.0
    gate = UrgentGate(3, held=lambda: True, clock=lambda: now)
    order = list[str]()

    async def one(name: str) -> None:
        await gate.acquire(lambda: 9, name)
        order.append(name)

    tasks = [asyncio.create_task(one(name)) for name in ("first", "second")]
    await settle()
    now = LONG_WAIT - 0.1
    gate.wake()
    await settle()
    assert order == []  # not yet
    now = LONG_WAIT
    gate.wake()
    await settle()
    assert order == ["first"]  # one, though places and another are waiting
    now += HELD_EVERY - 0.1
    gate.wake()
    await settle()
    assert order == ["first"]
    now += 0.1
    gate.wake()
    await asyncio.wait_for(asyncio.gather(*tasks), 1)
    assert order == ["first", "second"]


async def test_a_full_queue_puts_off_the_account_with_the_most_waiting() -> None:
    workshop = Workshop()
    limits = PredictionLimits(runs=200, workers=1, timeout_seconds=5.0, max_queued=3, per_client=5)
    service = PredictionService(workshop.predictor_for, limits)
    drafts = [Followed(f"d{n}") for n in range(5)]
    try:
        workshop.hold()

        def ask(n: int, who: str) -> asyncio.Task[object]:
            return asyncio.create_task(service.availability(drafts[n].session, "m1", client=who))

        running = ask(0, "x")
        await workshop.wait_started()
        theirs = [ask(n, "many") for n in (1, 2, 3)]
        await settle()
        newcomer = ask(4, "new")  # as near as they are
        await settle()
        assert not newcomer.done()
        put_off = [task for task in theirs if task.done()]
        assert len(put_off) == 1
        with pytest.raises(PredictionBusyError, match="busy with other"):
            await put_off[0]
        workshop.gate.set()
        await asyncio.gather(running, newcomer, *(t for t in theirs if t not in put_off))
    finally:
        workshop.gate.set()
        await service.close()


async def test_the_pass_through_a_hold_comes_also_while_somebody_near_waits() -> None:
    now = 0.0
    gate = UrgentGate(1, held=lambda: True, clock=lambda: now)
    order = list[str]()

    async def one(name: str, away: int) -> None:
        await gate.acquire(lambda: away, name)
        order.append(name)

    await gate.acquire(lambda: 0, "first")
    far = asyncio.create_task(one("far", 9))
    near = asyncio.create_task(one("near", 0))
    await settle()
    now = LONG_WAIT
    gate.release("first")
    await settle()
    assert order == ["far"]
    gate.release("far")
    await asyncio.wait_for(asyncio.gather(far, near), 1)
    assert order == ["far", "near"]


async def test_of_those_who_waited_long_the_account_served_longest_ago_goes_first() -> None:
    now = 0.0
    gate = UrgentGate(1, held=lambda: True, clock=lambda: now)
    order = list[str]()

    async def one(name: str) -> None:
        await gate.acquire(lambda: 9, name)
        order.append(name)

    await gate.acquire(lambda: 0, "served")  # its turn is the latest
    tasks = [asyncio.create_task(one(name)) for name in ("served", "asked-again")]
    await settle()
    now = LONG_WAIT
    gate.release("served")
    await settle()
    assert order == ["asked-again"]
    now += HELD_EVERY
    gate.release("asked-again")
    await asyncio.wait_for(asyncio.gather(*tasks), 1)


def test_the_long_wait_ends_before_a_request_gives_up() -> None:
    assert PredictionLimits().timeout_seconds > LONG_WAIT
    assert AdviceLimits().timeout_seconds > LONG_WAIT
    assert Settings.model_fields["prediction_timeout_seconds"].default > LONG_WAIT
    assert Settings.model_fields["advice_timeout_seconds"].default > LONG_WAIT
