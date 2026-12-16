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
from ontheclock.waivers.knowledge import News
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
    waivers.add_argument(
        "--odds",
        action="store_true",
        help="check the in-season playoff and title odds instead (#316): their calibration "
        "after weeks 4, 8 and 12, and whether real roster moves' odds deltas point the "
        "right way (--strategies, --news, --seats unused)",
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
    if args.odds:
        return _odds(args, seasons, stats_for)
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


def _odds(
    args: argparse.Namespace,
    seasons: Sequence[LeagueSeason],
    stats_for: Callable[[LeagueSeason], SeasonStats],
) -> int:
    # Imported here: the odds pull in the season simulator, which plain waiver runs skip.
    from ontheclock.playoffodds.moves_backtest import calibrate_moves

    result = calibrate_moves(seasons, stats_for, part=args.part)
    text = result.report()
    print(text)
    if args.out is not None:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(text + "\n")
    return 0
