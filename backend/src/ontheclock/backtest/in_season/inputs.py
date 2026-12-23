"""What the in-season run reads, checked before anything else happens."""

from __future__ import annotations

import csv
import hashlib
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

from ontheclock.adapters.sleeper.projections import SleeperStatRow
from ontheclock.domain.enums import Position
from ontheclock.inseason.seasons import LeagueSeason, read_seasons
from ontheclock.nflverse.cache import Cache
from ontheclock.prediction.corpus import shard_files
from ontheclock.sealed import in_tune_part, is_left_out
from ontheclock.waivers.cli import MAX_PAYLOAD_BYTES, _payload, _reports, _weekly
from ontheclock.waivers.form import FormWeights
from ontheclock.waivers.matchup import Game
from ontheclock.waivers.reports import SeasonReports
from ontheclock.waivers.stream_replay import season_lines

FIT_2025_WEIGHTS = {
    Position.QB: FormWeights(prior_games=1.5, recency=0.8, result_share=0.25, prior_scale=1.1),
    Position.RB: FormWeights(prior_games=1.5, recency=0.75, result_share=0.0, prior_scale=1.2),
    Position.WR: FormWeights(prior_games=3.0, recency=0.85, result_share=0.75, prior_scale=1.0),
    Position.TE: FormWeights(prior_games=4.0, recency=0.95, result_share=0.0, prior_scale=1.2),
}
"""The form estimate's weights fitted on 2025 only (docs/IN_SEASON_TEST_2026.md, "What
isn't clean"). Every verdict uses them; the page's own were fitted with 2026 in view."""

VERDICT = "fit2025"
PAGE = "page"
WEIGHTS = {VERDICT: FIT_2025_WEIGHTS, PAGE: None}
"""The two sets every question is answered with; ``None``: the page's own."""

WEEKS_NEEDED = 17
"""Weeks of results a season needs: the last week a fantasy final is played."""


@dataclass(frozen=True)
class Paths:
    seasons: Path
    """``sleeper seasons`` output."""
    weekly_stats: Path
    projections: Path
    nflverse: Path
    games: Path


@dataclass(frozen=True)
class Season:
    """One season's numbers, shared by every league of it."""

    year: str
    weekly: list[list[SleeperStatRow]]
    preseason: list[SleeperStatRow]
    reports: SeasonReports
    lines: dict[int, dict[str, Game]]


def load(paths: Paths, year: str) -> Season:
    """Read and check everything but the leagues; stops with what is wrong."""
    if not shard_files(paths.seasons):
        raise SystemExit(f"no league seasons in {paths.seasons}")
    weekly = _weekly(paths.weekly_stats, year)
    for week, found in enumerate(weekly, start=1):
        _check_rows(found, year, "stat", f"week {week} of --weekly-stats")
    if len(weekly) < WEEKS_NEEDED:
        raise SystemExit(
            f"{paths.weekly_stats} has weekly stats of {year} up to week {len(weekly)}; "
            f"the run needs weeks 1 to {WEEKS_NEEDED}"
        )
    if not paths.games.is_file() or paths.games.stat().st_size > MAX_PAYLOAD_BYTES:
        raise SystemExit(f"--games: no schedule file at {paths.games}")
    with paths.games.open(newline="", encoding="utf-8") as handle:
        lines = season_lines(csv.DictReader(handle), int(year))
    if not lines:
        raise SystemExit(f"{paths.games} has no {year} weeks")
    preseason = _payload(paths.projections)
    if not preseason:
        raise SystemExit(f"{paths.projections} is empty")
    _check_rows(preseason, year, "proj", "--projections")
    if any(row.week is not None for row in preseason):
        raise SystemExit("--projections: these are one week's numbers, not the preseason's")
    reports = _reports(paths.nflverse, year)
    _check_fresh(paths.nflverse, year)
    return Season(year, weekly, preseason, reports, lines)


def _check_fresh(root: Path, year: str) -> None:
    """The injury and roster tables reach the last week played: ``nflverse fetch``
    keeps a file that is already there, so one fetched in December may stop at week 15."""
    cache = Cache(root)
    for table in ("injuries", "weekly_rosters"):
        last = max(
            (int(row["week"]) for row in cache.rows(table, int(year)) if row["game_type"] == "REG"),
            default=0,
        )
        if last < WEEKS_NEEDED:
            raise SystemExit(
                f"{root}: the {year} {table} table stops at week {last}; the run plays up to "
                f"week {WEEKS_NEEDED}. Run: ontheclock nflverse fetch --out {root} "
                f"--seasons {year} --tables injuries weekly_rosters --force"
            )


def _check_rows(rows: list[SleeperStatRow], year: str, category: str, what: str) -> None:
    """Every row is of ``year`` and of ``category``: ``proj`` or ``stat``."""
    seasons = {row.season for row in rows}
    kinds = {row.category for row in rows}
    if seasons - {year} or kinds - {category}:
        raise SystemExit(
            f"{what}: expected {category!r} rows of {year}, found "
            f"{sorted(map(str, kinds))} rows of {sorted(map(str, seasons))}"
        )


def sha256(path: Path) -> str:
    with path.open("rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()


def leagues(paths: Paths, year: str, *, sealed: bool) -> Iterator[LeagueSeason]:
    """The leagues the run may read, one at a time, each once. ``sealed``: the one
    look, which reads the sealed leagues and no open one. Otherwise the tune part."""
    seen: set[str] = set()
    for season in read_seasons(paths.seasons, open_seal=sealed):
        if season.season != year or season.league_hash in seen:
            continue
        seen.add(season.league_hash)
        if is_left_out(season.season, season.league_hash):
            continue
        if in_tune_part(_Key(season.league_hash)) != sealed:
            yield season


@dataclass(frozen=True)
class _Key:
    draft_hash: str


def fingerprint(paths: Paths) -> dict[str, object]:
    """Name and content hash of every input file, so a run is only gone on from over
    the same ones."""
    files = {
        "seasons": shard_files(paths.seasons),
        "weekly_stats": sorted(paths.weekly_stats.glob("*.json")),
        "nflverse": sorted(paths.nflverse.glob("*/*.csv")),
        "projections": [paths.projections],
        "games": [paths.games],
    }
    return {name: [(p.name, sha256(p)) for p in found] for name, found in files.items()}
