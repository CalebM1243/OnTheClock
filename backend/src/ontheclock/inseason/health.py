"""Is the capture keeping up? Read from the manifest alone, so it holds however the
captures were run (the server's loop, or the command by hand).

* ``off``: not the season (by Sleeper's calendar and by the date): nothing is owed.
  From April to July only the weekly copy of the coming season's projections is owed:
  ``late`` once none has been saved for :data:`SPRING_STALE`.
* ``ok``: every regular-season week so far has its projections, and nothing is stale.
* ``late``: something owed is missing or stale; the note says what. A daily GitHub
  workflow fails on it during the season, which emails the repository's owner
  (``.github/workflows/captures-health.yml``).
* ``full``: the store is close to its size limit and will soon refuse to save.
"""

from __future__ import annotations

import shutil
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Literal

from ontheclock.adapters.sleeper.snapshots import in_window
from ontheclock.inseason.capture import LAST_REGULAR_WEEK, SPRING_WINDOW, NflState
from ontheclock.inseason.store import Capture, CaptureStore, utc

SEASON_DATES = ("09-08", "01-10")
"""When an NFL regular season is surely under way: the calendar must be read then. Week 18 of
2026 is played on 9 and 10 January 2027, the latest it can be."""
STATE_STALE = timedelta(hours=36)
THIS_WEEK_STALE = timedelta(hours=30)
PLAYERS_STALE = timedelta(hours=50)
PRESEASON_DATES = ("08-01", "09-07")
"""From 1 August to the eve of the regular season's surely-on dates: this year's season
projections are owed daily (the 2027 tests stand on them)."""
SPRING_STALE = timedelta(days=9)
"""A weekly capture with two days to retry; also the grace after 1 April."""
FULL_SHARE = 0.95
DISK_FULL_FACTOR = 1.2
"""``full`` too when the disk has less than this times the store's free-space floor left:
the store refuses to save at the floor, which on a shared volume can come before its own
size limit."""

HealthStatus = Literal["off", "ok", "late", "full"]


@dataclass(frozen=True)
class Health:
    status: HealthStatus
    note: str


def health(store: CaptureStore, now: datetime) -> Health:
    now = utc(now)
    if store.stored_bytes() >= FULL_SHARE * store.max_bytes:
        return Health("full", f"the store is near its {store.max_bytes // 1_000_000} MB limit")
    try:
        free = shutil.disk_usage(store.root).free
    except OSError:
        free = None
    if free is not None and free < DISK_FULL_FACTOR * store.min_free_bytes:
        return Health(
            "full",
            f"the disk has {free // 1_000_000} MB free; saving stops at "
            f"{store.min_free_bytes // 1_000_000} MB",
        )
    return judge(store.entries(), now)


def judge(entries: Sequence[Capture], now: datetime) -> Health:
    if in_window(now.date(), SPRING_WINDOW):
        return _spring(entries, now)
    states = [c for c in entries if c.kind == "state"]
    latest = max(states, key=lambda c: c.taken_at) if states else None
    if in_window(now.date(), PRESEASON_DATES):
        state = NflState.from_info(latest.info) if latest else None
        fresh = latest is not None and now - latest.taken_at <= STATE_STALE
        if not (
            fresh and state and state.season == str(now.year) and state.season_type == "regular"
        ):
            return _preseason(entries, states, latest, now)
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


def _spring(entries: Sequence[Capture], now: datetime) -> Health:
    season = str(now.year)
    saved = max(
        (c.taken_at for c in entries if c.kind == "season-projections" and c.key == season),
        default=None,
    )
    if saved is not None and now - saved <= SPRING_STALE:
        return Health("ok", f"{season} season projections saved {saved:%Y-%m-%d}")
    opened = now.replace(month=4, day=1, hour=0, minute=0, second=0, microsecond=0)
    if now - opened < SPRING_STALE:
        return Health("off", "the first spring capture is not due yet")
    return Health("late", f"{season} season projections not saved in {SPRING_STALE.days} days")


def _preseason(
    entries: Sequence[Capture], states: Sequence[Capture], latest: Capture | None, now: datetime
) -> Health:
    """1 August until the regular season is on: this year's season projections must be at
    most :data:`PLAYERS_STALE` old (on 1 to 3 August the weekly spring copy still counts),
    whatever the calendar says. Past 3 August the calendar itself must have been read in
    :data:`STATE_STALE` (without it nothing but those projections is saved). Player status
    is owed once the calendar has said this year's ``pre`` or ``regular``, even when the
    calendar is stale after that."""
    season = str(now.year)
    early = now.month == 8 and now.day <= 3
    grace = SPRING_STALE if early else PLAYERS_STALE
    saved = max(
        (c.taken_at for c in entries if c.kind == "season-projections" and c.key == season),
        default=None,
    )
    problems = []
    if saved is None or now - saved > grace:
        problems.append(f"{season} season projections not saved in {_hours(grace)} h")
    if not early and (latest is None or now - latest.taken_at > STATE_STALE):
        since = f"since {latest.taken_at:%Y-%m-%d %H:%M} UTC" if latest else "ever"
        problems.append(f"Sleeper's NFL calendar not read {since}")
    turned = any(
        (s := NflState.from_info(c.info))
        and s.season == season
        and s.season_type in ("pre", "regular")
        for c in states
    )
    if turned:
        players = max((c.taken_at for c in entries if c.kind == "players"), default=None)
        if players is None or now - players > PLAYERS_STALE:
            problems.append(f"player status not saved in {_hours(PLAYERS_STALE)} h")
    if problems:
        return Health("late", "; ".join(problems))
    return Health("ok", f"{season} season projections saved {saved:%Y-%m-%d}")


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
    missed = [w for w in range(first, week) if not _kept_in_time(entries, states, state.season, w)]
    if missed:
        problems.append("missed week " + ", ".join(str(w) for w in missed))
    if problems:
        return Health("late", "; ".join(problems))
    return Health("ok", f"{state.season} week {week}")


def _kept_in_time(
    entries: Sequence[Capture], states: Sequence[Capture], season: str, week: int
) -> bool:
    """Was ``week`` saved while it was next week or this week? Copies taken further ahead
    (the later weeks) don't count: they are not what was known when it was played."""
    near = [
        c.taken_at
        for c in states
        if (s := NflState.from_info(c.info)) and s.season == season
        if (s.season_type == "regular" and s.week in (week - 1, week))
        or (s.season_type == "pre" and week == 1)
    ]
    if not near:
        return False
    since = min(near)
    key = f"{season}/w{week:02d}"
    return any(
        c.kind == "week-projections" and c.key == key and c.taken_at >= since for c in entries
    )


def _hours(gap: timedelta) -> int:
    return int(gap.total_seconds() // 3600)
