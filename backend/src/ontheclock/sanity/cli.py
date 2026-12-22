"""``ontheclock sanity run``: simulate whole drafts with the advice and flag silly rosters.

    ontheclock sanity run --synthetic
        the CI check: the quick grid on a made-up board, autopick opponents
    ontheclock sanity run --projections 2025-projections.json --models data/models \\
        --grid full --drafts 10 --workers 8 --out sanity.json
        the thorough check: every league setting, real projections, the real pick model

Exit status 0 when every league passes, 1 when any fails (see ``docs/SANITY.md`` for
what fails). Plain computation on this machine: no API calls and no cost. Projection
payloads are never committed.
"""

from __future__ import annotations

import argparse
import sys
from collections.abc import Callable
from pathlib import Path

from ontheclock.adapters.sleeper.projections import STAT_ROWS
from ontheclock.prediction.adp import AdpTable
from ontheclock.prediction.live import (
    PredictionUnavailableError,
    adp_for,
    live_max_rounds,
    load_book,
)
from ontheclock.prediction.models import PickModel, load_model
from ontheclock.prediction.pipeline import trained_max_rounds, trained_team_range
from ontheclock.sanity.leagues import GRIDS, Grid, League
from ontheclock.sanity.run import DRAFT_TIMEOUT_S, MAX_WORKERS, SanityConfig, render, run_sanity
from ontheclock.sanity.simulate import Board, autopick_model
from ontheclock.sanity.synthetic import synthetic_rows

MAX_PAYLOAD_BYTES = 64 * 1024 * 1024


def _positive(text: str) -> int:
    value = int(text)
    if value < 1:
        raise argparse.ArgumentTypeError("must be >= 1")
    return value


def add_parser(platforms: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    sanity = platforms.add_parser("sanity", help="simulate drafts and flag silly advice")
    commands = sanity.add_subparsers(dest="command", required=True)
    run = commands.add_parser("run", help="draft a grid of leagues with the advice")
    source = run.add_mutually_exclusive_group(required=True)
    source.add_argument("--projections", type=Path, help="a Sleeper season projections payload")
    source.add_argument("--synthetic", action="store_true", help="a made-up board (CI)")
    run.add_argument(
        "--models",
        type=Path,
        help="trained pick models: opponents and odds from the real model and ADP "
        "(default: the untrained autopick style on the payload's ADP)",
    )
    run.add_argument("--model", default="archetypes", help="which model file in --models")
    run.add_argument("--grid", choices=sorted(GRIDS), default="quick")
    run.add_argument("--league", help="only leagues whose name contains this, e.g. 12t-1qb")
    run.add_argument("--drafts", type=_positive, default=4, help="drafts per league")
    run.add_argument("--seats", choices=("one", "all"), default="one")
    run.add_argument("--opponents", choices=("model", "adp"), default="model")
    run.add_argument("--no-odds", action="store_true", help="advice without availability odds")
    run.add_argument("--runs", type=_positive, default=300, help="simulations per prediction")
    run.add_argument("--seed", type=int, default=2027)
    run.add_argument("--workers", type=int, default=0, help="processes (0: this one)")
    run.add_argument("--time-budget-min", type=float, help="start no new draft after this")
    run.add_argument(
        "--draft-timeout-s",
        type=float,
        default=DRAFT_TIMEOUT_S,
        help="a draft that takes longer than this fails the run",
    )
    run.add_argument("--out", type=Path, help="write the whole report here as JSON")


def run(args: argparse.Namespace) -> int:
    if not 0 <= args.workers <= MAX_WORKERS:
        raise SystemExit(f"--workers must be between 0 and {MAX_WORKERS}")
    if args.projections is not None:
        if args.projections.stat().st_size > MAX_PAYLOAD_BYTES:
            raise SystemExit(f"{args.projections} is larger than {MAX_PAYLOAD_BYTES // 2**20} MB")
        rows = STAT_ROWS.validate_json(args.projections.read_bytes())
        name = args.projections.name
    else:
        rows = synthetic_rows()
        name = "synthetic"
    board = Board.from_rows(rows)
    grid = GRIDS[args.grid](board.season)
    if args.league:
        grid = Grid(grid.name, tuple(one for one in grid.leagues if args.league in one.name))
        if not grid.leagues:
            raise SystemExit(f"no league in the {args.grid} grid matches {args.league!r}")
    model: PickModel = autopick_model()
    adp: Callable[[League], AdpTable | None] | None = None
    limits: tuple[int | None, tuple[int, int] | None] = (None, None)
    if args.models is not None:
        path = args.models / f"{args.model}.json"
        if not path.is_file():
            raise SystemExit(f"missing {path}")
        model = load_model(path)
        book = load_book(args.models)

        def from_book(league: League) -> AdpTable | None:
            try:
                return adp_for(book, league.context("adp"))
            except PredictionUnavailableError:
                return None

        adp = from_book

        limits = (
            live_max_rounds(trained_max_rounds(args.models)),
            trained_team_range(args.models),
        )
    config = SanityConfig(
        drafts=args.drafts,
        seats=args.seats,
        opponents=args.opponents,
        odds=not args.no_odds,
        runs=args.runs,
        seed=args.seed,
        time_budget_s=None if args.time_budget_min is None else args.time_budget_min * 60,
    )

    def progress(done: int, total: int) -> None:
        print(f"\r{done}/{total} drafts", end="", file=sys.stderr, flush=True)

    report = run_sanity(
        board,
        grid,
        config,
        model=model,
        projections=name,
        adp_for=adp,
        prediction_limits=limits,
        workers=args.workers,
        draft_timeout_s=args.draft_timeout_s,
        progress=progress,
    )
    print(file=sys.stderr)
    print(render(report))
    if args.out is not None:
        args.out.write_text(report.model_dump_json(indent=1))
    return 0 if report.passed else 1
