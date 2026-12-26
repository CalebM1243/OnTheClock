"""``ontheclock story``: try Claude's week recaps before turning them on.

ontheclock story try --out DIR [--weeks 10] [--model ID ...] [--cap 3.00] [--yes]
"""

from __future__ import annotations

import argparse
import asyncio
import os
from decimal import Decimal
from pathlib import Path

import anthropic

from ontheclock.research.costs import dollars
from ontheclock.sessions.news import KEY_VARIABLE
from ontheclock.story import try_out


def add_parser(platforms: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    root = platforms.add_parser("story", help="Claude's week recaps (docs/STORY.md)")
    commands = root.add_subparsers(dest="command", required=True)
    run_ = commands.add_parser(
        "try", help="write made-up weeks with each model and report cost (spends money)"
    )
    run_.add_argument("--out", type=Path, required=True, help="folder for the texts")
    run_.add_argument("--weeks", type=int, default=try_out.WEEKS, choices=range(1, 11))
    run_.add_argument("--model", action="append", choices=try_out.MODELS, help="default: all")
    run_.add_argument("--cap", type=Decimal, default=Decimal("3.00"), help="most to spend, $")
    run_.add_argument("--yes", action="store_true", help="really send the requests")


def run(args: argparse.Namespace) -> int:
    models = tuple(args.model or try_out.MODELS)
    ceiling = try_out.most(models, args.weeks)
    print(
        f"{args.weeks} made-up weeks with {', '.join(models)}: at most "
        f"{dollars(min(ceiling, args.cap))} (normally far less)."
    )
    if not args.yes:
        print("Nothing sent. Add --yes to send the requests on your own key.")
        return 0
    if not os.environ.get(KEY_VARIABLE):
        raise SystemExit(f"story try: set {KEY_VARIABLE} first")

    async def go() -> list[try_out.Tally]:
        async with anthropic.AsyncAnthropic() as client:
            return await try_out.try_out(
                client, args.out, models=models, weeks=args.weeks, cap=args.cap
            )

    for tally in asyncio.run(go()):
        print(tally.line())
    print(f"The texts are in {args.out}")
    return 0
