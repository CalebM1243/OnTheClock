from __future__ import annotations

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
    assert {c["model"] for c in saved["comparisons"]} == {"three_year", "age_curve"}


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
