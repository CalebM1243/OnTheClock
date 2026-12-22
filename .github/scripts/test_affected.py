"""Tests for affected.py: python3 .github/scripts/test_affected.py"""

from __future__ import annotations

import os
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import affected

REPO = Path(__file__).resolve().parents[2]
SCRIPT = Path(__file__).with_name("affected.py")


def jobs_for(*files: str) -> set[str]:
    return {job for job in affected.RULES if affected.affected(job, list(files))}


class Rules(unittest.TestCase):
    def test_what_each_change_runs(self) -> None:
        every = set(affected.RULES)
        cases = {
            "backend/src/ontheclock/main.py": every - {"clients"},
            "backend/uv.lock": every - {"clients"},
            "backend/tests/unit/test_x.py": {"backend-tests", "replay", "chaos"},
            "backend/src/ontheclock/showcase/scoreboard.json": every,
            "backend/tests/fixtures/espn/league/x.json": every - {"sanity", "docker"},
            "clients/src/core/view.ts": {"clients", "chaos", "docker"},
            "clients/src/extension/manifest.json": {
                "clients",
                "chaos",
                "docker",
                "backend-tests",
            },
            "deploy/ci-deploy.sh": {"clients", "backend-tests"},
            "deploy/smoke-test.sh": {"clients", "backend-tests", "docker"},
            ".railway/railway.ts": {"clients"},
            ".dockerignore": {"clients", "backend-tests", "docker"},
            # Unknown, and every workflow: run everything.
            "newthing/file": every,
            ".github/workflows/backend.yml": every,
            ".github/scripts/affected.py": every,
        }
        for name, jobs in cases.items():
            with self.subTest(name):
                self.assertEqual(jobs_for(name), jobs)

    def test_any_one_file_is_enough_and_no_files_runs(self) -> None:
        self.assertEqual(jobs_for("clients/a.ts", "backend/a.py"), set(affected.RULES))
        self.assertEqual(jobs_for(), set(affected.RULES))

    def test_what_the_tests_read_across_folders_runs_them(self) -> None:
        """A new "../backend/x" in a client test (or "clients" path in a backend one)
        must not be skippable when x changes."""
        found = 0
        for job, folder, other, skip in (
            ("clients", "clients/tests", "backend", ("chaos", "espn-live")),
            ("backend-tests", "backend/tests", "clients", ("chaos",)),
        ):
            for path in (REPO / folder).rglob("*"):
                if path.suffix not in {".ts", ".tsx", ".mjs", ".py"} or set(skip) & set(
                    path.parts
                ):
                    continue
                text = path.read_text(encoding="utf-8")
                # "../backend/a/b" and "backend", "a", "b" and "backend" / "a" / "b"
                joined = re.sub(r"""["']\s*[,/]\s*["']""", "/", text)
                for name in re.findall(
                    rf"""["'](?:\.\./)*({other}/[\w./-]+)["']""", joined
                ):
                    found += 1
                    with self.subTest(f"{path.relative_to(REPO)} reads {name}"):
                        target = name + "/x" if (REPO / name).is_dir() else name
                        self.assertIn(job, jobs_for(target))
        self.assertGreaterEqual(found, 4)

    def test_every_job_that_asks_is_known_and_gates_each_later_step(self) -> None:
        asked = set()
        for workflow in (REPO / ".github" / "workflows").glob("*.yml"):
            text = workflow.read_text(encoding="utf-8")
            for job in re.split(r"(?m)^  (?=[\w-]+:$)", text):
                found = re.search(r"affected\.py ([\w-]+)$", job, re.MULTILINE)
                if not found or "id: affected" not in job:
                    continue
                asked.add(found[1])
                self.assertIn("fetch-depth: 2", job)
                for step in re.split(r"(?m)^      - ", job.split("id: affected", 1)[1])[
                    1:
                ]:
                    with self.subTest(f"{workflow.name}: {step.splitlines()[0]}"):
                        self.assertIn("steps.affected.outputs.run == 'true'", step)
        self.assertEqual(asked, set(affected.RULES))


class Script(unittest.TestCase):
    def run_in(self, repo: Path, event: str, job: str = "replay") -> str:
        output = repo / ".git" / "out"
        output.unlink(missing_ok=True)
        env = os.environ | {"GITHUB_EVENT_NAME": event, "GITHUB_OUTPUT": str(output)}
        subprocess.run(
            [sys.executable, str(SCRIPT), job],
            cwd=repo,
            env=env,
            check=True,
            capture_output=True,
            timeout=60,
        )
        return output.read_text().strip()

    def test_on_real_commits(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            repo = Path(folder)

            def git(*args: str) -> None:
                subprocess.run(
                    [
                        "git",
                        "-c",
                        "user.name=t",
                        "-c",
                        "user.email=t@example.com",
                        "-c",
                        "commit.gpgsign=false",
                        *args,
                    ],
                    cwd=repo,
                    check=True,
                    capture_output=True,
                    timeout=60,
                )

            def commit(name: str) -> None:
                (repo / name).parent.mkdir(parents=True, exist_ok=True)
                (repo / name).write_text(name)
                git("add", "-A")
                git("commit", "-qm", name)

            git("init", "-q", "-b", "main")
            commit("README.md")
            commit("backend/a.py")
            # Not a merge commit: nothing can be said, so it runs.
            self.assertEqual(self.run_in(repo, "pull_request"), "run=true")
            git("checkout", "-qb", "pr")
            commit("clients/a.ts")
            git("checkout", "-q", "main")
            commit("backend/later.py")  # main moved on: not the pull request's change
            git("merge", "-q", "--no-ff", "--no-edit", "pr")
            self.assertEqual(self.run_in(repo, "pull_request"), "run=false")
            self.assertEqual(self.run_in(repo, "pull_request", "docker"), "run=true")
            self.assertEqual(self.run_in(repo, "push"), "run=true")
            # A file moved out of backend/ still counts as a backend change.
            git("checkout", "-qb", "move")
            git("mv", "backend/a.py", "clients/b.py")
            git("commit", "-qm", "move")
            git("checkout", "-q", "main")
            git("merge", "-q", "--no-ff", "--no-edit", "move")
            self.assertEqual(self.run_in(repo, "pull_request"), "run=true")

    def test_an_unknown_job_fails(self) -> None:
        done = subprocess.run(
            [sys.executable, str(SCRIPT), "nope"],
            capture_output=True,
            timeout=60,
            check=False,
        )
        self.assertEqual(done.returncode, 2)


if __name__ == "__main__":
    unittest.main()
