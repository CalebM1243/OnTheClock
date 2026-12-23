"""Save Sleeper's weekly results or projections, one file per week (docs/CAPTURES.md).

A saved week is evidence a backtest relies on, so a file is written whole or not at all,
only once the week's games are over, and never over one already there. A list beside
the files (:data:`READ_LOG`) says when each was read and what it holds.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Callable, Sequence
from datetime import UTC, date, datetime, time, timedelta
from pathlib import Path
from typing import Any, Literal, Protocol

from ontheclock.adapters.errors import AdapterError
from ontheclock.adapters.sleeper.projections import STAT_ROWS
from ontheclock.inseason.capture import NflState, check_state
from ontheclock.inseason.leak import CUTOFF_HOUR

Kind = Literal["stats", "projections"]

READ_LOG = "read-log.jsonl"
PROJECTIONS_FOLDER = "projections"
MIN_ROWS = 100
"""Fewer players than this who played (or have projected points) is not a whole week."""
MIN_TEAMS = 24
"""At most six of the 32 teams have a bye in one week."""
MAX_FAILURES_IN_A_ROW = 3


class WeekError(Exception):
    """Why a week was not saved."""


class Reader(Protocol):
    async def get_raw_nfl_state(self) -> Any: ...
    async def get_raw_week_stats(self, season: str, week: int, *, fresh: bool = False) -> Any: ...
    async def get_raw_week_projections(self, season: str, week: int) -> Any: ...


def last_week(season: str) -> int:
    """The regular season went from 17 weeks to 18 in 2021."""
    return 18 if int(season) >= 2021 else 17


def _calendar_says_over(season: str, week: int, state: NflState) -> bool:
    """Whether Sleeper's calendar allows that the week is over. In the off season of the
    same year it can't say (before or after), so the rows' game days decide."""
    if int(season) != int(state.season):
        return int(season) < int(state.season)
    if state.season_type == "regular":
        return week < state.week
    return state.season_type in ("post", "off")


def _count(value: Any) -> float:
    return value if isinstance(value, int | float) and not isinstance(value, bool) else 0


def check_week(
    raw: Any, kind: Kind, season: str, week: int, state: NflState, now: datetime
) -> None:
    """Raise :class:`WeekError` unless ``raw`` is the whole of a finished week."""
    if not isinstance(raw, list) or not raw:
        raise WeekError("Sleeper sent no list of players")
    try:
        STAT_ROWS.validate_python(raw)  # what reads the file later
    except ValueError:
        raise WeekError("the answer is not a list of player rows") from None
    for row in raw:
        if str(row.get("season")) != season or row.get("week") != week:
            raise WeekError("the answer holds another season's or week's rows")
        if row.get("season_type", "regular") != "regular":
            raise WeekError("the answer is not regular-season rows")
    if kind == "stats":
        full = [r for r in raw if any(_count(r["stats"].get(n)) for n in ("gp", "gms_active"))]
    else:
        full = [r for r in raw if _count(r["stats"].get("pts_ppr")) > 0]
    teams = {row.get("team") for row in full if row.get("team")}
    if len(full) < MIN_ROWS or len(teams) < MIN_TEAMS:
        what = "who played" if kind == "stats" else "with projected points"
        raise WeekError(f"only {len(full)} players {what}, from {len(teams)} teams")
    days = []
    for row in raw:
        try:
            days.append(date.fromisoformat(str(row.get("date"))))
        except ValueError:
            continue
    if not days:
        if state.season_type == "off" and season == state.season:
            raise WeekError("no game days to show that the week's games are over")
    elif now < datetime.combine(max(days) + timedelta(days=1), time(CUTOFF_HOUR), UTC):
        raise WeekError("the week's games are not all over; run it again later")


def _target(folder: Path, season: str, week: int, again: bool, now: datetime) -> Path | None:
    """Where to write, or ``None`` when the week is there and not asked for again."""
    plain = folder / f"{season}-w{week:02d}.json"
    if not plain.exists():
        return plain
    if not again:
        return None
    for stamp in (f"{now:%Y%m%d}", f"{now:%Y%m%dT%H%M%SZ}"):
        dated = plain.with_name(f"{plain.stem}-{stamp}.json")
        if not dated.exists():
            return dated
    raise WeekError(f"{dated.name} is already there")


def _write(target: Path, kind: Kind, season: str, week: int, raw: list[Any], now: datetime) -> None:
    body = (json.dumps(raw) + "\n").encode("utf-8")
    target.parent.mkdir(parents=True, exist_ok=True)
    partial = target.with_name(target.name + ".part")
    try:
        partial.write_bytes(body)
        if target.exists():
            raise WeekError(f"{target.name} is already there")
        partial.rename(target)
    finally:
        partial.unlink(missing_ok=True)
    entry = {
        "file": target.name,
        "kind": kind,
        "season": season,
        "week": week,
        "readAt": now.isoformat(timespec="seconds"),
        "bytes": len(body),
        "sha256": hashlib.sha256(body).hexdigest(),
        "rows": len(raw),
    }
    log_file = target.parent / READ_LOG
    # A line cut off earlier must not swallow this one.
    cut = log_file.exists() and not log_file.read_bytes().endswith(b"\n")
    with log_file.open("a", encoding="utf-8", newline="\n") as out:
        out.write(("\n" if cut else "") + json.dumps(entry) + "\n")


async def save_weeks(
    reader: Reader,
    kind: Kind,
    seasons: Sequence[str],
    weeks: Sequence[int],
    out: Path,
    *,
    again: bool,
    clock: Callable[[], datetime],
    say: Callable[[str], None],
) -> bool:
    """Save every asked week that is not there yet; ``False`` when any was not saved.
    Results go to ``out``, projections to its ``projections`` folder."""
    folder = out if kind == "stats" else out / PROJECTIONS_FOLDER
    state, _ = check_state(await reader.get_raw_nfl_state())
    failures = in_a_row = 0
    for season in seasons:
        for week in weeks:
            name = f"{kind} {season} week {week}"
            if week > last_week(season):
                say(f"{name}: skipped, that season had {last_week(season)} weeks")
                continue
            try:
                target = _target(folder, season, week, again, clock())
                if target is None:
                    say(f"{name}: skipped, already saved (--again reads it anew)")
                    continue
                if not _calendar_says_over(season, week, state):
                    raise WeekError("the week's games are not all over; run it again later")
                if kind == "stats":
                    raw = await reader.get_raw_week_stats(season, week, fresh=True)
                else:
                    raw = await reader.get_raw_week_projections(season, week)
                now = clock()
                check_week(raw, kind, season, week, state, now)
                _write(target, kind, season, week, raw, now)
            except (AdapterError, WeekError) as exc:
                say(f"{name}: not saved: {exc}")
                failures += 1
                # A week refused for its own content says nothing about the next one.
                in_a_row = in_a_row + 1 if isinstance(exc, AdapterError) else 0
                if in_a_row >= MAX_FAILURES_IN_A_ROW:
                    say("stopping: Sleeper failed several times in a row")
                    return False
                continue
            in_a_row = 0
            say(f"{name}: wrote {target} ({len(raw)} rows)")
    return failures == 0
