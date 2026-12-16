"""``ontheclock research ...``: what a research run would do and cost, and the run.

    ontheclock research plan --projections payload.json --season 2027 --top 150

reads a projections payload saved earlier with ``sleeper projections --save``, takes
the top players by draft position, and prints the calls a run would make and what
they would cost. It calls nothing and costs nothing.

    ontheclock research run --projections payload.json --season 2027 --top 10 --cap 5

prints the same plan and stops there. **Only with ``--spend`` does it call the model,
and that costs real money** on the Anthropic account the SDK finds (``ANTHROPIC_API_KEY``
or an ``ant auth login`` profile). Before the first paid call it checks, for free, that
the account can reach every model the plan uses. The run never spends more than
``--cap`` as long as calls keep to their limits (see "How firm the limits are" in
``docs/ARCHITECTURE.md``); set a spend limit on the account as well.
"""

from __future__ import annotations

import argparse
import asyncio
import dataclasses
import json
import logging
import signal
from collections.abc import Callable
from datetime import UTC, date, datetime
from decimal import ROUND_CEILING, Decimal, InvalidOperation
from enum import Enum
from pathlib import Path
from typing import cast

import anthropic
from pydantic import ValidationError

from ontheclock.adapters.sleeper.projections import STAT_ROWS, SleeperStatRow
from ontheclock.research.anthropic_client import AnthropicResearchClient, provider_words
from ontheclock.research.check import MAX_TEAMS, check_board, current_findings, describe_check
from ontheclock.research.client import printable
from ontheclock.research.compare import MAX_LISTED as MAX_COMPARED_LISTED
from ontheclock.research.compare import compare_findings, describe_comparison
from ontheclock.research.costs import CENT, LIST_PRICES, PriceList, dollars
from ontheclock.research.live import (
    NEWS_VERSION,
    LiveSettings,
    NewsTarget,
    estimate_live,
    news_prompt,
)
from ontheclock.research.plan import (
    CostEstimate,
    Plan,
    ResearchPlayer,
    ResearchSettings,
    StepKind,
    build_plan,
    estimate,
)
from ontheclock.research.players import ADP_KEYS, players_from_rows
from ontheclock.research.prompts import GATHER_VERSION, JUDGE_VERSION, ResearchPrompts
from ontheclock.research.run import RunReport, StopReason, run_research
from ontheclock.research.store import ResearchStore

MAX_PAYLOAD_BYTES = 50_000_000
MAX_TOP = 1000
MAX_PRICE_AGE_DAYS = 45
"""A paid run is refused when the price list is older than this: the cap is kept in
dollars worked out from that list, so stale prices make the cap wrong."""
MAX_RUN_MINUTES = 24 * 60
PREFLIGHT_TIMEOUT_SECONDS = 30.0

EXIT_CHECK_FAILED = 1
"""``research check``: the board does not pass."""
EXIT_BY_HAND = 130
EXIT_TERMINATED = 143
EXIT_STOPPED_EARLY = 2
"""The run ended before the plan was done (budget, failures, a call over its limits,
or the time limit). What it finished is saved and is not paid for again."""


def add_parser(groups: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    research = groups.add_parser("research", help="plan, price and run player research")
    commands = research.add_subparsers(dest="command", required=True)
    plan = commands.add_parser(
        "plan", help="the calls a research run would make and their cost (calls nothing)"
    )
    _add_plan_options(plan)
    plan.add_argument("--top", type=int, default=150, help="players, by draft position")
    plan.add_argument("--cap", help="a spending cap in dollars to check the plan against")

    paid = commands.add_parser(
        "run",
        help="run the research: with --spend this calls the model and COSTS MONEY",
    )
    _add_plan_options(paid)
    paid.add_argument(
        "--top", type=int, required=True, help="players, by draft position (10 for a pilot)"
    )
    paid.add_argument(
        "--cap", required=True, help="the most this run may spend, in dollars, such as 5"
    )
    paid.add_argument(
        "--spend",
        action="store_true",
        help="really make the paid calls; without it the plan is printed and nothing is called",
    )
    paid.add_argument(
        "--allow-partial",
        action="store_true",
        help="start even though the cap is under the expected cost, and stop at the cap",
    )
    paid.add_argument(
        "--max-minutes",
        type=int,
        default=180,
        help="stop the run after this long (what is finished is kept)",
    )

    check = commands.add_parser(
        "check",
        help="is the researched board believable? compares it with the market (calls nothing)",
    )
    _add_plan_options(check)
    check.add_argument("--top", type=int, default=150, help="players, by draft position")
    check.add_argument("--teams", type=int, default=12, help="teams in the league assumed")
    check.add_argument("--json", action="store_true", help="print the whole check as JSON")

    compare = commands.add_parser(
        "compare",
        help="how far apart are the findings in two research folders? (calls nothing)",
    )
    compare.add_argument("--season", required=True, help="the season researched, such as 2027")
    compare.add_argument("--dir", type=Path, required=True, help="the first research folder")
    compare.add_argument("--other", type=Path, required=True, help="the second research folder")
    compare.add_argument("--json", action="store_true", help="print every difference as JSON")
    live = commands.add_parser(
        "live",
        help="what live news checks between picks would check and cost (calls nothing)",
    )
    live.add_argument("--projections", type=Path, required=True, help="a payload saved earlier")
    live.add_argument("--season", required=True, help="the season drafted, such as 2027")
    live.add_argument("--adp", choices=ADP_KEYS, default="adp_ppr", help="which draft position")
    live.add_argument(
        "--pick", type=int, default=1, help="the user's next pick (players before it are gone)"
    )
    live.add_argument("--draft-cap", default="0.25", help="dollars one draft may spend")
    live.add_argument("--day-cap", default="2", help="dollars one day may spend")
    live.add_argument("--month-cap", default="20", help="dollars one month may spend")

    checks = commands.add_parser(
        "checks",
        help="what did the checker say of each finding in a research folder? (calls nothing)",
    )
    checks.add_argument("--season", required=True, help="the season researched, such as 2027")
    checks.add_argument("--dir", type=Path, required=True, help="the research folder")
    checks.add_argument("--json", action="store_true", help="print it as JSON")


def _add_plan_options(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--projections",
        type=Path,
        required=True,
        help="a payload saved with `sleeper projections --save`",
    )
    parser.add_argument("--season", required=True, help="the season researched, such as 2027")
    parser.add_argument("--adp", choices=ADP_KEYS, default="adp_ppr", help="which draft position")
    parser.add_argument(
        "--dir", type=Path, default=Path("data/research"), help="the research cache"
    )


def run(args: argparse.Namespace) -> int:
    if args.command == "run":
        return _run(args)
    if args.command == "check":
        return _check(args)
    if args.command == "compare":
        return _compare(args)
    if args.command == "checks":
        return _checks(args)
    if args.command == "live":
        return _live(args)
    plan, settings, _ = _plan(args)
    cap = _amount(args.cap) if args.cap is not None else None
    print(describe(plan, estimate(plan, LIST_PRICES, settings), LIST_PRICES, cap))
    return 0


def _plan(args: argparse.Namespace) -> tuple[Plan, ResearchSettings, ResearchStore]:
    try:
        settings = ResearchSettings(
            season=args.season, gather_version=GATHER_VERSION, judge_version=JUDGE_VERSION
        )
    except ValueError as exc:
        raise SystemExit(f"cannot plan research: {exc}") from None
    _, players = _players(args)
    store = ResearchStore(args.dir)
    return build_plan(players, store, settings, _today()), settings, store


def _players(args: argparse.Namespace) -> tuple[list[SleeperStatRow], list[ResearchPlayer]]:
    """The payload's rows, and the players a run would research: the top of the draft
    board, first drafted first."""
    if not 1 <= args.top <= MAX_TOP:
        raise SystemExit(f"--top must be between 1 and {MAX_TOP}")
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
    return rows, players


def _today() -> date:
    return datetime.now(UTC).date()


def season_under_way(season: str, today: date) -> bool:
    """Whether ``season``'s games are being played (the first week of September to
    the middle of January, roughly: nothing depends on the exact days)."""
    if not season.isdecimal() or not 2000 <= int(season) <= 2200:
        return False
    return date(int(season), 9, 1) <= today <= date(int(season) + 1, 1, 15)


# ---------------------------------------------------------------------- the check


def _check(args: argparse.Namespace) -> int:
    """Exit 0 if the researched board passes, 1 if it fails."""
    if not 2 <= args.teams <= MAX_TEAMS:
        raise SystemExit(f"--teams must be between 2 and {MAX_TEAMS}")
    try:
        season = ResearchSettings(season=args.season).season
    except ValueError as exc:
        raise SystemExit(f"cannot check research: {exc}") from None
    rows, players = _players(args)
    findings, stale, disputed = current_findings(ResearchStore(args.dir), season)
    try:
        check = check_board(
            rows,
            players,
            findings,
            adp_key=args.adp,
            teams=args.teams,
            stale_left_out=stale,
            disputed_left_out=disputed,
        )
    except ValueError as exc:  # weekly rows, or a payload no board can be made of
        raise SystemExit(f"cannot check {args.projections}: {exc}") from None
    if args.json:
        print(json.dumps(dataclasses.asdict(check) | {"passed": check.passed}, indent=1))
    else:
        print(describe_check(check))
    return 0 if check.passed else EXIT_CHECK_FAILED


def _checks(args: argparse.Namespace) -> int:
    """What the checker said of each stored finding, for someone to read: whether a
    fault filed as minor should have been serious is a model's call, and the only
    check on it is a person reading these lines after a run."""
    try:
        season = ResearchSettings(season=args.season).season
    except ValueError as exc:
        raise SystemExit(f"cannot read research: {exc}") from None
    if not args.dir.is_dir():
        raise SystemExit(f"cannot read research: {args.dir} is not a folder")
    store = ResearchStore(args.dir)
    stored = store.stored_findings(season)
    unreadable = store.unreadable_findings(season)
    checked = [one for one in stored if one.reviewed]
    serious = [one for one in checked if one.objections]
    minor_only = [one for one in checked if one.minor_objections and not one.objections]
    dropped_only = [
        one
        for one in checked
        if one.conceded_notes and not one.objections and not one.minor_objections
    ]
    counts = {
        "findings": len(stored),
        "checked": len(checked),
        "objected_to": len(serious),
        "given_again": sum(one.revised for one in serious),
        "in_dispute": sum(one.disputed for one in serious),
        "minor_only": len(minor_only),
        "not_counted": sum(len(one.conceded_notes) for one in checked),
        "unreadable": unreadable,
    }
    listed = [
        {
            "player_id": one.finding.player_id,
            "criterion": one.finding.criterion,
            "serious": list(one.objection_notes[: one.objections]),
            "minor": list(one.objection_notes[one.objections :]),
            "not_counted": list(one.conceded_notes),
            "given_again": one.revised,
            "first_summary": one.before_revision.summary if one.before_revision else None,
            "summary": one.finding.summary,
        }
        for one in (*serious, *minor_only, *dropped_only)
    ]
    if args.json:
        print(json.dumps({**counts, "listed": listed}, indent=1))
        return 0
    print(
        f"findings: {counts['findings']}, checked: {counts['checked']}; objected to: "
        f"{counts['objected_to']} ({counts['given_again']} given again, "
        f"{counts['in_dispute']} in dispute); minor faults only: {counts['minor_only']}"
    )
    if counts["not_counted"]:
        print(
            f"entries not counted as objections (the checker called the statement "
            f'supported): {counts["not_counted"]}; each is listed below as "not counted"'
        )
    names: dict[str, str] = {}
    for entry in listed:
        player_id = str(entry["player_id"])
        if player_id not in names:
            pack = store.pack(season, player_id)
            names[player_id] = pack.name if pack is not None else player_id
        kind = (
            "objected to"
            if entry["serious"]
            else "minor only"
            if entry["minor"]
            else "nothing counted"
        )
        again = ", given again" if entry["given_again"] else ""
        print(f"{_one_line(names[player_id])}, {entry['criterion']} ({kind}{again})")
        for label in ("serious", "minor", "not_counted"):
            said = entry[label]
            for line in said if isinstance(said, list) else ():
                print(f"  {label.replace('_', ' ')}: {_one_line(str(line))}")
        if entry["first_summary"] is not None:
            print(f"  first:  {_one_line(str(entry['first_summary']))}")
        print(f"  now:    {_one_line(str(entry['summary']))}")
    if unreadable:
        print(f"files that could not be read and were left out: {unreadable}")
    return 0


def _one_line(text: str) -> str:
    """Stored text as one line a terminal will not act on: a file on disk may be
    older than the cleaning done when a reply is read, or edited by hand."""
    return " ".join(printable(text).split())


def _compare(args: argparse.Namespace) -> int:
    """Two folders of findings side by side. Every finding filed counts, stale or
    not: the question is how the two differ, not which a run would keep."""
    try:
        season = ResearchSettings(season=args.season).season
    except ValueError as exc:
        raise SystemExit(f"cannot compare research: {exc}") from None
    for folder in (args.dir, args.other):
        if not folder.is_dir():
            raise SystemExit(f"cannot compare research: {folder} is not a folder")
    first, second = ResearchStore(args.dir), ResearchStore(args.other)
    found = compare_findings(first.findings(season), second.findings(season))
    unreadable = (first.unreadable_findings(season), second.unreadable_findings(season))
    if args.json:
        print(json.dumps({**dataclasses.asdict(found), "unreadable": unreadable}, indent=1))
        return 0
    names: dict[str, str] = {}
    for one in found.differences[:MAX_COMPARED_LISTED]:
        if one.player_id not in names:
            pack = first.pack(season, one.player_id) or second.pack(season, one.player_id)
            names[one.player_id] = pack.name if pack is not None else one.player_id
    print(describe_comparison(found, names))
    if any(unreadable):
        print(
            f"files that could not be read and were left out: {unreadable[0]} in the "
            f"first folder, {unreadable[1]} in the second (a finding the other folder "
            "has then shows as only in that one)"
        )
    return 0


# ------------------------------------------------------------------------ the run


def _sdk() -> anthropic.AsyncAnthropic:
    """The SDK client for a paid run. It finds the credentials itself (the
    ``ANTHROPIC_API_KEY`` variable or an ``ant auth login`` profile); this program
    never reads, prints or stores them."""
    return anthropic.AsyncAnthropic()


def _run(args: argparse.Namespace) -> int:
    cap = _amount(args.cap)
    if not 1 <= args.max_minutes <= MAX_RUN_MINUTES:
        raise SystemExit(f"--max-minutes must be between 1 and {MAX_RUN_MINUTES}")
    plan, settings, store = _plan(args)
    prices = LIST_PRICES
    cost = estimate(plan, prices, settings)
    print(describe(plan, cost, prices, cap, spending=args.spend))
    if not plan.steps:
        return 0
    if season_under_way(plan.season, _today()):
        print(
            f"note: the {plan.season} season is under way. Research is for the weeks "
            "before a draft: findings adjust a projection of the whole season, and "
            "this week's news weighs more in them than it will have mattered."
        )
    if not args.spend:
        print("this was a dry run: add --spend to make these calls and pay for them")
        return 0
    if cap <= 0:
        raise SystemExit("--cap must be more than 0 to spend anything")
    if cost.expected > cap and not args.allow_partial:
        raise SystemExit(
            f"this run is expected to cost {dollars(cost.expected)}, over the "
            f"{dollars(cap)} cap: nothing was called. Raise --cap, lower --top, or pass "
            "--allow-partial to stop at the cap."
        )
    age = (_today() - prices.as_of).days
    if age > MAX_PRICE_AGE_DAYS:
        raise SystemExit(
            f"the price list was read on {prices.as_of.isoformat()}, {age} days ago: "
            "nothing was called. Check the provider's pricing page and update "
            "LIST_PRICES in research/costs.py first, or the cap is in the wrong dollars."
        )
    # Whatever -v says, the libraries under the SDK stay quiet: their debug lines
    # hold requests, and requests hold prompts and headers.
    for name in ("anthropic", "httpx2", "httpcore2"):
        logging.getLogger(name).setLevel(logging.WARNING)
    # The run's name is chosen here, so that its report can be read back and shown
    # when the run is stopped from outside and has no chance to hand it over.
    name = datetime.now(UTC).strftime("%Y%m%dT%H%M%S_%fZ")
    go_on = "Run the same command again to go on; finished work is not paid for twice."
    paying: list[bool] = []  # filled once the free check has passed
    try:
        report = asyncio.run(_spend(plan, settings, store, prices, cap, args, name, paying))
    except KeyboardInterrupt:
        if not paying:
            print("stopped by hand during the free check: nothing was spent")
            return EXIT_BY_HAND
        print(f"stopped by hand: what was finished is saved. {go_on}")
        print(_saved(store, name))
        return EXIT_BY_HAND
    if report is _Stopped.TERMINATED:
        print(f"stopped by a terminate signal: what was finished is saved. {go_on}")
        print(_saved(store, name))
        return EXIT_TERMINATED
    if not isinstance(report, RunReport):
        print(f"stopped after {args.max_minutes} minutes: what was finished is saved. {go_on}")
        print(_saved(store, name))
        return EXIT_STOPPED_EARLY
    print(report.summary())
    print(f"the report is in {store.root / 'runs' / (report.run_id + '.json')}")
    return 0 if report.stop_reason is StopReason.COMPLETED else EXIT_STOPPED_EARLY


def _saved(store: ResearchStore, name: str) -> str:
    """What a run that was stopped from outside had spent, from the report it saved on
    its way out. Calls that were still out when it was stopped are counted at the
    most they could have cost: the provider's bill may be lower, never higher."""
    path = store.root / "runs" / f"{name}.json"
    try:
        report = RunReport.model_validate(store.run(name))
    except ValidationError:
        return (
            f"the run's report could not be read back (looked for {path}): check what "
            "was spent in the provider's console"
        )
    return f"{report.summary()}\nthe report is in {path}"


async def _spend(
    plan: Plan,
    settings: ResearchSettings,
    store: ResearchStore,
    prices: PriceList,
    cap: Decimal,
    args: argparse.Namespace,
    name: str,
    paying: list[bool],
) -> RunReport | _Stopped:
    """The paid part. A :class:`_Stopped` means the run was stopped from outside (it
    saved its own report on the way out). ``paying`` is marked once the free check
    has passed and paid calls may begin."""
    task = cast("asyncio.Task[object]", asyncio.current_task())
    terminated: list[bool] = []

    def terminate() -> None:
        terminated.append(True)
        task.cancel()

    async with _sdk() as sdk:
        await _preflight(sdk, sorted({step.model for step in plan.steps}))
        print("the account reaches every model in the plan; starting paid calls", flush=True)
        paying.append(True)
        unwatch = _watch_terminate(terminate)
        try:
            async with asyncio.timeout(args.max_minutes * 60):
                return await run_research(
                    plan,
                    client=AnthropicResearchClient(sdk),
                    prompts=ResearchPrompts(),
                    store=store,
                    settings=settings,
                    prices=prices,
                    cap=cap,
                    today=_today(),
                    allow_partial=args.allow_partial,
                    run_id=name,
                )
        except TimeoutError:
            return _Stopped.TIME
        except asyncio.CancelledError:
            if not terminated:
                raise
            task.uncancel()
            return _Stopped.TERMINATED
        finally:
            unwatch()


class _Stopped(Enum):
    """Why a run was stopped from outside."""

    TIME = "time"
    TERMINATED = "terminated"


def _watch_terminate(stop: Callable[[], None]) -> Callable[[], None]:
    """Call ``stop`` when this process is asked to end (SIGTERM, what ``kill`` and most
    process managers send), so that a run in the background winds up and saves its
    report like one stopped with Ctrl-C. Returns what undoes it. Where signals cannot
    be watched (Windows, or not the main thread) nothing is watched: a process killed
    there leaves no report, only what it had already stored."""
    loop = asyncio.get_running_loop()
    try:
        loop.add_signal_handler(signal.SIGTERM, stop)
    except (NotImplementedError, RuntimeError, ValueError):
        return lambda: None

    def unwatch() -> None:
        loop.remove_signal_handler(signal.SIGTERM)

    return unwatch


async def _preflight(sdk: anthropic.AsyncAnthropic, models: list[str]) -> None:
    """Check for free that the account can use every model, before anything is paid
    for: counting tokens costs nothing, and fails the same way a paid call would for
    a wrong key, a model the account cannot reach or a misspelt model name."""
    checker = sdk.with_options(max_retries=1, timeout=PREFLIGHT_TIMEOUT_SECONDS)
    for model in models:
        try:
            await checker.messages.count_tokens(
                model=model, messages=[{"role": "user", "content": "ready?"}]
            )
        except anthropic.APIStatusError as exc:
            hint = {
                401: "the key was not accepted",
                403: "the account may not use this model",
                404: "the provider does not know this model",
                400: "the provider refused the check; if its words below do not say why, "
                "look at the account's credit balance and spend limits",
            }.get(exc.status_code, "the provider refused the check")
            said = provider_words(exc)
            asked = exc.request_id
            if isinstance(asked, str) and asked and asked.isascii() and asked.isprintable():
                # What the provider's support asks for, and most of all when the
                # provider gave no reason.
                said = f"{said or 'nothing about why'} (request {asked[:80]})"
            raise SystemExit(
                f"cannot use {model} ({type(exc).__name__} {exc.status_code}: {hint}): "
                "nothing was spent" + (f"\n  the API said: {said}" if said else "")
            ) from None
        except anthropic.AnthropicError as exc:
            raise SystemExit(
                f"cannot reach the provider to check {model} ({type(exc).__name__}): "
                "nothing was spent"
            ) from None
        except TypeError as exc:
            # How the SDK says it found no key, token or profile. Any other TypeError
            # is a bug here, and is not to be passed off as a missing key.
            if "authentication" not in str(exc).lower():
                raise
            raise SystemExit(
                "no Anthropic credentials were found: nothing was spent. Run "
                "`ant auth login`, or set ANTHROPIC_API_KEY."
            ) from None


def _amount(text: str) -> Decimal:
    try:
        amount = Decimal(text.removeprefix("$"))
    except InvalidOperation:
        raise SystemExit(f"--cap must be an amount in dollars, not {text!r}") from None
    if not amount.is_finite() or amount < 0:
        raise SystemExit("--cap must be an amount of 0 or more")
    return amount


def _live(args: argparse.Namespace) -> int:
    """The live news checks' plan for one turn and their cost; calls nothing."""
    if not 1 <= args.pick <= MAX_TOP - 50:
        raise SystemExit(f"--pick must be between 1 and {MAX_TOP - 50}")
    try:
        settings = LiveSettings(
            draft_cap=_amount(args.draft_cap),
            day_cap=_amount(args.day_cap),
            month_cap=_amount(args.month_cap),
        )
    except ValueError as exc:
        raise SystemExit(f"cannot plan live checks: {exc}") from None
    args.top = args.pick - 1 + settings.per_turn
    _, players = _players(args)
    targets = [
        NewsTarget(one.player_id, one.name, one.position, one.team, None)
        for one in players[args.pick - 1 :]
    ]
    print(describe_live(settings, LIST_PRICES, targets[: settings.per_turn], _today()))
    return 0


def describe_live(
    settings: LiveSettings, prices: PriceList, targets: list[NewsTarget], today: date
) -> str:
    """What the checks for one turn would ask, and what checks cost, for a person."""
    cost = estimate_live(settings, prices)
    lines = [
        f"live news checks with {settings.model} (prompt {NEWS_VERSION}); "
        "off on the server unless ONTHECLOCK_LIVE_NEWS is on",
        f"one turn checks up to {settings.per_turn} players; on the clock they are the "
        "top of the advice, otherwise the likeliest to be it:",
        *(
            f"  {printable(one.name)} ({one.position or '?'}, {one.nfl_team or '-'})"
            for one in targets
        ),
        f"one check: about {dollars(cost.check_expected)}, at most {dollars(cost.check_most)} "
        f"({settings.limits.searches} web searches, {settings.timeout_seconds:.0f} s timeout)",
        f"one draft: at most {cost.checks_per_draft} checks, about "
        f"{dollars(cost.draft_expected)}, at most {dollars(cost.draft_most)} "
        f"(cap {dollars(settings.draft_cap)})",
        f"caps: {dollars(settings.day_cap)} a day (about {cost.drafts_per_day} drafts "
        f"at their most), {dollars(settings.month_cap)} a month; list prices read on "
        f"{prices.as_of.isoformat()}",
    ]
    if targets:
        prompt = news_prompt(targets[0], today, settings.lookback_days)
        lines += ["the first check would ask:", f"  {prompt.text}"]
    lines.append("nothing was called and nothing was spent")
    return "\n".join(lines)


def describe(
    plan: Plan,
    cost: CostEstimate,
    prices: PriceList,
    cap: Decimal | None,
    *,
    spending: bool = False,
) -> str:
    """The plan and its price, for a person. ``spending`` leaves off the closing line
    that nothing was called: paid calls are about to start."""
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
    if cost.reviews:
        lines.append(
            f"  {'review':<9} {cost.reviews:>5}  about "
            f"{dollars(cost.expected_by_kind.get('review', Decimal(0))):>8}  "
            "(every finding about a player is checked against its notes)"
        )
        if cost.checks_only:
            lines.append(
                f"    ({cost.checks_only} of them are stored findings that only need "
                "the check: no judge call is expected for those)"
            )
        lines.append(
            f"  {'revise':<9} {cost.revisions:>5.0f}  about "
            f"{dollars(cost.expected_by_kind.get('revise', Decimal(0))):>8}  "
            f"(a guess; at most {cost.reviews})"
        )
    lines += [
        f"  web searches: about {cost.searches[0]}, at most {cost.searches[1]}",
        f"expected cost: about {dollars(cost.expected)} at list prices read on "
        f"{prices.as_of.isoformat()}",
        "  (token counts per call were measured on ten players; a larger run will differ)",
        *(
            [
                f"  the provider's bill is likely nearer {dollars(cost.likely)}: a call that "
                "searches is counted here at the dearest rate it could be billed"
            ]
            if cost.likely < cost.expected
            else []
        ),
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
    if not spending:
        lines.append("nothing was called and nothing was spent")
    return "\n".join(lines)


__all__ = ["add_parser", "describe", "describe_live", "run"]
