"""The prediction service at its edges: the smallest settings, how much is remembered,
whose simulations a change of marks may stop, and what closing waits for."""

from __future__ import annotations

import asyncio
import threading
import time
from collections.abc import Mapping

import pytest

from ontheclock.domain.enums import Presence
from ontheclock.domain.models import DraftContext
from ontheclock.prediction.live import LivePredictor
from ontheclock.prediction.priors import HistoryReport
from ontheclock.sessions.history import Array, no_history
from ontheclock.sessions.predictions import (
    PredictionBusyError,
    PredictionLimits,
    PredictionService,
)
from tests.unit.test_predictions_service import QUICK, Followed, Workshop, settle

ONE, TWO = "account:1", "account:2"


def test_the_smallest_settings_are_allowed() -> None:
    limits = PredictionLimits(
        runs=1,
        per_client=1,
        list_retry_seconds=0.5,
        idle_seconds=0.5,
        max_queued=0,
        list_wait_seconds=0,
    )

    assert (limits.runs, limits.per_client, limits.capacity) == (1, 1, 2)


def test_marks_are_kept_for_four_times_as_many_drafts_as_reports() -> None:
    service = PredictionService(Workshop().predictor_for, PredictionLimits(max_drafts=1))
    drafts = [Followed(f"d{n}") for n in range(5)]

    for draft in drafts:
        service.set_presence(draft.session, "m2", Presence.AUTOPICK)

    kept = [bool(service.presence(draft.session)) for draft in drafts]
    assert kept == [False, True, True, True, True]


async def test_taking_back_words_another_account_also_said_leaves_their_report() -> None:
    draft = Followed()
    service = PredictionService(Workshop().predictor_for, QUICK)
    try:
        for account in (ONE, TWO):
            service.set_presence(draft.session, "m2", Presence.AUTOPICK, account)
        theirs = await service.availability(draft.session, "m3", client=TWO)

        service.set_presence(draft.session, "m2", Presence.AUTO, ONE)

        assert await service.availability(draft.session, "m3", client=TWO) is theirs
    finally:
        await service.close()


async def test_deleting_an_account_drops_the_reports_made_from_its_words() -> None:
    marked, other = Followed("d1"), Followed("d2")
    service = PredictionService(Workshop().predictor_for, QUICK)
    try:
        service.set_presence(marked.session, "m2", Presence.AUTOPICK, ONE)
        report = await service.availability(marked.session, "m3", client=ONE)
        await service.availability(other.session, "m3")
        notified = (marked.notified, other.notified)

        assert service.forget(1) == 1

        assert not service.is_current(marked.session, report, ONE)
        assert service.recent(marked.session, "m3", ONE) is None
        assert (marked.notified, other.notified) == (notified[0] + 1, notified[1])
    finally:
        await service.close()


async def test_a_closed_service_reads_no_room_list() -> None:
    asked: list[DraftContext] = []

    async def room(context: DraftContext) -> Mapping[str, float] | None:
        asked.append(context)
        return {"p000": 1.0}

    service = PredictionService(Workshop().predictor_for, QUICK, room_list=room)
    await service.close()

    assert await service.room_places(Followed().context) is None
    assert asked == []


async def test_a_server_that_reads_no_room_list_says_nothing_about_it(
    caplog: pytest.LogCaptureFixture,
) -> None:
    service = PredictionService(Workshop().predictor_for, QUICK)

    assert await service.room_places(Followed().context) is None
    assert "could not be read" not in caplog.text


async def test_why_there_are_no_starting_styles_is_passed_on() -> None:
    async def nothing(context: DraftContext) -> tuple[Mapping[str, Array], HistoryReport]:
        return {}, no_history(context, "nobody here has drafted before")

    service = PredictionService(Workshop().predictor_for, QUICK, history=nothing)
    try:
        styles = await service.starting_styles(Followed().context)

        assert styles == ({}, "nobody here has drafted before")
    finally:
        await service.close()


class OneAtATime(Workshop):
    """Lets the simulations through one by one, as the test says."""

    def __init__(self) -> None:
        super().__init__()
        self.turns = threading.Semaphore(0)

    def predictor_for(self, context: DraftContext) -> LivePredictor:
        if not self.turns.acquire(timeout=10):
            raise RuntimeError("the test never let the worker go")
        return super().predictor_for(context)


async def test_a_client_still_counts_what_runs_after_one_of_its_simulations_is_done() -> None:
    workshop = OneAtATime()
    limits = PredictionLimits(runs=200, workers=1, timeout_seconds=8.0, max_queued=5, per_client=2)
    service = PredictionService(workshop.predictor_for, limits)
    drafts = [Followed(f"d{n}") for n in range(4)]

    def ask(draft: Followed) -> asyncio.Task[object]:
        return asyncio.create_task(service.availability(draft.session, "m2", client="one"))

    try:
        first, second = ask(drafts[0]), ask(drafts[1])
        await settle()
        workshop.turns.release()
        await first
        await settle()
        third = ask(drafts[2])  # the second and this one: two again
        await settle()

        with pytest.raises(PredictionBusyError, match="your earlier predictions"):
            await asyncio.wait_for(ask(drafts[3]), 1)
    finally:
        workshop.turns.release(5)
        await asyncio.gather(second, third)
        await service.close()


async def test_closing_does_not_wait_for_a_running_simulation() -> None:
    workshop, draft = Workshop(), Followed()
    service = PredictionService(workshop.predictor_for, QUICK)
    workshop.hold()
    waiting = asyncio.create_task(service.availability(draft.session, "m2"))
    try:
        await workshop.wait_started()

        started = time.monotonic()
        await service.close()

        assert time.monotonic() - started < 5  # the held worker gives up after 10
        assert workshop.at_once == 1
    finally:
        workshop.gate.set()
        with pytest.raises(PredictionBusyError):
            await waiting
