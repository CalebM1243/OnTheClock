"""Is the capture keeping up? Read from the manifest alone, so it holds however the
captures were run (the server's loop, or the command by hand).

* ``off``: not the season (by Sleeper's calendar and by the date): nothing is owed.
* ``ok``: every regular-season week so far has its projections, and nothing is stale.
* ``late``: something owed is missing or stale; the note says what. A daily GitHub
  workflow fails on it during the season, which emails the repository's owner
  (``.github/workflows/captures-health.yml``).
* ``full``: the store is close to its size limit and will soon refuse to save.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Literal

from ontheclock.adapters.sleeper.snapshots import in_window
from ontheclock.inseason.capture import LAST_REGULAR_WEEK, NflState
from ontheclock.inseason.store import Capture, CaptureStore, utc

SEASON_DATES = ("09-08", "01-08")
"""When an NFL regular season is surely under way: the calendar must be read then."""
STATE_STALE = timedelta(hours=36)
THIS_WEEK_STALE = timedelta(hours=30)
PLAYERS_STALE = timedelta(hours=50)
FULL_SHARE = 0.95

HealthStatus = Literal["off", "ok", "late", "full"]


@dataclass(frozen=True)
class Health:
    status: HealthStatus
    note: str


def health(store: CaptureStore, now: datetime) -> Health:
    now = utc(now)
    if store.stored_bytes() >= FULL_SHARE * store.max_bytes:
        return Health("full", f"the store is near its {store.max_bytes // 1_000_000} MB limit")
    return judge(store.entries(), now)


def judge(entries: Sequence[Capture], now: datetime) -> Health:
    states = [c for c in entries if c.kind == "state"]
    latest = max(states, key=lambda c: c.taken_at) if states else None
    in_season_dates = in_window(now.date(), SEASON_DATES)
    if latest is None or now - latest.taken_at > STATE_STALE:
        if in_season_dates:
            since = f"since {latest.taken_at:%Y-%m-%d %H:%M} UTC" if latest else "ever"
            return Health("late", f"Sleeper's NFL calendar not read {since}")
        return Health("off", "not the season")
    state = NflState.from_info(latest.info)
    if state is None or state.season_type != "regular":
        kind = state.season_type if state else "unknown"
        return Health("off" if not in_season_dates else "ok", f"Sleeper says {kind}")
    return _regular(entries, states, state, now)


def _regular(
    entries: Sequence[Capture], states: Sequence[Capture], state: NflState, now: datetime
) -> Health:
    def newest(kind: str, key: str) -> datetime | None:
        times = [c.taken_at for c in entries if c.kind == kind and c.key == key]
        return max(times, default=None)

    week = min(max(1, state.week), LAST_REGULAR_WEEK)
    problems = []
    this_week = newest("week-projections", f"{state.season}/w{week:02d}")
    if this_week is None or now - this_week > THIS_WEEK_STALE:
        problems.append(f"week {week} projections not saved in {_hours(THIS_WEEK_STALE)} h")
    players = newest("players", "nfl")
    if players is None or now - players > PLAYERS_STALE:
        problems.append(f"player status not saved in {_hours(PLAYERS_STALE)} h")
    seen = [
        s.week
        for c in states
        if (s := NflState.from_info(c.info)) and s.season == state.season
        if s.season_type == "regular"
    ]
    first = max(1, min(seen, default=week))
    missed = [
        w
        for w in range(first, week)
        if newest("week-projections", f"{state.season}/w{w:02d}") is None
    ]
    if missed:
        problems.append("missed week " + ", ".join(str(w) for w in missed))
    if problems:
        return Health("late", "; ".join(problems))
    return Health("ok", f"{state.season} week {week}")


def _hours(gap: timedelta) -> int:
    return int(gap.total_seconds() // 3600)
