"""The PC job queue: what a job may ask for, and how the runner runs it."""

from __future__ import annotations

import errno
import json
import os
import shutil
import sys
import time
from pathlib import Path
from typing import Any

import pytest

from ontheclock import cli
from ontheclock.jobs import cli as jobs_cli
from ontheclock.jobs.runner import (
    GB,
    HELD_RETRY_S,
    JobRunner,
    RunnerBusyError,
    _exclusive,
    job_environment,
    runner_busy,
)
from ontheclock.jobs.spec import COMMANDS, JobRejectedError, parse_job, plan

posix_only = pytest.mark.skipif(sys.platform == "win32", reason="POSIX process groups")


@pytest.fixture
def data(tmp_path: Path) -> Path:
    root = tmp_path / "data"
    (root / "sleeper").mkdir(parents=True)
    (root / "models-a").mkdir()
    (root / "proj.json").write_text("[]")
    return root


def job(**fields: Any) -> str:
    body: dict[str, Any] = {
        "id": "j1",
        "command": "predict train",
        "args": {"corpus": "sleeper", "out": "models-new"},
    }
    body.update(fields)
    return json.dumps(body)


def planned(data: Path, **fields: Any) -> Any:
    return plan(parse_job(job(**fields)), data)


# ------------------------------------------------------------------- the allowlist


class TestPlan:
    def test_a_training_job(self, data: Path) -> None:
        p = planned(
            data,
            args={
                "corpus": "sleeper",
                "out": "models-new",
                "archetypes": "12,24",
                "em-rounds": 60,
                "no-switching": True,
            },
        )
        root = data.resolve()
        assert p.argv == (
            "predict", "train",
            "--archetypes=12,24",
            f"--corpus={root / 'sleeper'}",
            "--em-rounds=60",
            "--no-switching",
            f"--out={root / 'models-new'}",
        )  # fmt: skip
        assert p.timeout_s == 4 * 3600
        assert p.outputs == (root / "models-new",)

    def test_a_history_check_with_scales_and_caps(self, data: Path) -> None:
        p = planned(
            data,
            command="predict history",
            args={
                "corpus": "sleeper",
                "models": "models-a",
                "scales": "0.5,1,2,3,4",
                "caps": "0.75,0.9",
            },
        )
        assert "--scales=0.5,1,2,3,4" in p.argv
        assert "--caps=0.75,0.9" in p.argv

    def test_a_history_check_against_a_baseline_on_later_drafts(self, data: Path) -> None:
        p = planned(
            data,
            command="predict history",
            args={
                "corpus": "sleeper",
                "models": "models-a",
                "skip-drafts": 1000,
                "weights": "3,0.75",
                "baseline": "0.333,0.6",
            },
        )
        assert "--skip-drafts=1000" in p.argv
        assert "--baseline=0.333,0.6" in p.argv
        assert "--weights=3,0.75" in p.argv

    def test_a_history_check_against_the_form_before(self, data: Path) -> None:
        p = planned(
            data,
            command="predict history",
            args={
                "corpus": "sleeper",
                "models": "models-a",
                "scales": "1",
                "baseline": "1,0.6",
                "baseline-start-only": True,
            },
        )
        assert "--baseline=1,0.6" in p.argv
        assert "--baseline-start-only" in p.argv

    @pytest.mark.parametrize(
        "value", ["1;2", "1,,2", "-1", "1e9", "nan", "1,2,3,4,5,6,7,8,9", "0.5 --out=x", ""]
    )
    def test_history_numbers_must_be_plain(self, data: Path, value: str) -> None:
        with pytest.raises(JobRejectedError, match="allowed form"):
            planned(
                data,
                command="predict history",
                args={"corpus": "sleeper", "models": "models-a", "scales": value},
            )

    @pytest.mark.parametrize(
        ("fields", "message"),
        [
            ({"command": "research run"}, "not one the queue runs"),
            ({"command": "admin accounts create"}, "not one the queue runs"),
            ({"args": {"corpus": "sleeper"}}, "missing out"),
            ({"args": {"corpus": "sleeper", "out": "m", "shell": "x"}}, "no option 'shell'"),
            ({"args": {"corpus": "sleeper", "out": "m", "em-rounds": 0}}, "em-rounds must be"),
            ({"args": {"corpus": "sleeper", "out": "m", "em-rounds": True}}, "not true/false"),
            ({"args": {"corpus": "sleeper", "out": "m", "em-rounds": "60"}}, "whole number"),
            ({"args": {"corpus": "sleeper", "out": "m", "archetypes": "24; del"}}, "allowed form"),
            ({"args": {"corpus": "sleeper", "out": "m", "no-switching": False}}, "is a flag"),
            (
                {"args": {"corpus": "sleeper", "out": "m", "test-season": ["2025"]}},
                "takes one value",
            ),
            ({"args": {"corpus": "missing", "out": "m"}}, "does not exist"),
            ({"args": {"corpus": "sleeper", "out": "models-a"}}, "outputs must be new"),
            ({"timeout_hours": 11}, "timeout_hours must be"),
            ({"timeout_hours": 0}, "timeout_hours must be"),
        ],
    )
    def test_rejected(self, data: Path, fields: dict[str, Any], message: str) -> None:
        with pytest.raises(JobRejectedError, match=message):
            planned(data, **fields)

    @pytest.mark.parametrize(
        "path",
        [
            "../outside",
            "sleeper/../../outside",
            "/etc/passwd",
            "C:\\Windows",
            "C:relative",
            "\\\\server\\share",
            "con:",
            "a/./b",
            "a/b.",
            "",
            "$HOME",
            "a;b",
            "NUL",
            "models/con",
            "aux.json",
            "out/COM3/x",
        ],
    )
    def test_paths_must_stay_plainly_inside_the_data_folder(self, data: Path, path: str) -> None:
        with pytest.raises(JobRejectedError):
            planned(data, args={"corpus": "sleeper", "out": path})

    @posix_only
    def test_a_link_that_leads_out_is_refused(self, data: Path, tmp_path: Path) -> None:
        (tmp_path / "elsewhere").mkdir()
        (data / "sneaky").symlink_to(tmp_path / "elsewhere")
        with pytest.raises(JobRejectedError, match="outside the data folder"):
            planned(data, args={"corpus": "sneaky", "out": "m"})

    @pytest.mark.parametrize(
        ("command", "args"),
        [
            ("predict train", {"corpus": "sleeper", "out": "jobs/STOP"}),
            ("predict train", {"corpus": "sleeper", "out": "jobs/queue/next.json"}),
            ("predict train", {"corpus": "sleeper", "out": "jobs"}),
            ("predict train", {"corpus": "jobs/queue", "out": "m"}),
            ("predict train", {"corpus": "Jobs/../jobs/queue", "out": "m"}),
            (
                "sleeper crawl",
                {"seed": ["a"], "season": ["2026"], "out": "jobs/queue", "max-hours": 1},
            ),
        ],
    )
    def test_no_job_reads_or_writes_the_queues_own_folder(
        self, data: Path, command: str, args: dict[str, Any]
    ) -> None:
        (data / "jobs" / "queue").mkdir(parents=True)
        with pytest.raises(JobRejectedError):
            planned(data, command=command, args=args)

    @posix_only
    def test_a_link_into_the_queue_folder_is_refused(self, data: Path) -> None:
        (data / "jobs" / "queue").mkdir(parents=True)
        (data / "innocent").symlink_to(data / "jobs" / "queue")
        with pytest.raises(JobRejectedError, match="into the jobs folder"):
            planned(data, args={"corpus": "innocent", "out": "m"})

    def test_text_values_cannot_look_like_options(self, data: Path) -> None:
        with pytest.raises(JobRejectedError, match="allowed form"):
            planned(data, command="sanity run", args={"league": "--synthetic"})
        p = planned(data, command="sanity run", args={"league": "12t-1qb"})
        assert "--league=12t-1qb" in p.argv

    def test_backslash_paths_work_too(self, data: Path) -> None:
        (data / "models-a" / "inner").mkdir()
        p = planned(data, args={"corpus": "sleeper", "out": "models-a\\inner\\new"})
        assert p.outputs == (data.resolve() / "models-a" / "inner" / "new",)

    def test_the_crawl(self, data: Path) -> None:
        p = planned(
            data,
            command="sleeper crawl",
            args={
                "seed": ["CalebM1243"],
                "season": ["2025", "2026"],
                "out": "sleeper",
                "max-hours": 10,
                "per-minute": 600,
            },
        )
        assert p.argv[:3] == ("-v", "sleeper", "crawl")
        assert [a for a in p.argv if a.startswith("--season")] == [
            "--season=2025",
            "--season=2026",
        ]
        assert p.timeout_s == 10.5 * 3600  # the crawl's own limit plus half an hour

    def test_the_season_crawl(self, data: Path) -> None:
        p = planned(
            data,
            command="sleeper seasons",
            args={
                "seed": ["CalebM1243"],
                "season": ["2025"],
                "out": "sleeper-seasons",
                "max-hours": 12,
                "max-seasons": 5000,
            },
        )
        assert p.argv[:3] == ("-v", "sleeper", "seasons")
        assert "--max-seasons=5000" in p.argv
        assert p.timeout_s == 12.5 * 3600
        for bad, message in (
            ({"per-minute": 900}, "per-minute must be"),
            ({"salt-file": "salt"}, "no option 'salt-file'"),
            ({"max-week": 19}, "max-week must be"),
        ):
            with pytest.raises(JobRejectedError, match=message):
                planned(
                    data,
                    command="sleeper seasons",
                    args={"seed": ["a"], "season": ["2025"], "out": "s", "max-hours": 1} | bad,
                )

    @pytest.mark.parametrize(
        ("args", "message"),
        [
            ({"per-minute": 900}, "per-minute must be"),
            ({"salt-file": "salt"}, "no option 'salt-file'"),
            ({"max-hours": 20}, "max-hours must be"),
            ({"seed": ["bad name!"]}, "allowed form"),
        ],
    )
    def test_the_crawl_is_kept_polite_and_private(
        self, data: Path, args: dict[str, Any], message: str
    ) -> None:
        base: dict[str, Any] = {"seed": ["a"], "season": ["2026"], "out": "c", "max-hours": 1}
        with pytest.raises(JobRejectedError, match=message):
            planned(data, command="sleeper crawl", args=base | args)

    @pytest.mark.parametrize(
        ("text", "message"),
        [
            ("not json", "not a job file"),
            (json.dumps({"id": "x", "command": "predict stats", "extra": 1}), "not a job file"),
            (job(id="../evil"), "id must be"),
            (job(id="x" * 65), "id must be"),
            (job(note="x" * 20_000), "over 16384 bytes"),
        ],
    )
    def test_bad_job_files(self, text: str, message: str) -> None:
        with pytest.raises(JobRejectedError, match=message):
            parse_job(text)

    @pytest.mark.parametrize("job_id", ["CON", "nul", "Com1", "lpt9.old", "AUX.x", "job."])
    def test_an_id_windows_would_not_keep_as_a_name_is_refused(self, job_id: str) -> None:
        # The id names results\<id>\ and running\<id>.json on the PC: a device name
        # such as NUL would send them nowhere, and a trailing dot is dropped by Windows.
        with pytest.raises(JobRejectedError, match="id must be"):
            parse_job(job(id=job_id))

    @pytest.mark.parametrize("job_id", ["CONSOLE", "nullable", "com10", "a.con", "j1"])
    def test_ids_that_only_look_like_device_names_are_fine(self, job_id: str) -> None:
        assert parse_job(job(id=job_id)).id == job_id

    def test_no_command_spends_money_or_deploys(self) -> None:
        words = {spec.argv[0] for spec in COMMANDS.values()}
        assert words == {"predict", "backtest", "sanity", "sleeper"}
        assert all(spec.argv[-1] != "projections" for spec in COMMANDS.values())


# ------------------------------------------------------------------------ runner

FAKE = """
import json, os, subprocess, sys, time
args = sys.argv[1:]
print("ARGS " + json.dumps(args), flush=True)
def value(name):
    found = [a.split("=", 1)[1] for a in args if a.startswith(name + "=")]
    return found[0] if found else None
if value("--seed") is not None:
    child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
    with open(os.path.join(os.getcwd(), "grandchild.pid"), "w") as fh:
        fh.write(str(child.pid))
    time.sleep(int(value("--seed")) / 100)
code = value("--em-rounds")
sys.exit(3 if code == "13" else 0)
"""


@pytest.fixture
def program(tmp_path: Path) -> tuple[str, ...]:
    script = tmp_path / "fake_ontheclock.py"
    script.write_text(FAKE)
    return (sys.executable, str(script))


def runner(data: Path, program: tuple[str, ...], **kwargs: Any) -> JobRunner:
    options: dict[str, Any] = {"poll_s": 0.01, "check_s": 0.05, "settle_s": 0.0}
    options.update(kwargs)
    return JobRunner(data, program=program, **options)


def queue(data: Path, name: str, text: str, age_s: float = 100.0) -> Path:
    folder = data / "jobs" / "queue"
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / name
    path.write_text(text)
    old = time.time() - age_s
    os.utime(path, (old, old))
    return path


def result_of(data: Path, job_id: str) -> dict[str, Any]:
    loaded: dict[str, Any] = json.loads(
        (data / "jobs" / "results" / job_id / "result.json").read_text()
    )
    return loaded


def test_a_job_runs_and_is_filed(data: Path, program: tuple[str, ...]) -> None:
    queue(data, "j1.json", job())
    summary = runner(data, program).run(max_hours=1, once=True)
    assert [r.status for r in summary.results] == ["done"]
    assert summary.stop_reason == "queue empty"
    out = (data / "jobs" / "results" / "j1" / "output.log").read_text()
    assert '"predict", "train"' in out
    assert result_of(data, "j1")["status"] == "done"
    assert (data / "jobs" / "done" / "j1.json").exists()
    assert not list((data / "jobs" / "queue").iterdir())


def test_a_failing_command_is_failed_with_its_exit_code(
    data: Path, program: tuple[str, ...]
) -> None:
    args = {"corpus": "sleeper", "out": "m", "em-rounds": 13}
    queue(data, "j1.json", job(args=args))
    (result,) = runner(data, program).run(max_hours=1, once=True).results
    assert (result.status, result.exit_code, result.reason) == ("failed", 3, "exit code 3")
    assert (data / "jobs" / "failed" / "j1.json").exists()


def test_a_rejected_job_runs_nothing(data: Path, program: tuple[str, ...]) -> None:
    queue(data, "evil.json", job(command="research run"))
    (result,) = runner(data, program).run(max_hours=1, once=True).results
    assert result.status == "rejected"
    assert (data / "jobs" / "rejected" / "evil.json").exists()
    assert "not one the queue runs" in result_of(data, "rejected-evil")["reason"]
    assert not (data / "jobs" / "results" / "j1").exists()


def test_the_same_id_never_runs_twice(data: Path, program: tuple[str, ...]) -> None:
    queue(data, "a.json", job())
    queue(data, "b.json", job(args={"corpus": "sleeper", "out": "other"}), age_s=50)
    results = runner(data, program).run(max_hours=1, once=True).results
    assert [r.status for r in results] == ["done", "rejected"]
    assert "already ran" in results[1].reason


def test_oldest_job_first(data: Path, program: tuple[str, ...]) -> None:
    queue(data, "b.json", job(id="new", args={"corpus": "sleeper", "out": "x"}), age_s=10)
    queue(data, "a.json", job(id="old", args={"corpus": "sleeper", "out": "y"}), age_s=100)
    results = runner(data, program).run(max_hours=1, once=True).results
    assert [r.id for r in results] == ["old", "new"]


def test_a_file_still_being_written_is_left_for_later(data: Path, program: tuple[str, ...]) -> None:
    queue(data, "j1.json", job(), age_s=0)
    summary = runner(data, program, settle_s=60).run(max_hours=1, once=True)
    assert summary.results == []
    assert (data / "jobs" / "queue" / "j1.json").exists()


@posix_only
def test_a_job_past_its_time_limit_is_stopped_with_its_children(
    data: Path, program: tuple[str, ...]
) -> None:
    args = {"corpus": "sleeper", "out": "m", "seed": 3000}  # sleeps 30 s
    queue(data, "j1.json", job(args=args, timeout_hours=0.0003))  # about 1 s
    started = time.monotonic()
    (result,) = runner(data, program).run(max_hours=1, once=True).results
    assert result.status == "timeout"
    assert time.monotonic() - started < 25
    grandchild = int((data / "grandchild.pid").read_text())
    assert _gone(grandchild)


@posix_only
def test_a_job_is_stopped_when_memory_runs_low(data: Path, program: tuple[str, ...]) -> None:
    args = {"corpus": "sleeper", "out": "m", "seed": 3000}
    queue(data, "j1.json", job(args=args))
    readings = iter([5 * GB] + [int(0.1 * GB)] * 1000)  # enough to start, then low
    r = runner(data, program, free_memory=lambda: next(readings))
    (result,) = r.run(max_hours=1, once=True).results
    assert result.status == "low memory"
    assert "free memory stayed under 0.8 GB" in result.reason
    assert (data / "jobs" / "failed" / "j1.json").exists()


def test_one_dip_in_memory_does_not_stop_a_job(data: Path, program: tuple[str, ...]) -> None:
    args = {"corpus": "sleeper", "out": "m", "seed": 30}  # 0.3 s
    queue(data, "j1.json", job(args=args))
    readings = iter([5 * GB, int(0.1 * GB), int(0.1 * GB)] + [5 * GB] * 1000)
    r = runner(data, program, free_memory=lambda: next(readings))
    (result,) = r.run(max_hours=1, once=True).results
    assert result.status == "done"


def test_no_job_starts_without_enough_free_memory(data: Path, program: tuple[str, ...]) -> None:
    queue(data, "j1.json", job())
    summary = runner(data, program, free_memory=lambda: int(GB)).run(max_hours=1, once=True)
    assert summary.results == []
    assert summary.stop_reason == "not enough free memory to start a job"
    assert (data / "jobs" / "queue" / "j1.json").exists()


def test_a_stop_file_ends_the_runner(data: Path, program: tuple[str, ...]) -> None:
    queue(data, "j1.json", job())
    (data / "jobs" / "STOP").write_text("")
    summary = runner(data, program).run(max_hours=1)
    assert (summary.stop_reason, summary.results) == ("STOP file", [])


def test_the_runner_ends_after_its_hours(data: Path, program: tuple[str, ...]) -> None:
    ticks = iter(range(0, 10**6, 1000))
    summary = runner(data, program, clock=lambda: float(next(ticks))).run(max_hours=1)
    assert summary.stop_reason == "ran for 1 hours"


def test_a_job_left_running_by_a_dead_runner_is_failed(
    data: Path, program: tuple[str, ...]
) -> None:
    running = data / "jobs" / "running"
    running.mkdir(parents=True)
    (running / "j9.json").write_text(job(id="j9"))
    runner(data, program).run(max_hours=1, once=True)
    assert (data / "jobs" / "failed" / "j9.json").exists()


def test_a_job_left_running_gets_a_result_saying_so(data: Path, program: tuple[str, ...]) -> None:
    # A session waiting on results\<id>\result.json must learn the job won't finish.
    running = data / "jobs" / "running"
    running.mkdir(parents=True)
    (running / "j9.json").write_text(job(id="j9"))
    (data / "jobs" / "results" / "j9").mkdir(parents=True)
    runner(data, program).run(max_hours=1, once=True)
    assert result_of(data, "j9")["status"] == "interrupted"


def test_a_result_written_before_the_runner_died_is_kept(
    data: Path, program: tuple[str, ...]
) -> None:
    running = data / "jobs" / "running"
    running.mkdir(parents=True)
    (running / "j9.json").write_text(job(id="j9"))
    results = data / "jobs" / "results" / "j9"
    results.mkdir(parents=True)
    (results / "result.json").write_text('{"status": "done"}')
    runner(data, program).run(max_hours=1, once=True)
    assert result_of(data, "j9")["status"] == "done"


@posix_only
def test_stopping_the_runner_stops_the_job_it_is_running(
    data: Path, program: tuple[str, ...]
) -> None:
    # Ctrl+C reaches only the runner: the job runs in its own process group, so it
    # would keep going, outside every guard, next to the jobs a new runner starts.
    args = {"corpus": "sleeper", "out": "m", "seed": 3000}  # sleeps 30 s
    queue(data, "j1.json", job(args=args))
    grandchild = data / "grandchild.pid"

    def free_memory() -> int:
        if grandchild.exists() and grandchild.read_text():
            raise KeyboardInterrupt
        return 5 * GB

    started = time.monotonic()
    with pytest.raises(KeyboardInterrupt):
        runner(data, program, free_memory=free_memory).run(max_hours=1)
    assert time.monotonic() - started < 25
    assert _gone(int(grandchild.read_text()))
    assert result_of(data, "j1")["status"] == "interrupted"
    assert (data / "jobs" / "failed" / "j1.json").exists()
    assert not list((data / "jobs" / "running").iterdir())


def test_a_full_disk_fails_the_job_but_not_the_runner(
    data: Path, program: tuple[str, ...], monkeypatch: pytest.MonkeyPatch
) -> None:
    queue(data, "a.json", job(id="a", args={"corpus": "sleeper", "out": "x"}), age_s=100)
    queue(data, "b.json", job(id="b", args={"corpus": "sleeper", "out": "y"}), age_s=50)
    real = Path.write_text

    def full(self: Path, *args: Any, **kwargs: Any) -> int:
        if self.name in ("job.json", "result.json"):
            raise OSError(errno.ENOSPC, "No space left on device")
        return real(self, *args, **kwargs)

    monkeypatch.setattr(Path, "write_text", full)
    summary = runner(data, program).run(max_hours=1, once=True)
    assert [(r.id, r.status) for r in summary.results] == [("a", "failed"), ("b", "failed")]
    assert all("No space left" in r.reason for r in summary.results)
    assert summary.stop_reason == "queue empty"
    assert sorted(p.name for p in (data / "jobs" / "failed").iterdir()) == ["a.json", "b.json"]
    assert not list((data / "jobs" / "running").iterdir())


class _Held:
    """``shutil.move`` refusing the queued files named, as a virus scanner holding them
    open would (``times`` refusals each; ``None``: for good)."""

    def __init__(self, names: tuple[str, ...], times: int | None = None) -> None:
        self.names, self.left = names, dict.fromkeys(names, times)
        self.real = shutil.move

    def __call__(self, src: str, dst: Any) -> Any:
        name = Path(src).name
        if Path(src).parent.name == "queue" and name in self.names and self.left[name] != 0:
            left = self.left[name]
            if left is not None:
                self.left[name] = left - 1
            raise PermissionError(13, "The process cannot access the file")
        return self.real(src, dst)


def _fake_time(r_kwargs: dict[str, Any]) -> list[float]:
    """A clock that only the runner's own sleeps move on."""
    now = [0.0]
    r_kwargs.update(clock=lambda: now[0], sleep=lambda s: now.__setitem__(0, now[0] + s))
    return now


def test_a_job_file_another_program_holds_is_taken_on_a_later_look(
    data: Path,
    program: tuple[str, ...],
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    # On Windows a virus scanner or indexer can hold a new file open for a moment, and
    # moving it then fails; the runner must not die of that, nor spin on it.
    queue(data, "j1.json", job())
    monkeypatch.setattr(shutil, "move", _Held(("j1.json",), times=2))
    options: dict[str, Any] = {"poll_s": 60.0}
    now = _fake_time(options)
    summary = runner(data, program, **options).run(max_hours=1)
    assert [(r.id, r.status) for r in summary.results] == [("j1", "done")]
    assert summary.stop_reason == "ran for 1 hours"
    assert (data / "jobs" / "done" / "j1.json").exists()
    assert caplog.text.count("could not take j1.json") == 1  # once, not on every look
    assert now[0] >= 2 * HELD_RETRY_S  # passed over between tries, not tried each poll


def test_a_held_job_file_does_not_hold_up_the_jobs_behind_it(
    data: Path,
    program: tuple[str, ...],
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    queue(data, "j1.json", job(id="j1"), age_s=200)  # the oldest, held for good
    queue(data, "j2.json", job(id="j2", args={"corpus": "sleeper", "out": "x"}), age_s=100)
    queue(data, "bad.json", job(command="research run"), age_s=150)  # held too
    monkeypatch.setattr(shutil, "move", _Held(("j1.json", "bad.json")))
    options: dict[str, Any] = {"poll_s": 60.0}
    _fake_time(options)
    summary = runner(data, program, **options).run(max_hours=1)
    assert [(r.id, r.status) for r in summary.results] == [("j2", "done")]
    assert sorted(p.name for p in (data / "jobs" / "queue").iterdir()) == ["bad.json", "j1.json"]
    assert caplog.text.count("could not take j1.json") == 1
    assert caplog.text.count("could not file away rejected bad.json") == 1


def test_a_held_job_file_that_changes_is_looked_at_again_at_once(
    data: Path, program: tuple[str, ...], monkeypatch: pytest.MonkeyPatch
) -> None:
    path = queue(data, "j1.json", job(), age_s=200)
    monkeypatch.setattr(shutil, "move", _Held(("j1.json",), times=1))
    r = runner(data, program)
    assert r.run_one(path) is None
    assert r._next_job() is None  # passed over
    os.utime(path, (time.time() - 100, time.time() - 100))  # written again
    assert r._next_job() == path


def test_only_one_runner_at_a_time(data: Path, program: tuple[str, ...]) -> None:
    r = runner(data, program)
    (data / "jobs").mkdir()
    with _exclusive(data / "jobs" / "runner.lock"), pytest.raises(RunnerBusyError):
        r.run(max_hours=1, once=True)


def test_runner_settings_are_checked(data: Path, program: tuple[str, ...]) -> None:
    with pytest.raises(ValueError, match="no data folder"):
        JobRunner(data / "nope", program=program)
    with pytest.raises(ValueError, match="min_free_run"):
        JobRunner(data, program=program, min_free_start=GB, min_free_run=2 * GB)
    with pytest.raises(ValueError, match="max_hours"):
        runner(data, program).run(max_hours=0)


def _alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    # A killed child of an exited parent may linger as a zombie until reaped.
    try:
        return Path(f"/proc/{pid}/stat").read_text().split()[2] != "Z"
    except (FileNotFoundError, ProcessLookupError):
        # Reaped since the check above. Without /proc, os.kill's answer stands.
        return not Path("/proc").is_dir()


def _gone(pid: int, within_s: float = 3.0) -> bool:
    """Whether ``pid`` dies within ``within_s``: a SIGKILL sent to a group returns before
    every process in it has died, so a check right after the stop can still see one."""
    deadline = time.monotonic() + within_s
    while _alive(pid):
        if time.monotonic() >= deadline:
            return False
        time.sleep(0.02)
    return True


# ---------------------------------------------------------------------------- CLI


def test_secrets_are_not_passed_to_jobs() -> None:
    env = job_environment(
        {
            "PATH": "/bin",
            "ANTHROPIC_API_KEY": "sk",
            "ONTHECLOCK_API_TOKEN": "t",
            "ONTHECLOCK_ADMIN_TOKEN": "t",
            "RAILWAY_TOKEN": "t",
            "railway_project_id": "p",
            "GH_TOKEN": "t",
            "MY_PASSWORD": "p",
            "ONTHECLOCK_CORPUS_SALT": "kept",
        }
    )
    assert env == {"PATH": "/bin", "ONTHECLOCK_CORPUS_SALT": "kept"}


@posix_only
def test_the_job_gets_no_key(
    data: Path, program: tuple[str, ...], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-secret")
    script = data.parent / "env_probe.py"
    script.write_text("import os; print('KEY=' + os.environ.get('ANTHROPIC_API_KEY', 'none'))")
    queue(data, "j1.json", job())
    runner(data, (sys.executable, str(script))).run(max_hours=1, once=True)
    log = (data / "jobs" / "results" / "j1" / "output.log").read_text()
    assert "KEY=none" in log


def test_cli_check(data: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    good = tmp_path / "good.json"
    good.write_text(job())
    assert cli.main(["jobs", "check", str(good), "--data", str(data)]) == 0
    assert "ok, time limit 4 h: ontheclock predict train" in capsys.readouterr().out
    bad = tmp_path / "bad.json"
    bad.write_text(job(command="research run"))
    assert cli.main(["jobs", "check", str(bad), "--data", str(data)]) == 1
    assert "rejected: command 'research run'" in capsys.readouterr().err


def test_cli_run_once(data: Path, capsys: pytest.CaptureFixture[str]) -> None:
    queue(data, "j1.json", job(command="predict stats", args={"corpus": "sleeper"}))
    args = ["jobs", "run", "--data", str(data), "--once", "--min-free-gb", "0",
            "--stop-below-gb", "0"]  # fmt: skip
    assert cli.main(args) == 0
    out = capsys.readouterr().out
    assert "runner stopped: queue empty. 1 failed." in out
    log = (data / "jobs" / "results" / "j1" / "output.log").read_text()
    assert "no corpus shards" in log  # the real `predict stats` ran, on an empty folder


def test_status_with_no_runner_ever(data: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert cli.main(["jobs", "status", "--data", str(data)]) == 0
    out = capsys.readouterr().out
    assert "runner: not running" in out
    assert "queued: 0" in out
    assert not (data / "jobs").exists()  # looking creates nothing


def test_status_sees_a_running_runner(data: Path, capsys: pytest.CaptureFixture[str]) -> None:
    queue(data, "j1.json", job())
    queue(data, "j2.json", job(id="j2"))
    (data / "jobs" / "running").mkdir()
    (data / "jobs" / "running" / "j0.json").write_text(job(id="j0"))
    (data / "jobs" / "STOP").touch()
    with _exclusive(data / "jobs" / "runner.lock"):
        assert runner_busy(data)
        assert cli.main(["jobs", "status", "--data", str(data)]) == jobs_cli.BUSY_EXIT
    out = capsys.readouterr().out
    assert "runner: running" in out
    assert "running job: j0" in out
    assert "queued: 2" in out
    assert "STOP file present" in out
    # Once the runner has let go, the lock file left behind does not read as busy.
    assert not runner_busy(data)
    assert cli.main(["jobs", "status", "--data", str(data)]) == 0


def test_auctions_can_be_queued(data: Path) -> None:
    p = planned(data, command="predict auctions", args={"corpus": "sleeper", "out": "a.json"})
    assert p.argv[:2] == ("predict", "auctions")


# ------------------------------------------------- the queue keeps up with the CLI

NOT_QUEUEABLE: dict[str, set[str]] = {
    # The salt that hashes account ids stays the owner's, and so does the forgotten
    # list: a queued crawl always reads the owner's default one.
    "sleeper crawl": {"salt-file", "forgotten"},
    # `--need-salt` goes with a salt file the queue never names.
    "sleeper seasons": {"salt-file", "forgotten", "need-salt"},
    # The sealed final-test drafts are opened once, for a go/no-go decision Caleb makes,
    # so no queued job can open them on a session's say-so.
    "backtest run": {"open-seal"},
}
"""Options the real command has that the queue leaves out on purpose."""


def _cli_options() -> dict[str, set[str]]:
    """Every long option of every queued command, read from the real parsers."""
    import argparse

    from ontheclock import sleeper_cli
    from ontheclock.backtest import cli as backtest_cli
    from ontheclock.prediction import cli as predict_cli
    from ontheclock.sanity import cli as sanity_cli

    parser = argparse.ArgumentParser()
    groups = parser.add_subparsers(dest="platform")
    for module in (sleeper_cli, predict_cli, backtest_cli, sanity_cli):
        module.add_parser(groups)

    def subparsers(p: argparse.ArgumentParser) -> dict[str, argparse.ArgumentParser]:
        for action in p._actions:
            if isinstance(action, argparse._SubParsersAction):
                return dict(action.choices)
        return {}

    found: dict[str, set[str]] = {}
    for name, spec in COMMANDS.items():
        p = parser
        for word in spec.argv:
            p = subparsers(p)[word]
        found[name] = {
            option[2:]
            for action in p._actions
            for option in action.option_strings
            if option.startswith("--") and option != "--help"
        }
    return found


def test_every_queue_option_exists_on_the_real_command() -> None:
    for name, options in _cli_options().items():
        assert set(COMMANDS[name].options) <= options, name


def test_the_queue_offers_every_option_of_its_commands() -> None:
    """A new option on a queued command must be added to the queue's allowlist (or to
    NOT_QUEUEABLE with a reason): `predict train --workers` was missed once."""
    for name, options in _cli_options().items():
        missing = options - set(COMMANDS[name].options) - NOT_QUEUEABLE.get(name, set())
        assert not missing, f"{name}: {sorted(missing)}"


def test_training_workers_can_be_queued(data: Path) -> None:
    p = planned(data, args={"corpus": "sleeper", "out": "m", "workers": 4})
    assert "--workers=4" in p.argv
    with pytest.raises(JobRejectedError, match="workers must be"):
        planned(data, args={"corpus": "sleeper", "out": "m", "workers": 17})


def test_season_stats_can_be_queued(data: Path) -> None:
    p = planned(
        data,
        command="sleeper stats",
        args={"season": ["2015", "2016"], "out": "stats"},
    )
    assert p.argv[:2] == ("sleeper", "stats")
    assert sorted(p.argv[2:]) == sorted(["--season=2015", "--season=2016", f"--out={p.outputs[0]}"])
    assert p.timeout_s == 0.5 * 3600
    with pytest.raises(JobRejectedError, match="allowed form"):
        planned(data, command="sleeper stats", args={"season": ["15"], "out": "stats"})


def test_weekly_saves_can_be_queued(data: Path) -> None:
    args: dict[str, object] = {
        "kind": "projections",
        "season": ["2025", "2026"],
        "week": [15, 16],
        "out": "weekly",
    }
    p = planned(data, command="sleeper weekly", args=args)
    assert p.argv[:2] == ("sleeper", "weekly")
    assert {"--kind=projections", "--season=2025", "--week=16"} <= set(p.argv)
    with pytest.raises(JobRejectedError, match="week must be"):
        planned(data, command="sleeper weekly", args={**args, "week": [19]})
    with pytest.raises(JobRejectedError, match="kind must be"):
        planned(data, command="sleeper weekly", args={**args, "kind": "all"})


def test_a_list_of_weeks_can_be_queued_for_the_leak_check(data: Path) -> None:
    (data / "captures").mkdir()
    args = {"captures": "captures", "season": "2026", "week": [15, 16]}
    p = planned(data, command="sleeper leak-check", args=args)
    assert {"--week=15", "--week=16"} <= set(p.argv)
    with pytest.raises(JobRejectedError):
        planned(data, command="sleeper leak-check", args={**args, "week": [True]})
