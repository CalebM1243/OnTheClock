"""``ontheclock time-out count``."""

from __future__ import annotations

import argparse
from pathlib import Path

from ontheclock.time_out import counts

OUT = Path(__file__).with_name("counts.json")


def add_parser(platforms: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    time_out = platforms.add_parser("time-out", help="how long injured players were out")
    commands = time_out.add_subparsers(dest="command", required=True)
    count = commands.add_parser("count", help="write the counts the server reads")
    count.add_argument("--data", type=Path, required=True, help="the nflverse cache")
    count.add_argument("--last", type=int, required=True, help="the last finished season")
    count.add_argument("--out", type=Path, default=OUT)


def run(args: argparse.Namespace) -> int:
    seasons = range(counts.FIRST_SEASON, args.last + 1)
    cases = counts.load(args.data, seasons)
    args.out.write_text(counts.text(cases, seasons), encoding="utf-8")
    print(f"{len(cases)} absences, {args.out}")
    return 0
