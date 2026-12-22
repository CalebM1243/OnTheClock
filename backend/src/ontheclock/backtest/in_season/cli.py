"""``ontheclock backtest in-season``. See docs/IN_SEASON_TEST_2026.md."""

from __future__ import annotations

import argparse
from pathlib import Path

from ontheclock.backtest.in_season.inputs import Paths
from ontheclock.backtest.in_season.run import MAX_WORKERS, Options, run
from ontheclock.nflverse.cli import DEFAULT_OUT


def add_parser(commands: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    test = commands.add_parser(
        "in-season", help="the five waiver and trade questions of the 2026 league test"
    )
    test.add_argument("--season", required=True, help="2025 (dry run) or 2026")
    test.add_argument("--seasons", type=Path, required=True, help="`sleeper seasons` output")
    test.add_argument(
        "--weekly-stats",
        type=Path,
        required=True,
        help="folder of weekly stats payloads named <season>-w01.json ...",
    )
    test.add_argument(
        "--projections", type=Path, required=True, help="preseason season projections payload"
    )
    test.add_argument("--nflverse", type=Path, default=DEFAULT_OUT, help="`nflverse fetch` folder")
    test.add_argument(
        "--games", type=Path, required=True, help="nflverse's schedule file (schedules/games.csv)"
    )
    test.add_argument("--out", type=Path, required=True, help="folder for the rows and report")
    test.add_argument("--workers", type=int, default=MAX_WORKERS, choices=range(MAX_WORKERS + 1))
    test.add_argument(
        "--open-seal",
        action="store_true",
        help="THE ONE LOOK at the sealed leagues; without it a 2026 run only checks the data",
    )
    test.add_argument("--freeze", help="with --open-seal: the frozen commit")
    test.add_argument(
        "--rehearsal-seasons", type=Path, help="with --open-seal: the 2025 `sleeper seasons`"
    )
    test.add_argument(
        "--rehearsal-projections", type=Path, help="with --open-seal: 2025's preseason payload"
    )


def run_command(args: argparse.Namespace) -> int:
    paths = Paths(args.seasons, args.weekly_stats, args.projections, args.nflverse, args.games)
    rehearsal = None
    if args.rehearsal_seasons and args.rehearsal_projections:
        rehearsal = Paths(
            args.rehearsal_seasons,
            args.weekly_stats,
            args.rehearsal_projections,
            args.nflverse,
            args.games,
        )
    options = Options(
        paths,
        args.season,
        args.out,
        workers=args.workers,
        open_seal=args.open_seal,
        freeze=args.freeze,
        rehearsal=rehearsal,
    )
    print(run(options))
    return 0
