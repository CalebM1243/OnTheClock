"""Which open pull requests merge together without a conflict?

    python3 .github/scripts/merge_together.py              every open pull request
    python3 .github/scripts/merge_together.py --with 2250  what that one clashes with

It tries each against main and every two against each other with ``git merge-tree``, which
touches no working copy, and prints the largest groups it finds that can be joined one after
another. It writes nothing to GitHub. It needs Git 2.38 or later and the full history; a
``GH_TOKEN`` or ``GITHUB_TOKEN``, if set, raises GitHub's limit on how often it may be asked.
No conflict in the text is not the same as working together: see check_merged.py.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import urllib.error
import urllib.request
from collections import Counter
from collections.abc import Callable, Mapping, Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from itertools import combinations
from pathlib import Path, PurePosixPath

GENERATED = ("clients/api/*.json", "clients/src/core/api.gen.ts")
"""Made again by a command, so a conflict in one of them is no clash."""
REFS = "refs/merge-together"
NEEDS_GIT = (2, 38)
GIT_SECONDS = 600
ASK_SECONDS = 30
PAGES_AT_MOST = 20
GROUPS = 3
SEEDS = 40
LAST_LINE = (
    "No conflict in the text is not the same as working together: run "
    "check_merged.py and the checks."
)


class Stop(Exception):
    """A plain sentence for the person, and no traceback."""


@dataclass(frozen=True)
class Pull:
    number: int
    draft: bool
    title: str


@dataclass(frozen=True)
class Found:
    alone: Mapping[int, frozenset[str]]
    """Pull requests that don't merge into main, and in which files."""
    clashes: Mapping[tuple[int, int], frozenset[str]]
    """Every two of the others that conflict, and in which files."""
    groups: Sequence[tuple[bool, Sequence[int]]]
    """(of drafts, numbers in the order they were merged)."""


def git(repo: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", "-c", "core.quotepath=false", *args],
        cwd=repo,
        capture_output=True,
        text=True,
        timeout=GIT_SECONDS,
    )


def must(repo: Path, *args: str) -> str:
    done = git(repo, *args)
    if done.returncode != 0:
        raise Stop(f"git {args[0]} failed: {done.stderr.strip()}")
    return done.stdout


def check_git(repo: Path) -> None:
    said = re.search(r"(\d+)\.(\d+)", must(repo, "version"))
    if said is None or (int(said[1]), int(said[2])) < NEEDS_GIT:
        raise Stop("This needs Git 2.38 or later; yours is older.")
    if must(repo, "rev-parse", "--is-shallow-repository").strip() == "true":
        raise Stop("This copy has only part of the history. Run: git fetch --unshallow")


def open_pulls(repo: Path) -> list[Pull]:
    """The open pull requests of the repository ``origin`` points at, page by page."""
    url = must(repo, "remote", "get-url", "origin").strip()
    named = re.search(r"[:/]([\w.-]+)/([\w.-]+?)(?:\.git)?/?$", url)
    if named is None:
        raise Stop(f"Can't tell the GitHub repository from origin ({url}).")
    token = os.environ.get("GH_TOKEN") or os.environ.get("GITHUB_TOKEN")
    headers = {"Accept": "application/vnd.github+json", "User-Agent": "merge-together"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    pulls: list[Pull] = []
    for page in range(1, PAGES_AT_MOST + 1):
        address = (
            f"https://api.github.com/repos/{named[1]}/{named[2]}/pulls"
            f"?state=open&per_page=100&page={page}"
        )
        try:
            request = urllib.request.Request(address, headers=headers)
            with urllib.request.urlopen(request, timeout=ASK_SECONDS) as answer:
                found = json.load(answer)
        except (urllib.error.URLError, TimeoutError, ValueError) as exc:
            raise Stop(f"GitHub didn't give the list of pull requests: {exc}") from exc
        pulls += [Pull(p["number"], bool(p["draft"]), p["title"]) for p in found]
        if len(found) < 100:
            break
    return pulls


def is_made(file: str) -> bool:
    return any(PurePosixPath(file).match(one) for one in GENERATED)


def try_merge(repo: Path, ours: str, theirs: str) -> tuple[str, frozenset[str]]:
    """The merged tree, and the files that conflict in it (made ones left out)."""
    done = git(repo, "merge-tree", "--write-tree", "--name-only", "--no-messages", ours, theirs)
    if done.returncode not in (0, 1):
        raise Stop(f"git merge-tree failed: {done.stderr.strip()}")
    tree, *files = done.stdout.splitlines()
    return tree, frozenset(f for f in files if f and not is_made(f))


def joined(repo: Path, tree: str, ours: str, theirs: str) -> str:
    """A commit of a merged tree, on no branch, to merge the next one into."""
    return must(
        repo,
        "-c",
        "user.name=check",
        "-c",
        "user.email=check@localhost",
        "-c",
        "commit.gpgsign=false",
        "commit-tree",
        tree,
        "-p",
        ours,
        "-p",
        theirs,
        "-m",
        "tried together",
    ).strip()


def biggest(numbers: Sequence[int], clashes: Mapping[tuple[int, int], object]) -> list[int]:
    """A large set in which no two clash: built greedily from several starts, the best kept."""
    fits = {
        n: {m for m in numbers if m != n and (min(n, m), max(n, m)) not in clashes} for n in numbers
    }
    best: list[int] = []
    for seed in sorted(numbers, key=lambda n: (-len(fits[n]), n))[:SEEDS]:
        group, left = [seed], set(fits[seed])
        while left:
            pick = max(left, key=lambda n: (len(fits[n] & left), -n))
            group.append(pick)
            left &= fits[pick]
        if len(group) > len(best):
            best = group
    return sorted(best)


def in_turn(repo: Path, main: str, numbers: Sequence[int], head: Callable[[int], str]) -> list[int]:
    """Those of ``numbers`` that merge one after another: two that fit don't prove ten do."""
    at, merged = main, []
    for number in numbers:
        tree, files = try_merge(repo, at, head(number))
        if not files:
            at = joined(repo, tree, at, head(number))
            merged.append(number)
    return merged


def groups_of(
    repo: Path,
    main: str,
    numbers: Sequence[int],
    clashes: Mapping[tuple[int, int], object],
    head: Callable[[int], str],
) -> list[list[int]]:
    left, groups = list(numbers), []
    while left and len(groups) < GROUPS:
        group = in_turn(repo, main, biggest(left, clashes), head)
        if len(group) < 2:
            break
        groups.append(group)
        left = [n for n in left if n not in group]
    return groups


def examine(repo: Path, pulls: Sequence[Pull], refs: str) -> Found:
    """Fetch every head into ``refs``, try each against main and every two together."""
    wanted = [f"+refs/pull/{p.number}/head:{refs}/{p.number}" for p in pulls]
    must(repo, "fetch", "-q", "--no-tags", "origin", f"+refs/heads/main:{refs}/main", *wanted)
    main = must(repo, "rev-parse", f"{refs}/main").strip()

    def head(number: int) -> str:
        return f"{refs}/{number}"

    alone: dict[int, frozenset[str]] = {}
    on_main: dict[int, str] = {}
    pool = ThreadPoolExecutor(max_workers=os.cpu_count() or 4)
    try:
        tried = pool.map(lambda p: try_merge(repo, main, head(p.number)), pulls)
        for pull, (tree, files) in zip(pulls, tried):
            if files:
                alone[pull.number] = files
            else:
                on_main[pull.number] = joined(repo, tree, main, head(pull.number))
        pairs = list(combinations(sorted(on_main), 2))
        # Each against main-with-the-other, so what main changed since isn't counted.
        both = pool.map(lambda two: try_merge(repo, on_main[two[0]], head(two[1]))[1], pairs)
        clashes = {pair: files for pair, files in zip(pairs, both) if files}
    finally:
        pool.shutdown(cancel_futures=True)
    groups = [
        (draft, group)
        for draft in (False, True)
        for group in groups_of(
            repo,
            main,
            [p.number for p in pulls if p.draft == draft and p.number in on_main],
            clashes,
            head,
        )
    ]
    return Found(alone, clashes, groups)


def forget(repo: Path, refs: str) -> None:
    for ref in git(repo, "for-each-ref", "--format=%(refname)", refs).stdout.split():
        git(repo, "update-ref", "-d", ref)


def report(found: Found, pulls: Sequence[Pull], only: int | None = None) -> str:
    title = {p.number: p.title for p in pulls}
    lines: list[str] = []
    if only is not None:
        lines += one(found, only, title)
    else:
        lines.append(f"{len(pulls)} open, {len(found.alone)} don't merge into main:")
        lines += [f"  #{n}: {', '.join(sorted(f))}" for n, f in sorted(found.alone.items())]
        for draft, group in found.groups:
            kind = "drafts" if draft else "ready ones"
            lines.append(f"\n{len(group)} {kind} that join one after another:")
            lines.append("  " + " ".join(f"#{n}" for n in group))
        lines.append(f"\n{len(found.clashes)} pairs clash. The files behind most of them:")
        files = Counter(f for names in found.clashes.values() for f in names)
        lines += [f"  {count:5}  {name}" for name, count in files.most_common(10)]
    return "\n".join([*lines, "", LAST_LINE])


def one(found: Found, number: int, title: Mapping[int, str]) -> list[str]:
    if number not in title:
        return [f"#{number} is not an open pull request."]
    if number in found.alone:
        files = ", ".join(sorted(found.alone[number]))
        return [f"#{number} doesn't merge into main: {files}"]
    others = [
        (pair[1] if pair[0] == number else pair[0], files)
        for pair, files in found.clashes.items()
        if number in pair
    ]
    lines = [f"#{number} clashes with {len(others)}:"]
    for other, files in sorted(others):
        lines.append(f"  #{other} {title[other]}: {', '.join(sorted(files))}")
    return lines


def run(repo: Path, pulls: Sequence[Pull], only: int | None = None) -> str:
    refs = f"{REFS}/{os.getpid()}"
    try:
        return report(examine(repo, pulls, refs), pulls, only)
    finally:
        forget(repo, refs)


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description="Which open pull requests merge together?")
    parser.add_argument("--with", dest="only", type=int, metavar="NUMBER")
    args = parser.parse_args(argv)
    repo = Path(__file__).resolve().parents[2]
    try:
        check_git(repo)
        print(run(repo, open_pulls(repo), args.only))
    except Stop as stop:
        print(stop, file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        return 130
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
