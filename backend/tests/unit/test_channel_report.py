"""The draft report on the live channel: asked for in the hello, sent once the draft
is over, right before the goodbye; beats meanwhile; never a reason to hang."""

from __future__ import annotations

import asyncio
from dataclasses import replace
from typing import Any, cast

import pytest

from ontheclock.api import channel as channel_module
from ontheclock.api.channel import DRAFT_OVER, ChannelLimits
from ontheclock.domain import DraftStatus
from ontheclock.domain.enums import DraftType
from ontheclock.domain.events import StatusChanged
from ontheclock.recommend.live import AdviceUnavailableError
from ontheclock.report.build import DraftReport
from ontheclock.sessions import DraftSession
from ontheclock.sessions.advice import AdviceBusyError, ProjectionsUsed
from ontheclock.sessions.report import ReportService, ServedReport
from tests.unit.test_channel import QUICK, FakeSocket, Room
from tests.unit.test_channel import room as room

HELLO = {"slot": 1, "report": True}

SERVED = ServedReport(
    report=DraftReport(
        draft_id="d1",
        engine_version=6,
        draft_type=DraftType.SNAKE,
        seasons=2000,
        regular_weeks=14,
        playoff_teams=6,
        teams=(),
    ),
    projections=ProjectionsUsed(
        season="2027",
        source="madeup",
        as_of=None,
        players=40,
        rules_not_applied={},
        standard_stats_unpaid=(),
    ),
)


class Reporter:
    """Stands in for the report service: answers what the test lines up, then
    repeats its last answer."""

    def __init__(self, *answers: ServedReport | Exception) -> None:
        self.answers = list(answers)
        self.calls = 0
        self.gate = asyncio.Event()
        self.gate.set()

    async def report(
        self, session: DraftSession, *, owner: bool = False, others: object = None
    ) -> ServedReport:
        self.calls += 1
        await self.gate.wait()
        answer = self.answers.pop(0) if len(self.answers) > 1 else self.answers[0]
        if isinstance(answer, Exception):
            raise answer
        return answer

    def into(self, room: Room) -> Reporter:
        room.channels.reports = cast(ReportService, self)
        return self


def finish(room: Room) -> None:
    source = room.world.source("d1")
    source.send(StatusChanged(previous=DraftStatus.DRAFTING, current=DraftStatus.COMPLETE))
    source.finish()


async def ended(room: Room, socket: FakeSocket) -> None:
    await socket.until(lambda: socket.of("live"))
    finish(room)
    assert await room.over(socket) == (DRAFT_OVER, "the draft is over")


async def test_the_report_comes_right_before_the_goodbye(room: Room) -> None:
    reporter = Reporter(SERVED).into(room)
    socket = room.connect(HELLO)
    await ended(room, socket)
    (message,) = socket.of("report")
    assert set(message) == {"type", "report", "projections", "research"}
    assert message["report"]["draftId"] == "d1"
    assert message["report"]["playoffTeams"] == 6
    assert socket.sent[-1]["type"] == "report"
    assert reporter.calls == 1
    await room.quiet()


async def test_a_client_that_does_not_ask_gets_no_report(room: Room) -> None:
    reporter = Reporter(SERVED).into(room)
    socket = room.connect({"slot": 1})
    await ended(room, socket)
    assert not socket.of("report")
    assert not socket.of("reportUnavailable")
    assert reporter.calls == 0


async def test_a_client_connecting_after_the_draft_gets_the_report_too(room: Room) -> None:
    Reporter(SERVED).into(room)
    first = room.connect({})
    await ended(room, first)
    late = room.connect({"report": True})
    assert await room.over(late) == (DRAFT_OVER, "the draft is over")
    assert [message["type"] for message in late.sent] == ["live", "report"]


async def test_a_busy_server_is_asked_again(room: Room) -> None:
    reporter = Reporter(AdviceBusyError("busy"), AdviceBusyError("busy"), SERVED).into(room)
    socket = room.connect(HELLO)
    await ended(room, socket)
    assert len(socket.of("report")) == 1
    assert reporter.calls == 3


async def test_a_draft_with_no_report_says_why(room: Room) -> None:
    Reporter(AdviceUnavailableError("there is advice for drafts of 2027 only")).into(room)
    socket = room.connect(HELLO)
    await ended(room, socket)
    assert [m["detail"] for m in socket.of("reportUnavailable")] == [
        "there is advice for drafts of 2027 only"
    ]


async def test_a_server_without_reports_says_so(room: Room) -> None:
    socket = room.connect(HELLO)
    await ended(room, socket)
    assert [m["detail"] for m in socket.of("reportUnavailable")] == [
        "draft reports are not set up on this server"
    ]


async def test_a_fault_in_the_report_still_ends_the_channel_properly(room: Room) -> None:
    Reporter(RuntimeError("a bug")).into(room)
    socket = room.connect(HELLO)
    await ended(room, socket)
    assert [m["detail"] for m in socket.of("reportUnavailable")] == [
        "the draft report could not be worked out"
    ]
    await room.quiet()


async def test_beats_go_on_while_the_report_is_worked_out() -> None:
    # The report comes once three beats have: no race between them and a time limit.
    limits: ChannelLimits = replace(QUICK, beat_seconds=0.02, report_seconds=60.0)
    room = Room(limits=limits)
    try:
        reporter = Reporter(SERVED).into(room)
        reporter.gate.clear()
        socket = room.connect(HELLO)
        await socket.until(lambda: socket.of("live"))
        finish(room)
        await socket.until(lambda: reporter.calls == 1)
        before = len(socket.of("beat"))
        await socket.until(lambda: len(socket.of("beat")) >= before + 3, "no beats while waiting")
        assert not socket.of("report")
        reporter.gate.set()
        assert await room.over(socket) == (DRAFT_OVER, "the draft is over")
        assert len(socket.of("report")) == 1
        await room.quiet()
    finally:
        await room.close()


async def test_the_wait_for_the_report_is_bounded() -> None:
    limits: ChannelLimits = replace(QUICK, report_seconds=0.3)
    room = Room(limits=limits)
    try:
        reporter = Reporter(SERVED).into(room)
        reporter.gate.clear()  # never answers
        socket = room.connect(HELLO)
        await socket.until(lambda: socket.of("live"))
        finish(room)
        assert await room.over(socket) == (DRAFT_OVER, "the draft is over")
        assert [m["detail"] for m in socket.of("reportUnavailable")] == [
            "the draft report took too long; open the draft again to retry"
        ]
        await room.quiet()
    finally:
        reporter.gate.set()
        await room.close()


async def test_a_connection_gets_one_report_however_often_it_sees_the_end(
    room: Room, monkeypatch: pytest.MonkeyPatch
) -> None:
    # As if the final board were shown twice on the same connection.
    original = channel_module._Connection._send_report

    async def twice(self: Any, session: DraftSession) -> None:
        await original(self, session)
        await original(self, session)

    monkeypatch.setattr(channel_module._Connection, "_send_report", twice)
    reporter = Reporter(SERVED).into(room)
    socket = room.connect(HELLO)
    await ended(room, socket)
    assert len(socket.of("report")) == 1
    assert reporter.calls == 1
    await room.quiet()
