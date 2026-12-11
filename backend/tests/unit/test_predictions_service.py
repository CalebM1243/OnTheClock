"""The prediction service: simulations off the event loop, shared, bounded, cached.

The predictor is the real one (a tiny model, a few hundred simulated drafts). Where a
test needs a simulation to take its time, the worker waits on an event the test holds.
"""

from __future__ import annotations

import asyncio
import json
import logging
import threading
from pathlib import Path
from typing import cast

import pytest

from ontheclock.domain.enums import DraftType
from ontheclock.domain.events import PickMade
from ontheclock.domain.models import DraftContext
from ontheclock.engine import DraftEngine
from ontheclock.prediction.dataset import AdpBook
from ontheclock.prediction.live import LivePredictor, PredictionUnavailableError
from ontheclock.prediction.models import save_model
from ontheclock.prediction.synthetic import LINEUP
from ontheclock.sessions import DraftSession
from ontheclock.sessions.predictions import (
    RELOAD_AFTER_SECONDS,
    ModelStore,
    PredictionBusyError,
    PredictionLimits,
    PredictionService,
    PredictionsNotSetUpError,
)
from tests.factories import make_context, make_pick, make_player
from tests.prediction_helpers import follower, make_table, position_of

LINEUP_LIST = [slot for slot, count in LINEUP.items() for _ in range(count)]
QUICK = PredictionLimits(runs=200, workers=2, timeout_seconds=5.0)


class Followed:
    """What the service needs of a session: the draft's id and its live engine."""

    def __init__(self, draft_id: str = "d1", draft_type: DraftType = DraftType.SNAKE) -> None:
        self.draft_id = draft_id
        self.context = make_context(
            teams=4, rounds=6, lineup=LINEUP_LIST, draft_id=draft_id, draft_type=draft_type
        )
        self.engine = DraftEngine(self.context)
        self.made = 0

    def pick(self) -> None:
        """The next pick takes the best player left."""
        self.made += 1
        player_id = f"p{self.made - 1:03d}"
        player = make_player(player_id, position_of(player_id))
        self.engine.apply(PickMade(pick=make_pick(self.context, self.made, player)))

    @property
    def session(self) -> DraftSession:
        return cast(DraftSession, self)


class Workshop:
    """A predictor factory the test can watch and hold up."""

    def __init__(self) -> None:
        self.calls = 0
        self.engines: list[DraftEngine] = []
        self.gate = threading.Event()
        self.gate.set()
        self.started = threading.Event()
        self.error: Exception | None = None
        self.threads: set[str] = set()
        self.at_once = self.most_at_once = 0
        self._lock = threading.Lock()

    def predictor_for(self, context: DraftContext) -> LivePredictor:
        with self._lock:
            self.calls += 1
            self.at_once += 1
            self.most_at_once = max(self.most_at_once, self.at_once)
            self.threads.add(threading.current_thread().name)
        self.started.set()
        try:
            if not self.gate.wait(10):  # a test that forgets to open it fails, not hangs
                raise RuntimeError("the test never let the worker go")
            if self.error is not None:
                raise self.error
            return LivePredictor(follower(8.0), make_table(), runs=200)
        finally:
            with self._lock:
                self.at_once -= 1

    def hold(self) -> None:
        self.gate.clear()
        self.started.clear()

    async def wait_started(self) -> None:
        for _ in range(500):
            if self.started.is_set():
                return
            await asyncio.sleep(0.005)
        raise AssertionError("no simulation started")


async def settle() -> None:
    for _ in range(25):
        await asyncio.sleep(0)


async def test_a_report_is_worked_out_on_a_worker_thread_from_a_copy() -> None:
    workshop, draft = Workshop(), Followed()
    draft.pick()
    service = PredictionService(workshop.predictor_for, QUICK)
    try:
        report = await service.availability(draft.session, "m3")
        assert (report.draft_id, report.manager_id) == ("d1", "m3")
        assert report.engine_version == draft.engine.version
        assert report.runs == 200
        assert report.next_pick_no == 3
        assert "p000" not in {player.player_id for player in report.players}
        assert all(name.startswith("prediction") for name in workshop.threads)
        assert threading.current_thread().name not in workshop.threads
        assert service.simulations == 1
        assert len(service) == 1
    finally:
        await service.close()


async def test_the_report_is_kept_until_the_draft_changes() -> None:
    workshop, draft = Workshop(), Followed()
    service = PredictionService(workshop.predictor_for, QUICK)
    try:
        first = await service.availability(draft.session, "m2")
        for _ in range(5):
            assert await service.availability(draft.session, "m2") is first
        assert service.simulations == 1
        other = await service.availability(draft.session, "m4")  # another team: its own
        assert other.manager_id == "m4"
        assert service.simulations == 2
        draft.pick()
        second = await service.availability(draft.session, "m2")
        assert second.engine_version == draft.engine.version > first.engine_version
        assert service.simulations == 3
        assert await service.availability(draft.session, "m2") is second
    finally:
        await service.close()


async def test_the_same_state_gives_the_same_report_on_any_server() -> None:
    draft = Followed()
    draft.pick()
    reports = []
    for _ in range(2):
        service = PredictionService(Workshop().predictor_for, QUICK)
        try:
            reports.append(await service.availability(draft.session, "m4"))
        finally:
            await service.close()
    assert reports[0] == reports[1]
    assert any(0 < player.p_next < 1 for player in reports[0].players)  # not a trivial case


async def test_a_room_asking_at_once_starts_one_simulation() -> None:
    workshop, draft = Workshop(), Followed()
    service = PredictionService(workshop.predictor_for, QUICK)
    try:
        workshop.hold()
        asking = [asyncio.create_task(service.availability(draft.session, "m2")) for _ in range(8)]
        await workshop.wait_started()
        await settle()
        assert service.simulations == 1
        workshop.gate.set()
        reports = await asyncio.gather(*asking)
        assert all(report is reports[0] for report in reports)
        assert workshop.calls == 1
    finally:
        workshop.gate.set()
        await service.close()


async def test_only_so_many_run_at_once_and_a_waiting_one_takes_the_board_as_it_then_is() -> None:
    workshop, draft = Workshop(), Followed()
    service = PredictionService(workshop.predictor_for, PredictionLimits(runs=200, workers=1))
    try:
        workshop.hold()
        first = asyncio.create_task(service.availability(draft.session, "m1"))
        await workshop.wait_started()
        second = asyncio.create_task(service.availability(draft.session, "m2"))
        await settle()
        assert service.simulations == 1  # the second is waiting for the worker
        draft.pick()  # the draft moves on while it waits
        workshop.gate.set()
        early, late = await asyncio.gather(first, second)
        assert early.engine_version == 0
        assert late.engine_version == draft.engine.version == 1
        assert workshop.most_at_once == 1
        assert service.simulations == 2
    finally:
        workshop.gate.set()
        await service.close()


async def test_a_slow_simulation_tells_the_request_to_come_back_and_keeps_going() -> None:
    workshop, draft = Workshop(), Followed()
    limits = PredictionLimits(runs=200, workers=1, timeout_seconds=0.05)
    service = PredictionService(workshop.predictor_for, limits)
    try:
        workshop.hold()
        with pytest.raises(PredictionBusyError, match="try again in a moment"):
            await service.availability(draft.session, "m2")
        with pytest.raises(PredictionBusyError):  # the retry joins the same simulation
            await service.availability(draft.session, "m2")
        assert service.simulations == 1
        workshop.gate.set()
        for _ in range(400):
            if draft.session.draft_id in service._drafts and service._drafts["d1"].reports:
                break
            await asyncio.sleep(0.005)
        report = await service.availability(draft.session, "m2")
        assert report.manager_id == "m2"
        assert service.simulations == 1  # it was there waiting
    finally:
        workshop.gate.set()
        await service.close()


async def test_a_draft_that_cannot_be_predicted_says_why_to_everyone_waiting() -> None:
    workshop, draft = Workshop(), Followed()
    workshop.error = PredictionUnavailableError("dynasty drafts are not predicted yet")
    service = PredictionService(workshop.predictor_for, QUICK)
    try:
        workshop.hold()
        asking = [asyncio.create_task(service.availability(draft.session, "m2")) for _ in range(3)]
        await workshop.wait_started()
        workshop.gate.set()
        results = await asyncio.gather(*asking, return_exceptions=True)
        assert [str(r) for r in results] == ["dynasty drafts are not predicted yet"] * 3
        assert all(isinstance(r, PredictionUnavailableError) for r in results)
        # Remembered while the draft stands as it does: asking again, for any team,
        # gets the reason without taking a worker.
        workshop.error = None
        for manager_id in ("m2", "m3"):
            with pytest.raises(PredictionUnavailableError, match="dynasty drafts"):
                await service.availability(draft.session, manager_id)
        assert (workshop.calls, service.simulations, service.pending) == (1, 1, 0)
        draft.pick()  # the draft changed: looked at again
        assert (await service.availability(draft.session, "m2")).manager_id == "m2"
    finally:
        workshop.gate.set()
        await service.close()


async def test_an_auction_has_no_board_columns_so_there_is_nobody_to_ask_for() -> None:
    draft = Followed(draft_type=DraftType.AUCTION)
    service = PredictionService(Workshop().predictor_for, QUICK)
    try:
        with pytest.raises(KeyError, match="no manager 'm1' in draft d1"):
            await service.availability(draft.session, "m1")
    finally:
        await service.close()


async def test_a_manager_who_is_not_in_the_draft_is_an_error_not_a_simulation() -> None:
    workshop, draft = Workshop(), Followed()
    service = PredictionService(workshop.predictor_for, QUICK)
    try:
        with pytest.raises(KeyError, match="no manager 'nobody' in draft d1"):
            await service.availability(draft.session, "nobody")
        assert service.simulations == 0
    finally:
        await service.close()


async def test_a_crash_in_a_simulation_is_reported_and_leaves_nothing_stuck(
    caplog: pytest.LogCaptureFixture,
) -> None:
    workshop, draft = Workshop(), Followed()
    workshop.error = ZeroDivisionError("secret detail 123456789")
    service = PredictionService(workshop.predictor_for, QUICK)
    try:
        with (
            caplog.at_level(logging.ERROR, logger="ontheclock.sessions.predictions"),
            pytest.raises(ZeroDivisionError),
        ):
            await service.availability(draft.session, "m2")
        await settle()
        assert "prediction for draft d1 failed (ZeroDivisionError)" in caplog.text
        assert "secret detail" not in caplog.text
        workshop.error = None
        assert (await service.availability(draft.session, "m2")).manager_id == "m2"
    finally:
        await service.close()


async def test_a_new_session_for_the_same_draft_starts_from_nothing() -> None:
    workshop = Workshop()
    service = PredictionService(workshop.predictor_for, QUICK)
    try:
        old = Followed()
        before = await service.availability(old.session, "m2")
        again = Followed()  # the feed was dropped and started again: versions restart
        assert again.engine.version == old.engine.version
        after = await service.availability(again.session, "m2")
        assert after is not before
        assert service.simulations == 2
        assert len(service) == 1
    finally:
        await service.close()


async def test_a_new_session_drops_the_old_ones_running_simulation() -> None:
    workshop = Workshop()
    service = PredictionService(workshop.predictor_for, QUICK)
    try:
        old = Followed()
        workshop.hold()
        stale = asyncio.create_task(service.availability(old.session, "m2"))
        await workshop.wait_started()
        again = Followed()
        fresh = asyncio.create_task(service.availability(again.session, "m2"))
        await settle()
        workshop.gate.set()
        # Not a cancellation (the web server would answer 500): come back, and the
        # retry is answered from the new feed.
        with pytest.raises(PredictionBusyError, match="feed restarted; try again"):
            await stale
        report = await fresh
        assert report.manager_id == "m2"
        assert service._drafts["d1"].session is again.session
        assert service._drafts["d1"].reports == {"m2": report}
    finally:
        workshop.gate.set()
        await service.close()


async def test_a_draft_with_a_simulation_running_is_not_dropped_to_make_room() -> None:
    workshop = Workshop()
    limits = PredictionLimits(runs=200, workers=4, max_drafts=1)
    service = PredictionService(workshop.predictor_for, limits)
    try:
        busy, other = Followed("busy"), Followed("other")
        workshop.hold()
        first = asyncio.create_task(service.availability(busy.session, "m1"))
        await workshop.wait_started()
        second = asyncio.create_task(service.availability(other.session, "m1"))
        await settle()
        assert list(service._drafts) == ["busy", "other"]  # over the limit, for now
        workshop.gate.set()
        await asyncio.gather(first, second)
        await service.availability(other.session, "m1")
        assert list(service._drafts) == ["other"]
    finally:
        workshop.gate.set()
        await service.close()


async def test_reports_are_kept_for_only_so_many_drafts() -> None:
    workshop = Workshop()
    limits = PredictionLimits(runs=200, workers=2, max_drafts=3)
    service = PredictionService(workshop.predictor_for, limits)
    try:
        drafts = [Followed(f"d{n}") for n in range(5)]
        for draft in drafts[:3]:
            await service.availability(draft.session, "m1")
        await service.availability(drafts[0].session, "m1")  # d0 is the most recent now
        await service.availability(drafts[3].session, "m1")
        assert list(service._drafts) == ["d2", "d0", "d3"]
        await service.availability(drafts[4].session, "m1")
        assert list(service._drafts) == ["d0", "d3", "d4"]
        assert service.simulations == 5
    finally:
        await service.close()


async def test_a_server_without_models_says_predictions_are_not_set_up() -> None:
    service = PredictionService(None, QUICK)
    try:
        with pytest.raises(PredictionsNotSetUpError, match="not set up on this server"):
            await service.availability(Followed().session, "m1")
    finally:
        await service.close()


async def test_closing_drops_what_is_running_and_refuses_what_comes_after() -> None:
    workshop, draft = Workshop(), Followed()
    service = PredictionService(workshop.predictor_for, QUICK)
    workshop.hold()
    waiting = asyncio.create_task(service.availability(draft.session, "m2"))
    await workshop.wait_started()
    await service.close()
    with pytest.raises(PredictionBusyError, match="shutting down"):
        await waiting
    with pytest.raises(PredictionBusyError, match="shutting down"):
        await service.availability(draft.session, "m2")
    assert (len(service), service.pending) == (0, 0)
    workshop.gate.set()  # the worker thread finishes on its own
    await settle()
    tasks = [t for t in asyncio.all_tasks() if t is not asyncio.current_task()]
    assert not [t for t in tasks if t.get_name().startswith("prediction-")]
    await service.close()  # twice is fine


@pytest.mark.parametrize(
    "limits",
    [
        {"runs": 0},
        {"runs": 10**9},
        {"workers": 0},
        {"workers": 17},
        {"timeout_seconds": 0},
        {"max_drafts": 0},
        {"max_queued": -1},
        {"per_client": 0},
    ],
)
def test_limits_cannot_be_switched_off(limits: dict[str, float]) -> None:
    with pytest.raises(ValueError, match="must be"):
        PredictionLimits(**limits)  # type: ignore[arg-type]


def test_the_queue_is_twice_the_workers_unless_told_otherwise() -> None:
    assert PredictionLimits(workers=3).capacity == 9
    assert PredictionLimits(workers=3, max_queued=1).capacity == 4
    assert PredictionLimits(workers=3, max_queued=0).capacity == 3


# ------------------------------------------------------- a short, shared queue


async def test_a_flood_queues_a_few_simulations_and_the_rest_are_told_to_come_back() -> None:
    workshop = Workshop()
    limits = PredictionLimits(runs=200, workers=2, timeout_seconds=5.0, max_queued=2)
    service = PredictionService(workshop.predictor_for, limits)
    drafts = [Followed(f"d{n}") for n in range(10)]
    try:
        workshop.hold()
        # Every team of ten drafts at once, each request from somewhere else.
        asking = [
            asyncio.create_task(
                service.availability(draft.session, manager_id, client=f"{draft.draft_id}-{slot}")
            )
            for draft in drafts
            for slot, manager_id in draft.context.slot_to_manager_id.items()
        ]
        await workshop.wait_started()
        await settle()
        turned_away = [task for task in asking if task.done()]
        assert len(asking) == 40
        assert len(turned_away) == 36  # at once, not after waiting
        for task in turned_away:
            with pytest.raises(PredictionBusyError, match="busy with other predictions"):
                task.result()
        assert (service.pending, service.simulations) == (4, 2)

        # Nothing was queued for those who were turned away: when the workers are let
        # go, four simulations run, and a request for a fresh team is answered in time.
        workshop.gate.set()
        reports = await asyncio.gather(*(task for task in asking if task not in turned_away))
        assert len(reports) == 4
        await settle()
        assert (service.pending, service.simulations) == (0, 4)
        fresh = await asyncio.wait_for(service.availability(drafts[9].session, "m4"), 2.0)
        assert fresh.manager_id == "m4"
        assert service.simulations == 5
    finally:
        workshop.gate.set()
        await service.close()


async def test_one_client_cannot_fill_the_queue() -> None:
    workshop = Workshop()
    limits = PredictionLimits(runs=200, workers=1, timeout_seconds=5.0, max_queued=3, per_client=2)
    service = PredictionService(workshop.predictor_for, limits)
    drafts = [Followed(f"d{n}") for n in range(5)]
    try:
        workshop.hold()
        greedy = [
            asyncio.create_task(service.availability(draft.session, manager_id, client="greedy"))
            for draft in drafts
            for manager_id in ("m1", "m2", "m3", "m4")
        ]
        await workshop.wait_started()
        await settle()
        refused = [task for task in greedy if task.done()]
        assert len(refused) == 18
        for task in refused:
            with pytest.raises(PredictionBusyError, match="your earlier predictions are still"):
                task.result()
        assert service.pending == 2  # room for two more

        # Someone else still gets a place, and is answered when the worker is free.
        mine = asyncio.create_task(service.availability(drafts[4].session, "m4", client="me"))
        await settle()
        assert not mine.done()
        assert service.pending == 3
        # Joining a simulation someone else started costs the greedy client nothing.
        joined = asyncio.create_task(service.availability(drafts[4].session, "m4", client="greedy"))
        await settle()
        assert not joined.done()
        assert service.pending == 3

        workshop.gate.set()
        assert (await mine) is (await joined)
        await asyncio.gather(*(task for task in greedy if task not in refused))
        await settle()
        assert service.pending == 0
        assert service._by_client == {}  # every place was given back
        again = await service.availability(drafts[3].session, "m3", client="greedy")
        assert again.manager_id == "m3"
    finally:
        workshop.gate.set()
        await service.close()


async def test_a_waiting_simulation_nobody_waits_for_any_more_is_dropped() -> None:
    workshop, draft = Workshop(), Followed()
    limits = PredictionLimits(runs=200, workers=1, timeout_seconds=0.05)
    service = PredictionService(workshop.predictor_for, limits)
    try:
        workshop.hold()
        first = asyncio.create_task(service.availability(draft.session, "m1", client="a"))
        await workshop.wait_started()
        with pytest.raises(PredictionBusyError, match="still being worked out"):
            await service.availability(draft.session, "m2", client="b")
        with pytest.raises(PredictionBusyError):
            await first
        await settle()
        # The one with a worker carries on; the one that never got a worker is gone,
        # and so is its claim on its client's share.
        assert (service.pending, service.simulations) == (1, 1)
        assert service._by_client == {"a": 1}
        workshop.gate.set()
        for _ in range(400):
            if not service.pending:
                break
            await asyncio.sleep(0.005)
        await settle()
        assert service.simulations == 1  # nothing ran for m2
        assert set(service._drafts["d1"].reports) == {"m1"}
    finally:
        workshop.gate.set()
        await service.close()


async def test_a_request_that_goes_away_leaves_the_simulation_to_the_others() -> None:
    workshop, draft = Workshop(), Followed()
    service = PredictionService(workshop.predictor_for, PredictionLimits(runs=200, workers=1))
    try:
        workshop.hold()
        working = asyncio.create_task(service.availability(draft.session, "m1"))
        await workshop.wait_started()
        staying = asyncio.create_task(service.availability(draft.session, "m2"))
        leaving = asyncio.create_task(service.availability(draft.session, "m2"))
        alone = asyncio.create_task(service.availability(draft.session, "m3"))
        await settle()
        assert service.pending == 3
        leaving.cancel()  # the client hung up
        alone.cancel()
        for gone in (leaving, alone):
            with pytest.raises(asyncio.CancelledError):  # its own cancellation, as is
                await gone
        await settle()
        assert service.pending == 2  # m3 had nobody else and no worker yet
        workshop.gate.set()
        assert (await working).manager_id == "m1"
        assert (await staying).manager_id == "m2"
        assert service.simulations == 2
    finally:
        workshop.gate.set()
        await service.close()


async def test_asking_again_right_after_a_simulation_was_dropped_starts_a_new_one() -> None:
    workshop, draft = Workshop(), Followed()
    service = PredictionService(workshop.predictor_for, PredictionLimits(runs=200, workers=1))
    try:
        workshop.hold()
        working = asyncio.create_task(service.availability(draft.session, "m1"))
        await workshop.wait_started()
        leaving = asyncio.create_task(service.availability(draft.session, "m2"))
        await settle()
        leaving.cancel()
        with pytest.raises(asyncio.CancelledError):
            await leaving
        # Straight away, before the dropped simulation has been cleared away: the
        # request must not be tied to it.
        dropped = service._drafts["d1"].running["m2"]
        assert dropped.task.done()
        workshop.gate.set()
        report = await service.availability(draft.session, "m2")
        assert report.manager_id == "m2"
        assert (await working).manager_id == "m1"
        await settle()
        assert service.pending == 0
        assert service._drafts["d1"].running == {}
    finally:
        workshop.gate.set()
        await service.close()


async def test_a_worker_is_busy_until_its_thread_has_finished() -> None:
    workshop = Workshop()
    service = PredictionService(workshop.predictor_for, PredictionLimits(runs=200, workers=1))
    try:
        old = Followed()
        workshop.hold()
        stale = asyncio.create_task(service.availability(old.session, "m2"))
        await workshop.wait_started()
        again = Followed()
        fresh = asyncio.create_task(service.availability(again.session, "m2"))
        await settle()
        with pytest.raises(PredictionBusyError):
            await stale
        # The dropped simulation's thread is still at work, so the new one has not
        # taken its copy of the board yet.
        assert (service.simulations, service.pending) == (1, 1)
        again.pick()
        workshop.gate.set()
        report = await fresh
        assert report.engine_version == again.engine.version == 1
        assert workshop.most_at_once == 1
    finally:
        workshop.gate.set()
        await service.close()


async def test_a_simulation_that_cannot_start_gives_its_worker_back(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    workshop, draft = Workshop(), Followed()
    service = PredictionService(workshop.predictor_for, PredictionLimits(runs=200, workers=1))
    try:

        def no_copy() -> DraftEngine:
            raise RuntimeError("no copy today")

        real = draft.engine.copy
        monkeypatch.setattr(draft.engine, "copy", no_copy)
        with caplog.at_level(logging.ERROR), pytest.raises(RuntimeError, match="no copy today"):
            await service.availability(draft.session, "m1")
        assert "prediction for draft d1 failed (RuntimeError)" in caplog.text
        await settle()
        assert (service.pending, service.simulations) == (0, 0)
        monkeypatch.setattr(draft.engine, "copy", real)
        report = await asyncio.wait_for(service.availability(draft.session, "m1"), 5.0)
        assert report.manager_id == "m1"
    finally:
        await service.close()


# ------------------------------------------------------------------ the models


def write_models(folder: Path, *, max_rounds: object = 22) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    save_model(follower(8.0), folder / "archetypes.json")
    book = AdpBook({"2027": make_table(key="2027")})
    (folder / "adp.json").write_text(json.dumps(book.to_dict(history=False)))
    (folder / "report.json").write_text(json.dumps({"info": {"max_rounds": max_rounds}}))


def test_the_models_folder_is_read_once_and_shared(tmp_path: Path) -> None:
    write_models(tmp_path)
    store = ModelStore(tmp_path, runs=300)
    context = make_context(teams=4, rounds=6, lineup=LINEUP_LIST)
    first = store.predictor_for(context)
    (tmp_path / "archetypes.json").unlink()  # not read again
    second = store.predictor_for(context)
    assert first.model is second.model
    assert (first.runs, first.max_rounds, first.adp.key) == (300, 22, "2027")


def test_a_missing_or_broken_models_folder_is_a_reason_not_a_crash(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    context = make_context(teams=4, rounds=6, lineup=LINEUP_LIST)
    store = ModelStore(tmp_path / "models")
    with pytest.raises(PredictionsNotSetUpError, match=r"models folder has no archetypes\.json"):
        store.predictor_for(context)
    # Filled in later, it works without a restart.
    write_models(tmp_path / "models")
    assert store.predictor_for(context).runs == 3000

    broken = tmp_path / "broken"
    write_models(broken)
    (broken / "archetypes.json").write_text('{"kind": "nothing we know", "x": 123456789}')
    with pytest.raises(PredictionsNotSetUpError, match="models could not be read") as raised:
        ModelStore(broken).predictor_for(context)
    assert "123456789" not in str(raised.value)
    assert "the models folder could not be read" in caplog.text
    no_adp = tmp_path / "no-adp"
    write_models(no_adp)
    (no_adp / "adp.json").unlink()
    with pytest.raises(PredictionsNotSetUpError, match="models folder has no adp") as raised:
        ModelStore(no_adp).predictor_for(context)
    assert str(tmp_path) not in str(raised.value)  # no path of the server's


def test_a_models_folder_that_failed_to_parse_is_left_alone_for_a_while(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    context = make_context(teams=4, rounds=6, lineup=LINEUP_LIST)
    write_models(tmp_path)
    good = (tmp_path / "archetypes.json").read_text()
    (tmp_path / "archetypes.json").write_text("{ not json")
    now = [1000.0]
    store = ModelStore(tmp_path, clock=lambda: now[0])
    with pytest.raises(PredictionsNotSetUpError, match="could not be read"):
        store.predictor_for(context)
    (tmp_path / "archetypes.json").write_text(good)  # repaired straight away
    now[0] += RELOAD_AFTER_SECONDS - 1
    with pytest.raises(PredictionsNotSetUpError, match="could not be read"):
        store.predictor_for(context)  # not looked at again yet
    assert caplog.text.count("the models folder could not be read") == 1
    now[0] += 1
    assert store.predictor_for(context).runs == 3000


def test_the_store_answers_for_the_boards_its_models_were_fitted_on(tmp_path: Path) -> None:
    write_models(tmp_path, max_rounds=5)
    store = ModelStore(tmp_path)
    with pytest.raises(PredictionUnavailableError, match="more than 5 rounds"):
        store.predictor_for(make_context(teams=4, rounds=6, lineup=LINEUP_LIST))
    assert store.predictor_for(make_context(teams=4, rounds=5, lineup=LINEUP_LIST)).max_rounds == 5
    with pytest.raises(PredictionUnavailableError, match="no ADP for the 2030 season"):
        store.predictor_for(make_context(teams=4, rounds=5, lineup=LINEUP_LIST, season="2030"))


async def test_the_service_and_the_store_together(tmp_path: Path) -> None:
    write_models(tmp_path)
    store = ModelStore(tmp_path, runs=200)
    service = PredictionService(store.predictor_for, QUICK)
    try:
        draft = Followed()
        draft.pick()
        report = await service.availability(draft.session, "m4")
        assert (report.model_name, report.adp_key, report.runs) == ("follower8.0", "2027", 200)
        deep = Followed("deep")
        deep.engine = DraftEngine(make_context(teams=4, rounds=23, lineup=LINEUP_LIST))
        for _ in range(2):  # the second time from memory
            with pytest.raises(PredictionUnavailableError, match="more than 22 rounds"):
                await service.availability(deep.session, "m1")
        assert service.simulations == 2
    finally:
        await service.close()


async def test_a_server_whose_models_are_missing_is_not_held_against_the_draft(
    tmp_path: Path,
) -> None:
    store = ModelStore(tmp_path, runs=200)
    service = PredictionService(store.predictor_for, QUICK)
    try:
        draft = Followed()
        with pytest.raises(PredictionsNotSetUpError, match="has no archetypes"):
            await service.availability(draft.session, "m1")
        write_models(tmp_path)  # same draft, same pick: it works once the folder does
        assert (await service.availability(draft.session, "m1")).manager_id == "m1"
    finally:
        await service.close()
