"""Before merging a pull request: does it still pass when merged with today's main?

    python3 .github/scripts/check_merged.py NUMBER

A pull request's checks ran against main as it was when it was last pushed. Two that each
passed can still break main together (27 December: types one added and a route the other
did, two pages' weight against one budget). This merges the two in a folder of its own and
runs what has broken that way, in a few minutes and on no CI runner. It changes nothing on
GitHub or in your working copy. Needs git, Node and uv.
"""

from __future__ import annotations

import subprocess
import sys
import tempfile
from collections.abc import Sequence
from pathlib import Path

# (what it is, folder, command). In order: a later step uses what an earlier one made.
STEPS: tuple[tuple[str, str, tuple[str, ...]], ...] = (
    ("install the clients", "clients", ("npm", "ci", "--no-audit", "--no-fund")),
    ("install the server", "backend", ("uv", "sync", "--locked")),
    ("the server's types", "backend", ("uv", "run", "mypy")),
    (
        "the server's answers, written out",
        "backend",
        (
            "uv",
            "run",
            "python",
            "../clients/scripts/dump_openapi.py",
            "../clients/api",
        ),
    ),
    # -N: a new area's file is a change too.
    ("new files among them", "clients", ("git", "add", "-N", "api")),
    ("they are the ones committed", "clients", ("git", "diff", "--exit-code", "--stat", "api")),
    ("the clients' copy of them", "clients", ("npm", "run", "gen:api")),
    ("the clients' types", "clients", ("npm", "run", "typecheck")),
    ("the build", "clients", ("npm", "run", "build")),
    ("the pages' weight", "clients", ("npm", "run", "check:weight")),
)
STEP_SECONDS = 600


def git(repo: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", *args], cwd=repo, capture_output=True, text=True, timeout=STEP_SECONDS
    )


def check(
    repo: Path,
    number: int,
    steps: Sequence[tuple[str, str, tuple[str, ...]]] = STEPS,
) -> str | None:
    """``None`` when the merged tree passes, else what went wrong."""
    fetched = git(repo, "fetch", "-q", "origin", "main", f"pull/{number}/head")
    if fetched.returncode != 0:
        return f"could not fetch pull request {number}: {fetched.stderr.strip()}"
    # FETCH_HEAD lists both: main first, as asked.
    main, head = (
        line.split("\t", 1)[0]
        for line in (repo / git(repo, "rev-parse", "--git-path", "FETCH_HEAD").stdout.strip())
        .read_text()
        .splitlines()
    )
    with tempfile.TemporaryDirectory() as folder:
        tree = Path(folder) / "merged"
        added = git(repo, "worktree", "add", "-q", "--detach", str(tree), main)
        if added.returncode != 0:
            return f"could not make a folder to merge in: {added.stderr.strip()}"
        try:
            merged = git(
                tree,
                "-c",
                "user.name=check",
                "-c",
                "user.email=check@localhost",
                "-c",
                "commit.gpgsign=false",
                "merge",
                "-q",
                "--no-edit",
                head,
            )
            if merged.returncode != 0:
                files = git(tree, "diff", "--name-only", "--diff-filter=U").stdout.split()
                return "it conflicts with main in: " + (", ".join(files) or merged.stderr)
            for name, where, command in steps:
                print(f"== {name}", flush=True)
                try:
                    done = subprocess.run(command, cwd=tree / where, timeout=STEP_SECONDS)
                except subprocess.TimeoutExpired:
                    return f"{name}: still running after {STEP_SECONDS} seconds"
                if done.returncode != 0:
                    return f"{name}: failed"
        finally:
            git(repo, "worktree", "remove", "--force", str(tree))
    return None


def main(argv: list[str]) -> int:
    if len(argv) != 1 or not argv[0].isdigit():
        print("usage: check_merged.py PULL_REQUEST_NUMBER", file=sys.stderr)
        return 2
    wrong = check(Path(__file__).resolve().parents[2], int(argv[0]))
    print(f"NOT OK: {wrong}" if wrong else "OK: it passes merged with today's main.")
    return 1 if wrong else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
