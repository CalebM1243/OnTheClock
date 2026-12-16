#!/usr/bin/env python3
"""Keeps the server health check running about every 15 minutes, whether or not GitHub's
cron starts it (issue #355: GitHub started 1 of ~78 scheduled runs on 2026-12-15/16).

    health_chain.py next     # .github/workflows/server-health.yml, job "next"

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

Needs ``GITHUB_TOKEN`` (actions: write), ``GITHUB_REPOSITORY`` and ``GITHUB_RUN_ID``.
Standard library only.
"""

from __future__ import annotations

import os
import sys
from datetime import UTC, datetime, timedelta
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
    if argv != ["next"]:
        print(__doc__, file=sys.stderr)
        return 2
    github = GitHub(env["GITHUB_REPOSITORY"], env["GITHUB_TOKEN"])
    print(next_run(github, env["GITHUB_RUN_ID"], datetime.now(UTC)))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
