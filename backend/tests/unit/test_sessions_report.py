"""The report service: one calculation per finished draft, off the event loop, kept,
bounded, and only for drafts there is advice for."""

from __future__ import annotations

import asyncio
import threading
from collections.abc import Iterator
from typing import Any

import pytest

from ontheclock.domain.enums import DraftType
from ontheclock.engine import DraftEngine
from ontheclock.recommend.live import AdviceUnavailableError
from ontheclock.report.build import report_draft
from ontheclock.report.simulate import SimSettings
from ontheclock.sessions import report as report_module
from ontheclock.sessions.advice import AdviceBusyError, AdviceNotSetUpError, AdviceService
from ontheclock.sessions.report import ReportLimits, ReportService
from tests.unit.test_sessions_advice import Followed, Odds, Sleeper, draft_season, service_with

SIM = SimSettings(seasons=200, schedules=20)


def finished(draft_id: str = "d1") -> Followed:
    followed = Followed(draft_id)
    for _ in range(8):  # two teams, four rounds
        followed.pick()
    assert followed.engine.is_complete()
    return followed


class Hold:
    """Holds the worker thread inside the report calculation until let go."""

    def __init__(self) -> None:
        self.gate = threading.Event()
        self.gate.set()
        self.started = threading.Event()
        self.threads: list[str] = []
        self.calls = 0

    def __call__(self, engine: DraftEngine, *args: Any, **kwargs: Any) -> Any:
        self.calls += 1
        self.threads.append(threading.current_thread().name)
        self.started.set()
        if not self.gate.wait(10):
            raise RuntimeError("the test never let the worker go")
        return report_draft(engine, *args, **kwargs)

    async def wait_started(self) -> None:
        for _ in range(1000):
            if self.started.is_set():
                return
            await asyncio.sleep(0.005)
        raise AssertionError("no calculation started")


@pytest.fixture
def hold(monkeypatch: pytest.MonkeyPatch) -> Iterator[Hold]:
    held = Hold()
    monkeypatch.setattr(report_module, "report_draft", held)
    yield held
    held.gate.set()


def reports(advice: AdviceService | None = None, **limits: Any) -> ReportService:
    return ReportService(
        advice or service_with(Sleeper()), ReportLimits(**limits) if limits else None, sim=SIM
    )


async def test_a_finished_draft_gets_its_report_from_the_advices_projections(
    hold: Hold,
) -> None:
    followed, sleeper = finished(), Sleeper()
    advice = service_with(sleeper)
    service = reports(advice)
    try:
        served = await service.report(followed.session)
        report = served.report
        assert (report.draft_id, report.engine_version) == ("d1", 8)
        assert report.draft_type is DraftType.SNAKE
        assert report.seasons == SIM.seasons
        assert {team.manager_id for team in report.teams} == {"m1", "m2"}
        # m1 picked first in every pair: the better roster.
        assert report.teams[0].manager_id == "m1"
        # The platform's list places players by "adp_*" fields; the made-up rows have
        # none, so there is no market view.
        assert all(team.market is None for team in report.teams)
        assert (served.projections.season, served.projections.players) == ("2027", 40)
        assert served.research is None
        assert sleeper.calls == ["2027"]
        assert hold.threads
        assert all(name.startswith("report") for name in hold.threads)
    finally:
        await service.close()
        await advice.close()


async def test_no_report_while_the_draft_is_on() -> None:
    followed = Followed()
    followed.pick()
    service = reports()
    try:
        with pytest.raises(AdviceUnavailableError, match="not over"):
            await service.report(followed.session)
        assert service.calculations == 0
    finally:
        await service.close()


async def test_no_report_where_there_is_no_advice() -> None:
    advice = AdviceService(None, Odds().service, today=draft_season)
    service = reports(advice)
    try:
        with pytest.raises(AdviceNotSetUpError):
            await service.report(finished().session)
    finally:
        await service.close()


async def test_no_report_for_a_season_there_is_no_advice_for() -> None:
    followed = Followed(season="2019")
    for _ in range(8):
        followed.pick()
    service = reports()
    try:
        with pytest.raises(AdviceUnavailableError, match="seasons only"):
            await service.report(followed.session)
    finally:
        await service.close()


async def test_everyone_asking_at_the_end_shares_one_calculation_which_is_kept(
    hold: Hold,
) -> None:
    followed = finished()
    service = reports()
    try:
        hold.gate.clear()
        asks = [asyncio.create_task(service.report(followed.session)) for _ in range(5)]
        await hold.wait_started()
        hold.gate.set()
        results = await asyncio.gather(*asks)
        assert all(result is results[0] for result in results)
        assert (service.calculations, hold.calls) == (1, 1)
        again = await service.report(followed.session)
        assert again is results[0]
        assert service.calculations == 1
    finally:
        await service.close()


async def test_a_request_gives_up_after_a_while_and_the_result_is_there_for_the_retry(
    hold: Hold,
) -> None:
    followed = finished()
    service = reports(timeout_seconds=0.05)
    try:
        hold.gate.clear()
        with pytest.raises(AdviceBusyError, match="still being worked out"):
            await service.report(followed.session)
        hold.gate.set()
        for _ in range(200):
            await asyncio.sleep(0.01)
            try:
                served = await service.report(followed.session)
            except AdviceBusyError:
                continue
            break
        else:
            raise AssertionError("the report never came")
        assert served.report.draft_id == "d1"
        assert service.calculations == 1
    finally:
        await service.close()


async def test_only_so_many_reports_are_worked_out_at_once(hold: Hold) -> None:
    service = reports(workers=1, max_queued=1, timeout_seconds=0.05)
    drafts = [finished(f"d{n}") for n in range(3)]
    try:
        hold.gate.clear()
        for followed in drafts[:2]:
            with pytest.raises(AdviceBusyError, match="still being worked out"):
                await service.report(followed.session)
        with pytest.raises(AdviceBusyError, match="busy with other reports"):
            await service.report(drafts[2].session)
        assert service.calculations == 2
    finally:
        hold.gate.set()
        await service.close()


async def test_only_so_many_reports_are_kept() -> None:
    service = reports(max_kept=2)
    try:
        for n in range(4):
            await service.report(finished(f"d{n}").session)
        assert list(service._kept) == ["d2", "d3"]
    finally:
        await service.close()


async def test_a_closed_service_turns_requests_away() -> None:
    service = reports()
    await service.close()
    with pytest.raises(AdviceBusyError, match="shutting down"):
        await service.report(finished().session)


def test_limits_are_checked() -> None:
    with pytest.raises(ValueError, match="workers"):
        ReportLimits(workers=0)
    with pytest.raises(ValueError, match="timeout"):
        ReportLimits(timeout_seconds=0)
