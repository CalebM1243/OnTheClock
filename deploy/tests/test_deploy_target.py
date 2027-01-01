"""Tests for deploy/deploy_target.py: which commit the automatic deploy deploys while main
keeps moving. Nothing here reaches GitHub; git is not run.

    python3 deploy/tests/test_deploy_target.py
"""

from __future__ import annotations

import io
import os
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import deploy_target as dt
import server_alert as sa

READY = dt.State("ready")
PENDING = dt.State("pending", "still running: lint")
BAD = dt.State("bad", "lint: failure")
CANCELLED = dt.State("cancelled", "scan: cancelled")
NO_CI = dt.State("no-ci")

# main, newest first: e (docs only), d, c, b, a.
MAIN = ["e" * 40, "d" * 40, "c" * 40, "b" * 40, "a" * 40]
E, D, C, B, A = MAIN


def states(**by_letter: dt.State) -> Any:
    table = {letter * 40: state for letter, state in by_letter.items()}
    return lambda commit: table.get(commit, READY)


BACKEND_PATH = ".github/workflows/backend.yml"


def backend(status: str = "completed", conclusion: str | None = "success") -> dict[str, Any]:
    return push_run(BACKEND_PATH, status, conclusion, suite=1)


def push_run(
    path: str,
    status: str = "completed",
    conclusion: str | None = "success",
    suite: int = 2,
) -> dict[str, Any]:
    return {
        "path": path,
        "name": path.rsplit("/", 1)[-1],
        "status": status,
        "conclusion": conclusion,
        "check_suite_id": suite,
    }


def check(
    name: str,
    status: str = "completed",
    conclusion: str | None = "success",
    suite: int | None = 1,
    app: str = "github-actions",
) -> dict:
    """A check run; by default one of the backend push run's (suite 1) made by Actions."""
    out: dict[str, Any] = {"name": name, "status": status, "conclusion": conclusion}
    out["app"] = {"slug": app}
    if suite is not None:
        out["check_suite"] = {"id": suite}
    return out


class Classify(unittest.TestCase):
    def test_no_backend_run_is_no_ci(self) -> None:
        self.assertEqual(dt.classify([], [check("lint")]).status, "no-ci")

    def test_backend_running_is_pending(self) -> None:
        self.assertEqual(dt.classify([backend("in_progress", None)], []).status, "pending")

    def test_backend_failed_is_bad(self) -> None:
        state = dt.classify([backend(conclusion="failure")], [])
        self.assertEqual(state.status, "bad")
        self.assertIn("failure", state.detail)

    def test_newest_backend_run_counts(self) -> None:
        # A re-run that passed after a failure: the newest is first.
        runs = [backend(), backend(conclusion="failure")]
        self.assertEqual(dt.classify(runs, [check("lint")]).status, "ready")

    def test_all_checks_passed_is_ready(self) -> None:
        checks = [
            check("lint"),
            check("store", conclusion="skipped"),
            check("x", "completed", "neutral"),
        ]
        self.assertEqual(dt.classify([backend()], checks).status, "ready")

    def test_a_failed_check_is_bad_and_named(self) -> None:
        state = dt.classify([backend()], [check("lint"), check("replay", conclusion="failure")])
        self.assertEqual(state.status, "bad")
        self.assertIn("replay: failure", state.detail)

    def test_a_running_check_is_pending(self) -> None:
        state = dt.classify([backend()], [check("chaos", "in_progress", None)])
        self.assertEqual(state.status, "pending")
        self.assertIn("chaos", state.detail)

    def test_deploy_and_monitor_checks_are_not_waited_for(self) -> None:
        checks = [
            check("lint"),
            check("deploy: Railway", "in_progress", None),
            check("monitor: start the next check after the wait timer", "waiting", None),
            check("monitor: the live server is well", conclusion="failure"),
        ]
        self.assertEqual(dt.classify([backend()], checks).status, "ready")


class ClassifyPushOnly(unittest.TestCase):
    """#981: a scheduled check that attached itself to the commit must not block it."""

    def test_a_failed_scheduled_check_does_not_block(self) -> None:
        # 12-23: sleeper-leagues ran on schedule on a commit whose own checks all passed.
        checks = [
            check("lint"),
            check("check the League pages", conclusion="failure", suite=99),
        ]
        self.assertEqual(dt.classify([backend()], checks).status, "ready")

    def test_a_running_scheduled_check_does_not_hold_it_up(self) -> None:
        checks = [check("lint"), check("mock draft", "in_progress", None, suite=99)]
        self.assertEqual(dt.classify([backend()], checks).status, "ready")

    def test_a_failed_push_check_is_bad_and_named(self) -> None:
        checks = [
            check("lint"),
            check("replay", conclusion="failure"),
            check("x", suite=99),
        ]
        state = dt.classify([backend()], checks)
        self.assertEqual(state.status, "bad")
        self.assertIn("replay: failure", state.detail)
        self.assertNotIn("x:", state.detail)

    def test_a_running_push_check_is_pending(self) -> None:
        state = dt.classify([backend()], [check("chaos", "queued", None)])
        self.assertEqual(state.status, "pending")

    def test_another_push_run_with_no_checks_yet_is_pending(self) -> None:
        clients = push_run(".github/workflows/clients.yml", "queued", None, suite=3)
        state = dt.classify([backend(), clients], [check("lint")])
        self.assertEqual(state.status, "pending")
        self.assertIn("clients", state.detail)

    def test_another_push_runs_checks_count(self) -> None:
        clients = push_run(".github/workflows/clients.yml", suite=3)
        checks = [check("lint"), check("tests", conclusion="failure", suite=3)]
        self.assertEqual(dt.classify([backend(), clients], checks).status, "bad")
        self.assertEqual(dt.classify([backend(), clients], [check("lint")]).status, "ready")

    def test_a_workflow_on_both_events_counts_by_its_push_run(self) -> None:
        # The dependency audit runs on push and on a weekly schedule: the scheduled run's
        # failure (suite 99) is ignored, the push run's (suite 3) counts.
        audit = push_run(".github/workflows/audit.yml", suite=3)
        scheduled_failure = check("audit", conclusion="failure", suite=99)
        self.assertEqual(dt.classify([backend(), audit], [scheduled_failure]).status, "ready")
        push_failure = check("audit", conclusion="failure", suite=3)
        self.assertEqual(dt.classify([backend(), audit], [push_failure]).status, "bad")

    def test_a_failed_run_that_was_rerun_and_passed_is_ready(self) -> None:
        # A re-run keeps the run and its suite; the run and its checks show the new result.
        rerun = push_run(BACKEND_PATH, conclusion="success", suite=1)
        self.assertEqual(dt.classify([rerun], [check("lint"), check("tests")]).status, "ready")

    def test_a_push_run_that_failed_without_any_check_is_bad(self) -> None:
        clients = push_run(".github/workflows/clients.yml", conclusion="startup_failure", suite=3)
        state = dt.classify([backend(), clients], [check("lint")])
        self.assertEqual(state.status, "bad")
        self.assertIn("clients.yml (workflow): startup_failure", state.detail)

    def test_a_failed_run_whose_check_is_not_in_the_list_is_bad(self) -> None:
        # Only the first page of check runs is read; the failed one may be past it.
        audit = push_run(".github/workflows/audit.yml", conclusion="failure", suite=3)
        state = dt.classify([backend(), audit], [check("lint"), check("tests")])
        self.assertEqual(state.status, "bad")
        self.assertIn("audit.yml", state.detail)

    def test_a_skipped_or_neutral_push_run_is_fine(self) -> None:
        runs = [backend(), push_run(".github/workflows/clients.yml", conclusion="skipped")]
        self.assertEqual(dt.classify(runs, [check("lint")]).status, "ready")

    def test_a_failed_check_from_another_app_still_blocks(self) -> None:
        checks = [
            check("lint"),
            check("ci/other", conclusion="failure", suite=None, app="other"),
        ]
        state = dt.classify([backend()], checks)
        self.assertEqual(state.status, "bad")
        self.assertIn("ci/other", state.detail)

    def test_a_running_check_from_another_app_is_pending(self) -> None:
        checks = [check("ext", "in_progress", None, suite=77, app="other")]
        self.assertEqual(dt.classify([backend()], checks).status, "pending")

    def test_deploy_and_server_health_push_runs_are_not_waited_for(self) -> None:
        runs = [
            backend(),
            push_run(".github/workflows/deploy.yml", "in_progress", None, suite=5),
            push_run(".github/workflows/server-health.yml", "queued", None, suite=6),
        ]
        checks = [check("deploy: Railway", "in_progress", None, suite=5)]
        self.assertEqual(dt.classify(runs, checks).status, "ready")

    def test_a_passed_check_left_in_progress_is_finished(self) -> None:
        # 12-24: GitHub kept a passed check at in_progress; the deploy waited, then failed.
        stuck = [check("lint"), check("scan", "in_progress", "success")]
        self.assertEqual(dt.classify([backend()], stuck).status, "ready")
        stuck_run = push_run(".github/workflows/clients.yml", "in_progress", "success", suite=3)
        self.assertEqual(dt.classify([backend(), stuck_run], [check("lint")]).status, "ready")
        self.assertEqual(
            dt.classify([backend("in_progress", "success")], [check("lint")]).status, "ready"
        )

    def test_a_failed_check_left_in_progress_is_bad(self) -> None:
        stuck = [check("lint"), check("scan", "in_progress", "failure")]
        self.assertEqual(dt.classify([backend()], stuck).status, "bad")
        self.assertEqual(dt.classify([backend("in_progress", "failure")], []).status, "bad")

    def test_the_audit_and_the_store_zip_are_not_waited_for_but_can_block(self) -> None:
        for path in dt.NOT_NEEDED_IN_TIME:
            with self.subTest(path):
                queued = push_run(path, "queued", None, suite=3)
                checks = [check("lint"), check("late", "queued", None, suite=3)]
                self.assertEqual(dt.classify([backend(), queued], checks).status, "ready")
                checks = [
                    check("lint"),
                    check("late", "queued", None, suite=3),
                    check("early", conclusion="failure", suite=3),
                ]
                self.assertEqual(dt.classify([backend(), queued], checks).status, "bad")
                failed = push_run(path, conclusion="failure", suite=3)
                self.assertEqual(dt.classify([backend(), failed], []).status, "bad")

    def test_a_cancelled_push_run_is_cancelled_never_ready(self) -> None:
        for path in (".github/workflows/secret-scan.yml", *dt.NOT_NEEDED_IN_TIME):
            with self.subTest(path):
                dropped = push_run(path, conclusion="cancelled", suite=3)
                state = dt.classify([backend(), dropped], [check("lint")])
                self.assertEqual(state.status, "cancelled")
                self.assertIn("cancelled", state.detail)
        cancelled = [check("lint", conclusion="cancelled")]
        self.assertEqual(dt.classify([backend()], cancelled).status, "cancelled")
        stopped = backend(conclusion="cancelled")
        self.assertEqual(dt.classify([stopped], []).status, "cancelled")

    def test_a_failure_beside_a_cancellation_is_bad(self) -> None:
        checks = [check("lint", conclusion="failure"), check("types", conclusion="cancelled")]
        self.assertEqual(dt.classify([backend()], checks).status, "bad")
        dropped = push_run(".github/workflows/audit.yml", conclusion="cancelled", suite=3)
        state = dt.classify([backend(conclusion="failure"), dropped], [])
        self.assertEqual(state.status, "bad")
        stopped = backend(conclusion="cancelled")
        scan = push_run(".github/workflows/secret-scan.yml", conclusion="failure")
        self.assertEqual(dt.classify([stopped, scan], []).status, "bad")

    def test_a_cancellation_beside_a_running_check_is_pending(self) -> None:
        checks = [check("lint", conclusion="cancelled"), check("types", "queued", None)]
        self.assertEqual(dt.classify([backend()], checks).status, "pending")

    def test_the_workflows_named_exist(self) -> None:
        root = Path(__file__).resolve().parents[2]
        for path in (dt.BACKEND_PATH, *dt.NOT_WAITED_FOR_WORKFLOWS, *dt.NOT_NEEDED_IN_TIME):
            self.assertTrue((root / path).is_file(), path)

    def test_no_backend_push_run_is_no_ci(self) -> None:
        clients = push_run(".github/workflows/clients.yml")
        self.assertEqual(dt.classify([clients], [check("lint")]).status, "no-ci")

    def test_path_with_a_ref_suffix_still_matches(self) -> None:
        run = backend()
        run["path"] = BACKEND_PATH + "@refs/heads/main"
        self.assertEqual(dt.classify([run], [check("lint")]).status, "ready")


class Workflows(unittest.TestCase):
    def test_no_push_to_main_shares_a_queue_with_another(self) -> None:
        # GitHub cancels the run waiting in a group when a newer one joins it, whatever
        # cancel-in-progress says: a push run must be in a group of its own commit.
        root = Path(__file__).resolve().parents[2]
        checked = []
        for path in sorted((root / ".github" / "workflows").glob("*.yml")):
            text = path.read_text(encoding="utf-8")
            if "\n  push:\n" not in text or "\nconcurrency:\n" not in text:
                continue
            group = text.split("\nconcurrency:\n", 1)[1].split("group:", 1)[1].split("\n")[0]
            self.assertIn("github.sha", group, path.name)
            checked.append(path.name)
        self.assertIn("secret-scan.yml", checked)

    def test_a_waiting_deploy_alert_holds_up_no_deploy(self) -> None:
        # 12-28 (#2403): a workflow-wide group is held until the last job ends.
        root = Path(__file__).resolve().parents[2]
        text = (root / ".github" / "workflows" / "deploy.yml").read_text(encoding="utf-8")
        head, jobs = text.split("\njobs:\n", 1)
        self.assertNotIn("\nconcurrency:", head)
        deploy, alert = jobs.split("\n  alert:\n", 1)
        self.assertIn("\n    concurrency:\n      group: deploy-production\n", deploy)
        self.assertIn("\n    concurrency:\n      group: deploy-alert\n", alert)


class Decide(unittest.TestCase):
    def test_the_runs_own_commit_when_it_is_newest_ready(self) -> None:
        # The 12-16 starvation: main moved on to d and e while c's checks ran. c is
        # ready and nothing newer is: deploy c (before: "its own run deploys it").
        self.assertEqual(dt.decide(MAIN, C, states(e=NO_CI, d=PENDING)), ("deploy", C))

    def test_a_newer_ready_commit_wins(self) -> None:
        self.assertEqual(dt.decide(MAIN, B, states(e=NO_CI)), ("deploy", D))

    def test_the_quiet_hour_run_deploys_only_the_newest_of_several_waiting(self) -> None:
        # Pushes b, c and d each waited for a quiet hour (exit 3). The scheduled run
        # starts from main's head (e, docs only), so it deploys d alone, never b or c.
        self.assertEqual(dt.decide(MAIN, MAIN[0], states(e=NO_CI)), ("deploy", D))

    def test_never_older_than_the_anchor(self) -> None:
        # c still running, b and a ready: wait for c, don't go back to b.
        verdict, what = dt.decide(MAIN, C, states(e=NO_CI, d=PENDING, c=PENDING))
        self.assertEqual(verdict, "wait")
        self.assertIn(C[:12], what)

    def test_bad_anchor_fails_even_with_newer_commits(self) -> None:
        # A check failed on main: red, and the deploy-alert issue says so.
        verdict, what = dt.decide(MAIN, C, states(e=NO_CI, d=PENDING, c=BAD))
        self.assertEqual(verdict, "fail")
        self.assertIn("lint: failure", what)

    def test_bad_anchor_but_a_newer_commit_ready_deploys_it(self) -> None:
        self.assertEqual(dt.decide(MAIN, C, states(e=NO_CI, c=BAD)), ("deploy", D))

    def test_cancelled_anchor_waits_for_a_newer_commit_still_running(self) -> None:
        # 12-27: merges dropped c's waiting runs; d is still being checked.
        verdict, what = dt.decide(MAIN, C, states(e=NO_CI, d=PENDING, c=CANCELLED))
        self.assertEqual(verdict, "wait")
        self.assertIn("cancelled", what)

    def test_cancelled_anchor_deploys_a_newer_ready_commit(self) -> None:
        self.assertEqual(dt.decide(MAIN, C, states(e=NO_CI, c=CANCELLED)), ("deploy", D))

    def test_cancelled_anchor_with_nothing_newer_running_fails(self) -> None:
        for newer in (BAD, CANCELLED, NO_CI):
            with self.subTest(newer.status):
                table = states(e=NO_CI, d=newer, c=CANCELLED)
                self.assertEqual(dt.decide(MAIN, C, table)[0], "fail")
        self.assertEqual(dt.decide(MAIN, D, states(e=NO_CI, d=CANCELLED))[0], "fail")

    def test_a_newer_cancelled_commit_is_passed_over(self) -> None:
        self.assertEqual(dt.decide(MAIN, B, states(e=NO_CI, d=CANCELLED)), ("deploy", C))

    def test_by_hand_on_a_docs_only_head_anchors_on_the_newest_with_checks(
        self,
    ) -> None:
        self.assertEqual(dt.decide(MAIN, E, states(e=NO_CI, d=PENDING))[0], "wait")
        self.assertEqual(dt.decide(MAIN, E, states(e=NO_CI)), ("deploy", D))

    def test_nothing_with_checks_fails(self) -> None:
        verdict, _ = dt.decide(MAIN, B, lambda _: NO_CI)
        self.assertEqual(verdict, "fail")

    def test_a_commit_not_on_main_is_its_own_anchor(self) -> None:
        other = "f" * 40
        self.assertEqual(dt.decide(MAIN, other, states(e=NO_CI)), ("deploy", other))


class Pick(unittest.TestCase):
    def test_waits_then_deploys_when_checks_finish(self) -> None:
        looks: list[dt.State] = [PENDING, PENDING, READY]
        slept: list[float] = []

        def state_of(commit: str) -> dt.State:
            return looks[0] if commit == C else (NO_CI if commit in (E, D) else READY)

        def sleep(seconds: float) -> None:
            slept.append(seconds)
            looks.pop(0)

        out = io.StringIO()
        with redirect_stdout(out):
            result = dt.pick(C, lambda: MAIN, state_of, sleep=sleep, clock=lambda: 0.0)
        self.assertEqual(result, ("deploy", C))
        self.assertEqual(slept, [dt.POLL, dt.POLL])

    def test_gives_up_after_the_wait(self) -> None:
        now = [0.0]

        def sleep(seconds: float) -> None:
            now[0] += seconds

        with redirect_stdout(io.StringIO()):
            verdict, what = dt.pick(
                C,
                lambda: MAIN,
                states(e=NO_CI, d=PENDING, c=PENDING),
                wait=100,
                poll=30,
                sleep=sleep,
                clock=lambda: now[0],
            )
        self.assertEqual(verdict, "fail")
        self.assertIn("still running", what)
        self.assertLessEqual(now[0], 130)

    def test_main_is_read_again_each_look(self) -> None:
        # A new commit lands while waiting, and it is ready first.
        heads = [MAIN[1:], MAIN]
        looks = {"n": 0}

        def commits() -> list[str]:
            return heads[min(looks["n"], 1)]

        def sleep(_: float) -> None:
            looks["n"] += 1

        with redirect_stdout(io.StringIO()):
            result = dt.pick(
                C,
                commits,
                states(d=PENDING, c=PENDING, e=READY),
                sleep=sleep,
                clock=lambda: 0.0,
            )
        self.assertEqual(result, ("deploy", E))


class FakeGitHub(sa.GitHub):
    def __init__(self, answers: dict[str, Any]) -> None:
        super().__init__("owner/repo", "token")
        self.answers = answers
        self.calls: list[str] = []

    def call(self, method: str, path: str, body: dict[str, Any] | None = None) -> Any:
        self.calls.append(path)
        for key, answer in self.answers.items():
            if key in path:
                return answer
        raise AssertionError(f"unexpected {method} {path}")


class FromGitHub(unittest.TestCase):
    def test_settled_states_are_remembered_pending_ones_asked_again(self) -> None:
        github = FakeGitHub(
            {
                f"head_sha={A}": {"workflow_runs": [backend()]},
                f"commits/{A}/check-runs": {"check_runs": [check("lint")]},
                f"head_sha={B}": {"workflow_runs": [backend("in_progress", None)]},
                f"commits/{B}/check-runs": {"check_runs": []},
                f"head_sha={C}": {"workflow_runs": [push_run(".github/workflows/clients.yml")]},
            }
        )
        state_of = dt.state_from_github(github)
        for _ in range(3):
            self.assertEqual(state_of(A).status, "ready")
            self.assertEqual(state_of(B).status, "pending")
            self.assertEqual(state_of(C).status, "no-ci")
        self.assertEqual(sum(A in c for c in github.calls), 2)  # once
        self.assertEqual(sum(B in c for c in github.calls), 6)  # every look
        self.assertEqual(sum(C in c for c in github.calls), 1)  # no backend run: no checks asked
        self.assertTrue(all("event=push" in c for c in github.calls if "head_sha" in c))


class MainCommitsFromGit(unittest.TestCase):
    """main_commits against a real repository: only main's own line of merges, not the
    commits of the branches merged into it (a PR branch's commits never ran main's
    checks, so they must never be deployed)."""

    def git(self, cwd: Path, *args: str) -> str:
        env = {
            **os.environ,
            "GIT_AUTHOR_NAME": "t",
            "GIT_AUTHOR_EMAIL": "t@example.invalid",
            "GIT_COMMITTER_NAME": "t",
            "GIT_COMMITTER_EMAIL": "t@example.invalid",
        }
        return subprocess.run(
            ["git", *args],
            cwd=cwd,
            env=env,
            check=True,
            capture_output=True,
            text=True,
            timeout=30,
        ).stdout.strip()

    def test_follows_main_and_skips_branch_commits(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            origin, work, clone = root / "origin.git", root / "work", root / "clone"
            self.git(root, "init", "-q", "--bare", "-b", "main", str(origin))
            self.git(root, "clone", "-q", str(origin), str(work))
            self.git(work, "checkout", "-q", "-b", "main")
            self.git(work, "commit", "-q", "--allow-empty", "-m", "first")
            first = self.git(work, "rev-parse", "HEAD")
            self.git(work, "checkout", "-q", "-b", "feature")
            self.git(work, "commit", "-q", "--allow-empty", "-m", "branch one")
            self.git(work, "commit", "-q", "--allow-empty", "-m", "branch two")
            branch = self.git(work, "rev-list", f"{first}..feature").split()
            self.git(work, "checkout", "-q", "main")
            self.git(work, "commit", "-q", "--allow-empty", "-m", "on main meanwhile")
            meanwhile = self.git(work, "rev-parse", "HEAD")
            self.git(work, "merge", "-q", "--no-ff", "--no-edit", "feature")
            merge = self.git(work, "rev-parse", "HEAD")
            self.git(work, "push", "-q", "origin", "main")
            self.git(root, "clone", "-q", str(origin), str(clone))

            here = os.getcwd()
            os.chdir(clone)
            try:
                commits = dt.main_commits()
                limited = dt.main_commits(limit=2)
            finally:
                os.chdir(here)
        self.assertEqual(commits, [merge, meanwhile, first])
        self.assertFalse(set(branch) & set(commits))
        self.assertEqual(limited, [merge, meanwhile])


class Main(unittest.TestCase):
    def test_writes_the_target_and_a_summary(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            output, summary = Path(folder, "out"), Path(folder, "summary")
            env = {
                "GITHUB_REPOSITORY": "o/r",
                "GITHUB_TOKEN": "t",
                "GITHUB_OUTPUT": str(output),
                "GITHUB_STEP_SUMMARY": str(summary),
            }
            original = dt.pick
            dt.pick = lambda *a, **k: ("deploy", D)  # type: ignore[assignment]
            try:
                with redirect_stdout(io.StringIO()):
                    self.assertEqual(dt.main([C], env=env), 0)
            finally:
                dt.pick = original  # type: ignore[assignment]
            self.assertEqual(output.read_text(), f"target={D}\n")
            self.assertIn("newest commit on main whose checks passed", summary.read_text())
            self.assertIn(C[:12], summary.read_text())

    def test_failure_is_an_error_and_no_target(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            output = Path(folder, "out")
            env = {
                "GITHUB_REPOSITORY": "o/r",
                "GITHUB_TOKEN": "t",
                "GITHUB_OUTPUT": str(output),
            }
            original = dt.pick
            dt.pick = lambda *a, **k: ("fail", "a check did not pass")  # type: ignore[assignment]
            try:
                out = io.StringIO()
                with redirect_stdout(out):
                    self.assertEqual(dt.main([C], env=env), 1)
            finally:
                dt.pick = original  # type: ignore[assignment]
            self.assertIn("::error::", out.getvalue())
            self.assertFalse(output.exists())

    def test_bad_arguments(self) -> None:
        err = io.StringIO()
        old, sys.stderr = sys.stderr, err
        try:
            self.assertEqual(dt.main([], env={}), 2)
            self.assertEqual(dt.main(["abc;rm"], env={}), 2)
        finally:
            sys.stderr = old


if __name__ == "__main__":
    unittest.main()
