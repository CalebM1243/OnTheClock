"""``ontheclock news``: the evidence log for the news layer.

ontheclock news collect --out data/news [--sources ID ...] [--seasons 2026 2027]
    read each free source once (at most once a day), append what it said to the log
    and add the day's checkpoint
ontheclock news verify --out data/news       re-hash the whole log and every file
ontheclock news list                         the sources, their terms, when checked
ontheclock news coverage --data data/nflverse --season 2025 --from 2025-03-01 --to 2025-08-20
    how many of the 32 teams each source mentions in a past offseason window (scores
    nothing)
"""

from __future__ import annotations

import argparse
import re
import sys
from datetime import UTC, date, datetime
from pathlib import Path

from ontheclock.adapters.sleeper.snapshots import SnapshotError
from ontheclock.news.anchor import AUTHORITIES
from ontheclock.news.collect import collect
from ontheclock.news.coverage import coverage
from ontheclock.news.evidence import EvidenceError, EvidenceStore
from ontheclock.news.fetch import Fetcher
from ontheclock.news.sources import SOURCES, pick
from ontheclock.nflverse.cache import Cache, NflverseError
from ontheclock.nflverse.cli import DEFAULT_OUT, parse_seasons

DEFAULT_EVIDENCE = Path("data/news")


def _iso(text: str) -> date:
    try:
        return date.fromisoformat(text)
    except ValueError:
        raise argparse.ArgumentTypeError(f"{text!r} is not a date like 2025-08-20") from None


def _positive(text: str) -> int:
    value = int(text)
    if value < 1:
        raise argparse.ArgumentTypeError("must be 1 or more")
    return value


def _checkpoint(text: str) -> tuple[int, str]:
    seq, _, digest = text.partition(":")
    if not seq.isdecimal() or not int(seq) or not re.fullmatch(r"[0-9a-f]{64}", digest):
        raise argparse.ArgumentTypeError(f"{text!r} is not SEQ:HASH (as printed by collect)")
    return int(seq), digest


def add_parser(platforms: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    news = platforms.add_parser("news", help="the news layer's evidence log")
    commands = news.add_subparsers(dest="command", required=True)
    collect_cmd = commands.add_parser("collect", help="read the free sources into the log")
    collect_cmd.add_argument("--out", type=Path, default=DEFAULT_EVIDENCE)
    collect_cmd.add_argument("--sources", nargs="+", choices=sorted(SOURCES), metavar="ID")
    collect_cmd.add_argument(
        "--seasons",
        type=parse_seasons,
        help="seasons of the per-season tables (default: this and last year)",
    )
    collect_cmd.add_argument(
        "--no-anchor",
        action="store_true",
        help="do not ask the free timestamp authorities to stamp the head (default: ask)",
    )
    verify = commands.add_parser("verify", help="re-hash the log and its files")
    verify.add_argument("--out", type=Path, default=DEFAULT_EVIDENCE)
    verify.add_argument(
        "--expect",
        type=_checkpoint,
        metavar="SEQ:HASH",
        help="a checkpoint copied out earlier: the log must still hold that line",
    )
    verify.add_argument(
        "--recent", type=_positive, metavar="N", help="re-read the bodies of the last N lines only"
    )
    commands.add_parser("list", help="the sources and their terms")
    cover = commands.add_parser("coverage", help="teams covered per source in a past window")
    cover.add_argument("--data", type=Path, default=DEFAULT_OUT, help="nflverse cache folder")
    cover.add_argument("--season", type=int, required=True)
    cover.add_argument("--from", dest="start", type=_iso, required=True)
    cover.add_argument("--to", dest="end", type=_iso, required=True)


def _now() -> datetime:
    """The clock the collector reads (tests replace it)."""
    return datetime.now(UTC)


def run(args: argparse.Namespace) -> int:
    if args.command == "list":
        return _list()
    if args.command == "verify":
        return _verify(args)
    if args.command == "coverage":
        return _coverage(args)
    return _collect(args)


def _list() -> int:
    for source in SOURCES.values():
        checked = source.terms_checked.isoformat() if source.terms_checked else "NOT CHECKED"
        print(f"{source.id}: {source.title}; terms checked {checked}")
        print(f"    {source.terms}")
    return 0


def _verify(args: argparse.Namespace) -> int:
    report = EvidenceStore(args.out).verify(expect=args.expect, recent=args.recent)
    for problem in report.problems:
        print(problem)
    for note in report.notes:
        print(f"note: {note}")
    print("ok" if not report.problems else f"{len(report.problems)} problem(s)")
    return 1 if report.problems else 0


def _size_of(root: Path) -> int:
    return sum(p.stat().st_size for p in root.rglob("*") if p.is_file())


def _collect(args: argparse.Namespace) -> int:
    year = _now().year
    seasons = args.seasons or [year - 1, year]
    try:
        sources = pick(args.sources)
        store = EvidenceStore(args.out)
        run = collect(
            store, Fetcher(), sources, seasons, _now, None if args.no_anchor else AUTHORITIES
        )
        size = _size_of(args.out)
    except (ValueError, EvidenceError, SnapshotError, OSError) as error:
        print(f"failed: {error}", file=sys.stderr)
        return 1
    for result in run.results:
        print(result.line())
    digest = run.digest
    print(f"store size: {size / 1_000_000:.1f} MB")
    print(f"checkpoint {digest.day}: through seq {digest.through_seq}, head {digest.head_hash}")
    for line in run.anchors:
        print(line)
    print(f"keep outside this folder: {digest.through_seq}:{digest.head_hash}")
    return 1 if any(r.status == "failed" for r in run.results) else 0


def _coverage(args: argparse.Namespace) -> int:
    if args.end < args.start:
        print("failed: --to is before --from", file=sys.stderr)
        return 1
    cache = Cache(args.data)
    print(f"teams mentioned between {args.start} and {args.end} (season {args.season})")
    for source in SOURCES.values():
        if source.in_season_only:
            print(f"{source.id}: in-season only (rows start at week 1): not counted")
            continue
        season = args.season if source.table.per_season else None
        try:
            found = coverage(
                source, cache.rows(source.table.name, season), args.start, args.end, args.season
            )
        except NflverseError as error:
            print(f"{source.id}: not in the cache ({error})")
            continue
        missing = ", ".join(found.missing) or "none"
        print(f"{source.id}: {len(found.teams)}/32 teams, {found.items} items; missing: {missing}")
    return 0
