"""``ontheclock backtest season``: draft, waivers and lineups together, scored by wins
(:mod:`ontheclock.backtest.whole`). See docs/BACKTEST.md.

The run is kept in ``--work``: one line per finished league, so a run that stops loses
at most the leagues in flight, and the same command goes on from there.
"""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import sys
import time
import zlib
from collections import Counter, OrderedDict
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import ontheclock
from ontheclock.backtest import whole, whole_report
from ontheclock.backtest.run import MAX_WORKERS, BacktestConfig, SeasonData
from ontheclock.backtest.scoring import league_scoring
from ontheclock.inseason.seasons import LeagueSeason, read_seasons
from ontheclock.nflverse.cache import Cache, NflverseError
from ontheclock.prediction.corpus import read_drafts
from ontheclock.prediction.dataset import AdpBook, DatasetConfig
from ontheclock.prediction.models import load_model
from ontheclock.prediction.pipeline import (
    Split,
    trained_adp_decay,
    trained_max_rounds,
    trained_team_range,
)
from ontheclock.sealed import ONE_LOOK_SEASONS, in_tune_part, is_sealed
from ontheclock.waivers.cli import _payload, _reports, _StatsCache, _weekly
from ontheclock.waivers.knowledge import News
from ontheclock.waivers.reports import SeasonReports
from ontheclock.waivers.stats import SeasonStats
from ontheclock.waivers.stream_replay import season_lines
from ontheclock.workers import run_jobs

LEAGUE_TIMEOUT_S = 900.0
"""A league takes seconds; one this late means the run is stuck."""
RUNS = 300
KNOWLEDGE_KEPT = 3
HELD_OUT_WARNING = (
    "WARNING: reading held-out leagues. Choose every setting on the tune part first; a "
    "result read twice is no longer a test."
)


@dataclass(frozen=True)
class _Key:
    """A league as the hash splits of :mod:`ontheclock.sealed` take it."""

    draft_hash: str


def add_parser(commands: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    season = commands.add_parser(
        "season", help="draft, waivers and lineups together: wins and playoff odds"
    )
    season.add_argument("--seasons", type=Path, required=True, help="finished-league files")
    season.add_argument("--season", required=True, help="e.g. 2025")
    season.add_argument("--projections", type=Path, required=True, help="preseason projections")
    season.add_argument("--weekly-stats", type=Path, required=True, help="<season>-wNN.json files")
    season.add_argument("--nflverse", type=Path, required=True, help="nflverse cache")
    season.add_argument("--models", type=Path, required=True, help="trained pick models")
    adp = season.add_mutually_exclusive_group(required=True)
    adp.add_argument("--corpus", type=Path, help="crawled drafts, to build the ADP tables")
    adp.add_argument("--adp-book", type=Path, help="ADP tables built before (JSON)")
    season.add_argument("--work", type=Path, required=True, help="folder for results (resumes)")
    season.add_argument("--part", choices=("tune", "test"), default="tune")
    season.add_argument(
        "--open-held-out",
        action="store_true",
        help="needed with --part test: leagues held out to check settings once",
    )
    season.add_argument("--max-leagues", type=int, help="play at most this many leagues")
    season.add_argument(
        "--any-draft-date",
        action="store_true",
        help="also leagues that drafted before the kickoff week (the projections are newer "
        "than their draft, which flatters our draft)",
    )
    season.add_argument("--workers", type=int, default=1)
    season.add_argument("--runs", type=int, default=RUNS, help="simulations per pick")
    season.add_argument("--time-budget-min", type=float, help="start no league after this")
    season.add_argument("--leg-offset", type=int, default=1)
    season.add_argument("--waiver-floor", type=float, help="variant: the helper's floor")
    season.add_argument("--max-moves", type=int, help="variant: the helper's claims a week")
    season.add_argument(
        "--week-points",
        type=Path,
        help='variant: this week\'s full-PPR points, {"week": {"player id": points}}',
    )
    season.add_argument("--out", type=Path, help="write the report here as JSON")


def read_week_points(path: Path) -> dict[int, dict[str, float]]:
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
        return {
            int(week): {str(p): float(v) for p, v in players.items()}
            for week, players in raw.items()
        }
    except (OSError, ValueError, AttributeError, TypeError) as exc:
        raise SystemExit(f"{path}: not week -> player -> points ({exc})") from None


def kickoff(nflverse: Path, season: str) -> tuple[dt.date, list[dict[str, str]]]:
    """The season's first game day and its schedule rows."""
    try:
        rows = list(Cache(nflverse).rows("schedules"))
        days = [r["gameday"] for r in rows if r["season"] == season and r["game_type"] == "REG"]
        return dt.date.fromisoformat(min(days)), rows
    except (NflverseError, KeyError, ValueError) as exc:
        raise SystemExit(f"no {season} schedule in {nflverse}: {exc}") from None


def season_data(args: argparse.Namespace) -> SeasonData:
    if args.adp_book is not None:
        try:
            book = AdpBook.from_dict(json.loads(args.adp_book.read_text(encoding="utf-8")))
        except (OSError, ValueError) as exc:
            raise SystemExit(f"{args.adp_book}: {exc}") from None
    else:
        decay = trained_adp_decay(args.models)
        book = AdpBook.build(read_drafts(args.corpus), DatasetConfig(adp_week_decay=decay))
    try:
        info = json.loads((args.models / "report.json").read_text())["info"]
        split = Split.from_info(info)
    except (OSError, ValueError, KeyError, TypeError) as exc:
        raise SystemExit(f"{args.models / 'report.json'} can't be read: {exc}") from None
    # A league's draft can't be told apart from the crawled drafts, so the model must
    # not have been fitted on any draft of the season replayed, or of a later one.
    if args.season < split.test_season or (split.by_hash and args.season == split.test_season):
        raise SystemExit(f"the pick model was trained on {args.season} drafts or later ones")
    return SeasonData(
        season=args.season,
        projections=_payload(args.projections),
        stats=[],
        book=book,
        model=load_model(args.models / "archetypes.json"),
        max_rounds=trained_max_rounds(args.models),
        team_range=trained_team_range(args.models),
        split=split,
    )


def select(
    args: argparse.Namespace, book: AdpBook, first_game: dt.date
) -> tuple[list[tuple[str, bytes]], Counter[str]]:
    """The leagues to play, in a fixed order by hash (as ``(hash, zipped season)``), and
    why the others were left out."""
    left: Counter[str] = Counter()
    found: dict[str, bytes] = {}
    for season in read_seasons(args.seasons):
        if season.season != args.season:
            continue
        key = _Key(season.league_hash)
        if is_sealed(key) or in_tune_part(key) != (args.part == "tune"):
            continue
        reason = whole.why_not(season)
        if reason is None and whole.seat_of(season) is None:
            reason = "no owned team"
        if reason is None and not args.any_draft_date:
            if "SUPER_FLEX" in season.roster_positions:
                reason = "superflex"
            elif not whole.drafted_late(season, book, first_game):
                reason = "drafted early"
        if reason is None:
            found[season.league_hash] = zlib.compress(season.model_dump_json().encode(), 1)
        else:
            left[reason] += 1
    order = sorted(found, key=lambda h: whole.draw("order", h))
    if args.max_leagues is not None:
        order = order[: args.max_leagues]
    return [(h, found[h]) for h in order], left


@dataclass
class Worker:
    """What one process needs to play leagues."""

    data: SeasonData
    config: BacktestConfig
    stats_for: _StatsCache
    reports: SeasonReports
    lines: Mapping[int, Any]
    ppr: whole.CachedKnowledge
    variant: whole.Variant
    leg_offset: int
    knowledge: OrderedDict[int, tuple[SeasonStats, whole.CachedKnowledge, Any]] = field(
        default_factory=OrderedDict
    )

    def _knowledge(
        self, stats: SeasonStats
    ) -> tuple[whole.CachedKnowledge, whole.CachedKnowledge | None]:
        if (kept := self.knowledge.get(id(stats))) is None:
            plain = whole.CachedKnowledge(stats, news=News.REPORTS, reports=self.reports)
            other = None
            if self.variant.week_points is not None:
                other = whole.WeekPointsKnowledge(
                    stats,
                    news=News.REPORTS,
                    reports=self.reports,
                    given=self.variant.week_points,
                    ppr=self.ppr,
                )
            kept = self.knowledge[id(stats)] = (stats, plain, other)
            while len(self.knowledge) > KNOWLEDGE_KEPT:
                self.knowledge.popitem(last=False)
        return kept[1], kept[2]

    def play(self, job: tuple[str, bytes]) -> dict[str, Any]:
        league_hash, packed = job
        season = LeagueSeason.model_validate_json(zlib.decompress(packed))
        seat = whole.seat_of(season)
        if seat is None:
            return {"league": league_hash, "left_out": "no owned team"}
        drafted = whole.draft_rosters(season, seat, self.data, self.config)
        if isinstance(drafted, str):
            return {"league": league_hash, "left_out": drafted}
        stats = self.stats_for(season)
        plain, other = self._knowledge(stats)
        found = whole.league_result(
            season,
            stats,
            plain,
            self.reports,
            self.lines,
            seat,
            drafted,
            self.variant,
            other,
            leg_offset=self.leg_offset,
        )
        if isinstance(found, str):
            return {"league": league_hash, "left_out": found}
        return found


def make_worker(args: argparse.Namespace, data: SeasonData) -> Worker:
    weekly = _weekly(args.weekly_stats, args.season)
    projections = _payload(args.projections)
    reports = _reports(args.nflverse, args.season)
    first_game, rows = kickoff(args.nflverse, args.season)
    ppr_stats = SeasonStats.build(weekly, projections, league_scoring(1.0))
    variant = whole.Variant(
        args.waiver_floor,
        args.max_moves,
        None if args.week_points is None else read_week_points(args.week_points),
    )
    return Worker(
        data=data,
        config=BacktestConfig(
            strategies=("advice",),
            runs=args.runs,
            weeks=(whole.iso_week(first_game), whole.iso_week(first_game)),
        ),
        stats_for=_StatsCache(weekly, projections),
        reports=reports,
        lines=season_lines(rows, int(args.season)),
        ppr=whole.CachedKnowledge(ppr_stats, news=News.REPORTS, reports=reports),
        variant=variant,
        leg_offset=args.leg_offset,
    )


_WORKER: Worker | None = None


def _start(args: argparse.Namespace, data: SeasonData) -> None:
    global _WORKER
    _WORKER = make_worker(args, data)


def _in_worker(job: tuple[str, bytes]) -> dict[str, Any]:
    if _WORKER is None:  # pragma: no cover - the pool's initializer sets it
        raise RuntimeError("worker not started")
    return _WORKER.play(job)


def digest(path: Path) -> str:
    """A hash of a file's contents, or of every file under a folder by name."""
    files = sorted(p for p in path.rglob("*") if p.is_file()) if path.is_dir() else [path]
    found = hashlib.sha256()
    for file in files:
        try:
            with file.open("rb") as handle:
                one = hashlib.file_digest(handle, "sha256").hexdigest()
        except OSError as exc:
            raise SystemExit(f"{file} can't be read: {exc}") from None
        name = file.relative_to(path).as_posix() if path.is_dir() else ""
        found.update(f"{name}\0{one}\n".encode())
    return found.hexdigest()[:16]


def code_version(package: Path | None = None) -> str:
    """A hash of the package's source: a changed replay must not go on from old results."""
    package = package or Path(ontheclock.__file__).parent
    found = hashlib.sha256()
    for file in sorted(package.rglob("*.py")):
        found.update(f"{file.relative_to(package).as_posix()}\0".encode())
        found.update(hashlib.sha256(file.read_bytes()).digest())
    return found.hexdigest()[:16]


PATH_SETTINGS = (
    "seasons",
    "projections",
    "weekly_stats",
    "nflverse",
    "models",
    "corpus",
    "adp_book",
    "week_points",
)


def settings_of(args: argparse.Namespace) -> dict[str, Any]:
    """Everything that changes a league's result, the code and the inputs' contents
    included: results made with others must not be mixed."""
    keys = ("season", "part", "any_draft_date", "runs", "leg_offset", "waiver_floor", "max_moves")
    out: dict[str, Any] = {k: None if (v := getattr(args, k)) is None else str(v) for k in keys}
    for key in PATH_SETTINGS:
        path = getattr(args, key)
        out[key] = None if path is None else digest(path)
    out["code"] = code_version()
    return out


def read_results(path: Path) -> dict[str, dict[str, Any]]:
    """Finished leagues by hash; a line cut off by a stopped run is played again."""
    out: dict[str, dict[str, Any]] = {}
    if path.is_file():
        with path.open(encoding="utf-8") as fh:
            for line in fh:
                try:
                    row = json.loads(line)
                    out[row["league"]] = row
                except (ValueError, KeyError, TypeError):
                    continue
    return out


def open_work(args: argparse.Namespace) -> Path:
    args.work.mkdir(parents=True, exist_ok=True)
    settings = args.work / "settings.json"
    wanted = settings_of(args)
    if settings.is_file():
        if json.loads(settings.read_text()) != wanted:
            raise SystemExit(f"{args.work} holds a run with other settings: use a new folder")
    else:
        settings.write_text(json.dumps(wanted, indent=1))
    results: Path = args.work / "leagues.jsonl"
    # End a torn last line so the next result starts on its own.
    if results.is_file() and results.stat().st_size:
        with results.open("rb+") as fh:
            fh.seek(-1, 2)
            if fh.read(1) != b"\n":
                fh.write(b"\n")
    return results


def check_args(args: argparse.Namespace) -> None:
    """Refuse what can't be run, before anything is read or written."""
    # Before anything is read: docs/IN_SEASON_TEST_2026.md allows one look.
    if args.season in ONE_LOOK_SEASONS:
        raise SystemExit(f"{args.season} is kept for its one look: nothing is compared on it yet")
    if not 1 <= args.workers <= MAX_WORKERS:
        raise SystemExit(f"--workers must be in 1..{MAX_WORKERS}")
    if args.max_leagues is not None and args.max_leagues < 1:
        raise SystemExit("--max-leagues must be at least 1")
    if args.time_budget_min is not None and not args.time_budget_min > 0:
        raise SystemExit("--time-budget-min must be above 0")
    if args.part != "tune":
        if not args.open_held_out:
            raise SystemExit("--part test reads held-out leagues: add --open-held-out")
        print(HELD_OUT_WARNING, file=sys.stderr)


def print_report(
    args: argparse.Namespace, rows: list[dict[str, Any]], wanted: int, left: Counter[str]
) -> None:
    """Print the numbers of the leagues played (and write them to ``--out``); ``wanted``:
    how many were chosen."""
    for row in rows:
        if "left_out" in row:
            left[row["left_out"]] += 1
    leagues = [row for row in rows if "left_out" not in row]
    unplayed = wanted - len(rows)
    print(f"Left out: {dict(sorted(left.items()))}")
    if unplayed:
        print(f"STOPPED EARLY: {unplayed} leagues not played yet (run again to go on).")
    if not leagues:
        raise SystemExit("no league could be played")
    found = whole_report.report(leagues)
    if args.out is not None:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(json.dumps({**found, "not_played": unplayed}, indent=1))
    print(whole_report.format_report(found))


def run(args: argparse.Namespace) -> int:
    check_args(args)
    results = open_work(args)
    start = time.monotonic()
    data = season_data(args)
    first_game, _ = kickoff(args.nflverse, args.season)
    jobs, left = select(args, data.book, first_game)
    if not jobs:
        raise SystemExit(f"no league to play; left out: {dict(left)}")
    done = read_results(results)
    todo = [job for job in jobs if job[0] not in done]
    print(f"{len(jobs)} leagues, {len(jobs) - len(todo)} already played", file=sys.stderr)
    data.players()  # built once here, not in every worker

    def out_of_time() -> bool:
        budget = args.time_budget_min
        return budget is not None and time.monotonic() - start > budget * 60

    worker: Worker | None = None

    def here(job: tuple[str, bytes]) -> dict[str, Any]:
        nonlocal worker
        if worker is None:
            worker = make_worker(args, data)
        return worker.play(job)

    played = 0
    with results.open("a", encoding="utf-8") as out:

        def take(row: dict[str, Any]) -> None:
            nonlocal played
            out.write(json.dumps(row, separators=(",", ":")) + "\n")
            out.flush()
            done[row["league"]] = row
            played += 1
            if played % 25 == 0 or played == len(todo):
                seconds = time.monotonic() - start
                print(f"  {played}/{len(todo)} leagues ({seconds:.0f} s)", file=sys.stderr)

        run_jobs(
            todo,
            take,
            here=here,
            # One worker plays here: no second copy of the data.
            workers=0 if args.workers == 1 else args.workers,
            there=_in_worker,
            initializer=_start,
            initargs=(args, data),
            wait_s=LEAGUE_TIMEOUT_S,
            stuck=lambda: RuntimeError(f"a league took over {LEAGUE_TIMEOUT_S:.0f} s"),
            out_of_time=out_of_time,
        )
    print_report(args, [done[h] for h, _ in jobs if h in done], len(jobs), left)
    seconds = time.monotonic() - start
    print(f"\n{played} leagues played in {seconds:.0f} s, reading the files included")
    if played:
        print(f"100 leagues take about {100 * seconds / played:.0f} s at this rate")
    return 0
