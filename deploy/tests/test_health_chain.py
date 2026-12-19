"""Tests for deploy/health_chain.py: the health check starts its next run only after a
real wait, and only from the newest run. Nothing here reaches GitHub.

    python3 deploy/tests/test_health_chain.py
"""

from __future__ import annotations

import io
import sys
import unittest
from contextlib import redirect_stdout
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import health_chain as hc
import server_alert as sa

NOW = datetime(2027, 8, 30, 1, 30, tzinfo=UTC)


def iso(moment: datetime) -> str:
    return moment.strftime("%Y-%m-%dT%H:%M:%SZ")


def run(
    run_id: int,
    created: datetime,
    *,
    started: datetime | None = None,
    status: str = "in_progress",
    event: str = "workflow_dispatch",
    branch: str = "main",
) -> dict[str, Any]:
    return {
        "id": run_id,
        "created_at": iso(created),
        "run_started_at": iso(started or created),
        "status": status,
        "event": event,
        "head_branch": branch,
    }


OWN = run(10, NOW - timedelta(minutes=15))


class Decide(unittest.TestCase):
    def test_dispatches_after_the_timer(self) -> None:
        self.assertEqual(hc.decide(OWN, [OWN], NOW), "dispatch")

    def test_no_timer_starts_nothing(self) -> None:
        # The job reached in 3 minutes: no wait timer, so no fast loop.
        own = run(10, NOW - timedelta(minutes=3))
        self.assertEqual(hc.decide(own, [own], NOW), "no-timer")

    def test_just_under_the_floor_is_no_timer(self) -> None:
        own = run(10, NOW - hc.MIN_WAIT + timedelta(seconds=1))
        self.assertEqual(hc.decide(own, [], NOW), "no-timer")

    def test_a_rerun_counts_from_its_own_start(self) -> None:
        # Re-run of an old run: created long ago, this attempt started 2 minutes ago.
        own = run(10, NOW - timedelta(hours=5), started=NOW - timedelta(minutes=2))
        self.assertEqual(hc.decide(own, [], NOW), "no-timer")

    def test_newer_live_run_carries_on(self) -> None:
        newer = run(11, NOW - timedelta(minutes=4), event="schedule")
        self.assertEqual(hc.decide(OWN, [newer, OWN], NOW), "newer-run")

    def test_newer_deploy_triggered_run_carries_on(self) -> None:
        newer = run(11, NOW - timedelta(minutes=1), status="queued", event="workflow_run")
        self.assertEqual(hc.decide(OWN, [newer], NOW), "newer-run")

    def test_ignores_runs_that_do_not_carry_the_chain(self) -> None:
        others = [
            run(11, NOW - timedelta(minutes=4), status="completed"),  # finished
            run(12, NOW - timedelta(minutes=4), event="pull_request"),  # tests only
            run(13, NOW - timedelta(minutes=4), branch="some-branch"),  # not main
            run(9, NOW - timedelta(minutes=20)),  # older than this run
        ]
        self.assertEqual(hc.decide(OWN, others, NOW), "dispatch")


class FakeGitHub(sa.GitHub):
    def __init__(self, own: dict[str, Any], others: list[dict[str, Any]]) -> None:
        super().__init__("owner/repo", "token")
        self.own, self.others = own, others
        self.calls: list[tuple[str, str, Any]] = []

    def call(self, method: str, path: str, body: dict[str, Any] | None = None) -> Any:
        self.calls.append((method, path, body))
        if path == f"/actions/runs/{self.own['id']}":
            return self.own
        if path.startswith(f"/actions/workflows/{hc.WORKFLOW}/runs"):
            return {"workflow_runs": self.others}
        if method == "POST" and path == f"/actions/workflows/{hc.WORKFLOW}/dispatches":
            return None
        raise AssertionError(f"unexpected call {method} {path}")


class NextRun(unittest.TestCase):
    def posts(self, github: FakeGitHub) -> list[Any]:
        return [body for method, _, body in github.calls if method == "POST"]

    def test_dispatches_the_workflow_on_main(self) -> None:
        github = FakeGitHub(OWN, [OWN])
        self.assertEqual(hc.next_run(github, "10", NOW), "started the next health check")
        self.assertEqual(self.posts(github), [{"ref": "main"}])

    def test_no_timer_warns_and_starts_nothing(self) -> None:
        own = run(10, NOW - timedelta(minutes=2))
        github = FakeGitHub(own, [own])
        out = io.StringIO()
        with redirect_stdout(out):
            said = hc.next_run(github, "10", NOW)
        self.assertEqual(said, "no wait timer; started nothing")
        self.assertIn("::warning::", out.getvalue())
        self.assertIn("docs/MONITORING.md", out.getvalue())
        self.assertEqual(self.posts(github), [])

    def test_newer_run_starts_nothing(self) -> None:
        github = FakeGitHub(OWN, [run(11, NOW - timedelta(minutes=1)), OWN])
        hc.next_run(github, "10", NOW)
        self.assertEqual(self.posts(github), [])

    def test_empty_runs_list_still_dispatches(self) -> None:
        github = FakeGitHub(OWN, [])
        hc.next_run(github, "10", NOW)
        self.assertEqual(len(self.posts(github)), 1)


class Main(unittest.TestCase):
    def test_wrong_arguments_print_usage(self) -> None:
        err = io.StringIO()
        old, sys.stderr = sys.stderr, err
        try:
            self.assertEqual(hc.main([], env={}), 2)
        finally:
            sys.stderr = old
        self.assertIn("health_chain.py next", err.getvalue())


if __name__ == "__main__":
    unittest.main()
