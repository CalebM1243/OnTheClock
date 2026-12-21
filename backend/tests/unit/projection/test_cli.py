from __future__ import annotations

import argparse
from pathlib import Path

import pytest

from ontheclock.cli import main

from .helpers import cache_of, stat_row


def test_teams_report(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    stats = {2022: [stat_row("a", 2022, 1, "AAA")], 2023: [stat_row("a", 2023, 1, "AAA")]}
    weekly = {2024: ["2024,BBB,RB,a,1,ACT"]}
    with cache_of(tmp_path, stats=stats, weekly=weekly):
        code = main(
            [
                "projection",
                "teams",
                "--data",
                str(tmp_path),
                "--seasons",
                "2024",
                "--first-season",
                "2022",
            ]
        )
    out = capsys.readouterr().out
    assert code == 0
    assert "2024" in out
    row = out.strip().splitlines()[-1].split()
    assert row[:6] == ["2024", "1", "1", "0", "1", "0"]  # one player who moved teams


def test_teams_report_stops_on_a_missing_table(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    code = main(["projection", "teams", "--data", str(tmp_path), "--seasons", "2024"])
    assert code == 1
    assert "failed:" in capsys.readouterr().err


def test_backtest_command_prints_tables_and_writes_json(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    import json

    from .world import world

    out = tmp_path / "results.json"
    with world(tmp_path / "data", seasons=range(2012, 2018)):
        code = main(
            [
                "projection",
                "backtest",
                "--data",
                str(tmp_path / "data"),
                "--seasons",
                "2016-2017",
                "--first-season",
                "2012",
                "--resamples",
                "50",
                "--out",
                str(out),
            ]
        )
    text = capsys.readouterr().out
    assert code == 0
    assert "ppr points, test seasons 2016-2017" in text
    assert "three_year vs last_year all" in text
    saved = json.loads(out.read_text())
    assert saved["scoring"] == "ppr"
    assert saved["placebo"] is False
    assert {"last_year/all", "age_curve/WR"} <= set(saved["models"])
    assert {c["model"] for c in saved["comparisons"]} == {"three_year", "age_curve", "shrunk"}


def test_backtest_placebo_flag_and_failures(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    from .world import world

    with world(tmp_path / "data", seasons=range(2012, 2016)):
        code = main(
            [
                "projection",
                "backtest",
                "--data",
                str(tmp_path / "data"),
                "--seasons",
                "2015",
                "--first-season",
                "2012",
                "--placebo",
                "--scoring",
                "half",
                "--resamples",
                "20",
            ]
        )
    assert code == 0
    assert "half points, test seasons 2015-2015, PLACEBO" in capsys.readouterr().out
    assert (
        main(["projection", "backtest", "--data", str(tmp_path / "nothing"), "--seasons", "2015"])
        == 1
    )
    assert "failed:" in capsys.readouterr().err


@pytest.mark.parametrize("value", ["0", "-3", "100000000", "abc"])
def test_backtest_rejects_bad_resamples_before_running(
    tmp_path: Path, value: str, capsys: pytest.CaptureFixture[str]
) -> None:
    with pytest.raises(SystemExit) as exit_info:
        main(["projection", "backtest", "--data", str(tmp_path), "--seasons", "2020",
              "--resamples", value])  # fmt: skip
    assert exit_info.value.code == 2
    assert "resamples" in capsys.readouterr().err


def test_backtest_checks_the_output_folder_before_the_run(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    code = main(["projection", "backtest", "--data", str(tmp_path / "nothing"), "--seasons", "2020",
                 "--out", str(tmp_path / "missing" / "x.json")])  # fmt: skip
    err = capsys.readouterr().err
    assert code == 1
    assert "cannot write to" in err  # not a late FileNotFoundError, not a data error


def test_teams_with_a_bad_first_season_is_a_clean_failure(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    code = main(["projection", "teams", "--data", str(tmp_path), "--seasons", "2020",
                 "--first-season", "2020"])  # fmt: skip
    assert code == 1
    assert "failed:" in capsys.readouterr().err


def test_json_never_holds_nan() -> None:
    import json

    from ontheclock.projection.cli import _clean

    cleaned = _clean(
        {"a": float("nan"), "b": [float("inf"), 1.5], "c": {"d": float("-inf")}, "e": "x"}
    )
    assert cleaned == {"a": None, "b": [None, 1.5], "c": {"d": None}, "e": "x"}
    assert json.loads(json.dumps(cleaned, allow_nan=False)) == cleaned


def test_a_biased_baseline_fails_the_run(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    from ontheclock.projection import cli as projection_cli
    from ontheclock.projection.harness import Bias

    from .world import world

    monkeypatch.setattr(
        projection_cli,
        "biased",
        lambda report: [Bias("RB", True, 99, 100.0, 90.0)] if report else [],
    )
    with world(tmp_path / "d", seasons=range(2012, 2016)):
        code = main(["projection", "backtest", "--data", str(tmp_path / "d"), "--seasons", "2015",
                     "--first-season", "2012", "--resamples", "20"])  # fmt: skip
    cap = capsys.readouterr()
    assert code == 1
    assert "biased group" in cap.err
    assert "bias (mean predicted minus actual)" in cap.out


def test_resamples_accept_exactly_the_bounds() -> None:
    from ontheclock.projection.cli import _resamples

    assert _resamples("1") == 1
    assert _resamples("100000") == 100_000
    for bad in ("0", "100001"):
        with pytest.raises(argparse.ArgumentTypeError):
            _resamples(bad)
