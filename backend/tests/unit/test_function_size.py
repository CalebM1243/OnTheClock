"""New functions stay small.

Two limits, measured by ruff: a cyclomatic complexity of at most 15 (C901, the
number of paths through a function) and at most 50 statements (PLR0915). Comments
and docstrings count toward neither.

The functions that were already past a limit when it came in (December 2026) are in
:data:`KNOWN` with what they measured then. They may shrink, split or go, never grow,
and a function not listed may not pass a limit at all. So the list only gets shorter:
when a listed function is split up, its line can go too (a line left behind for a
function that is now small, or gone, fails nothing).

When this test fails, split the function it names. Raising a number in
:data:`KNOWN` instead is a choice to make in the open, with the reason in the PR.
"""

from __future__ import annotations

import ast
import json
import re
import subprocess
import sys
import textwrap
from pathlib import Path

SRC = Path(__file__).resolve().parents[2] / "src" / "ontheclock"

LIMITS = {"C901": 15, "PLR0915": 50}
WHAT = {"C901": "complexity", "PLR0915": "statements"}

KNOWN: dict[str, dict[str, int]] = {
    "adapters/espn/board.py::PickTracker._init": {"C901": 17},
    "adapters/espn/frames.py::_search": {"C901": 16},
    "adapters/espn/frames.py::parse_line": {"C901": 17},
    "adapters/sleeper/profiles.py::_Run.go": {"C901": 17},
    "api/channel.py::_Connection.run": {"C901": 18},
    "backtest/replay.py::left_out": {"C901": 16},
    "backtest/run.py::run_backtest": {"C901": 22, "PLR0915": 74},
    "cli.py::main": {"C901": 16, "PLR0915": 74},
    "main.py::create_app": {"PLR0915": 75},
    # The prediction entries hold the larger of main's size and the autopick-switching
    # branch's (PR 68, open when this came in), so that branch lands without a change.
    "prediction/evaluate.py::_evaluate_draft": {"C901": 16, "PLR0915": 79},
    "prediction/history_check.py::run_history_check": {"C901": 34, "PLR0915": 111},
    "prediction/pipeline.py::run_pipeline": {"C901": 22, "PLR0915": 94},
    "prediction/priors.py::starting_points": {"C901": 16},
    "prediction/training.py::_curvature": {"PLR0915": 56},
    "prediction/training.py::build_examples": {"PLR0915": 55},
    "prediction/training.py::fit_components": {"PLR0915": 51},
    "recommend/picks.py::advise": {"C901": 28, "PLR0915": 87},
    "recommend/team.py::TeamModel._fill": {"C901": 36, "PLR0915": 94},
    "research/check.py::check_board": {"PLR0915": 51},
    "research/plan.py::ResearchSettings.__post_init__": {"C901": 16},
    "research/run.py::_Run.call": {"PLR0915": 52},
    "sanity/checks.py::judge": {"C901": 17, "PLR0915": 56},
    "sanity/run.py::run_sanity": {"C901": 17},
    "sanity/simulate.py::run_draft": {"C901": 16, "PLR0915": 51},
}
"""Functions past a limit when it came in: ``"path::Class.function"`` (the path from
``src/ontheclock``) to the most each may measure."""

_MEASURED = re.compile(r"\((\d+) > \d+\)")


def measure(root: Path) -> dict[str, dict[str, int]]:
    """Every function under ``root`` past a limit, as ``{"path::name": {rule: value}}``."""
    command = [
        sys.executable,
        "-m",
        "ruff",
        "check",
        "--select",
        ",".join(LIMITS),
        "--config",
        f"lint.mccabe.max-complexity={LIMITS['C901']}",
        "--config",
        f"lint.pylint.max-statements={LIMITS['PLR0915']}",
        "--output-format",
        "json",
        "--no-cache",
        "--exit-zero",
        str(root),
    ]
    # The interpreter running the tests, and its own ruff.
    done = subprocess.run(  # noqa: S603 - fixed interpreter and arguments
        command, capture_output=True, text=True, check=True, timeout=120
    )
    found: dict[str, dict[str, int]] = {}
    for item in json.loads(done.stdout):
        path = Path(item["filename"])
        match = _MEASURED.search(item["message"])
        assert match is not None, item["message"]
        name = _function_at(path, item["location"]["row"])
        key = f"{path.relative_to(root).as_posix()}::{name}"
        measured = found.setdefault(key, {})
        # Two functions can share a name (a property's getter and setter, a
        # redefinition): the larger one counts, so a small one can't hide a big one.
        measured[item["code"]] = max(int(match.group(1)), measured.get(item["code"], 0))
    return found


def _function_at(path: Path, row: int) -> str:
    """The dotted name (``Class.method``, ``outer.inner``) of the function whose
    ``def`` is on line ``row``."""
    names: list[str] = []

    def look(node: ast.AST, prefix: str) -> None:
        for child in ast.iter_child_nodes(node):
            if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                name = prefix + child.name
                if not isinstance(child, ast.ClassDef) and child.lineno == row:
                    names.append(name)
                look(child, name + ".")
            else:
                look(child, prefix)

    look(ast.parse(path.read_text(encoding="utf-8")), "")
    assert len(names) == 1, f"{path}:{row}: {names}"
    return names[0]


def too_large(
    found: dict[str, dict[str, int]], known: dict[str, dict[str, int]] = KNOWN
) -> list[str]:
    """What breaks the limits, one line each."""
    problems = []
    for key, measured in sorted(found.items()):
        for rule, value in sorted(measured.items()):
            allowed = known.get(key, {}).get(rule, LIMITS[rule])
            if value > allowed:
                what = WHAT[rule]
                if key in known and rule in known[key]:
                    problems.append(f"{key}: {what} {value}, it was {allowed}: it may not grow")
                else:
                    problems.append(f"{key}: {what} {value}, the limit is {allowed}: split it")
    return problems


def test_no_function_is_larger_than_it_may_be() -> None:
    problems = too_large(measure(SRC))
    assert not problems, "Functions too large:\n" + "\n".join(problems)


def test_the_measure_sees_large_functions_and_names_them(tmp_path: Path) -> None:
    # So that the test above can't pass by measuring nothing.
    branches = "\n".join(f"        if x == {n}:\n            return {n}" for n in range(16))
    statements = "\n".join(f"    y{n} = {n}" for n in range(51))
    (tmp_path / "pkg").mkdir()
    (tmp_path / "pkg" / "big.py").write_text(
        textwrap.dedent(
            """\
            class Box:
                def branchy(self, x: int) -> int:
            {branches}
                    return -1

            def long() -> None:
            {statements}
            """
        ).format(branches=branches, statements=statements),
        encoding="utf-8",
    )
    found = measure(tmp_path)
    assert found == {
        "pkg/big.py::Box.branchy": {"C901": 17},
        "pkg/big.py::long": {"PLR0915": 51},
    }
    assert too_large(found) == [
        "pkg/big.py::Box.branchy: complexity 17, the limit is 15: split it",
        "pkg/big.py::long: statements 51, the limit is 50: split it",
    ]


def test_a_function_is_named_by_where_it_is_defined(tmp_path: Path) -> None:
    source = tmp_path / "names.py"
    source.write_text(
        "class A:\n"
        "    class B:\n"
        "        async def m(self) -> None:\n"
        "            def inner() -> None: ...\n"
        "def f() -> None: ...\n",
        encoding="utf-8",
    )
    assert [_function_at(source, row) for row in (3, 4, 5)] == ["A.B.m", "A.B.m.inner", "f"]


def test_of_two_functions_with_one_name_the_larger_counts(tmp_path: Path) -> None:
    # The larger comes first: keeping the last one measured would hide it.
    def body(paths: int) -> str:
        return "\n".join(f"        if x == {n}:\n            return {n}" for n in range(paths))

    (tmp_path / "twice.py").write_text(
        "class Box:\n"
        f"    def f(self, x: int) -> int:\n{body(17)}\n        return -1\n\n"
        f"    def f(self, x: int) -> int:  # noqa: F811\n{body(16)}\n        return -1\n",
        encoding="utf-8",
    )
    assert measure(tmp_path) == {"twice.py::Box.f": {"C901": 18}}


def test_a_known_function_may_shrink_but_not_grow() -> None:
    # A made-up entry: a real one goes once its function is split, and this must not.
    key = "pkg/old.py::big"
    known = {key: {"C901": 36}}
    assert too_large({key: {"C901": 36, "PLR0915": 10}}, known) == []
    assert too_large({key: {"C901": 37}}, known) == [
        f"{key}: complexity 37, it was 36: it may not grow"
    ]
