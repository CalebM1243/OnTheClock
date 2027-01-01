"""Every test file is really run by a workflow: python3 .github/scripts/test_tests_run.py

A test nothing runs looks the same as one that passes. Checked here, from the names and the
text of the files alone (nothing is installed or run):

- the scripts' own tests (deploy/tests, .github/scripts) are each named in a ``run`` step;
- a test of the clients or of the server has a name and a place its runner looks at;
- no test is left focused, or skipped without a reason beside it.

Whether every browser check is in a part is clients/tests/e2e-parts.test.ts's; whether a
change runs every test that reads the changed file is test_affected.py's.
"""

from __future__ import annotations

import ast
import re
import subprocess
import unittest
from functools import cache
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
SCRIPT_TEST = re.compile(
    r"(deploy/tests|\.github/scripts)/(test_[^/]+\.py|[^/]+\.tests\.(ps1|sh))"
)
CLIENT_TEST = re.compile(r"clients/tests/.*\.test\.tsx?")
# These two folders have a CI step each (backend.yml); a chaos test elsewhere has none.
CHAOS_FOLDERS = ("backend/tests/chaos/", "backend/tests/load/")


def tracked() -> list[str]:
    done = subprocess.run(
        ["git", "ls-files", "-z"], cwd=REPO, capture_output=True, check=True, timeout=60
    )
    return [n for n in done.stdout.decode("utf-8").split("\0") if (REPO / n).is_file()]


def read(name: str) -> str:
    return (REPO / name).read_text(encoding="utf-8")


def workflow_commands(text: str) -> str:
    """A workflow without its comments and its ``paths`` lists, which name files too."""
    return "\n".join(
        line
        for line in text.splitlines()
        if not re.match(r"\s*(#|- \"?!?[\w.*/-]+\"?\s*$|paths:)", line)
    )


@cache
def parsed(name: str) -> ast.Module:
    return ast.parse(read(name))


def code_lines(text: str) -> list[str]:
    """TypeScript without the lines that are only comment."""
    return [line for line in text.splitlines() if not re.match(r"\s*(//|/\*|\*)", line)]


def is_client_test(text: str) -> bool:
    """It takes ``it`` or ``test`` from vitest: a helper takes only ``expect`` or ``vi``."""
    found = re.findall(r"import \{([^}]*)\} from \"vitest\"", text)
    return any(re.search(r"\b(it|test)\b", names) for names in found)


def silent_client_marks(text: str) -> list[str]:
    """``it.only``, ``describe.each(..).skip``, ``it.todo``; ``skipIf`` says when, so it may stay."""
    return re.findall(
        r"(?:\b(?:it|test|describe)(?:\.\w+)*|\))\.(?:only|skip|todo)\b(?=\.\w+|\()",
        "\n".join(code_lines(text)),
    )


def python_tests(tree: ast.Module) -> list[str]:
    """The test functions, and the ``Test...`` classes that have a test method."""
    functions = (ast.FunctionDef, ast.AsyncFunctionDef)

    def tests(body: list[ast.stmt]) -> list[str]:
        names = [n.name for n in body if isinstance(n, functions)]
        return [name for name in names if name.startswith("test_")]

    classes = [
        n.name
        for n in tree.body
        if isinstance(n, ast.ClassDef) and n.name.startswith("Test") and tests(n.body)
    ]
    return tests(tree.body) + classes


def skips_without_reason(tree: ast.Module) -> list[int]:
    """Lines of ``pytest.skip()``, ``mark.skip``, ``mark.skipif`` and ``mark.xfail``, called
    or not, that give no reason."""
    called = {
        id(node.func): node for node in ast.walk(tree) if isinstance(node, ast.Call)
    }
    lines = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Attribute):
            continue
        if node.attr not in ("skip", "skipif", "xfail"):
            continue
        if ast.unparse(node.value) not in ("pytest", "pytest.mark"):
            continue
        call = called.get(id(node))
        given = call is not None and (
            any(k.arg == "reason" for k in call.keywords)
            or (node.attr != "skipif" and bool(call.args))
        )
        if not given:
            lines.append(node.lineno)
    return lines


class EveryTestRuns(unittest.TestCase):
    files = tracked()

    def test_the_scripts_tests_are_each_run_by_a_workflow(self) -> None:
        tests = [n for n in self.files if SCRIPT_TEST.fullmatch(n)]
        self.assertGreater(len(tests), 15)
        workflows = [n for n in self.files if n.startswith(".github/workflows/")]
        commands = "\n".join(workflow_commands(read(n)) for n in workflows)
        commands = commands.replace("\\", "/")
        self.assertEqual([n for n in tests if n not in commands], [])

    def test_the_clients_tests_are_where_vitest_looks(self) -> None:
        tests = [
            n
            for n in self.files
            if n.startswith("clients/")
            and n.endswith((".ts", ".tsx", ".mjs"))
            and (is_client_test(read(n)) or re.search(r"\.(test|spec)\.\w+$", n))
        ]
        self.assertGreater(len(tests), 100)
        self.assertEqual([n for n in tests if not CLIENT_TEST.fullmatch(n)], [])
        # The runner reads one folder.
        checks = [n for n in self.files if n.endswith(".e2e.mjs")]
        self.assertEqual({str(Path(n).parent) for n in checks}, {"clients/tests/e2e"})

    def test_the_servers_tests_are_where_pytest_looks(self) -> None:
        for name in self.files:
            if not name.startswith("backend/tests/") or not name.endswith(".py"):
                continue
            text = read(name)
            with self.subTest(name):
                if not Path(name).name.startswith("test_"):
                    self.assertEqual(python_tests(parsed(name)), [])
                elif "pytest.mark.chaos" in text:
                    self.assertTrue(name.startswith(CHAOS_FOLDERS))

    def test_none_is_focused_or_skipped_without_a_reason(self) -> None:
        for name in self.files:
            with self.subTest(name):
                if CLIENT_TEST.fullmatch(name):
                    self.assertEqual(silent_client_marks(read(name)), [])
                elif re.fullmatch(r"backend/tests/.*\.py", name):
                    self.assertEqual(skips_without_reason(parsed(name)), [])


class TheseChecks(unittest.TestCase):
    """That each of them can fail."""

    def test_a_name_in_a_comment_or_a_path_list_is_not_a_run(self) -> None:
        text = 'paths:\n  - "deploy/tests/a.sh"\n# deploy/tests/b.sh\n  run: deploy/tests/c.sh'
        self.assertEqual(workflow_commands(text).strip(), "run: deploy/tests/c.sh")

    def test_marks_on_tests(self) -> None:
        text = 'it.only("a")\n  describe.each(x).skip("b")\nit.skipIf(w)("c")\n// it.skip("d")'
        self.assertEqual(silent_client_marks(text), ["it.only", ").skip"])
        text = 'it.skip.each(x)("a")\ntest.only.each(x)("b")\nit.skipIf(w).each(x)("c")'
        self.assertEqual(silent_client_marks(text), ["it.skip", "test.only"])

    def test_a_test_class_counts_when_it_has_a_test(self) -> None:
        code = (
            "def test_a(): ...\ndef helper(): ...\n"
            "class TestB:\n  async def test_b(self): ...\n"
            "class TestData:\n  size = 1\n"
            "class Fake:\n  def test_c(self): ...\n"
        )
        self.assertEqual(python_tests(ast.parse(code)), ["test_a", "TestB"])

    def test_reasons(self) -> None:
        code = (
            "@pytest.mark.skip\ndef a(): ...\n"
            "@pytest.mark.skipif(True)\ndef b(): ...\n"
            "@pytest.mark.skipif(True, reason='x')\ndef c(): ...\n"
            "pytest.skip()\npytest.skip('why')\n"
        )
        self.assertEqual(sorted(skips_without_reason(ast.parse(code))), [1, 3, 7])

    def test_a_helper_is_not_a_test(self) -> None:
        self.assertTrue(is_client_test('import { expect, it } from "vitest";'))
        self.assertFalse(is_client_test('import { expect, vi } from "vitest";'))


if __name__ == "__main__":
    unittest.main()
