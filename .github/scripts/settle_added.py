"""During a merge: settle the conflicts where both sides only added lines to a list.

    python3 .github/scripts/settle_added.py          # in the folder with the merge

Two pull requests that each add a route, a page or a name to the same list conflict in git,
though nothing was changed. For the files in :data:`LISTS`, and only where the lines both
started from are empty at every conflict of the file, both sides' lines are kept, main's
first. The result must then pass: it reads (``ast`` for Python, Prettier for the pages), it
is in our format, every line either side added is in it, once for each side that added it, and no added text was glued
into another. A file that fails is put back with its conflicts. ``merge=union`` in git does
none of these checks, and left broken files when tried.

It writes only in the working folder: no ``git add``, commit or push.
"""

from __future__ import annotations

import ast
import re
import subprocess
import sys
import tempfile
from collections import Counter
from collections.abc import Callable
from pathlib import Path, PurePosixPath

#: Files that are lists, where the order of two new entries doesn't matter. Never a file
#: with a count in it (clients/tests/site-pages.test.ts): both sides raise the same number.
LISTS = (
    "backend/src/ontheclock/main.py",
    "backend/src/ontheclock/problems/names.py",
    "backend/src/ontheclock/usage/features.py",
    "clients/src/league/more-pages.ts",
    "clients/src/league/more-styles.ts",
    "clients/src/site/SignInGate.tsx",
    "clients/src/site/first-screen.tsx",
    "clients/src/site/problem-from.ts",
    "clients/tests/e2e/screens.mjs",
)
#: Written by the server: made again, never merged. ``api.gen.ts`` is made from them and is
#: not committed.
MADE = ("clients/api/*.json",)
MARKER = 13
#: A line that names something: a text in quotes, an import, a router let in.
ENTRY = re.compile(r"""["'`]|^(import|from) |include_router""")
SECONDS = 600

#: Brings the file into our format in place; raises ``ValueError`` when it can't be read.
Tidy = Callable[[Path, str], None]


def _run(command: tuple[str, ...], cwd: Path) -> None:
    try:
        done = subprocess.run(command, cwd=cwd, capture_output=True, timeout=SECONDS)
    except (OSError, subprocess.TimeoutExpired) as error:
        raise ValueError(f"{command[0]} did not run: {error}") from error
    if done.returncode != 0:
        words = (done.stdout + done.stderr).decode("utf-8", "replace").strip()
        raise ValueError(f"{' '.join(command[:4])} failed: {words[-300:]}")


def tidy(repo: Path, name: str) -> None:
    path = str(repo / name)
    if name.endswith(".py"):
        ruff = ("uv", "run", "--no-sync", "ruff")
        _run((*ruff, "check", "--select", "I", "--fix", path), repo / "backend")
        _run((*ruff, "format", path), repo / "backend")
    else:
        _run(("npx", "--no-install", "prettier", "--write", path), repo / "clients")


def git(repo: Path, *args: str) -> subprocess.CompletedProcess[bytes]:
    return subprocess.run(["git", *args], cwd=repo, capture_output=True, timeout=SECONDS)


def unmerged(repo: Path) -> list[str]:
    done = git(repo, "diff", "--name-only", "--diff-filter=U", "-z")
    done.check_returncode()
    return [n for n in done.stdout.decode("utf-8", "surrogateescape").split("\0") if n]


def main_is_theirs(repo: Path) -> bool:
    """Merging main into a branch: then "theirs" is main and goes first."""
    return git(repo, "merge-base", "--is-ancestor", "MERGE_HEAD", "origin/main").returncode == 0


def both_added(base: bytes, first: bytes, second: bytes) -> str | None:
    """The merged text with both sides' lines, or ``None`` if a conflict changed something."""
    with tempfile.TemporaryDirectory() as folder:
        files = []
        for side, data in (("first", first), ("base", base), ("second", second)):
            file = Path(folder) / side
            file.write_bytes(data)
            files.append(str(file))
        done = subprocess.run(
            ["git", "merge-file", "-p", "--diff3", f"--marker-size={MARKER}", *files],
            capture_output=True,
            timeout=SECONDS,
        )
    if done.returncode < 0 or done.returncode > 127:
        return None
    kept: list[str] = []
    part = ""
    for line in done.stdout.decode("utf-8", "surrogateescape").splitlines(keepends=True):
        if line.startswith("<" * MARKER):
            part = "first"
        elif part and line.startswith("|" * MARKER):
            part = "base"
        elif part and line.startswith("=" * MARKER):
            part = "second"
        elif part and line.startswith(">" * MARKER):
            part = ""
        elif part == "base":
            return None
        else:
            kept.append(line)
    return "".join(kept)


def _words(text: str) -> Counter[str]:
    """The lines that say something; a lone bracket is in every file many times."""
    return Counter(line.strip() for line in text.splitlines() if re.search(r"\w", line))


def _strings(text: str) -> Counter[str]:
    return Counter(
        node.value
        for node in ast.walk(ast.parse(text))
        if isinstance(node, ast.Constant) and isinstance(node.value, str)
    )


def wrong(name: str, base: str, first: str, second: str, result: str) -> str | None:
    """Why ``result`` may not be kept, or ``None``."""
    was, one, two, now = map(_words, (base, first, second, result))
    add_one, add_two = one - was, two - was
    for line in add_one & add_two:
        # Code like "if x is None:" may well be in both new blocks; an entry may not.
        if ENTRY.search(line):
            return f"both sides added the entry {line!r}"
    for line, count in (add_one + add_two).items():
        if now[line] != was[line] + count:
            return f"an added line is not in it once: {line!r}"
    if name.endswith(".py"):
        have = _strings(result)
        added = (_strings(first) - _strings(base)) | (_strings(second) - _strings(base))
        if lost := added - have:
            return f"an added text was glued or lost: {next(iter(lost))!r}"
    return None


def settle(repo: Path, name: str, theirs_first: bool, format_it: Tidy) -> str | None:
    """Settle one file in place. ``None`` when done, else why it waits for a person."""
    stages = [git(repo, "show", f":{stage}:{name}") for stage in (1, 2, 3)]
    if any(stage.returncode != 0 for stage in stages):
        return "one side added, moved or removed the whole file"
    base, ours, theirs = (stage.stdout for stage in stages)
    first, second = (theirs, ours) if theirs_first else (ours, theirs)
    merged = both_added(base, first, second)
    if merged is None:
        return "a conflict changes lines that were there"
    path = repo / name
    conflicted = path.read_bytes()
    reason: str | None
    try:
        path.write_bytes(merged.encode("utf-8", "surrogateescape"))
        if name.endswith(".py"):
            ast.parse(merged)
        format_it(repo, name)
        texts = [side.decode("utf-8", "surrogateescape") for side in (base, first, second)]
        reason = wrong(name, *texts, path.read_text("utf-8", "surrogateescape"))
    except (SyntaxError, ValueError) as error:
        reason = f"it can't be read: {error}"
    if reason is not None:
        path.write_bytes(conflicted)
    return reason


def make_answers(repo: Path) -> None:
    """``clients/api/`` again from the merged server, and the types from it."""
    _run(
        (
            "uv",
            "run",
            "--no-sync",
            "python",
            "../clients/scripts/dump_openapi.py",
            "../clients/api",
        ),
        repo / "backend",
    )
    _run(("npm", "run", "gen:api"), repo / "clients")


def is_made(name: str) -> bool:
    return any(PurePosixPath(name).match(one) for one in MADE)


def main(
    argv: list[str],
    repo: Path | None = None,
    format_it: Tidy = tidy,
    remake: Callable[[Path], None] = make_answers,
) -> int:
    if argv:
        print("usage: settle_added.py (in the folder with the merge)", file=sys.stderr)
        return 2
    if repo is None:
        repo = Path(git(Path.cwd(), "rev-parse", "--show-toplevel").stdout.decode().strip())
    files = unmerged(repo)
    if not files:
        print("Nothing is in conflict.")
        return 0
    theirs_first = main_is_theirs(repo)
    settled: list[str] = []
    waiting: list[tuple[str, str]] = []
    for name in files:
        if is_made(name):
            continue
        if name not in LISTS:
            waiting.append((name, "not a list file"))
        elif reason := settle(repo, name, theirs_first, format_it):
            waiting.append((name, reason))
        else:
            settled.append(name)
    for name in (n for n in files if is_made(n)):
        if waiting:
            waiting.append((name, "made again when nothing else is left"))
    if not waiting and any(is_made(n) for n in files):
        try:
            remake(repo)
            settled += [n for n in files if is_made(n)]
        except ValueError as error:
            waiting += [(n, str(error)) for n in files if is_made(n)]
    for name in settled:
        print(f"settled  {name}")
    for name, reason in waiting:
        print(f"WAITS    {name}: {reason}")
    if settled:
        print(
            "Run python3 .github/scripts/before_push.py --all (the guard tests find an entry "
            "added twice in other words), then git add and commit."
        )
    return 1 if waiting else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
