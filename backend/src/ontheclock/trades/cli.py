"""``ontheclock backtest trades``: does the trade analyzer foresee what real trades did?
Reads crawled league seasons (``sleeper seasons``). See docs/TRADES.md."""

from __future__ import annotations

import argparse
from pathlib import Path

from ontheclock.inseason.seasons import read_seasons
from ontheclock.trades.backtest import run_trade_backtest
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


def run(args: argparse.Namespace) -> int:
    seasons = [s for s in read_seasons(args.seasons) if s.season == args.season]
    if not seasons:
        raise SystemExit(f"no {args.season} seasons in {args.seasons}")
    stats_for = _StatsCache(_weekly(args.weekly_stats, args.season), _payload(args.projections))
    report = run_trade_backtest(seasons, stats_for, part=args.part, news=News(args.news))
    print(report.summary())
    return 0
