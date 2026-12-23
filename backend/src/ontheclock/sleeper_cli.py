"""The ``ontheclock sleeper`` commands: follow, record and crawl Sleeper drafts, predict
a live one, and read or keep Sleeper's projections (see ``cli.py`` for the list)."""

from __future__ import annotations

import argparse
import asyncio
import json
import logging
import sys
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from pathlib import Path

import httpx
import numpy as np
from numpy.typing import NDArray
from pydantic import ValidationError

from ontheclock import __version__
from ontheclock.adapters.errors import AdapterError, NotFoundError
from ontheclock.adapters.ratelimit import RateLimiter
from ontheclock.adapters.sleeper import SleeperClient, SleeperDraftSource
from ontheclock.adapters.sleeper.crawler import (
    CrawlFilter,
    CrawlLimits,
    CrawlStats,
    SleeperCrawler,
)
from ontheclock.adapters.sleeper.history import MAX_SEASONS, LeagueHistory, load_league_history
from ontheclock.adapters.sleeper.profiles import OtherDrafts, load_other_drafts
from ontheclock.adapters.sleeper.projections import (
    STAT_ROWS,
    ProjectionBoard,
    SleeperStatRow,
    season_baselines,
    standard_check,
)
from ontheclock.adapters.sleeper.snapshots import (
    DEFAULT_MIN_GAP,
    DEFAULT_WINDOW,
    SnapshotError,
    SnapshotStore,
    parse_window,
    take_snapshots,
)
from ontheclock.domain.enums import LeagueKind
from ontheclock.domain.events import (
    AuctionBlockChanged,
    ContextLoaded,
    DraftEvent,
    PickMade,
    PicksInvalidated,
    SourceDegraded,
    SourceRecovered,
    StatusChanged,
)
from ontheclock.domain.models import DraftContext, ScoringSettings
from ontheclock.engine import DraftEngine
from ontheclock.inseason import leak, seasons_cli
from ontheclock.inseason.capture import DEFAULT_WINDOW as DEFAULT_CAPTURE_WINDOW
from ontheclock.inseason.capture import capture_once
from ontheclock.inseason.capture import failed as capture_failed
from ontheclock.inseason.health import health as capture_health
from ontheclock.inseason.schedule import kickoffs_from
from ontheclock.inseason.store import CaptureError, CaptureStore
from ontheclock.inseason.weekly import save_weeks
from ontheclock.prediction import forget as forget_list
from ontheclock.prediction.corpus import (
    CorpusWriter,
    UserHasher,
    read_draft_hashes,
    read_drafts,
)
from ontheclock.prediction.dataset import MAX_ROUNDS, DatasetConfig
from ontheclock.prediction.forget import ForgottenList, forget_corpus
from ontheclock.prediction.live import (
    AvailabilityReport,
    PredictionUnavailableError,
    load_book,
    load_predictor,
)
from ontheclock.prediction.models import PickModel
from ontheclock.prediction.pipeline import trained_max_rounds
from ontheclock.prediction.priors import HistoryReport, PastDraft, starting_points
from ontheclock.prediction.simulate import MAX_RUNS
from ontheclock.prediction.statuses import TOP_PLAYERS, season_statuses, write_table
from ontheclock.privacy import ExclusionList
from ontheclock.waivers.kickoff_times import sleeper_kickoffs
from ontheclock.waivers.matchup import GameLines

log = logging.getLogger(__name__)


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
        case AuctionBlockChanged(block=None):
            return "[block] nobody up for bids"
        case AuctionBlockChanged(block=b) if b is not None:
            bidder = f" by slot {b.bidder_slot}" if b.bidder_slot is not None else ""
            return f"[block] {b.platform_id} up for bids: ${b.bid}{bidder}"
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
PROFILE_CALLS_PER_MINUTE = 600
"""Pace of the calls that read managers' other drafts (Sleeper allows under 1,000)."""


def _month_day(text: str) -> tuple[int, int]:
    """``MM-DD`` as ``(month, day)`` (29 February is allowed)."""
    try:
        parsed = datetime.strptime(f"2000-{text} +0000", "%Y-%m-%d %z")
    except ValueError:
        raise argparse.ArgumentTypeError(f"not a day as MM-DD: {text!r}") from None
    return parsed.month, parsed.day


def _window(
    first: tuple[int, int] | None, last: tuple[int, int] | None
) -> tuple[tuple[int, int], tuple[int, int]] | None:
    if first is None and last is None:
        return None
    first, last = first or (1, 1), last or (12, 31)
    if first > last:
        raise SystemExit("--to-day is before --from-day")
    return first, last


async def _crawl(args: argparse.Namespace) -> CrawlStats:
    if args.max_rounds is None:
        # Startups run deep (25 rounds and more); redraft training stops at MAX_ROUNDS.
        args.max_rounds = 0 if args.only_dynasty else MAX_ROUNDS
    if args.max_rounds < 0:
        raise SystemExit("--max-rounds must be 0 (no limit) or more")
    limiter = RateLimiter(args.per_minute)
    http = httpx.AsyncClient(
        timeout=10.0,
        headers={"User-Agent": f"OnTheClock/{__version__}"},
        event_hooks={"request": [limiter.on_request]},
    )
    # Before any call: crawling without the list could keep drafts of people who asked
    # to be removed.
    try:
        forgotten = ForgottenList.load(_forgotten_file(args), UserHasher.from_file(args.salt_file))
    except (OSError, ValueError) as exc:
        raise SystemExit(f"cannot read the forgotten list: {exc}") from None
    if forgotten:
        print(f"leaving out {len(forgotten)} forgotten accounts or leagues", file=sys.stderr)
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
        # Guillotine drafts are kept and labelled; training leaves them out.
        kinds = {LeagueKind.REDRAFT, LeagueKind.KEEPER, LeagueKind.GUILLOTINE, LeagueKind.MOCK}
        if args.include_dynasty or args.only_dynasty:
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
                max_rounds=args.max_rounds or None,
                dynasty_only=args.only_dynasty,
                window=_window(args.from_day, args.to_day),
            ),
            limits=CrawlLimits(
                max_drafts=args.max_drafts,
                max_requests=args.max_requests,
                max_seconds=args.max_hours * 3600,
            ),
            fetch_league=not args.no_league,
            forgotten=forgotten.drops if forgotten else None,
        )
        with CorpusWriter.new_shard(args.out, prefix="sleeper") as writer:
            print(f"writing {writer.path}", file=sys.stderr)
            return await crawler.run(seed_ids, writer.write, skip_draft_hashes=done)


async def _load_engine(draft_id: str) -> DraftEngine:
    """The draft as it stands right now (one read of the context and the picks)."""
    async with SleeperClient() as client:
        source = SleeperDraftSource(client, draft_id)
        context = await source.load_context()
        picks = await source.fetch_picks(context)
    engine = DraftEngine(context)
    for pick in picks:
        engine.apply(PickMade(pick=pick))
    return engine


async def _load_history(league_id: str, seasons: int) -> LeagueHistory:
    async with SleeperClient(redact_logs=True) as client:
        return await load_league_history(client, league_id, max_seasons=seasons)


def _team_list(context: DraftContext) -> str:
    by_id = {m.platform_id: m for m in context.managers}
    rows = [
        f"  slot {slot}: {by_id[manager_id].name}"
        for slot, manager_id in sorted(context.slot_to_manager_id.items())
    ]
    return "\n".join(rows) or "  (the draft order has not been set)"


def _find_manager(context: DraftContext, slot: int | None, name: str | None) -> str:
    """The team to predict for, by board column or by (part of) its name."""
    if slot is not None:
        manager_id = context.slot_to_manager_id.get(slot)
        if manager_id is None:
            raise SystemExit(f"no team in slot {slot}; the teams are:\n{_team_list(context)}")
        return manager_id
    wanted = (name or "").strip().lower()
    names = {
        m.platform_id: (m.name.lower(), (m.display_name or "").lower()) for m in context.managers
    }
    exact = [mid for mid, labels in names.items() if wanted in labels]
    partial = [mid for mid, labels in names.items() if any(wanted in label for label in labels)]
    matches = exact or partial
    if not wanted or len(matches) != 1:
        problem = "no team" if not matches or not wanted else "more than one team"
        raise SystemExit(f"{problem} matches {name!r}; the teams are:\n{_team_list(context)}")
    return matches[0]


def _count(n: int, noun: str) -> str:
    return f"{n} {noun}" if n == 1 else f"{n} {noun}s"


def _percent(p: float | None) -> str:
    return "    -" if p is None else f"{round(p * 100):4d}%"


def _format_report(report: AvailabilityReport, context: DraftContext, top: int) -> str:
    names = {m.platform_id: m.name for m in context.managers}
    me = names.get(report.manager_id, report.manager_id)
    lines = [f"{context.league_name or context.draft_id}: availability for {me}"]
    if report.next_pick_no is None:
        lines.append("no picks left for this team")
    else:
        when = (
            "on the clock now"
            if report.on_the_clock
            else f"{_count(report.picks_before_next, 'pick')} away"
        )
        turn = f"next pick #{report.next_pick_no} ({when})"
        if report.following_pick_no is not None:
            between = _count(report.picks_before_following or 0, "pick")
            turn += f", then #{report.following_pick_no} ({between} by other teams before it)"
        lines.append(turn)
    lines.append(f"model {report.model_name}, ADP {report.adp_key}, {report.runs} simulated drafts")
    if report.history is not None:
        summary = report.history.summary()
        lines.append(summary)
        lines.extend(f"  {note}" for note in report.history.notes if note not in summary)
    if report.position_limits:
        limits = ", ".join(f"{pos.value} {n}" for pos, n in report.position_limits.items())
        lines.append(f"position limits: {limits} (a team that has that many takes no more)")
    if report.unknown_players_drafted:
        lines.append(
            f"{report.unknown_players_drafted} drafted players are not in the ADP table "
            "(they still count on rosters)"
        )
    next_label = f"at #{report.next_pick_no}" if report.next_pick_no is not None else "next"
    then_label = (
        f"at #{report.following_pick_no}" if report.following_pick_no is not None else "then"
    )
    lines.append("")
    lines.append(f"{'ADP':>6}  {'player':<26} {'pos':<4} {next_label:>7} {then_label:>7}")
    for player in report.players[:top]:
        lines.append(
            f"{player.adp:6.1f}  {player.name[:26]:<26} {player.position or '?':<4} "
            f"{_percent(player.p_next):>7} {_percent(player.p_following):>7}"
        )
    if report.current_pick_likely:
        likely = ", ".join(
            f"{p.name} {round(p.probability * 100)}%" for p in report.current_pick_likely[:5]
        )
        lines.append("")
        lines.append(f"likeliest pick right now: {likely}")
    autopick = [
        f"{names.get(o.manager_id, o.manager_id)} {round(o.autopick_probability * 100)}%"
        for o in report.opponents
        if o.autopick_probability is not None and o.autopick_probability >= 0.5
    ]
    if autopick:
        lines.append(f"probably on autopick: {', '.join(autopick)}")
    if report.history is not None:
        started = [
            f"{names.get(m.manager_id, m.manager_id)} {round(m.weight * 100)}%"
            for m in report.history.managers
            if m.weight > 0 and m.manager_id != report.manager_id
        ]
        if started:
            lines.append(f"starting style drawn from past drafts by: {', '.join(started)}")
    return "\n".join(lines)


def _profile_limiter() -> RateLimiter | None:
    return RateLimiter(PROFILE_CALLS_PER_MINUTE)


async def _load_profiles(
    context: DraftContext,
    own_account: str | None,
    exclude: frozenset[str],
    history: LeagueHistory,
    dataset: DatasetConfig | None = None,
) -> OtherDrafts:
    async with SleeperClient(redact_logs=True, limiter=_profile_limiter()) as client:
        return await load_other_drafts(
            client,
            context,
            own_account=own_account,
            exclude=exclude,
            # What the league's own history already covers.
            skip_draft_ids={draft.draft_hash for draft in history.drafts},
            skip_league_ids={d.league_hash for d in history.drafts if d.league_hash},
            dataset=dataset,
        )


def _history_for(
    context: DraftContext,
    args: argparse.Namespace,
    model: PickModel,
    manager_id: str,
    dataset: DatasetConfig | None = None,
) -> tuple[dict[str, NDArray[np.float64]], HistoryReport | None]:
    """Starting styles from past drafts: the league's earlier seasons, and the managers'
    drafts in their other leagues. Whatever can't be read is left out and the report
    says so; past drafts never stop the command."""
    if args.no_history or context.league_id is None:
        return {}, None

    def unused(note: str) -> HistoryReport:
        return HistoryReport(
            managers_total=len(context.managers), managers_matched=0, drafts_used=0, notes=(note,)
        )

    try:
        exclusions = ExclusionList.load(args.exclusions, salt_file=args.profile_salt_file)
        excluded = exclusions.excluded(m.user_id for m in context.managers)
    except (OSError, ValueError) as exc:
        # Without the list we can't tell who asked to be left out, so nobody is profiled.
        log.warning("the exclusion list could not be read (%s)", type(exc).__name__)
        return {}, unused("the exclusion list could not be read, so no past drafts are used")

    notes: list[str] = []
    try:
        history = asyncio.run(_load_history(context.league_id, args.history_seasons))
    except AdapterError as exc:
        history = LeagueHistory(())
        notes.append(f"league history could not be read ({type(exc).__name__})")
    notes.extend(history.notes)
    past = [PastDraft(draft) for draft in history.drafts]
    if not args.no_profiles:
        own_account = next(
            (m.user_id for m in context.managers if m.platform_id == manager_id), None
        )
        try:
            other = asyncio.run(_load_profiles(context, own_account, excluded, history, dataset))
        except AdapterError as exc:  # pragma: no cover - the reader reports, never raises
            other = OtherDrafts(notes=(f"other leagues could not be read ({type(exc).__name__})",))
        notes.extend(other.notes)
        past.extend(other.drafts)
    try:
        priors, report = starting_points(
            model, context, past, load_book(args.models), dataset=dataset, exclude=excluded
        )
    except (ValueError, KeyError, IndexError, ArithmeticError) as exc:
        # starting_points already skips a past draft it can't replay; this is the last
        # line of defence, so that history can never be why a prediction fails.
        log.warning("past drafts could not be used (%s)", type(exc).__name__)
        return {}, unused(f"they could not be used ({type(exc).__name__})")
    return priors, report.model_copy(update={"notes": (*notes, *report.notes)})


def _predict(args: argparse.Namespace) -> None:
    try:
        engine = asyncio.run(_load_engine(args.draft_id))
    except AdapterError as exc:
        raise SystemExit(f"cannot load draft {args.draft_id}: {exc}") from None
    context = engine.context
    try:
        predictor = load_predictor(args.models, context, model=args.model, runs=args.runs)
        manager_id = _find_manager(context, args.slot, args.manager)
        # Past drafts are judged by the rules the models were fitted with.
        trained_on = DatasetConfig(max_rounds=trained_max_rounds(args.models))
        priors, history = _history_for(context, args, predictor.model, manager_id, trained_on)
        report = predictor.predict(
            engine,
            manager_id,
            rng=np.random.default_rng(args.seed),
            priors=priors,
            history=history,
        )
    except PredictionUnavailableError as exc:
        raise SystemExit(f"cannot predict this draft: {exc}") from None
    if args.json:
        print(report.model_dump_json(indent=2))
    else:
        print(_format_report(report, context, args.top))


def _add_predict_parser(commands: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    predict = commands.add_parser(
        "predict", help="chance each player is still there at a team's next two picks"
    )
    predict.add_argument("draft_id")
    predict.add_argument(
        "--models", type=Path, required=True, help="folder written by `predict train --out`"
    )
    who = predict.add_mutually_exclusive_group(required=True)
    who.add_argument("--slot", type=int, help="the team's column on the draft board (1 = first)")
    who.add_argument("--manager", help="the team's or manager's name (or a unique part of it)")
    predict.add_argument(
        "--model", default="archetypes", choices=("archetypes", "choice", "baseline")
    )
    predict.add_argument("--runs", type=int, default=5000, help="simulated drafts (1 to 100000)")
    predict.add_argument("--top", type=int, default=30, help="players to list, best ADP first")
    predict.add_argument("--seed", type=int, default=None, help="fix the random numbers")
    predict.add_argument("--json", action="store_true", help="print the full report as JSON")
    predict.add_argument(
        "--no-history",
        action="store_true",
        help="start every manager from the population, ignoring the league's past drafts",
    )
    predict.add_argument(
        "--history-seasons",
        type=int,
        default=3,
        help=f"how many earlier seasons of the league to read (1 to {MAX_SEASONS})",
    )
    predict.add_argument(
        "--no-profiles",
        action="store_true",
        help="don't look at the managers' drafts in their other leagues",
    )
    _add_exclusion_files(predict)


def _add_exclusion_files(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--exclusions",
        type=Path,
        default=None,
        help="list of accounts that asked not to be profiled "
        "(default: ~/.ontheclock/profile_exclusions)",
    )
    parser.add_argument(
        "--profile-salt-file",
        type=Path,
        default=None,
        help="secret the exclusion list is hashed with (default: ~/.ontheclock/profile_salt)",
    )


async def _account_id(user: str) -> str:
    async with SleeperClient(redact_logs=True) as client:
        return (await client.get_user(user)).user_id


_SCORING_LABELS = {"std": 0.0, "half": 0.5, "ppr": 1.0}
MAX_PROJECTION_FILE_BYTES = 50_000_000


async def _projection_inputs(
    args: argparse.Namespace,
) -> tuple[list[SleeperStatRow], ScoringSettings]:
    """The rows (from a saved file or from Sleeper) and the scoring to apply."""
    async with SleeperClient() as client:
        if args.from_file is not None:
            if args.from_file.stat().st_size > MAX_PROJECTION_FILE_BYTES:
                raise SystemExit(f"{args.from_file} is too large to be a projections file")
            raw = json.loads(args.from_file.read_text(encoding="utf-8"))
        else:
            raw = await client.get_raw_season_projections(args.season)
            if args.save is not None:
                args.save.parent.mkdir(parents=True, exist_ok=True)
                args.save.write_text(json.dumps(raw) + "\n", encoding="utf-8")
                print(f"wrote {args.save}", file=sys.stderr)
        rows = STAT_ROWS.validate_python(raw)
        if args.league is None:
            return rows, ScoringSettings(points_per_reception=_SCORING_LABELS[args.scoring])
        league = await client.get_league(args.league)
        if not league.scoring_settings:
            raise SystemExit("that league has no scoring table")
        return rows, ScoringSettings(raw=dict(league.scoring_settings))


MAX_STATS_SEASONS = 20
EARLIEST_STATS_SEASON = 2009
"""Sleeper's season stats thin out before this (2010 holds only a few hundred
players who played six games)."""


async def _fetch_stats(seasons: list[str], out: Path) -> list[Path]:
    """Save Sleeper's real season totals, one file per season, refusing to replace
    a file that is already there (a saved season is evidence a backtest relies on)."""
    targets = [out / f"stats-{season}.json" for season in seasons]
    async with SleeperClient() as client:
        for season, target in zip(seasons, targets, strict=True):
            try:
                raw = await client.get_raw_season_stats(season)
            except AdapterError as exc:
                raise SystemExit(f"could not read {season} from Sleeper: {exc}") from None
            if not isinstance(raw, list):
                raise SystemExit(f"Sleeper sent no list of players for {season}")
            partial = target.with_name(target.name + ".part")
            partial.write_text(json.dumps(raw) + "\n", encoding="utf-8")
            partial.replace(target)
            print(f"wrote {target} ({len(raw)} players)", file=sys.stderr)
    return targets


def _stats(args: argparse.Namespace) -> None:
    seasons = sorted(set(args.season))
    if not 1 <= len(seasons) <= MAX_STATS_SEASONS:
        raise SystemExit(f"give 1 to {MAX_STATS_SEASONS} seasons")
    this_year = datetime.now(UTC).year
    for season in seasons:
        if not (season.isdecimal() and EARLIEST_STATS_SEASON <= int(season) <= this_year):
            raise SystemExit(
                f"--season {season!r}: give a year from {EARLIEST_STATS_SEASON} to {this_year}"
            )
    targets = [args.out / f"stats-{season}.json" for season in seasons]
    if taken := [path for path in targets if path.exists()]:
        raise SystemExit(f"{taken[0]} already exists; remove it or pick another --out")
    args.out.mkdir(parents=True, exist_ok=True)
    asyncio.run(_fetch_stats(seasons, args.out))


async def _save_weekly(args: argparse.Namespace, seasons: list[str]) -> bool:
    async with SleeperClient() as client:
        return await save_weeks(
            client,
            args.kind,
            seasons,
            sorted(set(args.week)),
            args.out,
            again=args.again,
            clock=_snapshot_now,
            say=lambda line: print(line, file=sys.stderr, flush=True),
        )


def _weekly(args: argparse.Namespace) -> int:
    seasons = sorted(set(args.season))
    this_year = _snapshot_now().year
    if len(seasons) > MAX_STATS_SEASONS:
        raise SystemExit(f"give 1 to {MAX_STATS_SEASONS} seasons")
    for season in seasons:
        if not (season.isdecimal() and EARLIEST_STATS_SEASON <= int(season) <= this_year):
            raise SystemExit(
                f"--season {season!r}: give a year from {EARLIEST_STATS_SEASON} to {this_year}"
            )
    if not all(1 <= week <= 18 for week in args.week):
        raise SystemExit("--week must be 1 to 18")
    try:
        return 0 if asyncio.run(_save_weekly(args, seasons)) else 1
    except (AdapterError, CaptureError, OSError) as exc:
        raise SystemExit(f"weekly: {exc}") from None


def _format_projections(
    board: ProjectionBoard, rows: list[SleeperStatRow], scoring: str, top: int
) -> str:
    check = standard_check(rows)
    as_of = board.as_of.date().isoformat() if board.as_of else "unknown date"
    lines = [
        f"season {board.season or '?'} projections from {board.source or 'an unnamed source'}"
        f" (updated {as_of}), scored for {scoring}",
        f"{len(board.baselines)} players projected of {board.rows} listed",
        f"standard scoring check: {check.exact} of {check.rows} rows add up to Sleeper's own"
        f" points (largest gap {check.worst:.1f})",
    ]
    if board.rules_not_applied:
        rules = ", ".join(f"{key} {value:g}" for key, value in board.rules_not_applied.items())
        lines.append(f"league rules no projection has a stat for (not counted): {rules}")
    if board.standard_stats_unpaid:
        lines.append(
            "standard stats this league's table does not list (counted as paying nothing): "
            + ", ".join(board.standard_stats_unpaid)
        )
    for reason, count in board.left_out.items():
        lines.append(f"left out, {reason}: {count}")
    lines.append("")
    rank: dict[object, int] = {}
    for number, one in enumerate(board.baselines[:top], start=1):
        rank[one.position] = rank.get(one.position, 0) + 1
        position = one.position.value if one.position else "?"
        lines.append(
            f"{number:>4}  {position + str(rank[one.position]):<6} {one.points:>7.1f}  {one.name}"
        )
    return "\n".join(lines)


def _projections(args: argparse.Namespace) -> None:
    if not 1 <= args.top <= 2000:
        raise SystemExit("--top must be between 1 and 2000")
    try:
        rows, scoring = asyncio.run(_projection_inputs(args))
        board = season_baselines(rows, scoring)
    except NotFoundError:
        raise SystemExit("Sleeper has no such league, or no projections for that season") from None
    except AdapterError as exc:
        raise SystemExit(f"could not read from Sleeper: {exc}") from None
    except OSError as exc:
        raise SystemExit(f"could not read or write the file: {exc}") from None
    except (ValidationError, ValueError) as exc:
        problem = type(exc).__name__ if isinstance(exc, ValidationError) else str(exc)
        raise SystemExit(f"that is not a season projections payload ({problem})") from None
    if board.season is not None and board.season != args.season:
        print(
            f"note: asked for {args.season}, but these projections are for {board.season}",
            file=sys.stderr,
        )
    if args.json:
        print(board.model_dump_json(indent=2))
    else:
        label = f"league {args.league}" if args.league else f"{args.scoring} scoring"
        print(_format_projections(board, rows, label, args.top))


def _snapshot_now() -> datetime:
    """The clock the snapshot command reads (tests replace it)."""
    return datetime.now(UTC)


async def _take_snapshots(args: argparse.Namespace) -> int:
    store = SnapshotStore(args.out)
    now = _snapshot_now()
    seasons = args.season or [str(now.year)]
    window = None if args.any_date else parse_window(args.window)
    async with SleeperClient() as client:
        results = await take_snapshots(
            client,
            store,
            seasons,
            now,
            window=window,
            min_gap=timedelta(hours=args.min_hours),
        )
    for result in results:
        print(result.line())
    if store.cut_off_line is not None:
        print(f"note: ignored a cut-off last manifest line: {store.cut_off_line[:80]!r}")
    return 1 if any(result.status == "failed" for result in results) else 0


def _list_snapshots(args: argparse.Namespace) -> int:
    entries = SnapshotStore(args.out).entries()
    if not entries:
        print(f"no snapshots in {args.out}")
        return 0
    for entry in entries:
        latest = entry.latest_update.date().isoformat() if entry.latest_update else "?"
        print(
            f"{entry.taken_at:%Y-%m-%d %H:%M} UTC  {entry.season}  {entry.status:<9}  "
            f"{entry.rows} rows, {entry.projected} projected, {entry.with_adp} with ADP, "
            f"newest update {latest}  {entry.file}"
        )
    return 0


def _snapshot(args: argparse.Namespace) -> int:
    if not 0 <= args.min_hours <= 24 * 30:
        raise SystemExit("--min-hours must be between 0 and 720")
    try:
        if args.list:
            return _list_snapshots(args)
        return asyncio.run(_take_snapshots(args))
    except (SnapshotError, ValueError, OSError) as exc:
        raise SystemExit(f"snapshot: {exc}") from None


async def _capture(args: argparse.Namespace) -> int:
    store = CaptureStore(args.out)
    async with SleeperClient() as client:
        outcomes = await capture_once(
            client,
            store,
            clock=_snapshot_now,
            window=None if args.any_date else DEFAULT_CAPTURE_WINDOW,
            kickoffs=kickoffs_from(GameLines(times=sleeper_kickoffs(client))),
        )
    for outcome in outcomes:
        print(outcome.line())
    if store.cut_off_line is not None:
        print(f"note: ignored a cut-off last manifest line: {store.cut_off_line[:80]!r}")
    return 1 if capture_failed(outcomes) else 0


def _list_captures(args: argparse.Namespace) -> int:
    store = CaptureStore(args.out)
    entries = store.entries()
    for entry in entries:
        latest = entry.latest_update.strftime("%Y-%m-%d %H:%M") if entry.latest_update else "?"
        print(
            f"{entry.taken_at:%Y-%m-%d %H:%M} UTC  {entry.kind:<18} {entry.key:<9} "
            f"{entry.status:<9}  {entry.rows} rows, newest update {latest}  {entry.file}"
        )
    found = capture_health(store, _snapshot_now())
    problems = store.verify()
    print(f"{len(entries)} captures; health: {found.status} ({found.note})")
    print("record: whole" if not problems else "record: " + "; ".join(problems[:5]))
    return 1 if problems else 0


def _captures(args: argparse.Namespace) -> int:
    try:
        if args.list:
            return _list_captures(args)
        return asyncio.run(_capture(args))
    except (SnapshotError, ValueError, OSError) as exc:
        raise SystemExit(f"captures: {exc}") from None


async def _fetch_week(season: str, week: int) -> tuple[object, object]:
    async with SleeperClient() as client:
        return (
            await client.get_raw_week_projections(season, week),
            await client.get_raw_week_stats(season, week),
        )


def _leak_check(args: argparse.Namespace) -> int:
    """Exit 0 once every week has a result, whatever it says."""
    if args.out is not None and args.out.exists():
        raise SystemExit(f"leak-check: {args.out} already exists")
    store = CaptureStore(args.captures)
    lines: list[str] = []
    try:
        for week in sorted(set(args.week)):
            projections, stats = asyncio.run(_fetch_week(args.season, week))
            report = leak.compare(store, args.season, week, projections, stats, _snapshot_now())
            lines += [*report.lines(), ""]
            print("\n".join(report.lines()), end="\n\n")
        if args.out is not None:
            args.out.parent.mkdir(parents=True, exist_ok=True)
            args.out.write_text("\n".join(lines), encoding="utf-8")
    except AdapterError as exc:
        raise SystemExit(f"leak-check: could not read from Sleeper: {exc}") from None
    except (leak.LeakCheckError, SnapshotError, ValueError, OSError) as exc:
        raise SystemExit(f"leak-check: {exc}") from None
    return 0


def _exclude(args: argparse.Namespace) -> None:
    """Put a Sleeper account on the exclusion list. Prints no id."""
    try:
        account = args.user if args.is_id else asyncio.run(_account_id(args.user))
    except NotFoundError:
        raise SystemExit("Sleeper has no such user") from None
    except AdapterError as exc:
        raise SystemExit(
            f"could not look the user up ({type(exc).__name__}); nothing was changed"
        ) from None
    try:
        exclusions = ExclusionList.load(args.exclusions, salt_file=args.profile_salt_file)
        changed = exclusions.remove(account) if args.remove else exclusions.add(account)
        if changed:
            exclusions.save(args.exclusions)
    except (OSError, ValueError) as exc:
        raise SystemExit(f"cannot update the exclusion list: {exc}") from None
    if args.remove:
        state = "taken off" if changed else "was not on"
    else:
        state = "added to" if changed else "already on"
    print(f"{state} the exclusion list ({_count(len(exclusions), 'account')})")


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
    crawl.add_argument(
        "--from-day",
        type=_month_day,
        default=None,
        help="MM-DD: only drafts started on or after this day of their season (UTC)",
    )
    crawl.add_argument(
        "--to-day", type=_month_day, default=None, help="MM-DD: and on or before this day"
    )
    crawl.add_argument("--min-teams", type=int, default=8)
    crawl.add_argument("--max-teams", type=int, default=16)
    crawl.add_argument(
        "--max-rounds",
        type=int,
        default=None,
        help=f"skip deeper boards before reading them (default {MAX_ROUNDS}, what training "
        "uses, or no limit with --only-dynasty; 0 keeps every depth)",
    )
    crawl.add_argument("--include-mocks", action="store_true")
    crawl.add_argument("--include-dynasty", action="store_true")
    crawl.add_argument(
        "--only-dynasty",
        action="store_true",
        help="keep only dynasty drafts (startups and rookie drafts); use its own --out",
    )
    crawl.add_argument("--no-league", action="store_true", help="skip the league call per draft")
    crawl.add_argument("--salt-file", type=Path, default=DEFAULT_SALT_FILE)
    crawl.add_argument(
        "--forgotten",
        type=Path,
        default=None,
        help="accounts and leagues never kept (default: ~/.ontheclock/corpus_forgotten)",
    )


def _statuses(args: argparse.Namespace) -> None:
    seasons = season_statuses(read_drafts(args.corpus))
    if not seasons:
        raise SystemExit(f"no drafts in {args.corpus}")
    for season, statuses in sorted(seasons.items()):
        rows = write_table(args.out / f"statuses-{season}.csv", statuses)
        print(
            f"{season}: {statuses.drafts} drafts, {rows} rows, {statuses.coverage():.1%} of the "
            f"top {TOP_PLAYERS} players with a dated status, {statuses.late} picks dropped "
            f"for a later stamp, {statuses.after_week} left out for news after their week"
        )


def _add_statuses_parser(commands: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    statuses = commands.add_parser(
        "statuses", help="write each season's draft-day injury statuses from a crawled corpus"
    )
    statuses.add_argument("--corpus", type=Path, required=True, help="corpus directory or shard")
    statuses.add_argument("--out", type=Path, required=True, help="directory for the CSV tables")


def _add_forget_parser(commands: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    forget = commands.add_parser(
        "forget",
        help="take an account (or league) out of the training corpus, on request",
    )
    forget.add_argument("user", help="Sleeper username, or an id with --is-id or --league")
    kind = forget.add_mutually_exclusive_group()
    kind.add_argument("--is-id", action="store_true", help="USER is an account id")
    kind.add_argument("--league", action="store_true", help="USER is a league id")
    forget.add_argument(
        "--corpus", type=Path, help="also write a copy of this corpus without them (to --out)"
    )
    forget.add_argument("--out", type=Path, help="the new corpus directory (must not exist)")
    forget.add_argument("--salt-file", type=Path, default=DEFAULT_SALT_FILE)
    forget.add_argument(
        "--forgotten", type=Path, default=None, help="default: ~/.ontheclock/corpus_forgotten"
    )


def _forgotten_file(args: argparse.Namespace) -> Path:
    return args.forgotten or forget_list.DEFAULT_FORGOTTEN_FILE


def _forget(args: argparse.Namespace) -> None:
    """Put an account or league on the forgotten list, and optionally write a corpus
    without its drafts. Prints counts, never an id."""
    if (args.corpus is None) != (args.out is None):
        raise SystemExit("--corpus and --out go together")
    if args.out is not None and args.out.exists():
        raise SystemExit(f"{args.out} already exists: the copy goes to a new directory")
    if args.league or args.is_id:
        raw = args.user.strip()
    else:
        try:
            raw = asyncio.run(_account_id(args.user))
        except NotFoundError:
            raise SystemExit("Sleeper has no such user") from None
        except AdapterError as exc:
            raise SystemExit(
                f"could not look the user up ({type(exc).__name__}); nothing was changed"
            ) from None
    try:
        hasher = UserHasher.from_file(args.salt_file)
        forgotten = ForgottenList.load(_forgotten_file(args), hasher)
        added = forgotten.add(raw)
        if added:
            forgotten.save(_forgotten_file(args))
    except (OSError, ValueError) as exc:
        raise SystemExit(f"cannot update the forgotten list: {exc}") from None
    what = "league" if args.league else "account"
    print(
        f"{what} {'added to' if added else 'already on'} the forgotten list "
        f"({len(forgotten)} on it); later crawls leave it out"
    )
    if args.corpus is not None:
        try:
            result = forget_corpus(args.corpus, args.out, forgotten)
        except (OSError, ValueError) as exc:
            raise SystemExit(f"cannot copy the corpus: {exc}") from None
        print(
            f"wrote {args.out}: {_count(result.kept, result.unit)} kept, "
            f"{_count(result.dropped, result.unit)} left out, "
            f"from {_count(result.shards, 'shard')}. "
            "Check it, train from it, then delete the old corpus."
        )


def _add_weekly_parser(commands: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    weekly = commands.add_parser(
        "weekly",
        help="save Sleeper's results or projections for finished weeks, one file per week "
        "(docs/CAPTURES.md)",
    )
    weekly.add_argument("--kind", required=True, choices=("stats", "projections"))
    weekly.add_argument("--season", action="append", required=True, help="e.g. 2026; repeatable")
    weekly.add_argument("--week", type=int, action="append", required=True, help="repeatable")
    weekly.add_argument(
        "--out",
        type=Path,
        required=True,
        help="folder for <season>-wNN.json files (projections go in its projections folder)",
    )
    weekly.add_argument(
        "--again",
        action="store_true",
        help="read a week already saved once more, into a dated file beside it",
    )


def add_parser(groups: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    sleeper = groups.add_parser("sleeper", help="Sleeper drafts")
    commands = sleeper.add_subparsers(dest="command", required=True)
    watch = commands.add_parser("watch", help="print picks live")
    watch.add_argument("draft_id")
    context = commands.add_parser("context", help="print the draft context as JSON")
    context.add_argument("draft_id")
    record = commands.add_parser("record", help="save raw API responses as fixtures")
    record.add_argument("draft_id")
    record.add_argument("out_dir", type=Path)
    _add_crawl_parser(commands)
    _add_statuses_parser(commands)
    seasons_cli.add_parser(
        commands,
        default_salt=DEFAULT_SALT_FILE,
        default_forgotten=forget_list.DEFAULT_FORGOTTEN_FILE,
    )
    _add_forget_parser(commands)
    _add_predict_parser(commands)
    exclude = commands.add_parser(
        "exclude", help="never profile this account (someone asked to be left out)"
    )
    exclude.add_argument("user", help="Sleeper username (or the account id with --is-id)")
    exclude.add_argument(
        "--is-id", action="store_true", help="USER is an account id; skip the lookup"
    )
    exclude.add_argument(
        "--remove", action="store_true", help="take the account off the list again"
    )
    _add_exclusion_files(exclude)
    projections = commands.add_parser(
        "projections", help="projected season points per player in a league's scoring"
    )
    projections.add_argument("season", help="the season, such as 2027")
    scored = projections.add_mutually_exclusive_group()
    scored.add_argument("--league", help="score with this Sleeper league's own table")
    scored.add_argument(
        "--scoring", choices=sorted(_SCORING_LABELS), default="ppr", help="or a standard one"
    )
    read = projections.add_mutually_exclusive_group()
    read.add_argument("--from-file", type=Path, help="a payload saved earlier with --save")
    read.add_argument("--save", type=Path, help="also save Sleeper's raw payload here")
    projections.add_argument("--top", type=int, default=40, help="players to print")
    projections.add_argument("--json", action="store_true", help="print the whole board as JSON")
    stats = commands.add_parser(
        "stats", help="save Sleeper's real season totals, one file per season"
    )
    stats.add_argument("--season", action="append", required=True, help="e.g. 2015; repeatable")
    stats.add_argument(
        "--out", type=Path, required=True, help="folder for stats-<season>.json files"
    )
    _add_weekly_parser(commands)
    snapshot = commands.add_parser(
        "snapshot",
        help="keep a dated copy of Sleeper's season projections and ADP (docs/SNAPSHOTS.md)",
    )
    snapshot.add_argument(
        "--out", type=Path, required=True, help="snapshot folder, such as data/snapshots"
    )
    snapshot.add_argument(
        "--season", action="append", help="season to keep, repeatable (default: this year)"
    )
    snapshot.add_argument(
        "--window",
        default=":".join(DEFAULT_WINDOW),
        help="only fetch between these days, MM-DD:MM-DD (default %(default)s)",
    )
    snapshot.add_argument("--any-date", action="store_true", help="ignore the window")
    snapshot.add_argument(
        "--min-hours",
        type=float,
        default=DEFAULT_MIN_GAP.total_seconds() / 3600,
        help="skip a season checked less than this long ago (default %(default)g)",
    )
    snapshot.add_argument("--list", action="store_true", help="print the manifest and stop")
    captures = commands.add_parser(
        "captures",
        help="keep dated in-season copies of Sleeper's weekly projections, player status "
        "and trending adds/drops (docs/CAPTURES.md); the server does this by itself",
    )
    captures.add_argument(
        "--out", type=Path, required=True, help="capture folder, such as data/captures"
    )
    captures.add_argument("--any-date", action="store_true", help="ignore the date window")
    captures.add_argument(
        "--list", action="store_true", help="print the manifest, health and record check"
    )
    check = commands.add_parser(
        "leak-check",
        help="compare captured pre-game weekly projections with Sleeper's answer after "
        "the games (docs/CAPTURES.md)",
    )
    check.add_argument(
        "--captures", type=Path, required=True, help="a capture folder, or a copy of one"
    )
    check.add_argument("--season", required=True, help="e.g. 2026")
    check.add_argument("--week", type=int, action="append", required=True, help="repeatable")
    check.add_argument("--out", type=Path, help="also write the report to this new file")


_PRINTING = {
    "statuses": _statuses,
    "forget": _forget,
    "exclude": _exclude,
    "projections": _projections,
    "stats": _stats,
}
"""Commands that do their work, print and succeed."""


_EXIT_CODE_COMMANDS: dict[str, Callable[[argparse.Namespace], int]] = {
    "snapshot": _snapshot,
    "captures": _captures,
    "leak-check": _leak_check,
    "weekly": _weekly,
}
"""The commands whose own return is the exit code."""


def run(args: argparse.Namespace) -> int:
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
    elif args.command == "seasons":
        seasons_cli.quiet_http_logs()
        print(asyncio.run(seasons_cli.crawl(args)).summary())
    elif action := _PRINTING.get(args.command):
        action(args)
    elif args.command in _EXIT_CODE_COMMANDS:
        return _EXIT_CODE_COMMANDS[args.command](args)
    elif args.command == "predict":
        # httpx logs full URLs, and the history and profile calls have account ids
        # in them.
        logging.getLogger("httpx").setLevel(logging.WARNING)
        logging.getLogger("httpcore").setLevel(logging.WARNING)
        if not 1 <= args.runs <= MAX_RUNS:
            raise SystemExit(f"--runs must be between 1 and {MAX_RUNS}")
        if not 1 <= args.history_seasons <= MAX_SEASONS:
            raise SystemExit(f"--history-seasons must be between 1 and {MAX_SEASONS}")
        _predict(args)
    else:
        _record(args.draft_id, args.out_dir)
    return 0
