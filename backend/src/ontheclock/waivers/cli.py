"""``ontheclock backtest waivers``: replay crawled league seasons (``sleeper seasons``)
with waiver strategies against the real managers. See docs/WAIVERS.md."""

from __future__ import annotations

import argparse
import json
import sys
from collections import OrderedDict
from collections.abc import Callable, Sequence
from pathlib import Path

from ontheclock.adapters.sleeper.projections import STAT_ROWS, SleeperStatRow
from ontheclock.backtest.scoring import league_scoring
from ontheclock.inseason.seasons import LeagueSeason, read_league_hashes, read_seasons
from ontheclock.waivers.backtest import WaiverBacktestConfig, run_waiver_backtest
from ontheclock.waivers.checks import ScoringCheck, leg_offset_check, scoring_check
from ontheclock.waivers.helper import Helper
from ontheclock.waivers.knowledge import Estimate, News
from ontheclock.waivers.projection_check import check_projections
from ontheclock.waivers.regression import FLAG_GAP
from ontheclock.waivers.regression_check import check_regression
from ontheclock.waivers.replay import Strategy
from ontheclock.waivers.stats import SeasonStats
from ontheclock.waivers.strategies import DoNothing, Late, SimpleRule

MAX_PAYLOAD_BYTES = 64 * 1024 * 1024
STATS_CACHE = 16
"""Scoring tables kept built at once (leagues mostly use a few standard ones)."""
STRATEGIES: dict[str, Callable[[], Strategy]] = {
    "nothing": DoNothing,
    "simple": SimpleRule,
    "helper": Helper,
    "late": lambda: Late(Helper(), name="late"),
}
"""``late``: the helper deciding claims on news a week old."""


def add_parser(commands: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    _add_projections_parser(commands)
    _add_regression_parser(commands)
    waivers = commands.add_parser(
        "waivers", help="replay real league seasons with waiver strategies vs real managers"
    )
    waivers.add_argument("--seasons", type=Path, required=True, help="`sleeper seasons` output")
    waivers.add_argument("--season", required=True, help="the season to replay, e.g. 2025")
    waivers.add_argument(
        "--weekly-stats",
        type=Path,
        required=True,
        help="folder of weekly stats payloads named <season>-w01.json ...",
    )
    waivers.add_argument(
        "--projections", type=Path, required=True, help="preseason season projections payload"
    )
    waivers.add_argument("--part", choices=("tune", "test"))
    waivers.add_argument(
        "--exclude",
        type=Path,
        action="append",
        default=[],
        help="another `sleeper seasons` folder whose leagues are left out (those used to "
        "tune: a later crawl finds them again); repeatable",
    )
    waivers.add_argument("--news", choices=[n.value for n in News], default=News.RESULTS.value)
    waivers.add_argument(
        "--strategies",
        default="nothing,simple,helper",
        help="comma-separated: nothing, simple, helper, late (the helper on week-old news)",
    )
    waivers.add_argument("--seats", type=int, help="seats per league (default: every seat)")
    waivers.add_argument("--max-leagues", type=int)
    waivers.add_argument(
        "--leg-offset", type=int, choices=(0, 1), help="default: what the data check finds"
    )
    waivers.add_argument("--seed", type=int, default=0)
    waivers.add_argument(
        "--usage",
        action="store_true",
        help="experiment: estimates also read running backs' snap-share trend "
        "(knowledge.rb_snap_gain, scaled to the league's points per reception)",
    )
    waivers.add_argument(
        "--handcuff",
        action="store_true",
        help="experiment: a team's second running back gains when the lead back is out "
        "(knowledge.HANDCUFF_SHARE of the lead's points per game)",
    )
    waivers.add_argument(
        "--estimate",
        choices=[e.value for e in Estimate],
        default=Estimate.FORM.value,
        help="how points per game and the chance to play are estimated (knowledge.Estimate)",
    )
    waivers.add_argument("--out", type=Path, help="write the report (with every seat) as JSON")


def _payload(path: Path) -> list[SleeperStatRow]:
    if not path.is_file():
        raise SystemExit(f"missing {path}")
    if path.stat().st_size > MAX_PAYLOAD_BYTES:
        raise SystemExit(f"{path} is larger than {MAX_PAYLOAD_BYTES // 2**20} MB")
    return STAT_ROWS.validate_json(path.read_bytes())


def _weekly(folder: Path, season: str) -> list[list[SleeperStatRow]]:
    """Weeks 1, 2, ... for as long as files exist (at least one)."""
    weeks: list[list[SleeperStatRow]] = []
    for week in range(1, 19):
        path = folder / f"{season}-w{week:02d}.json"
        if not path.is_file():
            break
        rows = _payload(path)
        if any(row.week not in (None, week) for row in rows):
            raise SystemExit(f"{path} holds another week's stats")
        weeks.append(rows)
    if not weeks:
        raise SystemExit(f"no {season}-w01.json in {folder}")
    return weeks


class _StatsCache:
    """Builds :class:`SeasonStats` once per scoring table."""

    def __init__(self, weekly: list[list[SleeperStatRow]], preseason: list[SleeperStatRow]) -> None:
        self._weekly = weekly
        self._preseason = preseason
        self._built: OrderedDict[str, SeasonStats] = OrderedDict()

    def __call__(self, season: LeagueSeason) -> SeasonStats:
        key = json.dumps(season.scoring, sort_keys=True)
        if key in self._built:
            self._built.move_to_end(key)
            return self._built[key]
        scoring = league_scoring(
            season.scoring.get("rec", 0.0),
            season.scoring.get("bonus_rec_te", 0.0),
            table=season.scoring,
        )
        stats = SeasonStats.build(self._weekly, self._preseason, scoring)
        self._built[key] = stats
        if len(self._built) > STATS_CACHE:
            self._built.popitem(last=False)
        return stats


SCORING_CHECK_LEAGUES = 500
"""How many leagues the scoring check reads: enough to show a scoring table that
doesn't match anywhere in the sample, without reading every player-week of a big run."""


def _scoring(
    seasons: Sequence[LeagueSeason], stats_for: Callable[[LeagueSeason], SeasonStats]
) -> ScoringCheck:
    total = ScoringCheck(0, 0)
    for season in seasons[:SCORING_CHECK_LEAGUES]:
        try:
            total += scoring_check(season, stats_for(season))
        except ValueError:
            continue  # the backtest counts it as left out
    return total


def _add_projections_parser(
    commands: argparse._SubParsersAction[argparse.ArgumentParser],
) -> None:
    check = commands.add_parser(
        "projections",
        help="score the in-season estimates (points per game, chance to play) on a season",
    )
    check.add_argument("--season", required=True, help="e.g. 2025")
    check.add_argument(
        "--weekly-stats",
        type=Path,
        required=True,
        help="folder of weekly stats payloads named <season>-w01.json ...",
    )
    check.add_argument(
        "--projections", type=Path, required=True, help="preseason season projections payload"
    )
    check.add_argument("--ppr", type=float, default=1.0, help="points per reception")
    check.add_argument("--last-week", type=int, default=17, help="last week scored")
    check.add_argument("--ahead", type=int, default=6, help="weeks ahead each estimate is scored")
    check.add_argument(
        "--estimates",
        default="simple,form",
        help="comma-separated, the first is the one the others are compared to",
    )
    check.add_argument("--out", type=Path, help="write the report as JSON")


def run_projections(args: argparse.Namespace) -> int:
    names = [n.strip() for n in args.estimates.split(",") if n.strip()]
    known = {e.value for e in Estimate}
    if not names or any(n not in known for n in names) or len(set(names)) != len(names):
        raise SystemExit(f"--estimates: pick from {', '.join(sorted(known))}, each once")
    if not 0.0 <= args.ppr <= 2.0:
        raise SystemExit("--ppr must be between 0 and 2")
    if not 2 <= args.last_week <= 18:
        raise SystemExit("--last-week must be between 2 and 18")
    stats = SeasonStats.build(
        _weekly(args.weekly_stats, args.season),
        _payload(args.projections),
        league_scoring(args.ppr),
    )
    try:
        report = check_projections(
            stats, [Estimate(n) for n in names], last_week=args.last_week, ahead=args.ahead
        )
    except ValueError as exc:
        raise SystemExit(str(exc)) from None
    print(f"{report.cases} player-weeks, {report.players} players, season {args.season}")
    for score in report.scores:
        print(f"{score.estimate}:")
        for metric, error in score.errors.items():
            diff = score.versus_first[metric]
            print(
                f"  {metric:9s} {error:8.3f}  vs {names[0]} {diff.mean:+.3f}"
                f" [{diff.low:+.3f}, {diff.high:+.3f}]"
            )
    if args.out is not None:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(json.dumps(report.to_json(), indent=2))
    return 0


def _add_regression_parser(
    commands: argparse._SubParsersAction[argparse.ArgumentParser],
) -> None:
    check = commands.add_parser(
        "regression",
        help="do sell-high / buy-low flags beat pricing players on points so far?",
    )
    check.add_argument("--season", required=True, help="e.g. 2025")
    check.add_argument(
        "--weekly-stats",
        type=Path,
        required=True,
        help="folder of weekly stats payloads named <season>-w01.json ...",
    )
    check.add_argument(
        "--projections", type=Path, required=True, help="preseason season projections payload"
    )
    check.add_argument("--ppr", type=float, default=1.0, help="points per reception")
    check.add_argument("--last-week", type=int, default=17, help="last week scored")
    check.add_argument(
        "--cuts", default="6,8,10", help="comma-separated weeks the flags are made after"
    )
    check.add_argument(
        "--gap", type=float, default=FLAG_GAP, help="points per game that make a flag"
    )
    check.add_argument("--out", type=Path, help="write the report as JSON")


def run_regression(args: argparse.Namespace) -> int:
    try:
        cuts = [int(c) for c in args.cuts.split(",") if c.strip()]
    except ValueError:
        raise SystemExit("--cuts: whole weeks, comma-separated") from None
    if not 0.0 <= args.ppr <= 2.0:
        raise SystemExit("--ppr must be between 0 and 2")
    if not 2 <= args.last_week <= 18:
        raise SystemExit("--last-week must be between 2 and 18")
    if not 0.5 <= args.gap <= 10.0:
        raise SystemExit("--gap must be between 0.5 and 10")
    weekly = _weekly(args.weekly_stats, args.season)[: args.last_week]
    stats = SeasonStats.build(weekly, _payload(args.projections), league_scoring(args.ppr))
    try:
        report = check_regression(stats, cuts=cuts, last_week=args.last_week, gap=args.gap)
    except ValueError as exc:
        raise SystemExit(str(exc)) from None
    print(
        f"{report.priced} player-cuts, season {args.season}: rest-of-season RMSE"
        f" points so far {report.rmse_so_far:.2f}, form {report.rmse_form:.2f}"
    )
    for kind, edge in report.edges.items():
        print(
            f"  {kind.value:4s} edge {edge.mean:+.2f} [{edge.low:+.2f}, {edge.high:+.2f}]"
            f" pts/game, {edge.players} players, {edge.flags} flags, {edge.hit:.0%} moved"
        )
    if args.out is not None:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(json.dumps(report.to_json(), indent=2))
    return 0


def _strategies(text: str) -> list[Strategy]:
    names = [n.strip() for n in text.split(",") if n.strip()]
    unknown = [n for n in names if n not in STRATEGIES]
    if unknown or not names or len(set(names)) != len(names):
        raise SystemExit(f"--strategies: pick from {', '.join(STRATEGIES)}, each once")
    return [STRATEGIES[n]() for n in names]


def run(args: argparse.Namespace) -> int:
    strategies = _strategies(args.strategies)
    excluded = set().union(*(read_league_hashes(folder) for folder in args.exclude))
    seasons = [
        s
        for s in read_seasons(args.seasons)
        if s.season == args.season and (s.league_hash, s.season) not in excluded
    ]
    if not seasons:
        raise SystemExit(f"no {args.season} seasons in {args.seasons}")
    if excluded:
        print(f"left out: {len(excluded)} seasons from --exclude", file=sys.stderr)
    stats_for = _StatsCache(_weekly(args.weekly_stats, args.season), _payload(args.projections))
    legs = leg_offset_check(seasons)
    print(legs.summary(), file=sys.stderr)
    try:
        config = WaiverBacktestConfig(
            part=args.part,
            news=News(args.news),
            seats_per_league=args.seats,
            max_leagues=args.max_leagues,
            leg_offset=legs.best_offset if args.leg_offset is None else args.leg_offset,
            seed=args.seed,
            usage=1.0 if args.usage else 0.0,
            handcuff=1.0 if args.handcuff else 0.0,
            estimate=Estimate(args.estimate),
        )
    except ValueError as exc:
        raise SystemExit(str(exc)) from None
    print(_scoring(seasons, stats_for).summary(), file=sys.stderr)
    report = run_waiver_backtest(seasons, stats_for, strategies, config)
    print(report.summary())
    if args.out is not None:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(report.to_json())
    return 0
