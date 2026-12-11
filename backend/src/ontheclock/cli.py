"""Command-line tools for working with real drafts.

    ontheclock sleeper watch <draft_id>            print picks live as they happen
    ontheclock sleeper context <draft_id>          print the draft context as JSON
    ontheclock sleeper record <draft_id> <dir>     save raw Sleeper JSON as test fixtures
    ontheclock sleeper crawl --seed <username> --season 2026 --out data/sleeper
                                                   collect finished public drafts for training
    ontheclock predict stats|train|demo ...        train and check the pick-prediction models

Tip: start a Sleeper mock draft, copy the draft id from its URL, and ``watch`` it.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import logging
import sys
from pathlib import Path

import httpx

from ontheclock import __version__
from ontheclock.adapters.errors import NotFoundError
from ontheclock.adapters.ratelimit import RateLimiter
from ontheclock.adapters.sleeper import SleeperClient, SleeperDraftSource
from ontheclock.adapters.sleeper.crawler import (
    CrawlFilter,
    CrawlLimits,
    CrawlStats,
    SleeperCrawler,
)
from ontheclock.domain.enums import LeagueKind
from ontheclock.domain.events import (
    ContextLoaded,
    DraftEvent,
    PickMade,
    PicksInvalidated,
    SourceDegraded,
    SourceRecovered,
    StatusChanged,
)
from ontheclock.prediction import cli as predict_cli
from ontheclock.prediction.corpus import CorpusWriter, UserHasher, read_draft_hashes


def _describe(event: DraftEvent) -> str:
    match event:
        case ContextLoaded(context=ctx):
            s = ctx.settings
            return (
                f"[context] {ctx.league_name or ctx.draft_id}: {s.draft_type} draft, "
                f"{s.teams} teams x {s.rounds} rounds, {ctx.league_kind}, status {ctx.status}, "
                f"{len(ctx.traded_picks)} traded picks, {len(ctx.keepers)} keepers"
            )
        case PickMade(pick=p):
            price = f" ${p.auction_amount}" if p.auction_amount is not None else ""
            keeper = " (keeper)" if p.is_keeper else ""
            return (
                f"{p.round}.{p.round_pick:02d} (#{p.pick_no}) {p.manager.name}: "
                f"{p.player.name} {p.player.position or '?'} {p.player.nfl_team or 'FA'}"
                f"{price}{keeper}"
            )
        case PicksInvalidated(from_pick_no=n):
            return f"[undo] picks from #{n} were undone"
        case StatusChanged(previous=a, current=b):
            return f"[status] {a} -> {b}"
        case SourceDegraded(consecutive_failures=n, message=m):
            return f"[warning] Sleeper unreachable ({n} failures): {m}"
        case SourceRecovered():
            return "[ok] Sleeper reachable again"
    return repr(event)  # pragma: no cover


async def _watch(draft_id: str) -> None:
    async with SleeperClient() as client:
        async for event in SleeperDraftSource(client, draft_id).events():
            print(_describe(event), flush=True)


async def _context(draft_id: str) -> None:
    async with SleeperClient() as client:
        context = await SleeperDraftSource(client, draft_id).load_context()
    print(context.model_dump_json(indent=2))


async def _fetch_raw(draft_id: str) -> dict[str, object]:
    """Every Sleeper response the adapter uses for a draft, unmodified, by file name."""
    async with SleeperClient() as client:
        draft = await client.get_raw(f"/draft/{draft_id}")
        files: dict[str, object] = {
            "draft.json": draft,
            "picks.json": await client.get_raw(f"/draft/{draft_id}/picks"),
            "traded_picks.json": await client.get_raw(f"/draft/{draft_id}/traded_picks"),
        }
        league_id = draft.get("league_id") if isinstance(draft, dict) else None
        if league_id:
            files["league.json"] = await client.get_raw(f"/league/{league_id}")
            files["users.json"] = await client.get_raw(f"/league/{league_id}/users")
            files["rosters.json"] = await client.get_raw(f"/league/{league_id}/rosters")
    return files


def _record(draft_id: str, out_dir: Path) -> None:
    files = asyncio.run(_fetch_raw(draft_id))
    out_dir.mkdir(parents=True, exist_ok=True)
    for name, data in files.items():
        (out_dir / name).write_text(json.dumps(data, indent=2, sort_keys=True) + "\n")
        print(f"wrote {out_dir / name}")


DEFAULT_SALT_FILE = Path.home() / ".ontheclock" / "corpus_salt"


async def _crawl(args: argparse.Namespace) -> CrawlStats:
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
        if args.out.exists() and not args.out.is_dir():
            raise SystemExit(f"--out must be a directory (each run adds a shard): {args.out}")
        hasher = UserHasher.from_file(args.salt_file)
        done = read_draft_hashes(args.out)
        if done:
            print(f"resuming: {len(done)} drafts already in {args.out}", file=sys.stderr)
        kinds = {LeagueKind.REDRAFT, LeagueKind.KEEPER, LeagueKind.MOCK}
        if args.include_dynasty:
            kinds.add(LeagueKind.DYNASTY)
        crawler = SleeperCrawler(
            client,
            hasher,
            crawl_filter=CrawlFilter(
                seasons=tuple(args.season),
                include_mocks=args.include_mocks,
                league_kinds=frozenset(kinds),
                min_teams=args.min_teams,
                max_teams=args.max_teams,
            ),
            limits=CrawlLimits(
                max_drafts=args.max_drafts,
                max_requests=args.max_requests,
                max_seconds=args.max_hours * 3600,
            ),
            fetch_league=not args.no_league,
        )
        with CorpusWriter.new_shard(args.out, prefix="sleeper") as writer:
            print(f"writing {writer.path}", file=sys.stderr)
            return await crawler.run(seed_ids, writer.write, skip_draft_hashes=done)


def _add_crawl_parser(commands: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    crawl = commands.add_parser(
        "crawl",
        help="collect finished public drafts for training (rate-limited, ids hashed)",
    )
    crawl.add_argument("--seed", action="append", required=True, help="username or user id")
    crawl.add_argument("--season", action="append", required=True, help="e.g. 2026; repeatable")
    crawl.add_argument(
        "--out", type=Path, required=True, help="corpus directory; each run adds a new shard"
    )
    crawl.add_argument("--max-drafts", type=int, default=1000)
    crawl.add_argument("--max-requests", type=int, default=50_000)
    crawl.add_argument("--max-hours", type=float, default=6.0)
    crawl.add_argument(
        "--per-minute", type=float, default=600, help="request rate (max 900; Sleeper allows <1000)"
    )
    crawl.add_argument("--min-teams", type=int, default=8)
    crawl.add_argument("--max-teams", type=int, default=16)
    crawl.add_argument("--include-mocks", action="store_true")
    crawl.add_argument("--include-dynasty", action="store_true")
    crawl.add_argument("--no-league", action="store_true", help="skip the league call per draft")
    crawl.add_argument("--salt-file", type=Path, default=DEFAULT_SALT_FILE)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="ontheclock", description=__doc__.splitlines()[0])
    parser.add_argument("-v", "--verbose", action="store_true", help="debug logging")
    platforms = parser.add_subparsers(dest="platform", required=True)

    sleeper = platforms.add_parser("sleeper", help="Sleeper drafts")
    commands = sleeper.add_subparsers(dest="command", required=True)
    watch = commands.add_parser("watch", help="print picks live")
    watch.add_argument("draft_id")
    context = commands.add_parser("context", help="print the draft context as JSON")
    context.add_argument("draft_id")
    record = commands.add_parser("record", help="save raw API responses as fixtures")
    record.add_argument("draft_id")
    record.add_argument("out_dir", type=Path)
    _add_crawl_parser(commands)
    predict_cli.add_parser(platforms)

    args = parser.parse_args(argv)
    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.WARNING,
        format="%(levelname)s %(name)s: %(message)s",
        stream=sys.stderr,
    )
    try:
        if args.platform == "predict":
            return predict_cli.run(args)
        if args.command == "watch":
            asyncio.run(_watch(args.draft_id))
        elif args.command == "context":
            asyncio.run(_context(args.draft_id))
        elif args.command == "crawl":
            # httpx logs full URLs, which contain account ids; keep it quiet while crawling.
            logging.getLogger("httpx").setLevel(logging.WARNING)
            logging.getLogger("httpcore").setLevel(logging.WARNING)
            stats = asyncio.run(_crawl(args))
            print(stats.summary())
        else:
            _record(args.draft_id, args.out_dir)
    except KeyboardInterrupt:
        return 130
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
