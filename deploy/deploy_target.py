#!/usr/bin/env python3
"""Picks the commit the automatic deploy deploys: the newest commit on main whose checks
have all passed, at or after the commit that started the run.

    deploy_target.py SHA      # .github/workflows/deploy.yml, step "Pick the commit"

Why (12-16): merges landed about every 8 minutes, faster than the backend checks run.
Each deploy run then saw that main had moved on, left the deploy to the newer commit's
run, and ended green; the newer run did the same, and production stayed on one commit
for over an hour while seven merged PRs waited. Now a run deploys the newest commit on
main that is ready, even when main has moved on past it again.

A commit is

- **ready** when its "backend" push run passed and every check run on it is complete and
  passed (skipped and neutral count as passed);
- **pending** while any of those is still running;
- **bad** when one failed;
- **no-ci** when "backend" never ran for it (a change outside what goes into the image:
  its image is an older commit's, so it is passed over).

Check runs named ``deploy:`` (this workflow) or ``monitor:`` (the server health check,
which runs on main's newest commit all day and may wait on a timer or find the server
down) are not waited for.

The decision, made again every ``POLL`` seconds for ``WAIT`` at most:

1. The *anchor* is the run's commit, or the newest commit below it that "backend" ran for.
2. Walking main from its newest commit down to the anchor, the first **ready** commit is
   deployed: the anchor's or a newer one's code, never an older one.
3. Otherwise, if the anchor is **bad**, the run fails (a check failed on main: the
   deploy-alert issue says so), naming the failed checks.
4. Otherwise (the anchor or everything newer still running) it waits and looks again,
   and fails if nothing is ready after ``WAIT``.

Writes ``target=<sha>`` to ``$GITHUB_OUTPUT`` and a line to ``$GITHUB_STEP_SUMMARY``.
Exit 0 with a target, 1 if nothing may be deployed, 2 bad arguments. Needs
``GITHUB_TOKEN`` (checks: read, actions: read) and ``GITHUB_REPOSITORY``; reads main's
history from the checkout (``git fetch origin main`` first). Standard library only.
"""

from __future__ import annotations

import os
import subprocess
import sys
import time
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from server_alert import GitHub

POLL = 30.0
WAIT = 30 * 60.0
MAX_COMMITS = 50
"""How far down main the walk looks (about six hours of busy merging)."""
NOT_WAITED_FOR = ("deploy:", "monitor:")
PASSED = {"success", "skipped", "neutral"}
BACKEND = "backend.yml"


@dataclass(frozen=True)
class State:
    status: str  # ready | pending | bad | no-ci
    detail: str = ""


def classify(backend_runs: list[dict[str, Any]], check_runs: list[dict[str, Any]]) -> State:
    """A commit's state from its "backend" push runs (newest first) and check runs."""
    if not backend_runs:
        return State("no-ci")
    backend = backend_runs[0]
    if backend.get("status") != "completed":
        return State("pending", "backend is still running")
    if backend.get("conclusion") != "success":
        return State("bad", f"backend: {backend.get('conclusion')}")
    waited = [r for r in check_runs if not str(r.get("name", "")).startswith(NOT_WAITED_FOR)]
    bad = [
        f"{r.get('name')}: {r.get('conclusion')}"
        for r in waited
        if r.get("status") == "completed" and r.get("conclusion") not in PASSED
    ]
    if bad:
        return State("bad", "; ".join(bad))
    pending = [str(r.get("name")) for r in waited if r.get("status") != "completed"]
    if pending:
        return State("pending", "still running: " + ", ".join(pending))
    return State("ready")


def decide(commits: list[str], sha: str, state_of: Callable[[str], State]) -> tuple[str, str]:
    """('deploy', sha) | ('fail', why) | ('wait', why), from main's commits newest
    first (they include ``sha``)."""
    below = commits[commits.index(sha) :] if sha in commits else [sha]
    anchor, anchor_state = sha, None
    for commit in below:
        anchor_state = state_of(commit)
        if anchor_state.status != "no-ci":
            anchor = commit
            break
    if anchor_state is None or anchor_state.status == "no-ci":
        return "fail", f"no commit at or below {sha[:12]} in the last {len(below)} has checks"
    newer = commits[: commits.index(anchor)] if anchor in commits else []
    for commit in newer:
        if state_of(commit).status == "ready":
            return "deploy", commit
    if anchor_state.status == "ready":
        return "deploy", anchor
    if anchor_state.status == "bad":
        return "fail", f"a check did not pass on {anchor[:12]}: {anchor_state.detail}"
    return "wait", f"{anchor[:12]}: {anchor_state.detail}"


# ------------------------------------------------------------------ GitHub and git


def main_commits(limit: int = MAX_COMMITS) -> list[str]:
    subprocess.run(["git", "fetch", "-q", "origin", "main"], check=True, timeout=120)
    out = subprocess.run(
        ["git", "rev-list", "--first-parent", f"--max-count={limit}", "origin/main"],
        check=True,
        capture_output=True,
        text=True,
        timeout=60,
    ).stdout
    return out.split()


def state_from_github(github: GitHub) -> Callable[[str], State]:
    """A reader that asks GitHub only about commits not yet settled: a ready, bad or
    no-ci commit is remembered for the run (two calls a commit a look would pass the
    token's 1,000 calls an hour within half an hour of waiting)."""
    settled: dict[str, State] = {}

    def state_of(commit: str) -> State:
        if commit in settled:
            return settled[commit]
        runs = github.call(
            "GET", f"/actions/workflows/{BACKEND}/runs?head_sha={commit}&event=push&per_page=5"
        )
        found = list((runs or {}).get("workflow_runs") or [])
        checks = github.call("GET", f"/commits/{commit}/check-runs?per_page=100") if found else {}
        state = classify(found, list((checks or {}).get("check_runs") or []))
        if state.status != "pending":
            settled[commit] = state
        return state

    return state_of


def pick(
    sha: str,
    commits: Callable[[], list[str]],
    state_of: Callable[[str], State],
    *,
    wait: float = WAIT,
    poll: float = POLL,
    sleep: Callable[[float], None] = time.sleep,
    clock: Callable[[], float] = time.monotonic,
) -> tuple[str, str]:
    """('deploy', sha) or ('fail', why), looking again every ``poll`` s for ``wait`` s."""
    deadline = clock() + wait
    while True:
        verdict, what = decide(commits(), sha, state_of)
        if verdict != "wait":
            return verdict, what
        if clock() >= deadline:
            return "fail", f"checks still running after {wait / 60:.0f} minutes ({what})"
        print(f"waiting: {what}", flush=True)
        sleep(poll)


def append(path: str | None, text: str) -> None:
    if path:
        with open(path, "a", encoding="utf-8") as handle:
            handle.write(text + "\n")


def main(argv: list[str], env: dict[str, str] | None = None) -> int:
    env = dict(os.environ) if env is None else env
    if len(argv) != 1 or not argv[0].isalnum():
        print(__doc__, file=sys.stderr)
        return 2
    sha = argv[0].lower()
    github = GitHub(env["GITHUB_REPOSITORY"], env["GITHUB_TOKEN"])
    verdict, what = pick(sha, main_commits, state_from_github(github))
    summary = env.get("GITHUB_STEP_SUMMARY")
    if verdict == "deploy":
        if what == sha:
            line = f"Deploying {what[:12]}, the commit that started this run."
        else:
            line = (
                f"Deploying {what[:12]}, the newest commit on main whose checks passed "
                f"(this run started for {sha[:12]})."
            )
        print(line)
        append(summary, line)
        append(env.get("GITHUB_OUTPUT"), f"target={what}")
        return 0
    print(f"::error::Not deploying: {what}")
    append(summary, f"Not deploying: {what}")
    return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
