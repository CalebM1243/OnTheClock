"""The findings the server applies to its advice: read from a research folder, checked
every time, used only when the check passes. Every row and finding here is made up."""

from __future__ import annotations

import asyncio
import logging
import threading
from collections.abc import Iterator
from datetime import date, timedelta
from pathlib import Path
from typing import Any

import pytest

from ontheclock.research.check import current_findings
from ontheclock.research.store import ResearchStore
from ontheclock.sessions import findings as findings_module
from ontheclock.sessions.findings import (
    FindingsLimits,
    FindingsSource,
    Researched,
    ResearchUsed,
)
from tests.research_helpers import SEASON, TODAY, keep_findings
from tests.research_helpers import board_rows as board
from tests.research_helpers import made_up_finding as finding


class Clock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


def source(
    folder: Path, clock: Clock | None = None, today: date = TODAY, **limits: Any
) -> FindingsSource:
    return FindingsSource(
        folder, FindingsLimits(**limits), clock=clock or Clock(), today=lambda: today
    )


def unused(reason: str, **counts: int) -> ResearchUsed:
    return ResearchUsed(used=False, findings=0, players=0, newest=None, reason=reason, **counts)


class Hold:
    """Lets a test hold the worker thread inside the read of the folder."""

    def __init__(self) -> None:
        self.gate = threading.Event()
        self.started = threading.Event()
        self.real = current_findings

    def __call__(self, *args: Any) -> Any:
        self.started.set()
        if not self.gate.wait(10):
            raise RuntimeError("the test never let the read go")
        return self.real(*args)

    async def wait_started(self) -> None:
        for _ in range(500):
            if self.started.is_set():
                return
            await asyncio.sleep(0.005)
        raise AssertionError("no read started")


@pytest.fixture
def hold(monkeypatch: pytest.MonkeyPatch) -> Iterator[Hold]:
    held = Hold()
    monkeypatch.setattr(findings_module, "current_findings", held)
    yield held
    held.gate.set()  # never leave a worker waiting


# ---------------------------------------------------------------- what is used


async def test_findings_that_pass_the_check_are_used(tmp_path: Path) -> None:
    rows = board(60)
    earlier = TODAY - timedelta(days=3)
    keep_findings(
        ResearchStore(tmp_path),
        finding(10, 0.02).model_copy(update={"as_of": earlier}),
        finding(10, -0.01, criterion="age_arc"),
        finding(30, -0.02),
    )
    researched = await source(tmp_path).researched(SEASON, rows, 1)
    assert [(one.player_id, one.criterion) for one in researched.findings] == [
        ("sleeper:10", "age_arc"),
        ("sleeper:10", "usage_role"),
        ("sleeper:30", "usage_role"),
    ]
    assert researched.summary == ResearchUsed(
        used=True, findings=3, players=2, newest=TODAY, reason=None
    )
    assert researched.stamp == 1


async def test_a_folder_with_nothing_in_it_means_no_research_and_is_left_alone(
    tmp_path: Path,
) -> None:
    folder = tmp_path / "research"
    researched = await source(folder).researched(SEASON, board(60), 1)
    assert researched.findings == ()
    assert researched.summary == unused("there is no research for 2027 yet")
    assert not folder.exists()  # the server only reads
    # Another season's findings are not this season's.
    keep_findings(ResearchStore(folder), finding(1, 0.02), season="2026")
    again = await source(folder).researched(SEASON, board(60), 1)
    assert again.summary == unused("there is no research for 2027 yet")


async def test_findings_that_fail_the_check_are_not_used_and_the_answer_says_why(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    # A quarter more for each of the last eight of forty: a fifth of the board jumps.
    keep_findings(ResearchStore(tmp_path), *(finding(n, 0.25) for n in range(33, 41)))
    with caplog.at_level(logging.WARNING, logger=findings_module.__name__):
        researched = await source(tmp_path).researched(SEASON, board(40), 1)
    assert researched.findings == ()
    summary = researched.summary
    assert (summary.used, summary.findings, summary.players, summary.newest) == (False, 0, 0, None)
    assert summary.reason is not None
    assert summary.reason.startswith(
        "the research did not pass its check: the findings moved 8 of 40 players (20%)"
    )
    assert "research for 2027 failed its check and is not used" in caplog.text


async def test_a_pass_full_of_findings_near_the_edge_is_not_used(tmp_path: Path) -> None:
    extreme = [finding(n, 0.0, upside_pct=2.0, spread_pct=1.0) for n in range(40, 61)]
    keep_findings(ResearchStore(tmp_path), *extreme)
    researched = await source(tmp_path).researched(SEASON, board(60), 1)
    assert researched.findings == ()
    assert researched.summary.reason == (
        "the research did not pass its check: 21 of 60 players (35%) have a finding near "
        "the edge of what a finding may say; at most 10% may"
    )


async def test_only_findings_about_the_players_that_were_checked_are_used(
    tmp_path: Path,
) -> None:
    keep_findings(ResearchStore(tmp_path), finding(5, 0.02), finding(45, 0.25), finding(99, 0.2))
    researched = await source(tmp_path, top=40).researched(SEASON, board(60), 1)
    # Player 45 is on the board, but past the forty the check covers.
    assert [one.player_id for one in researched.findings] == ["sleeper:5"]
    assert researched.summary.findings == 1

    only_others = tmp_path / "others"
    keep_findings(ResearchStore(only_others), finding(45, 0.02))
    nobody = await source(only_others, top=40).researched(SEASON, board(60), 1)
    assert nobody.summary == unused(
        "none of the research for 2027 is about the top 40 players of the draft"
    )


async def test_findings_too_old_are_left_out(tmp_path: Path) -> None:
    old = finding(5, 0.25).model_copy(update={"as_of": TODAY - timedelta(days=22)})
    edge = finding(6, 0.02).model_copy(update={"as_of": TODAY - timedelta(days=21)})
    store = ResearchStore(tmp_path / "some")
    keep_findings(store, old, edge)
    researched = await source(store.root).researched(SEASON, board(60), 1)
    assert [one.player_id for one in researched.findings] == ["sleeper:6"]
    assert researched.summary == ResearchUsed(
        used=True, findings=1, players=1, newest=TODAY - timedelta(days=21), left_out_as_old=1
    )

    keep_findings(ResearchStore(tmp_path / "all"), old)
    nothing = await source(tmp_path / "all").researched(SEASON, board(60), 1)
    assert nothing.summary == unused(
        "the research for 2027 is more than 21 days old", left_out_as_old=1
    )
    # How old is too old is a setting.
    patient = await source(tmp_path / "all", max_age_days=30).researched(SEASON, board(60), 1)
    assert patient.summary.used


async def test_stale_findings_are_left_out(tmp_path: Path) -> None:
    store = ResearchStore(tmp_path)
    keep_findings(store, finding(5, 0.25), version="0")  # an older prompt
    researched = await source(tmp_path).researched(SEASON, board(60), 1)
    assert researched.summary == unused(
        "the research for 2027 was made from older notes or an older prompt and has to be "
        "run again",
        left_out_as_stale=1,
    )
    keep_findings(store, finding(6, 0.02))
    again = await source(tmp_path).researched(SEASON, board(60), 1)
    assert [one.player_id for one in again.findings] == ["sleeper:6"]
    assert (again.summary.used, again.summary.left_out_as_stale) == (True, 1)


@pytest.mark.parametrize("error", [OSError("/secret/place"), RuntimeError("a fault of ours")])
async def test_research_that_cannot_be_read_is_not_used_and_nothing_is_raised(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
    error: Exception,
) -> None:
    def broken(*_args: Any) -> Any:
        raise error

    monkeypatch.setattr(findings_module, "current_findings", broken)
    with caplog.at_level(logging.WARNING, logger=findings_module.__name__):
        researched = await source(tmp_path).researched(SEASON, board(60), 1)
    name = type(error).__name__
    assert researched.findings == ()
    assert researched.summary == unused(f"the research could not be read ({name})")
    assert f"research for 2027 could not be used ({name})" in caplog.text
    assert str(error) not in caplog.text  # a path or a payload is not for the log


async def test_rows_no_board_can_be_made_of_mean_no_research(tmp_path: Path) -> None:
    keep_findings(ResearchStore(tmp_path), finding(5, 0.02))
    nobody_drafted = [row.model_copy(update={"stats": {"pts_std": 100.0}}) for row in board(20)]
    researched = await source(tmp_path).researched(SEASON, nobody_drafted, 1)
    assert researched.findings == ()
    assert not researched.summary.used


# ------------------------------------------------------------ when it is read


async def test_the_folder_is_read_once_and_again_only_when_that_is_old(tmp_path: Path) -> None:
    clock, rows = Clock(), board(60)
    store = ResearchStore(tmp_path)
    keep_findings(store, finding(10, 0.02))
    findings = source(tmp_path, clock)
    first = await findings.researched(SEASON, rows, 1)
    keep_findings(store, finding(30, -0.02))  # a new run finished
    clock.now += 599
    assert await findings.researched(SEASON, rows, 1) is first
    assert findings.reads == 1
    clock.now += 1
    second = await findings.researched(SEASON, rows, 1)
    assert findings.reads == 2
    assert len(second.findings) == 2
    assert second.stamp != first.stamp


async def test_a_read_that_finds_nothing_new_keeps_its_stamp(tmp_path: Path) -> None:
    # The stamp is what advice already worked out is kept by.
    clock, rows = Clock(), board(60)
    keep_findings(ResearchStore(tmp_path), finding(10, 0.02))
    findings = source(tmp_path, clock, ttl_seconds=10)
    first = await findings.researched(SEASON, rows, 1)
    clock.now += 11
    second = await findings.researched(SEASON, rows, 1)
    assert findings.reads == 2
    assert second.stamp == first.stamp
    assert second.findings == first.findings


async def test_new_projections_mean_a_new_check(tmp_path: Path) -> None:
    keep_findings(ResearchStore(tmp_path), finding(1, -0.10))
    findings = source(tmp_path)
    # Among sixty players one who falls to the middle passes; among forty the same
    # finding changes too much of the board.
    passing = await findings.researched(SEASON, board(60), 1)
    assert passing.summary.used
    failing = await findings.researched(SEASON, board(40), 2)
    assert findings.reads == 2
    assert not failing.summary.used
    assert failing.stamp != passing.stamp
    assert await findings.researched(SEASON, board(40), 2) is failing
    assert findings.reads == 2


async def test_everyone_asking_at_once_waits_for_one_read(tmp_path: Path, hold: Hold) -> None:
    rows = board(60)
    keep_findings(ResearchStore(tmp_path), finding(10, 0.02))
    findings = source(tmp_path)
    asking = [asyncio.create_task(findings.researched(SEASON, rows, 1)) for _ in range(5)]
    await hold.wait_started()
    # One of them gives up: the read is everyone's and goes on.
    asking[0].cancel()
    with pytest.raises(asyncio.CancelledError):
        await asking[0]
    hold.gate.set()
    answers = await asyncio.wait_for(asyncio.gather(*asking[1:]), 10)
    assert findings.reads == 1
    assert all(answer is answers[0] for answer in answers)
    assert answers[0].summary.used


async def test_closing_during_a_read_lets_those_waiting_go_on_without_research(
    tmp_path: Path, hold: Hold
) -> None:
    keep_findings(ResearchStore(tmp_path), finding(10, 0.02))
    findings = source(tmp_path)
    asking = asyncio.create_task(findings.researched(SEASON, board(60), 1))
    await hold.wait_started()
    await asyncio.wait_for(findings.close(), 10)
    answer = await asyncio.wait_for(asking, 10)
    assert answer == Researched((), 0, unused("the server is shutting down"))
    hold.gate.set()  # the loop waits for its worker threads when it closes
    await findings.close()  # twice is fine


async def test_only_a_few_seasons_are_held(tmp_path: Path) -> None:
    findings = source(tmp_path, max_seasons=2)
    rows = board(20)
    for season in ("2025", "2026", "2027"):
        await findings.researched(season, rows, 1)
    assert findings.reads == 3
    await findings.researched("2027", rows, 1)
    await findings.researched("2026", rows, 1)
    assert findings.reads == 3  # both still held
    await findings.researched("2025", rows, 1)  # pushed out by the third: read again
    assert findings.reads == 4


@pytest.mark.parametrize(
    "bad",
    [
        {"ttl_seconds": 0},
        {"max_age_days": 0},
        {"top": 0},
        {"max_seasons": 0},
        {"adp_key": "adp_made_up"},
        {"teams": 1},
        {"teams": 33},
    ],
)
def test_limits_cannot_be_configured_away(bad: dict[str, Any]) -> None:
    with pytest.raises(ValueError, match="must be"):
        FindingsLimits(**bad)


def test_the_date_is_the_clocks_unless_one_is_given(tmp_path: Path) -> None:
    assert FindingsSource(tmp_path)._today() == findings_module._today()
    assert FindingsSource(tmp_path).limits == FindingsLimits()
