"""The report service's quiet edges: what it logs, and what closing waits for."""

from __future__ import annotations

import asyncio
import logging
import time
from typing import Any

import pytest

from ontheclock.engine import DraftEngine
from ontheclock.sessions import report as report_module
from tests.unit.test_sessions_advice import Sleeper, service_with
from tests.unit.test_sessions_report import Hold, finished, hold, reports

__all__ = ["hold"]  # a fixture from the service's tests


async def test_a_pasted_drafts_id_is_not_logged(caplog: pytest.LogCaptureFixture) -> None:
    advice = service_with(Sleeper())
    service = reports(advice)
    followed = finished("private-42")
    try:
        inputs = await advice.inputs(followed.session, owner=False)
        with caplog.at_level(logging.INFO, "ontheclock.sessions.report"):
            await service.grade(followed.engine, inputs, seconds=30)

        assert "draft report for a pasted draft" in caplog.text
        assert "private-42" not in caplog.text
    finally:
        await service.close()
        await advice.close()


async def test_a_failed_report_nobody_waited_for_is_logged(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    def broken(engine: DraftEngine, *args: Any, **kwargs: Any) -> Any:
        raise TypeError("a bug")

    monkeypatch.setattr(report_module, "report_draft", broken)
    advice = service_with(Sleeper())
    service = reports(advice)
    try:
        with pytest.raises(TypeError):
            await service.report(finished().session, others=None)

        assert "draft report failed (TypeError)" in caplog.text
    finally:
        await service.close()
        await advice.close()


async def test_closing_does_not_wait_for_a_running_calculation(hold: Hold) -> None:
    advice = service_with(Sleeper())
    service = reports(advice)
    hold.gate.clear()
    waiting = asyncio.create_task(service.report(finished().session, others=None))
    try:
        await hold.wait_started()

        started = time.monotonic()
        await service.close()

        assert time.monotonic() - started < 5  # the held worker gives up after 10
    finally:
        hold.gate.set()
        with pytest.raises(asyncio.CancelledError):
            await waiting
        await advice.close()
