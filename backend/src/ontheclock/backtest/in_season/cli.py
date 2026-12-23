"""``ontheclock backtest in-season``. See docs/IN_SEASON_TEST_2026.md."""

from __future__ import annotations

import argparse
from dataclasses import replace
from itertools import chain
from pathlib import Path

from ontheclock.backtest.in_season import quotes
from ontheclock.backtest.in_season.inputs import Paths
from ontheclock.backtest.in_season.run import MAX_WORKERS, Options, PropsPaths, run
from ontheclock.backtest.in_season.version import lines
from ontheclock.backtest.in_season.version.inputs import VersionPaths
from ontheclock.nflverse.cli import DEFAULT_OUT


def add_parser(commands: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    test = commands.add_parser(
        "in-season", help="the waiver and trade questions of the 2026 league test"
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
    test.add_argument(
        "--smoke",
        action="store_true",
        help="2026 only, without --open-seal: every stage over the open leagues, printing only "
        "how many leagues finished and failed and each error's type and place",
    )
    test.add_argument(
        "--repeat-of",
        type=Path,
        help="the --out of a run that stopped on failed leagues, which this run repeats "
        "(into a new --out): the report lists that run's stops and counts, by program, "
        "how many rows of leagues that worked in both are the same",
    )
    test.add_argument("--freeze", help="with --open-seal: the frozen commit")
    test.add_argument(
        "--rehearsal-seasons", type=Path, help="with --open-seal: the 2025 `sleeper seasons`"
    )
    test.add_argument(
        "--rehearsal-projections", type=Path, help="with --open-seal: 2025's preseason payload"
    )
    test.add_argument(
        "--weekly-projections",
        type=Path,
        help="questions 6 and 7: Sleeper's weekly projections, <season>-wNN.json",
    )
    sixth = test.add_argument_group("question 6, player props (all three and the above, or none)")
    sixth.add_argument(
        "--props", type=Path, help="folder of the season's price quotes (*.csv), private"
    )
    sixth.add_argument("--frozen-props", type=Path, help="the fitted weights (frozen-props.json)")
    sixth.add_argument("--props-weeks", help='the weeks counted, named beforehand, e.g. "2-15"')
    sixth.add_argument("--rehearsal-props", type=Path, help="with --open-seal: 2025's price quotes")
    sixth.add_argument(
        "--only-props",
        action="store_true",
        help="question 6 alone, for when it was not ready for the one run",
    )
    seventh = test.add_argument_group(
        "question 7, the new waiver version (--lines, --forecast and --weekly-projections)"
    )
    seventh.add_argument("--lines", type=Path, help="the betting lines as they stood (JSON)")
    seventh.add_argument("--forecast", type=Path, help="the Wednesday forecast's rows, private")
    seventh.add_argument(
        "--live-forecast", type=Path, help="the same with the page's weights: reported only"
    )
    seventh.add_argument(
        "--own-numbers",
        action="store_true",
        help="the weekly numbers failed the leak check: judge without Sleeper's number",
    )
    seventh.add_argument(
        "--only-question-7",
        action="store_true",
        help="question 7 alone, for when it was not ready for the one run",
    )
    seventh.add_argument(
        "--rehearsal-lines", type=Path, help="with --open-seal: 2025's betting lines"
    )
    seventh.add_argument(
        "--rehearsal-forecast", type=Path, help="with --open-seal: 2025's forecast"
    )


def add_lines_parser(commands: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    built = commands.add_parser(
        "in-season-lines", help="question 7's betting lines, from nflverse's schedule history"
    )
    built.add_argument("--nfldata", type=Path, required=True, help="a clone of nflverse/nfldata")
    built.add_argument("--season", required=True)
    built.add_argument("--out", type=Path, required=True, help="the JSON to write")


def run_lines(args: argparse.Namespace) -> int:
    print(lines.write(args.nfldata, args.season, args.out))
    return 0


def add_quotes_parser(commands: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    made = commands.add_parser(
        "props-quotes", help="make question 6's private quote file from collected prices"
    )
    made.add_argument("--season", required=True, help="e.g. 2026")
    made.add_argument("--events", type=Path, help="folder of <time>_<event>.json files")
    made.add_argument("--tables", type=Path, help="folder of one-side-a-row CSV tables")
    made.add_argument("--nflverse", type=Path, default=DEFAULT_OUT, help="`nflverse fetch` folder")
    made.add_argument("--games", type=Path, required=True, help="schedules/games.csv")
    made.add_argument("--out", type=Path, required=True, help="the CSV to write, outside the repo")


def run_quotes(args: argparse.Namespace) -> int:
    if args.events is None and args.tables is None:
        raise SystemExit("props-quotes needs --events, --tables or both")
    for folder in (args.events, args.tables):
        if folder is not None and not folder.is_dir():
            raise SystemExit(f"no folder {folder}")
    schedule = quotes.Schedule.read(args.games, args.nflverse, args.season)
    sides = chain(
        quotes.event_sides(args.events) if args.events else (),
        quotes.table_sides(args.tables) if args.tables else (),
    )
    made = quotes.make(sides, schedule, args.season)
    if not made.rows:
        raise SystemExit("no usable price: nothing written\n" + made.summary())
    quotes.write(args.out, list(made.rows))
    print(made.summary())
    return 0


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
    priced, practice = None, None
    given = (args.props, args.frozen_props, args.props_weeks)
    if any(given):
        if not all(given) or args.weekly_projections is None:
            raise SystemExit(
                "question 6 needs --props, --weekly-projections, --frozen-props and --props-weeks"
            )
        priced = PropsPaths(
            args.props, args.weekly_projections, args.frozen_props, args.props_weeks
        )
        if args.rehearsal_props:
            practice = replace(priced, quotes=args.rehearsal_props)
    version, rehearsed = _version_paths(args)
    options = Options(
        paths,
        args.season,
        args.out,
        workers=args.workers,
        open_seal=args.open_seal,
        freeze=args.freeze,
        rehearsal=rehearsal,
        props=priced,
        rehearsal_props=practice,
        only_props=args.only_props,
        version=version,
        rehearsal_version=rehearsed,
        only_version=args.only_question_7,
        smoke=args.smoke,
        repeat_of=args.repeat_of,
    )
    print(run(options))
    return 0


def _version_paths(args: argparse.Namespace) -> tuple[VersionPaths | None, VersionPaths | None]:
    """Question 7's files and, for the one run, 2025's to rehearse it with."""
    if args.lines is None and args.forecast is None:
        return None, None
    if args.lines is None or args.forecast is None or args.weekly_projections is None:
        raise SystemExit("question 7 needs --weekly-projections, --lines and --forecast")
    version = VersionPaths(
        args.weekly_projections,
        args.lines,
        args.forecast,
        args.live_forecast,
        args.own_numbers,
    )
    rehearsed = None
    if args.rehearsal_lines and args.rehearsal_forecast:
        rehearsed = VersionPaths(
            args.weekly_projections, args.rehearsal_lines, args.rehearsal_forecast
        )
    return version, rehearsed
