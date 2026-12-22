"""Injury statuses with the advice: which are sent, when they are read, and that no
number depends on them."""

from __future__ import annotations

import asyncio
from datetime import UTC, date, datetime

from ontheclock.adapters.sleeper.projections import SleeperStatRow
from ontheclock.sessions.advice import AdviceLimits, AdviceService, ProjectionStore
from tests.unit.test_sessions_advice import (
    QUICK,
    Clock,
    Followed,
    Odds,
    Sleeper,
    made_up_rows,
    service_with,
)


def hurt(rows: list[SleeperStatRow], statuses: dict[str, str | None]) -> list[SleeperStatRow]:
    return [
        row.model_copy(
            update={
                "player": row.player.model_copy(update={"injury_status": statuses[row.player_id]})
            }
        )
        if row.player_id in statuses and row.player is not None
        else row
        for row in rows
    ]


async def test_each_status_is_sent_as_the_source_words_it() -> None:
    sleeper = Sleeper()
    sleeper.rows = hurt(
        made_up_rows(),
        {
            "0": "IR",
            "1": "PUP",
            "2": "Out",
            "3": "Doubtful",
            "4": "Sus",
            "5": "Questionable",
            "6": "Something new",
            "7": "  ",
            "8": None,
        },
    )
    service = service_with(sleeper)
    try:
        before = datetime.now(UTC)
        served = await service.advice(Followed().session, "m1")
        assert served.injuries == {
            "sleeper:0": "IR",
            "sleeper:1": "PUP",
            "sleeper:2": "Out",
            "sleeper:3": "Doubtful",
            "sleeper:4": "Sus",
            "sleeper:5": "Questionable",
            "sleeper:6": "Something new",
        }
        read_at = served.projections.read_at
        assert read_at is not None
        assert before <= read_at <= datetime.now(UTC)
    finally:
        await service.close()


async def test_statuses_change_no_number_and_no_order() -> None:
    followed = Followed()
    followed.pick()
    healthy, sick = Sleeper(), Sleeper()
    sick.rows = hurt(sick.rows, {str(n): "IR" for n in range(0, 12, 2)})
    services = [service_with(healthy), service_with(sick)]
    try:
        one, other = [await s.advice(followed.session, "m2") for s in services]
        assert other.injuries
        assert not one.injuries
        assert one.advice == other.advice
    finally:
        for service in services:
            await service.close()


async def test_last_seasons_statuses_are_not_sent() -> None:
    sleeper = Sleeper()
    sleeper.rows = hurt(made_up_rows(), {"0": "IR"})

    async def fetch(season: str) -> list[SleeperStatRow]:
        if season == "2027":
            raise ConnectionError("not out yet")
        return sleeper.rows

    store = ProjectionStore(fetch, QUICK, clock=Clock())
    service = AdviceService(store, Odds().service, QUICK, today=lambda: date(2027, 6, 1))
    try:
        served = await service.advice(Followed().session, "m1")
        assert served.projections.stands_in_for == "2027"
        assert served.injuries == {}
    finally:
        await service.close()


async def settled(store: ProjectionStore) -> None:
    for _ in range(500):
        if not store._reading:
            return
        await asyncio.sleep(0.005)
    raise AssertionError("the read never finished")


async def test_an_open_draft_reads_again_after_an_hour_and_nobody_waits() -> None:
    sleeper, clock = Sleeper(), Clock()
    limits = AdviceLimits(timeout_seconds=5.0)
    service = service_with(sleeper, limits=limits, clock=clock)
    store = service._projections
    assert store is not None
    try:
        first, second = Followed("d1"), Followed("d2")
        assert (await service.advice(first.session, "m1")).injuries == {}
        clock.now += 3599
        await service.advice(first.session, "m1")
        assert store.reads == 1
        # An hour old: the held one is served, and one read starts for all the drafts.
        sleeper.rows = hurt(sleeper.rows, {"0": "Out"})
        sleeper.gate.clear()
        clock.now += 1
        for draft in (first, second, first):
            assert (await service.advice(draft.session, "m1")).injuries == {}
        sleeper.gate.set()
        await settled(store)
        assert store.reads == 2
        assert (await service.advice(first.session, "m1")).injuries == {"sleeper:0": "Out"}
        assert store.reads == 2
    finally:
        await service.close()


async def test_with_no_draft_open_the_longer_time_holds() -> None:
    sleeper, clock = Sleeper(), Clock()
    limits = AdviceLimits(
        timeout_seconds=5.0, projections_live_ttl_seconds=10, projections_ttl_seconds=100
    )
    service = service_with(sleeper, limits=limits, clock=clock)
    store = service._projections
    assert store is not None
    try:
        await service.season_inputs("2027")
        clock.now += 99
        await service.season_inputs("2027")
        await settled(store)  # a read behind the answer would have run by now
        assert sleeper.calls == ["2027"]
    finally:
        await service.close()


async def test_a_summer_draft_reads_its_own_season_again_after_an_hour() -> None:
    """Before week 1 the season before is at hand to stand in: that path must ask for
    the draft's own season the same way."""
    sleeper, clock = Sleeper(), Clock()
    store = ProjectionStore(sleeper.fetch, QUICK, clock=clock)
    service = AdviceService(store, Odds().service, QUICK, today=lambda: date(2027, 8, 20))
    try:
        followed = Followed()
        served = await service.advice(followed.session, "m1")
        assert served.projections.stands_in_for is None
        first_reads = list(sleeper.calls)
        sleeper.rows = hurt(sleeper.rows, {"0": "Out"})
        clock.now += 3600
        await service.advice(followed.session, "m1")
        await settled(store)
        assert sleeper.calls == [*first_reads, "2027"]
        assert (await service.advice(followed.session, "m1")).injuries == {"sleeper:0": "Out"}
    finally:
        await service.close()


async def test_a_failed_reread_keeps_the_held_rows_and_waits_before_the_next() -> None:
    sleeper, clock = Sleeper(), Clock()
    service = service_with(sleeper, clock=clock)
    store = service._projections
    assert store is not None
    try:
        followed = Followed()
        await service.advice(followed.session, "m1")
        sleeper.error = ConnectionError("down")
        clock.now += 3600
        await service.advice(followed.session, "m1")
        await settled(store)
        await service.advice(followed.session, "m1")
        await settled(store)
        assert store.reads == 2
        clock.now += QUICK.projections_retry_seconds
        await service.advice(followed.session, "m1")
        await settled(store)
        assert store.reads == 3
    finally:
        await service.close()
