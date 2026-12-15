"""``ontheclock backtest dynasty``: replay real dynasty drafts and score them on the
seasons after (:mod:`ontheclock.backtest.dynasty`).

    ontheclock backtest dynasty --corpus data/sleeper-dynasty --stats data/stats-history \\
        --players data/players-nfl.json --kind rookie --seasons 2021:2024 \\
        --games 2026=13 --part tune --out rookie-tune.json
"""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path
from typing import Any

from ontheclock.backtest.dynasty import (
    MAX_SEATS,
    RANKED,
    STRATEGIES,
    DynastyConfig,
    run_dynasty,
    summary,
)
from ontheclock.backtest.dynasty_data import load_dynasty_data, of_kind
from ontheclock.dynasty.cli import _games
from ontheclock.dynasty.drafts import DraftKind
from ontheclock.dynasty.value import DynastySettings
from ontheclock.prediction.corpus import read_drafts

_SEASONS = re.compile(r"^(\d{4}):(\d{4})$")


def _seasons(text: str) -> tuple[int, int]:
    match = _SEASONS.match(text)
    if match is None or int(match[1]) > int(match[2]):
        raise argparse.ArgumentTypeError("use FIRST:LAST seasons, e.g. 2021:2024")
    return int(match[1]), int(match[2])


def add_dynasty_parser(commands: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    parser = commands.add_parser(
        "dynasty", help="replay real dynasty drafts, scored on the seasons after"
    )
    parser.add_argument("--corpus", type=Path, required=True, help="the dynasty crawl")
    parser.add_argument(
        "--stats", type=Path, required=True, help="folder of stats-<season>.json files"
    )
    parser.add_argument(
        "--players", type=Path, required=True, help="Sleeper's player list (births, rookie years)"
    )
    parser.add_argument("--snapshot", type=int, default=2026, help="season the list was saved in")
    parser.add_argument("--kind", choices=[str(k) for k in (DraftKind.ROOKIE, DraftKind.STARTUP)])
    parser.add_argument("--seasons", type=_seasons, required=True, help="FIRST:LAST draft seasons")
    parser.add_argument("--last-scored", type=int, default=2026)
    parser.add_argument(
        "--games",
        nargs="*",
        default=[],
        help="SEASON=WEEKS for a season still being played (fits only; scores stay real)",
    )
    parser.add_argument(
        "--strategies",
        nargs="+",
        choices=STRATEGIES,
        help="default: every strategy the kind of draft allows",
    )
    parser.add_argument("--seats", type=int, default=2, help=f"seats per draft (1..{MAX_SEATS})")
    parser.add_argument("--max-drafts", type=int)
    parser.add_argument("--part", choices=["tune", "test"])
    parser.add_argument("--open-seal", action="store_true")
    parser.add_argument("--horizon", type=int, default=DynastySettings().horizon)
    parser.add_argument("--weight", type=float, default=DynastySettings().weight)
    parser.add_argument("--min-adp-drafts", type=int, default=30)
    parser.add_argument("--bootstrap", type=int, default=2_000)
    parser.add_argument("--out", type=Path, help="write the report here as JSON")


def _default_strategies(kind: str | None) -> tuple[str, ...]:
    return STRATEGIES if kind == DraftKind.STARTUP else RANKED


def run_dynasty_command(args: argparse.Namespace) -> int:
    try:
        config = DynastyConfig(
            kind=DraftKind(args.kind or DraftKind.ROOKIE),
            seasons=args.seasons,
            last_scored=args.last_scored,
            strategies=tuple(args.strategies or _default_strategies(args.kind)),
            seats_per_draft=args.seats,
            max_drafts=args.max_drafts,
            part=args.part,
            open_seal=args.open_seal,
            bootstrap=args.bootstrap,
        )
        settings = DynastySettings(horizon=args.horizon, weight=args.weight)
    except ValueError as exc:
        raise SystemExit(str(exc)) from exc
    if args.min_adp_drafts < 1:
        raise SystemExit("--min-adp-drafts must be at least 1")
    if not args.corpus.exists():
        raise SystemExit(f"--corpus {args.corpus} does not exist")
    data = load_dynasty_data(
        corpus=args.corpus,
        stats=args.stats,
        players=args.players,
        snapshot=args.snapshot,
        games=_games(args.games),
        draft_seasons=range(config.seasons[0], config.seasons[1] + 1),
        last_scored=config.last_scored,
        settings=settings,
        min_adp_drafts=args.min_adp_drafts,
    )
    drafts = of_kind(read_drafts(args.corpus), data.rookies, config.kind)
    report = run_dynasty(drafts, data, config)
    result = summary(report)
    _print(result)
    if args.out is not None:
        args.out.write_text(json.dumps(result, indent=1), encoding="utf-8")
    return 0


def _print(result: dict[str, Any]) -> None:
    print(
        f"{result['kind']} drafts {result['seasons']}: used {result['drafts_used']} "
        f"of {result['drafts_seen']}"
    )
    for reason, count in result["left_out"].items():
        print(f"  left out, {reason}: {count}")
    for row in result["comparisons"]:
        if row["draft_season"] is not None:
            continue
        print(
            f"  {row['strategy']} vs {row['versus']}, {row['seasons_scored']} season(s): "
            f"{row['gain']:+.1f} [{row['low']:+.1f}, {row['high']:+.1f}] per seat, "
            f"{row['seats']} seats, better {row['better_seat']:.0%}"
        )
