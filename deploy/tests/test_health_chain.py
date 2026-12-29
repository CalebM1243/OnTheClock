"""Tests for deploy/health_chain.py: the health check starts its next run only after a
real wait, and only from the newest run. Nothing here reaches GitHub.

    python3 deploy/tests/test_health_chain.py
"""

from __future__ import annotations

import io
import re
import sys
import unittest
import urllib.error
from contextlib import redirect_stdout
from datetime import UTC, datetime, timedelta
from email.message import Message
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any
from unittest.mock import patch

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


REPO = Path(__file__).resolve().parents[2]
ESPN = hc.DAILY[0]
CAPTURES = hc.DAILY[1]
AUDIT = hc.DAILY[2]
MONTHLY = hc.DAILY[-1]


def started(workflow_event: str, created: datetime, branch: str = "main") -> dict[str, Any]:
    return {"event": workflow_event, "created_at": iso(created), "head_branch": branch}


class Workflows(sa.GitHub):
    """A fake GitHub for keep-on: workflow states, runs, and what to refuse."""

    def __init__(
        self,
        states: dict[str, str] | None = None,
        *,
        earlier_runs: list[dict[str, Any]] | None = None,
        fail: dict[str, Exception] | None = None,
    ) -> None:
        super().__init__("owner/repo", "token")
        self.states = {name: "active" for name in hc.scheduled_workflows()}
        self.states |= states or {}
        self.runs = [OWN, *(earlier_runs or [])]
        self.fail = fail or {}
        self.enabled: list[str] = []
        self.asked: list[str] = []

    def call(self, method: str, path: str, body: dict[str, Any] | None = None) -> Any:
        self.asked.append(path)
        for part, error in self.fail.items():
            if part in path:
                raise error
        if method == "PUT":
            assert path.endswith("/enable"), path
            self.enabled.append(path.split("/")[3])
            return None
        assert method == "GET", (method, path)
        if path.startswith("/actions/runs/"):
            return OWN
        if path.startswith("/actions/workflows?"):
            return {
                "workflows": [
                    {"path": f".github/workflows/{name}", "state": state}
                    for name, state in self.states.items()
                ]
            }
        return {"workflow_runs": self.runs}


def refused(code: int) -> urllib.error.HTTPError:
    return urllib.error.HTTPError("url", code, "refused", Message(), None)


class KeepOn(unittest.TestCase):
    ENV = {"GITHUB_RUN_ID": "10"}

    def daily(self, github: Workflows, env: dict[str, str] | None = None) -> str:
        with redirect_stdout(io.StringIO()) as printed:
            result = hc.keep_on_daily(github, self.ENV | (env or {}))
        return printed.getvalue() + result

    def test_reads_the_schedules_from_the_workflow_files(self) -> None:
        with TemporaryDirectory() as folder:
            Path(folder, "a.yml").write_text('on:\n  schedule:\n    - cron: "1 2 * * *"\n')
            Path(folder, "b.yml").write_text("on:\n  push:\n  # schedule: none\n")
            self.assertEqual(hc.scheduled_workflows(Path(folder)), ["a.yml"])

    def test_every_workflow_with_a_cron_line_is_covered(self) -> None:
        with_cron = {
            path.name
            for path in (REPO / ".github" / "workflows").glob("*.y*ml")
            if re.search(r"^\s*- cron:", path.read_text(), re.MULTILINE)
        }
        self.assertEqual(set(hc.scheduled_workflows()), with_cron)
        self.assertIn(hc.WORKFLOW, with_cron)

    def test_all_on(self) -> None:
        github = Workflows()
        self.assertIn("schedules are on", self.daily(github))
        self.assertEqual(github.enabled, hc.scheduled_workflows())

    def test_off_for_inactivity_is_enabled_and_reported_in_the_summary(self) -> None:
        github = Workflows({"espn-mock.yml": "disabled_inactivity"})
        with TemporaryDirectory() as folder:
            summary = Path(folder, "summary")
            self.assertIn(
                "espn-mock.yml", self.daily(github, {"GITHUB_STEP_SUMMARY": str(summary)})
            )
            self.assertIn("espn-mock.yml", summary.read_text())
        self.assertIn("espn-mock.yml", github.enabled)

    def test_off_by_hand_is_left_alone(self) -> None:
        github = Workflows({"audit.yml": "disabled_manually"})
        self.daily(github)
        self.assertNotIn("audit.yml", github.enabled)
        self.assertIn(hc.WORKFLOW, github.enabled)

    def test_one_refusal_does_not_stop_the_others(self) -> None:
        github = Workflows(fail={"audit.yml/enable": refused(403)})
        self.assertIn("::warning::could not enable audit.yml", self.daily(github))
        self.assertEqual(len(github.enabled), len(hc.scheduled_workflows()) - 1)

    def test_a_timeout_or_refusal_only_warns(self) -> None:
        for error in (TimeoutError("timed out"), refused(500), urllib.error.URLError("down")):
            for part in ("/actions/runs/", "/actions/workflows?", "/enable"):
                with self.subTest(part=part, error=error):
                    self.assertIn("::warning::", self.daily(Workflows(fail={part: error})))

    def test_a_refused_revival_is_not_reported_as_switched_on(self) -> None:
        github = Workflows(
            {"audit.yml": "disabled_inactivity"}, fail={"audit.yml/enable": refused(403)}
        )
        revived, problems = hc.keep_on(github, hc.scheduled_workflows())
        self.assertEqual(revived, [])
        self.assertEqual(len(problems), 1)

    def test_a_workflow_github_does_not_list_is_a_problem(self) -> None:
        revived, problems = hc.keep_on(Workflows(), ["gone.yml"])
        self.assertEqual((revived, problems), ([], ["GitHub does not list gone.yml"]))

    def test_the_command_succeeds_when_github_fails(self) -> None:
        github = Workflows(fail={"/actions/": refused(500)})
        env = self.ENV | {"GITHUB_REPOSITORY": "owner/repo", "GITHUB_TOKEN": "token"}
        with patch.object(hc, "GitHub", return_value=github), redirect_stdout(io.StringIO()):
            self.assertEqual(hc.main(["keep-on"], env), 0)

    def test_later_runs_of_the_day_do_not_count(self) -> None:
        github = Workflows(earlier_runs=[run(11, NOW - timedelta(minutes=1))])
        self.daily(github)
        self.assertTrue(github.enabled)

    def test_late_in_the_day_one_page_of_runs_is_enough(self) -> None:
        # The page is the newest 30, about 6.5 hours: it need not reach back to midnight.
        own = NOW.replace(hour=23)
        page = [run(100 - n, own - timedelta(minutes=13 * n)) for n in range(1, 30)]
        github = Workflows(earlier_runs=page)
        github.runs = page
        with patch.dict(OWN, created_at=iso(own)):
            self.assertFalse(hc.first_of_day(github, "10"))

    def test_asks_only_for_runs_on_main(self) -> None:
        github = Workflows()
        self.daily(github)
        self.assertTrue(any("/runs?branch=main&" in path for path in github.asked))

    def test_only_the_first_run_of_the_day(self) -> None:
        earlier = run(9, NOW - timedelta(minutes=30), status="completed")
        github = Workflows(earlier_runs=[earlier])
        self.assertIn("earlier today", self.daily(github))
        self.assertEqual(github.enabled, [])
        yesterday = run(8, NOW - timedelta(hours=3), status="completed")
        pull = run(7, NOW - timedelta(minutes=30), event="pull_request")
        github = Workflows(earlier_runs=[yesterday, pull])
        self.daily(github)
        self.assertTrue(github.enabled)


class Overdue(unittest.TestCase):
    def test_the_table_matches_each_workflows_cron_line(self) -> None:
        for job in hc.DAILY:
            text = (REPO / ".github" / "workflows" / job.workflow).read_text()
            crons = re.findall(r'cron: "([^"]+)"', text)
            self.assertEqual(len(crons), 1, job.workflow)
            minute, hour, day, month, weekday = crons[0].split()
            self.assertEqual(day, "*" if job.day is None else str(job.day), job.workflow)
            self.assertEqual((int(minute), int(hour)), (job.minute, job.hour), job.workflow)
            if job.weekday is None:
                self.assertEqual(weekday, "*", job.workflow)
            else:  # cron counts Sunday 0, Python Monday 0
                self.assertEqual(int(weekday), (job.weekday + 1) % 7, job.workflow)
            if job.months is None:
                self.assertEqual(month, "*", job.workflow)
            else:
                listed: set[int] = set()
                for part in month.split(","):
                    low, _, high = part.partition("-")
                    listed |= set(range(int(low), int(high or low) + 1))
                self.assertEqual(listed, set(job.months), job.workflow)

    def test_last_due(self) -> None:
        wed = datetime(2026, 12, 16, 10, 10, tzinfo=UTC)  # a Wednesday
        self.assertEqual(hc.last_due(ESPN, wed), datetime(2026, 12, 16, 9, 17, tzinfo=UTC))
        # Within LATE of today's time: yesterday's is the last due.
        early = datetime(2026, 12, 16, 9, 40, tzinfo=UTC)
        self.assertEqual(hc.last_due(ESPN, early), datetime(2026, 12, 15, 9, 17, tzinfo=UTC))
        self.assertEqual(hc.last_due(AUDIT, wed), datetime(2026, 12, 14, 13, 17, tzinfo=UTC))
        march = datetime(2027, 3, 1, 20, 0, tzinfo=UTC)
        self.assertIsNone(hc.last_due(CAPTURES, march))
        self.assertEqual(
            hc.last_due(CAPTURES, datetime(2027, 1, 1, 20, 0, tzinfo=UTC)),
            datetime(2027, 1, 1, 14, 23, tzinfo=UTC),
        )

    def test_the_monthly_build_is_due_once_a_month_however_late(self) -> None:
        march = datetime(2027, 3, 3, 11, 41, tzinfo=UTC)
        due = {
            march + timedelta(minutes=44): datetime(2027, 2, 3, 11, 41, tzinfo=UTC),
            march + hc.LATE: march,
            datetime(2027, 4, 3, 11, 41, tzinfo=UTC): march,
        }
        for now, expected in due.items():
            self.assertEqual(hc.last_due(MONTHLY, now), expected)
        late = datetime(2027, 3, 25, tzinfo=UTC)
        february = started("schedule", datetime(2027, 2, 3, 12, tzinfo=UTC))
        by_hand = started("workflow_dispatch", datetime(2027, 3, 9, tzinfo=UTC))
        self.assertTrue(hc.is_overdue(MONTHLY, [february], late))
        self.assertFalse(hc.is_overdue(MONTHLY, [by_hand, february], late))

    def test_every_workflow_with_a_time_is_in_the_table(self) -> None:
        # deploy.yml's night run is not: its own time check lets only 4 AM through.
        listed = {job.workflow for job in hc.DAILY} | {hc.WORKFLOW, "deploy.yml"}
        self.assertEqual(listed, set(hc.scheduled_workflows()))

    def test_missed_run_is_overdue(self) -> None:
        now = datetime(2026, 12, 16, 10, 10, tzinfo=UTC)
        runs = [
            started("schedule", datetime(2026, 12, 15, 9, 20, tzinfo=UTC)),  # yesterday's
            started("pull_request", datetime(2026, 12, 16, 9, 30, tzinfo=UTC)),  # a PR's
            started("workflow_dispatch", datetime(2026, 12, 16, 9, 30, tzinfo=UTC), "x"),
        ]
        self.assertTrue(hc.is_overdue(ESPN, runs, now))

    def test_a_late_cron_or_manual_run_counts(self) -> None:
        now = datetime(2026, 12, 16, 11, 0, tzinfo=UTC)
        for event in ("schedule", "workflow_dispatch"):
            runs = [started(event, datetime(2026, 12, 16, 10, 40, tzinfo=UTC))]
            self.assertFalse(hc.is_overdue(ESPN, runs, now), event)

    def test_off_season_is_never_overdue(self) -> None:
        self.assertFalse(hc.is_overdue(CAPTURES, [], datetime(2027, 3, 10, 20, tzinfo=UTC)))

    def test_start_overdue_dispatches_only_the_missed_ones(self) -> None:
        now = datetime(2026, 12, 16, 15, 30, tzinfo=UTC)
        answers = {
            "espn-mock.yml": [],  # missed today's 09:17
            "captures-health.yml": [
                started("schedule", datetime(2026, 12, 16, 14, 30, tzinfo=UTC))
            ],
            "audit.yml": [started("schedule", datetime(2026, 12, 14, 13, 20, tzinfo=UTC))],
            "reminders.yml": [started("schedule", datetime(2026, 12, 16, 15, 15, tzinfo=UTC))],
            "sleeper-mock.yml": [started("schedule", datetime(2026, 12, 16, 9, 50, tzinfo=UTC))],
            "sleeper-leagues.yml": [started("schedule", datetime(2026, 12, 15, 16, 30, tzinfo=UTC))],
            "monthly-build.yml": [started("schedule", datetime(2026, 12, 3, 11, 50, tzinfo=UTC))],
            "front-peek.yml": [started("schedule", datetime(2026, 12, 16, 12, 40, tzinfo=UTC))],
        }
        calls: list[tuple[str, str]] = []

        class Fake(sa.GitHub):
            def call(self, method: str, path: str, body: Any = None) -> Any:
                calls.append((method, path))
                if method == "GET":
                    name = path.split("/")[3]
                    return {"workflow_runs": answers[name]}
                return None

        self.assertEqual(hc.start_overdue(Fake("o/r", "t"), now), ["espn-mock.yml"])
        self.assertIn(("POST", "/actions/workflows/espn-mock.yml/dispatches"), calls)
        self.assertEqual(sum(m == "POST" for m, _ in calls), 1)

    def test_pull_request_traffic_does_not_hide_a_cron_run(self) -> None:
        # 25 pull request runs newer than the cron run: a fake that honors branch and
        # per_page like GitHub's list, newest first. Without branch=main the cron run
        # falls off the page and the workflow looks missed.
        now = datetime(2026, 12, 16, 10, 5, tzinfo=UTC)
        cron = {**started("schedule", datetime(2026, 12, 16, 9, 20, tzinfo=UTC))}
        pull_requests = [
            {
                "event": "pull_request",
                "created_at": iso(datetime(2026, 12, 16, 9, 30, tzinfo=UTC) + timedelta(minutes=n)),
                "head_branch": f"claude/branch-{n}",
            }
            for n in range(25)
        ]
        everything = sorted([cron, *pull_requests], key=lambda run: run["created_at"], reverse=True)
        posts: list[str] = []

        class Fake(sa.GitHub):
            def call(self, method: str, path: str, body: Any = None) -> Any:
                if method == "POST":
                    posts.append(path)
                    return None
                query = dict(part.split("=") for part in path.split("?")[1].split("&"))
                runs = [
                    run
                    for run in everything
                    if "branch" not in query or run["head_branch"] == query["branch"]
                ]
                return {"workflow_runs": runs[: int(query["per_page"])]}

        # Only the ESPN mock is due at 09:17 within the window checked here.
        started_now = hc.start_overdue(Fake("o/r", "t"), now)
        self.assertNotIn("espn-mock.yml", started_now)
        self.assertFalse([path for path in posts if "espn-mock" in path])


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
