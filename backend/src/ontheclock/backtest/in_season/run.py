"""The run: three stages over the leagues, each saved league by league, and one report
once all of them are done. ``--open-seal`` is the one look at the sealed leagues, so it
refuses anything that could spend it on a wrong or a broken run."""

from __future__ import annotations

import hashlib
import json
import logging
import shutil
import subprocess
from collections.abc import Callable, Iterator
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

import ontheclock
from ontheclock.backtest.in_season import jobs, props, report
from ontheclock.backtest.in_season.checks import data_checks
from ontheclock.backtest.in_season.inputs import Paths, Season, fingerprint, leagues, load, sha256
from ontheclock.backtest.in_season.rows import Rows
from ontheclock.inseason.seasons import LeagueSeason
from ontheclock.sealed import ONE_LOOK_SEASONS
from ontheclock.trades.finder_backtest import decisions, regular_weeks, usable
from ontheclock.waivers.backtest import WaiverBacktestConfig, _left_out
from ontheclock.waivers.checks import leg_offset_check
from ontheclock.waivers.cli import _StatsCache
from ontheclock.workers import run_jobs

log = logging.getLogger(__name__)

WAIVER_LEAGUES = 1000
"""Questions 1 and 5: the first this many usable leagues by hash."""
LEG_CHECK_LEAGUES = 500
REHEARSAL_LEAGUES = 20
REHEARSAL_SEASON = "2025"
MAX_WORKERS = 3
LEAGUE_WAIT_S = 900.0
"""One league taking longer than this means a worker is stuck."""
MIN_COMMIT = 12
"""Fewest characters of a commit id that ``--freeze`` takes."""
REPORT = "report.txt"
PROPS_REPORT = "props.txt"
"""Question 6, written after the other five so that it can't hold them up."""


@dataclass(frozen=True)
class PropsPaths:
    quotes: Path
    projections: Path
    """Sleeper's weekly projections, ``<year>-wNN.json``."""
    frozen: Path
    weeks: str
    """The weeks counted, named before any price file is opened."""


@dataclass(frozen=True)
class Options:
    paths: Paths
    year: str
    out: Path
    workers: int = MAX_WORKERS
    open_seal: bool = False
    freeze: str | None = None
    rehearsal: Paths | None = None
    """2025's leagues and projections, replayed before the seal is opened."""
    limit: int | None = None
    """At most this many leagues a stage (the rehearsal)."""
    props: PropsPaths | None = None
    rehearsal_props: PropsPaths | None = None
    only_props: bool = False
    """Question 6 alone: for when it was not ready for the one run."""


# ---------------------------------------------------------------- the workers

_state: tuple[Season, _StatsCache] | None = None


def _start(season: Season) -> None:
    global _state
    _state = season, _StatsCache(season.weekly, season.preseason)


def _ready() -> tuple[Season, _StatsCache]:
    if _state is None:
        raise RuntimeError("the worker was not started")
    return _state


def _waivers(job: tuple[LeagueSeason, int, bool]) -> tuple[str, dict[str, Any]]:
    league, leg_offset, sealed = job
    season, stats = _ready()
    row = jobs.waiver_rows(league, season, stats, leg_offset, sealed=sealed)
    return league.league_hash, row


def _ideas(league: LeagueSeason) -> tuple[str, dict[str, Any]]:
    season, stats = _ready()
    return league.league_hash, jobs.idea_rows(league, season, stats)


def _trades(league: LeagueSeason) -> tuple[str, dict[str, Any]]:
    season, stats = _ready()
    return league.league_hash, jobs.trade_rows(league, season, stats)


def _stage[J](
    rows: Rows,
    name: str,
    pending: Callable[[set[str]], Iterator[J]],
    work: Callable[[J], tuple[str, dict[str, Any]]],
    season: Season,
    workers: int,
    start: Callable[..., None] | None = None,
    state: tuple[Any, ...] | None = None,
) -> None:
    if rows.finished:
        return
    saved = rows.saved()
    done = [len(saved)]

    def take(result: tuple[str, dict[str, Any]]) -> None:
        rows.add(*result)
        done[0] += 1
        if done[0] % 100 == 0:
            log.warning("%s: %d leagues done", name, done[0])

    start = start or _start
    state = state or (season,)
    if not workers:
        start(*state)
    run_jobs(
        pending(saved),
        take,
        here=work,
        workers=workers,
        initializer=start,
        initargs=state,
        wait_s=LEAGUE_WAIT_S,
        stuck=lambda: RuntimeError(f"a league took over {LEAGUE_WAIT_S:.0f} s: stuck"),
    )
    rows.finish()


_priced: props.Inputs | None = None


def _start_props(season: Season, data: props.Inputs) -> None:
    global _priced
    _priced = data
    _start(season)


def _props(league: LeagueSeason) -> tuple[str, dict[str, Any]]:
    _, stats = _ready()
    if _priced is None:
        raise RuntimeError("the worker was not started")
    return league.league_hash, props.league_rows(league, _priced, stats)


# ------------------------------------------------------------------ the stages


def _waiver_choice(options: Options) -> tuple[set[str], int]:
    """The leagues of questions 1 and 5, and which week a waiver run comes before."""
    config = WaiverBacktestConfig()
    found: list[str] = []
    claims = same = later = 0
    checked = 0
    for league in leagues(options.paths, options.year, sealed=options.open_seal):
        if _left_out(league, config) is not None:
            continue
        found.append(league.league_hash)
        if checked < LEG_CHECK_LEAGUES:
            legs = leg_offset_check([league])
            claims += legs.claims
            same += legs.same_week
            later += legs.next_week
            checked += 1
    keep = WAIVER_LEAGUES if options.limit is None else options.limit
    return set(sorted(found)[:keep]), 0 if same >= later else 1


def _limited[J](found: Iterator[J], limit: int | None) -> Iterator[J]:
    for i, item in enumerate(found):
        if limit is not None and i >= limit:
            return
        yield item


def _rows(folder: Path) -> tuple[Rows, Rows, Rows]:
    waivers, ideas, trades = (Rows(folder, n) for n in ("waivers", "ideas", "trades"))
    return waivers, ideas, trades


def stages(options: Options, season: Season) -> str:
    """Every stage, then the report's text."""
    options.out.mkdir(parents=True, exist_ok=True)
    paths, year, sealed = options.paths, options.year, options.open_seal
    waivers, ideas, trades = _rows(options.out)

    def waiver_jobs(saved: set[str]) -> Iterator[tuple[LeagueSeason, int, bool]]:
        chosen, leg_offset = _waiver_choice(options)
        for league in leagues(paths, year, sealed=sealed):
            if league.league_hash in chosen - saved:
                yield league, leg_offset, sealed

    def idea_jobs(saved: set[str]) -> Iterator[LeagueSeason]:
        found = (
            s
            for s in leagues(paths, year, sealed=sealed)
            if usable(s, year) and decisions(s.league_hash, regular_weeks(s))
        )
        return (s for s in _limited(found, options.limit) if s.league_hash not in saved)

    def trade_jobs(saved: set[str]) -> Iterator[LeagueSeason]:
        found = (
            s
            for s in leagues(paths, year, sealed=sealed)
            if not s.best_ball and any(t.type == "trade" for w in s.weeks for t in w.transactions)
        )
        return (s for s in _limited(found, options.limit) if s.league_hash not in saved)

    _stage(waivers, "waivers", waiver_jobs, _waivers, season, options.workers)
    _stage(ideas, "trade ideas", idea_jobs, _ideas, season, options.workers)
    _stage(trades, "trades", trade_jobs, _trades, season, options.workers)
    for rows in (waivers, ideas, trades):
        if not any(row.get(jobs.VERDICT) for row in rows.read()):
            raise SystemExit(
                f"no {year} league gave the {rows.path.stem} stage anything: no report"
            )
    part = "sealed part" if sealed else "tune part"
    header = [f"In-season test, {year}, {part} (docs/IN_SEASON_TEST_2026.md)"]
    header.append(f"SHA-256 of the {year} preseason projections: {sha256(paths.projections)}")
    if options.freeze:
        header.append(f"code frozen at {options.freeze}")
    return report.text(
        list(waivers.read()), list(ideas.read()), list(trades.read()), header=header, sealed=sealed
    )


def _given(options: Options) -> PropsPaths:
    if options.props is None:
        raise SystemExit("question 6 needs --props")
    return options.props


def props_stage(options: Options, season: Season) -> str:
    """Question 6's stage and text, saved beside the others'."""
    options.out.mkdir(parents=True, exist_ok=True)
    found = _given(options)
    data = props.load_inputs(
        options.paths,
        options.year,
        season.reports,
        props=found.quotes,
        projections=found.projections,
        frozen=found.frozen,
        weeks=found.weeks,
    )
    rows = Rows(options.out, "props")

    def pending(saved: set[str]) -> Iterator[LeagueSeason]:
        usable_ = (
            s
            for s in leagues(options.paths, options.year, sealed=options.open_seal)
            if props.usable(s)
        )
        return (s for s in _limited(usable_, options.limit) if s.league_hash not in saved)

    _stage(rows, "props", pending, _props, season, options.workers, _start_props, (season, data))
    return props.text(list(rows.read()), data.weeks, sealed=options.open_seal)


# ------------------------------------------------------------------ the guard


def _git(repository: Path, *args: str) -> str:
    git = shutil.which("git")
    if git is None:
        raise SystemExit("--open-seal needs git, to check what code is running")
    done = subprocess.run(  # noqa: S603 - fixed arguments, no shell
        [git, "-C", str(repository), *args], capture_output=True, text=True, timeout=60
    )
    if done.returncode:
        raise SystemExit(f"--open-seal: git {args[0]} failed where this code is installed")
    return done.stdout.strip()


def check_frozen(freeze: str, code: Path | None = None) -> str:
    """The running code's commit, which must be ``freeze`` with nothing changed."""
    code = code or Path(__file__).parent
    root = Path(_git(code, "rev-parse", "--show-toplevel"))
    head = _git(root, "rev-parse", "HEAD")
    if len(freeze) < MIN_COMMIT or not head.startswith(freeze.lower()):
        raise SystemExit(f"--freeze {freeze}: the running code is at {head}")
    changed = _git(root, "status", "--porcelain", "--untracked-files=no")
    added = _git(root, "ls-files", "--others", "--exclude-standard", "--", "backend/src")
    if changed or added:
        raise SystemExit("--open-seal: the code has local changes")
    return head


def code_hash() -> str:
    """One hash of this package as it is on disk, committed or not."""
    root = Path(ontheclock.__file__).parent
    digest = hashlib.sha256()
    for path in sorted(p for p in root.rglob("*") if p.suffix in (".py", ".json")):
        digest.update(f"{path.relative_to(root).as_posix()}:{sha256(path)};".encode())
    return digest.hexdigest()


def _props_manifest(options: Options) -> dict[str, object]:
    found = _given(options)
    return props.manifest(found.quotes, found.projections, found.frozen, found.weeks)


def _same_run(
    options: Options,
    commit: str | None,
    name: str = "run.json",
    more: dict[str, object] | None = None,
) -> None:
    """Saved rows are only gone on from by the same run over the same files."""
    manifest = {
        "season": options.year,
        "open_seal": options.open_seal,
        "commit": commit,
        "code": code_hash(),
        "limit": options.limit,
        "inputs": fingerprint(options.paths) if more is None else more,
    }
    path = options.out / name
    wanted = json.loads(json.dumps(manifest))
    if path.is_file():
        if json.loads(path.read_text("utf-8")) != wanted:
            raise SystemExit(
                f"{options.out} holds rows of another run (other code, season or files): "
                "use a new --out"
            )
        return
    options.out.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(manifest, indent=1), "utf-8")


def rehearse(options: Options) -> None:
    """A few 2025 tune leagues through every stage, so a missing file or a crash shows
    before anything sealed is read. Nothing of it is kept or printed."""
    if options.rehearsal is None:
        raise SystemExit("--open-seal needs --rehearsal-seasons and --rehearsal-projections")
    folder = options.out / "rehearsal"
    shutil.rmtree(folder, ignore_errors=True)
    practice = Options(
        options.rehearsal,
        REHEARSAL_SEASON,
        folder,
        workers=options.workers,
        limit=REHEARSAL_LEAGUES,
    )
    season = load(practice.paths, practice.year)
    if options.props is not None:
        if options.rehearsal_props is None:
            raise SystemExit("--open-seal with --props needs --rehearsal-props")
        priced = replace(practice, props=options.rehearsal_props)
        text = "question 6's rehearsal failed; run without --props and give it --only-props later"
        try:
            props_stage(priced, season)
        except SystemExit as exc:
            raise SystemExit(f"{text}: {exc}") from exc
    if options.only_props:
        shutil.rmtree(folder)
        return
    stages(practice, season)
    for rows in _rows(folder):
        found = list(rows.read())
        if len(found) < REHEARSAL_LEAGUES or not any(row.get(jobs.VERDICT) for row in found):
            raise SystemExit(
                f"the rehearsal's {rows.path.stem} stage played {len(found)} leagues of "
                f"{REHEARSAL_LEAGUES} with something in them: nothing sealed was read"
            )
    shutil.rmtree(folder)


def run(options: Options) -> str:
    """The text to print. The reports are also written into ``--out``."""
    shut = options.year in ONE_LOOK_SEASONS
    commit = None
    if options.only_props and options.props is None:
        raise SystemExit("--only-props needs --props")
    if options.open_seal:
        if not shut:
            raise SystemExit(f"--open-seal is only for the one look at {sorted(ONE_LOOK_SEASONS)}")
        if options.freeze is None:
            raise SystemExit("--open-seal needs --freeze <commit>")
        # A run that wrote the five and died in question 6 goes on; nothing else does.
        unfinished = options.props is not None and not (options.out / PROPS_REPORT).exists()
        if (options.out / PROPS_REPORT).exists() or (
            (options.out / REPORT).exists() and not unfinished
        ):
            raise SystemExit(f"{options.out} already holds a report: the seal is opened once")
        if options.limit is not None:
            raise SystemExit("--open-seal reads every sealed league it needs: no limit")
        commit = check_frozen(options.freeze)
    season = load(options.paths, options.year)
    if shut and not options.open_seal:
        return data_checks(options.paths, season)
    if options.open_seal:
        rehearse(options)
    _same_run(options, commit)
    printed = ""
    if not options.only_props:
        printed = stages(options, season)
        (options.out / REPORT).write_text(printed, "utf-8")
    if options.props is not None:
        _same_run(options, commit, "run-props.json", _props_manifest(options))
        sixth = props_stage(options, season)
        (options.out / PROPS_REPORT).write_text(sixth, "utf-8")
        printed = f"{printed}\n{sixth}" if printed else sixth
    return printed
