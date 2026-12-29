"""``ontheclock time-out count`` and ``ontheclock time-out history``."""

from __future__ import annotations

import argparse
from pathlib import Path

from ontheclock.time_out import counts, history

OUT = Path(__file__).with_name("counts.json")
HISTORY_OUT = Path(__file__).with_name("history.json.gz")


def add_parser(platforms: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    time_out = platforms.add_parser("time-out", help="how long injured players were out")
    commands = time_out.add_subparsers(dest="command", required=True)
    count = commands.add_parser("count", help="write the counts the server reads")
    count.add_argument("--data", type=Path, required=True, help="the nflverse cache")
    count.add_argument("--last", type=int, required=True, help="the last finished season")
    count.add_argument("--out", type=Path, default=OUT)
    past = commands.add_parser("history", help="write what each player missed, and why")
    past.add_argument("--data", type=Path, required=True, help="the nflverse cache")
    past.add_argument("--last", type=int, required=True, help="the last finished season")
    past.add_argument("--out", type=Path, default=HISTORY_OUT)


def run(args: argparse.Namespace) -> int:
    if args.command == "history":
        found, espn, seasons = history.build(args.data, args.last)
        args.out.write_bytes(history.packed(found, espn, seasons))
        print(f"{len(found)} players, {args.out}")
        return 0
    seasons = range(counts.FIRST_SEASON, args.last + 1)
    cases = counts.load(args.data, seasons)
    args.out.write_text(counts.text(cases, seasons), encoding="utf-8")
    print(f"{len(cases)} absences, {args.out}")
    return 0
