"""Check the repository's Markdown docs against the repository itself.

    python .github/scripts/check_docs.py            # links and paths (standard library only)
    uv run --project backend python .github/scripts/check_docs.py --backend
                                                    # also commands and server paths

Fails (exit 1) on:

* a relative link to a file that doesn't exist, or to a heading anchor the target
  doesn't have (GitHub's anchor rules);
* a path in backticks, such as `backend/src/ontheclock/cli.py`, that names a repository
  file or folder that doesn't exist;
* a doc in docs/ that the docs index, docs/README.md, doesn't link;
* with --backend (needs the backend installed): an `ontheclock` command whose
  subcommands or --options the real command-line parser doesn't have, and a server
  path (`/api/v1/...`, `/auth/...`, `/app/...`, `/healthz`) that the real app, with
  every optional route switched on, doesn't serve, and a server setting
  (`ONTHECLOCK_...`) missing from backend/README.md's Configuration table.

Data paths (`data/...`), web links and anything with a placeholder (`<draft_id>`, `...`)
are not checked. A line can opt out with an HTML comment: <!-- docs-check: skip -->.
"""

from __future__ import annotations

import argparse
import contextlib
import re
import subprocess
import sys
import unicodedata
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SKIP_MARK = "docs-check: skip"
TOP_DIRS = ("backend/", "clients/", "deploy/", "docs/", ".github/", ".railway/")
FILE_EXT = re.compile(
    r"\.(py|ts|tsx|mjs|js|md|yml|yaml|ps1|sh|toml|json|html|css|vbs|lock|cfg|ini|txt)$"
)
LINK = re.compile(r"(?<!!)\[[^\]]*\]\(([^)\s]+)(?:\s+\"[^\"]*\")?\)|!\[[^\]]*\]\(([^)\s]+)\)")
CODE_SPAN = re.compile(r"`([^`\n]+)`")
HEADING = re.compile(r"^(#{1,6})\s+(.*?)\s*#*\s*$")
HTML_ANCHOR = re.compile(r"<a\s+(?:name|id)=\"([^\"]+)\"")


def markdown_files() -> list[Path]:
    out = subprocess.run(
        ["git", "ls-files", "--cached", "--others", "--exclude-standard", "*.md"],  # noqa: S607
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=True,
    ).stdout.split()
    return [ROOT / p for p in out]


def slug(text: str) -> str:
    """GitHub's heading anchor: lower case, drop punctuation, spaces to hyphens."""
    text = re.sub(r"`|\*\*|__", "", text)
    text = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", text)  # link text only
    text = re.sub(r"<[^>]+>", "", text)
    text = text.strip().lower()
    kept = []
    for ch in text:
        cat = unicodedata.category(ch)
        if ch in "-_ " or cat[0] in "LN":
            kept.append(ch)
    return "".join(kept).replace(" ", "-")


def prose_lines(path: Path) -> list[tuple[int, str, bool]]:
    """(line number, text, inside a fenced code block) for every line."""
    rows = []
    fence = None
    for n, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        stripped = line.lstrip()
        if fence is None and (stripped.startswith("```") or stripped.startswith("~~~")):
            fence = stripped[:3]
            rows.append((n, line, True))
            continue
        if fence is not None and stripped.startswith(fence):
            fence = None
            rows.append((n, line, True))
            continue
        rows.append((n, line, fence is not None))
    return rows


_anchor_cache: dict[Path, set[str]] = {}


def anchors(path: Path) -> set[str]:
    if path in _anchor_cache:
        return _anchor_cache[path]
    seen: dict[str, int] = {}
    found: set[str] = set()
    for _, line, in_code in prose_lines(path):
        if in_code:
            continue
        found.update(HTML_ANCHOR.findall(line))
        m = HEADING.match(line)
        if not m:
            continue
        base = slug(m.group(2))
        count = seen.get(base, 0)
        seen[base] = count + 1
        found.add(base if count == 0 else f"{base}-{count}")
    _anchor_cache[path] = found
    return found


def check_link(md: Path, target: str) -> str | None:
    if re.match(r"^[a-z][a-z0-9+.-]*:", target, re.I) or target.startswith("//"):
        return None  # web, mail and other schemes
    path_part, _, frag = target.partition("#")
    dest = md if not path_part else (md.parent / path_part).resolve()
    if path_part.startswith("/"):
        dest = (ROOT / path_part.lstrip("/")).resolve()
    if not dest.exists():
        return f"link to missing {path_part}"
    if frag and dest.suffix == ".md" and frag.lower() not in anchors(dest):
        return f"link to missing heading #{frag} in {dest.relative_to(ROOT)}"
    return None


def path_candidates(md: Path, token: str) -> list[Path] | None:
    """Where a backticked path could live, or None when it isn't a repository path."""
    token = token.strip().lstrip("\"'(").rstrip("\"').,;:")
    if re.match(r"^(\.\\)?(backend|clients|deploy|docs)\\", token):
        token = token.removeprefix(".\\").replace("\\", "/")  # .\deploy\x.ps1 on Windows
    token = token.removeprefix("./")
    token = re.sub(r":\d+(-\d+)?$", "", token)  # file.py:120
    if " " in token or any(c in token for c in "<>{}$*?|~[]=\"'") or "..." in token:
        return None
    if token.startswith(("http", "data/", "/", "~", "C:", "%")) or "\\" in token:
        return None
    if any(d in token for d in ("dist/", "node_modules/", ".venv")):  # not in git
        return None
    if token.startswith(TOP_DIRS):
        return [ROOT / token]
    if "/" in token and FILE_EXT.search(token):
        return [
            md.parent / token,
            ROOT / token,
            ROOT / "backend" / token,
            ROOT / "backend/src" / token,
            ROOT / "backend/src/ontheclock" / token,
            ROOT / "backend/src/ontheclock/adapters" / token,
            ROOT / "clients" / token,
            ROOT / "clients/src" / token,
            ROOT / "clients/src/dashboard" / token,
        ]
    return None


def check_paths_and_links() -> list[str]:
    problems = []
    for md in markdown_files():
        rel = md.relative_to(ROOT)
        for n, line, in_code in prose_lines(md):
            if SKIP_MARK in line:
                continue
            if not in_code:
                for m in LINK.finditer(line):
                    target = m.group(1) or m.group(2)
                    err = check_link(md, target)
                    if err:
                        problems.append(f"{rel}:{n}: {err}")
            # In prose, code spans; in a code block, words that start at a top folder.
            if in_code:
                spans = [
                    w
                    for w in line.split()
                    if w.strip("\"'(")
                    .lstrip(".\\/")
                    .startswith(("backend", "clients", "deploy", "docs/", ".github"))
                    and ("/" in w or "\\" in w)
                ]
            else:
                spans = CODE_SPAN.findall(line)
            for token in spans:
                cands = path_candidates(md, token)
                if cands and not any(c.exists() for c in cands):
                    problems.append(f"{rel}:{n}: no such path `{token}`")
    return problems


def check_index() -> list[str]:
    """docs/README.md, the index, links every other doc in docs/."""
    index = ROOT / "docs/README.md"
    if not index.exists():
        return ["docs/README.md: the docs index is missing"]
    linked = set()
    for _, line, in_code in prose_lines(index):
        if in_code:
            continue
        for m in LINK.finditer(line):
            target = (m.group(1) or m.group(2)).partition("#")[0]
            if target:
                linked.add((index.parent / target).resolve())
    return [
        f"docs/README.md: add a line for {doc.relative_to(ROOT)} to the docs index"
        for doc in sorted((ROOT / "docs").glob("*.md"))
        if doc != index and doc.resolve() not in linked
    ]


# --- commands -------------------------------------------------------------------------

# At the start of a code line or a code span, after an optional prompt, `uv run` or path.
COMMAND = re.compile(
    r"^\s*(?:\$\s+|PS>\s*)?(?:uv run\s+)?(?:\S*[\\/])?ontheclock(?:\.exe)?\s+(.+)$"
)
IN_CODE = re.compile(r"(?:^|(?<=[\s(]))(?:uv run\s+)?(?:[^\s(]*[\\/])?ontheclock(?:\.exe)?\s+(.+)$")
STOP = {"|", ">", ">>", "#", ";", "&&", "||", "2>&1", "or", "and"}


def _subparsers(parser: argparse.ArgumentParser) -> dict[str, argparse.ArgumentParser]:
    for action in parser._actions:
        if isinstance(action, argparse._SubParsersAction):
            return dict(action.choices)
    return {}


def _options(parser: argparse.ArgumentParser) -> set[str]:
    return {s for a in parser._actions for s in a.option_strings}


def check_command(root: argparse.ArgumentParser, words: list[str]) -> str | None:
    parser = root
    for word in words:
        if word in STOP or word.startswith("#"):
            break
        if any(c in word for c in "<[]{}…") or "..." in word:
            if not word.startswith("-"):
                subs = _subparsers(parser)
                if subs and "|" in word.strip("<>[]"):
                    continue
            continue
        if word.startswith("-"):
            flag = word.split("=", 1)[0]
            if flag in ("-h", "--help", "-v", "--verbose"):
                continue
            if flag not in _options(parser):
                return f"`{flag}` is not an option of `{parser.prog}`"
            continue
        subs = _subparsers(parser)
        if not subs:
            continue  # a positional value
        if "|" in word:
            missing = [w for w in word.split("|") if w and w not in subs]
            if missing:
                return f"`{parser.prog}` has no subcommand {', '.join(missing)}"
            # can't follow every branch; stop here
            return None
        if word not in subs:
            # only an error where a subcommand is required next
            return f"`{parser.prog}` has no subcommand `{word}`"
        parser = subs[word]
    return None


def check_commands() -> list[str]:
    sys.path.insert(0, str(ROOT / "backend/src"))
    from ontheclock import cli

    captured: dict[str, argparse.ArgumentParser] = {}
    real_parse = argparse.ArgumentParser.parse_args

    def grab(self: argparse.ArgumentParser, *a: object, **k: object) -> object:
        captured["root"] = self
        raise SystemExit(0)

    argparse.ArgumentParser.parse_args = grab  # type: ignore[method-assign]
    try:
        with contextlib.suppress(SystemExit):
            cli.main(["--help"])
    finally:
        argparse.ArgumentParser.parse_args = real_parse  # type: ignore[method-assign]
    root = captured["root"]

    problems = []
    checked = 0
    for md in markdown_files():
        rel = md.relative_to(ROOT)
        for n, line, in_code in prose_lines(md):
            if SKIP_MARK in line:
                continue
            if in_code:  # anywhere on the line, comments left out
                code = re.split(r"\s#", line, maxsplit=1)[0]
                found = [m.group(1) for m in IN_CODE.finditer(code)]
            else:
                found = [m.group(1) for t in CODE_SPAN.findall(line) if (m := COMMAND.match(t))]
            for rest in found:
                checked += 1
                err = check_command(root, rest.split())
                if err:
                    problems.append(f"{rel}:{n}: {err}")
    print(f"{checked} ontheclock commands checked.")
    return problems


# --- server paths ---------------------------------------------------------------------

ROUTE = re.compile(r"(?<![\w.])(/(?:api/v\d+|auth|app|healthz)(?:/[^\s`'\"?#)*,;]*)?)")


def _app() -> object:
    """The real app with every optional route on (admin, accounts, models, captures, dashboard)."""
    import os
    import tempfile

    tmp = Path(tempfile.mkdtemp(prefix="docs-check-"))
    (tmp / "dash").mkdir()
    (tmp / "dash/index.html").write_text("<!doctype html>", encoding="utf-8")
    for d in ("models", "captures", "own_week"):
        (tmp / d).mkdir()
    os.environ.update(
        {
            "ONTHECLOCK_ACCOUNTS_DB": str(tmp / "accounts.sqlite3"),
            "ONTHECLOCK_ADMIN_TOKEN": "a" * 40,
            "ONTHECLOCK_MODELS_TOKEN": "b" * 40,
            "ONTHECLOCK_MODEL_UPLOADS": "true",
            "ONTHECLOCK_MODELS_DIR": str(tmp / "models"),
            "ONTHECLOCK_CAPTURES_DIR": str(tmp / "captures"),
            "ONTHECLOCK_OWN_WEEK_DIR": str(tmp / "own_week"),
            "ONTHECLOCK_DASHBOARD_DIR": str(tmp / "dash"),
        }
    )
    sys.path.insert(0, str(ROOT / "backend/src"))
    from ontheclock.config import get_settings
    from ontheclock.main import create_app

    get_settings.cache_clear()
    return create_app()


def expand(raw: str) -> list[str]:
    """`/api/v1/{sleeper,espn}/x/{id}` as the paths it names, placeholders as `1`."""
    m = re.search(r"\{([^}/]*[,|][^}/]*)\}", raw)
    if m:
        alts = re.split(r"[,|]", m.group(1))
        return [p for alt in alts for p in expand(raw.replace(m.group(0), alt, 1))]
    raw = re.sub(r"/(\.\.\.|…)$", "/", raw)  # `/auth/google/...`: the routes under it
    # placeholders: {id}, <id>, :id, ... and N stand for one segment
    path = re.sub(r"\{[^}/]*\}|<[^>/]*>|(?<=/):\w+|\.\.\.|…|(?<=/)N(?=/|$)", "1", raw)
    return [path.rstrip(".:")]


def check_routes() -> list[str]:
    from starlette.routing import Match

    app = _app()
    routes = app.router.routes  # type: ignore[attr-defined]

    def served(path: str) -> bool:
        for kind in ("http", "websocket"):
            scope = {
                "type": kind,
                "path": path,
                "method": "GET",
                "root_path": "",
                "headers": [],
                "query_string": b"",
            }
            for route in routes:
                if route.matches(scope)[0] is not Match.NONE:
                    return True
        return False

    paths = list(app.openapi()["paths"])  # type: ignore[attr-defined]
    paths += [r.path for r in routes if isinstance(getattr(r, "path", None), str)]
    templates = [re.sub(r"\{[^}]*\}", "1", p) for p in paths]

    def prefix(path: str) -> bool:
        """`/api/v1/espn/leagues/{league_id}/` names the routes under it."""
        return path.endswith("/") and any(t.startswith(path) for t in templates)

    problems = []
    checked = 0
    for md in markdown_files():
        rel = md.relative_to(ROOT)
        for n, line, _ in prose_lines(md):
            if SKIP_MARK in line:
                continue
            for m in ROUTE.finditer(line):
                raw = m.group(1)
                checked += 1
                if not all(served(p) or prefix(p) or served(p + "1") for p in expand(raw)):
                    problems.append(f"{rel}:{n}: the server serves no `{raw}`")
    print(f"{checked} server paths checked.")
    return problems


# --- settings ---------------------------------------------------------------------------


def check_settings() -> list[str]:
    """Every server setting has a row in backend/README.md's Configuration table."""
    sys.path.insert(0, str(ROOT / "backend/src"))
    from ontheclock.config import Settings

    readme = (ROOT / "backend/README.md").read_text(encoding="utf-8")
    return [
        f"backend/README.md: add `ONTHECLOCK_{name.upper()}` to the Configuration table"
        for name in Settings.model_fields
        if f"| `ONTHECLOCK_{name.upper()}` |" not in readme
    ]


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--backend", action="store_true", help="also check ontheclock commands")
    args = ap.parse_args()
    problems = check_paths_and_links() + check_index()
    if args.backend:
        problems += check_commands() + check_routes() + check_settings()
    for p in problems:
        print(p)
    files = len(markdown_files())
    if problems:
        print(f"\n{len(problems)} problem(s) in the docs ({files} Markdown files checked).")
        return 1
    print(f"Docs OK: {files} Markdown files checked.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
