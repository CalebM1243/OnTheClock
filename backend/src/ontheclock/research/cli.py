"""``ontheclock research ...``: what a research run would do and cost.

    ontheclock research plan --projections payload.json --season 2027 --top 150

reads a projections payload saved earlier with ``sleeper projections --save``, takes
the top players by draft position, and prints the calls a run would make and what
they would cost. It calls nothing and costs nothing. There is no command that runs
research yet: the client for a real model is not built.
"""

from __future__ import annotations

import argparse
import json
from datetime import UTC, date, datetime
from decimal import ROUND_CEILING, Decimal, InvalidOperation
from pathlib import Path

from ontheclock.adapters.sleeper.projections import STAT_ROWS
from ontheclock.research.costs import CENT, LIST_PRICES, PriceList, dollars
from ontheclock.research.plan import (
    CostEstimate,
    Plan,
    ResearchSettings,
    StepKind,
    build_plan,
    estimate,
)
from ontheclock.research.players import ADP_KEYS, players_from_rows
from ontheclock.research.store import ResearchStore

MAX_PAYLOAD_BYTES = 50_000_000
MAX_TOP = 1000


def add_parser(groups: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    research = groups.add_parser("research", help="plan and price player research")
    commands = research.add_subparsers(dest="command", required=True)
    plan = commands.add_parser(
        "plan", help="the calls a research run would make and their cost (calls nothing)"
    )
    plan.add_argument(
        "--projections",
        type=Path,
        required=True,
        help="a payload saved with `sleeper projections --save`",
    )
    plan.add_argument("--season", required=True, help="the season researched, such as 2027")
    plan.add_argument("--top", type=int, default=150, help="players, by draft position")
    plan.add_argument("--adp", choices=ADP_KEYS, default="adp_ppr", help="which draft position")
    plan.add_argument(
        "--dir",
        type=Path,
        default=Path("data/research"),
        help="the research cache (read only here)",
    )
    plan.add_argument("--cap", help="a spending cap in dollars to check the plan against")


def run(args: argparse.Namespace) -> int:
    try:
        settings = ResearchSettings(season=args.season)
    except ValueError as exc:
        raise SystemExit(f"cannot plan research: {exc}") from None
    if not 1 <= args.top <= MAX_TOP:
        raise SystemExit(f"--top must be between 1 and {MAX_TOP}")
    cap = _amount(args.cap) if args.cap is not None else None
    try:
        if args.projections.stat().st_size > MAX_PAYLOAD_BYTES:
            raise SystemExit(f"{args.projections} is too large to be a projections file")
        rows = STAT_ROWS.validate_python(json.loads(args.projections.read_text(encoding="utf-8")))
    except OSError as exc:
        raise SystemExit(f"cannot read {args.projections}: {exc.strerror or exc}") from None
    except ValueError:  # not JSON, not text, or not rows of the projections shape
        raise SystemExit(
            f"cannot read {args.projections}: it is not a projections payload"
        ) from None
    players = players_from_rows(rows, top=args.top, adp_key=args.adp)
    if not players:
        raise SystemExit(f"{args.projections} lists no drafted players ({args.adp})")
    plan = build_plan(players, ResearchStore(args.dir), settings, _today())
    print(describe(plan, estimate(plan, LIST_PRICES, settings), LIST_PRICES, cap))
    return 0


def _today() -> date:
    return datetime.now(UTC).date()


def _amount(text: str) -> Decimal:
    try:
        amount = Decimal(text.removeprefix("$"))
    except InvalidOperation:
        raise SystemExit(f"--cap must be an amount in dollars, not {text!r}") from None
    if not amount.is_finite() or amount < 0:
        raise SystemExit("--cap must be an amount of 0 or more")
    return amount


def describe(plan: Plan, cost: CostEstimate, prices: PriceList, cap: Decimal | None) -> str:
    """The plan and its price, for a person."""
    lines = [
        f"research plan for {plan.season}: {len(plan.players)} players",
        f"  already cached: {plan.packs_reused} source packs, {plan.findings_reused} findings",
    ]
    for reason, count in sorted(plan.left_out.items()):
        lines.append(f"  left out: {count} ({reason})")
    if not plan.steps:
        lines.append("nothing to do: everything is cached")
        return "\n".join(lines)
    lines.append("calls:")
    for kind in StepKind:
        steps = plan.of(kind)
        if steps:
            models = ", ".join(sorted({step.model for step in steps}))
            expected = cost.expected_by_kind.get(kind.value, Decimal(0))
            lines.append(
                f"  {kind.value:<9} {len(steps):>5}  about {dollars(expected):>8}  {models}"
            )
    expected_escalations, most = cost.escalations
    comfortable = (cost.expected + cost.largest_call).quantize(CENT, rounding=ROUND_CEILING)
    if most:
        lines.append(
            f"  {'escalate':<9} {expected_escalations:>5.0f}  about "
            f"{dollars(cost.expected_by_kind.get('escalate', Decimal(0))):>8}  "
            f"(a guess; at most {most})"
        )
    lines += [
        f"  web searches: about {cost.searches[0]}, at most {cost.searches[1]}",
        f"expected cost: about {dollars(cost.expected)} at list prices read on "
        f"{prices.as_of.isoformat()}",
        "  (token counts per call are guesses until a paid pilot measures them)",
        f"most it could cost if every call used all it may and was retried: "
        f"{dollars(cost.ceiling)}",
        f"a cap of {dollars(comfortable)} or more leaves room to finish "
        "if calls cost what is expected",
    ]
    if cap is not None:
        if cap < cost.expected:
            lines.append(
                f"a cap of {dollars(cap)} is under the expected cost: a run would not start"
            )
        elif cap < comfortable:
            lines.append(f"a cap of {dollars(cap)} may stop a run a few calls short")
        else:
            lines.append(f"a cap of {dollars(cap)} covers the expected cost")
    lines.append("nothing was called and nothing was spent")
    return "\n".join(lines)


__all__ = ["add_parser", "describe", "run"]
