"""``ontheclock jobs ...``: run the PC job queue, or check a job file."""

from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path

from ontheclock.jobs.runner import GB, JobRunner, RunnerBusyError
from ontheclock.jobs.spec import JobRejectedError, parse_job, plan


def add_parser(groups: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    jobs = groups.add_parser("jobs", help="run queued jobs on this computer, one at a time")
    commands = jobs.add_subparsers(dest="command", required=True)
    run = commands.add_parser("run", help="take jobs from <data>/jobs/queue and run them")
    run.add_argument("--data", type=Path, required=True, help="the data folder")
    run.add_argument("--max-hours", type=float, default=24.0, help="then stop (default 24)")
    run.add_argument("--once", action="store_true", help="stop when the queue is empty")
    run.add_argument("--min-free-gb", type=float, default=2.0, help="free memory to start")
    run.add_argument(
        "--stop-below-gb", type=float, default=0.75, help="stop a job under this free memory"
    )
    run.add_argument("--poll-seconds", type=float, default=30.0)
    check = commands.add_parser("check", help="say whether a job file would run, and how")
    check.add_argument("job", type=Path)
    check.add_argument("--data", type=Path, required=True)


def run(args: argparse.Namespace) -> int:
    if args.command == "check":
        try:
            planned = plan(parse_job(args.job.read_text(encoding="utf-8")), args.data)
        except (JobRejectedError, OSError) as exc:
            print(f"rejected: {exc}", file=sys.stderr)
            return 1
        print(f"ok, time limit {planned.timeout_s / 3600:g} h: ontheclock {' '.join(planned.argv)}")
        return 0
    logging.getLogger("ontheclock.jobs").setLevel(logging.INFO)
    try:
        runner = JobRunner(
            args.data,
            min_free_start=args.min_free_gb * GB,
            min_free_run=args.stop_below_gb * GB,
            poll_s=args.poll_seconds,
        )
        summary = runner.run(max_hours=args.max_hours, once=args.once)
    except (ValueError, RunnerBusyError) as exc:
        raise SystemExit(str(exc)) from None
    print(summary.text())
    for result in summary.results:
        print(f"  {result.id}: {result.status} {result.reason}".rstrip())
    return 0
