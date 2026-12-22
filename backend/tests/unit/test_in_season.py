"""``backtest in-season`` (docs/IN_SEASON_TEST_2026.md): what it reads and refuses, the
five questions' pass lines, and going on after a run that died."""

from __future__ import annotations

import json
import math
import shutil
import subprocess
from dataclasses import replace
from pathlib import Path
from typing import Any

import numpy as np
import pytest

from ontheclock.backtest.in_season import checks, inputs, jobs, report, rows, run
from ontheclock.backtest.in_season import ranges as rg
from ontheclock.backtest.in_season.inputs import PAGE, VERDICT, Paths
from ontheclock.cli import main
from ontheclock.inseason.seasons import (
    LeagueSeason,
    Transaction,
    TransactionStatus,
    TransactionType,
    write_seasons,
)
from ontheclock.jobs.spec import COMMANDS
from ontheclock.sealed import in_tune_part, is_left_out, is_sealed
from ontheclock.trades.analysis import trade_sides
from ontheclock.trades.finder import Idea
from ontheclock.trades.finder_backtest import decisions
from ontheclock.trades.league import TradeLeague
from ontheclock.trades.lineup import Lineups
from ontheclock.trades.points import PlayerPoints
from ontheclock.waivers import reports as rp
from ontheclock.waivers.checks import leg_offset_check
from ontheclock.waivers.helper import Helper
from ontheclock.waivers.knowledge import Knowledge
from ontheclock.waivers.stats import SeasonStats
from ontheclock.waivers.swapped import SwappedKnowledge, swaps
from tests.unit.test_trade_finder import made_season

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
    # the finder takes seconds a team-week; its own tests cover it
    monkeypatch.setattr(jobs, "find_trades", lambda league, team: [_swap(league, team)])
    monkeypatch.setattr(jobs, "random_lookalike", lambda league, team, rng: _swap(league, team))
    return crawls


def _swap(league: TradeLeague, team: str) -> Idea:
    """The two teams' first players for each other."""
    me = league.team(team)
    assert me is not None
    other = next(t for t in league.teams if t.team_id != team)
    lineups = Lineups(PlayerPoints(league))
    sides = trade_sides(lineups, me, other, frozenset(me.players[:1]), frozenset(other.players[:1]))
    return Idea(other.team_id, other.label, sides, lineups.players.window())


def test_the_idea_stage_runs_the_finder_the_random_trade_and_the_dummy() -> None:
    name = next(h for n in range(100) if len(decisions(h := f"{n:016x}", 14)) == 1)
    league, stats = made_season(name)
    season = inputs.Season("2025", [], [], _reports(stats), {})
    found = jobs.idea_rows(league, season, lambda s: stats)  # type: ignore[arg-type]
    [verdict] = found[VERDICT]
    [page] = found[PAGE]
    assert set(verdict) == {"week", "idea", "random", "dummy"}
    assert set(page) == {"week", "idea"}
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
    with pytest.raises(KeyError):
        run.run(_opened(world, tmp_path / "out"))
    assert seen == {"2025"}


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


def test_rows_of_another_run_are_not_gone_on_from(world: dict[str, Paths], tmp_path: Path) -> None:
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


def test_more_workers_give_the_same_report(world: dict[str, Paths], tmp_path: Path) -> None:
    one = run.run(_options(world, tmp_path / "one", "2025"))
    two = run.run(replace(_options(world, tmp_path / "two", "2025"), workers=2))
    assert one == two


# ------------------------------------------------------- verdicts and weights


def _waivers(verdict_gain: float, page_gain: float) -> list[dict[str, Any]]:
    """Leagues where the helper starts players worth ``gain`` more than no moves."""

    def seat(gain: float, league: int) -> dict[str, Any]:
        base = {f"p{league}-{i}": 10.0 for i in range(3)}
        better = {**base, f"q{league}": gain}
        arms = dict.fromkeys(("real", "nothing", "simple", "nolook", "dummy"), base)
        arms |= dict.fromkeys(("helper", "floor", "stream", "olddrop"), better)
        return {"seat": 1, "active": True, "arms": arms}

    return [
        {"league": f"{n:03d}", VERDICT: [seat(verdict_gain, n)], PAGE: [seat(page_gain, n)]}
        for n in range(40)
    ]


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
    three = report.question_3(_scaled(0.65))
    assert three.passed
    assert three.result.value == pytest.approx(0.65, abs=0.02)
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
