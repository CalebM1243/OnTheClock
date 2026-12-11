"""Command-line tools for working with real drafts.

    ontheclock sleeper watch <draft_id>            print picks live as they happen
    ontheclock sleeper context <draft_id>          print the draft context as JSON
    ontheclock sleeper record <draft_id> <dir>     save raw Sleeper JSON as test fixtures

Tip: start a Sleeper mock draft, copy the draft id from its URL, and ``watch`` it.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import logging
import sys
from pathlib import Path

from ontheclock.adapters.sleeper import SleeperClient, SleeperDraftSource
from ontheclock.domain.events import (
    ContextLoaded,
    DraftEvent,
    PickMade,
    PicksInvalidated,
    SourceDegraded,
    SourceRecovered,
    StatusChanged,
)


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

    args = parser.parse_args(argv)
    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.WARNING,
        format="%(levelname)s %(name)s: %(message)s",
        stream=sys.stderr,
    )
    try:
        if args.command == "watch":
            asyncio.run(_watch(args.draft_id))
        elif args.command == "context":
            asyncio.run(_context(args.draft_id))
        else:
            _record(args.draft_id, args.out_dir)
    except KeyboardInterrupt:
        return 130
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
