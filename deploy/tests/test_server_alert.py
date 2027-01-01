"""Tests for deploy/server_alert.py: what counts as wrong, and the one issue per kind
that opens, changes, stays quiet and closes. Nothing here reaches GitHub or the server.

    python3 deploy/tests/test_server_alert.py
"""

from __future__ import annotations

import http.server
import io
import json
import sys
import tempfile
import threading
import unittest
import urllib.error
from datetime import UTC, date, datetime, timedelta, tzinfo
from pathlib import Path
from typing import Any, ClassVar

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import server_alert as sa

NOW = datetime(2027, 8, 30, 1, 2, tzinfo=UTC)
HEALTHY = {
    "status": "ok",
    "models": "present",
    "health": "ok",
    "alerts": [],
    "commit": "abc",
}


class FakeGitHub(sa.GitHub):
    """Issues and labels kept in memory; every call recorded."""

    def __init__(self) -> None:
        super().__init__("owner/repo", "token")
        self.issues: dict[int, dict[str, Any]] = {}
        self.comments: dict[int, list[str]] = {}
        self.labels: set[str] = set()
        self.calls: list[tuple[str, str]] = []
        # Earlier runs of a mock workflow (the ESPN one unless set), newest first:
        # (event, marker step). Other workflows have no runs.
        self.runs: list[tuple[str, str | None]] = []
        self.workflow = sa.ESPN_WORKFLOW
        self.days: dict[int, str] = {}
        self.unassignable = False

    def call(self, method: str, path: str, body: dict[str, Any] | None = None) -> Any:
        self.calls.append((method, path))
        body = body or {}
        if method == "POST" and path == "/labels":
            if body["name"] in self.labels:
                raise urllib.error.HTTPError(path, 422, "exists", {}, io.BytesIO())  # type: ignore[arg-type]
            self.labels.add(body["name"])
            return None
        if method == "GET" and path.startswith("/issues?state=all"):
            label = path.split("labels=")[1].split("&")[0]
            return [i for i in self.issues.values() if label in i["labels"]]
        if method == "GET" and path.startswith("/issues/"):
            return [{"body": text} for text in self.comments.get(int(path.split("/")[2]), [])]
        if method == "GET" and path.startswith("/issues?"):
            label = path.split("labels=")[1].split("&")[0]
            return [
                i for i in self.issues.values() if i["state"] == "open" and label in i["labels"]
            ] + [{"number": 999, "pull_request": {}, "state": "open", "labels": [label]}]
        if method == "GET" and path.startswith("/actions/workflows/"):
            if not path.startswith(f"/actions/workflows/{self.workflow}/runs?"):
                return {"workflow_runs": []}
            look = int(path.split("per_page=")[1])
            return {
                "workflow_runs": [
                    {"id": 100 + i, "event": event, "created_at": self.days.get(i, "")}
                    for i, (event, _) in enumerate(self.runs)
                ][:look]
            }
        if method == "GET" and path.startswith("/actions/runs/"):
            _, marker = self.runs[int(path.split("/")[3]) - 100]
            steps = [
                {"name": "Install", "conclusion": "success"},
                {
                    "name": sa.MARK_FAILED,
                    "conclusion": "success" if marker == "failed" else "skipped",
                },
                {
                    "name": sa.MARK_PASSED,
                    "conclusion": "success" if marker == "ok" else "skipped",
                },
                {
                    "name": sa.MARK_SKIPPED,
                    "conclusion": "success" if marker == "skipped" else "skipped",
                },
            ]
            return {"jobs": [{"steps": steps}]}
        if method == "POST" and path == "/issues":
            if self.unassignable and "assignees" in body:
                raise urllib.error.HTTPError(path, 422, "no", {}, io.BytesIO())  # type: ignore[arg-type]
            number = len(self.issues) + 1
            made = NOW.isoformat()
            self.issues[number] = {"number": number, "state": "open", "created_at": made, **body}
            return self.issues[number]
        number = int(path.split("/")[2])
        if method == "POST" and path.endswith("/assignees"):
            self.issues[number]["assignees"] = body["assignees"]
            return None
        if method == "POST" and path.endswith("/comments"):
            self.comments.setdefault(number, []).append(body["body"])
            return None
        if method == "PATCH":
            self.issues[number].update(body)
            return None
        raise AssertionError(f"unexpected call {method} {path}")


class WhatIsWrong(unittest.TestCase):
    def test_a_healthy_server(self) -> None:
        self.assertEqual(sa.problems_in(HEALTHY), [])

    def test_no_answer(self) -> None:
        (problem,) = sa.problems_in(None)
        self.assertTrue(problem.startswith("Down:"))
        self.assertIn("docs/DRAFT_DAY.md", problem)
        self.assertIn("plan or trial has ended", problem)
        self.assertIn("Actions > deploy > Run workflow", problem)

    def test_each_thing_wrong_is_one_line(self) -> None:
        body = {
            **HEALTHY,
            "status": "starting",
            "models": "unreadable",
            "alerts": ["errors", "slowAdvice", "new<thing>"],
        }
        found = sa.problems_in(body)
        self.assertEqual(
            [p.split(":")[0] for p in found],
            ["Status", "Models", "Errors", "Slow advice", "Alert"],
        )

    def test_late_weekly_files_raise_an_alert_and_older_servers_do_not(self) -> None:
        (problem,) = sa.problems_in({**HEALTHY, "weeklyFiles": "late"})
        self.assertTrue(problem.startswith("Weekly files late:"))
        self.assertEqual(sa.problems_in({**HEALTHY, "weeklyFiles": "ok"}), [])
        self.assertEqual(sa.problems_in({**HEALTHY, "weeklyFiles": "off"}), [])
        self.assertEqual(sa.problems_in(HEALTHY), [])

    def test_damaged_data_and_no_accounts_each_raise_an_alert(self) -> None:
        (damaged,) = sa.problems_in({**HEALTHY, "data": "damaged", "accounts": "present"})
        self.assertTrue(damaged.startswith("Data damaged:"))
        (none,) = sa.problems_in({**HEALTHY, "data": "ok", "accounts": "none"})
        self.assertTrue(none.startswith("No accounts:"))
        self.assertEqual(sa.problems_in({**HEALTHY, "data": "ok", "accounts": "present"}), [])

    def test_a_stopped_removal_of_unused_accounts_raises_an_alert(self) -> None:
        (found,) = sa.problems_in({**HEALTHY, "unusedAccounts": "stopped"})
        self.assertTrue(found.startswith("Unused accounts:"))

    def test_open_signup_alerts_at_80_percent_at_the_cap_and_at_the_day_cap(self) -> None:
        def open_with(count: int, today: int = 0) -> dict[str, object]:
            return {
                **HEALTHY,
                "signup": "open",
                "accountCount": count,
                "accountMax": 200,
                "newToday": today,
                "newTodayMax": 50,
            }

        self.assertEqual(sa.problems_in(open_with(159)), [])
        (near,) = sa.problems_in(open_with(160))
        self.assertTrue(near.startswith("Accounts at 80%"))
        (full,) = sa.problems_in({**open_with(200), "signup": "full"})
        self.assertTrue(full.startswith("Accounts full"))
        (day,) = sa.problems_in({**open_with(10, today=50), "signup": "full"})
        self.assertTrue(day.startswith("Day cap reached"))
        # Closed sign-up, or a server that sends no numbers, raises nothing.
        self.assertEqual(sa.problems_in({**open_with(200), "signup": "invite"}), [])
        self.assertEqual(sa.problems_in({**HEALTHY, "signup": "open"}), [])
        self.assertEqual(sa.problems_in(HEALTHY), [])  # a server without the fields

    def test_a_store_at_80_percent_of_its_total_alerts(self) -> None:
        def use(**shares: object) -> dict[str, object]:
            return {
                **HEALTHY,
                "storeUse": {k: {"usedMb": 1, "share": v} for k, v in shares.items()},
            }

        self.assertEqual(sa.problems_in(use(leagueCopies=0.79, espnNumbers=0.1)), [])
        (copies,) = sa.problems_in(use(leagueCopies=0.8, espnUploads=0.2))
        self.assertTrue(copies.startswith("Saved ESPN league pages are 80% full"))
        self.assertEqual(
            len(sa.problems_in(use(leagueCopies=1.0, espnUploads=0.95, espnNumbers=0.9))),
            3,
        )
        # Missing, odd or older answers raise nothing.
        for odd in (
            None,
            "x",
            {"leagueCopies": "x"},
            {"leagueCopies": {"share": True}},
            {},
        ):
            self.assertEqual(sa.problems_in({**HEALTHY, "storeUse": odd}), [])

    def test_a_nearly_full_disk_and_the_shared_drafts_store_alert(self) -> None:
        self.assertEqual(sa.problems_in({**HEALTHY, "diskFreeMb": 200}), [])
        (low,) = sa.problems_in({**HEALTHY, "diskFreeMb": 199})
        self.assertTrue(low.startswith("Disk nearly full: 199 MB free"))
        self.assertEqual(sa.problems_in({**HEALTHY, "diskFreeMb": True}), [])
        self.assertEqual(sa.problems_in({**HEALTHY, "diskFreeMb": "x"}), [])
        (drafts,) = sa.problems_in(
            {**HEALTHY, "storeUse": {"sharedDrafts": {"usedMb": 90, "share": 0.9}}}
        )
        self.assertTrue(drafts.startswith("Shared past drafts are 90% full"))

    def test_the_disk_alert_names_the_largest_stores(self) -> None:
        stores = {
            name: {"usedMb": used, "limitMb": 300}
            for name, used in (("accounts", 1), ("captures", 90), ("models", 60), ("rewind", 30))
        }
        body = {**HEALTHY, "diskFreeMb": 150, "diskUse": {"stores": stores}}
        (low,) = sa.problems_in(body)
        self.assertIn("Largest: captures 90 MB, models 60 MB, rewind 30 MB.", low)

    def test_a_store_well_over_its_limit_alerts(self) -> None:
        def use(used: float) -> dict[str, object]:
            stores = {"keptSleeper": {"usedMb": used, "limitMb": 40}, "other": {"usedMb": 9}}
            return {**HEALTHY, "diskUse": {"stores": stores}}

        self.assertEqual(sa.problems_in(use(52)), [])
        (over,) = sa.problems_in(use(53))
        self.assertTrue(over.startswith("Store keptSleeper is over its limit"))
        self.assertEqual(sa.problems_in({**HEALTHY, "diskUse": "x"}), [])

    def test_a_sunday_of_live_scores_with_no_room_alerts(self) -> None:
        short = {"day": "2027-01-03", "freeMb": 150}
        (found,) = sa.problems_in({**HEALTHY, "liveDayShort": short})
        self.assertTrue(found.startswith("Sunday scores will not be saved: "))
        self.assertIn("2027-01-03", found)
        self.assertIn("150 MB free", found)
        self.assertEqual(sa.problems_in({**HEALTHY, "liveDayShort": {"day": 3}}), [])
        self.assertEqual(sa.problems_in({**HEALTHY, "liveDayShort": True}), [])

    def test_a_sunday_being_lost_alerts_and_is_told_at_once(self) -> None:
        lost = {"day": "2027-01-03", "why": "Sleeper's answer could not be read"}
        (found,) = sa.problems_in({**HEALTHY, "liveDayFailing": lost})
        self.assertTrue(found.startswith(f"{sa.LOST_SUNDAY}: "))
        self.assertIn("2027-01-03", found)
        self.assertIn("could not be read", found)
        self.assertEqual(sa.urgent_in([found]), {sa.LOST_SUNDAY})
        self.assertEqual(sa.problems_in({**HEALTHY, "liveDayFailing": {"day": 3}}), [])

    def test_saving_that_stops_quietly_alerts(self) -> None:
        def found(now: str, **said: object) -> list[str]:
            return sa.problems_in({**HEALTHY, **said}, datetime.fromisoformat(now))

        (stopped,) = found("2027-03-01T12:00:00+00:00", keepersStopped=["club changes"])
        self.assertTrue(stopped.startswith("Daily saving stopped: "))
        self.assertIn("club changes", stopped)
        season = {"captures": "ok", "capturesNote": "2027 week 3"}
        lines = {**season, "capturesLinesAt": "2027-09-20T00:00+00:00"}
        self.assertEqual(found("2027-09-21T23:00:00+00:00", **lines), [])
        (late,) = found("2027-09-22T00:00:00+00:00", **lines)
        self.assertIn("betting lines", late)
        off = {**lines, "capturesNote": "Sleeper says post"}
        self.assertEqual(found("2027-10-22T00:00:00+00:00", **off), [])
        for at in ("", "2027-08-06T00:00+00:00"):
            (ranks,) = found("2027-08-10T00:00:00+00:00", capturesRankersAt=at)
            self.assertIn("ranks", ranks)
        fresh = "2027-08-09T00:00+00:00"
        self.assertEqual(found("2027-08-10T00:00:00+00:00", capturesRankersAt=fresh), [])
        self.assertEqual(found("2027-07-10T00:00:00+00:00", capturesRankersAt=""), [])
        self.assertEqual(found("2027-08-10T00:00:00+00:00"), [])

    def test_draft_prices_that_stop_alert(self) -> None:
        def found(day: str, at: str) -> list[str]:
            now = datetime.fromisoformat(f"{day}T00:00:00+00:00")
            return sa.problems_in({**HEALTHY, "capturesPricesAt": at}, now)

        # July: the site may not serve the season yet; once it has, copies must go on.
        self.assertEqual(found("2027-07-20", ""), [])
        (stopped,) = found("2027-07-20", "2027-07-10T00:00+00:00")
        self.assertIn("draft prices", stopped)
        (never,) = found("2027-08-06", "")
        self.assertIn("draft prices", never)
        self.assertEqual(found("2027-08-06", "2027-08-05T00:00+00:00"), [])
        self.assertEqual(found("2027-10-01", "2027-09-15T00:00+00:00"), [])

    def test_an_older_server_without_alerts_is_fine(self) -> None:
        self.assertEqual(sa.problems_in({"status": "ok", "commit": "abc"}), [])

    def test_hidden_details_are_a_problem_that_names_the_secret(self) -> None:
        (problem,) = sa.problems_in({"status": "ok"})
        self.assertIn("OTC_STATUS_TOKEN", problem)


class Asking(unittest.TestCase):
    def serve(self, answers: list[tuple[int, bytes]]) -> str:
        queue = list(answers)
        seen = self.seen = []  # type: ignore[var-annotated]

        class Handler(http.server.BaseHTTPRequestHandler):
            def do_GET(self) -> None:
                seen.append(self.headers.get("Authorization"))
                status, body = queue.pop(0) if queue else (503, b"")
                self.send_response(status)
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *_: object) -> None:
                pass

        server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        return f"http://127.0.0.1:{server.server_address[1]}/"

    def test_tries_again_after_a_failed_answer(self) -> None:
        url = self.serve([(503, b""), (200, b"not json"), (200, json.dumps(HEALTHY).encode())])
        waits: list[float] = []
        self.assertEqual(sa.read_health(url, sleep=waits.append), HEALTHY)
        self.assertEqual(waits, [60.0, 60.0])

    def test_sends_the_status_token_only_when_given(self) -> None:
        url = self.serve([(200, json.dumps(HEALTHY).encode())] * 2)
        sa.read_health(url, token="status-token", sleep=lambda _: None)
        sa.read_health(url, sleep=lambda _: None)
        self.assertEqual(self.seen, ["Bearer status-token", None])

    def test_gives_up_after_three(self) -> None:
        url = self.serve([])
        waits: list[float] = []
        self.assertIsNone(sa.read_health(url, sleep=waits.append))
        self.assertEqual(waits, [60.0, 60.0])  # no wait after the last


class OneIssuePerKind(unittest.TestCase):
    def test_opens_stays_quiet_changes_then_closes(self) -> None:
        github = FakeGitHub()
        self.assertEqual(sa.sync(github, sa.SERVER, [], "d", NOW), "quiet")
        self.assertEqual(github.issues, {})

        down = sa.problems_in(None)
        self.assertEqual(sa.sync(github, sa.SERVER, down, "d", NOW), "opened")
        issue = github.issues[1]
        self.assertEqual(issue["labels"], ["server-alert"])
        self.assertEqual(issue["title"], "Server alert: Down")
        self.assertIn("https://github.com/owner/repo/blob/main/docs/MONITORING.md", issue["body"])
        self.assertIn("server-alert", github.labels)

        # The same trouble 15 minutes later: no new email.
        calls = len(github.calls)
        self.assertEqual(sa.sync(github, sa.SERVER, down, "d", NOW), "unchanged")
        self.assertEqual(
            github.calls[calls:],
            [("GET", "/issues?state=open&labels=server-alert&per_page=20")],
        )

        # Something else is wrong now. The owner was told of "Down", so no comment
        # (it would be a mail); the issue says so.
        slow = sa.problems_in({**HEALTHY, "alerts": ["slowAdvice"]})
        self.assertEqual(sa.sync(github, sa.SERVER, slow, "d", NOW), "updated")
        self.assertNotIn(1, github.comments)
        self.assertIn("Slow advice", issue["body"])
        self.assertEqual(sa.sync(github, sa.SERVER, slow, "d", NOW), "unchanged")

        self.assertEqual(sa.sync(github, sa.SERVER, [], "d", NOW), "closed")
        self.assertEqual(issue["state"], "closed")
        self.assertIn("All well again at 2027-08-30 01:02 UTC", issue["body"])

        # The next trouble opens a new issue; the label is there already (422).
        self.assertEqual(sa.sync(github, sa.SERVER, down, "d", NOW), "opened")
        self.assertEqual(sorted(github.issues), [1, 2])

    def test_the_kinds_keep_their_own_issues(self) -> None:
        github = FakeGitHub()
        sa.sync(github, sa.DEPLOY, ["Deploy: failed"], "run", NOW)
        self.assertEqual(sa.sync(github, sa.SERVER, [], "d", NOW), "quiet")
        self.assertEqual(github.issues[1]["state"], "open")

    def test_another_label_error_is_not_swallowed(self) -> None:
        class Broken(FakeGitHub):
            def call(self, method: str, path: str, body: dict[str, Any] | None = None) -> Any:
                if path == "/labels":
                    raise urllib.error.HTTPError(path, 403, "no", {}, io.BytesIO())  # type: ignore[arg-type]
                return super().call(method, path, body)

        with self.assertRaises(urllib.error.HTTPError):
            sa.sync(Broken(), sa.SERVER, ["Down: x"], "d", NOW)


class Telling(unittest.TestCase):
    """The owner is mailed only about trouble that lasts, or a site that is down."""

    SLOW: ClassVar[list[str]] = ["Slow advice: x"]
    DOWN: ClassVar[list[str]] = ["Down: x"]

    def mails(self, github: FakeGitHub) -> list[str]:
        """The calls that reach an assigned owner: assigning and commenting."""
        return [
            path
            for method, path in github.calls
            if method == "POST" and path.endswith(("/assignees", "/comments"))
        ]

    def test_trouble_that_clears_in_time_never_reaches_the_owner(self) -> None:
        github = FakeGitHub()
        sa.sync(github, sa.DEPLOY, ["Deploy: failed"], "r", NOW)
        self.assertEqual(sa.escalate(github, NOW + sa.TELL_AFTER - timedelta(seconds=1)), 0)
        sa.sync(github, sa.DEPLOY, [], "r", NOW + timedelta(hours=1))
        self.assertEqual(sa.escalate(github, NOW + timedelta(days=1)), 0)
        self.assertNotIn("assignees", github.issues[1])
        self.assertEqual(self.mails(github), [])

    def test_trouble_still_open_after_three_hours_is_told_once(self) -> None:
        github = FakeGitHub()
        for kind, job in ((sa.DEPLOY, ""), (sa.CHECK, "audit"), (sa.ESPN_MOCK, "")):
            sa.sync(github, kind, self.SLOW, "r", NOW, job=job)
        later = NOW + sa.TELL_AFTER
        self.assertEqual(sa.escalate(github, later), 3)
        self.assertEqual(sa.escalate(github, later + timedelta(minutes=15)), 0)
        self.assertEqual([i["assignees"] for i in github.issues.values()], [["owner"]] * 3)
        # Changes and the closing add no comment; the job's mark is still found.
        self.assertEqual(
            sa.sync(github, sa.CHECK, ["Other: y"], "r", later, job="audit"), "updated"
        )
        self.assertTrue(sa.told(github.issues[2]))
        self.assertEqual(sa.sync(github, sa.CHECK, [], "r", later, job="audit"), "closed")
        self.assertEqual(len(self.mails(github)), 3)

    def test_a_site_that_is_down_is_told_at_once(self) -> None:
        github = FakeGitHub()
        sa.sync(github, sa.SERVER, self.DOWN, "r", NOW)
        self.assertEqual(github.issues[1]["assignees"], ["owner"])
        self.assertEqual(sa.escalate(github, NOW + timedelta(days=1)), 0)

    def test_an_untold_issue_that_becomes_down_is_told_at_once(self) -> None:
        github = FakeGitHub()
        sa.sync(github, sa.SERVER, self.SLOW, "r", NOW)
        sa.sync(github, sa.SERVER, self.DOWN, "r", NOW)
        self.assertEqual(github.issues[1]["assignees"], ["owner"])
        self.assertTrue(sa.told(github.issues[1]))

    def test_a_told_issue_that_becomes_down_mentions_the_owner(self) -> None:
        github = FakeGitHub()
        sa.sync(github, sa.SERVER, self.SLOW, "r", NOW)
        sa.escalate(github, NOW + sa.TELL_AFTER)
        sa.sync(github, sa.SERVER, self.DOWN, "r", NOW + sa.TELL_AFTER)
        self.assertTrue(github.comments[1][-1].startswith("@owner "))
        sa.sync(github, sa.SERVER, [*self.DOWN, *self.SLOW], "r", NOW + sa.TELL_AFTER)
        self.assertEqual(len(github.comments[1]), 1)

    def test_a_sunday_joining_an_untold_issue_is_told_at_once_and_only_once(self) -> None:
        github = FakeGitHub()
        sa.sync(github, sa.SERVER, self.SLOW, "r", NOW)
        self.assertNotIn("assignees", github.issues[1])
        both = [*self.SLOW, sa.trouble(sa.LOST_SUNDAY, "lost", "do")]
        sa.sync(github, sa.SERVER, both, "r", NOW)
        self.assertEqual(github.issues[1]["assignees"], ["owner"])
        mails = len(self.mails(github))
        self.assertEqual(sa.sync(github, sa.SERVER, both, "r", NOW), "unchanged")
        self.assertEqual(len(self.mails(github)), mails)

    def test_an_untold_issue_that_changes_is_commented_on(self) -> None:
        github = FakeGitHub()
        sa.sync(github, sa.SERVER, self.SLOW, "r", NOW)
        sa.sync(github, sa.SERVER, ["Errors: x"], "r", NOW)
        self.assertIn("Errors", github.comments[1][0])
        self.assertNotIn("assignees", github.issues[1])

    def test_issues_not_written_by_the_script_are_left_alone(self) -> None:
        github = FakeGitHub()
        github.issues[1] = {
            "number": 1,
            "state": "open",
            "labels": ["server-alert"],
            "body": "by hand",
            "created_at": NOW.isoformat(),
        }
        self.assertEqual(sa.escalate(github, NOW + timedelta(days=1)), 0)

    def test_the_health_command_tells_of_lasting_alerts(self) -> None:
        github = FakeGitHub()
        sa.sync(github, sa.DEPLOY, ["Deploy: failed"], "r", NOW - timedelta(days=4000))
        github.issues[1]["created_at"] = "2020-01-01T00:00:00Z"
        real = sa.GitHub, sa.read_health
        sa.GitHub = lambda *_: github  # type: ignore[assignment, misc]
        sa.read_health = lambda *_, **__: HEALTHY  # type: ignore[assignment]
        try:
            env = {"GITHUB_REPOSITORY": "owner/repo", "GITHUB_TOKEN": "t"}
            self.assertEqual(sa.main(["health", "https://x"], env), 0)
        finally:
            sa.GitHub, sa.read_health = real  # type: ignore[misc]
        self.assertEqual(github.issues[1]["assignees"], ["owner"])


class SleeperMock(unittest.TestCase):
    PROBLEMS: ClassVar[list[str]] = ["Feed: our server read Sleeper's picks itself 20 times."]

    def test_a_second_failure_in_a_row_opens_its_own_issue(self) -> None:
        github = FakeGitHub()
        github.workflow = sa.SLEEPER_WORKFLOW
        github.runs = [("schedule", "ok")]
        self.assertIn(
            "first failure",
            sa.sleeper_mock(github, "failed", "r/1", self.PROBLEMS, NOW),
        )
        github.runs = [("schedule", "failed")]
        self.assertEqual(sa.sleeper_mock(github, "failed", "r/2", self.PROBLEMS, NOW), "opened")
        issue = github.issues[1]
        self.assertEqual(issue["labels"], ["sleeper-mock-alert"])
        self.assertEqual(issue["title"], "Sleeper mock alert: Feed")
        self.assertEqual(sa.sleeper_mock(github, "ok", "r/3", [], NOW), "closed")

    def test_the_espn_runs_do_not_count_for_sleeper(self) -> None:
        github = FakeGitHub()  # only the ESPN workflow has (failed) runs
        github.runs = [("schedule", "failed")]
        self.assertIn("first failure", sa.sleeper_mock(github, "failed", "r", self.PROBLEMS, NOW))
        self.assertEqual(github.issues, {})


class EspnMock(unittest.TestCase):
    PROBLEMS: ClassVar[list[str]] = ["Board: pick 14 is missing from the panel."]

    def test_a_first_failure_opens_nothing(self) -> None:
        github = FakeGitHub()
        github.runs = [("schedule", "ok")]
        done = sa.espn_mock(github, "failed", "run", self.PROBLEMS, NOW)
        self.assertIn("first failure", done)
        self.assertEqual(github.issues, {})

    def test_a_second_failure_in_a_row_opens_one_issue(self) -> None:
        github = FakeGitHub()
        github.runs = [("schedule", "failed"), ("schedule", "ok")]
        self.assertEqual(sa.espn_mock(github, "failed", "run/2", self.PROBLEMS, NOW), "opened")
        issue = github.issues[1]
        self.assertEqual(issue["labels"], ["espn-mock-alert"])
        self.assertEqual(issue["title"], "ESPN mock alert: Board")
        self.assertIn("Failed two runs in a row. Run: run/2", issue["body"])
        # The third night, the same trouble: quiet.
        self.assertEqual(sa.espn_mock(github, "failed", "run/3", self.PROBLEMS, NOW), "unchanged")

    def test_skipped_nights_and_pull_requests_do_not_break_the_chain(self) -> None:
        github = FakeGitHub()
        github.runs = [("schedule", None), ("pull_request", "ok"), ("schedule", None)]
        github.runs.append(("workflow_dispatch", "failed"))
        self.assertEqual(sa.espn_mock(github, "failed", "run", self.PROBLEMS, NOW), "opened")

    def test_nothing_drafted_lately_counts_as_a_first_failure(self) -> None:
        github = FakeGitHub()
        github.runs = [("schedule", None)] * 9 + [("schedule", "failed")]
        self.assertIsNone(sa.previous_live_result(github))
        self.assertIn("first failure", sa.espn_mock(github, "failed", "r", self.PROBLEMS, NOW))

    def test_an_open_issue_is_updated_on_any_failure(self) -> None:
        github = FakeGitHub()
        github.runs = [("schedule", "failed")]
        sa.espn_mock(github, "failed", "r", self.PROBLEMS, NOW)
        github.runs = [("schedule", "ok")]  # not possible in life; the open issue rules
        clock = ["Clock: the panel never said it was our turn."]
        self.assertEqual(sa.espn_mock(github, "failed", "r", clock, NOW), "updated")

    def test_a_pass_closes_it_and_a_skip_changes_nothing(self) -> None:
        github = FakeGitHub()
        github.runs = [("schedule", "failed")]
        sa.espn_mock(github, "failed", "r", self.PROBLEMS, NOW)
        self.assertIn("nothing changes", sa.espn_mock(github, "skipped", "r", [], NOW))
        self.assertEqual(github.issues[1]["state"], "open")
        self.assertEqual(sa.espn_mock(github, "ok", "r", [], NOW), "closed")
        self.assertEqual(github.issues[1]["state"], "closed")

    def test_problem_lines_are_read_and_capped(self) -> None:
        self.assertIn("without saying why", sa.read_problems(None)[0])
        self.assertIn("without saying why", sa.read_problems("/no/such/file")[0])
        path = Path(__file__).parent / "_problems.tmp"
        try:
            path.write_text("\n".join(f"Board: line {i} " + "x" * 400 for i in range(20)))
            lines = sa.read_problems(str(path))
        finally:
            path.unlink()
        self.assertEqual(len(lines), sa.MAX_PROBLEMS + 1)
        self.assertTrue(all(len(line) <= 300 for line in lines))
        self.assertEqual(lines[-1], "And 8 more (see the run).")


class Jobs(unittest.TestCase):
    """#1665: a failed scheduled check, one plain issue for each job."""

    def test_opens_assigned_stays_quiet_updates_nothing_and_closes(self) -> None:
        github = FakeGitHub()
        self.assertEqual(sa.job_alert(github, "captures-health", "ok", "run/1", NOW), "quiet")
        self.assertEqual(sa.job_alert(github, "captures-health", "failed", "run/2", NOW), "opened")
        issue = github.issues[1]
        self.assertNotIn("assignees", issue)
        self.assertEqual(issue["labels"], ["check-alert"])
        first, second = issue["body"].split("\n")[:2]
        self.assertTrue(first.startswith("Daily captures: "))
        self.assertTrue(second.startswith("What to do: "))
        self.assertEqual(
            sa.job_alert(github, "captures-health", "failed", "run/3", NOW), "unchanged"
        )
        self.assertEqual(sa.job_alert(github, "captures-health", "ok", "run/4", NOW), "closed")
        self.assertEqual(github.issues[1]["state"], "closed")

    def test_each_job_has_its_own_issue(self) -> None:
        github = FakeGitHub()
        sa.job_alert(github, "captures-health", "failed", "r", NOW)
        self.assertEqual(sa.job_alert(github, "audit", "failed", "r", NOW), "opened")
        self.assertEqual(sa.job_alert(github, "audit", "ok", "r", NOW), "closed")
        self.assertEqual(github.issues[1]["state"], "open")

    def test_an_owner_who_cannot_be_assigned_still_gets_the_issue(self) -> None:
        github = FakeGitHub()
        github.unassignable = True
        self.assertEqual(sa.sync(github, sa.SERVER, ["Down: x"], "r", NOW), "opened")
        self.assertNotIn("assignees", github.issues[1])

    def test_sleeper_leagues_waits_for_the_second_failure(self) -> None:
        github = FakeGitHub()
        github.workflow = "sleeper-leagues.yml"
        github.runs = [("schedule", "ok")]
        self.assertTrue(
            sa.job_alert(github, "sleeper-leagues", "failed", "r", NOW).startswith("first")
        )
        github.runs = [("schedule", "failed")]
        self.assertEqual(sa.job_alert(github, "sleeper-leagues", "failed", "r", NOW), "opened")

    def test_front_peek_waits_for_the_second_failure(self) -> None:
        github = FakeGitHub()
        github.workflow = "front-peek.yml"
        github.runs = [("schedule", "ok")]
        self.assertTrue(sa.job_alert(github, "front-peek", "failed", "r", NOW).startswith("first"))
        github.runs = [("schedule", "failed")]
        self.assertEqual(sa.job_alert(github, "front-peek", "failed", "r", NOW), "opened")
        self.assertEqual(sa.job_alert(github, "front-peek", "ok", "r", NOW), "closed")

    def _skipped_nights(self, month: int) -> FakeGitHub:
        github = FakeGitHub()
        github.runs = [("schedule", "skipped")] * 6
        github.days = {i: f"2027-{month:02d}-{20 - i:02d}T09:17:00Z" for i in range(6)}
        return github

    def test_seven_skipped_nights_in_august_open_one_issue_and_in_march_none(
        self,
    ) -> None:
        august, at = self._skipped_nights(8), datetime(2027, 8, 21, 9, tzinfo=UTC)
        self.assertEqual(sa.espn_mock(august, "skipped", "r", [], at), "opened")
        self.assertEqual(sa.espn_mock(august, "skipped", "r", [], at), "unchanged")
        march = self._skipped_nights(3)
        sa.espn_mock(march, "skipped", "r", [], datetime(2027, 3, 21, 9, tzinfo=UTC))
        self.assertEqual(march.issues, {})
        self.assertEqual(sa.espn_mock(august, "ok", "r", [], at), "quiet")
        self.assertEqual(august.issues[1]["state"], "closed")

    def test_six_nights_or_a_night_that_drafted_between_stay_quiet(self) -> None:
        github = self._skipped_nights(8)
        github.runs[3] = ("schedule", "ok")
        sa.espn_mock(github, "skipped", "r", [], datetime(2027, 8, 21, 9, tzinfo=UTC))
        self.assertEqual(github.issues, {})

    def test_a_test_alarm_opens_and_the_next_health_check_closes_it(self) -> None:
        github = FakeGitHub()
        self.assertEqual(sa.test_alarm(github, "r", NOW), "opened")
        self.assertEqual(sa.sync(github, sa.TEST, [], "The test is over.", NOW), "closed")


class OutsideSites(unittest.TestCase):
    """#1663: each site, quiet for less than its time, one line after it."""

    HOURS: ClassVar[dict[str, int]] = {
        "sleeper": 6,
        "sleeperNumbers": 6,
        "sleeperOwned": 48,
        "schedule": 48,
        "espnProjections": 48,
        "rain": 48,
        "googleSignIn": 0,
        "scores": 24,
        "depthCharts": 72,
    }
    TUESDAY = datetime(2027, 10, 5, 12, tzinfo=UTC)

    def _body(self, name: str, minutes: int, state: str = "failed") -> dict[str, Any]:
        since = datetime(2027, 10, 1, 0, 0, tzinfo=UTC)
        entry = {
            "state": state,
            "failingSince": since.isoformat(),
            "failedAt": (since + timedelta(minutes=minutes)).isoformat(),
        }
        return {**HEALTHY, "outside": {name: entry}}

    def test_quiet_for_less_than_its_time_then_one_line_then_gone(self) -> None:
        self.assertEqual(set(self.HOURS), set(sa._OUTSIDE))
        for name, hours in self.HOURS.items():
            if hours:
                short = self._body(name, hours * 60 - 1)
                self.assertEqual(sa.problems_in(short, self.TUESDAY), [], name)
            (line,) = sa.problems_in(self._body(name, hours * 60), self.TUESDAY)
            self.assertIn("\nWhat to do: ", line)
            again = self._body(name, hours * 60, "ok")
            self.assertEqual(sa.problems_in(again, self.TUESDAY), [], name)

    def test_sleeper_is_told_after_an_hour_around_games_in_season(self) -> None:
        body = self._body("sleeper", 60)
        sunday = datetime(2027, 10, 3, 17, tzinfo=UTC)
        self.assertEqual(len(sa.problems_in(body, sunday)), 1)
        self.assertEqual(sa.problems_in(body, self.TUESDAY), [])
        self.assertEqual(sa.problems_in(body, datetime(2027, 6, 6, 17, tzinfo=UTC)), [])

    def test_the_live_scores_and_depth_charts_are_looked_at_in_season_only(self) -> None:
        sunday = datetime(2027, 10, 3, 17, tzinfo=UTC)
        june = datetime(2027, 6, 6, 17, tzinfo=UTC)
        self.assertEqual(len(sa.problems_in(self._body("scores", 60), sunday)), 1)
        self.assertEqual(sa.problems_in(self._body("scores", 60), self.TUESDAY), [])
        for name in ("scores", "depthCharts"):
            body = self._body(name, 100 * 60)
            self.assertEqual(len(sa.problems_in(body, self.TUESDAY)), 1, name)
            self.assertEqual(sa.problems_in(body, june), [], name)
            unread = {**HEALTHY, "outside": {name: {"state": "not tried yet"}}}
            self.assertEqual(sa.problems_in(unread, sunday), [], name)

    def test_an_older_server_and_odd_answers_are_quiet(self) -> None:
        for outside in (None, [], {"sleeper": "failed"}, {"sleeper": {"state": "failed"}}):
            self.assertEqual(sa.problems_in({**HEALTHY, "outside": outside}), [])


class Reminders(unittest.TestCase):
    """#1666: dated reminders, opened once."""

    ONE: ClassVar[dict[str, str]] = {"id": "a", "day": "2027-08-30", "title": "T", "text": "Do it."}

    def test_due_today_late_too_late_and_not_yet(self) -> None:
        for days, opened in ((0, 1), (10, 1), (30, 1), (31, 0), (-1, 0)):
            github = FakeGitHub()
            sa.remind(github, [self.ONE], NOW + timedelta(days=days))
            self.assertEqual(len(github.issues), opened, days)

    def test_once_even_when_closed_or_renamed_and_one_nudge(self) -> None:
        github = FakeGitHub()
        sa.remind(github, [self.ONE], NOW)
        self.assertEqual(github.issues[1]["assignees"], ["owner"])
        self.assertEqual(github.issues[1]["labels"], ["reminder"])
        github.issues[1]["title"] = "mine now"
        for days in (1, 14, 15, 29):
            sa.remind(github, [self.ONE], NOW + timedelta(days=days))
        self.assertEqual(len(github.issues), 1)
        self.assertEqual(len(github.comments[1]), 1)
        github.issues[1]["state"] = "closed"
        sa.remind(github, [self.ONE], NOW + timedelta(days=2))
        self.assertEqual(len(github.issues), 1)

    def test_a_comment_by_anybody_does_not_stop_the_nudge(self) -> None:
        github = FakeGitHub()
        sa.remind(github, [self.ONE], NOW)
        github.comments[1] = [sa.AGAIN_MARKER]
        sa.remind(github, [self.ONE], NOW + timedelta(days=15))
        self.assertEqual(len(github.comments[1]), 2)

    def test_many_pull_request_runs_do_not_hide_last_nights(self) -> None:
        github = FakeGitHub()
        github.runs = [("pull_request", None)] * 30 + [("schedule", "failed")]
        self.assertEqual(sa.previous_live_result(github), "failed")

    def test_two_on_one_day(self) -> None:
        github = FakeGitHub()
        sa.remind(github, [self.ONE, {**self.ONE, "id": "b"}], NOW)
        self.assertEqual(len(github.issues), 2)

    def test_a_yearly_one_comes_back_each_year_once(self) -> None:
        github = FakeGitHub()
        yearly = {**self.ONE, "yearly": True}
        for days, issues in ((0, 1), (300, 1), (366, 2), (370, 2), (366 + 365, 3)):
            sa.remind(github, [yearly], NOW + timedelta(days=days))
            self.assertEqual(len(github.issues), issues, days)
        self.assertIn(sa.REMINDER_MARKER.format("a-2028"), github.issues[2]["body"])

    def test_a_yearly_one_due_in_december_is_still_late_in_january(self) -> None:
        yearly = {**self.ONE, "day": "2027-12-20", "yearly": True}
        self.assertEqual(
            sa.occurrence(yearly, date(2029, 1, 5)), ("a-2028", date(2028, 12, 20))
        )
        self.assertEqual(sa.occurrence(yearly, date(2027, 1, 5)), ("a", date(2027, 12, 20)))

    def test_one_not_marked_yearly_never_comes_back(self) -> None:
        github = FakeGitHub()
        sa.remind(github, [self.ONE], NOW + timedelta(days=366))
        self.assertEqual(len(github.issues), 0)

    def test_the_file_is_complete_and_says_two_plain_sentences(self) -> None:
        listed = json.loads(sa.REMINDERS.read_text(encoding="utf-8"))
        self.assertEqual(len({r["id"] for r in listed}), len(listed))
        for reminder in listed:
            date.fromisoformat(reminder["day"])
            self.assertEqual(set(reminder) - {"yearly"}, {"id", "day", "title", "text"})


class Restarts(unittest.TestCase):
    def test_three_starts_and_full_memory_alarm_and_two_do_not(self) -> None:
        self.assertEqual(sa.problems_in({**HEALTHY, "startsToday": 2}), [])
        (restarting,) = sa.problems_in({**HEALTHY, "startsToday": 3})
        self.assertTrue(restarting.startswith("Restarting: "))
        (memory,) = sa.problems_in({**HEALTHY, "memory": "high"})
        self.assertTrue(memory.startswith("Memory nearly full: "))

    def test_every_alarm_says_what_people_notice_and_what_to_do(self) -> None:
        for problem in [*sa.ALERTS.values(), *sa.JOBS.values(), sa.ESPN_UNTESTED]:
            first, second = problem.split("\n")
            self.assertIn(": ", first)
            self.assertTrue(second.startswith("What to do: "))


class Commands(unittest.TestCase):
    ENV: ClassVar[dict[str, str]] = {
        "GITHUB_REPOSITORY": "owner/repo",
        "GITHUB_TOKEN": "t",
    }

    def run_main(
        self,
        argv: list[str],
        health: dict[str, Any] | None = None,
        github: FakeGitHub | None = None,
    ) -> FakeGitHub:
        github = FakeGitHub() if github is None else github
        old_github, old_read = sa.GitHub, sa.read_health
        sa.GitHub = lambda repo, token: github  # type: ignore[assignment,misc]
        sa.read_health = lambda url, **_: health  # type: ignore[assignment]
        try:
            self.assertEqual(sa.main(argv, self.ENV), 0)
        finally:
            sa.GitHub, sa.read_health = old_github, old_read  # type: ignore[misc]
        return github

    def test_health_passes_the_status_token(self) -> None:
        sent: list[str] = []
        old_github, old_read = sa.GitHub, sa.read_health
        sa.GitHub = lambda repo, token: FakeGitHub()  # type: ignore[assignment,misc]
        sa.read_health = lambda url, token="", **_: sent.append(token) or HEALTHY  # type: ignore[assignment,func-returns-value]
        try:
            sa.main(["health", "https://x.example"], {**self.ENV, "OTC_STATUS_TOKEN": " s "})
        finally:
            sa.GitHub, sa.read_health = old_github, old_read  # type: ignore[misc]
        self.assertEqual(sent, ["s"])

    def test_health_opens_a_server_alert(self) -> None:
        github = self.run_main(["health", "https://x.example"], None)
        self.assertEqual(github.issues[1]["title"], "Server alert: Down")

    def test_deploy_failed_then_ok(self) -> None:
        github = self.run_main(["deploy", "failed", "https://run/1"])
        self.assertEqual(github.issues[1]["labels"], ["deploy-alert"])
        self.assertIn("https://run/1", github.issues[1]["body"])
        github = self.run_main(["deploy", "ok", "https://run/2"])
        self.assertEqual(github.issues, {})  # a fresh fake: nothing to close

    def test_sleeper_mock_command(self) -> None:
        github = self.run_main(["sleeper-mock", "skipped", "https://run/1"])
        self.assertEqual(github.calls, [])
        github = self.run_main(["sleeper-mock", "ok", "https://run/1"])
        self.assertEqual(github.issues, {})

    def test_espn_mock_command(self) -> None:
        # In March: from July to mid September a skipped night reads the runs before it.
        class March(datetime):
            @classmethod
            def now(cls, tz: tzinfo | None = None) -> "March":
                return cls(2027, 3, 21, 9, tzinfo=tz)

        real, sa.datetime = sa.datetime, March  # type: ignore[attr-defined,misc]
        try:
            github = self.run_main(["espn-mock", "skipped", "https://run/1"])
        finally:
            sa.datetime = real  # type: ignore[attr-defined,misc]
        self.assertEqual(github.calls, [])
        github = self.run_main(["espn-mock", "ok", "https://run/1"])
        self.assertEqual(github.issues, {})

    def test_a_failed_mock_command_reports_its_problems_to_its_own_issue(self) -> None:
        for command, workflow, label in (
            ("espn-mock", sa.ESPN_WORKFLOW, "espn-mock-alert"),
            ("sleeper-mock", sa.SLEEPER_WORKFLOW, "sleeper-mock-alert"),
        ):
            with self.subTest(command), tempfile.TemporaryDirectory() as folder:
                problems = Path(folder) / "problems.txt"
                problems.write_text("Board: pick 14 is missing.\n", encoding="utf-8")
                github = FakeGitHub()
                github.workflow = workflow
                github.runs = [("schedule", "failed")]  # last night failed too
                self.run_main([command, "failed", "r/2", str(problems)], github=github)
                self.assertEqual(github.issues[1]["labels"], [label])
                self.assertIn("Board: pick 14 is missing.", github.issues[1]["body"])

    def test_nonsense_arguments(self) -> None:
        stderr, sys.stderr = sys.stderr, io.StringIO()
        try:
            self.assertEqual(sa.main(["deploy", "maybe", "x"], self.ENV), 2)
            self.assertEqual(sa.main([], self.ENV), 2)
            self.assertEqual(sa.main(["espn-mock", "maybe", "x"], self.ENV), 2)
        finally:
            sys.stderr = stderr


if __name__ == "__main__":
    unittest.main()
