"""What the in-season run reads, checked before anything else happens."""

from __future__ import annotations

import csv
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

from ontheclock.adapters.sleeper.projections import SleeperStatRow
from ontheclock.domain.enums import Position
from ontheclock.inseason.seasons import LeagueSeason, read_seasons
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
    return Season(year, weekly, preseason, _reports(paths.nflverse, year), lines)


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
    """Name and size of every input file, so a run is only resumed on the same ones."""
    found: dict[str, object] = {
        "seasons": [(p.name, p.stat().st_size) for p in shard_files(paths.seasons)],
        "weekly_stats": sorted(
            (p.name, p.stat().st_size) for p in paths.weekly_stats.glob("*.json")
        ),
    }
    for name, path in (("projections", paths.projections), ("games", paths.games)):
        found[name] = (path.name, path.stat().st_size)
    found["nflverse"] = sorted(
        (str(p.relative_to(paths.nflverse)), p.stat().st_size)
        for p in paths.nflverse.glob("*/*.csv")
    )
    return found
