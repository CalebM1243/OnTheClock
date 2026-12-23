"""The PC stays awake only while a queued job runs (Windows: SetThreadExecutionState)."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

from ontheclock.jobs import awake
from ontheclock.jobs.awake import ES_CONTINUOUS, ES_SYSTEM_REQUIRED, keep_awake
from ontheclock.jobs.runner import JobRunner
from tests.unit.test_jobs import FAKE, job, queue

ASK = ES_CONTINUOUS | ES_SYSTEM_REQUIRED


class Recorder:
    def __init__(self, *, fail_on: int | None = None) -> None:
        self.calls: list[int] = []
        self.fail_on = fail_on

    def __call__(self, flags: int) -> int:
        self.calls.append(flags)
        if self.fail_on == len(self.calls):
            raise OSError("stand-in: call refused")
        return 1


def test_asked_for_and_given_back() -> None:
    rec = Recorder()
    with keep_awake(rec):
        assert rec.calls == [ASK]
    assert rec.calls == [ASK, ES_CONTINUOUS]


def test_given_back_after_an_exception() -> None:
    rec = Recorder()
    with pytest.raises(RuntimeError), keep_awake(rec):
        raise RuntimeError("the job blew up")
    assert rec.calls == [ASK, ES_CONTINUOUS]


def test_given_back_after_an_interrupt() -> None:
    rec = Recorder()
    with pytest.raises(KeyboardInterrupt), keep_awake(rec):
        raise KeyboardInterrupt
    assert rec.calls == [ASK, ES_CONTINUOUS]


def test_a_refused_request_never_stops_the_job() -> None:
    rec = Recorder(fail_on=1)
    ran = False
    with keep_awake(rec):
        ran = True
    assert ran
    assert rec.calls == [ASK, ES_CONTINUOUS]  # given back anyway: harmless if nothing was set


def test_a_refused_release_never_hides_the_jobs_own_error() -> None:
    rec = Recorder(fail_on=2)
    with pytest.raises(ValueError, match="job"), keep_awake(rec):
        raise ValueError("job failed")


def test_a_request_that_returns_zero_is_still_given_back() -> None:
    # Windows returns the previous state, which can be 0 on success.
    calls: list[int] = []

    def refused(flags: int) -> int:
        calls.append(flags)
        return 0

    with keep_awake(refused):
        pass
    assert calls == [ASK, ES_CONTINUOUS]


@pytest.mark.skipif(sys.platform == "win32", reason="off Windows")
def test_off_windows_it_does_nothing() -> None:
    assert awake._default_set_state() is None
    with keep_awake():
        pass


# ------------------------------------------------------- inside the real job runner


def _runner(data: Path, program: tuple[str, ...]) -> JobRunner:
    return JobRunner(data, program=program, poll_s=0.01, check_s=0.05, settle_s=0.0)


@pytest.fixture
def stand_in(monkeypatch: pytest.MonkeyPatch) -> Recorder:
    rec = Recorder()
    monkeypatch.setattr(awake, "_default_set_state", lambda: rec)
    return rec


@pytest.fixture
def prog(tmp_path: Path) -> tuple[str, ...]:
    script = tmp_path / "fake_ontheclock.py"
    script.write_text(FAKE)
    return (sys.executable, str(script))


@pytest.fixture
def data(tmp_path: Path) -> Path:
    root = tmp_path / "data"
    (root / "sleeper").mkdir(parents=True)
    (root / "proj.json").write_text("[]")
    return root


def test_the_runner_asks_while_a_job_runs_and_gives_back(
    data: Path, prog: tuple[str, ...], stand_in: Recorder
) -> None:
    queue(data, "j1.json", job())
    (result,) = _runner(data, prog).run(max_hours=1, once=True).results
    assert result.status == "done"
    assert stand_in.calls == [ASK, ES_CONTINUOUS]


def test_a_failed_job_gives_it_back(data: Path, prog: tuple[str, ...], stand_in: Recorder) -> None:
    args = {"corpus": "sleeper", "out": "m", "em-rounds": 13}  # the stand-in exits 3
    queue(data, "j1.json", job(args=args))
    (result,) = _runner(data, prog).run(max_hours=1, once=True).results
    assert result.status == "failed"
    assert stand_in.calls == [ASK, ES_CONTINUOUS]


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX process groups")
def test_a_job_past_its_limit_gives_it_back(
    data: Path, prog: tuple[str, ...], stand_in: Recorder
) -> None:
    args = {"corpus": "sleeper", "out": "m", "seed": 3000}
    queue(data, "j1.json", job(args=args, timeout_hours=0.0003))
    (result,) = _runner(data, prog).run(max_hours=1, once=True).results
    assert result.status == "timeout"
    assert stand_in.calls == [ASK, ES_CONTINUOUS]


def test_an_empty_queue_never_asks(data: Path, prog: tuple[str, ...], stand_in: Recorder) -> None:
    _runner(data, prog).run(max_hours=1, once=True)
    assert stand_in.calls == []


def test_a_rejected_job_never_asks(data: Path, prog: tuple[str, ...], stand_in: Recorder) -> None:
    queue(data, "evil.json", job(command="research run"))
    _runner(data, prog).run(max_hours=1, once=True)
    assert stand_in.calls == []
