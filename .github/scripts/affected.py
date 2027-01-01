"""Says whether a pull request's changes can affect a CI job.

    python3 .github/scripts/affected.py JOB    # writes run=true|false to $GITHUB_OUTPUT

A job that cannot be affected still starts and passes, but skips its slow steps, so it
holds a runner for seconds instead of minutes. The repository is checked out with
``fetch-depth: 2``: on a pull request that is GitHub's merge commit, and its first parent
is main, so the diff between them is what the pull request would change.

The rules list what a job does NOT depend on, so a new or unknown file runs every job.
Anything that is not a pull request (main, which the deploy follows), and anything this
script cannot work out, runs.

A draft pull request also skips the slow jobs (:data:`NOT_ON_DRAFTS`). GitHub cannot
merge a draft, and marking it ready runs them; the combined branch of a batch merge is
opened ready. So everything still runs before anything reaches main.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys


def _under(*folders: str) -> str:
    return "|".join(re.escape(folder) + "/.*" for folder in folders)


# The docs a backend test reads, so a change to one runs the backend tests.
_TESTED_DOCS = (
    r"docs/(ARCHITECTURE|SCOREBOARD|STRATEGIES|IN_SEASON_TEST_2026|DATA_MAP"
    r"|PRESEASON_TEST_2027)\.md"
    r"|docs/news-test-2026/.*"
)

# Pages and their tests. The chaos drivers (clients/tests/chaos) import none of them.
_PAGES = (
    r"clients/scripts/page-weight(\.json|-raises/.*)|"
    r"clients/src/(account|board|cheatsheet|dashboard|demo|dynasty|getext|keepers"
    r"|league|player|practice|rewind|scouting|site|stats|strategies|ui)/.*"
    r"|clients/tests/((e2e|season|sleeper-live|espn-live)/.*|[^/]*)"
)


# job: (files it does not depend on, exceptions to that)
RULES: dict[str, tuple[str, str | None]] = {
    # The extension, dashboard and demo, built and tested without the server. Their
    # tests read the shipped showcase numbers and the recorded ESPN league.
    "clients": (
        _under("backend"),
        # The extension page's test reads the Dockerfile (it must build and publish the zip).
        # The practice page's test reads the limits of the practice settings.
        _under("backend/src/ontheclock/showcase", "backend/tests/fixtures/espn")
        + "|"
        + re.escape("backend/Dockerfile")
        + "|"
        + re.escape("backend/src/ontheclock/api/web.py")
        + "|"
        # The front page's promises test reads the phone-alert league limit.
        + re.escape("backend/src/ontheclock/alerts_push/store.py")
        + "|"
        # This week's test reads the words of a lineup note from the server.
        + re.escape("backend/src/ontheclock/api/lineup.py")
        + "|"
        # The report page's test holds its page names to the server's.
        + re.escape("backend/src/ontheclock/problems/names.py")
        + "|"
        + re.escape("backend/src/ontheclock/practice/league.py")
        + "|"
        # The recap headline's test holds its sentences to the server's.
        + re.escape("backend/src/ontheclock/story/builtin.py")
        + "|"
        # how long a practice draft is kept, which the page says
        + re.escape("backend/src/ontheclock/practice/drafts.py")
        + "|"
        # The search description test reads the listing, the calculator's test the cases.
        + re.escape("backend/src/ontheclock/api/search.py")
        + "|"
        + re.escape("backend/tests/fixtures/guillotine_cases.json")
        + "|"
        # The steady page's test holds its words to the server's examples.
        + re.escape("backend/tests/fixtures/steady-examples.json"),
    ),
    # The same files, for the job that runs both in a real browser.
    "browser": (
        _under("backend"),
        _under("backend/src/ontheclock/showcase", "backend/tests/fixtures/espn"),
    ),
    # The short season in a browser (clients/tests/season). Only for what it looks at:
    # the League pages and the server code behind them, and itself. Unlike the other
    # jobs, a file it doesn't know does not run it.
    "season": (
        r".*",
        _under(
            "clients/src/league",
            "clients/tests/season",
            "backend/src/ontheclock/lineups",
            "backend/src/ontheclock/waivers",
            "backend/src/ontheclock/alerts_push",
            "backend/src/ontheclock/playoffodds",
        )
        + r"|backend/src/ontheclock/api/(lineup|waivers|playoffs|alerts)\.py"
        + r"|\.github/workflows/clients\.yml|\.github/scripts/affected\.py",
    ),
    # The ESPN League pages in a browser, against answers the server writes on the spot
    # (backend/tests/espn_e2e_league.py): the pages and the server alike. Like "season",
    # a file it doesn't know does not run it.
    "espn-pages": (
        r".*",
        _under("clients", "backend/src", "backend/tests/fixtures")
        + r"|backend/tests/[^/]+\.py|backend/(pyproject\.toml|uv\.lock)"
        + r"|\.github/workflows/clients\.yml"
        + r"|\.github/scripts/(affected\.py|install-browser\.sh)",
    ),
    # pytest without chaos and replay. It reads the extension's manifest (the sign-in
    # id), the privacy page (it must name all that is kept per account), the deploy
    # scripts (line endings), the table of name-search cases the panel's finder
    # shares with the server, and the site's colors (the missing page copies them).
    "backend-tests": (
        _under("clients", ".railway", "docs"),
        _TESTED_DOCS
        + "|"
        + re.escape("clients/src/extension/manifest.json")
        + "|"
        + re.escape("clients/src/dashboard/privacy/index.html")
        + "|"
        + re.escape("clients/tests/fixtures/name-search-cases.json")
        + "|"
        # A server test splits the description with the clients' script.
        + re.escape("clients/scripts/dump_openapi.py")
        + "|"
        # The limits of a manager's habit, which the Scouting rows share with the server.
        + re.escape("clients/tests/fixtures/habit-limits.json")
        + "|"
        # The bracket page's test draws what the server test says it answers.
        + re.escape("clients/tests/fixtures/nfl-playoffs.json")
        + "|"
        # So does the page of a past year's draft.
        + re.escape("clients/tests/fixtures/past-year-draft.json")
        + "|"
        + re.escape("clients/src/site/theme-init.js")
        + "|"
        # The server names the League page's pages from their own files.
        + r"clients/src/league/pages/[\w.-]+"
        + "|"
        # A listed page must be a page of the build: its folder's index.html.
        + r"clients/src/dashboard/[\w.-]+(?:/index\.html)?"
        + "|"
        + re.escape("clients/src/site/tokens.ts")
        + "|"
        # The broken-page test holds the server's error types to the clients'.
        + re.escape("clients/src/core/reports.ts")
        + "|"
        # The live Sunday load test reads at the page's own pace.
        + r"clients/src/league/(live-pace\.ts|keep-current\.tsx)",
    ),
    # The real drafts in backend/tests, through the Python server and nothing else.
    "replay": (
        _under("clients", "deploy", ".railway", "docs") + r"|\.dockerignore",
        None,
    ),
    # The same without the tests, which it does not import.
    "sanity": (
        _under("clients", "deploy", ".railway", "backend/tests", "docs")
        + r"|\.dockerignore",
        None,
    ),
    # The real server against the extension's channel client, built from clients/.
    "chaos": (
        _under("deploy", ".railway", "docs") + r"|\.dockerignore|" + _PAGES,
        None,
    ),
    # The image (backend/ and the dashboard from clients/; .dockerignore leaves
    # backend/tests out) and its smoke test.
    "docker": (
        _under("deploy", ".railway", "backend/tests", "docs"),
        # The Dockerfile copies the bundle into the image.
        _under("deploy/bundle") + "|" + re.escape("deploy/smoke-test.sh"),
    ),
}


# The jobs a draft leaves to the ready run: 15 of a full run's 25 runner-minutes.
NOT_ON_DRAFTS = frozenset(
    {"browser", "espn-pages", "season", "replay", "sanity", "chaos", "docker"}
)


def is_draft() -> bool:
    """From the event GitHub ran the job for; unreadable counts as not a draft."""
    try:
        with open(os.environ["GITHUB_EVENT_PATH"], encoding="utf-8") as handle:
            return json.load(handle)["pull_request"]["draft"] is True
    except (OSError, ValueError, KeyError, TypeError):
        return False


def affected(job: str, files: list[str]) -> bool:
    ignored, kept = RULES[job]
    if not files:
        return True
    return any(
        not re.fullmatch(ignored, name) or bool(kept and re.fullmatch(kept, name))
        for name in files
    )


def changed_files() -> list[str]:
    """What the merge commit checked out changes against main."""

    def git(*args: str) -> str:
        done = subprocess.run(
            ["git", *args], capture_output=True, check=True, timeout=60
        )
        return done.stdout.decode("utf-8", "surrogateescape")

    git("rev-parse", "--verify", "HEAD^2")  # only a merge commit has main as HEAD^1
    # --no-renames: a file moved away is listed under its old name too.
    return [
        n
        for n in git(
            "diff", "--name-only", "--no-renames", "-z", "HEAD^1", "HEAD"
        ).split("\0")
        if n
    ]


def main(argv: list[str]) -> int:
    if len(argv) != 1 or argv[0] not in RULES:
        print(f"usage: affected.py {'|'.join(RULES)}", file=sys.stderr)
        return 2
    job = argv[0]
    run = True
    why = f"this pull request changes nothing the '{job}' job depends on"
    if os.environ.get("GITHUB_EVENT_NAME") == "pull_request":
        if job in NOT_ON_DRAFTS and is_draft():
            run, why = False, f"'{job}' waits until the pull request is marked ready"
        else:
            try:
                run = affected(job, changed_files())
            except (OSError, subprocess.SubprocessError) as error:
                print(f"::warning::Cannot list what changed, so the job runs: {error}")
    if not run:
        print(f"::notice::Skipped: {why}.")
    line = f"run={'true' if run else 'false'}"
    print(line)
    if output := os.environ.get("GITHUB_OUTPUT"):
        with open(output, "a", encoding="utf-8") as handle:
            handle.write(line + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
