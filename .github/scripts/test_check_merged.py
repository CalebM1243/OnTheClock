"""Tests for check_merged.py: python3 .github/scripts/test_check_merged.py"""

from __future__ import annotations

import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import check_merged

# Fails when the two pull requests' files are both there, as a shared budget would.
TOGETHER = (
    "both files",
    ".",
    (sys.executable, "-c", "import os,sys; sys.exit(os.path.exists('a') and os.path.exists('b'))"),
)


def git(repo: Path, *args: str) -> None:
    subprocess.run(
        ["git", "-c", "user.name=t", "-c", "user.email=t@example.com"]
        + ["-c", "commit.gpgsign=false", *args],
        cwd=repo,
        check=True,
        capture_output=True,
        timeout=60,
    )


def commit(repo: Path, name: str, text: str) -> None:
    (repo / name).write_text(text)
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", name)


class Merged(unittest.TestCase):
    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        origin = Path(folder.name) / "origin"
        origin.mkdir()
        git(origin, "init", "-q", "-b", "main")
        commit(origin, "shared", "one\n")
        for number, name, text in ((1, "a", "a\n"), (2, "shared", "theirs\n")):
            git(origin, "checkout", "-qb", f"pr{number}", "main")
            commit(origin, name, text)
            git(origin, "update-ref", f"refs/pull/{number}/head", "HEAD")
        git(origin, "checkout", "-q", "main")
        self.origin = origin
        self.repo = Path(folder.name) / "copy"
        git(Path(folder.name), "clone", "-q", str(origin), str(self.repo))

    def test_passes_alone_and_fails_once_main_has_the_other(self) -> None:
        self.assertIsNone(check_merged.check(self.repo, 1, [TOGETHER]))
        commit(self.origin, "b", "b\n")
        self.assertEqual(check_merged.check(self.repo, 1, [TOGETHER]), "both files: failed")

    def test_a_conflict_names_the_file(self) -> None:
        commit(self.origin, "shared", "ours\n")
        self.assertEqual(
            check_merged.check(self.repo, 2, []), "it conflicts with main in: shared"
        )

    def test_a_pull_request_that_is_not_there(self) -> None:
        self.assertIn("could not fetch", check_merged.check(self.repo, 9, []) or "")

    def test_it_leaves_no_folder_behind(self) -> None:
        check_merged.check(self.repo, 1, [])
        listed = subprocess.run(
            ["git", "worktree", "list"],
            cwd=self.repo,
            capture_output=True,
            text=True,
            timeout=60,
        ).stdout
        self.assertEqual(len(listed.splitlines()), 1)

    def test_the_folders_it_runs_in_exist(self) -> None:
        repo = Path(__file__).resolve().parents[2]
        for _, where, command in check_merged.STEPS:
            self.assertTrue((repo / where).is_dir())
            for word in command:
                if word.startswith("../"):
                    self.assertTrue((repo / where / word).parent.is_dir())

    def test_wrong_arguments(self) -> None:
        self.assertEqual(check_merged.main(["x"]), 2)


if __name__ == "__main__":
    unittest.main()
