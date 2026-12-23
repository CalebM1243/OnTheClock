"""``ontheclock backtest waivers``: replay crawled league seasons (``sleeper seasons``)
with waiver strategies against the real managers. See docs/WAIVERS.md."""

from __future__ import annotations

import argparse
import csv
import json
import sys
from collections import OrderedDict
from collections.abc import Callable, Sequence
from pathlib import Path

from ontheclock.adapters.sleeper.projections import STAT_ROWS, SleeperStatRow
from ontheclock.backtest.scoring import league_scoring
from ontheclock.domain.models import ScoringSettings
from ontheclock.inseason.seasons import LeagueSeason, read_league_hashes, read_seasons
from ontheclock.nflverse.cache import NflverseError
from ontheclock.nflverse.cli import DEFAULT_OUT
from ontheclock.waivers import reports_fit, reserve_fit
from ontheclock.waivers.backtest import WaiverBacktestConfig, run_waiver_backtest
from ontheclock.waivers.checks import ScoringCheck, leg_offset_check, scoring_check
from ontheclock.waivers.helper import Helper
from ontheclock.waivers.knowledge import Estimate, News
from ontheclock.waivers.lineup_check import run_lineup_check
from ontheclock.waivers.projection_check import check_projections
from ontheclock.waivers.replay import Strategy
from ontheclock.waivers.reports import SeasonReports
from ontheclock.waivers.stats import SeasonStats
from ontheclock.waivers.strategies import DoNothing, Late, SimpleRule
from ontheclock.waivers.stream_replay import StreamingHelper, season_lines
from ontheclock.waivers.week_projections import WEAK_SEASONS, ThisWeek, describe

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
    _add_chance_fit_parser(commands)
    _add_reserve_fit_parser(commands)
    _add_lineups_parser(commands)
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
        help="comma-separated: nothing, simple, helper, late (the helper on week-old news), "
        "stream (the helper plus the defense stream; needs --games)",
    )
    waivers.add_argument(
        "--games",
        type=Path,
        help="nflverse's schedule file (schedules/games.csv): the lines the stream reads",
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
        "--estimate",
        choices=[e.value for e in Estimate],
        default=Estimate.FORM.value,
        help="how points per game and the chance to play are estimated (knowledge.Estimate)",
    )
    waivers.add_argument(
        "--nflverse",
        type=Path,
        default=DEFAULT_OUT,
        help="`nflverse fetch` folder, for --news reports and --week-projections",
    )
    waivers.add_argument(
        "--claims-read-kickoff",
        action="store_true",
        help="with --week-projections: claims read the kickoff number too (too kind to "
        "us; the upper bound)",
    )
    waivers.add_argument(
        "--week-projections",
        type=Path,
        help="folder of Sleeper's weekly projections named <season>-w01.json ...: read "
        "for the week being played, as the live pages do (waivers/week_projections.py)",
    )
    waivers.add_argument(
        "--second-look",
        action="store_true",
        help="run the strategies again before Sunday on players nobody held or claimed "
        "(needs --news reports)",
    )
    waivers.add_argument("--out", type=Path, help="write the report (with every seat) as JSON")


def _add_lineups_parser(
    commands: argparse._SubParsersAction[argparse.ArgumentParser],
) -> None:
    check = commands.add_parser(
        "lineups",
        help="would the best lineup by Sleeper's weekly number have beaten the managers'?",
    )
    check.add_argument("--seasons", type=Path, required=True, help="`sleeper seasons` output")
    check.add_argument("--season", required=True, help="e.g. 2025")
    check.add_argument(
        "--week-projections",
        type=Path,
        required=True,
        help="folder of Sleeper's weekly projections named <season>-w01.json ...",
    )
    check.add_argument("--part", choices=("tune", "test"))
    check.add_argument("--max-leagues", type=int)


def run_lineups(args: argparse.Namespace) -> int:
    if args.max_leagues is not None and args.max_leagues < 1:
        raise SystemExit("--max-leagues must be at least 1")
    seasons = (s for s in read_seasons(args.seasons) if s.season == args.season)
    if not any(s.season == args.season for s in read_seasons(args.seasons)):
        raise SystemExit(f"no {args.season} league to check in {args.seasons}")
    weekly = _weekly(args.week_projections, args.season)
    if warning := WEAK_SEASONS.get(args.season):
        print(f"warning: {warning}", file=sys.stderr)
    report = run_lineup_check(
        seasons, _StatsCache(weekly, []), part=args.part, max_leagues=args.max_leagues
    )
    if not report.teams:
        raise SystemExit(f"no {args.season} league to check in {args.seasons}")
    print(report.summary())
    return 0


def _add_chance_fit_parser(
    commands: argparse._SubParsersAction[argparse.ArgumentParser],
) -> None:
    fit = commands.add_parser(
        "chance-fit",
        help="fit the chance-to-play models on 2020-2024 injury reports (waivers/reports.py)",
    )
    fit.add_argument(
        "--weekly-stats",
        type=Path,
        action="append",
        required=True,
        help="folder of weekly stats payloads named <season>-w01.json ...; repeatable",
    )
    fit.add_argument(
        "--projections",
        action="append",
        required=True,
        help="SEASON=preseason projections payload, for each of 2020-2024",
    )
    fit.add_argument("--nflverse", type=Path, default=DEFAULT_OUT, help="`nflverse fetch` folder")


def _add_reserve_fit_parser(
    commands: argparse._SubParsersAction[argparse.ArgumentParser],
) -> None:
    fit = commands.add_parser(
        "reserve-fit",
        help="fit when players on injured reserve come back (waivers/reserve.py)",
    )
    fit.add_argument("--nflverse", type=Path, default=DEFAULT_OUT, help="`nflverse fetch` folder")


def run_reserve_fit(args: argparse.Namespace) -> int:
    try:
        rows = reserve_fit.load(args.nflverse)
    except NflverseError as exc:
        raise SystemExit(str(exc)) from None
    print(reserve_fit.report(rows))
    return 0


def run_chance_fit(args: argparse.Namespace) -> int:
    projections: dict[int, Path] = {}
    for item in args.projections:
        season, _, path = item.partition("=")
        if not season.isdecimal() or not path:
            raise SystemExit(f"--projections: give SEASON=FILE, not {item!r}")
        projections[int(season)] = Path(path)
    if missing := [s for s in reports_fit.SEASONS if s not in projections]:
        raise SystemExit(f"--projections: missing {', '.join(map(str, missing))}")
    rows: dict[str, list[reports_fit.Row]] = {name: [] for name in reports_fit.MODELS}
    for season in reports_fit.SEASONS:
        first = f"{season}-w01.json"
        folder = next((f for f in args.weekly_stats if (f / first).is_file()), None)
        if folder is None:
            raise SystemExit(f"no {first} in --weekly-stats")
        stats = SeasonStats.build(
            _weekly(folder, str(season)), _payload(projections[season]), league_scoring(1.0)
        )
        reports = _reports(args.nflverse, str(season))
        for name, found in reports_fit.rows_for(season, stats, reports).items():
            rows[name] += found
        print(f"{season} read", file=sys.stderr)
    print(reports_fit.report({name: reports_fit.fit(rows[name]) for name in rows}))
    return 0


def _reports(root: Path, season: str) -> SeasonReports:
    try:
        return SeasonReports.load(root, int(season))
    except (NflverseError, ValueError) as exc:
        raise SystemExit(str(exc)) from None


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


class _ThisWeekCache:
    """Builds :class:`ThisWeek` once per scoring table."""

    def __init__(
        self,
        weekly: list[list[SleeperStatRow]],
        reports: SeasonReports,
        *,
        claims_read: bool = False,
    ) -> None:
        self._claims_read = claims_read
        self._weekly = weekly
        self._reports = reports
        self.replaced: set[tuple[str, int]] = set()
        self._built: OrderedDict[str, ThisWeek] = OrderedDict()

    def __call__(self, season: LeagueSeason) -> ThisWeek:
        key = json.dumps(season.scoring, sort_keys=True)
        if key not in self._built:
            self._built[key] = ThisWeek.build(
                self._weekly,
                _league_scoring(season),
                self._reports,
                self.replaced,
                claims_read=self._claims_read,
            )
            if len(self._built) > STATS_CACHE:
                self._built.popitem(last=False)
        self._built.move_to_end(key)
        return self._built[key]


def _this_week(args: argparse.Namespace, reports: SeasonReports | None) -> _ThisWeekCache:
    weekly = _weekly(args.week_projections, args.season)
    # Every week with results needs its projections, or a claim would read 0 for everyone.
    played = len(_weekly(args.weekly_stats, args.season))
    if len(weekly) < played:
        raise SystemExit(f"--week-projections: no {args.season}-w{len(weekly) + 1:02d}.json")
    if warning := WEAK_SEASONS.get(args.season):
        print(f"warning: {warning}", file=sys.stderr)
    return _ThisWeekCache(
        weekly,
        reports or _reports(args.nflverse, args.season),
        claims_read=args.claims_read_kickoff,
    )


def _league_scoring(season: LeagueSeason) -> ScoringSettings:
    return league_scoring(
        season.scoring.get("rec", 0.0),
        season.scoring.get("bonus_rec_te", 0.0),
        table=season.scoring,
    )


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
        stats = SeasonStats.build(self._weekly, self._preseason, _league_scoring(season))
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


def _strategies(text: str, games: Path | None, season: str) -> list[Strategy]:
    names = [n.strip() for n in text.split(",") if n.strip()]
    known = [*STRATEGIES, "stream"]
    unknown = [n for n in names if n not in known]
    if unknown or not names or len(set(names)) != len(names):
        raise SystemExit(f"--strategies: pick from {', '.join(known)}, each once")
    return [_stream(games, season) if n == "stream" else STRATEGIES[n]() for n in names]


def _stream(games: Path | None, season: str) -> Strategy:
    if games is None or not games.is_file():
        raise SystemExit("--strategies stream needs --games <schedules games.csv>")
    if games.stat().st_size > MAX_PAYLOAD_BYTES:
        raise SystemExit(f"{games} is larger than {MAX_PAYLOAD_BYTES // 2**20} MB")
    with games.open(newline="", encoding="utf-8") as handle:
        lines = season_lines(csv.DictReader(handle), int(season))
    if not lines:
        raise SystemExit(f"{games} has no {season} weeks")
    return StreamingHelper(lines)


def run(args: argparse.Namespace) -> int:
    if args.claims_read_kickoff and not args.week_projections:
        raise SystemExit("--claims-read-kickoff needs --week-projections")
    strategies = _strategies(args.strategies, args.games, args.season)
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
            estimate=Estimate(args.estimate),
            second_look=args.second_look,
        )
    except ValueError as exc:
        raise SystemExit(str(exc)) from None
    reports = _reports(args.nflverse, args.season) if config.news is News.REPORTS else None
    this_week = _this_week(args, reports) if args.week_projections else None
    print(_scoring(seasons, stats_for).summary(), file=sys.stderr)
    report = run_waiver_backtest(seasons, stats_for, strategies, config, reports, this_week)
    print(report.summary())
    if this_week is not None:
        print(describe(this_week.replaced, claims_read=args.claims_read_kickoff))
    if args.out is not None:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(report.to_json())
    return 0
