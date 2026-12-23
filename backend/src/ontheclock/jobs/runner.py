"""Run queued jobs on the owner's PC, one at a time.

Folders, all under ``<data>/jobs/``:

* ``queue/``: job files (``*.json``, see :mod:`ontheclock.jobs.spec`) waiting to run,
  taken oldest first. A file is only taken once it has stopped changing (a copy still
  being written is left for the next look).
* ``running/``: the one job running now. A job found here at start-up was running when
  the runner stopped, and is moved to ``failed/`` with an ``interrupted`` result.
* ``done/``, ``failed/``, ``rejected/``: where each job file ends up.
* ``results/<id>/``: ``output.log`` (everything the command printed), ``job.json`` and
  ``result.json`` (status, exit code, times, reason). Reports the command writes go
  where its ``out`` option says, inside the data folder.

**Guards.** A job runs only once enough memory is free (``min_free_start``) and is
stopped if free memory stays below ``min_free_run`` for three checks in a row, so a
big job can't push the PC into swapping while it is in use. Every job has a time limit
(its command's default, or less), and the whole process tree is stopped when it is
hit. The runner itself ends after ``max_hours``, or when a ``STOP`` file appears in
``jobs/`` (after the job that is running finishes), or with ``once`` when the queue
is empty. Stopping the runner itself (Ctrl+C) stops the job it is running too, and
files it as ``interrupted``. Only one runner can hold the folder at a time. Windows is
kept awake only while a job runs (:mod:`ontheclock.jobs.awake`). Commands run at normal
priority with no shell, no console input, and the data folder as working directory.

**One job never stops the queue.** A job whose files can't be written (a full disk) is
failed and the runner goes on; a job file another program holds open (a virus scanner
on Windows) is passed over for :data:`HELD_RETRY_S`, or until it changes, while the
jobs behind it run.
"""

from __future__ import annotations

import json
import logging
import os
import shutil
import signal
import subprocess
import sys
import time
from collections.abc import Callable, Iterator, Mapping, Sequence
from contextlib import contextmanager, suppress
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import IO, Any

from ontheclock.jobs.awake import keep_awake
from ontheclock.jobs.memory import free_bytes
from ontheclock.jobs.spec import JobRejectedError, PlannedJob, parse_job, plan

log = logging.getLogger(__name__)

GB = 1024**3
DEFAULT_PROGRAM: tuple[str, ...] = (sys.executable, "-m", "ontheclock.cli")
LOW_MEMORY_CHECKS = 3
"""Checks in a row below ``min_free_run`` before a job is stopped (one dip is fine)."""
SETTLE_S = 5.0
"""A queued file must be this old (unchanged) before it is taken."""
KILL_GRACE_S = 10.0
HELD_RETRY_S = 300.0
"""A job file that could not be taken (another program holds it) is passed over for
this long, or until it changes, so the jobs behind it still run."""


class RunnerBusyError(RuntimeError):
    """Another runner holds the jobs folder."""


@dataclass(slots=True)
class JobResult:
    id: str
    status: str
    """``done``, ``failed``, ``rejected``, ``timeout``, ``low memory`` or ``interrupted``."""
    reason: str = ""
    exit_code: int | None = None
    started: str | None = None
    ended: str | None = None
    minutes: float | None = None
    command: str = ""
    args: list[str] = field(default_factory=list)

    def to_json(self) -> str:
        return json.dumps(
            {
                "id": self.id,
                "status": self.status,
                "reason": self.reason,
                "exit_code": self.exit_code,
                "started": self.started,
                "ended": self.ended,
                "minutes": self.minutes,
                "command": self.command,
                "args": self.args,
            },
            indent=1,
        )


@dataclass(slots=True)
class RunnerSummary:
    results: list[JobResult] = field(default_factory=list)
    stop_reason: str = ""

    def text(self) -> str:
        counts: dict[str, int] = {}
        for result in self.results:
            counts[result.status] = counts.get(result.status, 0) + 1
        done = ", ".join(f"{n} {status}" for status, n in sorted(counts.items())) or "no jobs"
        return f"runner stopped: {self.stop_reason}. {done}."


class JobRunner:
    def __init__(
        self,
        data_root: Path,
        *,
        program: Sequence[str] = DEFAULT_PROGRAM,
        min_free_start: float = 2.0 * GB,
        min_free_run: float = 0.75 * GB,
        poll_s: float = 30.0,
        check_s: float = 15.0,
        settle_s: float = SETTLE_S,
        free_memory: Callable[[], int | None] = free_bytes,
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], None] = time.sleep,
        wall_time: Callable[[], float] = time.time,
    ) -> None:
        if not data_root.is_dir():
            raise ValueError(f"no data folder at {data_root}")
        if min_free_run > min_free_start:
            raise ValueError("min_free_run must not be above min_free_start")
        self.root = data_root.resolve()
        self.jobs = self.root / "jobs"
        self.program = tuple(program)
        self.min_free_start = min_free_start
        self.min_free_run = min_free_run
        self.poll_s = poll_s
        self.check_s = check_s
        self.settle_s = settle_s
        self._free = free_memory
        self._clock = clock
        self._sleep = sleep
        self._wall = wall_time
        self._waiting_logged = False
        # Job files that could not be taken: name -> (modified time, look again at).
        self._held: dict[str, tuple[float | None, float]] = {}

    # ---------------------------------------------------------------- folders

    def folder(self, name: str) -> Path:
        return self.jobs / name

    def _ensure_folders(self) -> None:
        for name in ("queue", "running", "done", "failed", "rejected", "results"):
            self.folder(name).mkdir(parents=True, exist_ok=True)

    # ------------------------------------------------------------------- loop

    def run(self, *, max_hours: float, once: bool = False) -> RunnerSummary:
        if not 0 < max_hours <= 24 * 7:
            raise ValueError("max_hours must be above 0 and at most a week")
        self._ensure_folders()
        summary = RunnerSummary()
        deadline = self._clock() + max_hours * 3600
        with _exclusive(self.jobs / "runner.lock"):
            self._recover()
            while True:
                if (self.jobs / "STOP").exists():
                    summary.stop_reason = "STOP file"
                    break
                if self._clock() >= deadline:
                    summary.stop_reason = f"ran for {max_hours:g} hours"
                    break
                path = self._next_job()
                if path is None:
                    if once:
                        summary.stop_reason = "queue empty"
                        break
                    self._sleep(self.poll_s)
                    continue
                if not self._memory_ok(self.min_free_start):
                    if once:
                        summary.stop_reason = "not enough free memory to start a job"
                        break
                    self._sleep(self.poll_s)
                    continue
                self._waiting_logged = False
                result = self.run_one(path)
                if result is not None:  # None: held by another program, passed over
                    summary.results.append(result)
        log.info("%s", summary.text())
        return summary

    def _next_job(self) -> Path | None:
        now = self._wall()
        ready = []
        names = set()
        for path in self.folder("queue").glob("*.json"):
            try:
                mtime = path.stat().st_mtime
            except OSError:
                continue
            names.add(path.name)
            if now - mtime >= self.settle_s and not self._is_held(path.name, mtime):
                ready.append((mtime, path.name, path))
        self._held = {name: held for name, held in self._held.items() if name in names}
        return min(ready)[2] if ready else None

    def _is_held(self, name: str, mtime: float) -> bool:
        held = self._held.get(name)
        return held is not None and held[0] == mtime and self._clock() < held[1]

    def _hold(self, path: Path, why: str) -> None:
        """Pass over a job file that could not be taken or filed away, for a while."""
        try:
            mtime: float | None = path.stat().st_mtime
        except OSError:
            mtime = None
        if path.name not in self._held:  # once per file, not on every look
            log.warning(
                "could not %s; will look again in %g minutes or once it changes",
                why,
                HELD_RETRY_S / 60,
            )
        self._held[path.name] = (mtime, self._clock() + HELD_RETRY_S)

    def _memory_ok(self, needed: float) -> bool:
        free = self._free()
        if free is None or free >= needed:
            return True
        if not self._waiting_logged:
            log.info("waiting for memory: %.1f GB free, need %.1f", free / GB, needed / GB)
            self._waiting_logged = True
        return False

    def _recover(self) -> None:
        for path in self.folder("running").glob("*.json"):
            results = self.folder("results") / path.stem
            kept = _status_in(results / "result.json")
            if kept is None:
                result = JobResult(
                    path.stem, "interrupted", "the runner stopped while it was running"
                )
                self._finish(path, result, "failed", results)
            else:  # it had ended and was written up; only the filing away was missed
                self._file(path, "done" if kept == "done" else "failed")

    # -------------------------------------------------------------- one job

    def run_one(self, path: Path) -> JobResult | None:
        """Validate and run one queued job file, and file it away. ``None`` when the file
        could not be taken (another program holds it): it stays in the queue."""
        try:
            job = parse_job(path.read_text(encoding="utf-8"))
            planned = plan(job, self.root)
            results = self.folder("results") / job.id
            if results.exists() or (self.folder("running") / f"{job.id}.json").exists():
                raise JobRejectedError(f"a job with id {job.id!r} already ran")
        except (JobRejectedError, OSError, UnicodeDecodeError) as exc:
            result = JobResult(path.stem, "rejected", str(exc))
            log.warning("rejected %s: %s", path.name, exc)
            if not self._finish(path, result, "rejected", self._reject_dir(path)):
                self._hold(path, f"file away rejected {path.name}")
                return None
            return result
        running = self.folder("running") / f"{job.id}.json"
        try:
            shutil.move(str(path), running)
        except OSError as exc:
            self._hold(path, f"take {path.name} ({exc})")
            return None
        self._held.pop(path.name, None)
        try:
            results.mkdir(parents=True)
            (results / "job.json").write_text(job.model_dump_json(indent=1), encoding="utf-8")
            result = self._execute(planned, results)
        except OSError as exc:  # a full disk, say: this job failed, the queue goes on
            result = JobResult(job.id, "failed", f"could not keep its files: {exc}")
            result.command, result.args = job.command, list(planned.argv)
        except BaseException:  # Ctrl+C: the job was stopped with the runner; say so
            stopped = JobResult(job.id, "interrupted", "the runner was stopped while it ran")
            stopped.command, stopped.args = job.command, list(planned.argv)
            self._finish(running, stopped, "failed", results)
            raise
        self._finish(running, result, "done" if result.status == "done" else "failed", results)
        log.info("job %s: %s %s", job.id, result.status, result.reason)
        return result

    def _reject_dir(self, path: Path) -> Path:
        name = path.stem if path.stem else "job"
        candidate = self.folder("results") / f"rejected-{name}"
        n = 1
        while candidate.exists():
            n += 1
            candidate = self.folder("results") / f"rejected-{name}-{n}"
        return candidate

    def _execute(self, planned: PlannedJob, results: Path) -> JobResult:
        job = planned.job
        argv = [*self.program, *planned.argv]
        result = JobResult(job.id, "failed", command=job.command, args=list(planned.argv))
        started_at = self._clock()
        result.started = _now()
        limit = started_at + planned.timeout_s
        with (
            keep_awake(),  # Windows may not sleep while the job runs
            (results / "output.log").open("w", encoding="utf-8") as out,
        ):
            out.write(f"$ ontheclock {' '.join(planned.argv)}\n")
            out.flush()
            try:
                process = _launch(argv, cwd=self.root, out=out)
            except OSError as exc:
                result.reason = f"could not start: {exc}"
                result.ended = _now()
                return result
            try:
                result.status, result.reason = self._watch(process, limit)
            except BaseException:  # Ctrl+C reaches only the runner: the job has its own
                _stop_tree(process)  # process group and would go on, outside every guard
                raise
            result.exit_code = process.returncode
        result.ended = _now()
        result.minutes = round((self._clock() - started_at) / 60, 1)
        if result.status == "done" and result.exit_code != 0:
            result.status = "failed"
            result.reason = f"exit code {result.exit_code}"
        return result

    def _watch(self, process: subprocess.Popen[bytes], limit: float) -> tuple[str, str]:
        low = 0
        while True:
            try:
                process.wait(timeout=self.check_s)
                return "done", ""
            except subprocess.TimeoutExpired:
                pass
            if self._clock() >= limit:
                _stop_tree(process)
                return "timeout", "ran past its time limit and was stopped"
            free = self._free()
            low = low + 1 if free is not None and free < self.min_free_run else 0
            if low >= LOW_MEMORY_CHECKS:
                _stop_tree(process)
                return "low memory", (
                    f"stopped: free memory stayed under {self.min_free_run / GB:.1f} GB"
                )

    def _finish(self, job_file: Path, result: JobResult, folder: str, results_dir: Path) -> bool:
        """Write ``result.json``, then move the job file into ``folder``. Never raises;
        False if the job file could not be moved."""
        try:
            results_dir.mkdir(parents=True, exist_ok=True)
            (results_dir / "result.json").write_text(result.to_json(), encoding="utf-8")
        except OSError as exc:
            log.warning("could not write the result of %s: %s", result.id, exc)
        return self._file(job_file, folder)

    def _file(self, job_file: Path, folder: str) -> bool:
        target = self.folder(folder) / job_file.name
        n = 1
        while target.exists():
            n += 1
            target = self.folder(folder) / f"{job_file.stem}-{n}{job_file.suffix}"
        try:
            shutil.move(str(job_file), target)
        except OSError as exc:
            log.warning("could not move %s: %s", job_file.name, exc)
            return False
        return True


def _status_in(result_file: Path) -> str | None:
    """The status a ``result.json`` holds, or None if there is none to read."""
    try:
        status = json.loads(result_file.read_text(encoding="utf-8")).get("status")
    except (OSError, ValueError, AttributeError):
        return None
    return status if isinstance(status, str) else None


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def _launch(argv: Sequence[str], *, cwd: Path, out: IO[str]) -> subprocess.Popen[bytes]:
    """Start the command with no shell, no input, at normal priority, in its own
    process group (so a stop reaches its worker processes too)."""
    extra: dict[str, Any] = {}
    if sys.platform == "win32":  # pragma: no cover - Windows only
        extra["creationflags"] = (
            subprocess.NORMAL_PRIORITY_CLASS | subprocess.CREATE_NEW_PROCESS_GROUP
        )
    else:
        extra["start_new_session"] = True
    env = {**job_environment(os.environ), "PYTHONUNBUFFERED": "1"}
    return subprocess.Popen(  # noqa: S603 - fixed program, allowlisted arguments, no shell
        list(argv),
        cwd=cwd,
        stdin=subprocess.DEVNULL,
        stdout=out,
        stderr=subprocess.STDOUT,
        env=env,
        **extra,
    )


SECRET_WORDS = ("KEY", "TOKEN", "SECRET", "PASSWORD", "CREDENTIAL")
SECRET_PREFIXES = ("RAILWAY_", "ANTHROPIC_")


def job_environment(environ: Mapping[str, str]) -> dict[str, str]:
    """The runner's environment without anything that looks like a credential: no
    queued command needs one, and the runner may be started in a window where the
    owner set a research key."""
    return {
        name: value
        for name, value in environ.items()
        if not name.upper().startswith(SECRET_PREFIXES)
        and not any(word in name.upper() for word in SECRET_WORDS)
    }


def _stop_tree(process: subprocess.Popen[bytes]) -> None:
    """Stop the job and every process it started."""
    if process.poll() is not None:
        return
    if sys.platform == "win32":  # pragma: no cover - Windows only
        subprocess.run(  # noqa: S603 - fixed system tool
            ["taskkill", "/T", "/F", "/PID", str(process.pid)],  # noqa: S607
            check=False,
            capture_output=True,
            timeout=60,
        )
    else:
        try:
            os.killpg(process.pid, signal.SIGTERM)
            process.wait(timeout=KILL_GRACE_S)
        except (ProcessLookupError, subprocess.TimeoutExpired):
            pass
        with suppress(ProcessLookupError):
            os.killpg(process.pid, signal.SIGKILL)
    try:
        process.wait(timeout=KILL_GRACE_S)
    except subprocess.TimeoutExpired:  # pragma: no cover - a process that won't die
        process.kill()
        process.wait(timeout=KILL_GRACE_S)


def runner_busy(data_root: Path) -> bool:
    """Whether a runner holds ``<data>/jobs`` now (creates nothing if no runner ever ran)."""
    lock_path = data_root / "jobs" / "runner.lock"
    if not lock_path.is_file():
        return False
    try:
        with _exclusive(lock_path):
            return False
    except RunnerBusyError:
        return True


@contextmanager
def _exclusive(lock_path: Path) -> Iterator[None]:
    """Hold an OS lock on ``lock_path`` (released by the OS if the runner dies)."""
    handle = lock_path.open("a+")
    try:
        try:
            if sys.platform == "win32":  # pragma: no cover - Windows only
                import msvcrt

                handle.seek(0)
                msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl

                fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            raise RunnerBusyError(f"another runner is using {lock_path.parent}") from exc
        yield
    finally:
        handle.close()
