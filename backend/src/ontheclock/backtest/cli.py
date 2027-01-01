"""``ontheclock backtest ...``: replay past drafts with our advice and score the teams.

    ontheclock backtest run --corpus data/sleeper --season 2025 \\
        --projections 2025-projections.json --stats 2025-stats.json \\
        --weeks 2025-W34:2025-W36 --models data/models --out report.json
        does following the advice draft better teams than taking the best by ADP?
    ontheclock backtest run --auction next ... (as above)
        does bidding as the auction advice says buy better teams than the managers?
    ontheclock backtest adp-check --corpus data/sleeper --season 2025 \\
        --projections 2025-projections.json
        was a projections payload made before the season? (its ADP, week by week)

Plain statistics on this machine: no API calls and no cost. The payloads are Sleeper's
season projections and season stats, saved with ``ontheclock sleeper projections
--save`` or fetched by hand; they are never committed.
"""

from __future__ import annotations

import argparse
import json
import math
import re
import sys
from pathlib import Path

from ontheclock.adapters.sleeper.projections import STAT_ROWS, SleeperStatRow
from ontheclock.backtest import whole_cli
from ontheclock.backtest.adp_check import adp_agreement, leak_check, payload_adp
from ontheclock.backtest.auction import PAY_RULES
from ontheclock.backtest.dynasty_cli import add_dynasty_parser, run_dynasty_command
from ontheclock.backtest.in_season import cli as in_season_cli
from ontheclock.backtest.pooled import format_pooled, pool
from ontheclock.backtest.replay import ROOMS
from ontheclock.backtest.run import (
    AUCTION_STRATEGIES,
    LINEUPS,
    MAX_WORKERS,
    OPTIONAL_STRATEGIES,
    PREDICTING,
    SEASON_WORLDS,
    STRATEGIES,
    BacktestConfig,
    BacktestReport,
    Gain,
    GroupResult,
    SeasonData,
    run_backtest,
)
from ontheclock.backtest.scoring import points_by_player
from ontheclock.backtest.season import SCHEDULES
from ontheclock.prediction.corpus import read_drafts, shard_files
from ontheclock.prediction.dataset import AdpBook, DatasetConfig
from ontheclock.prediction.models import load_model
from ontheclock.prediction.pipeline import (
    Split,
    trained_adp_decay,
    trained_max_rounds,
    trained_team_range,
)
from ontheclock.rewind import cli as rewind_cli
from ontheclock.trades import cli as trades_cli
from ontheclock.waivers import cli as waivers_cli

MAX_PAYLOAD_BYTES = 64 * 1024 * 1024
LEAK_GAP = 0.15
"""How much better the projections may rank a position's season than the ADP before it
counts as a sign of in-season knowledge (two positions must show it)."""
_WEEK = re.compile(r"^\d{4}-W\d{2}$")


def _weeks(text: str) -> tuple[str, str]:
    first, _, last = text.partition(":")
    last = last or first
    if not (_WEEK.match(first) and _WEEK.match(last)) or first > last:
        raise argparse.ArgumentTypeError("use FIRST:LAST ISO weeks, e.g. 2025-W34:2025-W36")
    return first, last


def _positive(text: str) -> int:
    value = int(text)
    if value < 1:
        raise argparse.ArgumentTypeError("must be >= 1")
    return value


def _margin(text: str) -> float:
    value = float(text)
    if not value >= 0:
        raise argparse.ArgumentTypeError("must be >= 0 (or inf)")
    return value


def _payload(path: Path) -> list[SleeperStatRow]:
    if path.stat().st_size > MAX_PAYLOAD_BYTES:
        raise SystemExit(f"{path} is larger than {MAX_PAYLOAD_BYTES // 2**20} MB")
    return STAT_ROWS.validate_json(path.read_bytes())


def _weekly(folder: Path | None, season: str, last: int) -> list[list[SleeperStatRow]]:
    """Weeks 1..``last`` from ``folder`` (all of them, or a clear error)."""
    if folder is None:
        return []
    weeks = []
    for week in range(1, last + 1):
        path = folder / f"{season}-w{week:02d}.json"
        if not path.is_file():
            raise SystemExit(f"missing {path} (weeks 1 to {last} are needed)")
        rows = _payload(path)
        if any(row.week not in (None, week) for row in rows):
            raise SystemExit(f"{path} holds another week's stats")
        weeks.append(rows)
    return weeks


def add_parser(platforms: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    backtest = platforms.add_parser("backtest", help="replay past drafts with the advice")
    commands = backtest.add_subparsers(dest="command", required=True)

    run = commands.add_parser("run", help="does the advice draft better teams?")
    run.add_argument("--corpus", type=Path, required=True, help="crawled drafts")
    run.add_argument("--season", required=True, help="the season to replay, e.g. 2025")
    run.add_argument("--projections", type=Path, required=True, help="preseason projections")
    run.add_argument("--stats", type=Path, required=True, help="the season's actual stats")
    run.add_argument(
        "--weekly-stats",
        type=Path,
        help="a folder of weekly stats payloads named <season>-w01.json ... (score week by "
        "week, the fair way; without it teams are scored on season totals)",
    )
    run.add_argument(
        "--lineups",
        choices=LINEUPS,
        default="best",
        help="with weekly stats: start each week's best lineup (best ball, hindsight), "
        "the lineup the projections favour among those who played (projected, no "
        "hindsight), that plus free agents for slots nobody can fill (wire), or a second "
        "score whose lineups follow the season's results (replay; report it beside wire)",
    )
    run.add_argument(
        "--last-week", type=_positive, default=17, help="the last week scored (default 17)"
    )
    run.add_argument(
        "--weeks",
        type=_weeks,
        help="only drafts that started in these ISO weeks, e.g. 2025-W34:2025-W36 "
        "(choose weeks after the projections were made and before the season)",
    )
    run.add_argument("--models", type=Path, help="trained pick models (for the odds)")
    run.add_argument(
        "--strategies",
        help=f"comma-separated, from {', '.join(STRATEGIES + OPTIONAL_STRATEGIES)}"
        f" (default: all but {', '.join(OPTIONAL_STRATEGIES)}; with"
        f" --auction, {', '.join(AUCTION_STRATEGIES)})",
    )
    run.add_argument(
        "--auction",
        choices=PAY_RULES,
        help="replay auctions instead of snake drafts; for a player the advice outbids "
        "another team for, it pays $1 over that team's limit (next) or its own most (max)",
    )
    run.add_argument(
        "--auction-margin",
        type=_margin,
        help="with --auction: how far over the real price the team that really bought a "
        "player is taken to have been willing to go, as a flat share (0.25 = a quarter "
        "more; inf = no limit, so the advice never outbids anyone); default: the headroom "
        "measured for each price band in real rooms",
    )
    run.add_argument(
        "--room",
        choices=ROOMS,
        default="gone",
        help="snake drafts: what the other teams do when the seat drafts differently. "
        "gone: they take their real players and the real manager's leave the board too; "
        "line: one player a pick, each team taking the next one of its position in the "
        "real room's order (use it to test waiting for a player)",
    )
    run.add_argument("--seats", type=_positive, default=2, help="seats replayed per draft")
    run.add_argument("--max-drafts", type=_positive, help="replay at most this many drafts")
    run.add_argument("--include-mocks", action="store_true", help="mock drafts too")
    run.add_argument("--runs", type=_positive, default=300, help="simulations per prediction")
    run.add_argument("--workers", type=_positive, default=1, help="processes to use")
    run.add_argument(
        "--time-budget-min", type=float, help="start no new draft after this many minutes"
    )
    run.add_argument("--seed", type=int, default=2025)
    run.add_argument(
        "--schedules",
        type=int,
        default=SCHEDULES,
        help="random schedules each league's season is played over for the weekly win, "
        "playoff and title rates (needs weekly stats; 0 leaves them out)",
    )
    run.add_argument(
        "--season-worlds",
        type=int,
        default=SEASON_WORLDS,
        help="other ways the season could have gone (seasons swapped among players "
        "projected alike), for the range of a gain in any season; 0 leaves it out "
        "(needs weekly stats and lineups other than best)",
    )
    run.add_argument(
        "--part",
        choices=("tune", "test"),
        help="only the tune (30%%) or test part of the drafts: tune settings on one, "
        "report on the other (the sealed drafts are in neither)",
    )
    run.add_argument(
        "--open-seal",
        action="store_true",
        help="replay ONLY the sealed final-test drafts (about a quarter of all drafts, which "
        "every other run leaves out); for a major go/no-go decision, once",
    )
    run.add_argument("--out", type=Path, help="write the whole report here as JSON")

    whole_cli.add_parser(commands)
    waivers_cli.add_parser(commands)
    trades_cli.add_parser(commands)
    trades_cli.add_ideas_parser(commands)
    in_season_cli.add_parser(commands)
    in_season_cli.add_lines_parser(commands)
    in_season_cli.add_quotes_parser(commands)
    add_dynasty_parser(commands)
    rewind_cli.add_pack_parser(commands)

    pooled = commands.add_parser(
        "pool", help="pool the reports of several seasons: titles, playoffs, places"
    )
    pooled.add_argument("--reports", type=Path, nargs="+", required=True, help="run --out files")
    pooled.add_argument("--strategy", default="advice-planned")
    pooled.add_argument("--versus", default="advice")

    check = commands.add_parser("adp-check", help="was a projections payload preseason?")
    check.add_argument("--corpus", type=Path, required=True)
    check.add_argument("--season", required=True)
    check.add_argument("--projections", type=Path, required=True)
    check.add_argument("--bucket", default="ppr", help="drafts of this format (ppr, half...)")
    check.add_argument("--adp-key", default="adp_ppr", help="the payload's ADP field")
    check.add_argument("--top", type=_positive, default=150)
    check.add_argument(
        "--stats",
        type=Path,
        help="the season's actual stats: also test whether the projected points know "
        "how the season went",
    )


def _share_gain(gain: Gain) -> str:
    """A gain in shares as percentage points, with its interval when there is one (over
    these drafts: head-to-head numbers have no any-season range)."""
    text = f"{gain.value * 100:+.1f} pts"
    if gain.low is not None and gain.high is not None:
        text += f" [these drafts {gain.low * 100:+.1f}, {gain.high * 100:+.1f}]"
    return text


def _group_lines(title: str, group: GroupResult) -> list[str]:
    lines = [f"{title} ({group.seats} seats)"]
    for name, one in group.strategies.items():
        lines.append(
            f"  {name:<15} {one.mean_points:8.1f} pts   place {one.mean_rank:5.2f}"
            f"   first {one.first_share:6.1%}   top 3 {one.top3_share:6.1%}"
            f"   K+DEF {one.mean_kickers_defenses:4.2f}"
        )
        if one.win_rate is not None and one.playoff_share is not None:
            lines.append(
                f"  {'':<15} weekly wins {one.win_rate:6.1%}   playoffs {one.playoff_share:6.1%}"
                f"   title {one.title_share or 0.0:6.1%}"
            )
    for c in group.comparisons:
        interval = "" if c.low is None else f" [these drafts {c.low:+.1f}, {c.high:+.1f}]"
        if c.season_low is not None:
            interval += f" [any season {c.season_low:+.1f}, {c.season_high:+.1f}]"
        lines.append(
            f"  {c.first} vs {c.second}: {c.mean_points_gain:+.1f} pts{interval},"
            f" better in {c.first_better_share:.1%} of seats,"
            f" {c.mean_rank_gain:+.2f} places"
        )
        season = [
            f"{label} {_share_gain(gain)}"
            for label, gain in (
                ("weekly wins", c.win_rate_gain),
                ("playoffs", c.playoff_gain),
                ("title", c.title_gain),
            )
            if gain is not None
        ]
        if season:
            lines.append("    head to head: " + ", ".join(season))
    return lines


def _auction_line(pay: str, margin: float | None) -> str:
    """How an auction replay treated the advice's bids, in words."""
    if margin is not None and math.isinf(margin):
        outbid = "it never outbids a team that really bought a player"
    else:
        if margin is None:
            over = " plus the headroom measured for its price band (at least $1)"
        elif margin:
            over = f" plus {margin:.0%} (at least $1)"
        else:
            over = ""
        paid = "its own most" if pay == "max" else "$1 over that"
        outbid = (
            f"it outbids a team that really bought a player only by bidding over its"
            f" price{over}, and then pays {paid}"
        )
    return (
        "Auctions: the advice bids for the seat and the other teams buy as they really did;"
        " it buys the seat's real players at their real price if it bids that much;"
        f" {outbid}; spots open after the last sale cost $1."
    )


def format_report(report: BacktestReport) -> str:
    weeks = "all weeks" if report.weeks is None else f"weeks {report.weeks[0]} to {report.weeks[1]}"
    lines = [
        f"Backtest {report.season}, {weeks}: {report.drafts_used} drafts replayed"
        f" of {report.drafts_seen} ({report.seconds:.0f} s)"
        + (", STOPPED EARLY (time budget)" if report.stopped_early else "")
        + (", SEALED FINAL-TEST DRAFTS OPENED" if report.seal_opened else ""),
        f"Points: actual points, {report.scoring}."
        " Place: against the league's real other teams, 1 is first.",
    ]
    if report.overall is not None and any(
        one.playoff_share is not None for one in report.overall.strategies.values()
    ):
        lines.append(
            "Head to head: weekly wins against every other team (all-play); playoffs and"
            " title over random schedules (6 playoff teams in leagues of 10+, else 4;"
            " the last 3 weeks are the playoffs)."
        )
    if report.room == "line":
        lines.append("Room rule: line (one player a pick, by position in the real room's order).")
    if report.auction is not None:
        lines.append(_auction_line(report.auction, report.auction_margin))
    if report.league_tables:
        lines.append(
            f"League scoring: {report.league_tables} of {report.drafts_used} drafts by"
            " their league's own points per stat, the rest standard (4 per passing TD)."
        )
    if report.model_held_out is not None:
        lines.append(
            f"Pick model: replayed only drafts its training held out ({report.model_held_out})."
        )
    if report.planner_picks is not None:
        counts = report.planner_picks
        lines.append(
            f"Planner: {counts['planned']} picks planned, {counts['not_planned']} not planned"
            f" (today's advice stood), {counts['failed']} failed (today's advice stood)."
        )
    if report.advice_fell_back:
        lines.append(f"Advice had no option for {report.advice_fell_back} picks (ADP made them).")
    if report.overall is None:
        lines.append("No draft could be replayed. Left out: " + json.dumps(report.left_out))
        return "\n".join(lines)
    lines += _group_lines("All", report.overall)
    for key, group in report.by_bucket.items():
        lines += _group_lines(f"Format {key}", group)
    for key, group in report.by_seat_third.items():
        lines += _group_lines(f"Draft slot {key}", group)
    lines.append("Left out: " + ", ".join(f"{k} {v}" for k, v in report.left_out.items()))
    return "\n".join(lines)


def _run(args: argparse.Namespace) -> int:
    default = AUCTION_STRATEGIES if args.auction else STRATEGIES
    names = args.strategies if args.strategies is not None else ",".join(default)
    strategies = tuple(part.strip() for part in names.split(",") if part.strip())
    if args.workers > MAX_WORKERS:
        raise SystemExit(f"--workers must be at most {MAX_WORKERS}")
    if not shard_files(args.corpus):
        raise SystemExit(f"no corpus at {args.corpus}")
    try:
        config = BacktestConfig(
            weeks=args.weeks,
            strategies=strategies,
            seats_per_draft=args.seats,
            max_drafts=args.max_drafts,
            include_mocks=args.include_mocks,
            runs=args.runs,
            seed=args.seed,
            schedules=args.schedules,
            season_worlds=args.season_worlds,
            time_budget_s=None if args.time_budget_min is None else args.time_budget_min * 60,
            part=args.part,
            open_seal=args.open_seal,
            room=args.room,
            lineups=args.lineups,
            auction=args.auction,
            auction_margin=args.auction_margin,
        )
    except ValueError as exc:
        raise SystemExit(str(exc)) from exc
    # Two passes over the files instead of a list: a crawled corpus takes about 250 kB
    # of memory per draft once read, and only one season's drafts are replayed.
    decay = 1.0 if args.models is None else trained_adp_decay(args.models)
    book = AdpBook.build(read_drafts(args.corpus), DatasetConfig(adp_week_decay=decay))
    model = max_rounds = team_range = split = None
    if args.models is not None:
        model = load_model(args.models / "archetypes.json")
        max_rounds = trained_max_rounds(args.models)
        team_range = trained_team_range(args.models)
        try:
            info = json.loads((args.models / "report.json").read_text())["info"]
            split = Split.from_info(info)
        except (OSError, ValueError, KeyError, TypeError) as exc:
            raise SystemExit(
                f"{args.models / 'report.json'} does not say which drafts the model was "
                "trained on, so its odds can't be tested fairly"
            ) from exc
    elif set(PREDICTING) & set(strategies):
        print("No --models: the advice runs without pick odds only.", file=sys.stderr)
    data = SeasonData(
        season=args.season,
        projections=_payload(args.projections),
        stats=_payload(args.stats),
        book=book,
        model=model,
        max_rounds=max_rounds,
        team_range=team_range,
        weekly=_weekly(args.weekly_stats, args.season, args.last_week),
        split=split,
    )

    def progress(done: int, total: int) -> None:
        if done % 25 == 0 or done == total:
            print(f"  {done}/{total} drafts", file=sys.stderr, flush=True)

    try:
        report = run_backtest(
            read_drafts(args.corpus), data, config, workers=args.workers, progress=progress
        )
    except ValueError as exc:
        raise SystemExit(str(exc)) from exc
    if args.out is not None:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(report.model_dump_json(indent=1))
    print(format_report(report))
    return 0


def _run_pool(args: argparse.Namespace) -> int:
    try:
        reports = [BacktestReport.model_validate_json(path.read_bytes()) for path in args.reports]
        print(format_pooled(pool(reports, args.strategy, args.versus)))
    except (OSError, ValueError) as exc:
        raise SystemExit(str(exc)) from exc
    return 0


def _leak_lines(projections: list[SleeperStatRow], stats: Path, adp_key: str) -> list[str]:
    actual = points_by_player(_payload(stats), ppr=1.0)
    lines = ["Within each position, how well each ranks the season's actual PPR points:"]
    worse = 0
    for one in leak_check(projections, actual, adp_key=adp_key):
        gap = one.projections - one.adp
        worse += gap > LEAK_GAP
        lines.append(
            f"  {one.position.value:<3} {one.players:3d} players"
            f"  projections {one.projections:+.2f}  ADP {one.adp:+.2f}  ({gap:+.2f})"
        )
    lines.append(
        "  LIKELY LEAK: the projected points know the season better than the ADP beside them"
        if worse >= 2
        else "  No sign the projected points know how the season went."
    )
    return lines


def _adp_check(args: argparse.Namespace) -> int:
    projections = _payload(args.projections)
    if args.stats is not None:
        print("\n".join(_leak_lines(projections, args.stats, args.adp_key)))
    adp = payload_adp(projections, args.adp_key)
    if not adp:
        raise SystemExit(f"the payload has no {args.adp_key}")
    weeks = adp_agreement(
        read_drafts(args.corpus), adp, season=args.season, bucket=args.bucket, top=args.top
    )
    if not weeks:
        print("No week had enough drafts to compare.")
        return 0
    best = max(weeks, key=lambda w: w.spearman)
    print(f"{args.adp_key} of the payload vs the corpus's {args.bucket} ADP, week by week:")
    for one in weeks:
        mark = "  <- closest" if one is best else ""
        print(
            f"  {one.week}  {one.drafts:5d} drafts  agreement {one.spearman:.3f}"
            f"  mean gap {one.mean_gap:5.1f} picks{mark}"
        )
    return 0


def run(args: argparse.Namespace) -> int:
    if args.command == "run":
        return _run(args)
    if args.command == "season":
        return whole_cli.run(args)
    if args.command == "waivers":
        return waivers_cli.run(args)
    if args.command == "lineups":
        return waivers_cli.run_lineups(args)
    if args.command == "trades":
        return trades_cli.run(args)
    if args.command == "trade-ideas":
        return trades_cli.run_ideas(args)
    if args.command == "in-season":
        return in_season_cli.run_command(args)
    if args.command == "in-season-lines":
        return in_season_cli.run_lines(args)
    if args.command == "props-quotes":
        return in_season_cli.run_quotes(args)
    if args.command == "chance-fit":
        return waivers_cli.run_chance_fit(args)
    if args.command == "reserve-fit":
        return waivers_cli.run_reserve_fit(args)
    if args.command == "projections":
        return waivers_cli.run_projections(args)
    if args.command == "dynasty":
        return run_dynasty_command(args)
    last = {"rewind-pack": rewind_cli.run_pack, "pool": _run_pool}
    return last.get(args.command, _adp_check)(args)
