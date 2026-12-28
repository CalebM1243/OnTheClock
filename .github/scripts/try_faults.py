"""Which small faults in one file would the tests not notice?

    cd backend
    uv run python ../.github/scripts/try_faults.py src/ontheclock/FILE.py
    uv run python ../.github/scripts/try_faults.py src/ontheclock/FILE.py --changed

It puts one fault at a time into a copy of the tree and runs the tests of that file against
it, four at once. The checkout is never written to. docs/TRY_FAULTS.md says how to read it.
"""

from __future__ import annotations

import argparse
import ast
import contextlib
import copy
import os
import queue
import random
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
from collections.abc import Iterator, Sequence
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from pathlib import Path
from types import FrameType

AT_ONCE = 4
CHANGED_MOST = 40
SHORTEST_LIMIT_S = 10.0
BASELINE_LIMIT_S = 900.0
NOT_COPIED = (".git", ".venv", "node_modules", "__pycache__", ".mypy_cache", ".pytest_cache")

SWAPPED_COMPARISONS: dict[type[ast.cmpop], type[ast.cmpop]] = {
    ast.Lt: ast.LtE,
    ast.LtE: ast.Lt,
    ast.Gt: ast.GtE,
    ast.GtE: ast.Gt,
    ast.Eq: ast.NotEq,
    ast.NotEq: ast.Eq,
}


@dataclass(frozen=True)
class Fault:
    """``source[start:end]`` (bytes) becomes ``after``."""

    line: int
    last_line: int
    start: int
    end: int
    before: str
    after: str

    def put_into(self, source: bytes) -> bytes:
        return source[: self.start] + self.after.encode() + source[self.end :]


class CannotRunError(Exception):
    """Said to the person as it is."""


def changed_nodes(node: ast.AST) -> Iterator[ast.AST]:
    """Each changed form of ``node``, one fault apiece."""
    if isinstance(node, ast.Compare):
        for i, op in enumerate(node.ops):
            other = SWAPPED_COMPARISONS.get(type(op))
            if other is not None:
                new = copy.deepcopy(node)
                new.ops[i] = other()
                yield new
    elif isinstance(node, ast.BoolOp):
        flipped = copy.deepcopy(node)
        flipped.op = ast.Or() if isinstance(node.op, ast.And) else ast.And()
        yield flipped
    elif isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.Not):
        yield node.operand
    elif isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add | ast.Sub):
        turned = copy.deepcopy(node)
        turned.op = ast.Sub() if isinstance(node.op, ast.Add) else ast.Add()
        yield turned
    elif isinstance(node, ast.Constant):
        if isinstance(node.value, bool):
            yield ast.Constant(not node.value)
        elif isinstance(node.value, int) and 0 <= node.value <= 100:
            yield ast.Constant(node.value + 1)


def _left_alone(node: ast.AST) -> list[ast.AST]:
    """Parts of ``node`` no fault goes into: type hints, log calls and ``__all__``."""
    parts: list[ast.AST | None] = []
    if isinstance(node, ast.arg | ast.AnnAssign):
        parts.append(node.annotation)
    if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef):
        parts.append(node.returns)
    if isinstance(node, ast.Assign | ast.AugAssign | ast.AnnAssign):
        targets = node.targets if isinstance(node, ast.Assign) else [node.target]
        if any(isinstance(t, ast.Name) and t.id == "__all__" for t in targets):
            parts.append(node)
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
        on = node.func.value
        name = on.id if isinstance(on, ast.Name) else getattr(on, "attr", "")
        if name.lstrip("_").lower() in ("log", "logger", "logging"):
            parts.append(node)
    return [part for part in parts if part is not None]


def faults_in(source: bytes) -> list[Fault]:
    tree = ast.parse(source)
    skipped: set[int] = set()
    starts = [0]
    for line in source.splitlines(keepends=True):
        starts.append(starts[-1] + len(line))
    found: list[Fault] = []
    for node in ast.walk(tree):  # parents before their parts
        for part in _left_alone(node):
            skipped.update(id(inner) for inner in ast.walk(part))
        if id(node) in skipped or not isinstance(node, ast.expr):
            continue
        for new in changed_nodes(node):
            last = node.end_lineno or node.lineno
            start = starts[node.lineno - 1] + node.col_offset
            end = starts[last - 1] + (node.end_col_offset or 0)
            text = ast.unparse(new)
            fault = Fault(
                line=node.lineno,
                last_line=last,
                start=start,
                end=end,
                before=source[start:end].decode(),
                after=text if isinstance(new, ast.Constant) else f"({text})",
            )
            try:
                compile(fault.put_into(source), "<fault>", "exec")
            except SyntaxError:
                continue
            found.append(fault)
    return sorted(found, key=lambda f: (f.start, f.end, f.after))


def git(folder: Path, *args: str) -> str | None:
    """What git said, or ``None`` when it could not."""
    done = subprocess.run(
        ["git", *args], cwd=folder, capture_output=True, text=True, timeout=60, check=False
    )
    return done.stdout if done.returncode == 0 else None


def project_of(file: Path) -> Path:
    """The folder the tests run in: the nearest one above with a pyproject.toml."""
    for folder in file.parents:
        if (folder / "pyproject.toml").is_file():
            return folder
    return file.parent


def module_of(file: Path, project: Path) -> str:
    src = project / "src"
    inside = file.relative_to(src if file.is_relative_to(src) else project)
    parts = list(inside.with_suffix("").parts)
    return ".".join(parts[:-1] if parts[-1] == "__init__" else parts)


def tests_of(file: Path, project: Path) -> list[Path]:
    """The test files that import the module or name it."""
    module = module_of(file, project)
    package, _, name = module.rpartition(".")
    folder = project / "tests" if (project / "tests").is_dir() else project
    found = []
    for test in sorted(folder.rglob("test_*.py")):
        if any(part in NOT_COPIED for part in test.parts):
            continue
        text = test.read_text(encoding="utf-8", errors="replace")
        named = module in text or file.relative_to(project).as_posix() in text
        if not named and package:  # from package import name
            named = any(
                isinstance(node, ast.ImportFrom)
                and node.module == package
                and any(alias.name == name for alias in node.names)
                for node in ast.walk(ast.parse(text))
            )
        if named:
            found.append(test)
    return found


def changed_lines(file: Path) -> set[int]:
    """The lines of ``file`` that differ from where this branch left main."""
    for main in ("origin/main", "main"):
        base = git(file.parent, "merge-base", main, "HEAD")
        if base is not None:
            break
    else:
        raise CannotRunError("--changed needs a git checkout with main to compare against")
    if git(file.parent, "ls-files", "--error-unmatch", file.name) is None:
        return set(range(1, len(file.read_bytes().splitlines()) + 1))
    diff = git(file.parent, "diff", "-U0", "--no-ext-diff", base.strip(), "--", file.name)
    lines: set[int] = set()
    for row in (diff or "").splitlines():
        if row.startswith("@@"):
            first, _, count = row.split()[2].lstrip("+").partition(",")
            lines.update(range(int(first), int(first) + int(count or 1)))
    return lines


def copy_tree(top: Path, to: Path) -> None:
    """The files of the checkout, without what was installed or built."""
    listed = git(top, "ls-files", "-z", "--cached", "--others", "--exclude-standard")
    if listed is None:
        shutil.copytree(top, to, ignore=shutil.ignore_patterns(*NOT_COPIED))
        return
    for name in filter(None, listed.split("\0")):
        source = top / name
        if not source.is_file():
            continue  # deleted here and not yet committed
        (to / name).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, to / name)


class Runner:
    """Runs pytest, and can stop every run it started."""

    def __init__(self) -> None:
        self.running: set[subprocess.Popen[bytes]] = set()
        self.lock = threading.Lock()
        self.stopped = False

    def pytest(self, folder: Path, tests: Sequence[str], limit: float) -> tuple[int | None, str]:
        """Pytest's exit code and what it said; the code is ``None`` when it ran too long."""
        env = dict(os.environ)
        # The copy before anything installed: an editable install points at the checkout.
        env["PYTHONPATH"] = os.pathsep.join([str(folder / "src"), str(folder)])
        env["PYTHONDONTWRITEBYTECODE"] = "1"
        command = [sys.executable, "-m", "pytest", "-x", "-q", "-p", "no:cacheprovider", *tests]
        with tempfile.TemporaryFile() as said:
            with self.lock:
                if self.stopped:
                    return 1, ""
                run = subprocess.Popen(
                    command,
                    cwd=folder,
                    env=env,
                    stdout=said,
                    stderr=subprocess.STDOUT,
                    start_new_session=True,
                )
                self.running.add(run)
            try:
                code: int | None = run.wait(timeout=limit)
            except subprocess.TimeoutExpired:
                code = None
            finally:
                self.kill(run)
                run.wait()
                with self.lock:
                    self.running.discard(run)
            said.seek(0)
            return code, said.read().decode(errors="replace")

    @staticmethod
    def kill(run: subprocess.Popen[bytes]) -> None:
        """The run and whatever it started (its own process group, by id)."""
        if sys.platform == "win32":
            if run.poll() is None:
                subprocess.run(
                    ["taskkill", "/T", "/F", "/PID", str(run.pid)],
                    capture_output=True,
                    timeout=30,
                    check=False,
                )
        else:
            with contextlib.suppress(ProcessLookupError, PermissionError):
                os.killpg(run.pid, signal.SIGKILL)

    def stop(self) -> None:
        with self.lock:
            self.stopped = True
            for run in self.running:
                self.kill(run)


def pick(args: argparse.Namespace, file: Path, source: bytes) -> list[Fault]:
    faults = faults_in(source)
    count = args.count
    if args.changed:
        lines = changed_lines(file)
        faults = [f for f in faults if lines.intersection(range(f.line, f.last_line + 1))]
        count = min(count or CHANGED_MOST, CHANGED_MOST)
    count = 25 if count is None else count
    chosen = random.Random(args.seed).sample(faults, min(count, len(faults)))
    return sorted(chosen, key=lambda f: (f.start, f.end, f.after))


def try_faults(args: argparse.Namespace, runner: Runner) -> None:
    file = Path(args.file).resolve()
    if not file.is_file() or file.suffix != ".py":
        raise CannotRunError(f"{args.file} is not a Python file")
    project = project_of(file)
    top_said = git(project, "rev-parse", "--show-toplevel")
    top = Path(top_said.strip()).resolve() if top_said else project
    source = file.read_bytes()
    faults = pick(args, file, source)
    if not faults:
        print("No line here can take a fault. Nothing to try.")
        return
    tests = [Path(test).resolve() for test in args.tests] if args.tests else tests_of(file, project)
    if not tests:
        raise CannotRunError("no test file imports or names this module; give them with --tests")
    names = [test.relative_to(project).as_posix() for test in tests]

    with tempfile.TemporaryDirectory(prefix="try-faults-", ignore_cleanup_errors=True) as temp:
        copies: queue.Queue[Path] = queue.Queue()
        first = Path(temp).resolve() / "0"
        copy_tree(top, first)
        inside = project.relative_to(top)
        print(f"{len(names)} test files. Running them without a fault first.", flush=True)
        started = time.monotonic()
        code, said = runner.pytest(first / inside, names, BASELINE_LIMIT_S)
        took = time.monotonic() - started
        if code != 0:
            raise CannotRunError(f"the tests fail without any fault, so stopping:\n{said[-3000:]}")
        limit = max(3 * took, SHORTEST_LIMIT_S)
        print(f"They pass in {took:.0f} s. Trying {len(faults)} faults.", flush=True)
        copies.put(first)
        for n in range(1, min(AT_ONCE, len(faults))):
            shutil.copytree(first, Path(temp).resolve() / str(n))
            copies.put(Path(temp).resolve() / str(n))

        def unnoticed(fault: Fault) -> bool:
            tree = copies.get()
            target = tree / file.relative_to(top)
            try:
                target.write_bytes(fault.put_into(source))
                return runner.pytest(tree / inside, names, limit)[0] == 0
            finally:
                target.write_bytes(source)
                copies.put(tree)

        missed: list[Fault] = []
        pool = ThreadPoolExecutor(max_workers=min(AT_ONCE, len(faults)))
        try:
            jobs = {pool.submit(unnoticed, fault): fault for fault in faults}
            for done, job in enumerate(as_completed(jobs), 1):
                if job.result():
                    missed.append(jobs[job])
                print(f"  {done} of {len(faults)}, {len(missed)} not noticed", flush=True)
        finally:
            runner.stop()
            pool.shutdown(wait=True, cancel_futures=True)

    shown = file.relative_to(top).as_posix()
    print(f"\n{len(missed)} of {len(faults)} faults were not noticed.")
    for fault in sorted(missed, key=lambda f: (f.start, f.end)):
        before = " ".join(fault.before.split())
        print(f"\n{shown}:{fault.line}\n  before: {before}\n  after:  {fault.after}")


def _interrupt(number: int, frame: FrameType | None) -> None:
    raise KeyboardInterrupt


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Faults the tests of one file do not notice.")
    parser.add_argument("file", help="the Python file to put faults into")
    parser.add_argument("--count", type=int, help="how many faults (25; 40 with --changed)")
    parser.add_argument("--seed", type=int, default=1, help="which faults are picked")
    parser.add_argument("--tests", nargs="+", help="test files to run instead of the found ones")
    parser.add_argument("--changed", action="store_true", help="only lines changed against main")
    args = parser.parse_args(argv)
    signal.signal(signal.SIGTERM, _interrupt)
    signal.signal(signal.SIGINT, _interrupt)
    runner = Runner()
    try:
        try_faults(args, runner)
    except CannotRunError as error:
        print(error, file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        runner.stop()
        print("Stopped. Nothing in the checkout was changed.", file=sys.stderr)
        return 130
    return 0


if __name__ == "__main__":
    sys.exit(main())
