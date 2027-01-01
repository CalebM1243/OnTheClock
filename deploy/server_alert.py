#!/usr/bin/env python3
"""Tells the owner when the live server is in trouble, through a GitHub issue (GitHub
emails the repository's watchers and shows it in its phone app; nothing is paid for).

    server_alert.py health URL       # .github/workflows/server-health.yml, every 15 min
                                     # (also assigns any alert still open after 3 hours)
    server_alert.py reminders        # .github/workflows/reminders.yml, daily (#1666)
    server_alert.py test RUN_URL     # server-health.yml, run by hand with "test alarm"
    server_alert.py job NAME failed|ok RUN_URL
                                     # captures-health, sleeper-leagues, audit and
                                     # monthly-build (#1665, #1667)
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

Each kind of alert (and each job) keeps ONE open issue (label ``server-alert``,
``deploy-alert``, ``espn-mock-alert``, ``sleeper-mock-alert`` or ``check-alert``):
opened when trouble starts, commented on when what is wrong changes, and closed once all
is well again. Most trouble clears by itself, so the repository's owner is not told at
first: the issue is assigned to them (which mails them) only if it is still open after
``TELL_AFTER``. A live site that is down, or a Sunday of live scores not being saved, is
assigned at once. After that the only further mail is the closing, or one of those two
starting. Needs ``GITHUB_TOKEN`` (issues: write) and ``GITHUB_REPOSITORY``.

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
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

API = "https://api.github.com"
RUNBOOK = "docs/MONITORING.md"
AGENT = "otc-server-alert"
"""Kept equal to ``ontheclock.watched.AGENT``."""
MARKER = re.compile(r"<!-- otc-alert: ([^>]*) -->")

HEALS = "Nothing to do, it tends to come back by itself."
THREAD = "If it is still there tomorrow, start a Claude thread with this issue's link."


def trouble(name: str, notice: str, do: str) -> str:
    """One thing that is wrong, in plain words: what people notice, then what to do.
    ``name`` (short, no colon) is the issue's title and tells one trouble from another."""
    return f"{name}: {notice}\nWhat to do: {do}"


ALERTS = {
    "errors": trouble(
        "Errors",
        "Something in the app keeps failing: three or more errors in the last hour.",
        f"{HEALS} {THREAD}",
    ),
    "slowAdvice": trouble(
        "Slow advice",
        "People drafting wait more than 8 seconds for advice.",
        f"{HEALS} If it happens on draft evenings, the server's plan is too small: "
        "docs/CAPACITY.md says what size to choose.",
    ),
    "placesFull": trouble(
        "Server full",
        "Some drafts are told the server is busy and get no advice.",
        f"{HEALS} If it happens often, choose a bigger server (docs/CAPACITY.md).",
    ),
    "pages": trouble(
        "Pages that broke",
        "Some people see a page that broke, with a Reload button: five or more in the last hour.",
        "The usage page (/admin/usage) says which. " + THREAD,
    ),
    "slowPages": trouble(
        "Slow pages",
        "A page takes more than 8 seconds to answer: more than one time in ten in the last hour.",
        f"The usage page (/admin/usage) says which and what it waited for. {HEALS} {THREAD}",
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
    "espn-mock-alert",
    "ESPN mock alert",
    "fbca04",
    "The nightly ESPN mock draft test failed",
)
SLEEPER_MOCK = Kind(
    "sleeper-mock-alert",
    "Sleeper mock alert",
    "fef2c0",
    "The nightly Sleeper mock draft test failed",
)

CHECK = Kind("check-alert", "Check failed", "b60205", "A daily or weekly check failed")
TEST = Kind("test-alarm", "Test alarm", "0e8a16", "A test of the way alarms reach you")

JOBS = {
    "captures-health": trouble(
        "Daily captures",
        "Nobody notices now, but the season's data is not being saved and can't be fetched later.",
        "Open the run below; its last lines say what is late. Then start a Claude thread "
        "with this issue's link.",
    ),
    "sleeper-leagues": trouble(
        "Sleeper league pages",
        "League pages may be broken or wrong for Sleeper leagues (two checks in a row failed).",
        "Start a Claude thread with this issue's link.",
    ),
    "front-peek": trouble(
        "Front page league peek",
        '"See your own league first" on the front page may not read Sleeper: visitors '
        "would see that it couldn't (two checks in a row failed).",
        "Start a Claude thread with this issue's link.",
    ),
    "audit": trouble(
        "Package audit",
        "Nobody notices yet. A package the app uses has a known security hole, or the "
        "check could not run.",
        "Start a Claude thread with this issue's link this week.",
    ),
    "monthly-build": trouble(
        "Monthly build",
        "Nobody notices: the live server is not affected. But the app can't be built any "
        "more, so no change or repair can go out until this is fixed.",
        "Start a Claude thread with this issue's link this week, and in any case before the "
        "next change.",
    ),
}
ESPN_UNTESTED = trouble(
    "ESPN untested",
    "ESPN's draft room isn't being tested, because no test account is set up.",
    "Set up the ESPN test account (docs/ESPN_MOCK_TEST.md) before the drafts.",
)

TELL_AFTER = timedelta(hours=3)
"""How long an alert stays open before the owner is told. Of the first 17 alerts, 16
closed by themselves within 2 hours."""
TOLD_MARKER = "<!-- otc-told -->"
LOST_SUNDAY = "Sunday scores are not being saved"
URGENT = ("Down", LOST_SUNDAY)
"""The troubles (:func:`trouble` names) the owner is told of at once: the site being
down, and data that can't be fetched later not being saved."""

REMINDER = Kind("reminder", "Reminder", "1d76db", "Something only you can do, on its day")
REMINDERS = Path(__file__).with_name("reminders.json")
REMINDER_MARKER = "<!-- otc-reminder: {} -->"
AGAIN_MARKER = "<!-- otc-reminder-again -->"
LATE_DAYS = 30
"""A reminder older than this is not opened: a first run must not bring up last year's."""
NUDGE_DAYS = 14

# The steps espn-mock.yml (also sleeper-mock.yml and sleeper-leagues.yml) runs to say how
# the test went. A later run reads them back (the jobs API gives each step's conclusion)
# to tell a second failure in a row from a first one. Keep these names and the
# workflows' in step.
ESPN_WORKFLOW = "espn-mock.yml"
SLEEPER_WORKFLOW = "sleeper-mock.yml"
MARK_FAILED = "Mark: the live mock draft failed"
MARK_PASSED = "Mark: the live mock draft passed"
MARK_SKIPPED = "Mark: the live mock draft was skipped"
UNTESTED_NIGHTS = 7
MAX_PROBLEMS = 12


# ----------------------------------------------------------------- what is wrong


def problems_in(body: dict[str, Any] | None, now: datetime | None = None) -> list[str]:
    """What is wrong (:func:`trouble`), from /healthz's answer (None: no answer)."""
    if body is None:
        return [
            trouble(
                "Down",
                "People can't open the app. It did not answer three tries over two minutes.",
                "Open Railway and check whether the plan or trial has ended; after choosing a "
                "plan, run Actions > deploy > Run workflow. On draft night your PC can "
                "take over (docs/DRAFT_DAY.md).",
            )
        ]
    if set(body) == {"status"}:
        # A server with ONTHECLOCK_STATUS_TOKEN shows only its status without it (#225).
        return [
            trouble(
                "Hidden",
                "Nothing yet, but this check can't see inside the server, so other "
                "trouble would go unnoticed.",
                "Set the OTC_STATUS_TOKEN secret on GitHub to the server's "
                "ONTHECLOCK_STATUS_TOKEN (docs/MONITORING.md).",
            )
        ]
    found: list[str] = []
    if body.get("status") != "ok":
        says = str(body.get("status"))[:40]
        found.append(trouble("Status", f"The server says it is {says!r}, not 'ok'.", THREAD))
    models = body.get("models")
    if models is not None and models != "present":
        found.append(
            trouble(
                "Models",
                "Pick odds are much rougher than usual: the prediction files are "
                f"{str(models)[:40]}.",
                "Send the model files from your PC again (docs/DEPLOY.md).",
            )
        )
    if body.get("weeklyFiles") == "late":
        found.append(
            trouble(
                "Weekly files late",
                "Weekly lineup numbers are getting old (no fresh copy for 36 hours).",
                f"{HEALS} {THREAD}",
            )
        )
    if body.get("data") == "damaged":
        found.append(
            trouble(
                "Data damaged",
                "Some saved notes, imports or accounts may be missing: a file on the "
                "server was damaged and set aside.",
                "Start a Claude thread with this issue's link (docs/DEPLOY.md, "
                "'If something goes wrong').",
            )
        )
    if body.get("unusedAccounts") == "stopped":
        found.append(
            "Unused accounts: the daily check removed nobody because something looked "
            "wrong (the server's clock, its data or too many due at once). See the log "
            "(docs/DEPLOY.md, 'Unused accounts')."
        )
    if body.get("accounts") == "none":
        found.append(
            trouble(
                "No accounts",
                "Nobody can sign in: the server's accounts file is empty.",
                "Start a Claude thread with this issue's link now (docs/DEPLOY.md, "
                "'If something goes wrong').",
            )
        )
    found.extend(_outside_alerts(body, now or datetime.now(UTC)))
    found.extend(_restart_alerts(body))
    found.extend(_signup_alerts(body))
    found.extend(_store_alerts(body))
    found.extend(_live_day_alerts(body))
    found.extend(_keeping_alerts(body, now or datetime.now(UTC)))
    alerts = body.get("alerts")
    if isinstance(alerts, list):
        for alert in alerts:
            name = str(alert)[:40]
            found.append(
                ALERTS.get(name, trouble("Alert", f"The server reports {name!r}.", THREAD))
            )
    return found


_START = "start a Claude thread with issue #1663's link and this one's"
# name in /healthz's "outside": (title, what people notice, what to do, hours it must
# have been failing). Where a stand-in does a site's work, two days.
_OUTSIDE: dict[str, tuple[str, str, str, int]] = {
    "sleeper": (
        "Sleeper",
        "Sleeper hasn't answered us. People see 'Sleeper isn't answering'.",
        "Usually it comes back by itself. If sleeper.com works for you and this mail is a "
        f"day old, Sleeper changed something: {_START}.",
        6,
    ),
    "sleeperNumbers": (
        "Sleeper numbers",
        "Lineup and draft advice may be wrong: Sleeper's calendar or projections are "
        "missing or not what they were.",
        f"If it is still there tomorrow, {_START}.",
        6,
    ),
    "sleeperOwned": (
        "Sleeper ownership list",
        "Nobody notices much: free players and player views lack the owned percentage.",
        f"{HEALS} If it is still there in a week, {_START}.",
        48,
    ),
    "schedule": (
        "NFL schedule file",
        "Nobody notices much yet: Sleeper's kickoff times stand in.",
        f"{HEALS} If it is still there in a week, {_START}.",
        48,
    ),
    "espnProjections": (
        "ESPN numbers",
        "Nobody notices much: lineups use Sleeper's numbers alone.",
        f"{HEALS} If it is still there in a week, {_START}.",
        48,
    ),
    "rain": (
        "Rain forecast",
        "Lineup advice leaves rain out.",
        f"{HEALS} If it is still there in a week, {_START}.",
        48,
    ),
    "googleSignIn": (
        "Google sign-in",
        "Nobody can sign in with Google.",
        "Google no longer accepts the app's sign-in client. In Google Cloud, open APIs "
        "and services, Credentials: restore it, or make a new one and set it on the server "
        "(docs/DEPLOY.md).",
        0,
    ),
    "scores": (
        "Live scores",
        "The NFL games page and lineups show no live scores.",
        f"If sleeper.com shows scores and this mail is a day old, Sleeper changed its "
        f"feed: {_START}.",
        24,
    ),
    "depthCharts": (
        "Depth charts",
        "The handcuffs page shows an old list of backups.",
        f"{HEALS} If it is still there in a week, {_START}.",
        72,
    ),
}
_SEASON_ONLY = frozenset({"scores", "depthCharts"})
"""Feeds that are empty or unpublished for good reasons from February to August."""
_GAME_DAYS = frozenset({0, 3, 4, 5, 6})
"""Monday, and Thursday to Sunday."""


def _when(text: object) -> datetime | None:
    if not isinstance(text, str):
        return None
    try:
        found = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return None
    return found if found.tzinfo else None


def _outside_alerts(body: dict[str, Any], now: datetime) -> list[str]:
    """A site failing for longer than its time. An older server has no ``outside``."""
    outside = body.get("outside")
    if not isinstance(outside, dict):
        return []
    found: list[str] = []
    for key, (name, notice, do, hours) in _OUTSIDE.items():
        entry = outside.get(key)
        if not isinstance(entry, dict) or entry.get("state") != "failed":
            continue
        since, last = _when(entry.get("failingSince")), _when(entry.get("failedAt"))
        if since is None or last is None:
            continue
        season = now.month in (9, 10, 11, 12, 1)
        if key in _SEASON_ONLY and not season:
            continue
        if key in ("sleeper", "scores") and season and now.weekday() in _GAME_DAYS:
            hours = 1
        if (last - since).total_seconds() >= hours * 3600:
            found.append(trouble(name, notice, do))
    return found


RESTARTS = 3


def _restart_alerts(body: dict[str, Any]) -> list[str]:
    found: list[str] = []
    starts = body.get("startsToday")
    if isinstance(starts, int) and not isinstance(starts, bool) and starts >= RESTARTS:
        found.append(
            trouble(
                "Restarting",
                f"The app goes away for a few seconds now and then: the server restarted "
                f"{starts} times today without a new version.",
                "If you did not restart it yourself, start a Claude thread with this issue's link.",
            )
        )
    if body.get("memory") == "high":
        found.append(
            trouble(
                "Memory nearly full",
                "Nothing yet, but the server may soon crash: its memory has stayed over 85% full.",
                "Give it more memory in Railway, or start a Claude thread with this issue's link.",
            )
        )
    return found


_STORE_NAMES = {
    "leagueCopies": "Saved ESPN league pages",
    "espnUploads": "ESPN uploads kept in memory",
    "espnNumbers": "ESPN's dated numbers",
    "sharedDrafts": "Shared past drafts",
}
LOW_DISK_MB = 200
"""Free space under which the server alerts: the stores stop saving at 100 MB."""


def _sizes(body: dict[str, Any]) -> dict[str, tuple[float, float]]:
    """``diskUse``: ``(MB held, its limit)`` by store."""
    use = body.get("diskUse")
    stores = use.get("stores") if isinstance(use, dict) else None
    if not isinstance(stores, dict):
        return {}
    found: dict[str, tuple[float, float]] = {}
    for name, entry in stores.items():
        used = entry.get("usedMb") if isinstance(entry, dict) else None
        limit = entry.get("limitMb") if isinstance(entry, dict) else None
        if isinstance(used, (int, float)) and isinstance(limit, (int, float)):
            found[str(name)] = (used, limit)
    return found


def _largest(sizes: dict[str, tuple[float, float]]) -> str:
    top = sorted(sizes.items(), key=lambda x: -x[1][0])[:3]
    said = ", ".join(f"{name} {used:.0f} MB" for name, (used, _) in top)
    return f" Largest: {said}." if said else ""


def _over_limit(body: dict[str, Any]) -> list[str]:
    """A store a good deal over its limit: by 30%, as most trim by file length and the
    count is of disk blocks."""
    return [
        trouble(
            f"Store {name} is over its limit",
            f"It holds {used:.0f} MB, and {limit:.0f} MB was expected at most.",
            "See docs/CAPACITY.md, 'What is on the volume'.",
        )
        for name, (used, limit) in _sizes(body).items()
        if limit > 0 and used > limit * 1.3
    ]


def _store_alerts(body: dict[str, Any]) -> list[str]:
    """A store holding 80% or more of its total (docs/CAPACITY.md)."""
    found: list[str] = []
    free = body.get("diskFreeMb")
    if isinstance(free, int) and not isinstance(free, bool) and free < LOW_DISK_MB:
        found.append(
            trouble(
                "Disk nearly full",
                f"{free} MB free. Soon nothing new will be saved (saving stops at 100 MB)."
                + _largest(_sizes(body)),
                "Make the volume bigger in Railway (docs/CAPACITY.md, 'Saved ESPN data').",
            )
        )
    found += _over_limit(body)
    use = body.get("storeUse")
    if not isinstance(use, dict):
        return found
    for key, name in _STORE_NAMES.items():
        entry = use.get(key)
        share = entry.get("share") if isinstance(entry, dict) else None
        if isinstance(share, (int, float)) and not isinstance(share, bool) and share >= 0.8:
            found.append(
                trouble(
                    f"{name} are {share:.0%} full",
                    "Soon new ones will not be saved.",
                    "Raise its total or the volume (docs/CAPACITY.md, 'Saved ESPN data').",
                )
            )
    return found


def _live_day_alerts(body: dict[str, Any]) -> list[str]:
    """A Sunday of live scores (docs/CAPTURES.md) due today or tomorrow has no room, or
    the one due today is not being saved."""
    found: list[str] = []
    short = body.get("liveDayShort")
    if isinstance(short, dict):
        day, free = short.get("day"), short.get("freeMb")
        if isinstance(day, str) and isinstance(free, int):
            found.append(
                trouble(
                    "Sunday scores will not be saved",
                    f"Nobody notices, but the live scores of {day} can't be fetched later, and "
                    f"with {free} MB free they will not be kept (180 MB is needed to start).",
                    "Before the first kickoff, make the volume bigger in Railway "
                    "(docs/CAPACITY.md) or start a Claude thread with this issue's link.",
                )
            )
    lost = body.get("liveDayFailing")
    if isinstance(lost, dict):
        day, why = lost.get("day"), lost.get("why")
        if isinstance(day, str) and isinstance(why, str):
            found.append(
                trouble(
                    LOST_SUNDAY,
                    f"Nobody notices, but the live scores of {day} can't be fetched later, and "
                    f"right now they are not being saved: {why[:80]}.",
                    "Start a Claude thread with this issue's link today.",
                )
            )
    return found


LINES_STALE_HOURS = 48
RANKS_STALE_HOURS = 72
RANKS_DAYS = ((8, 5), (9, 5))
"""When ESPN's analysts' ranks are surely owed: read daily from 1 August to the first
kickoff (about 9 September)."""
PRICES_DAYS = ((8, 5), (9, 15))
"""When draft prices are surely owed. In July the site may not serve the season yet."""
_IN_SEASON = re.compile(r"\d{4} week \d+")


def _hours_old(text: object, now: datetime) -> float | None:
    """How old a time on /healthz is; ``None`` if it is empty or unreadable."""
    found = _when(text)
    return None if found is None else (now - found).total_seconds() / 3600


def _keeping_alerts(body: dict[str, Any], now: datetime) -> list[str]:
    """Something saved day by day has stopped without failing any other check."""
    lost: list[str] = []
    stopped = body.get("keepersStopped")
    if isinstance(stopped, list):
        lost.extend(str(name)[:40] for name in stopped[:10])
    note = body.get("capturesNote")
    if body.get("captures") == "ok" and isinstance(note, str) and _IN_SEASON.fullmatch(note):
        age = _hours_old(body.get("capturesLinesAt"), now)
        if age is not None and age >= LINES_STALE_HOURS:
            lost.append("player betting lines")
    first, last = RANKS_DAYS
    if "capturesRankersAt" in body and first <= (now.month, now.day) <= last:
        age = _hours_old(body.get("capturesRankersAt"), now)
        if age is None or age >= RANKS_STALE_HOURS:
            lost.append("ESPN analysts' ranks")
    if "capturesPricesAt" in body:
        today = (now.month, now.day)
        age = _hours_old(body.get("capturesPricesAt"), now)
        # Once a copy was made, it must go on; from 5 August there must be one.
        owed = PRICES_DAYS[0] <= today <= PRICES_DAYS[1]
        began = (7, 1) <= today <= PRICES_DAYS[1] and body.get("capturesPricesAt")
        if (began and (age is None or age >= RANKS_STALE_HOURS)) or (owed and age is None):
            lost.append("draft prices (Fantasy Football Calculator)")
    if not lost:
        return []
    return [
        trouble(
            "Daily saving stopped",
            f"Nobody notices, but these are not being saved and can't be fetched later: "
            f"{', '.join(lost)}.",
            "Start a Claude thread with this issue's link this week.",
        )
    ]


def _signup_alerts(body: dict[str, Any]) -> list[str]:
    """Open sign-up near or at its caps (docs/MONITORING.md). Only while it is open."""
    if body.get("signup") not in ("open", "full"):
        return []
    found: list[str] = []
    do = "Raise ONTHECLOCK_MAX_ACCOUNTS or close sign-up (docs/DEPLOY.md, 'Opening sign-up')."
    count, maximum = body.get("accountCount"), body.get("accountMax")
    if isinstance(count, int) and isinstance(maximum, int) and maximum > 0:
        if count >= maximum:
            found.append(
                trouble(
                    "Accounts full",
                    f"New people are told the app is full ({count} of {maximum}).",
                    do,
                )
            )
        elif count * 5 >= maximum * 4:
            found.append(
                trouble(
                    "Accounts at 80%",
                    f"Nothing yet: {count} of {maximum} places are taken.",
                    do,
                )
            )
    today, day_max = body.get("newToday"), body.get("newTodayMax")
    if isinstance(today, int) and isinstance(day_max, int) and day_max > 0 and today >= day_max:
        found.append(
            trouble(
                "Day cap reached",
                f"No more accounts can be made today: {today} were (cap {day_max}).",
                "Nothing to do, it opens again tomorrow.",
            )
        )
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
    headers = {"User-Agent": AGENT}
    if token:
        headers["Authorization"] = f"Bearer {token}"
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


JOB_MARKER = "<!-- otc-job: {} -->"


def body_for(repo: str, problems: list[str], detail: str, key: str) -> str:
    lines = "\n\n".join(problems)
    runbook = f"https://github.com/{repo}/blob/main/{RUNBOOK}"
    return (
        f"{lines}\n\n{detail}\n\nWhat to check and do: [{RUNBOOK}]({runbook}). "
        f"This issue closes itself once all is well again.\n\n<!-- otc-alert: {key} -->"
    )


def owner_of(github: GitHub) -> str:
    return github.repo.split("/", 1)[0]


def told(issue: dict[str, Any]) -> bool:
    """Whether the owner already hears about this issue."""
    return TOLD_MARKER in (issue.get("body") or "") or bool(issue.get("assignees"))


def urgent_in(problems: list[str]) -> set[str]:
    return {p.split(":", 1)[0] for p in problems} & set(URGENT)


def tell(github: GitHub, issue: dict[str, Any]) -> None:
    """Assign the owner, which mails them once, and note it in the issue."""
    number = issue["number"]
    github.call("POST", f"/issues/{number}/assignees", {"assignees": [owner_of(github)]})
    issue["body"] = f"{issue.get('body') or ''}\n{TOLD_MARKER}"
    github.call("PATCH", f"/issues/{number}", {"body": issue["body"]})


def escalate(github: GitHub, now: datetime) -> int:
    """Tell the owner of every alert still open after ``TELL_AFTER``. Returns how many."""
    count = 0
    for kind in (SERVER, DEPLOY, ESPN_MOCK, SLEEPER_MOCK, CHECK):
        for issue in open_issues(github, kind):
            if told(issue) or not MARKER.search(issue.get("body") or ""):
                continue
            opened = datetime.fromisoformat(str(issue["created_at"]).replace("Z", "+00:00"))
            if now - opened >= TELL_AFTER:
                tell(github, issue)
                count += 1
    return count


def create_issue(github: GitHub, issue: dict[str, Any]) -> None:
    """Assigned to the repository's owner, who is then mailed without watching it. An
    owner who can't be assigned (an organisation) gets the issue all the same."""
    owner = owner_of(github)
    try:
        github.call("POST", "/issues", {**issue, "assignees": [owner]})
    except urllib.error.HTTPError as error:
        if error.code != 422:
            raise
        github.call("POST", "/issues", issue)


def sync(
    github: GitHub,
    kind: Kind,
    problems: list[str],
    detail: str,
    now: datetime,
    job: str = "",
) -> str:
    """Make the issues say what is wrong now. Returns what was done: opened, updated,
    unchanged, closed or quiet."""
    stamp = now.strftime("%Y-%m-%d %H:%M UTC")
    mark = JOB_MARKER.format(job) if job else ""
    issues = [i for i in open_issues(github, kind) if mark in (i.get("body") or "")]
    if not problems:
        for issue in issues:
            # In the body, not a comment: a comment would be one more mail.
            body = f"{issue.get('body') or ''}\n\nAll well again at {stamp}. {detail}"
            github.call(
                "PATCH",
                f"/issues/{issue['number']}",
                {"state": "closed", "state_reason": "completed", "body": body},
            )
        return "closed" if issues else "quiet"
    key = key_of(problems)
    if not issues:
        ensure_label(github, kind)
        title = f"{kind.title}: {', '.join(p.split(':', 1)[0] for p in problems)}"[:120]
        body = body_for(github.repo, problems, f"Since {stamp}. {detail}", key) + mark
        issue = {"title": title, "body": body, "labels": [kind.label]}
        if kind == TEST or urgent_in(problems):
            create_issue(github, {**issue, "body": f"{body}\n{TOLD_MARKER}"})
        else:
            github.call("POST", "/issues", issue)
        return "opened"
    issue = issues[0]
    found = MARKER.search(issue.get("body") or "")
    if found is not None and found.group(1) == key:
        return "unchanged"
    number = issue["number"]
    before = found.group(1).split("|") if found is not None else []
    body = body_for(github.repo, problems, f"Changed at {stamp}. {detail}", key) + mark
    worse = bool(urgent_in(problems) - set(before))
    # An owner who already hears about it gets no more comments, unless something urgent is new.
    if not told(issue) or worse:
        said = "Now, at " + stamp + ":\n\n" + "\n\n".join(problems)
        if worse and told(issue):
            said = f"@{owner_of(github)} {said}"
        github.call("POST", f"/issues/{number}/comments", {"body": said})
    if told(issue):
        body = f"{body}\n{TOLD_MARKER}"
    github.call("PATCH", f"/issues/{number}", {"body": body})
    if worse and not told(issue):
        tell(github, {**issue, "body": body})
    return "updated"


# ----------------------------------------------------------------- the ESPN mock


def past_runs(github: GitHub, workflow: str, look_back: int) -> list[tuple[str, set[str]]]:
    """The last finished runs of ``workflow`` that were not for a pull request, newest
    first: each one's day and the names of the steps that ran and passed. A busy day's
    pull request runs must not push them off the list, so a whole page is read."""
    found = github.call(
        "GET",
        f"/actions/workflows/{workflow}/runs?status=completed&per_page=100",
    )
    runs: list[tuple[str, set[str]]] = []
    for run in (found or {}).get("workflow_runs", []):
        if len(runs) == look_back:
            break
        if run.get("event") == "pull_request":
            continue
        jobs = github.call("GET", f"/actions/runs/{int(run['id'])}/jobs?per_page=20")
        steps = {
            str(step.get("name"))
            for job in (jobs or {}).get("jobs", [])
            for step in job.get("steps") or []
            if step.get("conclusion") == "success"
        }
        runs.append((str(run.get("created_at", ""))[:10], steps))
    return runs


def previous_live_result(
    github: GitHub, look_back: int = 7, workflow: str = ESPN_WORKFLOW
) -> str | None:
    """How the last finished run of a nightly test (``workflow``: the ESPN mock unless
    told otherwise) that said how it went did: "failed", "ok", or None when none of the
    last ``look_back`` runs did (skipped nights, pull request checks and runs that broke
    before testing are passed over)."""
    for _day, steps in past_runs(github, workflow, look_back):
        if MARK_FAILED in steps:
            return "failed"
        if MARK_PASSED in steps:
            return "ok"
    return None


def espn_untested(github: GitHub, run: str, now: datetime) -> str:
    """Tonight's draft was skipped. From July to mid September, when ESPN drafts are
    near, seven such nights in a row are a check that isn't happening."""
    if not (7, 1) <= (now.month, now.day) <= (9, 15):
        return "skipped: nothing changes"
    nights = {now.date().isoformat()}
    for day, steps in past_runs(github, ESPN_WORKFLOW, 20):
        if MARK_SKIPPED not in steps:
            break
        nights.add(day)
    if len(nights) < UNTESTED_NIGHTS:
        return f"skipped {len(nights)} night(s) in a row: nothing changes"
    return sync(github, CHECK, [ESPN_UNTESTED], f"Run: {run}", now, job="espn-untested")


SECOND_FAILURE_ONLY = frozenset({"sleeper-leagues", "front-peek"})
"""Checks that read real Sleeper: a hiccup of its own is not told."""


def job_alert(github: GitHub, name: str, result: str, run: str, now: datetime) -> str:
    """A scheduled check ended. Its one issue opens or closes."""
    if result == "ok":
        return sync(github, CHECK, [], f"Run: {run}", now, job=name)
    detail = f"Run: {run}"
    mark = JOB_MARKER.format(name)
    # Strangers' leagues and Sleeper's own hiccups: only the second in a row counts.
    if (
        name in SECOND_FAILURE_ONLY
        and not any(mark in (i.get("body") or "") for i in open_issues(github, CHECK))
        and previous_live_result(github, workflow=f"{name}.yml") != "failed"
    ):
        return "first failure: an issue opens if the next run fails too"
    return sync(github, CHECK, [JOBS[name]], detail, now, job=name)


def test_alarm(github: GitHub, run: str, now: datetime) -> str:
    """Opens an issue to try the way to the mailbox; the next check closes it."""
    test = trouble(
        "Test alarm",
        "Nothing is wrong. You asked for a test.",
        "Nothing. If this reached your mail, alarms will too. It closes by itself.",
    )
    return sync(github, TEST, [test], f"Run: {run}", now)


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
        lines = [
            *lines[:MAX_PROBLEMS],
            f"And {len(lines) - MAX_PROBLEMS} more (see the run).",
        ]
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
        return espn_untested(github, run, now) if kind == ESPN_MOCK else "skipped: nothing changes"
    if workflow == ESPN_WORKFLOW:  # it drafted, so it is being tested
        sync(github, CHECK, [], f"Run: {run}", now, job="espn-untested")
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


# ----------------------------------------------------------------- dated reminders


def all_reminders(github: GitHub) -> list[dict[str, Any]]:
    """Every reminder issue, open or closed (the list, not the search, which lags)."""
    found: list[dict[str, Any]] = []
    for page in range(1, 11):
        more = github.call(
            "GET", f"/issues?state=all&labels={REMINDER.label}&per_page=100&page={page}"
        )
        found.extend(i for i in more or [] if "pull_request" not in i)
        if not more or len(more) < 100:
            break
    return found


def _nudge(github: GitHub, issue: dict[str, Any], now: datetime) -> bool:
    """One comment on a reminder still open after two weeks, and no more."""
    opened = datetime.fromisoformat(str(issue["created_at"]).replace("Z", "+00:00"))
    if issue["state"] != "open" or (now - opened).days < NUDGE_DAYS:
        return False
    number = issue["number"]
    body = issue.get("body") or ""
    if AGAIN_MARKER in body:  # in the issue itself: anybody can write a comment
        return False
    github.call(
        "POST",
        f"/issues/{number}/comments",
        {"body": "Still open after two weeks. Close this issue once it is done."},
    )
    github.call("PATCH", f"/issues/{number}", {"body": f"{body}\n{AGAIN_MARKER}"})
    return True


def occurrence(reminder: dict[str, Any], today: date) -> tuple[str, date]:
    """The marker id and day of the reminder's time that counts on ``today``. One marked
    ``yearly`` comes back on the same date each year after its first, as its own issue."""
    first = date.fromisoformat(reminder["day"])
    day = first
    if reminder.get("yearly") and today > first:
        day = first.replace(year=today.year)
        if day > today:
            day = first.replace(year=today.year - 1)
    return (reminder["id"] if day == first else f"{reminder['id']}-{day.year}"), day


def remind(github: GitHub, reminders: list[dict[str, Any]], now: datetime) -> str:
    """Open an issue for each reminder that is due and has none yet."""
    issues = all_reminders(github)
    opened = nudged = 0
    for reminder in reminders:
        name, day = occurrence(reminder, now.date())
        mark = REMINDER_MARKER.format(name)
        old = next((i for i in issues if mark in (i.get("body") or "")), None)
        if old is not None:
            nudged += _nudge(github, old, now)
            continue
        late = (now.date() - day).days
        if not 0 <= late <= LATE_DAYS:
            continue
        ensure_label(github, REMINDER)
        body = f"{reminder['text']}\n\nClose this issue once it is done.\n\n{mark}"
        create_issue(
            github,
            {"title": f"Reminder: {reminder['title']}", "body": body, "labels": [REMINDER.label]},
        )
        opened += 1
    return f"{opened} opened, {nudged} reminded again"


# ----------------------------------------------------------------- the commands


def main(argv: list[str], env: dict[str, str] | None = None) -> int:
    env = dict(os.environ) if env is None else env
    github = GitHub(env["GITHUB_REPOSITORY"], env["GITHUB_TOKEN"])
    now = datetime.now(UTC)
    if len(argv) == 2 and argv[0] == "health":
        url = argv[1]
        body = read_health(url, token=env.get("OTC_STATUS_TOKEN", "").strip())
        problems = problems_in(body, now)
        detail = f"Checked {url}/healthz" + (
            f" (commit {str(body.get('commit'))[:12]})." if body else "."
        )
        sync(github, TEST, [], "The test is over.", now)
        done = sync(github, SERVER, problems, detail, now)
        if count := escalate(github, now):
            done += f", told the owner of {count} lasting alert(s)"
    elif argv == ["reminders"]:
        listed = json.loads(REMINDERS.read_text(encoding="utf-8"))
        problems, done = [], remind(github, listed, now)
    elif len(argv) == 2 and argv[0] == "test":
        problems, done = [], test_alarm(github, argv[1], now)
    elif len(argv) == 4 and argv[0] == "job" and argv[1] in JOBS and argv[2] in ("failed", "ok"):
        problems = [JOBS[argv[1]]] if argv[2] == "failed" else []
        done = job_alert(github, argv[1], argv[2], argv[3], now)
    elif len(argv) == 3 and argv[0] == "deploy" and argv[1] in ("failed", "ok"):
        run = argv[2]
        problems = (
            [
                trouble(
                    "Deploy",
                    "Nobody notices yet, but the newest version did not reach the server: "
                    "the deploy failed, was rolled back, was blocked by a failed check, or "
                    "was put off because drafts were under way.",
                    "If the next night's try does not close this, start a Claude thread "
                    "with this issue's link.",
                )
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
