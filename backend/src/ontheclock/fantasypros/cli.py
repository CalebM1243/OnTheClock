"""``ontheclock fantasypros``: keep dated private copies of FantasyPros data.

ontheclock fantasypros capture --out data/fantasypros --season 2027 [--set draft|news|all]
    make the calls that are due (key in the FANTASYPROS_API_KEY environment variable)
ontheclock fantasypros plan --season 2027 [--set all]   show the calls; sends nothing, needs no key
ontheclock fantasypros list --out data/fantasypros      print the manifest
"""

from __future__ import annotations

import argparse
import asyncio
import sys
from datetime import UTC, datetime
from pathlib import Path

from ontheclock.adapters.sleeper.snapshots import SnapshotError
from ontheclock.fantasypros.capture import (
    DAILY_KEY_LIMIT,
    DEFAULT_MAX_PER_DAY,
    Call,
    calls_for,
    run_capture,
)
from ontheclock.fantasypros.client import FantasyProsClient, FantasyProsError, read_key
from ontheclock.fantasypros.store import FantasyProsStore

DEFAULT_OUT = Path("data/fantasypros")


def _now() -> datetime:
    """The clock the command reads (tests replace it)."""
    return datetime.now(UTC)


def add_parser(platforms: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    root = platforms.add_parser("fantasypros", help="dated private copies of FantasyPros data")
    commands = root.add_subparsers(dest="command", required=True)

    def common(p: argparse.ArgumentParser) -> None:
        p.add_argument("--season", default=None, help="default: this year")
        p.add_argument("--set", dest="selection", choices=["draft", "news", "all"], default="all")
        p.add_argument("--scoring", choices=["STD", "PPR", "HALF"], default="PPR")

    capture = commands.add_parser("capture", help="make the calls that are due")
    common(capture)
    capture.add_argument("--out", type=Path, default=DEFAULT_OUT)
    capture.add_argument(
        "--max-calls-per-day",
        type=int,
        default=DEFAULT_MAX_PER_DAY,
        help=f"refuse a run that would pass this many calls today (key limit {DAILY_KEY_LIMIT})",
    )
    plan = commands.add_parser("plan", help="show the calls; sends nothing")
    common(plan)
    listing = commands.add_parser("list", help="print the manifest")
    listing.add_argument("--out", type=Path, default=DEFAULT_OUT)


def run(args: argparse.Namespace) -> int:
    try:
        if args.command == "list":
            return _list(args)
        season = args.season or str(_now().year)
        calls = calls_for(args.selection, season, args.scoring, year=_now().year)
        if args.command == "plan":
            for call in calls:
                print(f"GET {call.path} {call.params}  (at most once per {call.min_gap})")
            print(f"{len(calls)} calls; the free key allows {DAILY_KEY_LIMIT} a day")
            return 0
        return asyncio.run(_capture(args, calls))
    except (FantasyProsError, SnapshotError, ValueError, OSError) as exc:
        print(f"fantasypros: {exc}", file=sys.stderr)
        return 1


async def _capture(args: argparse.Namespace, calls: list[Call]) -> int:
    key = read_key()
    store = FantasyProsStore(args.out)
    async with FantasyProsClient(key) as client:
        outcomes = await run_capture(
            client, store, calls, _now(), max_calls_per_day=args.max_calls_per_day
        )
    for outcome in outcomes:
        print(outcome.line())
    if store.cut_off_line is not None:
        print(f"note: ignored a cut-off last manifest line: {store.cut_off_line[:80]!r}")
    print("Data obtained from FantasyPros. Personal use only: never share or publish it.")
    return 1 if any(o.status == "failed" for o in outcomes) else 0


def _list(args: argparse.Namespace) -> int:
    entries = FantasyProsStore(args.out).entries()
    if not entries:
        print(f"nothing in {args.out}")
        return 0
    for e in entries:
        print(
            f"{e.taken_at:%Y-%m-%d %H:%M} UTC  {e.name:<12} {e.season}  {e.status:<9} "
            f"{e.count} rows  {e.http_note if e.status == 'failed' else e.file}"
        )
    return 0
