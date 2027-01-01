"""``ontheclock news``: the evidence log for the news layer.

ontheclock news collect --out data/news [--sources ID ...] [--seasons 2026 2027]
    read each free source once (at most once a day), append what it said to the log
    and add the day's checkpoint; the news feed (gdelt.gal) is read by finished UTC day
ontheclock news collect --source gdelt.gal --day 2026-08-20 --out data/news
    read one day of the news feed
ontheclock news verify --out data/news       re-hash the whole log and every file
ontheclock news check-events events.json --out data/news [--cutoff 2027-08-20T00:00:00+00:00]
    check an agent's events: the schema, the cited lines, the quotes, and that the
    evidence was in the log by the cutoff
ontheclock news extract --out data/news --cutoff 2026-08-21T00:00:00+00:00 [--since TIME]
                        --week-1 2026-09-09 [--read N] [--model ID] [--teams KC NONE]
                        [--dry-run]
    agents on the subscription turn the news in the log into events (run folder in
    <out>/runs/; exit 3 on the plan's usage limit, 4 on a run cap; run again to resume)
ontheclock news ranks --cutoff TIME --out FILE [--source FILE_OR_URL] [--ids FILE_OR_URL]
    the newest whole expert ranking dated at the cutoff (FantasyPros, personal use only)
ontheclock news arms --season 2027 --cutoff TIME --events FILE [FILE ...] --out DIR
                     [--snapshots DIR] [--captures DIR] [--evidence data/news] [--ranks FILE]
    write the 2027 test's forecast files and print the ``news seal`` command for them
ontheclock news arms --check --season 2027 --cutoff TIME [--snapshots DIR] [--captures DIR]
    only print the copy of Sleeper's numbers that would be used (exit 1: there is none)
ontheclock news seal ...                     seal a test's forecasts (see seal_cli)
ontheclock news leak-check --questions FILE --out DIR --model ID
ontheclock news leak-check --score DIR --key FILE
    the 2026 test's check that the model does not know the season (docs/NEWS_TEST_2026.md)
ontheclock news audit --out data/news --run ID [ID ...] [--agree-with ID] [--off CLASS ...]
                      [--dry-run]
    a second model judges a sample of the runs' events against the text they quote, and
    looks for events missed in items nothing was taken from; on PASS it writes the events
    that passed (final-<run id>.json)
ontheclock news score-2026 --events FILE ... --projections FILE --ranks FILE --playerids FILE
                           (--check | --results DIR --events-sha256 HASH ...)
    the 2026 test's one scoring run (docs/NEWS_TEST_2026.md)
ontheclock news score-2027 weekly --captures DIR --ranks FILE --ids FILE --schedule FILE
                                  --results DIR [--season 2027 ...] [--check]
ontheclock news score-2027 preseason --evidence DIR --results DIR [--pool DIR
                                  --pool-protocol CUTOFF=DEADLINE] [--alone] [--check]
    the two 2027 tests (docs/PRESEASON_TEST_2027.md)
ontheclock news score-2027 combined --seasons 2027 [2028] --ranks FILE --ids FILE --captures DIR
                                  --prices SEASON=FILE ... --catches DIR --results DIR
                                  [--cutoff SEASON=ISO] [--main-shown] [--check]
    the combined draft number (amendment 5): one verdict, on both seasons together
ontheclock news score-2027 combined-fit --table FILE.csv
    the study's fit, with each season left out of its own: gives back 28.4, 8.8 and 37.9
ontheclock news combined-prices --picks FILE_OR_HTTPS --seasons 2027 [2028] --out data/combined
    paid drafters' prices from the released Best Ball Mania round-one picks
ontheclock news list                         the sources, their terms, when checked
ontheclock news coverage --data data/nflverse --season 2025 --from 2025-03-01 --to 2025-08-20
    how many of the 32 teams each source mentions in a past offseason window (scores
    nothing)
ontheclock news fit-effects --data data/nflverse --out effects.json
    [--first-season 2016 --last-season 2025]
    fit what an injury costs from week-1 status and games played
"""

from __future__ import annotations

import argparse
import re
import sys
from collections.abc import Callable
from datetime import UTC, date, datetime
from pathlib import Path

import httpx

from ontheclock.adapters import consensus
from ontheclock.adapters.sleeper.snapshots import SnapshotError
from ontheclock.domain.nfl import NFL_TEAMS
from ontheclock.news import (
    arms,
    audit_run,
    combined2027,
    combined_prices,
    ranks,
    score2026,
    score2027,
    seal_cli,
)
from ontheclock.news.agent import AgentError
from ontheclock.news.anchor import AUTHORITIES
from ontheclock.news.audit import SEED
from ontheclock.news.audit_run import JUDGE_MODEL
from ontheclock.news.batches import NO_TEAM
from ontheclock.news.collect import NewsDays, collect
from ontheclock.news.coverage import coverage
from ontheclock.news.effects import EffectError
from ontheclock.news.events import (
    Confidence,
    EventClass,
    EventError,
    EvidenceIndex,
    check_evidence,
    known_by,
    parse_events,
)
from ontheclock.news.evidence import EvidenceError, EvidenceStore
from ontheclock.news.extract import DEFAULT_MODEL, Request, dry_run, extract
from ontheclock.news.fetch import Fetcher, FetchError
from ontheclock.news.fit import (
    FIRST_SEASON,
    FitError,
    effect_map_text,
    fit,
    load_samples,
)
from ontheclock.news.gdelt import Reader
from ontheclock.news.leakcheck import LeakCheckError, ask, score
from ontheclock.news.sources import GDELT, SOURCES, Feed, Source, pick
from ontheclock.nflverse.cache import Cache, NflverseError
from ontheclock.nflverse.cli import DEFAULT_OUT, parse_seasons

DEFAULT_EVIDENCE = Path("data/news")


def _iso(text: str) -> date:
    try:
        return date.fromisoformat(text)
    except ValueError:
        raise argparse.ArgumentTypeError(f"{text!r} is not a date like 2025-08-20") from None


def _aware(text: str) -> datetime:
    try:
        when = datetime.fromisoformat(text)
    except ValueError:
        raise argparse.ArgumentTypeError(
            f"{text!r} is not a time like 2027-08-20T00:00:00+00:00"
        ) from None
    if when.tzinfo is None:
        raise argparse.ArgumentTypeError("the cutoff needs a time zone (+00:00 for UTC)")
    return when


def _positive(text: str) -> int:
    value = int(text)
    if value < 1:
        raise argparse.ArgumentTypeError("must be 1 or more")
    return value


def _model(text: str) -> str:
    if not re.fullmatch(r"claude-[a-z0-9-]*[0-9][a-z0-9-]*", text):
        raise argparse.ArgumentTypeError(
            f"{text!r} is not a full model id like {DEFAULT_MODEL} (no aliases)"
        )
    return text


def _checkpoint(text: str) -> tuple[int, str]:
    seq, _, digest = text.partition(":")
    if not seq.isdecimal() or not int(seq) or not re.fullmatch(r"[0-9a-f]{64}", digest):
        raise argparse.ArgumentTypeError(f"{text!r} is not SEQ:HASH (as printed by collect)")
    return int(seq), digest


def _add_leak_and_audit(commands: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    """The leak-check and audit commands (apart so add_parser stays small)."""
    leak = commands.add_parser("leak-check", help="does the model already know the season?")
    what = leak.add_mutually_exclusive_group(required=True)
    what.add_argument("--questions", type=Path, help="ask these (needs --out and --model)")
    what.add_argument("--score", type=Path, metavar="DIR", help="score a run (needs --key)")
    leak.add_argument("--out", type=Path, help="the run's folder")
    leak.add_argument("--model", type=_model, help="a full model id")
    leak.add_argument("--key", type=Path, help="the answers (scoring only)")
    leak.add_argument("--claude", default="claude", help="the Claude Code program")
    auditing = commands.add_parser("audit", help="a second model judges what extract said")
    auditing.add_argument("--out", type=Path, default=DEFAULT_EVIDENCE)
    auditing.add_argument("--run", nargs="+", required=True, help="extraction run id(s)")
    auditing.add_argument(
        "--agree-with",
        nargs="+",
        default=[],
        metavar="RUN",
        help="run(s) of a second read: audit only the events both report",
    )
    auditing.add_argument(
        "--off",
        nargs="+",
        default=[],
        choices=[c.value for c in EventClass],
        metavar="CLASS",
        help="leave these classes out of the sample and the final files",
    )
    auditing.add_argument("--model", type=_model, default=JUDGE_MODEL)
    auditing.add_argument("--seed", type=int, default=SEED)
    auditing.add_argument("--claude", default="claude", help="the Claude Code program")
    auditing.add_argument("--dry-run", action="store_true", help="count; call nothing")


def _season(text: str) -> str:
    if not re.fullmatch(r"\d{4}", text):
        raise argparse.ArgumentTypeError(f"{text!r} is not a season like 2027")
    return text


def _add_arms(commands: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    ranked = commands.add_parser("ranks", help="write the dated expert ranks")
    ranked.add_argument("--cutoff", type=_aware, required=True, help="a time with a zone")
    ranked.add_argument("--out", type=Path, required=True, help="the file to write")
    ranked.add_argument("--source", default=ranks.SOURCE_URL, help="db_fpecr.parquet")
    ranked.add_argument("--ids", default=consensus.IDS_URL, help="db_playerids.csv")
    prices = commands.add_parser(
        "combined-prices", help="paid drafters' prices from the released round-one picks"
    )
    prices.add_argument(
        "--picks", required=True, help="the released picks file or its https address"
    )
    prices.add_argument("--seasons", type=int, nargs="+", required=True)
    prices.add_argument("--out", type=Path, default=Path("data/combined"))
    command = commands.add_parser("arms", help="write the 2027 test's forecast files")
    command.add_argument("--season", type=_season, required=True)
    command.add_argument("--cutoff", type=_aware, required=True, help="a time with a zone")
    command.add_argument(
        "--check", action="store_true", help="only print the copy that would be used"
    )
    command.add_argument("--events", type=Path, nargs="+", help="events files")
    command.add_argument("--out", type=Path, help="where to write the files")
    command.add_argument("--evidence", type=Path, default=DEFAULT_EVIDENCE)
    command.add_argument("--snapshots", type=Path, help="the folder of `sleeper snapshot`")
    command.add_argument("--captures", type=Path, help="the folder of `admin captures pull`")
    command.add_argument("--effects", type=Path, help="an effect map (default: the packaged one)")
    command.add_argument("--ranks", type=Path, help="dated expert ranks: adds the two ranks arms")
    command.add_argument(
        "--minimum", choices=[c.value for c in Confidence], default=Confidence.MEDIUM.value
    )
    command.add_argument("--deadline", type=_aware, help="only printed in the seal command")


def _protocol_pair(text: str) -> tuple[datetime, datetime]:
    cutoff, _, deadline = text.partition("=")
    return _aware(cutoff).astimezone(UTC), _aware(deadline).astimezone(UTC)


def _season_path(text: str) -> tuple[int, Path]:
    season, _, path = text.partition("=")
    if not season.isdecimal() or not path:
        raise argparse.ArgumentTypeError("use SEASON=FILE")
    return int(season), Path(path)


def _season_cutoff(text: str) -> tuple[int, datetime]:
    season, _, when = text.partition("=")
    if not season.isdecimal() or not when:
        raise argparse.ArgumentTypeError("use SEASON=ISO-TIME")
    return int(season), _aware(when).astimezone(UTC)


def _add_score(commands: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    score = commands.add_parser("score-2027", help="score the 2027 tests")
    tests = score.add_subparsers(dest="test", required=True)
    weekly = tests.add_parser("weekly", help="the weekly test of the ranks mix")
    weekly.add_argument("--captures", type=Path, required=True)
    weekly.add_argument("--ranks", type=Path, required=True, help="db_fpecr.parquet")
    weekly.add_argument("--ids", type=Path, required=True, help="db_playerids.csv")
    weekly.add_argument("--schedule", type=Path, required=True, help="nflverse games.csv")
    weekly.add_argument("--season", type=int, action="append", help="default 2027; repeatable")
    pre = tests.add_parser("preseason", help="the sealed preseason versions")
    pre.add_argument("--evidence", type=Path, default=DEFAULT_EVIDENCE)
    pre.add_argument(
        "--protocol",
        type=_protocol_pair,
        action="append",
        metavar="CUTOFF=DEADLINE",
        help="default: the plan's three of 2027",
    )
    pre.add_argument("--pool", type=Path, help="the 2028 evidence folder")
    pre.add_argument(
        "--pool-protocol", type=_protocol_pair, action="append", metavar="CUTOFF=DEADLINE"
    )
    pre.add_argument("--alone", action="store_true", help="score 2028 alone, never pooled")
    combined = tests.add_parser("combined", help="the combined draft number of amendment 5")
    combined.add_argument("--seasons", type=int, nargs="+", default=[2027])
    combined.add_argument("--ranks", type=Path, required=True, help="db_fpecr.parquet")
    combined.add_argument("--ids", type=Path, required=True, help="db_playerids.csv")
    combined.add_argument("--captures", type=Path, required=True)
    combined.add_argument(
        "--prices", type=_season_path, action="append", required=True, metavar="SEASON=FILE"
    )
    combined.add_argument(
        "--catches", type=Path, required=True, help="folder of nflverse stats_player_week_YYYY.csv"
    )
    combined.add_argument(
        "--cutoff",
        type=_season_cutoff,
        action="append",
        metavar="SEASON=ISO",
        help="default: 27 August 23:59 UTC of the season",
    )
    combined.add_argument(
        "--main-shown",
        action="store_true",
        help="the preseason test's main version was shown: the level is 2.5% instead of 0.5%",
    )
    fit = tests.add_parser("combined-fit", help="the study's fit with each season left out")
    fit.add_argument("--table", type=Path, required=True)
    for command in (weekly, pre, combined):
        command.add_argument("--results", type=Path, required=True, help="`sleeper weekly` files")
        command.add_argument("--check", action="store_true", help="open no results file")


def add_parser(platforms: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    news = platforms.add_parser("news", help="the news layer's evidence log")
    commands = news.add_subparsers(dest="command", required=True)
    collect_cmd = commands.add_parser("collect", help="read the free sources into the log")
    collect_cmd.add_argument("--out", type=Path, default=DEFAULT_EVIDENCE)
    collect_cmd.add_argument(
        "--sources",
        "--source",
        nargs="+",
        choices=sorted([*SOURCES, GDELT.id]),
        metavar="ID",
    )
    collect_cmd.add_argument(
        "--day", type=_iso, help=f"a finished UTC day to read from {GDELT.id}, and nothing else"
    )
    collect_cmd.add_argument(
        "--seasons",
        type=parse_seasons,
        help="seasons of the per-season tables (default: this and last year)",
    )
    collect_cmd.add_argument(
        "--no-anchor",
        action="store_true",
        help="do not ask the free timestamp authorities to stamp the head (default: ask)",
    )
    verify = commands.add_parser("verify", help="re-hash the log and its files")
    verify.add_argument("--out", type=Path, default=DEFAULT_EVIDENCE)
    verify.add_argument(
        "--expect",
        type=_checkpoint,
        metavar="SEQ:HASH",
        help="a checkpoint copied out earlier: the log must still hold that line",
    )
    verify.add_argument(
        "--recent", type=_positive, metavar="N", help="re-read the bodies of the last N lines only"
    )
    check = commands.add_parser("check-events", help="check an agent's events against the log")
    check.add_argument("file", type=Path)
    check.add_argument("--out", type=Path, default=DEFAULT_EVIDENCE)
    check.add_argument(
        "--cutoff",
        type=_aware,
        help="a time with a zone: evidence fetched after it makes an event unusable",
    )
    extraction = commands.add_parser("extract", help="agents turn logged news into events")
    extraction.add_argument("--out", type=Path, default=DEFAULT_EVIDENCE)
    extraction.add_argument("--cutoff", type=_aware, required=True, help="news stored by then")
    extraction.add_argument(
        "--since", type=_aware, help="news stored after then (default: what no run has read)"
    )
    extraction.add_argument("--model", type=_model, default=DEFAULT_MODEL)
    extraction.add_argument(
        "--week-1", type=_iso, required=True, help="the day week 1 of the season starts"
    )
    extraction.add_argument(
        "--read", type=_positive, default=1, help="2 and up: read the same news again"
    )
    extraction.add_argument(
        "--teams", nargs="+", choices=sorted({*NFL_TEAMS, NO_TEAM}), metavar="TEAM"
    )
    extraction.add_argument("--claude", default="claude", help="the Claude Code program")
    extraction.add_argument("--dry-run", action="store_true", help="count; call nothing")
    _add_leak_and_audit(commands)
    _add_arms(commands)
    score2026.add_parser(commands, DEFAULT_EVIDENCE)
    _add_score(commands)
    seal_cli.add_parser(commands, DEFAULT_EVIDENCE, _aware, _checkpoint)
    commands.add_parser("list", help="the sources and their terms")
    cover = commands.add_parser("coverage", help="teams covered per source in a past window")
    cover.add_argument("--data", type=Path, default=DEFAULT_OUT, help="nflverse cache folder")
    cover.add_argument("--season", type=int, required=True)
    cover.add_argument("--from", dest="start", type=_iso, required=True)
    cover.add_argument("--to", dest="end", type=_iso, required=True)
    fitting = commands.add_parser("fit-effects", help="fit what an injury costs from history")
    fitting.add_argument("--data", type=Path, default=DEFAULT_OUT, help="nflverse cache folder")
    fitting.add_argument("--first-season", type=int, default=FIRST_SEASON)
    fitting.add_argument("--last-season", type=int, default=2025)
    fitting.add_argument("--out", type=Path, required=True, help="the effect map to write")


def _now() -> datetime:
    """The clock the collector reads (tests replace it)."""
    return datetime.now(UTC)


def run(args: argparse.Namespace) -> int:
    if args.command == "list":
        return _list()
    if args.command == "verify":
        return _verify(args)
    if args.command == "seal":
        return seal_cli.run(args, _now, AUTHORITIES)
    if args.command == "check-events":
        return _check_events(args)
    if args.command == "coverage":
        return _coverage(args)
    if args.command == "audit":
        return _audit(args)
    if args.command == "extract":
        return _extract(args)
    if args.command == "score-2026":
        return score2026.run(args, _now)
    if args.command == "leak-check":
        return _leak_check(args)
    if args.command == "arms":
        return _arms(args)
    if args.command == "ranks":
        return _ranks(args)
    if args.command == "score-2027":
        return _score_2027(args)
    if args.command == "combined-prices":
        return _combined_prices(args)
    if args.command == "fit-effects":
        return _fit_effects(args)
    return _collect(args)


def _list() -> int:
    listed: list[Source | Feed] = [*SOURCES.values(), GDELT]
    for source in listed:
        checked = source.terms_checked.isoformat() if source.terms_checked else "NOT CHECKED"
        print(f"{source.id}: {source.title}; terms checked {checked}")
        print(f"    {source.terms}")
    return 0


def _verify(args: argparse.Namespace) -> int:
    report = EvidenceStore(args.out).verify(expect=args.expect, recent=args.recent)
    for problem in report.problems:
        print(problem)
    for note in report.notes:
        print(f"note: {note}")
    print("ok" if not report.problems else f"{len(report.problems)} problem(s)")
    return 1 if report.problems else 0


MAX_EVENTS_FILE = 20_000_000


def _check_events(args: argparse.Namespace) -> int:
    try:
        if args.file.stat().st_size > MAX_EVENTS_FILE:
            raise EventError("the events file is too large")
        events, rejected = parse_events(args.file.read_text(encoding="utf-8"))
        index = EvidenceIndex(EvidenceStore(args.out))
        found = [(e, check_evidence(e, index), known_by(e, index)) for e in events]
    except (EventError, EvidenceError, SnapshotError, OSError, UnicodeDecodeError) as error:
        print(f"failed: {error}", file=sys.stderr)
        return 1
    for item in rejected:
        print(f"event {item.index}: rejected: {item.reason}")
    bad = 0
    for event, problems, known in found:
        late = args.cutoff is not None and known is not None and known > args.cutoff
        for problem in problems:
            print(f"event {event.id}: {problem}")
        if late:
            print(
                f"event {event.id}: evidence fetched after the cutoff ({known:%Y-%m-%d %H:%M} UTC)"
            )
        bad += bool(problems) or late
    print(f"{len(found)} event(s) read, {len(rejected)} rejected, {bad} with evidence problems")
    return 1 if rejected or bad else 0


def _extract(args: argparse.Namespace) -> int:
    request = Request(
        args.out,
        args.cutoff,
        args.since,
        args.model,
        frozenset(args.teams) if args.teams else None,
        args.claude,
        week_1=args.week_1,
        read=args.read,
    )
    try:
        outcome = dry_run(request) if args.dry_run else extract(request)
    except (AgentError, EventError, EvidenceError, SnapshotError, OSError) as error:
        print(f"failed: {error}", file=sys.stderr)
        return 1
    for line in outcome.lines:
        print(line)
    return outcome.code


def _leak_check(args: argparse.Namespace) -> int:
    asking = args.questions is not None
    needed = (args.out, args.model) if asking else (args.key,)
    refused = (args.key,) if asking else (args.out, args.model)
    if None in needed or any(v is not None for v in refused):
        print(
            "failed: use --questions with --out and --model, or --score with --key",
            file=sys.stderr,
        )
        return 1
    try:
        if asking:
            outcome = ask(args.questions, args.out, args.model, args.claude)
        else:
            outcome = score(args.score, args.key)
    except (LeakCheckError, AgentError, SnapshotError, OSError) as error:
        print(f"failed: {error}", file=sys.stderr)
        return 1
    for line in outcome.lines:
        print(line)
    return outcome.code


def _audit(args: argparse.Namespace) -> int:
    request = audit_run.Request(
        args.out,
        tuple(args.run),
        tuple(args.agree_with),
        args.model,
        args.seed,
        args.claude,
        off=tuple(args.off),
    )
    try:
        outcome = audit_run.dry_run(request) if args.dry_run else audit_run.run_audit(request)
    except (AgentError, EventError, EvidenceError, SnapshotError, OSError) as error:
        print(f"failed: {error}", file=sys.stderr)
        return 1
    for line in outcome.lines:
        print(line)
    return outcome.code


def _ranks(args: argparse.Namespace) -> int:
    if args.cutoff > _now():
        print("failed: the cutoff has not passed: run this after it", file=sys.stderr)
        return 1
    try:
        done = ranks.build(args.cutoff, args.out, args.source, args.ids, Fetcher())
    except (ranks.RanksError, FetchError, OSError, ValueError) as error:
        print(f"failed: {error}", file=sys.stderr)
        return 1
    for line in done.lines:
        print(line)
    return 0


def _combined_prices(args: argparse.Namespace) -> int:
    try:
        combined_prices.build(args.picks, args.seasons, args.out, print)
    except (score2027.ScoreError, OSError, ValueError, httpx.HTTPError) as error:
        print(f"failed: {error}", file=sys.stderr)
        return 1
    return 0


def _combined(args: argparse.Namespace, say: Callable[[str], None]) -> None:
    if args.test == "combined-fit":
        table = combined2027.read_table(args.table)
        for name, cut in combined2027.leave_one_out(table).items():
            say(f"error cut, {name}: {cut:.1f}")
        return
    combined2027.run(
        combined2027.Request(
            tuple(args.seasons),
            args.ranks,
            args.ids,
            args.captures,
            dict(args.prices),
            args.catches,
            args.results,
            dict(args.cutoff or ()),
            args.main_shown,
            args.check,
        ),
        say,
    )


def _score_2027(args: argparse.Namespace) -> int:
    def say(line: str) -> None:
        print(line)

    try:
        if args.test in ("combined", "combined-fit"):
            _combined(args, say)
        elif args.test == "weekly":
            request = score2027.WeeklyRequest(
                args.captures,
                args.ranks,
                args.ids,
                args.results,
                args.schedule,
                tuple(args.season or (2027,)),
                args.check,
            )
            score2027.weekly(request, say)
        else:
            score2027.preseason(
                score2027.PreseasonRequest(
                    args.evidence,
                    args.results,
                    dict(args.protocol) if args.protocol else score2027.PLAN,
                    args.pool,
                    dict(args.pool_protocol or ()) or None,
                    args.alone,
                    args.check,
                ),
                say,
                AUTHORITIES,
                _now(),
            )
    except (
        score2027.ScoreError,
        ranks.RanksError,
        EvidenceError,
        SnapshotError,
        OSError,
        ValueError,
        KeyError,
    ) as error:
        print(f"failed: {error}", file=sys.stderr)
        return 1
    return 0


def _arms_check(args: argparse.Namespace) -> int:
    try:
        lines = arms.check(args.season, args.cutoff.astimezone(UTC), args.snapshots, args.captures)
    except (SnapshotError, OSError, ValueError) as error:
        print(f"failed: {error}", file=sys.stderr)
        return 1
    for line in lines:
        print(line)
    return 0


def _arms(args: argparse.Namespace) -> int:
    if args.check:
        return _arms_check(args)
    if args.events is None or args.out is None:
        print("failed: --events and --out are needed (or --check)", file=sys.stderr)
        return 1
    if args.cutoff > _now():
        print("failed: the cutoff has not passed: run this after it", file=sys.stderr)
        return 1
    request = arms.Request(
        args.season,
        args.cutoff.astimezone(UTC),
        tuple(args.events),
        args.evidence,
        args.out,
        args.snapshots,
        args.captures,
        args.effects,
        Confidence(args.minimum),
        args.deadline,
        args.ranks,
    )
    try:
        done = arms.build(request)
    except (EffectError, EventError, EvidenceError, SnapshotError, OSError, ValueError) as error:
        print(f"failed: {error}", file=sys.stderr)
        return 1
    for line in done.lines:
        print(line)
    return 0


def _size_of(root: Path) -> int:
    return sum(p.stat().st_size for p in root.rglob("*") if p.is_file())


def _collect(args: argparse.Namespace) -> int:
    year = _now().year
    seasons = args.seasons or [year - 1, year]
    chosen: list[str] = args.sources or [*sorted(SOURCES), GDELT.id]
    if args.day is not None:
        if args.sources not in (None, [GDELT.id]):
            print(f"failed: --day is only for {GDELT.id}", file=sys.stderr)
            return 1
        chosen = [GDELT.id]
    news = NewsDays(Reader(), args.day) if GDELT.id in chosen else None
    tables = [name for name in chosen if name != GDELT.id]
    try:
        sources = pick(tables) if tables else []
        store = EvidenceStore(args.out)
        run = collect(
            store,
            Fetcher(),
            sources,
            seasons,
            _now,
            () if args.no_anchor else AUTHORITIES,
            news=news,
        )
        size = _size_of(args.out)
    except (ValueError, EvidenceError, SnapshotError, OSError) as error:
        print(f"failed: {error}", file=sys.stderr)
        return 1
    for result in run.results:
        print(result.line())
    digest = run.digest
    print(f"store size: {size / 1_000_000:.1f} MB")
    print(f"checkpoint {digest.day}: through seq {digest.through_seq}, head {digest.head_hash}")
    for line in run.anchors:
        print(line)
    print(f"keep outside this folder: {digest.through_seq}:{digest.head_hash}")
    return 1 if any(r.status == "failed" for r in run.results) else 0


def _coverage(args: argparse.Namespace) -> int:
    if args.end < args.start:
        print("failed: --to is before --from", file=sys.stderr)
        return 1
    cache = Cache(args.data)
    print(f"teams mentioned between {args.start} and {args.end} (season {args.season})")
    for source in SOURCES.values():
        if source.in_season_only:
            print(f"{source.id}: in-season only (rows start at week 1): not counted")
            continue
        season = args.season if source.table.per_season else None
        try:
            found = coverage(
                source, cache.rows(source.table.name, season), args.start, args.end, args.season
            )
        except NflverseError as error:
            print(f"{source.id}: not in the cache ({error})")
            continue
        missing = ", ".join(found.missing) or "none"
        print(f"{source.id}: {len(found.teams)}/32 teams, {found.items} items; missing: {missing}")
    return 0


def _fit_effects(args: argparse.Namespace) -> int:
    first, last = args.first_season, args.last_season
    try:
        fits = fit(load_samples(Cache(args.data), first, last))
        args.out.write_text(effect_map_text(fits, first, last), encoding="utf-8")
    except (FitError, NflverseError, OSError) as error:
        print(f"failed: {error}", file=sys.stderr)
        return 1
    for found in fits:
        line = f"{found.key}: n={found.n}"
        if found.mean is not None:
            line += (
                f" ({found.seasons}) games {found.mean:.2f} [{found.low:.2f}, {found.high:.2f}],"
                f" points kept {found.points_mean:.2f}"
            )
        price = f"share {found.share:.3f}" if found.share is not None else None
        print(f"{line}; {price or 'not priced: ' + str(found.refused)}")
        if found.eras:
            print(f"    by era, {found.eras}")
    print(f"wrote {args.out}")
    return 0
