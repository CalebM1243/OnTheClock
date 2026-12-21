from __future__ import annotations

from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path

import pytest
import respx

from ontheclock.cli import main
from ontheclock.nflverse.cache import Cache
from ontheclock.nflverse.check import check_cache, regular_season_games
from ontheclock.nflverse.cli import parse_seasons
from ontheclock.nflverse.tables import BASE_URL

SCHEDULE_HEADER = "game_id,season,game_type,week,away_team,home_team,gameday\n"


def schedule(season: int, games: int, kind: str = "REG") -> str:
    return "".join(f"{season}_{i},{season},{kind},1,A,B,{season}-09-08\n" for i in range(games))


@pytest.fixture
def mock() -> Iterator[respx.MockRouter]:
    with respx.mock(assert_all_called=False) as router:
        yield router


def test_games_per_season() -> None:
    assert regular_season_games(2002) == 256
    assert regular_season_games(2020) == 256
    assert regular_season_games(2021) == 272
    with pytest.raises(ValueError, match="no schedule rule"):
        regular_season_games(2001)


def test_check_reports_missing_and_short(tmp_path: Path, mock: respx.MockRouter) -> None:
    cache = Cache(tmp_path, now=lambda: datetime(2026, 12, 21, tzinfo=UTC))
    mock.get(f"{BASE_URL}/injuries/injuries_2024.csv").respond(
        200, text="season,week,team,gsis_id,report_status\n2024,1,ARI,00-1,Out\n"
    )
    cache.fetch("injuries", 2024)
    problems = check_cache(cache, ["injuries"], [2008, 2023, 2024])
    texts = [str(p) for p in problems]
    assert "injuries 2023: not fetched" in texts
    assert any(t.startswith("injuries 2024: only 1 rows") for t in texts)
    assert all("2008" not in t for t in texts)  # before the table starts: not asked for


def test_check_counts_schedule_games(tmp_path: Path, mock: respx.MockRouter) -> None:
    body = SCHEDULE_HEADER + schedule(2021, 272) + schedule(2022, 270) + schedule(2022, 5, "POST")
    mock.get(f"{BASE_URL}/schedules/games.csv").respond(200, text=body)
    cache = Cache(tmp_path)
    cache.fetch("schedules")
    problems = [str(p) for p in check_cache(cache, ["schedules"], [2021, 2022])]
    assert problems == ["schedules 2022: 270 regular-season games, not 272"] or any(
        "2022: 270 regular-season games, not 272" in p for p in problems
    )
    assert not any("2021" in p for p in problems)


@pytest.mark.parametrize(
    ("text", "expected"),
    [("2024", [2024]), ("2015-2017", [2015, 2016, 2017]), ("2019,2017,2019", [2017, 2019])],
)
def test_parse_seasons(text: str, expected: list[int]) -> None:
    assert parse_seasons(text) == expected


@pytest.mark.parametrize("text", ["abc", "2025-2020", "1980", "1999-2100", "2200", ""])
def test_parse_seasons_rejects(text: str) -> None:
    import argparse

    with pytest.raises(argparse.ArgumentTypeError):
        parse_seasons(text)


def test_cli_fetch_then_check(
    tmp_path: Path, mock: respx.MockRouter, capsys: pytest.CaptureFixture[str]
) -> None:
    mock.get(f"{BASE_URL}/injuries/injuries_2024.csv").respond(
        200, text="season,week,team,gsis_id,report_status\n2024,1,ARI,00-1,Out\n"
    )
    mock.get(f"{BASE_URL}/injuries/injuries_2025.csv").respond(404)
    argv = ["nflverse", "fetch", "--out", str(tmp_path), "--tables", "injuries"]
    assert main([*argv, "--seasons", "2024-2025"]) == 1  # 2025 is not published
    out = capsys.readouterr()
    assert "injuries 2024: 1 rows" in out.out
    assert "injuries 2025: not published" in out.err
    assert (
        main(
            [
                "nflverse",
                "check",
                "--out",
                str(tmp_path),
                "--tables",
                "injuries",
                "--seasons",
                "2024",
            ]
        )
        == 1
    )  # one row is short of a normal season
    assert "only 1 rows" in capsys.readouterr().out
