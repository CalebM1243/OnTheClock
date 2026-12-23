"""The run: three stages over the leagues, each saved league by league, and one report
once all of them are done. ``--open-seal`` is the one look at the sealed leagues, so it
refuses anything that could spend it on a wrong or a broken run."""

from __future__ import annotations

import hashlib
import json
import logging
import os
import shutil
import subprocess
import tempfile
from collections import Counter
from collections.abc import Callable, Iterator
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

import ontheclock
from ontheclock.backtest.in_season import jobs, props, report
from ontheclock.backtest.in_season.checks import data_checks
from ontheclock.backtest.in_season.inputs import Paths, Season, fingerprint, leagues, load, sha256
from ontheclock.backtest.in_season.rows import FAILED, Rows, compare, failure
from ontheclock.backtest.in_season.version import espn_package, espn_replay, sunday_props
from ontheclock.backtest.in_season.version import inputs as version_inputs
from ontheclock.backtest.in_season.version import league as version_league
from ontheclock.backtest.in_season.version import report as version_report
from ontheclock.backtest.scoring import league_scoring
from ontheclock.inseason.seasons import LeagueSeason
from ontheclock.sealed import ONE_LOOK_SEASONS
from ontheclock.trades.finder_backtest import decisions, regular_weeks, usable
from ontheclock.waivers.backtest import WaiverBacktestConfig, _left_out
from ontheclock.waivers.checks import leg_offset_check
from ontheclock.waivers.cli import _StatsCache
from ontheclock.waivers.stats import SeasonStats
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
VERSION_REPORT = "question7.txt"
SUNDAY_REPORT = "sunday-props.txt"
"""Question 7, written last for the same reason."""
ESPN_REPORT = "espn-package.txt"
"""Issue #795's row, written after all of them."""
VERSION_LEAGUES = 1000
"""Question 7: the first this many leagues by hash that its replay can run."""
MAX_FAILED_SHARE = 0.01
"""A stage stops when more than this share of its leagues raised an error."""
JUDGE_FROM = 200
"""...judged from this many leagues tried on, and again at the stage's end."""
FATAL = (MemoryError, FileNotFoundError)
"""Errors that stop the run at once, however few leagues they come from."""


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
    version: version_inputs.VersionPaths | None = None
    """Question 7's files."""
    rehearsal_version: version_inputs.VersionPaths | None = None
    only_version: bool = False
    """Question 7 alone, likewise."""
    strict: bool = False
    """Any league that raises an error stops the stage (the rehearsal)."""
    smoke: bool = False
    """``--smoke``: every stage over the open part, only to count the errors."""
    repeat_of: Path | None = None
    """``--repeat-of``: the ``--out`` of a run that stopped on failed leagues, of which
    this is the repeat (docs/IN_SEASON_TEST_2026.md)."""


SMOKE_ENV = "ONTHECLOCK_IN_SEASON_SMOKE"
"""Set while ``--smoke`` runs; every worker, forked or spawned, reads it when it starts."""


def _quiet() -> None:
    """In a worker of a ``--smoke`` run, no log line is ever written: an error's message
    can hold a number. (``logging.disable`` of the parent is not inherited by a worker
    that was spawned, as they are on Windows.)"""
    if os.environ.get(SMOKE_ENV):
        logging.disable(logging.CRITICAL)


def _modes(options: Options) -> dict[str, bool]:
    return {"strict": options.strict, "smoke": options.smoke}


class TooManyFailures(SystemExit):
    """A stage's leagues failed too often for its numbers to be trusted."""


# ---------------------------------------------------------------- the workers

_state: tuple[Season, _StatsCache] | None = None


def _start(season: Season) -> None:
    _quiet()
    global _state
    _state = season, _StatsCache(season.weekly, season.preseason)


def _ready() -> tuple[Season, _StatsCache]:
    if _state is None:
        raise RuntimeError("the worker was not started")
    return _state


def _result(league_hash: str, call: Callable[[], dict[str, Any]]) -> tuple[str, dict[str, Any]]:
    """One league's row. A league that raises an error gives a saved failure instead
    (type and place, never the message) and is left out of its stage; ``FATAL`` errors
    still stop the run."""
    try:
        return league_hash, call()
    except FATAL:
        raise
    except Exception as exc:
        return league_hash, failure(exc)


def _waivers(job: tuple[LeagueSeason, int, bool]) -> tuple[str, dict[str, Any]]:
    league, leg_offset, sealed = job
    season, stats = _ready()
    return _result(
        league.league_hash,
        lambda: jobs.waiver_rows(league, season, stats, leg_offset, sealed=sealed),
    )


def _ideas(league: LeagueSeason) -> tuple[str, dict[str, Any]]:
    season, stats = _ready()
    return _result(league.league_hash, lambda: jobs.idea_rows(league, season, stats))


def _trades(league: LeagueSeason) -> tuple[str, dict[str, Any]]:
    season, stats = _ready()
    return _result(league.league_hash, lambda: jobs.trade_rows(league, season, stats))


def _failed_text(rows: Rows) -> str:
    found = Counter(f"{f['type']} at {f['at']}" for f in rows.failures())
    return ", ".join(f"{what} ({n})" for what, n in sorted(found.items()))


def _judge(name: str, rows: Rows, failed: int, tried: int, *, strict: bool, end: bool) -> None:
    """Stop the stage if a league failed in strict mode, or more than 1% did (from the
    200th league tried on, and at the end). Nothing is printed or written after."""
    if not failed:
        return
    if not strict and ((tried < JUDGE_FROM and not end) or failed / tried <= MAX_FAILED_SHARE):
        return
    why = "a league failed" if strict else f"{failed} of {tried} leagues failed (over 1%)"
    raise TooManyFailures(f"{name}: {why}: {_failed_text(rows)}; no verdict printed")


def _stage[J](
    rows: Rows,
    name: str,
    pending: Callable[[set[str]], Iterator[J]],
    work: Callable[[J], tuple[str, dict[str, Any]]],
    season: Season,
    workers: int,
    start: Callable[..., None] | None = None,
    state: tuple[Any, ...] | None = None,
    *,
    strict: bool = False,
    smoke: bool = False,
) -> None:
    """``smoke``: never stop a stage, so that every error is counted."""
    if rows.finished:
        return
    saved = rows.saved()
    done = [len(saved)]
    failed = [len(rows.failures())]

    def take(result: tuple[str, dict[str, Any]]) -> None:
        rows.add(*result)
        done[0] += 1
        failed[0] += FAILED in result[1]
        if not smoke:
            _judge(name, rows, failed[0], done[0], strict=strict, end=False)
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
    if not smoke:
        _judge(name, rows, failed[0], done[0], strict=strict, end=True)
    rows.finish()


_STOP_STEMS = (
    ("waivers", "waivers"),
    ("trade ideas", "ideas"),
    ("trades", "trades"),
    ("question 6", "props"),
    ("question 7", "version"),
    ("#731's row", "sunday"),
    ("#795's counts", "espn-counts"),
    ("#795's row", "espn"),
)


def repeat_lines(options: Options, *stems: str) -> list[str]:
    """For a run that repeats a stopped one: every stop of the first run (stage, leagues
    failed, error types and places) and, by program, how many rows of the leagues that
    worked in both runs are the same. Only counts and error kinds, never a row."""
    first = options.repeat_of
    if first is None:
        return []
    lines = []
    for label, stem in _STOP_STEMS:
        if stem not in stems:
            continue
        before, now = Rows(first, stem), Rows(options.out, stem)
        stops = before.failures()
        if stops:
            lines.append(
                f"first run {first.name}, {label}: {len(stops)} of {len(before.saved())} "
                f"leagues failed: {_failed_text(before)}"
            )
        same, differ = compare(before, now)
        lines.append(f"repeat of {first.name}, {label}: {same} rows the same, {differ} differ")
        if differ:
            lines.append(f"  {label}: SOME ROWS DIFFER from the first run: the reason goes in #247")
    return lines


def _failed_line(label: str, rows: Rows) -> str:
    """For a stage's report: how many leagues raised an error and were left out."""
    return f"{label}: {len(rows.failures())} of {len(rows.saved())} leagues failed"


def _with_failures(text: str, *stages: tuple[str, Rows], repeat: list[str] | None = None) -> str:
    """``text`` under a line for each stage that had failures (none: as it was), and the
    lines of a repeated run."""
    lines = [_failed_line(label, rows) for label, rows in stages if rows.failures()]
    lines += repeat or []
    return "".join(f"{line}\n" for line in lines) + text


_priced: props.Inputs | None = None


def _start_props(season: Season, data: props.Inputs) -> None:
    _quiet()
    global _priced
    _priced = data
    _start(season)


def _props(league: LeagueSeason) -> tuple[str, dict[str, Any]]:
    _, stats = _ready()
    if _priced is None:
        raise RuntimeError("the worker was not started")
    priced = _priced
    return _result(league.league_hash, lambda: props.league_rows(league, priced, stats))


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


def _main_stages(options: Options, season: Season) -> list[tuple[Rows, Callable[[], None]]]:
    """Questions 1 to 5's three stages, each as the rows it fills and a call that runs it."""
    options.out.mkdir(parents=True, exist_ok=True)
    paths, year, sealed = options.paths, options.year, options.open_seal
    waivers, ideas, trades = _rows(options.out)
    strict, smoke = options.strict, options.smoke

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

    workers = options.workers
    return [
        (waivers, lambda: _stage(waivers, "waivers", waiver_jobs, _waivers, season, workers,
                                 strict=strict, smoke=smoke)),
        (ideas, lambda: _stage(ideas, "trade ideas", idea_jobs, _ideas, season, workers,
                               strict=strict, smoke=smoke)),
        (trades, lambda: _stage(trades, "trades", trade_jobs, _trades, season, workers,
                                strict=strict, smoke=smoke)),
    ]  # fmt: skip


def stages(options: Options, season: Season) -> str:
    """Every stage, then the report's text."""
    paths, year, sealed = options.paths, options.year, options.open_seal
    waivers, ideas, trades = _rows(options.out)
    for _, call in _main_stages(options, season):
        call()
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
    header.append(
        "leagues left out after an error (type and place in the rows): "
        + ", ".join(
            f"{name} {len(rows.failures())} of {len(rows.saved())}"
            for name, rows in (("waivers", waivers), ("trade ideas", ideas), ("trades", trades))
        )
    )
    header.extend(repeat_lines(options, "waivers", "ideas", "trades"))
    return report.text(
        list(waivers.read()), list(ideas.read()), list(trades.read()), header=header, sealed=sealed
    )


def _given(options: Options) -> PropsPaths:
    if options.props is None:
        raise SystemExit("question 6 needs --props")
    return options.props


def _props_inputs(options: Options, season: Season) -> props.Inputs:
    found = _given(options)
    return props.load_inputs(
        options.paths,
        options.year,
        season.reports,
        props=found.quotes,
        projections=found.projections,
        frozen=found.frozen,
        weeks=found.weeks,
    )


def _props_rows(options: Options, season: Season) -> tuple[Rows, props.Inputs]:
    """Question 6's stage: its rows, saved beside the others', and its inputs."""
    options.out.mkdir(parents=True, exist_ok=True)
    data = _props_inputs(options, season)
    rows = Rows(options.out, "props")

    def pending(saved: set[str]) -> Iterator[LeagueSeason]:
        usable_ = (
            s
            for s in leagues(options.paths, options.year, sealed=options.open_seal)
            if props.usable(s)
        )
        return (s for s in _limited(usable_, options.limit) if s.league_hash not in saved)

    _stage(
        rows, "props", pending, _props, season, options.workers, _start_props, (season, data),
        **_modes(options),
    )  # fmt: skip
    return rows, data


def props_stage(options: Options, season: Season) -> str:
    """Question 6's stage and text."""
    rows, data = _props_rows(options, season)
    text = props.text(list(rows.read()), data.weeks, sealed=options.open_seal)
    return _with_failures(text, ("question 6", rows), repeat=repeat_lines(options, "props"))


_dealt: tuple[version_league.Season, version_league.Scorings] | None = None


def _start_version(season: version_league.Season) -> None:
    _quiet()
    global _dealt
    _dealt = season, version_league.Scorings(season)


def _version(league: LeagueSeason) -> tuple[str, dict[str, Any]]:
    if _dealt is None:
        raise RuntimeError("the worker was not started")
    dealt = _dealt
    return _result(league.league_hash, lambda: version_league.league_rows(league, *dealt))


_row_dealt: tuple[version_league.Season, version_league.Scorings, props.Inputs] | None = None


def _start_sunday(season: version_league.Season, data: props.Inputs) -> None:
    _quiet()
    global _row_dealt
    _row_dealt = season, version_league.Scorings(season), data


def _sunday(league: LeagueSeason) -> tuple[str, dict[str, Any]]:
    if _row_dealt is None:
        raise RuntimeError("the worker was not started")
    season, scorings, data = _row_dealt
    return _result(
        league.league_hash,
        lambda: sunday_props.league_rows(league, season, scorings, data),
    )


def _version_choice(options: Options, data: version_league.Season) -> set[str]:
    """The first leagues by hash that the replay can run."""
    stats = SeasonStats.build(data.weekly, data.preseason, league_scoring(1.0))
    found = [
        league.league_hash
        for league in leagues(options.paths, options.year, sealed=options.open_seal)
        if version_league.replayable(league, data, stats)
    ]
    keep = VERSION_LEAGUES if options.limit is None else options.limit
    return set(sorted(found)[:keep])


def _sunday_rows(options: Options, season: Season) -> Rows:
    """The stage of #731's row: its rows."""
    given = options.version
    if given is None or options.props is None:
        raise SystemExit("#731's row needs question 6's and question 7's files")
    options.out.mkdir(parents=True, exist_ok=True)
    data = version_inputs.load_version(options.paths, season, given)
    priced = _props_inputs(options, season)
    rows = Rows(options.out, "sunday")

    def pending(saved: set[str]) -> Iterator[LeagueSeason]:
        chosen = _version_choice(options, data) - saved
        for league in leagues(options.paths, options.year, sealed=options.open_seal):
            if league.league_hash in chosen:
                yield league

    start = (data, priced)
    _stage(
        rows, "#731's row", pending, _sunday, season, options.workers, _start_sunday, start,
        **_modes(options),
    )  # fmt: skip
    return rows


def sunday_stage(options: Options, season: Season) -> str:
    """The reported-only row of issue #731 over question 7's leagues."""
    rows = _sunday_rows(options, season)
    text = sunday_props.text(list(rows.read()), sealed=options.open_seal)
    return _with_failures(text, ("#731's row", rows), repeat=repeat_lines(options, "sunday"))


_counting: version_league.Season | None = None


def _start_counting(data: version_league.Season) -> None:
    _quiet()
    global _counting
    _counting = data


def _count(league: LeagueSeason) -> tuple[str, dict[str, Any]]:
    if _counting is None:
        raise RuntimeError("the worker was not started")
    table = _counting.table

    def counted() -> dict[str, Any]:
        row = espn_package.count_row(league, table)
        return row if row is not None else {"skipped": "not a redraft league"}

    return _result(league.league_hash, counted)


_espn_dealt: (
    tuple[version_league.Season, version_league.Scorings, espn_replay.Crowd, bool] | None
) = None


def _start_espn(season: version_league.Season, crowd: espn_replay.Crowd, own_numbers: bool) -> None:
    _quiet()
    global _espn_dealt
    _espn_dealt = season, version_league.Scorings(season), crowd, own_numbers


def _espn(league: LeagueSeason) -> tuple[str, dict[str, Any]]:
    if _espn_dealt is None:
        raise RuntimeError("the worker was not started")
    season, scorings, crowd, own_numbers = _espn_dealt
    return _result(
        league.league_hash,
        lambda: espn_package.league_rows(league, season, scorings, crowd, own_numbers=own_numbers),
    )


def _counts_of(rows: Rows) -> Iterator[dict[str, Any]]:
    """Every counted league's row, one at a time and in no order."""
    if not rows.path.is_file():
        return
    with rows.path.open(encoding="utf-8") as handle:
        for line in handle:
            row = json.loads(line)
            if "skipped" not in row and FAILED not in row:
                yield row


def _espn_rows(options: Options, season: Season) -> tuple[Rows, Rows]:
    """The stages of issue #795's row: first every redraft league of the season is
    counted (who holds whom, who adds whom), then question 7's leagues that fit ESPN's
    league are replayed. Their rows."""
    given = options.version
    if given is None:
        raise SystemExit("#795's row needs question 7's files")
    options.out.mkdir(parents=True, exist_ok=True)
    data = version_inputs.load_version(options.paths, season, given)
    counts = Rows(options.out, "espn-counts")
    sealed = options.open_seal

    def counted(saved: set[str]) -> Iterator[LeagueSeason]:
        found = (
            s
            for s in leagues(options.paths, options.year, sealed=sealed)
            if version_league.unfit(s, options.year) is None
        )
        return (s for s in found if s.league_hash not in saved)

    _stage(
        counts, "#795's counts", counted, _count, season, options.workers, _start_counting, (data,),
        **_modes(options),
    )  # fmt: skip
    crowd = espn_replay.Crowd(lambda: _counts_of(counts), data.table.ids)
    rows = Rows(options.out, "espn")

    def pending(saved: set[str]) -> Iterator[LeagueSeason]:
        chosen = _version_choice(options, data) - saved
        for league in leagues(options.paths, options.year, sealed=sealed):
            if league.league_hash in chosen and espn_replay.fits(league):
                yield league

    _stage(
        rows, "#795's row", pending, _espn, season, options.workers, _start_espn,
        (data, crowd, given.own_numbers), **_modes(options),
    )  # fmt: skip
    return counts, rows


def espn_stage(options: Options, season: Season) -> str:
    """The reported-only row of issue #795."""
    given = options.version
    if given is None:
        raise SystemExit("#795's row needs question 7's files")
    counts, rows = _espn_rows(options, season)
    text = espn_package.text(
        list(rows.read()), sealed=options.open_seal, own_numbers=given.own_numbers
    )
    return _with_failures(
        text,
        ("#795's counts", counts),
        ("#795's row", rows),
        repeat=repeat_lines(options, "espn-counts", "espn"),
    )


def _espn_row(options: Options, commit: str | None, season: Season) -> str:
    """#795's row. It decides nothing, so its failure never stops a run."""
    assert options.version is not None  # noqa: S101 - checked by the caller
    try:
        _load_version(options, season)  # a broken file is found before the manifest
        _same_run(
            options,
            commit,
            "run-espn.json",
            version_inputs.manifest(options.version),
            (Rows(options.out, "espn-counts"), Rows(options.out, "espn")),
        )
        row = espn_stage(options, season)
    except (Exception, SystemExit) as exc:
        log.exception("#795's row failed")
        return (
            f"Reported only (#795): DID NOT RUN: {exc}. Give question 7's files later with the"
            " same --out; the questions stand.\n"
        )
    (options.out / ESPN_REPORT).write_text(row, "utf-8")
    return row


def _sunday_row(options: Options, commit: str | None, season: Season) -> str:
    """#731's row. It decides nothing, so its failure never stops a run."""
    assert options.version is not None  # noqa: S101 - checked by the caller
    try:
        _load_version(options, season)
        _props_inputs(options, season)
        more = version_inputs.manifest(options.version) | _props_manifest(options)
        _same_run(options, commit, "run-sunday.json", more, (Rows(options.out, "sunday"),))
        row = sunday_stage(options, season)
    except (Exception, SystemExit) as exc:
        log.exception("#731's row failed")
        return (
            f"Reported only (#731): DID NOT RUN: {exc}. Give both sets of files later with the"
            " same --out; the questions stand.\n"
        )
    (options.out / SUNDAY_REPORT).write_text(row, "utf-8")
    return row


def _version_rows(options: Options, season: Season) -> Rows:
    """Question 7's stage: its rows, saved beside the others'."""
    given = options.version
    if given is None:
        raise SystemExit("question 7 needs --weekly-projections, --lines and --forecast")
    options.out.mkdir(parents=True, exist_ok=True)
    data = version_inputs.load_version(options.paths, season, given)
    rows = Rows(options.out, "version")

    def pending(saved: set[str]) -> Iterator[LeagueSeason]:
        chosen = _version_choice(options, data) - saved
        for league in leagues(options.paths, options.year, sealed=options.open_seal):
            if league.league_hash in chosen:
                yield league

    _stage(
        rows, "question 7", pending, _version, season, options.workers, _start_version, (data,),
        **_modes(options),
    )  # fmt: skip
    return rows


def version_stage(options: Options, season: Season) -> str:
    """Question 7's stage and text."""
    given = options.version
    if given is None:
        raise SystemExit("question 7 needs --weekly-projections, --lines and --forecast")
    rows = _version_rows(options, season)
    text = version_report.text(
        list(rows.read()), own_numbers=given.own_numbers, sealed=options.open_seal
    )
    text = _with_failures(text, ("question 7", rows), repeat=repeat_lines(options, "version"))
    return f"{text}   SHA-256 of the forecast: {sha256(given.forecast)}\n"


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


def _load_version(options: Options, season: Season) -> version_league.Season:
    given = options.version
    if given is None:
        raise SystemExit("question 7 needs --weekly-projections, --lines and --forecast")
    return version_inputs.load_version(options.paths, season, given)


def _guarded[T](what: str, load: Callable[[], T]) -> T:
    """``load()``, with an error that names which question's files it was about."""
    try:
        return load()
    except SystemExit:
        raise
    except Exception as exc:
        raise SystemExit(f"{what}: {type(exc).__name__}: {exc}") from exc


def _weeks(found: Iterator[int] | set[int]) -> str:
    weeks = sorted(found)
    return f"{weeks[0]} to {weeks[-1]} ({len(weeks)} weeks)" if weeks else "none"


def early_checks(options: Options, season: Season) -> str:
    """Every input that was given, read and checked now: before a sealed league is read,
    and in the data checks. Nothing is compared. An error stops the run."""
    lines = []
    if options.props is not None and not options.only_version:
        data = _guarded("question 6's files", lambda: _props_inputs(options, season))
        priced = {week for week, found in data.quotes.items() if found}
        lines.append(
            f"question 6's files: found; weeks named {_weeks(set(data.weeks))}; "
            f"weeks with a price {_weeks(priced)}"
        )
    if options.version is not None and not options.only_props:
        found = _guarded("question 7's files", lambda: _load_version(options, season))
        lines.append(
            f"question 7's files: found; "
            f"weekly projections of weeks {_weeks(set(found.projections))}; "
            f"lines of weeks {_weeks({w for w, _ in found.lines})}; "
            f"forecast of weeks {_weeks({w for _, w, _ in found.forecast.new})}"
        )
    return "".join(f"{line}\n" for line in lines)


def _props_manifest(options: Options) -> dict[str, object]:
    found = _given(options)
    return props.manifest(found.quotes, found.projections, found.frozen, found.weeks)


def _same_run(
    options: Options,
    commit: str | None,
    name: str = "run.json",
    more: dict[str, object] | None = None,
    stages: tuple[Rows, ...] = (),
) -> None:
    """Saved rows are only gone on from by the same run over the same files.

    ``stages``: the rows this manifest guards. A stage that saved nothing and isn't
    finished may take other files, so a broken file doesn't lock out the right one."""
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
        if json.loads(path.read_text("utf-8")) == wanted:
            return
        if not stages or any(rows.finished or rows.saved() for rows in stages):
            raise SystemExit(
                f"{options.out} holds rows of another run (other code, season or files): "
                "use a new --out"
            )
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
        strict=True,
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
    if options.version is not None:
        if options.rehearsal_version is None:
            raise SystemExit("--open-seal with question 7 needs its --rehearsal- files")
        dealt = replace(practice, version=options.rehearsal_version)
        text = (
            "question 7's rehearsal failed; run without its files and give them "
            "--only-question-7 later"
        )
        try:
            version_stage(dealt, season)
        except SystemExit as exc:
            raise SystemExit(f"{text}: {exc}") from exc
    if options.props is not None and options.version is not None:
        assert options.rehearsal_props is not None  # noqa: S101 - checked above
        row = replace(practice, props=options.rehearsal_props, version=options.rehearsal_version)
        try:
            sunday_stage(row, season)
        except (Exception, SystemExit):  # it decides nothing, so it stops nothing
            log.exception("#731's row failed its rehearsal")
    if options.version is not None and not options.only_props:
        espn = replace(practice, version=options.rehearsal_version)
        try:
            espn_stage(espn, season)
        except (Exception, SystemExit):  # it decides nothing, so it stops nothing
            log.exception("#795's row failed its rehearsal")
    if options.only_props or options.only_version:
        shutil.rmtree(folder, ignore_errors=True)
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


SMOKE_STEPS = (
    ("questions 1 and 5 (waivers)", ("waivers",)),
    ("question 2 (trade ideas)", ("ideas",)),
    ("questions 3 and 4 (trades)", ("trades",)),
    ("question 6", ("props",)),
    ("question 7", ("version",)),
    ("#731's row", ("sunday",)),
    ("#795's row", ("espn-counts", "espn")),
)
"""What ``--smoke`` runs and the rows each leaves in its folder."""


def _smoke_calls(options: Options, season: Season) -> dict[str, Callable[[], object]]:
    calls: dict[str, Callable[[], object]] = {}
    stage_calls = _main_stages(options, season)
    for (label, _), (_, call) in zip(SMOKE_STEPS[:3], stage_calls, strict=True):
        calls[label] = call
    if options.props is not None:
        calls["question 6"] = lambda: _props_rows(options, season)
    if options.version is not None:
        calls["question 7"] = lambda: _version_rows(options, season)
        calls["#795's row"] = lambda: _espn_rows(options, season)
    if options.version is not None and options.props is not None:
        calls["#731's row"] = lambda: _sunday_rows(options, season)
    return calls


def smoke(options: Options, season: Season) -> str:
    """``--smoke``: every stage over the open part of 2026, with the real run's caps, in a
    folder that is always deleted. Prints only how many leagues finished and failed for
    each stage and the type and place of each error: never a message, a number or a
    report (a message can hold a number, and nothing is compared)."""
    sealed_look = replace(options, open_seal=False)  # smoke stays on: no stage stops
    folder = Path(tempfile.mkdtemp(prefix="otc-smoke-"))
    lines = [f"Smoke run, {options.year}, open part: leagues finished and failed, errors only"]
    previous = logging.root.manager.disable
    logging.disable(logging.CRITICAL)  # messages of errors never reach a log
    os.environ[SMOKE_ENV] = "1"  # ...nor a worker's, however it was started
    try:
        calls = _smoke_calls(replace(sealed_look, out=folder), season)
        for label, stems in SMOKE_STEPS:
            if label not in calls:
                lines.append(f"{label}: not run (its files weren't given)")
                continue
            note = ""
            try:
                calls[label]()
            except (Exception, SystemExit) as exc:
                found = failure(exc)[FAILED]
                note = f"could not run: {found['type']} at {found['at']}"
            for stem in stems:
                rows = Rows(folder, stem)
                done, failed = len(list(rows.read())), len(rows.failures())
                name = "#795's counts" if stem == "espn-counts" else label
                lines.append(f"{name}: {done} leagues finished, {failed} failed")
                found = Counter(f"{f['type']} at {f['at']}" for f in rows.failures())
                lines.extend(f"  {what}: {n}" for what, n in sorted(found.items()))
                tried = done + failed
                if failed and failed / tried > MAX_FAILED_SHARE:
                    lines.append(
                        "  the real run would stop here: more than 1% of its leagues failed"
                    )
            if note:
                lines.append(f"  {note}")
    finally:
        os.environ.pop(SMOKE_ENV, None)
        logging.disable(previous)
        shutil.rmtree(folder, ignore_errors=True)
    return "\n".join(lines) + "\n"


def _check_repeat(options: Options) -> None:
    """``--repeat-of`` is for repeating a run that stopped: same season, same seal, same
    input files, and no report of the question repeated in the first folder."""
    first = options.repeat_of
    assert first is not None  # noqa: S101 - checked by the caller
    if not first.is_dir() or first.resolve() == options.out.resolve():
        raise SystemExit("--repeat-of: the folder of the stopped run, and not this run's --out")
    if options.only_props:
        report_name, manifest_name = PROPS_REPORT, "run-props.json"
        inputs_now = _props_manifest(options)
    elif options.only_version:
        given = options.version
        assert given is not None  # noqa: S101 - checked by _check_only
        report_name, manifest_name = VERSION_REPORT, "run-q7.json"
        inputs_now = version_inputs.manifest(given)
    else:
        report_name, manifest_name = REPORT, "run.json"
        inputs_now = fingerprint(options.paths)
    if (first / report_name).exists():
        raise SystemExit(
            f"--repeat-of: {first} already holds {report_name}: only a run that stopped is repeated"
        )
    path = first / manifest_name
    if not path.is_file():
        raise SystemExit(f"--repeat-of: {first} holds no {manifest_name}: not a run of this test")
    then = json.loads(path.read_text("utf-8"))
    now = json.loads(json.dumps(inputs_now))
    same = (
        then.get("season") == options.year
        and then.get("open_seal") == options.open_seal
        and then.get("inputs") == now
    )
    if not same:
        raise SystemExit(
            f"--repeat-of: {first} was another season, seal or set of input files "
            "(same leagues and inputs are the rule)"
        )


def _check_only(options: Options) -> None:
    if options.only_props and options.props is None:
        raise SystemExit("--only-props needs --props")
    if options.only_version and options.version is None:
        raise SystemExit("--only-question-7 needs question 7's files")
    if options.only_props and options.only_version:
        raise SystemExit("--only-props and --only-question-7: choose one")


def _unfinished(options: Options) -> bool:
    """A run that wrote the five and died in question 6 or 7, or ran without its
    files, goes on; nothing else does."""
    wanted = {
        PROPS_REPORT: options.props is not None and not options.only_version,
        VERSION_REPORT: options.version is not None and not options.only_props,
        SUNDAY_REPORT: options.props is not None and options.version is not None,
        ESPN_REPORT: options.version is not None and not options.only_props,
    }
    return any(want and not (options.out / name).exists() for name, want in wanted.items())


def _check_open_seal(options: Options, shut: bool) -> str:
    """The rules for opening the seal; the frozen commit."""
    if not shut:
        raise SystemExit(f"--open-seal is only for the one look at {sorted(ONE_LOOK_SEASONS)}")
    if options.freeze is None:
        raise SystemExit("--open-seal needs --freeze <commit>")
    unfinished = _unfinished(options)
    reports = (REPORT, PROPS_REPORT, VERSION_REPORT, SUNDAY_REPORT, ESPN_REPORT)
    written = [(options.out / n).exists() for n in reports]
    if any(written) and not unfinished:
        raise SystemExit(f"{options.out} already holds a report: the seal is opened once")
    if options.limit is not None:
        raise SystemExit("--open-seal reads every sealed league it needs: no limit")
    return check_frozen(options.freeze)


def run(options: Options) -> str:
    """The text to print. The reports are also written into ``--out``."""
    shut = options.year in ONE_LOOK_SEASONS
    commit = None
    if options.smoke and (not shut or options.open_seal):
        raise SystemExit(
            f"--smoke is for the open part of {sorted(ONE_LOOK_SEASONS)}, without --open-seal"
        )
    _check_only(options)
    if options.repeat_of is not None:
        _check_repeat(options)
    only = options.only_props or options.only_version
    sixth_wanted = options.props is not None and not options.only_version
    seventh_wanted = options.version is not None and not options.only_props
    row_wanted = options.props is not None and options.version is not None
    espn_wanted = options.version is not None and not options.only_props
    if options.open_seal:
        commit = _check_open_seal(options, shut)
    season = load(options.paths, options.year)
    if options.smoke:
        return smoke(options, season)
    if shut and not options.open_seal:
        return data_checks(options.paths, season) + early_checks(options, season)
    if options.open_seal:
        early_checks(options, season)  # a broken file stops the run before the seal is opened
        rehearse(options)
    _same_run(options, commit)
    printed = ""
    if not only:
        printed = stages(options, season)
        (options.out / REPORT).write_text(printed, "utf-8")
    if sixth_wanted:
        sixth = _sixth(options, commit, season)
        printed = f"{printed}\n{sixth}" if printed else sixth
    if seventh_wanted:
        seventh = _last(options, commit, season)
        printed = f"{printed}\n{seventh}" if printed else seventh
    if row_wanted:
        row = _sunday_row(options, commit, season)
        printed = f"{printed}\n{row}" if printed else row
    if espn_wanted and (row := _espn_row(options, commit, season)):
        printed = f"{printed}\n{row}" if printed else row
    return printed


def _sixth(options: Options, commit: str | None, season: Season) -> str:
    """Question 6. Its failure leaves what is already written and printed, as question
    7's does (alone, with ``--only-props``, it is raised)."""
    try:
        _props_inputs(options, season)  # a broken file is found before the manifest
        _same_run(
            options,
            commit,
            "run-props.json",
            _props_manifest(options),
            (Rows(options.out, "props"),),
        )
        sixth = props_stage(options, season)
    except (Exception, SystemExit) as exc:
        if options.only_props:
            raise
        log.exception("question 6 failed")
        return (
            f"6. DID NOT RUN: {exc}. Give --only-props later with the same --out; the "
            "other questions stand.\n"
        )
    (options.out / PROPS_REPORT).write_text(sixth, "utf-8")
    return sixth


def _last(options: Options, commit: str | None, season: Season) -> str:
    """Question 7. Its failure leaves what is already written and printed."""
    assert options.version is not None  # noqa: S101 - checked by the caller
    try:
        _load_version(options, season)
        _same_run(
            options,
            commit,
            "run-q7.json",
            version_inputs.manifest(options.version),
            (Rows(options.out, "version"),),
        )
        seventh = version_stage(options, season)
    except (Exception, SystemExit) as exc:
        if options.only_version:
            raise
        log.exception("question 7 failed")
        return (
            f"7. DID NOT RUN: {exc}. Give --only-question-7 later with the same --out; the "
            "other questions stand.\n"
        )
    (options.out / VERSION_REPORT).write_text(seventh, "utf-8")
    return seventh
