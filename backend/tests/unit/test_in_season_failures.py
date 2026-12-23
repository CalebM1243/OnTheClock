"""One league that raises an error doesn't end the in-season run (docs/IN_SEASON_TEST_2026.md,
"Changes before step 5"), the scoring check judges six positions, and ``--smoke`` shows
the errors and nothing else."""

# ruff: noqa: F811 - `world` is a fixture imported from the other test file

from __future__ import annotations

import json
import logging
import os
import re
import subprocess
import sys
import tempfile
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from ontheclock.backtest.in_season import checks, inputs, jobs, run
from ontheclock.backtest.in_season import props as m_props
from ontheclock.backtest.in_season.inputs import Paths
from ontheclock.backtest.in_season.rows import FAILED, Rows, failure
from ontheclock.backtest.in_season.version import espn_package as m_espn_package
from ontheclock.backtest.in_season.version import inputs as version_inputs
from ontheclock.backtest.in_season.version import league as m_version_league
from ontheclock.backtest.in_season.version import report as m_version_report
from ontheclock.backtest.in_season.version import sunday_props as m_sunday_props
from ontheclock.cli import main
from ontheclock.domain.enums import Position
from ontheclock.waivers.checks import LegCheck, ScoringCheck, scoring_check
from tests.unit.test_in_season import (  # noqa: F401 - `world` is a fixture
    _league,
    _opened,
    _options,
    _quick_waivers,
    world,
)

# ---------------------------------------------------------------- the failure row


def test_a_failure_row_has_the_type_and_the_place_and_never_the_message() -> None:
    try:
        raise ValueError("secret 123.4")
    except ValueError as exc:
        row = failure(exc)
    assert row[FAILED]["type"] == "ValueError"
    assert row[FAILED]["at"].startswith("tests/") or ":" in row[FAILED]["at"]
    assert "123.4" not in json.dumps(row)
    assert "secret" not in json.dumps(row)


def test_a_failure_in_the_package_is_placed_by_its_file_and_line() -> None:
    def broken() -> None:
        jobs.waiver_rows(None, None, None, 0, sealed=False)  # type: ignore[arg-type]

    try:
        broken()
    except Exception as exc:
        found = failure(exc)[FAILED]["at"]
    assert found.startswith("backtest/in_season/jobs.py:")


def test_rows_keep_failed_leagues_apart_but_remember_them(tmp_path: Path) -> None:
    saved = Rows(tmp_path, "waivers")
    saved.add("a", {"x": 1})
    saved.add("b", failure(KeyError("k")))
    assert saved.saved() == {"a", "b"}  # a restart doesn't try b again
    assert [row["league"] for row in saved.read()] == ["a"]  # b is out of the numbers
    assert [f["type"] for f in saved.failures()] == ["KeyError"]


# -------------------------------------------------------------- the stopping rule


def _stage(
    tmp_path: Path, failing: set[int], count: int, *, strict: bool = False, name: str = "rows"
) -> tuple[Rows, list[int]]:
    rows = Rows(tmp_path, name)
    worked: list[int] = []

    def work(job: int) -> tuple[str, dict[str, Any]]:
        worked.append(job)
        if job in failing:
            try:
                raise KeyError(job)
            except KeyError as exc:
                return f"l{job:04d}", failure(exc)
        return f"l{job:04d}", {"x": job}

    def pending(saved: set[str]) -> Any:
        return (n for n in range(count) if f"l{n:04d}" not in saved)

    run._stage(
        rows,
        "stage",
        pending,
        work,
        None,  # type: ignore[arg-type]
        0,
        lambda *a: None,
        (1,),
        strict=strict,
    )
    return rows, worked


def test_one_failure_in_200_goes_on_and_is_counted(tmp_path: Path) -> None:
    rows, _ = _stage(tmp_path, {7}, 200)
    assert rows.finished
    assert len(rows.failures()) == 1
    assert len(list(rows.read())) == 199


def test_three_failures_in_200_stop_the_stage_at_the_200th(tmp_path: Path) -> None:
    with pytest.raises(run.TooManyFailures, match=r"3 of 200 leagues failed \(over 1%\)"):
        _stage(tmp_path, {0, 1, 2}, 300)
    assert not (tmp_path / "rows.done").exists()
    assert len((tmp_path / "rows.jsonl").read_text().splitlines()) == 200


def test_the_share_is_judged_again_at_the_end_of_a_short_stage(tmp_path: Path) -> None:
    _stage(tmp_path, {3}, 100, name="exactly one percent")  # 1 of 100 is not over 1%
    with pytest.raises(run.TooManyFailures, match="1 of 50"):
        _stage(tmp_path, {3}, 50)
    assert not (tmp_path / "rows.done").exists()


def test_a_restart_does_not_try_a_failed_league_again(tmp_path: Path) -> None:
    rows = Rows(tmp_path, "rows")
    done: list[int] = []
    killed = [True]

    def work(job: int) -> tuple[str, dict[str, Any]]:
        done.append(job)
        if job == 150 and killed[0]:
            raise KeyboardInterrupt
        if job == 3:
            try:
                raise KeyError(job)
            except KeyError as exc:
                return f"l{job:04d}", failure(exc)
        return f"l{job:04d}", {"x": job}

    def pending(saved: set[str]) -> Any:
        return (n for n in range(200) if f"l{n:04d}" not in saved)

    def go() -> None:
        run._stage(rows, "stage", pending, work, None, 0, lambda *a: None, (1,))  # type: ignore[arg-type]

    with pytest.raises(KeyboardInterrupt):
        go()
    done.clear()
    killed[0] = False
    go()
    assert 3 not in done
    assert done[0] == 150
    assert rows.finished
    assert len(rows.failures()) == 1


def test_the_rehearsal_stops_at_any_failure(tmp_path: Path) -> None:
    with pytest.raises(run.TooManyFailures, match="a league failed: KeyError"):
        _stage(tmp_path, {5}, 20, strict=True)


@pytest.mark.parametrize("error", [MemoryError(), FileNotFoundError("a file")])
def test_a_memory_failure_or_a_missing_file_stops_the_run_at_once(
    world: dict[str, Paths],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    error: Exception,
) -> None:
    def broken(*a: Any, **k: Any) -> Any:
        raise error

    monkeypatch.setattr(jobs, "waiver_rows", broken)
    with pytest.raises(type(error)):
        run.run(_options(world, tmp_path / "out", "2025"))


def test_a_run_whose_leagues_fail_prints_and_writes_no_verdict(
    world: dict[str, Paths],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    def broken(*a: Any, **k: Any) -> Any:
        raise ValueError("secret 123.4")

    monkeypatch.setattr(jobs, "waiver_rows", broken)
    out = tmp_path / "out"
    with pytest.raises(run.TooManyFailures, match="no verdict printed") as caught:
        run.run(_options(world, out, "2025"))
    assert "123.4" not in str(caught.value)
    assert not (out / run.REPORT).exists()
    assert "VERDICT" not in capsys.readouterr().out
    rows = Rows(out, "waivers")
    assert {f["type"] for f in rows.failures()} == {"ValueError"}
    # fixed or not, the saved failures are not tried again, and it is stopped again
    seen: list[str] = []
    monkeypatch.setattr(
        jobs, "waiver_rows", lambda league, *a, **k: seen.append(league.league_hash)
    )
    with pytest.raises(run.TooManyFailures):
        run.run(_options(world, out, "2025"))
    assert not seen


def test_the_report_says_how_many_leagues_failed_above_the_verdicts(
    world: dict[str, Paths],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _quick_waivers(monkeypatch)
    text = run.run(_options(world, tmp_path / "out", "2025"))
    line = "leagues left out after an error (type and place in the rows): waivers 0 of 2"
    assert line in text
    assert text.index(line) < text.index("VERDICT")


# ------------------------------------------------------------------ the scoring check


def _scoring_league(points: dict[str, tuple[float, float]]) -> Any:
    """``player -> (ours, theirs)`` in one team's week 1."""
    team = SimpleNamespace(player_points={p: theirs for p, (_, theirs) in points.items()})
    return SimpleNamespace(weeks=[SimpleNamespace(week=1, teams=[team])])


def _stats(positions: dict[str, Position], ours: dict[str, float]) -> Any:
    return SimpleNamespace(positions=positions, week_points=lambda week: ours)


def _check(rows: dict[str, tuple[Position, bool]]) -> ScoringCheck:
    """One league whose players are ``(position, our points match)``."""
    points = {name: (1.0, 1.0 if hit else 9.0) for name, (_, hit) in rows.items()}
    stats = _stats({n: p for n, (p, _) in rows.items()}, {n: 1.0 for n in rows})
    return scoring_check(_scoring_league(points), stats)


def _text(
    world: dict[str, Paths],
    monkeypatch: pytest.MonkeyPatch,
    found: list[ScoringCheck],
) -> str:
    leagues = [_league("0" * 16, "2026")[0]] * len(found)
    scores = iter(found)
    monkeypatch.setattr(checks, "leagues", lambda *a, **k: iter(leagues))
    monkeypatch.setattr(checks, "leg_offset_check", lambda s: LegCheck(0, 0, 0))
    monkeypatch.setattr(checks, "_StatsCache", lambda w, p: lambda league: None)
    monkeypatch.setattr(checks, "scoring_check", lambda *a: next(scores))
    monkeypatch.setattr(
        checks,
        "ReplayLeague",
        SimpleNamespace(build=lambda *a: (_ for _ in ()).throw(ValueError("x"))),
    )
    nothing = inputs.Season("2026", [], [], None, {})  # type: ignore[arg-type]
    return checks.data_checks(world["2026"], nothing)


def test_individual_defenders_are_counted_apart_and_cannot_fail_the_check(
    world: dict[str, Paths],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    core = {f"p{i}": (Position.WR, True) for i in range(100)}
    idp = {f"d{i}": (Position.LB, False) for i in range(40)}
    league = _check(core | idp)
    assert league.idp_leagues == 1
    text = _text(world, monkeypatch, [league, _check(core)])
    assert "scoring check (at least 97%): PASS" in text
    assert "WR: 100.0% of 200 player-weeks" in text
    assert (
        "individual defensive players (outside the verdict): 0.0% of 40 player-weeks in 1 leagues"
        in text
    )
    assert "explain in #247" not in text


def test_a_wrong_kicker_rule_still_fails_the_check(
    world: dict[str, Paths],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    rows = {f"p{i}": (Position.RB, True) for i in range(90)}
    rows |= {f"k{i}": (Position.K, False) for i in range(10)}
    text = _text(world, monkeypatch, [_check(rows)])
    assert "scoring check (at least 97%): FAIL" in text
    assert (
        "K: 0.0% of 10 player-weeks -- under 90%: explain in #247 before the seal is opened" in text
    )
    assert "RB: 100.0% of 90 player-weeks\n" in text


def test_every_core_position_is_on_its_own_line_and_idp_leagues_add_up() -> None:
    rows = {f"{p.value}{i}": (p, True) for p in Position for i in range(3)}
    one = _check(rows)
    two = one + _check(rows)
    assert two.idp_leagues == 2
    assert two.core() == (36, 36)  # six positions of three players, twice
    lines = "\n".join(two.verdict_lines())
    for position in ("QB", "RB", "WR", "TE", "K", "DEF"):
        assert f"  {position}: 100.0% of 6 player-weeks" in lines
    assert "DL" not in lines
    assert (
        "individual defensive players (outside the verdict): 100.0% of 18 player-weeks in 2"
        in lines
    )
    assert two.summary().endswith("of 54 player-weeks (within 0.05)")  # the old total, kept


# ---------------------------------------------------------------------- --smoke


def _smoke(world: dict[str, Paths], tmp_path: Path) -> run.Options:
    return _options(world, tmp_path / "out", "2026", smoke=True)


def test_smoke_prints_types_and_places_and_nothing_else(
    world: dict[str, Paths],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
    capsys: pytest.CaptureFixture[str],
) -> None:
    made: list[Path] = []
    real = tempfile.mkdtemp

    def mkdtemp(*a: Any, **k: Any) -> str:
        made.append(Path(real(*a, **k)))
        return str(made[-1])

    monkeypatch.setattr(tempfile, "mkdtemp", mkdtemp)

    def broken(*a: Any, **k: Any) -> Any:
        log = logging.getLogger("test")
        log.warning("the league said secret 123.4")
        raise ValueError("secret 123.4")

    monkeypatch.setattr(jobs, "waiver_rows", broken)
    caplog.set_level(logging.DEBUG)
    text = run.run(_smoke(world, tmp_path))
    assert text.startswith("Smoke run, 2026, open part")
    assert "questions 1 and 5 (waivers): 0 leagues finished, 2 failed" in text
    assert "  ValueError at " in text
    assert "backtest/in_season/jobs.py" in text or "run.py" in text or ":" in text
    assert "the real run would stop here: more than 1% of its leagues failed" in text
    assert "question 6: not run" in text
    for seen in (text, caplog.text, capsys.readouterr().out, capsys.readouterr().err):
        assert "123.4" not in seen
        assert "secret" not in seen
    assert "VERDICT" not in text
    assert made
    assert not any(path.exists() for path in made)  # the folder is always deleted
    assert not (tmp_path / "out").exists()


def test_smoke_runs_the_other_stages_and_counts_each_leagues_rows(
    world: dict[str, Paths],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _quick_waivers(monkeypatch)
    text = run.run(_smoke(world, tmp_path))
    assert "questions 1 and 5 (waivers): 2 leagues finished, 0 failed" in text
    assert "question 2 (trade ideas): " in text
    assert "questions 3 and 4 (trades): " in text
    assert "#795's row: not run" in text
    assert "points a week" not in text


def test_smoke_never_reads_a_sealed_league_and_is_for_2026_only(
    world: dict[str, Paths],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    asked: list[bool] = []
    real = inputs.leagues

    def spy(paths: Any, year: str, *, sealed: bool) -> Any:
        asked.append(sealed)
        return real(paths, year, sealed=sealed)

    for module in (run, inputs):
        monkeypatch.setattr(module, "leagues", spy)
    _quick_waivers(monkeypatch)
    run.run(_smoke(world, tmp_path))
    assert asked
    assert True not in asked
    with pytest.raises(SystemExit, match="--smoke is for the open part"):
        run.run(_options(world, tmp_path / "x", "2025", smoke=True))
    with pytest.raises(SystemExit, match="--smoke is for the open part"):
        run.run(
            _opened(world, tmp_path / "y").__class__(
                **{**_opened(world, tmp_path / "y").__dict__, "smoke": True}
            )
        )


def test_smoke_says_what_could_not_run_without_its_message(
    world: dict[str, Paths],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def broken(*a: Any, **k: Any) -> Any:
        raise RuntimeError("a path C:/private and 42.5")

    monkeypatch.setattr(run, "_waiver_choice", broken)
    _quick_waivers(monkeypatch)
    text = run.run(_smoke(world, tmp_path))
    assert (
        "could not run: RuntimeError at run.py:" in text or "could not run: RuntimeError at" in text
    )
    assert "private" not in text
    assert "42.5" not in text


def test_the_command_takes_smoke(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as caught:
        main(["backtest", "in-season", "--help"])
    assert caught.value.code == 0
    assert "--smoke" in capsys.readouterr().out


# ------------------------------------------- every stage guards its leagues (#849)


def _league_stub() -> Any:
    return SimpleNamespace(league_hash="abc")


def _boom(*a: Any, **k: Any) -> Any:
    raise ValueError("secret 123.4")


@pytest.mark.parametrize(
    ("worker", "state", "patches"),
    [
        ("_waivers", {"_state": (None, None)}, [(jobs, "waiver_rows")]),
        ("_ideas", {"_state": (None, None)}, [(jobs, "idea_rows")]),
        ("_trades", {"_state": (None, None)}, [(jobs, "trade_rows")]),
        (
            "_props",
            {"_state": (None, None), "_priced": object()},
            [(m_props, "league_rows")],
        ),
        (
            "_version",
            {"_dealt": (None, None)},
            [(m_version_league, "league_rows")],
        ),
        (
            "_sunday",
            {"_row_dealt": (None, None, None)},
            [(m_sunday_props, "league_rows")],
        ),
        (
            "_count",
            {"_counting": SimpleNamespace(table=None)},
            [(m_espn_package, "count_row")],
        ),
        (
            "_espn",
            {"_espn_dealt": (None, None, None, False)},
            [(m_espn_package, "league_rows")],
        ),
    ],
)
def test_every_stages_worker_saves_a_failed_league_instead_of_ending_the_stage(
    monkeypatch: pytest.MonkeyPatch,
    worker: str,
    state: dict[str, Any],
    patches: list[tuple[Any, str]],
) -> None:
    for name, value in state.items():
        monkeypatch.setattr(run, name, value)
    for module, name in patches:
        monkeypatch.setattr(module, name, _boom)
    job: Any = (_league_stub(), 0, False) if worker == "_waivers" else _league_stub()
    league, row = getattr(run, worker)(job)
    assert league == "abc"
    assert row[FAILED]["type"] == "ValueError"
    assert "123.4" not in json.dumps(row)


def test_a_failed_league_is_not_counted_by_the_espn_crowd(tmp_path: Path) -> None:
    counts = Rows(tmp_path, "espn-counts")
    counts.add("a", {"holds": 1})
    counts.add("b", {"skipped": "not a redraft league"})
    counts.add("c", failure(KeyError("k")))
    assert [row["league"] for row in run._counts_of(counts)] == ["a"]


def test_the_failure_is_placed_in_our_code_not_in_a_library_under_it(tmp_path: Path) -> None:
    saved = Rows(tmp_path, "waivers")
    saved.path.write_text("{not json\n")
    try:
        list(saved.read())
    except ValueError as exc:  # JSONDecodeError, raised in json/decoder.py
        at = failure(exc)[FAILED]["at"]
    assert at.startswith("backtest/in_season/rows.py:")


def _stage_text(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, stem: str
) -> tuple[Rows, run.Options]:
    rows = Rows(tmp_path, stem)
    rows.add("a", {"x": 1})
    rows.add("b", failure(KeyError("k")))
    forecast = tmp_path / "forecast.csv"
    forecast.write_text("player,week,ahead,app,new\n")
    given = SimpleNamespace(forecast=forecast, own_numbers=False)
    options = run.Options(
        Paths(tmp_path, tmp_path, tmp_path, tmp_path, tmp_path),
        "2026",
        tmp_path,
        version=given,  # type: ignore[arg-type]
    )
    return rows, options


def test_the_failure_lines_stand_above_each_reported_stage(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    rows, options = _stage_text(monkeypatch, tmp_path, "x")
    monkeypatch.setattr(run, "_props_rows", lambda o, s: (rows, SimpleNamespace(weeks=(1,))))
    monkeypatch.setattr(m_props, "text", lambda *a, **k: "six\n")
    assert run.props_stage(options, None) == "question 6: 1 of 2 leagues failed\nsix\n"  # type: ignore[arg-type]
    monkeypatch.setattr(run, "_version_rows", lambda o, s: rows)
    monkeypatch.setattr(m_version_report, "text", lambda *a, **k: "seven\n")
    seventh = run.version_stage(options, None)  # type: ignore[arg-type]
    assert seventh.startswith("question 7: 1 of 2 leagues failed\nseven\n")
    monkeypatch.setattr(run, "_sunday_rows", lambda o, s: rows)
    monkeypatch.setattr(m_sunday_props, "text", lambda *a, **k: "row\n")
    assert run.sunday_stage(options, None) == "#731's row: 1 of 2 leagues failed\nrow\n"  # type: ignore[arg-type]
    monkeypatch.setattr(run, "_espn_rows", lambda o, s: (rows, rows))
    monkeypatch.setattr(m_espn_package, "text", lambda *a, **k: "esp\n")
    text = run.espn_stage(options, None)  # type: ignore[arg-type]
    assert text == "#795's counts: 1 of 2 leagues failed\n#795's row: 1 of 2 leagues failed\nesp\n"


def test_a_stage_without_failures_has_its_text_as_it_was(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    rows = Rows(tmp_path, "x")
    rows.add("a", {"x": 1})
    monkeypatch.setattr(run, "_props_rows", lambda o, s: (rows, SimpleNamespace(weeks=(1,))))
    monkeypatch.setattr(m_props, "text", lambda *a, **k: "six\n")
    options = run.Options(Paths(tmp_path, tmp_path, tmp_path, tmp_path, tmp_path), "2026", tmp_path)
    assert run.props_stage(options, None) == "six\n"  # type: ignore[arg-type]


def test_smoke_runs_questions_6_and_7_and_both_rows_and_names_each(
    world: dict[str, Paths],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _quick_waivers(monkeypatch)

    def stage(stems: tuple[str, ...], fail: bool) -> Any:
        def make(o: run.Options, s: Any) -> tuple[Rows, Rows]:
            made = [Rows(o.out, stem) for stem in stems]
            for rows in made:
                rows.add("a", {"x": 1})
                if fail:
                    rows.add("b", failure(KeyError("secret")))
            return made[0], made[-1]

        return make

    monkeypatch.setattr(run, "_props_rows", stage(("props",), False))
    monkeypatch.setattr(run, "_version_rows", stage(("version",), True))
    monkeypatch.setattr(run, "_sunday_rows", stage(("sunday",), False))
    monkeypatch.setattr(run, "_espn_rows", stage(("espn-counts", "espn"), False))
    options = replace(
        _smoke(world, tmp_path),
        props=SimpleNamespace(),  # type: ignore[arg-type]
        version=SimpleNamespace(),  # type: ignore[arg-type]
    )
    text = run.run(options)
    assert "question 6: 1 leagues finished, 0 failed" in text
    assert "question 7: 1 leagues finished, 1 failed" in text
    assert "#731's row: 1 leagues finished, 0 failed" in text
    assert "#795's counts: 1 leagues finished, 0 failed" in text
    assert "#795's row: 1 leagues finished, 0 failed" in text
    assert "the real run would stop here" in text  # 1 of 2 is over 1%
    assert "secret" not in text


def test_smoke_runs_a_stage_to_its_end_and_says_whether_the_real_run_would_stop(
    world: dict[str, Paths],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def broken(*a: Any, **k: Any) -> Any:
        raise ValueError("secret 123.4")

    monkeypatch.setattr(jobs, "waiver_rows", broken)
    text = run.run(_smoke(world, tmp_path))
    assert "questions 1 and 5 (waivers): 0 leagues finished, 2 failed" in text
    assert "the real run would stop here: more than 1% of its leagues failed" in text
    assert "question 2 (trade ideas): " in text  # the stages after it ran too


def test_a_refused_file_in_smoke_prints_no_message(
    world: dict[str, Paths],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _quick_waivers(monkeypatch)

    def refuses(o: run.Options, s: Any) -> Any:
        raise SystemExit("--props: /private/path 42.5 is wrong")

    monkeypatch.setattr(run, "_props_rows", refuses)
    options = replace(_smoke(world, tmp_path), props=SimpleNamespace())  # type: ignore[arg-type]
    text = run.run(options)
    assert "question 6: could not run: SystemExit" not in text or "42.5" not in text
    assert "could not run: SystemExit at" in text
    assert "private" not in text
    assert "42.5" not in text


def test_the_flag_reaches_the_options(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from ontheclock.backtest.in_season import cli as in_season_cli

    seen: list[run.Options] = []

    def take(options: run.Options) -> str:
        seen.append(options)
        return ""

    monkeypatch.setattr(in_season_cli, "run", take)
    base = ["backtest", "in-season", "--season", "2026"]
    for flag, name in (("--seasons", "a"), ("--weekly-stats", "b"), ("--projections", "c")):
        base += [flag, str(tmp_path / name)]
    base += ["--games", str(tmp_path / "g"), "--out", str(tmp_path / "o")]
    assert main([*base, "--smoke", "--repeat-of", str(tmp_path / "first")]) == 0
    assert seen[0].smoke is True
    assert seen[0].repeat_of == tmp_path / "first"
    assert main(base) == 0
    assert seen[1].smoke is False
    assert seen[1].repeat_of is None


def test_a_spawned_worker_writes_no_log_line_during_a_smoke_run() -> None:
    """A worker started fresh (Windows, Python 3.14) doesn't inherit `logging.disable`."""
    code = (
        "import logging, sys\n"
        "from types import SimpleNamespace\n"
        "logging.basicConfig(stream=sys.stdout, level=logging.DEBUG)\n"
        "from ontheclock.backtest.in_season import run\n"
        "run._start(SimpleNamespace(weekly=[], preseason=[]))\n"
        "logging.getLogger('worker').error('secret 123.4')\n"
    )
    env = {**os.environ, run.SMOKE_ENV: "1"}
    done = subprocess.run(  # noqa: S603 - this interpreter, fixed code
        [sys.executable, "-c", code], capture_output=True, text=True, env=env, check=True
    )
    assert "123.4" not in done.stdout + done.stderr
    plain = {k: v for k, v in env.items() if k != run.SMOKE_ENV}
    loud = subprocess.run(  # noqa: S603
        [sys.executable, "-c", code], capture_output=True, text=True, env=plain, check=True
    )
    assert "123.4" in loud.stdout  # the check itself can see a log line


def test_smoke_switches_the_workers_quiet_flag_on_and_off(
    world: dict[str, Paths],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    seen: list[str | None] = []

    def peek(*a: Any, **k: Any) -> dict[str, Any]:
        seen.append(os.environ.get(run.SMOKE_ENV))
        return {}

    monkeypatch.setattr(jobs, "waiver_rows", peek)
    run.run(_smoke(world, tmp_path))
    assert set(seen) == {"1"}
    assert run.SMOKE_ENV not in os.environ


# ------------------------------------------------------------- a repeated run


def test_a_repeat_lists_the_first_runs_stops_and_compares_rows_by_program(
    tmp_path: Path,
) -> None:
    first, second = tmp_path / "first", tmp_path / "second"
    first.mkdir()
    second.mkdir()
    before, now = Rows(first, "waivers"), Rows(second, "waivers")
    for league, value in (("a", 1), ("b", 2), ("c", 3)):
        before.add(league, {"x": value})
    before.add("d", failure(KeyError("secret 1")))
    for league, value in (("a", 1), ("b", 99), ("d", 4)):  # d worked this time
        now.add(league, {"x": value})
    options = run.Options(
        Paths(tmp_path, tmp_path, tmp_path, tmp_path, tmp_path), "2026", second, repeat_of=first
    )
    lines = run.repeat_lines(options, "waivers")
    assert any("1 of 4 leagues failed: KeyError at" in line for line in lines)
    assert "repeat of first, waivers: 1 rows the same, 1 differ" in lines
    assert any("SOME ROWS DIFFER" in line for line in lines)
    assert "secret" not in "".join(lines)
    assert run.repeat_lines(replace(options, repeat_of=None), "waivers") == []


def test_a_repeat_needs_the_first_folder_and_a_new_out(
    world: dict[str, Paths], tmp_path: Path
) -> None:
    with pytest.raises(SystemExit, match="--repeat-of"):
        run.run(_options(world, tmp_path / "out", "2025", repeat_of=tmp_path / "missing"))
    (tmp_path / "out").mkdir()
    with pytest.raises(SystemExit, match="--repeat-of"):
        run.run(_options(world, tmp_path / "out", "2025", repeat_of=tmp_path / "out"))


def _stopped_first_run(
    world: dict[str, Paths], first: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A run of 2025 that stops: the first league's waiver row raises, the second works."""
    _quick_waivers(monkeypatch)
    real = jobs.waiver_rows
    calls: list[str] = []

    def once(league: Any, *a: Any, **k: Any) -> Any:
        calls.append(league.league_hash)
        if len(calls) == 1:
            raise ValueError("secret 123.4")
        return real(league, *a, **k)

    monkeypatch.setattr(jobs, "waiver_rows", once)
    with pytest.raises(run.TooManyFailures):
        run.run(_options(world, first, "2025"))
    monkeypatch.setattr(jobs, "waiver_rows", real)


def test_a_repeated_run_reports_the_comparison_above_the_verdicts(
    world: dict[str, Paths], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    first = tmp_path / "first"
    _stopped_first_run(world, first, monkeypatch)
    text = run.run(_options(world, tmp_path / "second", "2025", repeat_of=first))
    assert "first run first, waivers: 1 of 2 leagues failed: ValueError at" in text
    assert "repeat of first, waivers: 1 rows the same, 0 differ" in text
    assert text.index("repeat of first, waivers") < text.index("VERDICT")
    assert "123.4" not in text


def test_only_a_stopped_run_with_the_same_inputs_is_repeated(
    world: dict[str, Paths], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    first = tmp_path / "first"
    _stopped_first_run(world, first, monkeypatch)
    repeat = _options(world, tmp_path / "second", "2025", repeat_of=first)
    (first / run.REPORT).write_text("a verdict")  # a finished result is not looked at twice
    with pytest.raises(SystemExit, match=r"already holds report.txt: only a run that stopped"):
        run.run(repeat)
    (first / run.REPORT).unlink()
    other = _options(world, tmp_path / "third", "2026", repeat_of=first)
    with pytest.raises(SystemExit, match="another season, seal or set of input files"):
        run.run(other)
    sealed = replace(repeat, open_seal=True, out=tmp_path / "fourth")
    with pytest.raises(SystemExit):  # the seal differs (or needs its other flags first)
        run.run(sealed)
    world["2025"].projections.write_text("[ ]")  # another input file
    with pytest.raises(SystemExit, match="another season, seal or set of input files"):
        run.run(repeat)
    (first / "run.json").unlink()
    with pytest.raises(SystemExit, match=r"holds no run\.json"):
        run.run(repeat)


@pytest.mark.parametrize(
    ("flag", "report", "manifest"),
    [
        ("only_props", run.PROPS_REPORT, "run-props.json"),
        ("only_version", run.VERSION_REPORT, "run-q7.json"),
    ],
)
def test_a_repeat_of_question_6_or_7_looks_at_its_own_report_and_manifest(
    world: dict[str, Paths],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    flag: str,
    report: str,
    manifest: str,
) -> None:
    first = tmp_path / "first"
    first.mkdir()
    monkeypatch.setattr(run, "_props_manifest", lambda o: {"p": 1})
    monkeypatch.setattr(version_inputs, "manifest", lambda g: {"v": 1})
    given = SimpleNamespace(forecast=tmp_path / "f", own_numbers=False)
    options = _options(
        world, tmp_path / "second", "2025", repeat_of=first, props=SimpleNamespace(),
        version=given, **{flag: True},
    )  # fmt: skip
    with pytest.raises(SystemExit, match=f"holds no {re.escape(manifest)}"):
        run._check_repeat(options)
    inputs_then = {"p": 1} if flag == "only_props" else {"v": 1}
    (first / manifest).write_text(
        json.dumps({"season": "2025", "open_seal": False, "inputs": inputs_then})
    )
    run._check_repeat(options)  # a stopped run with the same inputs
    (first / report).write_text("seen")
    with pytest.raises(SystemExit, match=f"already holds {re.escape(report)}"):
        run._check_repeat(options)
    (first / report).unlink()
    (first / manifest).write_text(
        json.dumps({"season": "2025", "open_seal": False, "inputs": {"changed": 1}})
    )
    with pytest.raises(SystemExit, match="another season, seal or set of input files"):
        run._check_repeat(options)


def test_the_repeat_lines_stand_above_question_6_and_7(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _rows, options = _stage_text(monkeypatch, tmp_path, "x")
    first = tmp_path / "first"
    first.mkdir()
    for stem in ("props", "version"):
        Rows(first, stem).add("a", {"x": 1})
    options = replace(options, repeat_of=first)
    monkeypatch.setattr(
        run, "_props_rows", lambda o, s: (Rows(tmp_path, "props"), SimpleNamespace(weeks=(1,)))
    )
    monkeypatch.setattr(m_props, "text", lambda *a, **k: "six\n")
    Rows(tmp_path, "props").add("a", {"x": 1})
    assert "repeat of first, question 6: 1 rows the same, 0 differ\nsix\n" in run.props_stage(
        options,
        None,  # type: ignore[arg-type]
    )
    Rows(tmp_path, "version").add("a", {"x": 2})
    monkeypatch.setattr(run, "_version_rows", lambda o, s: Rows(tmp_path, "version"))
    monkeypatch.setattr(m_version_report, "text", lambda *a, **k: "seven\n")
    seventh = run.version_stage(options, None)  # type: ignore[arg-type]
    assert "repeat of first, question 7: 0 rows the same, 1 differ" in seventh
    assert "SOME ROWS DIFFER" in seventh


# ------------------------------------------- smoke never stops a stage (#849)


def test_a_stage_in_smoke_goes_on_past_the_limit_to_its_end(tmp_path: Path) -> None:
    rows = Rows(tmp_path, "rows")

    def work(job: int) -> tuple[str, dict[str, Any]]:
        if job < 3:  # 3 of the first 200 is over 1%
            return f"l{job:04d}", failure(KeyError(job))
        return f"l{job:04d}", {"x": job}

    run._stage(
        rows,
        "stage",
        lambda saved: (n for n in range(300) if f"l{n:04d}" not in saved),
        work,
        None,  # type: ignore[arg-type]
        0,
        lambda *a: None,
        (1,),
        smoke=True,
    )
    assert rows.finished
    assert len(rows.failures()) == 3
    assert len(list(rows.read())) == 297


def test_smoke_hands_every_stage_the_smoke_flag(
    world: dict[str, Paths], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _quick_waivers(monkeypatch)
    seen: list[bool] = []
    real = run._stage

    def spy(*a: Any, **k: Any) -> None:
        seen.append(k["smoke"])
        return real(*a, **k)

    monkeypatch.setattr(run, "_stage", spy)
    text = run.run(_smoke(world, tmp_path))
    assert seen
    assert all(seen)
    assert "could not run" not in text
    assert run._modes(replace(_smoke(world, tmp_path), smoke=False))["smoke"] is False


def test_every_worker_start_up_silences_logging_in_a_smoke_run(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    season = SimpleNamespace(weekly=[], preseason=[])
    monkeypatch.setenv(run.SMOKE_ENV, "1")
    monkeypatch.setattr(m_version_league, "Scorings", lambda s: None)
    calls = {
        "_start": lambda: run._start(season),  # type: ignore[arg-type]
        "_start_props": lambda: run._start_props(season, None),  # type: ignore[arg-type]
        "_start_version": lambda: run._start_version(season),  # type: ignore[arg-type]
        "_start_sunday": lambda: run._start_sunday(season, None),  # type: ignore[arg-type]
        "_start_counting": lambda: run._start_counting(season),  # type: ignore[arg-type]
        "_start_espn": lambda: run._start_espn(season, None, False),  # type: ignore[arg-type]
    }
    for name, start in calls.items():
        if name != "_start":
            monkeypatch.setattr(run, "_start", lambda s: None)  # isolate the one under test
        logging.disable(logging.NOTSET)
        try:
            start()  # type: ignore[no-untyped-call]
            assert logging.root.manager.disable == logging.CRITICAL, name
        finally:
            logging.disable(logging.NOTSET)
    monkeypatch.delenv(run.SMOKE_ENV)
    run._start_version(season)  # type: ignore[arg-type]
    assert logging.root.manager.disable == logging.NOTSET
