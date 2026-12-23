"""``ontheclock sleeper seasons``: collect finished public Sleeper league seasons (rosters,
weekly lineups and points, adds, drops, claims and FAAB bids) for the waiver backtest.
See :mod:`ontheclock.adapters.sleeper.season_crawl` and docs/WAIVERS.md."""

from __future__ import annotations

import argparse
import logging
import os
import sys
from pathlib import Path

import httpx

from ontheclock import __version__
from ontheclock.adapters.errors import NotFoundError
from ontheclock.adapters.ratelimit import RateLimiter
from ontheclock.adapters.sleeper import SleeperClient
from ontheclock.adapters.sleeper.season_crawl import (
    SeasonCrawlFilter,
    SeasonCrawlLimits,
    SeasonCrawlStats,
    SleeperSeasonCrawler,
)
from ontheclock.inseason.seasons import (
    SEASON_SHARD_PREFIX,
    LeagueKindCode,
    SeasonWriter,
    read_league_hashes,
)
from ontheclock.prediction.corpus import UserHasher, shard_files
from ontheclock.prediction.forget import ForgottenList

SALT_CHECK_FILE = "salt-check.txt"
"""Kept in a seasons folder: the salt's fingerprint, so a piece made with another salt is
refused (the same league would be kept twice under two names)."""

MAX_PER_MINUTE = 900
"""Sleeper asks for under 1,000 calls a minute. The default is 600, and the PC job
queue never allows more than that."""


def add_parser(
    commands: argparse._SubParsersAction[argparse.ArgumentParser],
    *,
    default_salt: Path,
    default_forgotten: Path,
) -> None:
    seasons = commands.add_parser(
        "seasons",
        help="collect finished public league seasons (weekly lineups, claims, FAAB bids) "
        "for the waiver backtest (rate-limited, ids hashed)",
    )
    seasons.add_argument("--seed", action="append", required=True, help="username or user id")
    seasons.add_argument("--season", action="append", required=True, help="e.g. 2025; repeatable")
    seasons.add_argument(
        "--seed-draft-season",
        action="append",
        default=[],
        help="also visit the people the seeds drafted with (mock rooms too) in this "
        "season; repeatable (for a seed with no league in the crawl's seasons)",
    )
    seasons.add_argument(
        "--out", type=Path, required=True, help="seasons directory; each run adds a new shard"
    )
    seasons.add_argument("--max-seasons", type=int, default=500)
    seasons.add_argument("--max-requests", type=int, default=50_000)
    seasons.add_argument("--max-hours", type=float, default=6.0)
    seasons.add_argument("--per-minute", type=float, default=600, help="request rate (max 900)")
    seasons.add_argument("--min-teams", type=int, default=8)
    seasons.add_argument("--max-teams", type=int, default=16)
    seasons.add_argument("--max-week", type=int, default=18, help="last week to read (1-18)")
    seasons.add_argument(
        "--kinds",
        nargs="+",
        action="extend",  # the job queue sends one --kinds=x for each
        choices=[k.value for k in LeagueKindCode],
        help="league kinds to keep (default: redraft keeper)",
    )
    seasons.add_argument("--include-dynasty", action="store_true")
    seasons.add_argument("--include-best-ball", action="store_true")
    seasons.add_argument("--salt-file", type=Path, default=default_salt)
    seasons.add_argument(
        "--need-salt",
        action="store_true",
        help="stop if the salt file (or the salt environment variable) doesn't exist, "
        "instead of making a new one; use it from the second piece of a crawl on",
    )
    seasons.add_argument("--forgotten", type=Path, default=default_forgotten)


def _filter(args: argparse.Namespace) -> SeasonCrawlFilter:
    kinds = {LeagueKindCode(k) for k in getattr(args, "kinds", None) or ("redraft", "keeper")}
    if args.include_dynasty:
        kinds.add(LeagueKindCode.DYNASTY)
    try:
        return SeasonCrawlFilter(
            seasons=tuple(args.season),
            kinds=frozenset(kinds),
            min_teams=args.min_teams,
            max_teams=args.max_teams,
            include_best_ball=args.include_best_ball,
            max_week=args.max_week,
            seed_draft_seasons=tuple(args.seed_draft_season),
        )
    except ValueError as exc:
        raise SystemExit(str(exc)) from None


def _limits(args: argparse.Namespace) -> SeasonCrawlLimits:
    if not 0 < args.per_minute <= MAX_PER_MINUTE:
        raise SystemExit(f"--per-minute must be above 0 and at most {MAX_PER_MINUTE}")
    try:
        return SeasonCrawlLimits(
            max_seasons=args.max_seasons,
            max_requests=args.max_requests,
            max_seconds=args.max_hours * 3600,
        )
    except ValueError as exc:
        raise SystemExit(str(exc)) from None


def _check_salt(out: Path, hasher: UserHasher) -> None:
    """Refuse a folder collected with another salt; mark one that has no mark yet."""
    mark = out / SALT_CHECK_FILE
    wanted = hasher.salt_check()
    if mark.is_file():
        if mark.read_text().strip() != wanted:
            raise SystemExit(
                f"{out} was collected with another salt file: pass that one with --salt-file"
            )
        return
    if shard_files(out):
        print(
            f"warning: {out} has shards from before the salt check existed; its salt can't "
            "be verified. Writing the check from this salt: make sure it is the one used.",
            file=sys.stderr,
        )
    out.mkdir(parents=True, exist_ok=True)
    mark.write_text(wanted + "\n")


async def crawl(args: argparse.Namespace) -> SeasonCrawlStats:
    crawl_filter, limits = _filter(args), _limits(args)
    if args.out.exists() and not args.out.is_dir():
        raise SystemExit(f"--out must be a directory (each run adds a shard): {args.out}")
    if any(not s.name.startswith(SEASON_SHARD_PREFIX) for s in shard_files(args.out)):
        raise SystemExit(f"{args.out} holds draft corpus shards: give seasons their own folder")
    have_salt = args.salt_file.exists() or bool(os.environ.get(UserHasher.SALT_ENV))
    if not have_salt:
        # A folder with a salt mark was made with a salt that must be passed again: a
        # new one would only be refused, and would leave a stray salt file behind.
        if getattr(args, "need_salt", False):
            raise SystemExit(
                f"--need-salt: no salt file at {args.salt_file} (and no {UserHasher.SALT_ENV}); "
                "pass the salt file of the first piece with --salt-file"
            )
        if (args.out / SALT_CHECK_FILE).is_file():
            raise SystemExit(
                f"{args.out} was collected with a salt file, but {args.salt_file} doesn't "
                "exist: pass that salt file with --salt-file"
            )
    hasher = UserHasher.from_file(args.salt_file)
    _check_salt(args.out, hasher)  # before any call
    # Before any call: without the list, leagues of people who asked out could be kept.
    try:
        forgotten = ForgottenList.load(args.forgotten, hasher)
    except (OSError, ValueError) as exc:
        raise SystemExit(f"cannot read the forgotten list: {exc}") from None
    limiter = RateLimiter(args.per_minute)
    http = httpx.AsyncClient(
        timeout=10.0,
        headers={"User-Agent": f"OnTheClock/{__version__}"},
        event_hooks={"request": [limiter.on_request]},
    )
    async with http, SleeperClient(http=http, redact_logs=True) as client:
        seed_ids = []
        for seed in args.seed:
            try:
                seed_ids.append((await client.get_user(seed)).user_id)
            except NotFoundError:
                raise SystemExit(f"Sleeper has no user {seed!r}") from None
        done = read_league_hashes(args.out)
        if done:
            print(f"resuming: {len(done)} seasons already in {args.out}", file=sys.stderr)
        crawler = SleeperSeasonCrawler(
            client, hasher, crawl_filter=crawl_filter, limits=limits,
            forgotten=forgotten.hashes,
        )  # fmt: skip
        with SeasonWriter.new_shard(args.out) as writer:
            print(f"writing {writer.path}", file=sys.stderr)
            return await crawler.run(seed_ids, writer.write, skip=done)


def quiet_http_logs() -> None:
    """httpx logs full URLs, which contain account and league ids."""
    logging.getLogger("httpx").setLevel(logging.WARNING)
    logging.getLogger("httpcore").setLevel(logging.WARNING)
