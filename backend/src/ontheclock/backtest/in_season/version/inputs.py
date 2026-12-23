"""The files question 7 reads beside the other questions', checked before anything runs.

* ``--weekly-projections``: Sleeper's stored numbers, ``<season>-wNN.json``.
* ``--lines``: ``{"season": "2026", "weeks": {"1": {"wed": [...], "sun": [...]}}}``, the
  schedule file's rows as they stood before each look.
* ``--forecast``: CSV ``player,week,ahead,app,new``, the Wednesday forecast's rows.

The forecast holds expert ranks' effect and is private; none of it is printed."""

from __future__ import annotations

import csv
import json
import math
from dataclasses import dataclass
from pathlib import Path

from ontheclock.backtest.in_season.inputs import FIT_2025_WEIGHTS, Paths, sha256
from ontheclock.backtest.in_season.inputs import Season as Loaded
from ontheclock.backtest.in_season.version import tables
from ontheclock.backtest.in_season.version.knowledge import FORECAST_WEEKS
from ontheclock.backtest.in_season.version.league import Forecasts, Season
from ontheclock.waivers.cli import _payload
from ontheclock.waivers.matchup import Game, parse_week

MAX_FILE_BYTES = 100 * 1024 * 1024
LINE_LOOKS = ("wed", "sun")


@dataclass(frozen=True)
class VersionPaths:
    projections: Path
    lines: Path
    forecast: Path
    live_forecast: Path | None = None
    """The forecast with the page's own weights: reported only."""
    own_numbers: bool = False
    """``sleeper leak-check`` didn't clear the weekly numbers: the version without
    Sleeper's number carries the verdict."""


def _check(path: Path, what: str) -> None:
    if not path.is_file():
        raise SystemExit(f"{what}: no file at {path}")
    if path.stat().st_size > MAX_FILE_BYTES:
        raise SystemExit(f"{what}: {path} is larger than {MAX_FILE_BYTES // 2**20} MB")


def read_forecast(path: Path, what: str = "--forecast") -> Forecasts:
    _check(path, what)
    app: dict[tuple[str, int, int], float] = {}
    new: dict[tuple[str, int, int], float] = {}
    with path.open(newline="", encoding="utf-8") as handle:
        for row in csv.DictReader(handle):
            try:
                key = (row["player"], int(row["week"]), int(row["ahead"]))
                numbers = float(row["app"]), float(row["new"])
            except (KeyError, TypeError, ValueError):
                raise SystemExit(f"{what}: a row without player, week, ahead, app, new") from None
            if not 0 <= key[2] < FORECAST_WEEKS or not all(map(math.isfinite, numbers)):
                raise SystemExit(f"{what}: a row out of range")
            if key in new:
                raise SystemExit(f"{what}: a row repeats")
            app[key], new[key] = numbers
    missing = sorted(set(range(2, tables.WEEKS + 1)) - {week for _, week, _ in new})
    if missing:
        raise SystemExit(f"{what}: no rows for weeks {missing}")
    return Forecasts(app, new)


def read_lines(path: Path, year: str) -> dict[tuple[int, str], dict[str, Game]]:
    _check(path, "--lines")
    data = json.loads(path.read_text("utf-8"))
    if data.get("season") != year:
        raise SystemExit(f"--lines: not the {year} season's")
    out = {}
    for week in range(1, tables.WEEKS + 1):
        held = data["weeks"].get(str(week), {})
        for look in LINE_LOOKS:
            rows = [{**r, "season": year} for r in held.get(look, ())]
            games = parse_week(rows, int(year), week)
            if not games:
                raise SystemExit(f"--lines: week {week} has no whole slate at {look!r}")
            out[week, look] = games
    return out


def load_version(paths: Paths, loaded: Loaded, given: VersionPaths) -> Season:
    """Everything question 7 reads but the leagues. Nothing here compares a forecast
    with a result."""
    year = loaded.year
    if not paths.nflverse.is_dir():
        raise SystemExit(f"--nflverse: no folder at {paths.nflverse}")
    projections = {
        w: _payload(given.projections / f"{year}-w{w:02d}.json") for w in range(1, tables.WEEKS + 1)
    }
    for week, rows in projections.items():
        if {r.season for r in rows} - {year} or {r.category for r in rows} - {"proj"}:
            raise SystemExit(f"--weekly-projections: week {week} isn't {year} projections")
    table = tables.build(year, paths.weekly_stats, given.projections, paths.nflverse, paths.games)
    return Season(
        year,
        table,
        loaded.weekly[: tables.WEEKS],
        loaded.preseason,
        projections,
        loaded.reports,
        read_lines(given.lines, year),
        read_forecast(given.forecast),
        None
        if given.live_forecast is None
        else read_forecast(given.live_forecast, "--live-forecast"),
        FIT_2025_WEIGHTS,
    )


def manifest(given: VersionPaths) -> dict[str, object]:
    files = {"lines": given.lines, "forecast": given.forecast}
    if given.live_forecast is not None:
        files["live_forecast"] = given.live_forecast
    out: dict[str, object] = {name: sha256(path) for name, path in files.items()}
    out["weekly_projections"] = [
        (p.name, sha256(p)) for p in sorted(given.projections.glob("*.json"))
    ]
    out["own_numbers"] = given.own_numbers
    return out
