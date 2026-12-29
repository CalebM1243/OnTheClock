"""``backtest in-season`` (docs/IN_SEASON_TEST_2026.md): what it reads and refuses, the
five questions' pass lines, and going on after a run that died."""

from __future__ import annotations

import json
import math
import shutil
import subprocess
from dataclasses import fields, replace
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import numpy as np
import pytest

from ontheclock.backtest.in_season import checks, inputs, jobs, report, rows, run
from ontheclock.backtest.in_season import ranges as rg
from ontheclock.backtest.in_season.inputs import PAGE, VERDICT, Paths
from ontheclock.cli import main
from ontheclock.domain.enums import Position
from ontheclock.inseason.seasons import (
    LeagueSeason,
    Transaction,
    TransactionStatus,
    TransactionType,
    write_seasons,
)
from ontheclock.jobs.spec import COMMANDS
from ontheclock.sealed import in_tune_part, is_left_out, is_sealed
from ontheclock.trades import finder
from ontheclock.trades.analysis import CONFIDENCE_SLOPE, SHOWN_SCALE, trade_sides
from ontheclock.trades.backtest import CLEAR_WINNER, TradeBacktest, check_season
from ontheclock.trades.finder import Idea
from ontheclock.trades.finder_backtest import decisions
from ontheclock.trades.league import TradeLeague
from ontheclock.trades.lineup import Lineups
from ontheclock.trades.lookalike import load_model
from ontheclock.trades.points import PlayerPoints
from ontheclock.transactions import season as transaction_season
from ontheclock.waivers import helper as helper_module
from ontheclock.waivers import reports as rp
from ontheclock.waivers.backtest import (
    WaiverBacktestConfig,
    WaiverReport,
    run_waiver_backtest,
)
from ontheclock.waivers.checks import LegCheck, ScoringCheck, leg_offset_check
from ontheclock.waivers.helper import Helper
from ontheclock.waivers.knowledge import Knowledge, News
from ontheclock.waivers.replay import SeatView
from ontheclock.waivers.stats import SeasonStats
from ontheclock.waivers.strategies import DoNothing
from ontheclock.waivers.swapped import SwappedKnowledge, swaps
from tests.unit.test_trade_finder import made_season, season_league
from tests.waiver_helpers import make_season, make_stats

TEAMS_OF_A_WEEK = 14


class _Draft:
    def __init__(self, league_hash: str) -> None:
        self.draft_hash = league_hash


def _tune(league_hash: str) -> bool:
    return in_tune_part(_Draft(league_hash))


def _hashes(count: int, *, tune: bool) -> list[str]:
    found = (f"{n:016x}" for n in range(1000))
    return [h for h in found if _tune(h) == tune][:count]


def _league(league_hash: str, season: str) -> tuple[LeagueSeason, SeasonStats]:
    """The finder test's eight-team league with one trade in week 3."""
    league, stats = made_season(league_hash, season=season)
    first = {t.roster_id: t for t in league.weeks[0].teams}
    one, two = first[1].players[0], first[2].players[0]
    trade = Transaction(
        type=TransactionType.TRADE,
        status=TransactionStatus.COMPLETE,
        week=3,
        roster_ids=(1, 2),
        adds={one: 2, two: 1},
        drops={one: 1, two: 2},
    )
    weeks = []
    for week in league.weeks:
        teams = []
        for team in week.teams:
            roster = list(team.players)
            if week.week >= 3 and team.roster_id in (1, 2):
                out, got = (one, two) if team.roster_id == 1 else (two, one)
                roster[roster.index(out)] = got
            teams.append(
                team.model_copy(
                    update={
                        "players": tuple(roster),
                        "starters": tuple(roster[:2]),
                        "player_points": {
                            p: stats.week_points(week.week).get(p, 0.0) for p in roster
                        },
                    }
                )
            )
        moves = (trade,) if week.week == 3 else ()
        weeks.append(week.model_copy(update={"teams": tuple(teams), "transactions": moves}))
    return league.model_copy(update={"weeks": tuple(weeks)}), stats


def _reports(stats: SeasonStats) -> rp.SeasonReports:
    games = [
        {
            "season": "2025",
            "game_type": "REG",
            "week": str(week),
            "home_team": "AAA",
            "away_team": "BBB",
            "weekday": "Sunday",
        }
        for week in range(1, TEAMS_OF_A_WEEK + 1)
    ]
    roster = [
        {
            "game_type": "REG",
            "week": str(week),
            "gsis_id": f"g{player}",
            "sleeper_id": player,
            "status": "ACT",
            "team": "AAA",
        }
        for player in stats.positions
        for week in range(1, TEAMS_OF_A_WEEK + 1)
    ]
    return rp.SeasonReports.build([], roster, games)


OPEN = 2
SHUT = 3
"""Leagues of each kind in the made-up crawls."""


@pytest.fixture
def world(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> dict[str, Paths]:
    """A 2025 and a 2026 crawl of made-up leagues, and the season's numbers stubbed."""
    _, stats = made_season("0" * 16)
    reports = _reports(stats)
    crawls = {}
    weekly = tmp_path / "weekly"
    weekly.mkdir()
    (tmp_path / "projections.json").write_text("[]")
    (tmp_path / "games.csv").write_text("season\n")
    for year in ("2025", "2026"):
        found = _hashes(OPEN, tune=True) + _hashes(SHUT, tune=False)
        folder = tmp_path / f"crawl{year}"
        write_seasons(folder, [_league(h, year)[0] for h in found])
        (weekly / f"{year}-w01.json").write_text("[]")
        crawls[year] = Paths(
            folder, weekly, tmp_path / "projections.json", tmp_path, tmp_path / "games.csv"
        )

    def load(paths: Paths, year: str) -> inputs.Season:
        return inputs.Season(year, [], [], reports, {})

    monkeypatch.setattr(run, "load", load)
    for module in (run, checks):
        monkeypatch.setattr(module, "_StatsCache", lambda weekly, preseason: lambda s: stats)
    monkeypatch.setattr(run, "check_frozen", lambda freeze: freeze)
    monkeypatch.setattr(rg, "DRAWS", 50)
    monkeypatch.setattr(run, "REHEARSAL_LEAGUES", 1)  # one has decision weeks
    # the finder takes seconds a team-week; its own tests cover it
    monkeypatch.setattr(jobs, "find_trades", lambda league, team: [_swap(league, team)])
    monkeypatch.setattr(jobs, "random_lookalike", lambda league, team, rng: _swap(league, team))
    return crawls


def _quick_waivers(monkeypatch: pytest.MonkeyPatch) -> None:
    """Made-up waiver rows: the replay takes seconds a league, and one test runs it."""
    canned = {k: v for k, v in _waivers(1.0, 1.0)[0].items() if k != "league"}
    monkeypatch.setattr(jobs, "waiver_rows", lambda *a, **k: canned)


def _swap(league: TradeLeague, team: str) -> Idea:
    """The two teams' first players for each other."""
    me = league.team(team)
    assert me is not None
    other = next(t for t in league.teams if t.team_id != team)
    lineups = Lineups(PlayerPoints(league))
    sides = trade_sides(lineups, me, other, frozenset(me.players[:1]), frozenset(other.players[:1]))
    return Idea(other.team_id, other.label, sides, lineups.players.window())


def test_the_idea_stage_runs_the_finder_the_random_trade_and_the_dummy(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    name = next(h for n in range(100) if len(decisions(h := f"{n:016x}", 14)) == 1)
    read: list[type] = []
    real = finder.find_trades

    def find(when: TradeLeague, team: str) -> Any:
        read.append(type(when.outlook))
        return real(when, team)

    monkeypatch.setattr(jobs, "find_trades", find)
    league, stats = made_season(name)
    season = inputs.Season("2025", [], [], _reports(stats), {})
    found = jobs.idea_rows(league, season, lambda s: stats)  # type: ignore[arg-type]
    [verdict] = found[VERDICT]
    [page] = found[PAGE]
    assert set(verdict) == {"week", "idea", "random", "dummy"}
    assert set(page) == {"week", "idea"}
    assert read == [Knowledge, SwappedKnowledge, Knowledge]  # the dummy finder reads others
    assert verdict["random"] is not None
    assert set(verdict["random"]) == {"mine", "theirs", "give", "get"}
    other = jobs.idea_rows(league.model_copy(update={"teams": 16}), season, lambda s: stats)  # type: ignore[arg-type]
    assert "skipped" in other


def _read_by_jobs(monkeypatch: pytest.MonkeyPatch) -> set[tuple[str, str]]:
    """``(season, league)`` of every league a stage worked on."""
    seen: set[tuple[str, str]] = set()
    for name in ("waiver_rows", "idea_rows", "trade_rows"):
        real = getattr(jobs, name)

        def spy(league: LeagueSeason, *a: Any, _real: Any = real, **k: Any) -> Any:
            seen.add((league.season, league.league_hash))
            return _real(league, *a, **k)

        monkeypatch.setattr(jobs, name, spy)
    return seen


def _options(world: dict[str, Paths], out: Path, year: str, **more: Any) -> run.Options:
    return run.Options(world[year], year, out, workers=0, **more)


def _opened(world: dict[str, Paths], out: Path) -> run.Options:
    return _options(world, out, "2026", open_seal=True, freeze="a" * 40, rehearsal=world["2025"])


# --------------------------------------------------------------- what is read


def test_2026_without_the_seal_opened_only_checks_the_data(
    world: dict[str, Paths], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    read: list[str] = []
    real = leg_offset_check

    def spy(seasons: Any) -> Any:
        read.extend(s.league_hash for s in seasons)
        return real(seasons)

    monkeypatch.setattr(checks, "leg_offset_check", spy)
    worked = _read_by_jobs(monkeypatch)
    text = run.run(_options(world, tmp_path / "out", "2026"))
    assert len(read) == OPEN
    assert all(_tune(h) for h in read)
    assert not worked
    assert f"open leagues: {OPEN}; by kind: redraft: {OPEN}" in text
    assert "scoring check" in text
    assert "about 5 sealed" in text
    for word in ("points a week", "VERDICT", "winner"):
        assert word not in text
    assert not (tmp_path / "out").exists()


def test_the_dry_run_reads_the_tune_part_and_reports_all_five(
    world: dict[str, Paths], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # the one test with the real waiver replay, so on one open league
    league = next(h for h in _hashes(OPEN, tune=True) if decisions(h, TEAMS_OF_A_WEEK))
    crawl = world["2025"].seasons
    shutil.rmtree(crawl)
    found = [_league(h, "2025")[0] for h in [league, *_hashes(SHUT, tune=False)]]
    short = {"settings": {"playoff_week_start": 13.0}}  # fewer weeks to replay
    write_seasons(crawl, [s.model_copy(update=short | {"weeks": s.weeks[:10]}) for s in found])
    monkeypatch.setattr(jobs, "SEATS_PER_LEAGUE", 1)  # CI traces every line: slow
    seen = _read_by_jobs(monkeypatch)
    text = run.run(_options(world, tmp_path / "out", "2025"))
    assert seen
    assert all(year == "2025" and _tune(h) for year, h in seen)
    assert text == (tmp_path / "out" / run.REPORT).read_text()
    for number in range(1, 6):
        assert f"\n{number}. " in text
    assert text.count("VERDICT") == 5
    assert "chance to pass" in text
    assert "Reported only" in text
    for name in ("waivers", "ideas", "trades"):
        lines = (tmp_path / "out" / f"{name}.jsonl").read_text().splitlines()
        assert lines
        assert all("league" in json.loads(line) for line in lines)


def test_the_one_look_reads_the_sealed_leagues_and_no_open_one(
    world: dict[str, Paths], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _quick_waivers(monkeypatch)  # what is read is what is asked about here
    seen = _read_by_jobs(monkeypatch)
    text = run.run(_opened(world, tmp_path / "out"))
    shut = {h for year, h in seen if year == "2026"}
    assert shut
    assert not any(_tune(h) for h in shut)
    assert all(_tune(h) for year, h in seen if year == "2025")
    assert "sealed part" in text
    assert f"code frozen at {'a' * 40}" in text
    assert "chance to pass" not in text
    assert not (tmp_path / "out" / "rehearsal").exists()
    assert any(year == "2025" for year, _ in seen)  # the rehearsal did run
    manifest = json.loads((tmp_path / "out" / "run.json").read_text())
    assert manifest["commit"] == "a" * 40
    assert manifest["open_seal"] is True
    assert len(manifest["code"]) == 64


def test_only_another_seasons_final_test_slice_is_left_out() -> None:
    sealed = next(h for h in (f"{n:016x}" for n in range(1000)) if is_sealed(_Draft(h)))
    assert is_left_out("2025", sealed)
    assert not is_left_out("2026", sealed)


# ------------------------------------------------------------------- refusals


def test_each_refusal(world: dict[str, Paths], tmp_path: Path) -> None:
    out = tmp_path / "out"
    good = _opened(world, out)
    with pytest.raises(SystemExit, match="only for the one look"):
        run.run(replace(good, year="2025", paths=world["2025"]))
    with pytest.raises(SystemExit, match="needs --freeze"):
        run.run(replace(good, freeze=None))
    with pytest.raises(SystemExit, match="no limit"):
        run.run(replace(good, limit=3))
    with pytest.raises(SystemExit, match="rehearsal"):
        run.run(replace(good, rehearsal=None))
    out.mkdir(exist_ok=True)
    (out / run.REPORT).write_text("seen")
    with pytest.raises(SystemExit, match="opened once"):
        run.run(good)


def test_a_rehearsal_that_fails_opens_nothing(
    world: dict[str, Paths], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    seen: set[str] = set()

    def broken(league: LeagueSeason, *a: Any, **k: Any) -> Any:
        seen.add(league.season)
        raise KeyError("a missing table")

    monkeypatch.setattr(jobs, "idea_rows", broken)
    _quick_waivers(monkeypatch)
    with pytest.raises(SystemExit, match="a league failed: KeyError at"):
        run.run(_opened(world, tmp_path / "out"))
    assert seen == {"2025"}  # any failure of the rehearsal stops it, nothing sealed read


def _repo(tmp_path: Path) -> tuple[Path, str]:
    root = tmp_path / "repo"
    code = root / "backend" / "src"
    code.mkdir(parents=True)
    (code / "a.py").write_text("x = 1\n")
    git = shutil.which("git")
    assert git

    def do(*args: str) -> str:
        done = subprocess.run(  # noqa: S603
            [git, "-C", str(root), *args], capture_output=True, text=True, check=True
        )
        return done.stdout.strip()

    do("init", "-q")
    do("add", ".")
    do("-c", "user.name=t", "-c", "user.email=t@example.com", "commit", "-qm", "x")
    return code, do("rev-parse", "HEAD")


def test_the_code_must_be_the_frozen_commit_with_nothing_changed(tmp_path: Path) -> None:
    code, head = _repo(tmp_path)
    assert run.check_frozen(head, code) == head
    assert run.check_frozen(head[:12].upper(), code) == head
    for wrong in ("0" * 40, head[:6]):
        with pytest.raises(SystemExit, match="the running code is at"):
            run.check_frozen(wrong, code)
    (code / "new.py").write_text("")
    with pytest.raises(SystemExit, match="local changes"):
        run.check_frozen(head, code)
    (code / "new.py").unlink()
    (code / "a.py").write_text("x = 2\n")
    with pytest.raises(SystemExit, match="local changes"):
        run.check_frozen(head, code)
    with pytest.raises(SystemExit, match="git rev-parse failed"):
        run.check_frozen(head, tmp_path)


def test_the_queue_cannot_open_the_seal() -> None:
    assert "backtest in-season" not in COMMANDS
    assert not any("open-seal" in spec.options for spec in COMMANDS.values())


# ------------------------------------------------------------- dying half way


def test_a_run_killed_after_question_2_goes_on_to_the_same_report(
    world: dict[str, Paths],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    _quick_waivers(monkeypatch)
    whole = run.run(_options(world, tmp_path / "whole", "2025"))
    real = jobs.trade_rows

    def dies(*a: Any, **k: Any) -> Any:
        raise KeyboardInterrupt

    out = tmp_path / "out"
    monkeypatch.setattr(jobs, "trade_rows", dies)
    with pytest.raises(KeyboardInterrupt):
        run.run(_options(world, out, "2025"))
    assert (out / "waivers.done").exists()
    assert (out / "trade ideas.done").exists() or (out / "ideas.done").exists()
    assert not (out / run.REPORT).exists()
    assert "VERDICT" not in capsys.readouterr().out

    monkeypatch.setattr(jobs, "trade_rows", real)
    done = _read_by_jobs(monkeypatch)
    assert run.run(_options(world, out, "2025")) == whole
    assert len(done) == OPEN  # only the trades were left


def test_rows_of_another_run_are_not_gone_on_from(
    world: dict[str, Paths], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _quick_waivers(monkeypatch)
    out = tmp_path / "out"
    run.run(_options(world, out, "2025"))
    world["2025"].projections.write_text("[ ]")
    with pytest.raises(SystemExit, match="another run"):
        run.run(_options(world, out, "2025"))


def test_a_line_cut_off_is_dropped(tmp_path: Path) -> None:
    saved = rows.Rows(tmp_path, "waivers")
    assert saved.saved() == set()
    assert list(saved.read()) == []
    saved.add("b", {"x": 1})
    saved.add("a", {"x": 2})
    with saved.path.open("a") as handle:
        handle.write('{"league": "c", "x"')
    assert saved.saved() == {"a", "b"}
    assert [r["league"] for r in saved.read()] == ["a", "b"]


def test_more_workers_give_the_same_report(
    world: dict[str, Paths], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _quick_waivers(monkeypatch)  # the workers are forked, so they get the stub too
    one = run.run(_options(world, tmp_path / "one", "2025"))
    two = run.run(replace(_options(world, tmp_path / "two", "2025"), workers=2))
    assert one == two


# ------------------------------------------------------- verdicts and weights


def _waivers(verdict_gain: float, page_gain: float) -> list[dict[str, Any]]:
    """Leagues where the helper starts players worth ``gain`` more than no moves."""

    def seat(gain: float, league: int) -> dict[str, Any]:
        base = {f"p{league}-{i}": 10.0 for i in range(3)}
        better = {**base, f"q{league}": gain}
        arms = dict.fromkeys(("real", "nothing", "simple", "nolook", "dummy", "nofix"), base)
        arms |= dict.fromkeys(("helper", "floor", "stream", "olddrop"), better)
        return {
            "seat": 1,
            "active": True,
            "competitive": league % 2 == 0,
            "arms": arms,
            "weeks": 14,
            "starts": {name: dict.fromkeys(started, 14) for name, started in arms.items()},
            "positions": dict.fromkeys(better, "WR"),
            "late": {"real": 1.0, "nothing": 2.0, "helper": 4.0},
        }

    return [
        {"league": f"{n:03d}", VERDICT: [seat(verdict_gain, n)], PAGE: [seat(page_gain, n)]}
        for n in range(40)
    ]


def _copy_arm(rows: list[dict[str, Any]], source: str, name: str) -> None:
    for row in rows:
        for seat in row[VERDICT]:
            for saved in ("arms", "starts"):
                seat[saved] = {**seat[saved], name: seat[saved][source]}


def test_only_the_2025_weights_decide_a_verdict() -> None:
    for verdict_gain, page_gain, passed in ((5.0, 0.0, True), (0.0, 5.0, False)):
        found = _waivers(verdict_gain, page_gain)
        one = report.question_1(
            report.waiver_report(found, VERDICT), report.waiver_report(found, PAGE)
        )
        assert one.passed is passed
        assert one.page_passes is not passed
        text = "\n".join(report._lines(one, chance=True))
        assert ("VERDICT: PASS" in text) is passed
        assert ("counted as passed" in text) is passed


VOID_LINE = (
    "   VERDICT: VOID. The dummy passed, so this question's test is broken and decides nothing."
)


def _void(q: report.Question) -> None:
    """Issue #1839: the dummy passed, so there is no verdict and nothing it calls for."""
    assert q.dummy_passes
    assert not q.passed
    lines = report._lines(q, chance=True)
    assert lines[4] == VOID_LINE
    text = "\n".join(lines)
    assert text.count("VERDICT") == 1
    assert "PASSES, so this question's test is broken" in text
    assert q.then not in text
    for word in ("VERDICT: PASS", "NOT SHOWN", "counted as passed", "So "):
        assert word not in text


def _sound(q: report.Question, verdict: str) -> None:
    """The dummy failed: the lines are the ones printed before issue #1839."""
    assert not q.dummy_passes
    lines = report._lines(q, chance=True)
    assert lines[4] == verdict
    assert "VOID" not in "\n".join(lines)
    assert sum(line.endswith(": fails, as it must") for line in lines) == 1


def _dummy_gains(found: list[dict[str, Any]], gain: float) -> list[dict[str, Any]]:
    """The dummy starts a player worth ``gain`` more than making no moves."""
    for row in found:
        for seat in row[VERDICT]:
            dealt = {**seat["arms"]["nothing"], f"d{row['league']}": gain}
            seat["arms"] = {**seat["arms"], "dummy": dealt}
            seat["starts"] = {**seat["starts"], "dummy": dict.fromkeys(dealt, 14)}
            seat["positions"] = {**seat["positions"], f"d{row['league']}": "WR"}
    return found


def _question_1(found: list[dict[str, Any]]) -> report.Question:
    return report.question_1(
        report.waiver_report(found, VERDICT), report.waiver_report(found, PAGE)
    )


def test_a_passing_dummy_makes_question_1_void() -> None:
    # whether the helper itself passes or not
    _void(_question_1(_dummy_gains(_waivers(5.0, 5.0), 5.0)))
    _void(_question_1(_dummy_gains(_waivers(-5.0, -5.0), 5.0)))
    passed = _question_1(_dummy_gains(_waivers(5.0, 5.0), -5.0))
    assert passed.passed
    _sound(passed, "   VERDICT: PASS. So the Waivers tab keeps ranking moves.")
    _sound(
        _question_1(_dummy_gains(_waivers(-5.0, -5.0), -5.0)),
        "   VERDICT: NOT SHOWN. So the Waivers tab stops ranking moves and lists free agents by "
        "expected points.",
    )


def test_question_5_says_it_has_no_dummy_of_its_own() -> None:
    found = _waivers(5.0, 5.0)
    five = report.question_5(
        report.waiver_report(found, VERDICT), report.waiver_report(found, PAGE)
    )
    assert five.dummy is None
    assert not five.dummy_passes
    lines = report._lines(five, chance=True)
    assert lines[-1] == "   no dummy of its own; question 1's dummy uses the same second look"
    assert lines[4] == (
        "   VERDICT: PASS. So the page asks you to look again after Friday's injury reports."
    )


def test_a_passing_dummy_makes_question_2_void() -> None:
    found = _idea_rows(2.0, 5.0)
    for row in found:
        row[VERDICT][0]["dummy"] = dict(row[VERDICT][0]["idea"])
    _void(report.question_2(found))
    _sound(report.question_2(_idea_rows(2.0, 5.0)), "   VERDICT: PASS. So the list stays.")
    _sound(
        report.question_2(_idea_rows(-1.0, -5.0)),
        '   VERDICT: NOT SHOWN. So "Trades worth offering" comes off the page.',
    )


def test_a_passing_dummy_makes_question_3_void(monkeypatch: pytest.MonkeyPatch) -> None:
    _sound(
        report.question_3(_scaled(SHOWN_SCALE)),
        f"   VERDICT: PASS. So shown points are scaled by {SHOWN_SCALE}.",
    )
    slope = report._slope
    # a shuffle that leaves every gap where it was: the dummy is the real slope
    monkeypatch.setattr(report, "_slope", lambda trades, shuffled=False: slope(trades))
    _void(report.question_3(_scaled(SHOWN_SCALE)))


@pytest.mark.timeout(180)  # two passes over thousands of trades, as the test above it
def test_a_passing_dummy_makes_question_4_void(monkeypatch: pytest.MonkeyPatch) -> None:
    rng = np.random.default_rng(2)
    found = []
    for n in range(3000):
        blend = float(rng.uniform(1, 200))
        wins = rng.random() < 1 / (1 + math.exp(-0.1466 * blend / (8 * math.sqrt(2))))
        found.append(_row(n, blend, 20.0 if wins else -20.0))
    _sound(report.question_4(found), "   VERDICT: PASS. So the confidence shown stays.")
    strength, over = report._strength, report._over_shuffled
    monkeypatch.setattr(report, "_strength", lambda trades, shuffled=False: strength(trades))
    monkeypatch.setattr(report, "_over_shuffled", lambda trades, dummy=False: over(trades))
    _void(report.question_4(found))


def test_a_void_question_is_void_however_it_is_made() -> None:
    found = _waivers(5.0, 5.0)
    one = report.question_1(report.waiver_report(found, VERDICT), report.waiver_report(found, PAGE))
    assert one.passed
    _void(replace(one, dummy_passes=True))


def test_a_league_with_odd_scoring_is_left_out() -> None:
    found = _waivers(1.0, 1.0)
    found[0][VERDICT][0]["arms"] = {**found[0][VERDICT][0]["arms"], "real": {"a": 400.0}}
    for weights in (VERDICT, PAGE):
        assert len(report.waiver_report(found, weights).results) == 39


def _row(n: int, blend: float, real: float) -> dict[str, Any]:
    trade = {
        "picks": 0,
        "weeks": 8,
        "players": 2,
        "lineup": blend,
        "sum": blend,
        "blend": blend,
        "real": real,
        "a": f"a{n % 500}",
        "b": f"b{n % 400}",
    }
    return {"league": str(n % 700), "kind": "redraft", VERDICT: [trade], PAGE: [trade]}


def _scaled(scale: float, count: int = 600) -> list[dict[str, Any]]:
    """Trades whose real gap is ``scale`` of the lineup gap, give or take."""
    rng = np.random.default_rng(1)
    found = []
    for n in range(count):
        lineup = float(rng.normal(0, 40))
        found.append(_row(n, lineup, scale * lineup + float(rng.normal(0, 4))))
    return found


def test_question_3_passes_on_the_planned_scale_and_its_dummy_does_not() -> None:
    three = report.question_3(_scaled(SHOWN_SCALE))
    assert three.passed
    assert three.result.value == pytest.approx(SHOWN_SCALE, abs=0.02)
    assert three.dummy is not None
    assert abs(three.dummy.value) < 0.2
    assert not three.dummy_passes
    assert report.question_3(_scaled(1.0)).then == "the scale is taken out"
    assert "average" in report.question_3(_scaled(0.3)).then
    assert report.question_3([]).then == "nothing changes"


def test_question_3_and_4_read_redraft_trades_without_picks() -> None:
    found = _scaled(0.65, count=4)
    found[0]["kind"] = "dynasty"
    found[1][VERDICT] = [{**found[1][VERDICT][0], "picks": 2}]
    assert len(report.trades_of(found, VERDICT).leagues) == 2
    assert len(report.trades_of(found, VERDICT, every=True).leagues) == 4
    assert len(report.trades_of([], VERDICT).leagues) == 0


@pytest.mark.timeout(120)  # resamples thousands of trades: about 10 s, 30 on a busy runner
def test_question_4_passes_when_honest_and_its_dummy_does_not() -> None:
    rng = np.random.default_rng(2)
    found = []
    for n in range(3000):
        blend = float(rng.uniform(1, 200))
        wins = rng.random() < 1 / (1 + math.exp(-0.1466 * blend / (8 * math.sqrt(2))))
        found.append(_row(n, blend, 20.0 if wins else -20.0))
    four = report.question_4(found)
    assert four.passed
    assert four.result.value == pytest.approx(1.0, abs=0.25)
    assert not four.dummy_passes


def _idea_rows(gain: float, other: float) -> list[dict[str, Any]]:
    def trade(mine: float, n: int) -> dict[str, Any]:
        return {"mine": mine, "theirs": 0.0, "give": f"g{n}", "get": f"t{n}"}

    return [
        {
            "league": str(n),
            VERDICT: [
                {
                    "week": 4,
                    "idea": trade(gain, n),
                    "random": trade(other, n),
                    "dummy": trade(0.0, n),
                }
            ],
            PAGE: [{"week": 4, "idea": None}],
        }
        for n in range(30)
    ]


def test_question_2_passes_on_its_own_gain_and_only_names_the_random_trade() -> None:
    two = report.question_2(_idea_rows(2.0, 5.0))
    assert two.passed
    assert not two.dummy_passes
    assert any("over a random trade" in n and "-3.00" in n for n in two.notes)
    assert any("file an issue" in n for n in two.notes)
    assert math.isnan(two.page.value)
    assert not two.page_passes
    assert not report.question_2(_idea_rows(-1.0, -5.0)).passed
    empty = report.question_2([])
    assert math.isnan(empty.result.value)
    assert not empty.passed


# ------------------------------------------------- question 2's range (issue #1867)


def _own_rows(count: int = 400) -> tuple[list[str], list[tuple[str, str]], np.ndarray]:
    """Rows that share no league and no player."""
    values = np.random.default_rng(3).normal(1.0, 5.0, count)
    return (
        [f"l{n}" for n in range(count)],
        [(f"g{n}", f"t{n}") for n in range(count)],
        values,
    )


def test_the_mean_of_two_players_gives_rows_of_their_own_about_their_plain_error() -> None:
    leagues, players, values = _own_rows()
    plain = float(values.std(ddof=1) / math.sqrt(len(values)))
    mean = rg.resampled(leagues, players, rg.mean(values), weigh=rg.MEAN)
    product = rg.resampled(leagues, players, rg.mean(values))
    # A row's weight is its league's draw (variance 1) times the mean of two players' draws
    # (variance 1/2): the weight's variance is 2 * 1.5 - 1 = 2, so root 2 times the plain
    # error. The product's is 2 * 2 * 2 - 1 = 7: root 7, the same luck three times over.
    assert 0.85 < mean.spread / (plain * math.sqrt(2)) < 1.15
    assert 0.85 < product.spread / (plain * math.sqrt(7)) < 1.15
    assert mean.value == product.value == pytest.approx(float(values.mean()))
    assert mean.low < mean.value < mean.high


def test_rows_that_share_one_player_keep_a_wide_range_under_the_mean() -> None:
    leagues, players, values = _own_rows()
    own = rg.resampled(leagues, players, rg.mean(values), weigh=rg.MEAN)
    # two stars decide half of the rows each, with gains of their own
    shared = [("star", f"t{n}") if n % 2 else ("other", f"t{n}") for n in range(len(leagues))]
    lifted = values + np.where(np.arange(len(values)) % 2, 6.0, -6.0)
    star = rg.resampled(leagues, shared, rg.mean(lifted), weigh=rg.MEAN)
    assert star.spread > 3 * own.spread


def test_the_default_weights_are_the_same_draw_for_draw(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    leagues, players, values = _own_rows(60)

    def before(statistic: Any) -> rg.Estimate:
        """`resampled` as it was before issue #1867, line for line."""
        _, league = np.unique(np.array(leagues), return_inverse=True)
        names, flat = np.unique(np.array([p for row in players for p in row]), return_inverse=True)
        columns = flat.reshape(len(leagues), -1)
        count = int(league.max()) + 1
        rng = np.random.default_rng(rg.SEED)
        draws = np.empty(rg.DRAWS)
        for i in range(rg.DRAWS):
            weight = rng.multinomial(count, np.full(count, 1.0 / count))[league].astype(float)
            player = rng.exponential(size=len(names))
            weight *= player[columns].prod(axis=1)
            draws[i] = statistic(weight)
        return rg.estimate(statistic(np.ones(len(leagues))), draws[np.isfinite(draws)])

    monkeypatch.setattr(rg, "DRAWS", 300)
    assert rg.resampled(leagues, players, rg.mean(values)) == before(rg.mean(values))
    assert rg.resampled(leagues, players, rg.mean(values), weigh=rg.PRODUCT) == before(
        rg.mean(values)
    )
    assert rg.resampled(leagues, players, rg.mean(values), weigh=rg.MEAN) != before(rg.mean(values))
    with pytest.raises(ValueError, match="weigh"):
        rg.resampled(leagues, players, rg.mean(values), weigh="sum")
    assert rg.resampled([], [], rg.mean(values), weigh=rg.MEAN) is rg.NOTHING


def test_question_2_decides_by_the_corrected_range_and_prints_the_old_one_beside_it() -> None:
    rng = np.random.default_rng(5)
    found = _idea_rows(0.0, 0.0)
    for row in found:  # a gain whose old range reaches 0 and whose corrected one doesn't
        row[VERDICT][0]["idea"]["mine"] = float(rng.normal(1.0, 1.4))
    two = report.question_2(found)
    old = report._gain(found, VERDICT, "idea", weigh=rg.PRODUCT)
    assert two.result == report._gain(found, VERDICT, "idea", weigh=rg.MEAN)
    assert two.result.value == pytest.approx(old.value)
    assert two.result.spread < 0.75 * old.spread
    assert old.low < 0 < two.result.low  # the fixture is one the change decides
    assert two.passed
    lines = report._lines(two, chance=True)
    assert lines[2] == f"   result (weights fitted on 2025): {two.result.text()}"
    assert lines[4] == "   VERDICT: PASS. So the list stays."
    [beside] = [x for x in lines if "as printed before 26 December 2026" in x]
    assert beside.endswith(f"deciding nothing: {old.text()}")
    [dummy] = [x for x in lines if "the dummy's range that old way" in x]
    assert dummy.endswith(report._gain(found, VERDICT, "dummy", weigh=rg.PRODUCT).text())
    # the dummy and the page's weights are judged by the corrected range too
    assert two.dummy == report._gain(found, VERDICT, "dummy", weigh=rg.MEAN)


def test_questions_3_and_4_keep_the_product(monkeypatch: pytest.MonkeyPatch) -> None:
    seen: list[str] = []
    resampled = rg.resampled

    def spy(*args: Any, weigh: str = rg.PRODUCT, **more: Any) -> rg.Estimate:
        seen.append(weigh)
        return resampled(*args, weigh=weigh, **more)

    monkeypatch.setattr(rg, "resampled", spy)
    monkeypatch.setattr(rg, "DRAWS", 50)
    report.question_3(_scaled(SHOWN_SCALE, count=60))
    report.question_4(_scaled(SHOWN_SCALE, count=60))
    assert seen
    assert set(seen) == {rg.PRODUCT}
    seen.clear()
    report.question_2(_idea_rows(2.0, 5.0))
    assert seen.count(rg.PRODUCT) == 2  # the two lines beside it, deciding nothing
    assert seen.count(rg.MEAN) == 4  # the idea, the page's, the dummy, against a random trade


def test_an_estimate_with_no_spread_passes_or_not_by_its_value() -> None:
    sure = rg.estimate(2.0, None)
    assert sure.chance_above(0.0) == 1.0
    assert sure.chance_above(3.0) == 0.0
    assert rg.Estimate(2.0, 0.0, 4.0, 1.0).chance_above(0.0) == pytest.approx(0.516, abs=0.001)
    assert math.isnan(rg.strength(np.zeros(3), np.ones(3))(np.ones(3)))


# --------------------------------------------------------------- the dummies


def test_the_dummy_deals_numbers_among_neighbours_of_a_position() -> None:
    _, stats = made_season("0" * 16)
    dealt = swaps(stats)
    assert sorted(dealt) == sorted(dealt.values())
    assert all(stats.positions[a] is stats.positions[b] for a, b in dealt.items())
    base = Knowledge(stats)
    player, other = next((a, b) for a, b in dealt.items() if a != b)
    weekly = SwappedKnowledge(base, per_game_too=False)
    assert weekly.expected(player, 5) == base.expected(other, 5)
    assert weekly.outlook(player, 7, 5) == base.outlook(other, 7, 5)
    assert weekly.per_game(player, 5) == base.per_game(player, 5)
    every = SwappedKnowledge(base, per_game_too=True)
    assert every.per_game(player, 5) == base.per_game(other, 5)


def test_the_floor_compared_is_the_other_one(monkeypatch: pytest.MonkeyPatch) -> None:
    other, arm = jobs.floor_arm()
    assert other != Helper().min_gain
    assert arm.min_gain == other


# ------------------------------------------------------------------ the inputs


def test_the_command_says_what_is_missing(tmp_path: Path) -> None:
    args = [
        "backtest", "in-season", "--season", "2025", "--seasons", str(tmp_path),
        "--weekly-stats", str(tmp_path), "--projections", str(tmp_path / "p.json"),
        "--games", str(tmp_path / "g.csv"), "--out", str(tmp_path / "out"),
    ]  # fmt: skip
    with pytest.raises(SystemExit, match="no league seasons"):
        main(args)


def test_a_season_with_weeks_missing_is_refused(tmp_path: Path) -> None:
    write_seasons(tmp_path / "crawl", [made_season("0" * 16)[0]])
    (tmp_path / "2025-w01.json").write_text("[]")
    paths = Paths(tmp_path / "crawl", tmp_path, tmp_path / "p", tmp_path, tmp_path / "g")
    with pytest.raises(SystemExit, match="needs weeks 1 to 17"):
        inputs.load(paths, "2025")


def test_the_weights_fitted_on_2025_are_the_plans() -> None:
    text = (Path(__file__).parents[3] / "docs" / "IN_SEASON_TEST_2026.md").read_text()
    for position, w in inputs.FIT_2025_WEIGHTS.items():
        cells = [float(x) for x in text.split(f"| {position.value} |")[1].split("|")[:4]]
        assert cells == [w.prior_games, w.recency, w.result_share, w.prior_scale]


# -------------------------------------------------------- a run that would say nothing


def test_a_rehearsal_stage_with_nothing_in_it_opens_nothing(
    world: dict[str, Paths], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    seen: set[str] = set()

    def empty(league: LeagueSeason, *a: Any, **k: Any) -> Any:
        seen.add(league.season)
        return {"skipped": "nothing"}

    monkeypatch.setattr(jobs, "waiver_rows", empty)
    with pytest.raises(SystemExit, match="no 2025 league gave the waivers stage anything"):
        run.run(_opened(world, tmp_path / "out"))
    assert seen == {"2025"}
    assert not (tmp_path / "out" / run.REPORT).exists()


def test_a_short_rehearsal_opens_nothing(
    world: dict[str, Paths], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(run, "REHEARSAL_LEAGUES", OPEN + 1)
    _quick_waivers(monkeypatch)
    seen = _read_by_jobs(monkeypatch)
    with pytest.raises(SystemExit, match="nothing sealed was read"):
        run.run(_opened(world, tmp_path / "out"))
    assert {year for year, _ in seen} == {"2025"}


def _stat_row(season_: str, category: str, week: int | None = None) -> dict[str, Any]:
    return {
        "season": season_,
        "category": category,
        "week": week,
        "player_id": "1",
        "stats": {"pts_ppr": 1.0},
    }


@pytest.mark.parametrize(
    ("row", "match"),
    [
        (_stat_row("2025", "stat"), "expected 'proj' rows of 2025"),
        (_stat_row("2024", "proj"), "expected 'proj' rows of 2025"),
        (_stat_row("2025", "proj", 3), "one week's numbers"),
    ],
)
def test_projections_of_the_wrong_kind_are_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, row: dict[str, Any], match: str
) -> None:
    monkeypatch.setattr(inputs, "season_lines", lambda rows, year: {1: {}})
    write_seasons(tmp_path / "crawl", [made_season("0" * 16)[0]])
    for week in range(1, 18):
        (tmp_path / f"2025-w{week:02d}.json").write_text(json.dumps([_stat_row("2025", "stat")]))
    (tmp_path / "p.json").write_text(json.dumps([row]))
    (tmp_path / "g.csv").write_text("season\n")
    paths = Paths(tmp_path / "crawl", tmp_path, tmp_path / "p.json", tmp_path, tmp_path / "g.csv")
    with pytest.raises(SystemExit, match=match):
        inputs.load(paths, "2025")
    (tmp_path / "2025-w02.json").write_text(json.dumps([_stat_row("2025", "proj")]))
    with pytest.raises(SystemExit, match="week 2 of --weekly-stats"):
        inputs.load(paths, "2025")


# ----------------------------------------------------------------- which leagues


def _plain_paths(folder: Path) -> Paths:
    return Paths(folder, folder, folder / "p", folder, folder / "g")


def test_the_leagues_are_of_the_season_once_each_and_never_the_left_out_slice(
    tmp_path: Path,
) -> None:
    every = [f"{n:016x}" for n in range(3000)]
    sliced = next(h for h in every if is_sealed(_Draft(h)) and not _tune(h))
    shut, other = [h for h in every if not is_sealed(_Draft(h)) and not _tune(h)][:2]
    made = [_league(h, "2025")[0] for h in (sliced, shut, shut)]
    made.append(_league(other, "2024")[0])
    write_seasons(tmp_path / "crawl", made)
    found = inputs.leagues(_plain_paths(tmp_path / "crawl"), "2025", sealed=True)
    assert [s.league_hash for s in found] == [shut]


@pytest.mark.parametrize(("same", "later", "offset"), [(1, 2, 1), (2, 2, 0), (3, 2, 0)])
def test_the_waiver_run_comes_before_the_week_most_claims_show(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, same: int, later: int, offset: int
) -> None:
    low, high = sorted(_hashes(2, tune=True))
    write_seasons(tmp_path / "crawl", [_league(h, "2025")[0] for h in (high, low)])
    monkeypatch.setattr(run, "leg_offset_check", lambda s: LegCheck(same + later, same, later))
    options = run.Options(_plain_paths(tmp_path / "crawl"), "2025", tmp_path / "out", limit=1)
    assert run._waiver_choice(options) == ({low}, offset)  # the first by hash, not by file


def test_a_run_killed_in_the_waivers_does_no_league_twice(
    world: dict[str, Paths], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls: list[str] = []
    canned = {k: v for k, v in _waivers(1.0, 1.0)[0].items() if k != "league"}

    def dies(league: LeagueSeason, *a: Any, **k: Any) -> Any:
        calls.append(league.league_hash)
        if len(calls) == 2:
            raise KeyboardInterrupt
        return canned

    out = tmp_path / "out"
    monkeypatch.setattr(jobs, "waiver_rows", dies)
    with pytest.raises(KeyboardInterrupt):
        run.run(_options(world, out, "2025"))
    run.run(_options(world, out, "2025"))
    lines = (out / "waivers.jsonl").read_text().splitlines()
    found = [json.loads(x)["league"] for x in lines]
    assert len(found) == len(set(found)) == OPEN


def test_best_ball_leagues_have_no_trades_to_read(
    world: dict[str, Paths], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    ordinary, best_ball = _hashes(2, tune=True)
    folder = tmp_path / "mixed"
    write_seasons(
        folder,
        [
            _league(ordinary, "2025")[0],
            _league(best_ball, "2025")[0].model_copy(update={"best_ball": True}),
        ],
    )
    seen: list[str] = []

    def spy(league: LeagueSeason, *a: Any) -> Any:
        seen.append(league.league_hash)
        return {"kind": "redraft", VERDICT: [1]}

    canned = {k: v for k, v in _waivers(1.0, 1.0)[0].items() if k != "league"}
    monkeypatch.setattr(jobs, "trade_rows", spy)
    monkeypatch.setattr(jobs, "waiver_rows", lambda *a, **k: canned)
    monkeypatch.setattr(jobs, "idea_rows", lambda *a: {VERDICT: [1]})
    monkeypatch.setattr(report, "text", lambda *a, **k: "")
    paths = replace(world["2025"], seasons=folder)
    run.run(replace(_options(world, tmp_path / "out", "2025"), paths=paths))
    assert seen == [ordinary]
    nothing = inputs.Season("2025", [], [], None, {})  # type: ignore[arg-type]
    assert "best ball: 1" in checks.data_checks(paths, nothing)


class _Unbuildable:
    @staticmethod
    def build(*a: Any) -> Any:
        raise ValueError("not looked at here")


@pytest.mark.parametrize(
    ("matched", "trading", "scoring", "trades"),
    [(97, 817, "PASS", "PASS"), (96, 813, "FAIL", "FAIL")],
)
def test_the_data_checks_pass_lines(
    world: dict[str, Paths],
    monkeypatch: pytest.MonkeyPatch,
    matched: int,
    trading: int,
    scoring: str,
    trades: str,
) -> None:
    # 30% open: 817 open leagues with a trade are about 1906 sealed ones, 813 are 1897
    found = [_league("0" * 16, "2026")[0]] * trading
    first = iter([ScoringCheck(100, matched)])
    monkeypatch.setattr(checks, "leagues", lambda *a, **k: iter(found))
    monkeypatch.setattr(checks, "leg_offset_check", lambda s: LegCheck(0, 0, 0))
    monkeypatch.setattr(checks, "_StatsCache", lambda w, p: lambda league: None)
    monkeypatch.setattr(checks, "ReplayLeague", _Unbuildable)
    monkeypatch.setattr(checks, "scoring_check", lambda *a: next(first, ScoringCheck(0, 0)))
    nothing = inputs.Season("2026", [], [], None, {})  # type: ignore[arg-type]
    text = checks.data_checks(world["2026"], nothing)
    assert f"scoring check (at least 97%): {scoring}" in text
    assert f"at least 1900): {trades}" in text


def test_the_data_checks_add_up_claims_placed_by_time(
    world: dict[str, Paths], monkeypatch: pytest.MonkeyPatch
) -> None:
    league = _league("0" * 16, "2026")[0]
    player = league.weeks[0].teams[0].players[0]
    claim = Transaction(
        type=TransactionType.WAIVER,
        status=TransactionStatus.COMPLETE,
        week=1,
        roster_ids=(1,),
        adds={player: 1},
        processed_min=int(datetime(2026, 9, 16, 10, tzinfo=UTC).timestamp() // 60),
    )
    first = league.weeks[0].model_copy(update={"transactions": (claim,)})
    league = league.model_copy(update={"weeks": (first, *league.weeks[1:])})
    monkeypatch.setattr(checks, "leagues", lambda *a, **k: iter([league, league]))
    monkeypatch.setattr(checks, "_StatsCache", lambda w, p: lambda s: None)
    monkeypatch.setattr(checks, "ReplayLeague", _Unbuildable)
    monkeypatch.setattr(checks, "scoring_check", lambda *a: ScoringCheck(1, 1))
    nothing = inputs.Season("2026", [], [], None, {})  # type: ignore[arg-type]
    one = leg_offset_check([league])
    assert one.by_time == 1
    assert (one + one).summary() in checks.data_checks(world["2026"], nothing)


# ------------------------------------------------------- what each replay is given


def test_the_waiver_replay_is_given_each_weight_set_with_and_without_a_second_look(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    asked: list[tuple[list[str], Any]] = []

    def replay(leagues: Any, stats: Any, strategies: Any, config: Any, reports: Any) -> Any:
        names = [s.name for s in strategies]
        asked.append((names, config))
        started = SimpleNamespace(
            points=[1.0] * 11 + [4.0, 6.0, 8.0], started={"p": 42.0}, starts={"p": 9, "zero": 2}
        )
        positions = {names[0]: Position.QB, "p": Position.RB}
        result = SimpleNamespace(
            seat=1,
            active=True,
            seasons=dict.fromkeys(["real", *names], started),
            positions=positions,
        )
        return SimpleNamespace(results=[result], skipped={})

    monkeypatch.setattr(jobs, "run_waiver_backtest", replay)
    league = made_season("0" * 16)[0]
    nothing = inputs.Season("2025", [], [], None, {})  # type: ignore[arg-type]
    judged: list[tuple[int, int]] = []

    def behaviour(season: Any, seat: int, reports: Any, positions: Any, weeks: int) -> Any:
        judged.append((seat, weeks))
        dead = 0 if seat == 1 else 1
        return {"dead_starts": dead, "move_weeks": 9, "weeks": 11, "adds": 0,
                "first_kdef_from_end": 1}  # fmt: skip

    monkeypatch.setattr(jobs, "behaviour", behaviour)

    def stats(_: Any) -> Any:
        return SimpleNamespace(positions={})

    found = jobs.waiver_rows(league, nothing, stats, 0, sealed=False)  # type: ignore[arg-type]
    assert judged[0] == (1, 14)
    assert found[VERDICT][0]["competitive"] is True
    assert [c.second_look for _, c in asked] == [True, False, True, False]
    fitted = inputs.FIT_2025_WEIGHTS
    assert [c.form_weights for _, c in asked] == [fitted, fitted, None, None]
    assert {(c.news, c.part, c.seats_per_league) for _, c in asked} == {(News.REPORTS, "tune", 2)}
    assert asked[0][0] == [
        "helper", "nothing", "simple", "dummy", "floor", "stream", "olddrop", "nofix",
    ]  # fmt: skip
    assert asked[2][0] == ["helper", "nothing", "simple"]
    assert found[VERDICT][0]["arms"]["helper"] == {"p": 3.0}  # points a week
    assert found[VERDICT][0]["late"]["helper"] == 6.0
    assert found[VERDICT][0]["weeks"] == 14
    assert found[VERDICT][0]["starts"]["nolook"] == {"p": 9, "zero": 2}
    # everybody who started with or without the second look
    assert found[VERDICT][0]["positions"] == {"helper": "QB", "nolook": "QB", "p": "RB"}
    jobs.waiver_rows(league, nothing, stats, 0, sealed=True)  # type: ignore[arg-type]
    assert asked[-1][1].part == "test"
    olddrop = next(s for s in jobs._strategies(VERDICT, nothing) if s.name == "olddrop")
    assert olddrop.hold_ties is False  # type: ignore[attr-defined]


def test_the_trade_replays_are_given_each_weight_set(monkeypatch: pytest.MonkeyPatch) -> None:
    asked: list[tuple[Any, ...]] = []

    def check(league: Any, stats: Any, news: Any, out: Any, table: Any) -> None:
        asked.append((news, table))

    def points(league: Any, stats: Any, preseason: Any, table: Any) -> list[Any]:
        asked.append(("ideas", table))
        return []

    monkeypatch.setattr(jobs, "check_season", check)
    monkeypatch.setattr(jobs, "decision_points", points)
    league = made_season("0" * 16)[0]
    nothing = inputs.Season("2025", [], [], None, {})  # type: ignore[arg-type]
    jobs.trade_rows(league, nothing, lambda s: None)  # type: ignore[arg-type]
    jobs.idea_rows(league, nothing, lambda s: None)  # type: ignore[arg-type]
    fitted = inputs.FIT_2025_WEIGHTS
    assert asked == [
        (News.RESULTS, fitted),
        (News.RESULTS, None),
        ("ideas", fitted),
        ("ideas", None),
    ]


def test_a_saved_trade_is_the_first_side_minus_the_second() -> None:
    def side(lineup: float, real: float, best: str) -> Any:
        return SimpleNamespace(
            weeks=8,
            players=2,
            lineup=lineup,
            sum=lineup,
            blend=lineup,
            real=real,
            card=real,
            best=best,
        )

    sides = (side(10, 7, "x"), side(4, 2, "y"))
    saved = jobs._trade(SimpleNamespace(picks=1, sides=sides))  # type: ignore[arg-type]
    assert saved == {
        "picks": 1, "weeks": 8, "players": 2, "lineup": 6, "sum": 6, "blend": 6, "real": 5,
        "card": 5, "a": "x", "b": "y",
    }  # fmt: skip


def test_the_dummy_and_uncorrected_helpers_read_other_numbers() -> None:
    _, stats = made_season("0" * 16)
    knowledge = Knowledge(stats)
    seen: list[Any] = []

    class Base:
        def claims(self, view: Any) -> list[Any]:
            seen.append(view.knowledge)
            return []

    empty: dict[str, Any] = {f.name: None for f in fields(SeatView)}
    view = SeatView(**empty | {"knowledge": knowledge})
    jobs.DummyHelper(Base()).claims(view)  # type: ignore[arg-type]
    jobs.Uncorrected(Base()).claims(view)  # type: ignore[arg-type]
    assert isinstance(seen[0], SwappedKnowledge)
    assert seen[1].correct_kickers is False
    assert knowledge.correct_kickers is True


# --------------------------------------------------------------- adding it up


def test_only_active_managers_seats_count() -> None:
    found = _waivers(1.0, 1.0)
    found[0][VERDICT][0] = {**found[0][VERDICT][0], "active": False}
    assert len(report.waiver_report(found, VERDICT).results) == 39


def test_the_competitive_managers_are_reported_apart() -> None:
    found = _waivers(5.0, 5.0)
    assert len(report.waiver_report(found, VERDICT, "competitive").results) == 20
    lines = report.reported(report.waiver_report(found, VERDICT), found, [])
    assert any("no early kicker or defense; 20 seats" in x for x in lines)
    assert any(x.startswith("  helper minus their own moves: +") for x in lines)
    assert any(x.endswith("their own moves +3.00, no moves +2.00") for x in lines)


def test_a_saved_seat_gives_the_waiver_backtests_own_range() -> None:
    """Points a week and starts, through JSON and back: the same mean and range as the
    seats they were saved from."""
    stats = make_stats()  # a star nobody drafted, whom the helper adds
    leagues = [
        run_waiver_backtest(
            [make_season(stats, league_hash=f"{i:016x}")],
            lambda _: stats,
            [Helper(), Helper(name="nolook"), DoNothing()],
            WaiverBacktestConfig(),
        ).results
        for i in range(6)
    ]
    whole = WaiverReport(WaiverBacktestConfig(), (), [s for league in leagues for s in league])
    rows = [
        {
            "league": league[0].league,
            VERDICT: [jobs._seat(replace(s, active=True), s, True, 0) for s in league],
        }
        for league in leagues
        if league  # not of the tune part
    ]
    saved = report.waiver_report(json.loads(json.dumps(rows)), VERDICT)
    expected = whole.points_difference("helper", "nothing", seed=3)
    assert expected[1] < expected[0] < expected[2]
    assert saved.points_difference("helper", "nothing", seed=3) == pytest.approx(expected)


def test_question_5_is_the_second_look_against_none() -> None:
    found = _waivers(5.0, 5.0)
    _copy_arm(found, "helper", "nolook")
    verdict = report.waiver_report(found, VERDICT)
    assert report.question_5(verdict, verdict).result.value == 0
    assert report.question_1(verdict, verdict).result.value > 0


def test_the_floor_line_is_the_lower_minus_the_higher() -> None:
    found = _waivers(5.0, 5.0)
    _copy_arm(found, "nothing", "floor")
    lines = report.reported(report.waiver_report(found, VERDICT), found, [])
    other = jobs.floor_arm()[0]
    sign = "+" if Helper().min_gain < other else "-"
    low, high = sorted((other, Helper().min_gain))
    assert any(f"claim floor {low:g} minus {high:g} (#506): {sign}" in x for x in lines)


def test_the_floor_line_turns_round_for_a_lower_other_floor(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    found = _waivers(5.0, 5.0)
    _copy_arm(found, "nothing", "floor")
    low = Helper().min_gain - 1
    monkeypatch.setattr(report, "floor_arm", lambda: (low, Helper(name="floor", min_gain=low)))
    lines = report.reported(report.waiver_report(found, VERDICT), found, [])
    assert any(f"claim floor {low:g} minus {low + 1:g} (#506): -" in x for x in lines)


def test_an_idea_names_the_player_given_and_the_one_got() -> None:
    assert report._ideas(_idea_rows(1.0, 0.0), VERDICT, "idea")[1][0] == ("g0", "t0")


def test_the_slope_is_taken_on_points_a_week() -> None:
    first, second = _row(0, 10.0, 10.0), _row(1, 100.0, 0.0)
    first[VERDICT][0]["weeks"], second[VERDICT][0]["weeks"] = 1, 10
    assert report.question_3([first, second]).result.value == pytest.approx(0.5)


def test_only_clear_winners_are_counted() -> None:
    found = [_row(0, 1.0, CLEAR_WINNER), _row(1, 1.0, CLEAR_WINNER - 0.1)]
    assert len(report._clear(report.trades_of(found, VERDICT)).leagues) == 1


def test_more_players_make_the_same_gap_less_sure(monkeypatch: pytest.MonkeyPatch) -> None:
    seen: list[float] = []
    real = rg.strength

    def spy(z: Any, right: Any) -> Any:
        seen.extend(z)
        return real(z, right)

    monkeypatch.setattr(rg, "strength", spy)
    found = [_row(0, -100.0, -50.0)]
    found[0][VERDICT][0]["players"] = 4
    report._strength(report.trades_of(found, VERDICT))
    assert seen == [pytest.approx(CONFIDENCE_SLOPE * 100 / (8 * 2))]


def test_the_second_conditions_of_questions_3_and_4() -> None:
    assert report._scale_passes(rg.Estimate(SHOWN_SCALE, 0.5, 0.95, 0.1))
    assert not report._scale_passes(rg.Estimate(0.9, 0.5, 1.2, 0.1))  # could be 1
    assert not report._scale_passes(rg.Estimate(0.2, -0.1, 0.5, 0.1))  # could be nothing
    above = rg.Estimate(0.6, 0.2, 1.0, 0.2)
    assert report._honest(rg.Estimate(0.9, 0.6, 1.1, 0.1), above)
    assert not report._honest(rg.Estimate(0.9, 0.6, 1.1, 0.1), rg.Estimate(0.1, -0.2, 0.4, 0.1))
    assert not report._honest(rg.Estimate(0.5, 0.2, 0.8, 0.1), above)  # too sure: 1 is out


def test_ranges_resample_leagues_and_players() -> None:
    values = np.arange(20.0)
    one_league = rg.resampled(["a"] * 20, [(f"p{i}",) for i in range(20)], rg.mean(values))
    assert one_league.spread > 0.5  # only the players can move it
    one_player = rg.resampled([str(i) for i in range(20)], [("p",)] * 20, rg.mean(values))
    assert one_player.spread > 0.5  # only the leagues can
    wide = rg.estimate(500.0, np.arange(1001.0))
    assert (wide.low, wide.high) == (25.0, 975.0)


# ----------------------------------------------------- what the replays now record


def test_a_trades_picks_are_counted() -> None:
    trade = Transaction(
        type=TransactionType.TRADE,
        status=TransactionStatus.COMPLETE,
        week=3,
        roster_ids=(1, 2),
        adds={"a": 2, "b": 1},
        drops={"a": 1, "b": 2},
        traded_draft_picks=2,
    )
    move = transaction_season._move(trade)
    assert move is not None
    assert move.picks == 2


def test_a_sides_best_player_is_the_one_expected_to_score_most(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    league, stats = made_season("0" * 16)
    first = {t.roster_id: t for t in league.weeks[0].teams}
    a, b = first[1].players[:2], first[2].players[:2]
    trade = Transaction(
        type=TransactionType.TRADE,
        status=TransactionStatus.COMPLETE,
        week=3,
        roster_ids=(1, 2),
        adds={a[0]: 2, a[1]: 2, b[0]: 1, b[1]: 1},
        drops={a[0]: 1, a[1]: 1, b[0]: 2, b[1]: 2},
    )
    moved = dict(zip(a + b, b + a, strict=True))
    weeks = []
    for week in league.weeks:
        teams = week.teams
        if week.week >= 3:
            teams = tuple(
                x.model_copy(update={"players": tuple(moved.get(p, p) for p in x.players)})
                for x in week.teams
            )
        moves = (trade,) if week.week == 3 else ()
        weeks.append(week.model_copy(update={"teams": teams, "transactions": moves}))
    best = {max(a), max(b)}
    monkeypatch.setattr(PlayerPoints, "of", lambda self, p: 10.0 if p in best else 1.0)
    out = TradeBacktest()
    check_season(league.model_copy(update={"weeks": tuple(weeks)}), stats, News.RESULTS, out)
    assert {s.best for s in out.trades[0].sides} == best


def test_a_random_look_alike_must_look_real() -> None:
    league, _ = season_league()
    model = load_model()
    for floor, found in ((-np.inf, True), (np.inf, False)):
        idea = finder.random_lookalike(
            league, "1", np.random.default_rng(0), model=replace(model, floor=floor)
        )
        assert (idea is not None) is found


@pytest.mark.parametrize(("hold_ties", "dropped"), [(True, "z"), (False, "a")])
def test_equal_gains_are_split_by_hold_value_unless_told_not_to(
    monkeypatch: pytest.MonkeyPatch, hold_ties: bool, dropped: str
) -> None:
    monkeypatch.setattr(helper_module, "droppable", lambda view, p: True)
    monkeypatch.setattr(Helper, "_stash_for", lambda *a: None)
    worth: Any = SimpleNamespace(
        value=lambda roster: 5.0, value_and_starters=lambda roster: (5.0, {"a", "z"})
    )
    hold: Any = SimpleNamespace(of=lambda p: (1.0,) if p == "z" else (2.0,))
    view: Any = SimpleNamespace(roster_cap=2, locked=())
    found = Helper(hold_ties=hold_ties)._best_pair(
        view, {"a", "z"}, {"n"}, worth, hold, {"n": 1.0}, set(), 0.0
    )
    assert found == (5.0, "n", dropped)


def test_a_bench_players_boom_is_not_credited_by_the_trade_check_only_by_the_report_card() -> None:
    """Nobody could have started the bench player the week he boomed: the new ``real``
    (lineups set by the estimate known before the week) leaves it out, the report card's
    hindsight lineup counts it."""
    league, stats = made_season("0" * 16)
    first = {t.roster_id: t for t in league.weeks[0].teams}
    ranked = {
        t: sorted(
            (p for p in first[t].players if stats.positions[p] in (Position.RB, Position.WR)),
            key=lambda p: stats.preseason[p],
        )
        for t in (1, 2)  # worst first
    }
    give, get = ranked[1][0], ranked[2][0]
    assert max(stats.preseason[give], stats.preseason[get]) < 6  # both are bench scrubs
    boom_week = 10
    boomed = list(stats.points)
    boomed[boom_week - 1] = {**boomed[boom_week - 1], get: 90.0}
    stats = replace(stats, points=tuple(boomed))
    trade = Transaction(
        type=TransactionType.TRADE,
        status=TransactionStatus.COMPLETE,
        week=3,
        roster_ids=(1, 2),
        adds={give: 2, get: 1},
        drops={give: 1, get: 2},
    )
    moved = {give: get, get: give}
    weeks = []
    for week in league.weeks:
        teams = week.teams
        if week.week >= 3:
            teams = tuple(
                x.model_copy(update={"players": tuple(moved.get(p, p) for p in x.players)})
                for x in week.teams
            )
        teams = tuple(
            x.model_copy(
                update={
                    "player_points": {
                        p: stats.week_points(week.week).get(p, 0.0) for p in x.players
                    }
                }
            )
            for x in teams
        )
        weeks.append(
            week.model_copy(
                update={"teams": teams, "transactions": (trade,) if week.week == 3 else ()}
            )
        )
    out = TradeBacktest()
    check_season(league.model_copy(update={"weeks": tuple(weeks)}), stats, News.RESULTS, out)
    receiver = next(s for s in out.trades[0].sides if s.got == 1 and s.best == get)
    assert receiver.card - receiver.real > 30  # the hindsight lineup holds his 90


@pytest.mark.timeout(120)  # resamples thousands of trades: about 10 s, 30 on a busy runner
def test_question_4_fails_when_gap_sizes_say_nothing_about_who_wins() -> None:
    """Shuffled gap sizes score above 0.5 with the lineup change as forecast, so beating
    0.5 is no proof: the multiplier has to beat the shuffled one."""
    rng = np.random.default_rng(5)
    found = [
        _row(n, float(rng.uniform(1, 200)), 20.0 if rng.random() < 0.6 else -20.0)
        for n in range(3000)
    ]
    four = report.question_4(found)
    assert not four.passed
    assert any("less shuffled gap sizes" in note for note in four.notes)


def test_question_3_fails_when_the_forecast_says_nothing() -> None:
    assert not report.question_3(_scaled(0.0)).passed


def test_trades_of_a_league_with_odd_scoring_are_left_out() -> None:
    found = _scaled(0.65, count=4)
    found[0]["odd"] = True
    assert len(report.trades_of(found, VERDICT).leagues) == 3
    assert len(report.trades_of(found, VERDICT, every=True).leagues) == 3


def test_odd_scoring_is_a_team_averaging_over_300_before_the_playoffs() -> None:
    league, _ = made_season("0" * 16)
    assert not jobs.odd_scoring(league)

    def high(week: Any, points: float) -> Any:
        team = week.teams[0].model_copy(update={"points": points})
        return week.model_copy(update={"teams": (team, *week.teams[1:])})

    odd = league.model_copy(update={"weeks": tuple(high(w, 310.0) for w in league.weeks)})
    assert jobs.odd_scoring(odd)
    late = league.model_copy(
        update={"weeks": tuple(high(w, 900.0) if w.week >= 15 else w for w in league.weeks)}
    )
    assert not jobs.odd_scoring(late)


def test_question_3_says_what_each_range_calls_for() -> None:
    verdict = report._scale_verdict
    assert "scaled by" in verdict(rg.Estimate(0.7, 0.4, 0.9, 0.1))
    # includes 1 but not the scale: out
    assert verdict(rg.Estimate(1.0, 0.8, 1.2, 0.1)) == "the scale is taken out"
    # below 1, above 0, misses the scale: the average of the two seasons
    assert "average" in verdict(rg.Estimate(0.4, 0.2, 0.5, 0.1))
    assert "average" in verdict(rg.Estimate(0.9, 0.8, 0.95, 0.1))
    # holds both 1 and the scale: the data says nothing against it
    assert (
        verdict(rg.Estimate(0.85, 0.3, 1.3, 0.3))
        == "not shown in 2026, and the scale stays as it is"
    )
    # reaches 0: nothing was shown
    assert (
        verdict(rg.Estimate(0.2, -0.1, 0.5, 0.2))
        == "not shown in 2026, and the scale stays as it is"
    )
    assert verdict(rg.NOTHING) == "nothing changes"
