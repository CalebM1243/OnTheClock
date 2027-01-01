"""Tests of before_push.py: python3 .github/scripts/test_before_push.py (no dependencies)."""

from __future__ import annotations

import contextlib
import io
import subprocess
import tempfile
import unittest
from pathlib import Path

import before_push

REPO = Path(__file__).resolve().parents[2]


def names(files: list[str], every: bool = False) -> list[str]:
    return [s.name for s in before_push.plan(REPO, files, Path("/tmp"), every)]


class Plan(unittest.TestCase):
    def test_a_server_change_runs_what_server_faults_fail_on(self) -> None:
        found = names(["backend/src/ontheclock/api/account.py"])
        for kind in ("lint", "format", "guard tests", "description is up to date"):
            self.assertTrue(any(n.startswith("server") and kind in n for n in found), kind)
        self.assertNotIn("server: types", found)

    def test_a_page_change_is_formatted_linted_and_guarded(self) -> None:
        found = names(["clients/src/league/LeagueApp.tsx"])
        for wanted in ("pages: format", "pages: lint", "pages: guard tests"):
            self.assertIn(wanted, found)
        self.assertNotIn("pages: weight", found)

    def test_all_adds_types_and_weight(self) -> None:
        steps = before_push.plan(
            REPO,
            ["clients/src/league/LeagueApp.tsx", "backend/src/ontheclock/main.py"],
            Path("/tmp"),
            True,
        )
        found = [s.name for s in steps] + [s.then.name for s in steps if s.then]
        for wanted in ("server: types", "pages: types", "pages: weight"):
            self.assertIn(wanted, found)

    def test_docs_only_runs_nothing_slow(self) -> None:
        found = names(["README.md"])
        self.assertEqual([n for n in found if n.startswith(("server", "pages"))], [])
        self.assertIn("docs: links, paths and commands", found)

    def test_nothing_changed_runs_nothing(self) -> None:
        self.assertEqual(names([]), [])


class Guards(unittest.TestCase):
    def test_every_page_guard_is_there(self) -> None:
        for name in before_push.PAGE_GUARDS:
            self.assertTrue((REPO / "clients" / "tests" / name).is_file(), name)

    def test_the_server_guards_are_still_marked(self) -> None:
        marked = before_push.marked_files(REPO)
        for name in (
            "function_size",
            "number_text",
            "usage_app",
            "disk_stores",
            "route_auth",
            "line_endings",
            "log_privacy",
        ):
            self.assertIn(f"tests/unit/test_{name}.py", marked)


class Answers(unittest.TestCase):
    def compare(self, committed: dict[str, str], made: dict[str, str]) -> tuple[int, str]:
        with tempfile.TemporaryDirectory() as folder:
            for side, files in (("committed", committed), ("made", made)):
                (Path(folder) / side / "dropped").mkdir(parents=True)
                for name, words in files.items():
                    (Path(folder) / side / name).write_text(words)
            said = io.StringIO()
            with contextlib.redirect_stdout(said):
                code = before_push.main(["--compare", f"{folder}/committed", f"{folder}/made"])
            return code, said.getvalue().strip()

    def test_the_same_files_pass_and_other_files_are_not_looked_at(self) -> None:
        committed = {"a.json": "1", "README.md": "ours", "dropped/x.json": "kept"}
        self.assertEqual(self.compare(committed, {"a.json": "1"}), (0, ""))

    def test_a_changed_a_missing_and_an_extra_file_are_each_named(self) -> None:
        for committed, made, said in (
            ({"a.json": "1"}, {"a.json": "2"}, "changed: a.json"),
            ({}, {"a.json": "1"}, "missing: a.json"),
            ({"a.json": "1"}, {}, "extra: a.json"),
        ):
            self.assertEqual(self.compare(committed, made), (1, said))

    def test_the_server_steps_compare_the_folder_the_dump_writes(self) -> None:
        steps = before_push.plan(
            REPO, ["backend/src/ontheclock/main.py"], Path("/tmp/scratch"), False
        )
        (step,) = [s for s in steps if s.then is not None]
        assert step.then is not None
        self.assertEqual(step.command[-1], str(Path("/tmp/scratch/api")))
        self.assertEqual(step.then.command[-2:], ("clients/api", str(Path("/tmp/scratch/api"))))
        self.assertTrue((REPO / "clients" / "api").is_dir())


class Missing(unittest.TestCase):
    def test_a_missing_tool_is_one_sentence(self) -> None:
        steps = before_push.plan(
            REPO,
            ["clients/src/league/LeagueApp.tsx", "backend/src/ontheclock/main.py"],
            Path("/tmp"),
            False,
        )
        with tempfile.TemporaryDirectory() as empty:
            said = before_push.missing(Path(empty), steps, lambda _: "/usr/bin/x")
            self.assertEqual(len(said), 2)
            self.assertIn("uv sync", said[0])
            self.assertIn("npm ci", said[1])
            none = before_push.missing(Path(empty), steps, lambda _: None)
            self.assertIn("uv is not installed", none[0])


def git(folder: Path, *args: str) -> None:
    subprocess.run(
        [
            "git",
            "-c",
            "user.name=t",
            "-c",
            "user.email=t@localhost",
            "-c",
            "commit.gpgsign=false",
            *args,
        ],
        cwd=folder,
        check=True,
        capture_output=True,
        timeout=60,
    )


class Changed(unittest.TestCase):
    def test_committed_edited_and_new_files_all_count(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            repo = Path(folder)
            git(repo, "init", "-q", "-b", "main")
            (repo / "a.txt").write_text("a\n")
            (repo / "b.txt").write_text("b\n")
            git(repo, "add", "-A")
            git(repo, "commit", "-qm", "start")
            git(repo, "update-ref", "refs/remotes/origin/main", "HEAD")
            (repo / "a.txt").write_text("changed\n")
            git(repo, "commit", "-qam", "one")
            (repo / "b.txt").write_text("changed\n")
            (repo / "c.txt").write_text("new\n")
            self.assertEqual(before_push.changed(repo), ["a.txt", "b.txt", "c.txt"])


class Run(unittest.TestCase):
    def test_a_failure_is_listed_with_its_repair_and_the_rest_still_runs(self) -> None:
        bad = before_push.Step("bad", ".", ("false",), "do this")
        first = before_push.Step("first", ".", ("true",), "-", then=bad)
        found = before_push.run(REPO, first)
        assert found is not None
        self.assertEqual(found[0].repair, "do this")
        self.assertIsNone(before_push.run(REPO, before_push.Step("ok", ".", ("true",), "-")))

    def test_an_unknown_argument_is_refused(self) -> None:
        with contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(before_push.main(["--fix"]), 2)


if __name__ == "__main__":
    unittest.main()
