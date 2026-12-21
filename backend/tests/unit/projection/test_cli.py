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
