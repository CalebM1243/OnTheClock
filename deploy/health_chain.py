#!/usr/bin/env python3
"""Keeps the server health check running about every 15 minutes, whether or not GitHub's
cron starts it (issue #355: GitHub started 1 of ~78 scheduled runs on 2026-12-15/16).

    health_chain.py next     # .github/workflows/server-health.yml, job "next"
    health_chain.py overdue  # the same job: start the checks cron skipped
    health_chain.py keep-on  # the same job: keep the scheduled workflows switched on

Each run of server-health.yml ends with a job that waits in the ``health-timer``
environment (its wait timer holds no runner, so CI's runner queue is not slowed) and
then calls this, which starts the next run with ``workflow_dispatch`` (GitHub lets a
workflow's own token start that event). Two guards stop it from going wrong:

- **No fast loop.** If the job started less than ``MIN_WAIT`` after its run did, the
  environment has no wait timer (or no longer has one): it starts nothing and says how
  to set the timer. Each link of the chain is then at least ``MIN_WAIT`` apart.
- **One chain.** Cron runs, deploys and manual runs each end in this job too. Only the
  newest live run carries on: a run that sees a newer non-pull-request run on main,
  not yet finished, starts nothing, as that one will.

A chain that stops (GitHub outage, cancelled run) starts again at the next completed
deploy on main (``workflow_run`` trigger), cron run or manual run.

``overdue`` rides on the same chain for the other scheduled workflows (:data:`DAILY`),
which GitHub's cron skipped too (12-16: the nightly ESPN mock's first 09:17 never
started; the captures check's 14:23 ran at 07:02 the next day). Each time it runs, a
workflow whose last due time passed more than ``LATE`` ago, with no cron or manual run
on main since, is started once by hand. A run started this way counts as that day's.

``keep-on`` is for quiet months: GitHub switches a public repository's scheduled
workflows off after 60 days with no repository activity, which between February and
August would leave the server unwatched just before the draft (issue #514). On the
first run of each UTC day it enables every workflow that has a ``schedule:``, including
one GitHub has already switched off. One a person disabled by hand stays off. It never
fails its job: what goes wrong is a warning, and the next day tries again.

Needs ``GITHUB_TOKEN`` (actions: write), ``GITHUB_REPOSITORY`` and ``GITHUB_RUN_ID``.
Standard library only.
"""

from __future__ import annotations

import os
import re
import sys
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from server_alert import GitHub

WORKFLOW = "server-health.yml"
BRANCH = "main"
ENVIRONMENT = "health-timer"
# The timer the owner sets is 13 minutes (docs/MONITORING.md); a run with no timer
# reaches the job in 1-4 minutes. Anything between counts as "no timer".
MIN_WAIT = timedelta(minutes=10)
# Events whose runs carry the chain. A pull request run only tests the scripts.
CHAIN_EVENTS = frozenset({"schedule", "workflow_dispatch", "workflow_run"})


@dataclass(frozen=True)
class Scheduled:
    """A workflow's cron time (UTC), kept equal to its ``cron:`` line by a test."""

    workflow: str
    hour: int
    minute: int
    weekday: int | None = None  # Monday 0; None: every day
    day: int | None = None  # of the month, 1 to 28; None: every day
    months: frozenset[int] | None = None  # None: all year


DAILY = (
    Scheduled("espn-mock.yml", 9, 17),
    Scheduled("captures-health.yml", 14, 23, months=frozenset({4, 5, 6, 7, 8, 9, 10, 11, 12, 1})),
    Scheduled("audit.yml", 13, 17, weekday=0),
    Scheduled("reminders.yml", 15, 11),
    Scheduled("sleeper-mock.yml", 9, 47),
    Scheduled("sleeper-leagues.yml", 16, 23, months=frozenset({9, 10, 11, 12, 1})),
    Scheduled("front-peek.yml", 12, 37),
    Scheduled("monthly-build.yml", 11, 41, day=3),
)
LATE = timedelta(minutes=45)
"""How late a run may start before it is started by hand (cron is often a few minutes
late, and a manual start then would make two runs)."""
STARTED_BY = frozenset({"schedule", "workflow_dispatch"})
WORKFLOWS_DIR = Path(__file__).resolve().parents[1] / ".github" / "workflows"
KEPT_ON = frozenset({"active", "disabled_inactivity"})
"""GitHub's states to enable: not ``disabled_manually`` (a person's choice)."""


def last_due(job: Scheduled, now: datetime) -> datetime | None:
    """The latest time ``job`` was due at or before ``now - LATE`` (eight days back, a
    month for a monthly one)."""
    latest = now - LATE
    for back in range(9 if job.day is None else 32):
        day = (latest - timedelta(days=back)).date()
        due = datetime(day.year, day.month, day.day, job.hour, job.minute, tzinfo=UTC)
        if due > latest:
            continue
        if job.weekday is not None and due.weekday() != job.weekday:
            continue
        if job.day is not None and due.day != job.day:
            continue
        if job.months is not None and due.month not in job.months:
            continue
        return due
    return None


def is_overdue(job: Scheduled, runs: list[dict[str, Any]], now: datetime) -> bool:
    """Whether ``job`` missed its last due time: no cron or manual run on main since."""
    due = last_due(job, now)
    if due is None:
        return False
    since = due - timedelta(minutes=10)
    return not any(
        run.get("event") in STARTED_BY
        and run.get("head_branch") == BRANCH
        and stamp(run["created_at"]) >= since
        for run in runs
    )


def start_overdue(github: GitHub, now: datetime) -> list[str]:
    started = []
    for job in DAILY:
        # branch=main: a pull request run's head_branch is its own branch, and a busy
        # night of them would push the cron run off the page (review of PR 387).
        found = (
            github.call(
                "GET", f"/actions/workflows/{job.workflow}/runs?branch={BRANCH}&per_page=20"
            )
            or {}
        )
        if is_overdue(job, list(found.get("workflow_runs") or []), now):
            github.call("POST", f"/actions/workflows/{job.workflow}/dispatches", {"ref": BRANCH})
            started.append(job.workflow)
    return started


def scheduled_workflows(directory: Path = WORKFLOWS_DIR) -> list[str]:
    """The file names of the workflows that have a ``schedule:`` trigger."""
    return sorted(
        path.name
        for path in directory.glob("*.yml")
        if re.search(r"^  schedule:", path.read_text(encoding="utf-8"), re.MULTILINE)
    )


def first_of_day(github: GitHub, run_id: str) -> bool:
    """Whether no earlier run of the chain on main was created on this run's UTC day."""
    own = github.call("GET", f"/actions/runs/{run_id}")
    created = stamp(own["created_at"])
    # Newest first, so a page holds this run and the ones just before it.
    recent = (
        github.call("GET", f"/actions/workflows/{WORKFLOW}/runs?branch={BRANCH}&per_page=30") or {}
    )
    return not any(
        run.get("id") != own.get("id")
        and run.get("event") in CHAIN_EVENTS
        and stamp(run["created_at"]).date() == created.date()
        and stamp(run["created_at"]) < created
        for run in recent.get("workflow_runs") or []
    )


def keep_on(github: GitHub, scheduled: list[str]) -> tuple[list[str], list[str]]:
    """Enables the ``scheduled`` workflows. Returns those GitHub had switched off for
    inactivity and were enabled, and what went wrong."""
    try:
        listed = github.call("GET", "/actions/workflows?per_page=100") or {}
    except (OSError, ValueError) as error:
        return [], [f"could not list the workflows: {error}"]
    states = {
        str(found.get("path", "")).rsplit("/", 1)[-1]: found.get("state")
        for found in listed.get("workflows") or []
    }
    revived, problems = [], []
    for workflow in scheduled:
        state = states.get(workflow)
        if state is None:
            problems.append(f"GitHub does not list {workflow}")
        if state not in KEPT_ON:
            continue
        try:
            github.call("PUT", f"/actions/workflows/{workflow}/enable")
        except (OSError, ValueError) as error:
            problems.append(f"could not enable {workflow}: {error}")
            continue
        if state != "active":
            revived.append(workflow)
    return revived, problems


def keep_on_daily(github: GitHub, env: dict[str, str]) -> str:
    try:
        if not first_of_day(github, env["GITHUB_RUN_ID"]):
            return "schedules were seen to earlier today"
    except (OSError, ValueError, KeyError, TypeError) as error:
        print(f"::warning::Could not tell whether this is the day's first run: {error}")
    revived, problems = keep_on(github, scheduled_workflows())
    for problem in problems:
        print(f"::warning::{problem}")
    if revived:
        note = "GitHub had switched these off for inactivity; switched back on: "
        note += ", ".join(revived)
        if summary := env.get("GITHUB_STEP_SUMMARY"):
            with open(summary, "a", encoding="utf-8") as file:
                file.write(note + "\n")
        return note
    return "some schedules could not be checked" if problems else "schedules are on"


def stamp(text: str) -> datetime:
    return datetime.fromisoformat(text.replace("Z", "+00:00"))


def decide(own: dict[str, Any], others: list[dict[str, Any]], now: datetime) -> str:
    """'dispatch', 'no-timer' or 'newer-run', from this run and the workflow's recent
    runs (GitHub's run objects)."""
    started = stamp(own.get("run_started_at") or own["created_at"])
    if now - started < MIN_WAIT:
        return "no-timer"
    created = stamp(own["created_at"])
    for run in others:
        if (
            run.get("id") != own.get("id")
            and run.get("status") != "completed"
            and run.get("event") in CHAIN_EVENTS
            and run.get("head_branch") == BRANCH
            and stamp(run["created_at"]) > created
        ):
            return "newer-run"
    return "dispatch"


def next_run(github: GitHub, run_id: str, now: datetime) -> str:
    own = github.call("GET", f"/actions/runs/{run_id}")
    recent = github.call("GET", f"/actions/workflows/{WORKFLOW}/runs?per_page=30") or {}
    verdict = decide(own, list(recent.get("workflow_runs") or []), now)
    if verdict == "dispatch":
        github.call("POST", f"/actions/workflows/{WORKFLOW}/dispatches", {"ref": BRANCH})
        return "started the next health check"
    if verdict == "newer-run":
        return "a newer run carries the chain on; started nothing"
    print(
        f"::warning::The {ENVIRONMENT!r} environment has no wait timer, so health checks "
        "run only when GitHub's cron starts them (it often doesn't). Set one: "
        "docs/MONITORING.md, 'Checks every 15 minutes'."
    )
    return "no wait timer; started nothing"


def main(argv: list[str], env: dict[str, str] | None = None) -> int:
    env = dict(os.environ) if env is None else env
    if argv not in (["next"], ["overdue"], ["keep-on"]):
        print(__doc__, file=sys.stderr)
        return 2
    github = GitHub(env["GITHUB_REPOSITORY"], env["GITHUB_TOKEN"])
    if argv == ["keep-on"]:
        print(keep_on_daily(github, env))
        return 0
    if argv == ["overdue"]:
        started = start_overdue(github, datetime.now(UTC))
        print("started " + ", ".join(started) if started else "nothing overdue")
        return 0
    print(next_run(github, env["GITHUB_RUN_ID"], datetime.now(UTC)))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
