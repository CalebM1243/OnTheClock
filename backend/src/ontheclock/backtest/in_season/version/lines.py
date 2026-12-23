"""The betting lines as they stood before each look, from the public git history of
nflverse's ``games.csv`` (which is overwritten in place): the tested builder's rules.

Wednesday's is the last copy committed before 07:00 UTC that day, Sunday's the last
before 15:00 UTC. Get the history with
``git clone --filter=blob:none --no-checkout https://github.com/nflverse/nfldata``."""

from __future__ import annotations

import bisect
import csv
import io
import json
import shutil
import subprocess
from collections.abc import Callable
from datetime import UTC, date, datetime, time, timedelta
from pathlib import Path

from ontheclock.backtest.in_season.version.tables import WEEKS

GAMES = "data/games.csv"
KEPT = (
    "week", "home_team", "away_team", "spread_line", "total_line", "home_qb_id",
    "away_qb_id", "home_score", "roof", "gameday", "gametime", "location", "game_type",
)  # fmt: skip
LOOKS = {"wed": timedelta(hours=-17), "sun": timedelta(hours=87)}
"""From 00:00 UTC of week 1's Thursday (plus a week for each week after)."""
GIT_WAIT_S = 600

Git = Callable[..., str]


def _git(clone: Path) -> Git:
    program = shutil.which("git")
    if program is None:
        raise SystemExit("building the lines needs git")

    def run(*args: str) -> str:
        done = subprocess.run(  # noqa: S603 - fixed program, no shell
            [program, "-C", str(clone), *args],
            capture_output=True,
            text=True,
            timeout=GIT_WAIT_S,
        )
        if done.returncode:
            raise SystemExit(f"git {args[0]} failed in {clone}")
        return done.stdout

    return run


def _rows(text: str, season: str) -> list[dict[str, str]]:
    return [
        r
        for r in csv.DictReader(io.StringIO(text))
        if r.get("season") == season and r.get("game_type") == "REG"
    ]


def first_thursday(rows: list[dict[str, str]]) -> datetime:
    """00:00 UTC of the Thursday of week 1 (the season may open a day earlier)."""
    days = [date.fromisoformat(r["gameday"]) for r in rows if r["week"] == "1"]
    if not days:
        raise SystemExit("the schedule has no week 1")
    opener = min(days)
    return datetime.combine(opener + timedelta(days=3 - opener.weekday()), time(), UTC)


def build(clone: Path, season: str, *, now: datetime | None = None) -> dict[str, object]:
    """``{"season", "weeks": {week: {look: rows}}}``; only looks already past."""
    git = _git(clone)
    commits = sorted(
        (int(at), commit)
        for at, commit in (
            line.split() for line in git("log", "--format=%ct %H", "--", GAMES).splitlines()
        )
    )
    if not commits:
        raise SystemExit(f"{clone} has no history of {GAMES}")
    times = [at for at, _ in commits]
    read: dict[str, list[dict[str, str]]] = {}

    def rows(commit: str) -> list[dict[str, str]]:
        if commit not in read:
            read[commit] = _rows(git("show", f"{commit}:{GAMES}"), season)
        return read[commit]

    thursday = first_thursday(rows(commits[-1][1]))
    now = now or datetime.now(UTC)
    weeks: dict[str, dict[str, list[dict[str, str | None]]]] = {}
    for week in range(1, WEEKS + 1):
        for look, offset in LOOKS.items():
            at = thursday + timedelta(weeks=week - 1) + offset
            i = bisect.bisect_right(times, int(at.timestamp())) - 1
            if at > now or i < 0:
                continue
            weeks.setdefault(str(week), {})[look] = [
                {k: r.get(k) for k in KEPT} for r in rows(commits[i][1])
            ]
    return {"season": season, "weeks": weeks}


def write(clone: Path, season: str, out: Path) -> str:
    data = build(clone, season)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(data), "utf-8")
    weeks = data["weeks"]
    assert isinstance(weeks, dict)  # noqa: S101 - built above
    return f"{len(weeks)} weeks of {season} lines written to {out}"
