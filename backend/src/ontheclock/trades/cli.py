"""``ontheclock backtest trades``: does the trade analyzer foresee what real trades did?
Reads crawled league seasons (``sleeper seasons``). See docs/TRADES.md."""

from __future__ import annotations

import argparse
import json
from dataclasses import asdict
from pathlib import Path

from ontheclock.inseason.seasons import read_seasons
from ontheclock.trades.backtest import run_trade_backtest
from ontheclock.trades.finder_backtest import run_finder_backtest, select, summary
from ontheclock.waivers.cli import _payload, _StatsCache, _weekly
from ontheclock.waivers.knowledge import News


def add_parser(commands: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    trades = commands.add_parser(
        "trades", help="check the trade analyzer's forecasts against real trades"
    )
    trades.add_argument("--seasons", type=Path, required=True, help="`sleeper seasons` output")
    trades.add_argument("--season", required=True, help="the season, e.g. 2025")
    trades.add_argument(
        "--weekly-stats",
        type=Path,
        required=True,
        help="folder of weekly stats payloads named <season>-w01.json ...",
    )
    trades.add_argument(
        "--projections", type=Path, required=True, help="preseason season projections payload"
    )
    trades.add_argument("--part", choices=("tune", "test"))
    modes = [News.RESULTS.value, News.INACTIVES.value]  # no injury reports for trades
    trades.add_argument("--news", choices=modes, default=News.RESULTS.value)


def add_ideas_parser(commands: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    ideas = commands.add_parser("trade-ideas", help="do the suggested trades pay off?")
    ideas.add_argument("--seasons", type=Path, required=True, help="`sleeper seasons` output")
    ideas.add_argument("--season", required=True, help="the season, e.g. 2024")
    ideas.add_argument(
        "--weekly-stats",
        type=Path,
        required=True,
        help="folder of weekly stats payloads named <season>-w01.json ...",
    )
    ideas.add_argument(
        "--projections", type=Path, required=True, help="preseason season projections payload"
    )
    ideas.add_argument("--part", choices=("tune", "test"), default="tune")
    ideas.add_argument("--leagues", type=int, default=2400, help="usable leagues read")
    ideas.add_argument("--workers", type=int, default=4)
    ideas.add_argument("--out", type=Path, help="write one JSON line per team-week")


def run_ideas(args: argparse.Namespace) -> int:
    seasons = select(read_seasons(args.seasons), args.season, args.part, args.leagues)
    outcomes = run_finder_backtest(
        seasons,
        _weekly(args.weekly_stats, args.season),
        _payload(args.projections),
        workers=args.workers,
    )
    if not outcomes:
        raise SystemExit(f"no {args.season} decisions in {args.seasons}")
    if args.out is not None:
        args.out.write_text("".join(json.dumps(asdict(o)) + "\n" for o in outcomes), "utf-8")
    print(summary(outcomes))
    return 0


def run(args: argparse.Namespace) -> int:
    seasons = [s for s in read_seasons(args.seasons) if s.season == args.season]
    if not seasons:
        raise SystemExit(f"no {args.season} seasons in {args.seasons}")
    stats_for = _StatsCache(_weekly(args.weekly_stats, args.season), _payload(args.projections))
    report = run_trade_backtest(seasons, stats_for, part=args.part, news=News(args.news))
    print(report.summary())
    return 0
