"""``ontheclock nflverse``: download and check the nflverse tables for the stat model.

    ontheclock nflverse fetch --out data/nflverse --seasons 2015-2025
        download every table (cached; unchanged files are skipped)
    ontheclock nflverse fetch --out data/nflverse --tables injuries depth_charts --seasons 2024
    ontheclock nflverse check --out data/nflverse --seasons 2015-2025
        files present with the manifest's size, row counts; --deep also re-hashes;
        exit status 1 when anything is missing, changed or short

Free public data, no account and no cost. See docs/PROJECTIONS.md.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from ontheclock.nflverse.cache import Cache, NflverseError, NotPublishedError
from ontheclock.nflverse.check import check_cache
from ontheclock.nflverse.tables import TABLES

DEFAULT_OUT = Path("data/nflverse")


def parse_seasons(text: str) -> list[int]:
    """``2015-2025``, ``2024`` or ``2019,2021``; at most 40 seasons."""
    seasons: list[int] = []
    try:
        for part in text.split(","):
            if "-" in part:
                low, high = (int(x) for x in part.split("-", 1))
                if high < low:
                    raise ValueError
                seasons.extend(range(low, high + 1))
            else:
                seasons.append(int(part))
    except ValueError:
        raise argparse.ArgumentTypeError(f"bad seasons {text!r}; use 2015-2025 or 2024") from None
    if not seasons or len(seasons) > 40 or any(not 1999 <= s <= 2100 for s in seasons):
        raise argparse.ArgumentTypeError(f"seasons out of range in {text!r}")
    return sorted(set(seasons))


def add_parser(platforms: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    nfl = platforms.add_parser("nflverse", help="download and check free nflverse data")
    commands = nfl.add_subparsers(dest="command", required=True)
    for name, text in (("fetch", "download tables"), ("check", "check cached tables")):
        cmd = commands.add_parser(name, help=text)
        cmd.add_argument("--out", type=Path, default=DEFAULT_OUT, help="cache directory")
        cmd.add_argument("--seasons", type=parse_seasons, required=True)
        cmd.add_argument(
            "--tables", nargs="+", choices=sorted(TABLES), default=sorted(TABLES), metavar="TABLE"
        )
        if name == "fetch":
            cmd.add_argument("--force", action="store_true", help="download again")
        else:
            cmd.add_argument("--deep", action="store_true", help="also re-hash every file")


def run(args: argparse.Namespace) -> int:
    cache = Cache(args.out)
    if args.command == "check":
        try:
            problems = check_cache(cache, args.tables, args.seasons, deep=args.deep)
        except NflverseError as error:
            print(f"check failed: {error}", file=sys.stderr)
            return 1
        for problem in problems:
            print(problem)
        print("ok" if not problems else f"{len(problems)} problem(s)")
        return 1 if problems else 0
    failed = 0
    for name in args.tables:
        spec = TABLES[name]
        seasons: list[int | None] = (
            [s for s in args.seasons if spec.first_season is not None and s >= spec.first_season]
            if spec.per_season
            else [None]
        )
        for season in seasons:
            label = name if season is None else f"{name} {season}"
            try:
                entry = cache.fetch(name, season, force=args.force)
            except NotPublishedError as error:
                print(f"{label}: not published ({error})", file=sys.stderr)
                failed += 1
            except NflverseError as error:
                print(f"{label}: FAILED {error}", file=sys.stderr)
                failed += 1
            else:
                print(f"{label}: {entry.rows} rows, {entry.bytes} bytes")
    return 1 if failed else 0
