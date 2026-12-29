"""Tests of settle_added.py: python3 .github/scripts/test_settle_added.py (git only)."""

from __future__ import annotations

import contextlib
import io
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import settle_added

LIST = "backend/src/ontheclock/usage/features.py"
MAIN = "backend/src/ontheclock/main.py"
COUNTED = """COUNTED = {
    "GET /a": 1,
}
"""


def unchanged(repo: Path, name: str) -> None:
    """In place of ruff and Prettier, which these tests don't need."""


def git(repo: Path, *args: str) -> None:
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
        cwd=repo,
        capture_output=True,
        timeout=60,
    )


def merged(folder: str, name: str, base: str, ours: str, theirs: str) -> Path:
    """A repository stopped in a merge: main is HEAD, a pull request is being joined."""
    repo = Path(folder)
    path = repo / name
    path.parent.mkdir(parents=True)
    git(repo, "init", "-q", "-b", "main")
    path.write_text(base)
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", "base")
    git(repo, "checkout", "-qb", "other")
    path.write_text(theirs)
    git(repo, "commit", "-qam", "theirs")
    git(repo, "checkout", "-q", "main")
    path.write_text(ours)
    git(repo, "commit", "-qam", "ours")
    git(repo, "update-ref", "refs/remotes/origin/main", "HEAD")
    git(repo, "merge", "--no-edit", "other")
    return repo


def settle(name: str, base: str, ours: str, theirs: str) -> tuple[int, str, str]:
    """(exit code, what it said, the file afterwards)."""
    with tempfile.TemporaryDirectory() as folder:
        repo = merged(folder, name, base, ours, theirs)
        before = (repo / name).read_text()
        assert "<<<<<<<" in before
        said = io.StringIO()
        with contextlib.redirect_stdout(said):
            code = settle_added.main([], repo, unchanged)
        after = (repo / name).read_text()
        assert code == 0 or after == before, "a file that waits is left as it was"
        return code, said.getvalue(), after


def add(line: str) -> str:
    return COUNTED.replace("}\n", f"    {line}\n}}\n")


class Settles(unittest.TestCase):
    def test_two_added_lines_of_a_list_main_first(self) -> None:
        code, said, after = settle(LIST, COUNTED, add('"GET /b": 2,'), add('"GET /c": 3,'))
        self.assertEqual(code, 0, said)
        self.assertEqual(after, add('"GET /b": 2,\n    "GET /c": 3,'))

    def test_two_added_imports(self) -> None:
        base = "import os\n\nprint(os)\n"
        code, said, after = settle(
            MAIN,
            base,
            "import os\nimport re\n\nprint(os)\n",
            "import os\nimport sys\n\nprint(os)\n",
        )
        self.assertEqual(code, 0, said)
        self.assertIn("import re\nimport sys\n", after)


class LeavesAlone(unittest.TestCase):
    def test_one_added_and_one_changed(self) -> None:
        changed = COUNTED.replace('"GET /a": 1,', '"GET /a": 9,')
        code, said, _ = settle(LIST, COUNTED, changed, add('"GET /c": 3,'))
        self.assertEqual(code, 1)
        self.assertIn("changes lines that were there", said)

    def test_two_entries_that_would_be_glued_into_one_text(self) -> None:
        base = 'ROUTES = (\n    "GET /a",\n    "GET /z"\n)\n'
        code, said, _ = settle(
            LIST,
            base,
            base.replace('"GET /z"\n', '"GET /z",\n    "GET /b"\n'),
            base.replace('"GET /z"\n', '"GET /z",\n    "GET /c"\n'),
        )
        self.assertEqual(code, 1, said)

    def test_a_text_left_with_an_open_bracket(self) -> None:
        def open_bracket(*_: bytes) -> str:
            return "X = [\n    f(\n"

        with mock.patch.object(settle_added, "both_added", open_bracket):
            code, said, _ = settle(LIST, COUNTED, add('"GET /b": 2,'), add('"GET /c": 3,'))
        self.assertEqual(code, 1)
        self.assertIn("can't be read", said)

    def test_a_file_outside_the_list_is_never_touched(self) -> None:
        name = "clients/tests/site-pages.test.ts"
        code, said, _ = settle(name, "a\nz\n", "a\nb\nz\n", "a\nc\nz\n")
        self.assertEqual(code, 1)
        self.assertIn("not a list file", said)

    def test_a_format_that_fails_puts_the_file_back(self) -> None:
        def refuse(repo: Path, name: str) -> None:
            raise ValueError("prettier failed")

        with tempfile.TemporaryDirectory() as folder:
            repo = merged(folder, LIST, COUNTED, add('"GET /b": 2,'), add('"GET /c": 3,'))
            before = (repo / LIST).read_text()
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(settle_added.main([], repo, refuse), 1)
            self.assertEqual((repo / LIST).read_text(), before)


class Checks(unittest.TestCase):
    def test_an_entry_both_added_waits_for_a_person(self) -> None:
        said = settle_added.wrong("x.ts", "a\n", 'a\n"n",\n', 'a\n"n",\n', 'a\n"n",\n"n",\n')
        self.assertIn("both sides added", said or "")

    def test_a_line_of_code_both_added_is_kept_twice(self) -> None:
        line = "if x is None:\n"
        self.assertIsNone(
            settle_added.wrong("x.ts", "a\n", "a\n" + line, "a\n" + line, "a\n" + line * 2)
        )

    def test_a_lost_line_is_found(self) -> None:
        said = settle_added.wrong("x.ts", "a\n", "a\nb\n", "a\nc\n", "a\nb\n")
        self.assertIn("not in it once", said or "")

    def test_every_listed_file_is_there(self) -> None:
        repo = Path(__file__).resolve().parents[2]
        for name in settle_added.LISTS:
            self.assertTrue((repo / name).is_file(), name)
        for pattern in settle_added.MADE:
            self.assertTrue(list(repo.glob(pattern)), pattern)


if __name__ == "__main__":
    unittest.main()
