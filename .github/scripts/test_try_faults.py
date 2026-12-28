"""Tests for try_faults.py, from backend/: uv run python ../.github/scripts/test_try_faults.py"""

from __future__ import annotations

import contextlib
import io
import os
import signal
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import try_faults

CALC = """\
def adult(age: int) -> bool:
    return age >= 18


def double(n):
    return n + n
"""

# The first test would notice any fault in adult(); the second says nothing about double().
TESTS = """\
from calc import adult, double


def test_adult():
    assert adult(18) and not adult(17)


def test_double():
    assert double(0) == 0
"""

# Stays long enough to be interrupted, and says which process it is.
SLOW = """\
import os, time
from pathlib import Path
import calc


def test_slow():
    Path(os.environ["OTC_MARK"]).write_text(str(os.getpid()))
    time.sleep(20)
"""


class Faults(unittest.TestCase):
    def setUp(self) -> None:
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.project = self.root / "project"
        (self.project / "tests").mkdir(parents=True)
        (self.project / "pyproject.toml").write_text("")
        (self.project / "calc.py").write_text(CALC)

    def files(self) -> dict[str, bytes]:
        return {
            p.relative_to(self.project).as_posix(): p.read_bytes()
            for p in self.project.rglob("*")
            if p.is_file()
        }

    def test_finds_exactly_the_weak_test(self) -> None:
        (self.project / "tests" / "test_calc.py").write_text(TESTS)
        before = self.files()
        said = io.StringIO()
        with contextlib.redirect_stdout(said):
            code = try_faults.main([str(self.project / "calc.py")])
        self.assertEqual(code, 0, said.getvalue())
        report = said.getvalue().split("faults were not noticed.")
        self.assertIn("1 of 3", report[0].splitlines()[-1])
        self.assertIn("calc.py:6\n  before: n + n\n  after:  (n - n)", report[1])
        self.assertEqual(report[1].count("before:"), 1)
        self.assertEqual(self.files(), before)

    def test_changed_tries_only_the_branch_lines(self) -> None:
        (self.project / "tests" / "test_calc.py").write_text(TESTS)
        git = ["git", "-c", "user.name=t", "-c", "user.email=t@example.com"]
        git += ["-c", "commit.gpgsign=false"]
        steps = (["init", "-qb", "main"], ["add", "-A"], ["commit", "-qm", "start"])
        for step in (*steps, ["checkout", "-qb", "work"]):
            subprocess.run(git + step, cwd=self.project, check=True, timeout=60)
        (self.project / "calc.py").write_text(CALC + "\n\nSPARE = 7\n")
        said = io.StringIO()
        with contextlib.redirect_stdout(said):
            code = try_faults.main([str(self.project / "calc.py"), "--changed"])
        self.assertEqual(code, 0, said.getvalue())
        self.assertIn("1 of 1 faults were not noticed.", said.getvalue())
        self.assertIn("before: 7\n  after:  8", said.getvalue())

    def test_stops_when_the_tests_already_fail(self) -> None:
        (self.project / "tests" / "test_calc.py").write_text(
            "import calc\n\ndef test_no():\n    assert 0\n"
        )
        said = io.StringIO()
        with contextlib.redirect_stderr(said), contextlib.redirect_stdout(io.StringIO()):
            code = try_faults.main([str(self.project / "calc.py")])
        self.assertEqual(code, 2)
        self.assertIn("fail without any fault", said.getvalue())

    @unittest.skipIf(sys.platform == "win32", "sends SIGINT")
    def test_interrupted_leaves_nothing_behind(self) -> None:
        (self.project / "tests" / "test_calc.py").write_text(SLOW)
        before = self.files()
        mark, temp = self.root / "pid", self.root / "temp"
        temp.mkdir()
        run = subprocess.Popen(
            [sys.executable, try_faults.__file__, str(self.project / "calc.py")],
            env={**os.environ, "OTC_MARK": str(mark), "TMPDIR": str(temp)},
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        self.addCleanup(run.kill)
        until = time.monotonic() + 30
        while not (mark.exists() and mark.read_text()):
            self.assertLess(time.monotonic(), until, "the tests never started")
            time.sleep(0.05)
        run.send_signal(signal.SIGINT)
        self.assertEqual(run.wait(timeout=10), 130)
        with self.assertRaises(ProcessLookupError):
            os.kill(int(mark.read_text()), 0)
        self.assertEqual(list(temp.iterdir()), [])
        self.assertEqual(self.files(), before)


class Where(unittest.TestCase):
    def test_no_fault_in_hints_logs_or_all(self) -> None:
        source = b"""\
__all__ = ["a" if True else "b"]
def f(x: Literal[1] = None) -> Literal[2]:
    logger.info("%s", x + 1)
    self._log.warning("%s", x == 1)
    return f"{x - 1}"
"""
        found = [(f.line, f.before) for f in try_faults.faults_in(source)]
        self.assertEqual(sorted(found), [(5, "1"), (5, "x - 1")])

    def test_each_kind_of_fault(self) -> None:
        source = b"a < b\nc == d\ne and f\nnot g\nh + i\nTrue\n3\n"
        found = [f.after for f in try_faults.faults_in(source)]
        self.assertEqual(
            found, ["(a <= b)", "(c != d)", "(e or f)", "(g)", "(h - i)", "False", "4"]
        )


if __name__ == "__main__":
    unittest.main()
