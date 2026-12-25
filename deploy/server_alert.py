#!/usr/bin/env python3
"""Tells the owner when the live server is in trouble, through a GitHub issue (GitHub
emails the repository's watchers and shows it in its phone app; nothing is paid for).

    server_alert.py health URL       # .github/workflows/server-health.yml, every 15 min
    server_alert.py deploy failed RUN_URL   # .github/workflows/deploy.yml, on failure
    server_alert.py deploy ok RUN_URL       # .github/workflows/deploy.yml, after a deploy
    server_alert.py espn-mock failed|ok|skipped RUN_URL [PROBLEMS_FILE]
                                            # .github/workflows/espn-mock.yml, nightly
    server_alert.py sleeper-mock failed|ok|skipped RUN_URL [PROBLEMS_FILE]
                                            # .github/workflows/sleeper-mock.yml, nightly

``health`` asks the server's public /healthz (three tries over two minutes: a deploy
restarts it) and finds what is wrong: no answer, a status that isn't "ok", models that
aren't there, or the server's own alerts (``ontheclock.monitor``: errors logged, slow
advice). ``deploy`` reports a deploy that failed (or rolled back), or one that worked.
``espn-mock`` reports the nightly live ESPN mock draft (clients/tests/espn-live): a
failure opens the issue only when the last run that drafted failed too (ESPN's own page
is flaky now and then), a pass closes it, and a skipped night changes nothing.
``sleeper-mock`` does the same for the nightly live Sleeper check (clients/tests/sleeper-live).

Each kind of alert keeps ONE open issue (label ``server-alert``, ``deploy-alert``,
``espn-mock-alert`` or ``sleeper-mock-alert``):
opened when trouble starts, commented on only when what is wrong changes (so an outage
is a handful of emails, not one every 15 minutes), and closed with a comment once all
is well again. Needs ``GITHUB_TOKEN`` (issues: write) and ``GITHUB_REPOSITORY``.

Standard library only, so a workflow runs it without installing anything.
"""

from __future__ import annotations

import json
import os
import re
import sys
import time
import urllib.error
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

API = "https://api.github.com"
RUNBOOK = "docs/MONITORING.md"
MARKER = re.compile(r"<!-- otc-alert: ([^>]*) -->")

ALERTS = {
    "errors": "Errors: the server logged three or more errors in the last hour.",
    "slowAdvice": (
        "Slow advice: in the last hour, one advice in ten or more took over 8 seconds "
        "from being asked for to being ready."
    ),
}


@dataclass(frozen=True)
class Kind:
    label: str
    title: str
    color: str
    description: str


SERVER = Kind("server-alert", "Server alert", "d73a4a", "The live server is in trouble")
DEPLOY = Kind("deploy-alert", "Deploy alert", "e99695", "An automatic deploy failed")
ESPN_MOCK = Kind(
    "espn-mock-alert", "ESPN mock alert", "fbca04", "The nightly ESPN mock draft test failed"
)
SLEEPER_MOCK = Kind(
    "sleeper-mock-alert",
    "Sleeper mock alert",
    "fef2c0",
    "The nightly Sleeper mock draft test failed",
)

# The steps espn-mock.yml (and sleeper-mock.yml) runs to say how the live draft went. A later run reads them
# back (the jobs API gives each step's conclusion) to tell a second failure in a row
# from a first one. Keep these names and the workflow's in step.
ESPN_WORKFLOW = "espn-mock.yml"
SLEEPER_WORKFLOW = "sleeper-mock.yml"
MARK_FAILED = "Mark: the live mock draft failed"
MARK_PASSED = "Mark: the live mock draft passed"
MAX_PROBLEMS = 12


# ----------------------------------------------------------------- what is wrong


def problems_in(body: dict[str, Any] | None) -> list[str]:
    """What is wrong, one line each, from /healthz's answer (None: no answer)."""
    if body is None:
        return [
            "Down: the server did not answer /healthz (three tries over two minutes). "
            "If this is not a deploy, first look in Railway whether the plan or trial has "
            "ended; after choosing a plan, run Actions > deploy > Run workflow "
            "(docs/MONITORING.md). "
            "On draft night your PC can take over: docs/DRAFT_DAY.md."
        ]
    found: list[str] = []
    if set(body) == {"status"}:
        # A server with ONTHECLOCK_STATUS_TOKEN shows only its status without it (#225).
        return [
            "Hidden: /healthz shows no details (models, alerts) to this check: the "
            "OTC_STATUS_TOKEN secret is missing or not the server's ONTHECLOCK_STATUS_TOKEN "
            "(docs/MONITORING.md)."
        ]
    if body.get("status") != "ok":
        found.append(f"Status: /healthz says {str(body.get('status'))[:40]!r}, not 'ok'.")
    models = body.get("models")
    if models is not None and models != "present":
        found.append(f"Models: {str(models)[:40]}. Predictions fall back without them.")
    if body.get("weeklyFiles") == "late":
        found.append(
            "Weekly files late: the Wednesday forecast's files and Sleeper's weekly "
            "stand-in were not refreshed in over 36 hours (docs/MONITORING.md)."
        )
    if body.get("data") == "damaged":
        found.append(
            "Data damaged: a side file on the server's volume was damaged and moved aside "
            "(or a store is off because its file can't be opened); the server started "
            "without it (docs/DEPLOY.md, 'If something goes wrong')."
        )
    if body.get("unusedAccounts") == "stopped":
        found.append(
            "Unused accounts: the daily check removed nobody because something looked "
            "wrong (the server's clock, its data or too many due at once). See the log "
            "(docs/DEPLOY.md, 'Unused accounts')."
        )
    if body.get("accounts") == "none":
        found.append(
            "No accounts: the accounts file holds no account, so every key is refused "
            "(docs/DEPLOY.md, 'If something goes wrong')."
        )
    found.extend(_signup_alerts(body))
    found.extend(_store_alerts(body))
    alerts = body.get("alerts")
    if isinstance(alerts, list):
        for alert in alerts:
            found.append(ALERTS.get(str(alert), f"Alert: {str(alert)[:40]}."))
    return found


_STORE_NAMES = {
    "leagueCopies": "Saved ESPN league pages",
    "espnUploads": "ESPN uploads kept in memory",
    "espnNumbers": "ESPN's dated numbers",
    "sharedDrafts": "Shared past drafts",
}
LOW_DISK_MB = 200
"""Free space under which the server alerts: the stores stop saving at 100 MB."""


def _store_alerts(body: dict[str, Any]) -> list[str]:
    """A store holding 80% or more of its total (docs/CAPACITY.md)."""
    found: list[str] = []
    free = body.get("diskFreeMb")
    if isinstance(free, int) and not isinstance(free, bool) and free < LOW_DISK_MB:
        found.append(
            f"Disk nearly full: {free} MB free (below {LOW_DISK_MB}). Saving stops at 100 MB "
            "(docs/CAPACITY.md, 'Saved ESPN data')."
        )
    use = body.get("storeUse")
    if not isinstance(use, dict):
        return found
    for key, name in _STORE_NAMES.items():
        entry = use.get(key)
        share = entry.get("share") if isinstance(entry, dict) else None
        if isinstance(share, (int, float)) and not isinstance(share, bool) and share >= 0.8:
            found.append(
                f"{name} are {share:.0%} full. Raise its total or the volume "
                "(docs/CAPACITY.md, 'Saved ESPN data')."
            )
    return found


def _signup_alerts(body: dict[str, Any]) -> list[str]:
    """Open sign-up near or at its caps (docs/MONITORING.md). Only while it is open."""
    if body.get("signup") not in ("open", "full"):
        return []
    found: list[str] = []
    count, maximum = body.get("accountCount"), body.get("accountMax")
    if isinstance(count, int) and isinstance(maximum, int) and maximum > 0:
        if count >= maximum:
            found.append(
                f"Accounts full: {count} of {maximum}. New people are told it is full "
                "(docs/DEPLOY.md, 'Opening sign-up')."
            )
        elif count * 5 >= maximum * 4:
            found.append(
                f"Accounts at 80%: {count} of {maximum}. Raise the cap or close sign-up "
                "(docs/DEPLOY.md, 'Opening sign-up')."
            )
    today, day_max = body.get("newToday"), body.get("newTodayMax")
    if isinstance(today, int) and isinstance(day_max, int) and day_max > 0 and today >= day_max:
        found.append(f"Day cap reached: {today} new accounts today (cap {day_max}).")
    return found


def read_health(
    url: str,
    *,
    token: str = "",
    tries: int = 3,
    wait: float = 60.0,
    sleep: Callable[[float], None] = time.sleep,
) -> dict[str, Any] | None:
    """/healthz's answer, or None if it gave none in ``tries`` (``wait`` apart).
    ``token``: the server's status token, for the details (#225)."""
    headers = {"Authorization": f"Bearer {token}"} if token else {}
    request = urllib.request.Request(f"{url.rstrip('/')}/healthz", headers=headers)  # noqa: S310 (https URL from the workflow)
    for attempt in range(tries):
        try:
            with urllib.request.urlopen(request, timeout=20) as answer:  # noqa: S310 (https URL from the workflow)
                body = json.loads(answer.read(100_000))
                if isinstance(body, dict):
                    return body
        except (OSError, ValueError):
            pass
        if attempt < tries - 1:
            sleep(wait)
    return None


# ----------------------------------------------------------------- GitHub issues


class GitHub:
    """The few REST calls needed, with the workflow's token."""

    def __init__(self, repo: str, token: str) -> None:
        self.repo, self._token = repo, token

    def call(self, method: str, path: str, body: dict[str, Any] | None = None) -> Any:
        request = urllib.request.Request(  # noqa: S310 (api.github.com)
            f"{API}/repos/{self.repo}{path}",
            method=method,
            data=None if body is None else json.dumps(body).encode(),
            headers={
                "Authorization": f"Bearer {self._token}",
                "Accept": "application/vnd.github+json",
                "X-GitHub-Api-Version": "2022-11-28",
                "Content-Type": "application/json",
            },
        )
        with urllib.request.urlopen(request, timeout=30) as answer:  # noqa: S310
            raw = answer.read()
            return json.loads(raw) if raw else None


def ensure_label(github: GitHub, kind: Kind) -> None:
    try:
        github.call(
            "POST",
            "/labels",
            {"name": kind.label, "color": kind.color, "description": kind.description},
        )
    except urllib.error.HTTPError as error:
        if error.code != 422:  # 422: it is there already
            raise


def open_issues(github: GitHub, kind: Kind) -> list[dict[str, Any]]:
    found = github.call("GET", f"/issues?state=open&labels={kind.label}&per_page=20")
    # The issues list also holds pull requests; they have no part in this.
    return [i for i in found or [] if "pull_request" not in i]


def key_of(problems: list[str]) -> str:
    """What is wrong, as a short stable key (to see whether it changed)."""
    return "|".join(sorted(p.split(":", 1)[0] for p in problems))


def body_for(repo: str, problems: list[str], detail: str, key: str) -> str:
    lines = "\n".join(f"- {p}" for p in problems)
    runbook = f"https://github.com/{repo}/blob/main/{RUNBOOK}"
    return (
        f"{lines}\n\n{detail}\n\nWhat to check and do: [{RUNBOOK}]({runbook}). "
        f"This issue closes itself once all is well again.\n\n<!-- otc-alert: {key} -->"
    )


def sync(github: GitHub, kind: Kind, problems: list[str], detail: str, now: datetime) -> str:
    """Make the issues say what is wrong now. Returns what was done: opened, updated,
    unchanged, closed or quiet."""
    stamp = now.strftime("%Y-%m-%d %H:%M UTC")
    issues = open_issues(github, kind)
    if not problems:
        for issue in issues:
            number = issue["number"]
            github.call(
                "POST",
                f"/issues/{number}/comments",
                {"body": f"All well again at {stamp}. {detail}"},
            )
            github.call(
                "PATCH", f"/issues/{number}", {"state": "closed", "state_reason": "completed"}
            )
        return "closed" if issues else "quiet"
    key = key_of(problems)
    if not issues:
        ensure_label(github, kind)
        title = f"{kind.title}: {', '.join(p.split(':', 1)[0] for p in problems)}"[:120]
        github.call(
            "POST",
            "/issues",
            {
                "title": title,
                "body": body_for(github.repo, problems, f"Since {stamp}. {detail}", key),
                "labels": [kind.label],
            },
        )
        return "opened"
    issue = issues[0]
    found = MARKER.search(issue.get("body") or "")
    if found is not None and found.group(1) == key:
        return "unchanged"
    number = issue["number"]
    github.call(
        "POST",
        f"/issues/{number}/comments",
        {"body": "Now, at " + stamp + ":\n\n" + "\n".join(f"- {p}" for p in problems)},
    )
    github.call(
        "PATCH",
        f"/issues/{number}",
        {"body": body_for(github.repo, problems, f"Changed at {stamp}. {detail}", key)},
    )
    return "updated"


# ----------------------------------------------------------------- the ESPN mock


def previous_live_result(
    github: GitHub, look_back: int = 7, workflow: str = ESPN_WORKFLOW
) -> str | None:
    """How the last finished run of a nightly mock test (``workflow``: the ESPN one unless
    told otherwise) that drafted went: "failed",
    "ok", or None when none of the last ``look_back`` runs drafted (skipped nights,
    pull request checks and runs that broke before drafting are passed over)."""
    found = github.call(
        "GET", f"/actions/workflows/{workflow}/runs?status=completed&per_page={look_back}"
    )
    for run in (found or {}).get("workflow_runs", [])[:look_back]:
        if run.get("event") == "pull_request":
            continue
        jobs = github.call("GET", f"/actions/runs/{int(run['id'])}/jobs?per_page=20")
        for job in (jobs or {}).get("jobs", []):
            for step in job.get("steps") or []:
                if step.get("conclusion") != "success":
                    continue
                if step.get("name") == MARK_FAILED:
                    return "failed"
                if step.get("name") == MARK_PASSED:
                    return "ok"
    return None


def read_problems(path: str | None) -> list[str]:
    """The live test's problem lines (one per line of its file), capped; at least one."""
    lines: list[str] = []
    if path:
        try:
            with open(path, encoding="utf-8") as file:
                text = file.read(20_000)
            lines = [line.strip()[:300] for line in text.splitlines() if line.strip()]
        except OSError:
            pass
    if not lines:
        return ["Failed: the live mock draft failed without saying why (see the run's log)."]
    if len(lines) > MAX_PROBLEMS:
        lines = [*lines[:MAX_PROBLEMS], f"And {len(lines) - MAX_PROBLEMS} more (see the run)."]
    return lines


def mock_alert(
    github: GitHub,
    kind: Kind,
    workflow: str,
    result: str,
    run: str,
    problems: list[str],
    now: datetime,
) -> str:
    """Make a nightly mock test's issue say how tonight went. Returns what was done."""
    if result == "skipped":
        return "skipped: nothing changes"
    if result == "ok":
        return sync(github, kind, [], f"Run: {run}", now)
    if previous_live_result(github, workflow=workflow) != "failed" and not open_issues(
        github, kind
    ):
        return "first failure: an issue opens if the next drafting run fails too"
    return sync(github, kind, problems, f"Failed two runs in a row. Run: {run}", now)


def espn_mock(github: GitHub, result: str, run: str, problems: list[str], now: datetime) -> str:
    """Make the ESPN mock issue say how tonight went. Returns what was done."""
    return mock_alert(github, ESPN_MOCK, ESPN_WORKFLOW, result, run, problems, now)


def sleeper_mock(github: GitHub, result: str, run: str, problems: list[str], now: datetime) -> str:
    """Make the Sleeper mock issue say how tonight went. Returns what was done."""
    return mock_alert(github, SLEEPER_MOCK, SLEEPER_WORKFLOW, result, run, problems, now)


# ----------------------------------------------------------------- the commands


def main(argv: list[str], env: dict[str, str] | None = None) -> int:
    env = dict(os.environ) if env is None else env
    github = GitHub(env["GITHUB_REPOSITORY"], env["GITHUB_TOKEN"])
    now = datetime.now(UTC)
    if len(argv) == 2 and argv[0] == "health":
        url = argv[1]
        body = read_health(url, token=env.get("OTC_STATUS_TOKEN", "").strip())
        problems = problems_in(body)
        detail = f"Checked {url}/healthz" + (
            f" (commit {str(body.get('commit'))[:12]})." if body else "."
        )
        done = sync(github, SERVER, problems, detail, now)
    elif len(argv) == 3 and argv[0] == "deploy" and argv[1] in ("failed", "ok"):
        run = argv[2]
        problems = (
            [
                "Deploy: the automatic deploy failed, was rolled back, did not run because a "
                "check failed on main, or was held back at the 4:17 AM quiet hour because "
                "more than five drafts were under way (it tries again the next night; a night run can also be lost to a queued push, "
                "a skipped cron or a late start). "
                "The server may be on an older commit."
            ]
            if argv[1] == "failed"
            else []
        )
        done = sync(github, DEPLOY, problems, f"Run: {run}", now)
    elif (
        3 <= len(argv) <= 4
        and argv[0] in ("espn-mock", "sleeper-mock")
        and argv[1] in ("failed", "ok", "skipped")
    ):
        problems = read_problems(argv[3] if len(argv) == 4 else None) if argv[1] == "failed" else []
        report = espn_mock if argv[0] == "espn-mock" else sleeper_mock
        done = report(github, argv[1], argv[2], problems, now)
    else:
        print(__doc__, file=sys.stderr)
        return 2
    print(f"{' / '.join(problems) or 'all well'}: {done}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
