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


OWN_LISTS = {"season", "espn-pages"}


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
            "deploy/bundle/MANIFEST": {"clients", "backend-tests", "docker"},
            "deploy/bundle/models/model.npz": {"clients", "backend-tests", "docker"},
            ".railway/railway.ts": {"clients"},
            ".dockerignore": {"clients", "backend-tests", "docker"},
            # Unknown, and every workflow: run everything.
            "newthing/file": every,
            ".github/workflows/backend.yml": every,
            ".github/scripts/affected.py": every,
        }
        for name, jobs in cases.items():
            with self.subTest(name):
                # The browser tests read what the clients tests read.
                jobs = jobs - {"browser"} | (
                    {"browser"} if "clients" in jobs else set()
                )
                # "season" and "espn-pages" have their own lists: see the tests below.
                self.assertEqual(jobs_for(name) - OWN_LISTS, jobs - OWN_LISTS)

    def test_a_doc_runs_only_what_reads_it(self) -> None:
        pages = {"clients", "browser"}
        self.assertEqual(jobs_for("docs/DESIGN-SYSTEM.md") - OWN_LISTS, pages)
        self.assertEqual(
            jobs_for("clients/src/league/ThisWeek.tsx") - OWN_LISTS, pages | {"docker"}
        )
        # Every doc a backend test builds a path to runs the backend tests.
        named = set()
        for test in (REPO / "backend" / "tests").rglob("*.py"):
            text = test.read_text(encoding="utf-8")
            named.update(re.findall(r'/ "docs" / "([^"]+)"', text))
        # And every doc the server's data names as a source, which a test opens.
        for data in (REPO / "backend" / "src").rglob("*.json"):
            text = data.read_text(encoding="utf-8")
            named.update(re.findall(r'"source": *"docs/([^"]+)"', text))
        self.assertIn("ARCHITECTURE.md", named)
        for name in named:
            path = f"docs/{name}"
            if (REPO / path).is_dir():
                path += "/file"
            with self.subTest(path):
                self.assertIn("backend-tests", jobs_for(path))

    def test_what_the_chaos_drivers_import_runs_chaos(self) -> None:
        clients = REPO / "clients"
        todo = list((clients / "tests" / "chaos").glob("*.ts"))
        seen: set[Path] = set()
        while todo:
            file = todo.pop().resolve()
            if file in seen:
                continue
            seen.add(file)
            name = file.relative_to(REPO).as_posix()
            with self.subTest(name):
                self.assertIn("chaos", jobs_for(name))
            text = file.read_text(encoding="utf-8")
            for spec in re.findall(
                r'(?:from |import\(|^import )"(\.[^"]+)"', text, re.M
            ):
                if spec.endswith("/api.gen"):
                    # Generated from clients/api/, not committed: that runs chaos.
                    self.assertIn("chaos", jobs_for("clients/api/shared.json"))
                    continue
                base = file.parent / spec
                found = [
                    p
                    for p in (
                        base,
                        Path(f"{base}.ts"),
                        Path(f"{base}.tsx"),
                        base / "index.ts",
                    )
                    if p.is_file()
                ]
                self.assertTrue(found, f"{name} imports {spec}, which was not found")
                todo.append(found[0])
        self.assertIn((clients / "src" / "core" / "channel.ts").resolve(), seen)

    def test_what_runs_the_short_season(self) -> None:
        for name in (
            "clients/src/league/ThisWeek.tsx",
            "clients/tests/season/season.ts",
            "backend/src/ontheclock/waivers/service.py",
            "backend/src/ontheclock/lineups/advice.py",
            "backend/src/ontheclock/alerts_push/loop.py",
            "backend/src/ontheclock/playoffodds/x.py",
            "backend/src/ontheclock/api/lineup.py",
            ".github/workflows/clients.yml",
            ".github/scripts/affected.py",
        ):
            with self.subTest(name):
                self.assertIn("season", jobs_for(name))
        for name in (
            "clients/src/core/view.ts",
            "backend/src/ontheclock/api/auth.py",
            "README.md",
            ".github/workflows/backend.yml",
        ):
            with self.subTest(name):
                self.assertNotIn("season", jobs_for(name))

    def test_everything_the_dockerfile_copies_builds_the_image(self) -> None:
        dockerfile = (REPO / "backend" / "Dockerfile").read_text(encoding="utf-8")
        copied = []
        for line in re.sub(r"\\\n", " ", dockerfile).splitlines():
            words = line.split()
            if not words or words[0] not in ("COPY", "ADD"):
                continue
            if any(word.startswith("--from=") for word in words):
                continue  # from an earlier stage, not from the repository
            copied += [word for word in words[1:-1] if not word.startswith("--")]
        self.assertIn("deploy/bundle/", copied)
        for source in copied:
            name = source.rstrip("/")
            if (REPO / name).is_dir() or source.endswith("/"):
                name += "/models/model.npz"
            with self.subTest(source):
                self.assertTrue(affected.affected("docker", [name]))

    def test_what_runs_the_espn_pages(self) -> None:
        for name in (
            "clients/src/league/ThisWeek.tsx",
            "clients/tests/e2e/league-fixture.mjs",
            "backend/src/ontheclock/api/story.py",
            "backend/tests/conftest.py",
            "backend/tests/espn_e2e_league.py",
            "backend/uv.lock",
            ".github/workflows/clients.yml",
        ):
            with self.subTest(name):
                self.assertIn("espn-pages", jobs_for(name))
        for name in ("docs/DATA_MAP.md", "deploy/ci-deploy.sh", "backend/tests/unit/test_x.py"):
            with self.subTest(name):
                self.assertNotIn("espn-pages", jobs_for(name))

    def test_any_one_file_is_enough_and_no_files_runs(self) -> None:
        self.assertEqual(
            jobs_for("clients/a.ts", "backend/a.py"), set(affected.RULES) - {"season"}
        )
        self.assertEqual(jobs_for(), set(affected.RULES))

    def test_what_the_tests_read_across_folders_runs_them(self) -> None:
        """A new "../backend/x" in a client test (or "clients" path in a backend one)
        must not be skippable when x changes."""
        found = 0
        for job, folder, other, skip in (
            ("clients", "clients/tests", "backend", ("chaos", "espn-live", "season")),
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
    def run_in(
        self, repo: Path, event: str, job: str = "replay", payload: Path | None = None
    ) -> str:
        output = repo / ".git" / "out"
        output.unlink(missing_ok=True)
        env = os.environ | {
            "GITHUB_EVENT_NAME": event,
            "GITHUB_OUTPUT": str(output),
            # Never the real run's event: the tests run inside one.
            "GITHUB_EVENT_PATH": str(payload or repo / "no-event"),
            "GIT_CEILING_DIRECTORIES": str(repo.parent),
        }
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

    def test_a_draft_leaves_only_the_slow_jobs_for_later(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            repo = Path(folder)
            (repo / ".git").mkdir()
            event = repo / "event.json"
            for text, waits in (
                ('{"pull_request": {"draft": true}}', True),
                ('{"pull_request": {"draft": false}}', False),
                ("{}", False),
                ("not json", False),
            ):
                event.write_text(text)
                for job in affected.RULES:
                    with self.subTest(f"{text} {job}"):
                        # Not a git repository: whatever isn't waiting runs.
                        got = self.run_in(repo, "pull_request", job, event)
                        slow = job in affected.NOT_ON_DRAFTS
                        self.assertEqual(
                            got, f"run={'false' if waits and slow else 'true'}"
                        )
            event.write_text('{"pull_request": {"draft": true}}')
            self.assertEqual(self.run_in(repo, "push", "chaos", event), "run=true")

    def test_marking_ready_runs_the_slow_jobs(self) -> None:
        for workflow in (REPO / ".github" / "workflows").glob("*.yml"):
            text = workflow.read_text(encoding="utf-8")
            if set(re.findall(r"affected\.py ([\w-]+)$", text, re.MULTILINE)) & (
                affected.NOT_ON_DRAFTS
            ):
                with self.subTest(workflow.name):
                    self.assertRegex(text, r"(?m)^    types: \[.*\bready_for_review\b")

    def test_jobs_that_skip_drafts_run_when_marked_ready_and_off_pull_requests(
        self,
    ) -> None:
        rule = "github.event_name != 'pull_request' || !github.event.pull_request.draft"
        skipping = {}
        for workflow in (REPO / ".github" / "workflows").glob("*.yml"):
            head, jobs = workflow.read_text(encoding="utf-8").split("\njobs:\n", 1)
            for job in re.split(r"(?m)^  (?=[\w-]+:$)", jobs)[1:]:
                condition = re.search(r"(?m)^    if: (.*pull_request\.draft.*)$", job)
                if not condition or "pull_request.draft != true" in condition[1]:
                    continue
                name = job.split(":", 1)[0]
                skipping.setdefault(workflow.name, set()).add(name)
                with self.subTest(f"{workflow.name}: {name}"):
                    # Main, the nightly runs and runs by hand are never skipped.
                    self.assertEqual(condition[1], rule)
                    self.assertRegex(head, r"(?m)^    types: \[.*\bready_for_review\b")
        self.assertEqual(
            skipping,
            {
                "deploy-scripts.yml": {
                    "scripts",
                    "job-runner-windows",
                    "home-setup-windows",
                },
                "espn-mock.yml": {"mock"},
                "sleeper-mock.yml": {"mock"},
            },
        )

    def test_main_runs_the_deploy_scripts_for_what_a_pull_request_does(self) -> None:
        text = (REPO / ".github" / "workflows" / "deploy-scripts.yml").read_text("utf-8")
        head = text.split("\npermissions:\n", 1)[0]
        push, pull = head.split("\n  push:\n", 1)[1].split("\n  pull_request:\n", 1)
        paths = [re.findall(r'(?m)^      - "([^"]+)"$', part) for part in (push, pull)]
        self.assertIn("deploy/**", paths[0])
        self.assertEqual(paths[0], paths[1])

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
