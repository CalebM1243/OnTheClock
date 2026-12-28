"""Tests for merge_together.py: python3 .github/scripts/test_merge_together.py"""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).parent))
import merge_together
from test_check_merged import commit, git

MADE = "clients/api/openapi.json"
LINES = "".join(f"{n}\n" for n in range(1, 10))


class Together(unittest.TestCase):
    """1 and 2 clash in a list, 3 and 1 only in a made file, and 6 doesn't merge into main."""

    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        origin = Path(folder.name) / "origin"
        (origin / "clients/api").mkdir(parents=True)
        git(origin, "init", "-q", "-b", "main")
        (origin / MADE).write_text("main\n")
        commit(origin, "list", LINES)
        self.origin = origin
        self.branch(1, {"list": LINES.replace("5\n", "one\n"), MADE: "one\n"})
        self.branch(2, {"list": LINES.replace("5\n", "two\n")})
        self.branch(3, {MADE: "three\n", "three": "3\n"})
        self.branch(6, {"old": "theirs\n"})
        commit(origin, "old", "main's\n")
        self.repo = Path(folder.name) / "copy"
        git(Path(folder.name), "clone", "-q", str(origin), str(self.repo))

    def branch(self, number: int, files: dict[str, str]) -> None:
        git(self.origin, "checkout", "-qb", f"pr{number}", "main")
        for name, text in files.items():
            (self.origin / name).write_text(text)
        git(self.origin, "add", "-A")
        git(self.origin, "commit", "-qm", f"pr{number}")
        git(self.origin, "update-ref", f"refs/pull/{number}/head", "HEAD")
        git(self.origin, "checkout", "-q", "main")

    def pulls(self, *numbers: int, draft: bool = False) -> list[merge_together.Pull]:
        return [merge_together.Pull(n, draft, f"Number {n}") for n in numbers]

    def found(self, *numbers: int) -> merge_together.Found:
        return merge_together.examine(self.repo, self.pulls(*numbers), "refs/t")

    def test_clashes_main_and_made_files(self) -> None:
        found = self.found(1, 2, 3, 6)
        self.assertEqual(found.alone, {6: frozenset({"old"})})
        self.assertEqual(found.clashes, {(1, 2): frozenset({"list"})})
        self.assertEqual([len(group) for _, group in found.groups], [2])

    def test_a_group_is_merged_one_after_another(self) -> None:
        with mock.patch.object(merge_together, "biggest", lambda numbers, _: list(numbers)):
            found = self.found(1, 2, 3)
        self.assertEqual(found.groups, [(False, [1, 3])])

    def test_ready_ones_apart_from_drafts(self) -> None:
        pulls = self.pulls(1, 3) + self.pulls(2, draft=True)
        found = merge_together.examine(self.repo, pulls, "refs/t")
        self.assertEqual(found.groups, [(False, [1, 3])])

    def test_one_number_and_the_refs_are_gone(self) -> None:
        said = merge_together.run(self.repo, self.pulls(1, 2, 3), 1)
        self.assertIn("#1 clashes with 1:\n  #2 Number 2: list", said)
        self.assertTrue(said.endswith(merge_together.LAST_LINE))
        left = git_out(self.repo, "for-each-ref", merge_together.REFS)
        self.assertEqual(left, "")

    def test_the_refs_are_gone_after_ctrl_c(self) -> None:
        with mock.patch.object(merge_together, "report", side_effect=KeyboardInterrupt):
            with self.assertRaises(KeyboardInterrupt):
                merge_together.run(self.repo, self.pulls(1, 2))
        self.assertEqual(git_out(self.repo, "for-each-ref", merge_together.REFS), "")

    def test_the_whole_report(self) -> None:
        said = merge_together.run(self.repo, self.pulls(1, 2, 3, 6))
        self.assertIn("4 open, 1 don't merge into main:\n  #6: old", said)
        self.assertIn("1 pairs clash", said)

    def test_a_shallow_copy_is_refused(self) -> None:
        shallow = self.repo.parent / "shallow"
        git(self.repo.parent, "clone", "-q", "--depth", "1", self.origin.as_uri(), str(shallow))
        with self.assertRaisesRegex(merge_together.Stop, "unshallow"):
            merge_together.check_git(shallow)


def git_out(repo: Path, *args: str) -> str:
    return merge_together.must(repo, *args)


if __name__ == "__main__":
    unittest.main()
