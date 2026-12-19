"""``ontheclock keepers fit``: fit and check the keeper calculator's numbers on a crawl.

    ontheclock keepers fit --corpus data/sleeper-big \\
        --projections 2024=projections-2024.json --projections 2025=projections-2025.json \\
        --projections 2026=projections-2026.json \\
        --stats 2024=stats-2024.json --stats 2025=stats-2025.json --stats 2026=stats-2026.json \\
        --test 2026

``--projections`` are Sleeper's season projections payloads (``sleeper projections
--save``): their ADP lists place the players and their points value them. ``--stats``
are the seasons' real points (``sleeper stats``), for the check of kept players. Seasons
other than ``--test`` are fitted on; ``--test`` is only checked. Prints the report
(:mod:`ontheclock.recommend.keeper_odds`); nothing is written.
"""

from __future__ import annotations

import argparse
import json
import re
from collections.abc import Callable, Mapping, Sequence
from functools import cache
from pathlib import Path

from ontheclock.adapters.sleeper.projections import SleeperStatRow, listed_places, season_baselines
from ontheclock.domain.models import ScoringSettings
from ontheclock.prediction.corpus import CorpusDraft, read_drafts
from ontheclock.recommend import keeper_odds as ko
from ontheclock.recommend.keepers import KeeperSettings
from ontheclock.valuation.value import Baseline

SEASON_FILE = re.compile(r"(\d{4})=(.+)")
MAX_DRAFTS = 2_000_000


def add_parser(groups: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    keepers = groups.add_parser("keepers", help="keeper calculator: fit and check its numbers")
    commands = keepers.add_subparsers(dest="command", required=True)
    fit = commands.add_parser("fit", help="fit who lasts and a pick's worth; check on --test")
    fit.add_argument("--corpus", type=Path, required=True, help="crawled Sleeper drafts")
    fit.add_argument("--projections", action="append", required=True, help="SEASON=FILE")
    fit.add_argument("--stats", action="append", default=[], help="SEASON=FILE (real points)")
    fit.add_argument("--test", required=True, help="the season to check on, not fit on")
    fit.add_argument("--seed", type=int, default=0)


def _season_files(values: Sequence[str], flag: str) -> dict[str, Path]:
    files: dict[str, Path] = {}
    for value in values:
        match = SEASON_FILE.fullmatch(value)
        if match is None or not Path(match[2]).is_file():
            raise SystemExit(f"{flag} {value!r}: give SEASON=FILE of an existing file")
        files[match[1]] = Path(match[2])
    return files


def _rows(path: Path) -> list[SleeperStatRow]:
    return [SleeperStatRow.model_validate(row) for row in json.loads(path.read_text("utf-8"))]


def _sources(
    files: Mapping[str, Path],
) -> tuple[ko.Places, Callable[[str, float], Sequence[Baseline] | None]]:
    rows = {season: _rows(path) for season, path in files.items()}

    @cache
    def places(season: str, field: str) -> Mapping[str, float]:
        return listed_places(rows[season], field) if season in rows else {}

    @cache
    def baselines(season: str, ppr: float) -> Sequence[Baseline] | None:
        if season not in rows:
            return None
        return season_baselines(rows[season], ScoringSettings(points_per_reception=ppr)).baselines

    def places_for(draft: CorpusDraft) -> Mapping[str, float] | None:
        return places(draft.season, ko.list_field(draft)) or None

    return places_for, baselines


def run(args: argparse.Namespace) -> int:
    projections = _season_files(args.projections, "--projections")
    if args.test not in projections:
        raise SystemExit(f"--test {args.test}: no --projections for it")
    if not args.corpus.exists():
        raise SystemExit(f"--corpus {args.corpus} does not exist")
    places_for, baselines = _sources(projections)
    _, real = _sources(_season_files(args.stats, "--stats")) if args.stats else (None, None)
    drafts = [d for d in read_drafts(args.corpus) if d.season in projections and ko.usable(d)]
    train = [d for d in drafts if d.season != args.test]
    test = [d for d in drafts if d.season == args.test]
    for line in _report(args, train, test, places_for, baselines, real):
        print(line)
    return 0


def _report(
    args: argparse.Namespace,
    train: list[CorpusDraft],
    test: list[CorpusDraft],
    places_for: ko.Places,
    baselines: Callable[[str, float], Sequence[Baseline] | None],
    real: Callable[[str, float], Sequence[Baseline] | None] | None,
) -> list[str]:
    lines = [f"Fitted on {len(train):,} drafts, checked on {len(test):,} ({args.test})."]
    odds = ko.fit_odds(ko.examples(train, places_for, seed=args.seed))
    lines.append(f"\n1. Who lasts: {odds}")
    held = ko.examples(test, places_for, seed=args.seed)
    lines += ko.odds_report("first guess on the test season", ko.START, held)
    lines += ko.odds_report("fitted on the test season", odds, held)
    keeper_test = [d for d in test if ko.is_keeper_league(d)]
    lines += ko.odds_report(
        "fitted on its keeper leagues", odds, ko.examples(keeper_test, places_for)
    )
    values = ko.values_from(baselines)
    fit_on = ko.worth_samples(
        [d for d in train if ko.is_keeper_league(d)], places_for, values, odds
    )
    scale, base = ko.fit_worth(fit_on)
    lines.append(f"\n2. A pick's worth in keeper leagues: {scale} x expected best + {base}")
    held_worth = ko.worth_samples(keeper_test, places_for, values, odds, seed=args.seed)
    lines += ko.worth_report(f"keeper leagues of {args.test}", held_worth, scale, base)
    if real is not None:
        settings = KeeperSettings(odds=odds, worth_scale=scale, worth_base=base)
        keepers = [d for d in train + test if ko.is_keeper_league(d)]
        checks = ko.kept_checks(keepers, places_for, values, ko.values_from(real), settings)
        lines.append("\n3. Kept players, every season (surplus fitted as above):")
        lines += ko.kept_report(checks, seed=args.seed)
    return lines
