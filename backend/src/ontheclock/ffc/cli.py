"""``ontheclock ffc``: keep dated copies of Fantasy Football Calculator's ADP.

ontheclock ffc snapshot --out DIR --season 2027 [--any-date] [--list [--first-game YYYY-MM-DD]]
"""

from __future__ import annotations

import argparse
from datetime import UTC, date, datetime
from pathlib import Path

from ontheclock.adapters.sleeper.snapshots import SnapshotError
from ontheclock.ffc import snapshot


def _now() -> datetime:
    """The clock the command reads (tests replace it)."""
    return datetime.now(UTC)


def add_parser(platforms: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    root = platforms.add_parser("ffc", help="dated copies of Fantasy Football Calculator's ADP")
    commands = root.add_subparsers(dest="command", required=True)
    snap = commands.add_parser("snapshot", help="read the ADP for each format and keep it")
    snap.add_argument("--out", type=Path, required=True, help="folder, e.g. data/ffc")
    snap.add_argument("--season", help="default: this year")
    snap.add_argument(
        "--window", default=snapshot.DEFAULT_WINDOW, help="MM-DD:MM-DD (default %(default)s)"
    )
    snap.add_argument("--any-date", action="store_true", help="ignore the window")
    snap.add_argument("--list", action="store_true", help="print the manifest and stop")
    snap.add_argument(
        "--first-game",
        type=date.fromisoformat,
        help="with --list: mark windows ending on or after this day (YYYY-MM-DD) as not clean",
    )


def run(args: argparse.Namespace) -> int:
    store = snapshot.Store(args.out)
    try:
        if args.list:
            entries = store.entries()
            if args.season:
                entries = [e for e in entries if e.season == args.season]
            if not entries:
                print(f"no copies in {args.out}")
            for line in snapshot.describe(entries, args.first_game):
                print(line)
            return 0
        now = _now()
        season = args.season or str(now.year)
        results = snapshot.take_snapshots(
            store, season, now, window=None if args.any_date else args.window
        )
    except (SnapshotError, ValueError, OSError) as exc:
        raise SystemExit(f"ffc snapshot: {exc}") from None
    for result in results:
        print(result.line())
    if any(r.status == "not open yet" for r in results):
        print("not open yet")
    if store.cut_off_line is not None:
        print(f"note: ignored a cut-off last manifest line: {store.cut_off_line[:80]!r}")
    return snapshot.exit_code(results, season, now)
