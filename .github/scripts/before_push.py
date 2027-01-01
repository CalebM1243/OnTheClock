"""Before you push: what most failed checks fail on, found here in about a minute.

    python3 .github/scripts/before_push.py          # before every push
    python3 .github/scripts/before_push.py --all    # also types and the pages' weight

Looks at what this branch changes against main, committed or not, and runs only what those
files can affect (``affected.py`` says which half): formatting, lint and the tests that
guard a rule of ours. A server guard test carries ``@pytest.mark.rule``; the pages' are
:data:`PAGE_GUARDS`. Every step runs to its end, then one list says what is wrong and the
command that repairs it. It only reads and says: nothing is repaired, committed or pushed.

It does not run the browser checks, the other tests or the real-draft jobs.
"""

from __future__ import annotations

import shutil
import subprocess
import sys
import tempfile
from collections.abc import Callable, Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path

import affected

REPO = Path(__file__).resolve().parents[2]
STEP_SECONDS = 600

#: The pages' tests that guard a rule of ours (clients/tests/<name>).
PAGE_GUARDS = (
    "e2e-parts.test.ts",
    "file-names.test.ts",
    "function-size.test.ts",
    "guide.test.ts",
    "jump.test.tsx",
    "lazy-pictures.test.ts",
    "league-pages-files.test.ts",
    "one-voice.test.ts",
    "page-facts.test.ts",
    "page-help.test.tsx",
    "pale-pictures.test.ts",
    "panel-text-size.test.ts",
    "plain-pages.test.ts",
    "plain-words.test.ts",
    "privacy-pictures.test.ts",
    "public-claims.test.ts",
    "search-words.test.ts",
    "season-pages.test.ts",
    "shared-pieces.test.ts",
    "site-pages.test.ts",
    "team-pictures.test.tsx",
    "text-size.test.ts",
    "whats-new.test.tsx",
    "you-words.test.ts",
)

LINTED = (".ts", ".tsx", ".js", ".mjs", ".cjs")
UV = ("uv", "run", "--no-sync")


@dataclass(frozen=True)
class Step:
    name: str
    folder: str
    command: tuple[str, ...]
    repair: str
    #: A later step of the same chain needs what this one made, so it is skipped if this fails.
    then: Step | None = None


def git(repo: Path, *args: str) -> str:
    done = subprocess.run(["git", *args], cwd=repo, capture_output=True, check=True, timeout=60)
    return done.stdout.decode("utf-8", "surrogateescape")


def changed(repo: Path) -> list[str]:
    """Against where the branch left main: committed, staged, not staged and new files."""
    base = git(repo, "merge-base", "origin/main", "HEAD").strip()
    names = git(repo, "diff", "--name-only", "--no-renames", "-z", base).split("\0")
    new = git(repo, "ls-files", "--others", "--exclude-standard", "-z").split("\0")
    return sorted({name for name in [*names, *new] if name})


def marked_files(repo: Path) -> list[str]:
    """The server's test files that hold a guard test, from ``backend/``."""
    tests = repo / "backend" / "tests"
    return sorted(
        str(path.relative_to(repo / "backend"))
        for path in tests.rglob("test_*.py")
        if "mark.rule" in path.read_text(encoding="utf-8")
    )


def _server_steps(repo: Path, scratch: Path, every: bool) -> list[Step]:
    answers = scratch / "api"
    regen = "cd backend && uv run python ../clients/scripts/dump_openapi.py ../clients/api"
    steps = [
        Step(
            "server: lint",
            "backend",
            (*UV, "ruff", "check", "src", "tests"),
            "cd backend && uv run ruff check --fix src tests",
        ),
        Step(
            "server: format",
            "backend",
            (*UV, "ruff", "format", "--check", "src", "tests"),
            "cd backend && uv run ruff format src tests",
        ),
        Step(
            "server: guard tests",
            "backend",
            (*UV, "pytest", "-q", "-m", "rule", "-n", "4", *marked_files(repo)),
            "read the failures above",
        ),
        Step(
            "server: the answers' description is up to date",
            "backend",
            (*UV, "python", "../clients/scripts/dump_openapi.py", str(answers)),
            regen,
            then=Step(
                "server: the answers' description is up to date",
                ".",
                (sys.executable, str(Path(__file__)), "--compare", "clients/api", str(answers)),
                regen,
            ),
        ),
    ]
    if every:
        steps.append(Step("server: types", "backend", (*UV, "mypy"), "read the errors above"))
    return steps


def _page_steps(repo: Path, files: Sequence[str], every: bool) -> list[Step]:
    mine = [
        name.removeprefix("clients/")
        for name in files
        if name.startswith("clients/") and (repo / name).is_file()
    ]
    steps = []
    if mine:
        steps.append(
            Step(
                "pages: format",
                "clients",
                ("npx", "--no-install", "prettier", "--check", "--ignore-unknown", *mine),
                "cd clients && npx prettier --write " + " ".join(mine),
            )
        )
    linted = [name for name in mine if name.endswith(LINTED)]
    if linted:
        steps.append(
            Step(
                "pages: lint",
                "clients",
                ("npx", "--no-install", "eslint", "--no-warn-ignored", *linted),
                "cd clients && npx eslint --fix " + " ".join(linted),
            )
        )
    guards = tuple(f"tests/{name}" for name in PAGE_GUARDS)
    steps.append(
        Step(
            "pages: guard tests",
            "clients",
            ("npx", "--no-install", "vitest", "run", *guards),
            "read the failures above",
        )
    )
    if every:
        steps.append(
            Step(
                "pages: types",
                "clients",
                ("npm", "run", "typecheck"),
                "read the errors above",
            )
        )
        steps.append(
            Step(
                "pages: build",
                "clients",
                ("npm", "run", "build:dashboard"),
                "read the errors above",
                then=Step(
                    "pages: weight",
                    "clients",
                    ("npm", "run", "check:weight"),
                    "cd clients && npm run weight:raise (only if the growth is meant)",
                ),
            )
        )
    return steps


def plan(repo: Path, files: Sequence[str], scratch: Path, every: bool) -> list[Step]:
    if not files:
        return []
    named = list(files)
    steps = [
        Step(
            "scripts: every test file is run",
            ".",
            (sys.executable, ".github/scripts/test_tests_run.py"),
            "name the new test where the message says",
        ),
        Step(
            "scripts: a change runs every test that reads it",
            ".",
            (sys.executable, ".github/scripts/test_affected.py"),
            "add the file to the rules in .github/scripts/affected.py",
        ),
    ]
    # affected() takes "no files" for "anything may have changed".
    code = [name for name in named if not name.endswith(".md")]
    # Some server tests read a doc (affected._TESTED_DOCS).
    read = [name for name in named if name.startswith("docs/") and name.endswith(".md")]
    server = bool(code) and affected.affected("backend-tests", code)
    server = server or any(affected.affected("backend-tests", [name]) for name in read)
    if server or any(name.endswith(".md") for name in named):
        steps.append(
            Step(
                "docs: links, paths and commands",
                "backend",
                (*UV, "python", "../.github/scripts/check_docs.py", "--backend"),
                "correct the lines named above",
            )
        )
    if server:
        steps += _server_steps(repo, scratch, every)
    if code and affected.affected("clients", code):
        steps += _page_steps(repo, named, every)
    return steps


def missing(repo: Path, steps: Sequence[Step], which: Callable[[str], str | None]) -> list[str]:
    """What has to be installed first, one sentence each."""
    said = []
    server = any(step.folder == "backend" for step in steps)
    pages = any(step.folder == "clients" for step in steps)
    if server and which("uv") is None:
        said.append("uv is not installed: see backend/README.md.")
    elif server and not (repo / "backend" / ".venv").is_dir():
        said.append("The server's environment is missing: run `uv sync` in backend/.")
    if pages and which("npx") is None:
        said.append("Node is not installed: see clients/README.md.")
    elif pages and not (repo / "clients" / "node_modules").is_dir():
        said.append("clients/node_modules is missing: run `npm ci` in clients/.")
    return said


def run(repo: Path, step: Step) -> tuple[Step, str] | None:
    """``None`` when the step (and what follows it) passes, else what failed and its words."""
    try:
        done = subprocess.run(
            step.command,
            cwd=repo / step.folder,
            capture_output=True,
            timeout=STEP_SECONDS,
        )
    except subprocess.TimeoutExpired:
        return step, f"still running after {STEP_SECONDS} seconds"
    except OSError as error:
        return step, str(error)
    if done.returncode != 0:
        return step, (done.stdout + done.stderr).decode("utf-8", "replace")
    return run(repo, step.then) if step.then else None


def differences(committed: Path, made: Path) -> list[str]:
    """How the committed files differ from the ones the script writes: it writes one JSON
    file per area and removes any other, so only those count (not ``dropped/``)."""
    have = {f.name: f.read_text(encoding="utf-8") for f in committed.glob("*.json")}
    want = {f.name: f.read_text(encoding="utf-8") for f in made.glob("*.json")}
    return [
        f"{'missing' if name not in have else 'extra' if name not in want else 'changed'}: {name}"
        for name in sorted(have.keys() | want.keys())
        if have.get(name) != want.get(name)
    ]


def main(argv: list[str], repo: Path = REPO) -> int:
    if argv[:1] == ["--compare"] and len(argv) == 3:
        found = differences(repo / argv[1], Path(argv[2]))
        print("\n".join(found))
        return 1 if found else 0
    if argv not in ([], ["--all"]):
        print("usage: before_push.py [--all]", file=sys.stderr)
        return 2
    try:
        files = changed(repo)
    except (OSError, subprocess.SubprocessError):
        print("Cannot compare with main: run `git fetch origin main` first.")
        return 2
    with tempfile.TemporaryDirectory() as scratch:
        steps = plan(repo, files, Path(scratch), argv == ["--all"])
        if not steps:
            print("Nothing differs from main.")
            return 0
        if wanted := missing(repo, steps, shutil.which):
            print("\n".join(wanted))
            return 2
        with ThreadPoolExecutor(max_workers=4) as pool:
            failed = [found for found in pool.map(lambda s: run(repo, s), steps) if found]
    for step, words in failed:
        print(f"\n== {step.name}\n" + "\n".join(words.strip().splitlines()[-25:]))
    if failed:
        print(f"\nNOT OK, {len(failed)} to repair:")
        for step, _ in failed:
            print(f"- {step.name}: {step.repair}")
        return 1
    print(f"OK: {len(steps)} checks on {len(files)} changed files.")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
