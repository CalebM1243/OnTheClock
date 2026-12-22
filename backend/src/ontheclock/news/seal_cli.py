"""``ontheclock news seal``: seal a test's forecasts, or check the seals.

ontheclock news seal --out data/news --cutoff 2027-08-27T23:59:00+00:00
    --deadline 2027-09-09T00:00:00+00:00 --require sleeper sleeper-news
    --arm sleeper=a.json --arm sleeper-news=b.json [--support effects=map.json]
ontheclock news seal --verify --out data/news --protocol CUTOFF=DEADLINE
    [--protocol ...] [--require ...]         the protocol's times: every cutoff sealed so far
    [--expect SEQ:HASH]                      the ``log`` line of a committed block

Exit codes: 0 done or passed, 1 refused or a problem, 2 sealed and intact but **not
proven**: no checked timestamp shows the seal existed by its deadline, or the protocol's
cutoffs and deadlines were not given to compare with.
"""

from __future__ import annotations

import argparse
import sys
from collections.abc import Callable, Sequence
from datetime import UTC, datetime
from pathlib import Path

from ontheclock.adapters.sleeper.snapshots import SnapshotError
from ontheclock.news.anchor import Authority
from ontheclock.news.evidence import EvidenceError, EvidenceStore
from ontheclock.news.seal import seal, verify_seals

NOT_PROVEN = 2


def _named(text: str) -> tuple[str, Path]:
    name, separator, path = text.partition("=")
    if not (name and separator and path):
        raise argparse.ArgumentTypeError(f"{text!r} is not NAME=FILE")
    return name, Path(path)


def add_parser(
    commands: argparse._SubParsersAction[argparse.ArgumentParser],
    default_out: Path,
    cutoff_type: Callable[[str], datetime],
    checkpoint_type: Callable[[str], tuple[int, str]],
) -> None:
    command = commands.add_parser("seal", help="seal a test's forecasts before the outcome")
    command.add_argument("--out", type=Path, default=default_out)
    command.add_argument("--verify", action="store_true", help="check the seals instead")
    command.add_argument("--cutoff", type=cutoff_type, help="a time with a zone")
    command.add_argument("--deadline", type=cutoff_type, help="the seal must exist by then")

    def pair(text: str) -> tuple[datetime, datetime]:
        cutoff, _, deadline = text.partition("=")
        return cutoff_type(cutoff).astimezone(UTC), cutoff_type(deadline).astimezone(UTC)

    command.add_argument(
        "--protocol",
        type=pair,
        action="append",
        default=[],
        metavar="CUTOFF=DEADLINE",
        help="with --verify: the protocol's times, once for each cutoff",
    )
    command.add_argument("--require", nargs="+", default=[], metavar="NAME", help="arms needed")
    for flag, what in (("--arm", "a forecast"), ("--support", "a file frozen with them")):
        command.add_argument(
            flag, type=_named, action="append", default=[], metavar="NAME=FILE", help=what
        )
    command.add_argument(
        "--expect", type=checkpoint_type, metavar="SEQ:HASH", help="with --verify only"
    )


def run(
    args: argparse.Namespace,
    clock: Callable[[], datetime],
    authorities: Sequence[Authority],
) -> int:
    try:
        store = EvidenceStore(args.out)
        if args.verify:
            return _verify(args, store, clock, authorities)
        return _seal(args, store, clock, authorities)
    except (EvidenceError, SnapshotError, OSError) as error:
        print(f"failed: {error}", file=sys.stderr)
        return 1


def _verify(
    args: argparse.Namespace,
    store: EvidenceStore,
    clock: Callable[[], datetime],
    authorities: Sequence[Authority],
) -> int:
    protocol = dict(args.protocol)
    problem = None
    if args.arm or args.support or args.cutoff or args.deadline:
        problem = "--verify takes --protocol, not --arm, --support, --cutoff or --deadline"
    elif len(protocol) != len(args.protocol):
        problem = "a cutoff is given twice"
    if problem:
        print(f"failed: {problem}", file=sys.stderr)
        return 1
    report = verify_seals(
        store,
        required=args.require,
        protocol=protocol,
        expect=args.expect,
        authorities=authorities,
        now=clock(),
    )
    for problem in [*report.problems, *report.unproven]:
        print(problem)
    for note in report.notes:
        print(f"note: {note}")
    if report.problems:
        print(f"{len(report.problems)} problem(s)")
        return 1
    if report.unproven:
        print("NOT PROVEN")
        return NOT_PROVEN
    print("ok")
    return 0


def _seal(
    args: argparse.Namespace,
    store: EvidenceStore,
    clock: Callable[[], datetime],
    authorities: Sequence[Authority],
) -> int:
    names = [name for name, _ in [*args.arm, *args.support]]
    problem = None
    if args.cutoff is None or args.deadline is None:
        problem = "give the --cutoff and the --deadline"
    elif args.expect is not None or args.protocol:
        problem = "--expect and --protocol go with --verify"
    elif len(set(names)) != len(names):
        problem = "a name is given twice"
    if problem:
        print(f"failed: {problem}", file=sys.stderr)
        return 1
    done = seal(
        store,
        dict(args.arm),
        args.require,
        args.cutoff,
        args.deadline,
        clock,
        support=dict(args.support),
        authorities=authorities,
    )
    for line in done.anchors:
        print(line)
    print("commit this block:")
    print(done.block())
    if not done.stamped:
        print(
            "NOT PROVEN: sealed, but no checked timestamp covers it yet: run `ontheclock "
            "news collect` on this folder before the deadline",
            file=sys.stderr,
        )
        return NOT_PROVEN
    return 0
