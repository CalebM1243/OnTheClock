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
    assert regular_season_games(2001 + 1) == 256
    assert regular_season_games(2020) == 256
    assert regular_season_games(2021) == 272
    assert regular_season_games(2022) == 271  # Bills-Bengals was never played
    assert regular_season_games(2023) == 272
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
    body = SCHEDULE_HEADER + schedule(2021, 272) + schedule(2023, 270) + schedule(2023, 5, "POST")
    mock.get(f"{BASE_URL}/schedules/games.csv").respond(200, text=body)
    cache = Cache(tmp_path)
    cache.fetch("schedules")
    problems = [str(p) for p in check_cache(cache, ["schedules"], [2021, 2023])]
    assert problems == ["schedules 2023: 270 regular-season games, not 272"] or any(
        "2023: 270 regular-season games, not 272" in p for p in problems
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


def test_schedule_boundary_year_2002_is_checked(tmp_path: Path, mock: respx.MockRouter) -> None:
    mock.get(f"{BASE_URL}/schedules/games.csv").respond(
        200, text=SCHEDULE_HEADER + schedule(2002, 255) + schedule(2001, 3)
    )
    cache = Cache(tmp_path)
    cache.fetch("schedules")
    problems = [str(p) for p in check_cache(cache, ["schedules"], [2001, 2002])]
    assert "schedules 2002: 255 regular-season games, not 256" in problems
    assert not any("2001" in p for p in problems)


def _fetched_injuries(tmp_path: Path, mock: respx.MockRouter) -> Cache:
    body = "season,week,team,gsis_id,report_status\n" + "2024,1,ARI,00-1,Out\n" * 4000
    mock.get(f"{BASE_URL}/injuries/injuries_2024.csv").respond(200, text=body)
    cache = Cache(tmp_path)
    cache.fetch("injuries", 2024)
    return cache


def test_check_flags_a_deleted_file(tmp_path: Path, mock: respx.MockRouter) -> None:
    cache = _fetched_injuries(tmp_path, mock)
    assert check_cache(cache, ["injuries"], [2024]) == []
    (tmp_path / "injuries" / "injuries_2024.csv").unlink()
    assert [str(p) for p in check_cache(cache, ["injuries"], [2024])] == [
        "injuries 2024: injuries_2024.csv is missing"
    ]


def test_check_flags_a_changed_size_and_deep_flags_same_size_edits(
    tmp_path: Path, mock: respx.MockRouter
) -> None:
    cache = _fetched_injuries(tmp_path, mock)
    path = tmp_path / "injuries" / "injuries_2024.csv"
    original = path.read_text()
    path.write_text(original.replace("Out", "Oot", 1))  # same size
    assert check_cache(cache, ["injuries"], [2024]) == []
    deep = [str(p) for p in check_cache(cache, ["injuries"], [2024], deep=True)]
    assert deep == ["injuries 2024: injuries_2024.csv does not match its hash"]
    path.write_text(original[:-10])
    assert "bytes, manifest says" in str(check_cache(cache, ["injuries"], [2024])[0])


def test_check_reports_a_broken_schedule_file(tmp_path: Path, mock: respx.MockRouter) -> None:
    mock.get(f"{BASE_URL}/schedules/games.csv").respond(
        200, text=SCHEDULE_HEADER + schedule(2023, 272) * 30
    )
    cache = Cache(tmp_path)
    cache.fetch("schedules")
    path = tmp_path / "schedules" / "games.csv"
    path.write_text(path.read_text().replace("2023_0", "2023_1", 1))
    problems = [str(p) for p in check_cache(cache, ["schedules"], [2023], deep=True)]
    assert any("does not match" in p for p in problems)


def test_cli_check_reports_an_unreadable_manifest(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    (tmp_path / "manifest.json").write_text("{nope")
    code = main(
        ["nflverse", "check", "--out", str(tmp_path), "--tables", "injuries", "--seasons", "2024"]
    )
    assert code == 1
    assert "unreadable manifest" in capsys.readouterr().err


def test_cli_success_exits_zero_and_creates_nested_out(
    tmp_path: Path, mock: respx.MockRouter, capsys: pytest.CaptureFixture[str]
) -> None:
    body = "season,week,team,gsis_id,report_status\n" + "2024,1,ARI,00-1,Out\n" * 4000
    mock.get(f"{BASE_URL}/injuries/injuries_2024.csv").respond(200, text=body)
    out = tmp_path / "nested" / "nflverse"
    argv = [
        "nflverse",
        "fetch",
        "--out",
        str(out),
        "--tables",
        "injuries",
        "--seasons",
        "2024-2024",
    ]
    assert main(argv) == 0
    assert (
        main(
            [
                "nflverse",
                "check",
                "--out",
                str(out),
                "--tables",
                "injuries",
                "--seasons",
                "2024",
                "--deep",
            ]
        )
        == 0
    )
    assert "ok" in capsys.readouterr().out


def test_cli_one_bad_table_does_not_stop_the_rest(
    tmp_path: Path, mock: respx.MockRouter, capsys: pytest.CaptureFixture[str]
) -> None:
    good = "season,week,team,gsis_id,report_status\n2024,1,ARI,00-1,Out\n"
    mock.get(f"{BASE_URL}/depth_charts/depth_charts_2024.csv").respond(
        200, content=b"\xff\xfe\x00bad"
    )
    mock.get(f"{BASE_URL}/injuries/injuries_2024.csv").respond(200, text=good)
    argv = [
        "nflverse",
        "fetch",
        "--out",
        str(tmp_path),
        "--tables",
        "depth_charts",
        "injuries",
        "--seasons",
        "2024",
    ]
    assert main(argv) == 1
    captured = capsys.readouterr()
    assert "depth_charts 2024: FAILED" in captured.err
    assert "injuries 2024: 1 rows" in captured.out
