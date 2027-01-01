"""Turning the past-season pages over to a new season (issue #3269)."""

from __future__ import annotations

import csv
import json
import shutil
from pathlib import Path
from typing import Any

import pytest

from ontheclock.past_year import data as past_year
from ontheclock.past_year import play
from ontheclock.seasons_past import build, last, rounds, turn_over

YEAR = 2026
POSITIONS = ("QB", "RB", "WR", "TE")


def test_there_is_a_yearly_reminder_to_turn_the_pages_over() -> None:
    """A dated reminder rather than a failing test, which would hold up every deploy."""
    held = json.loads((turn_over.REPO / "deploy/reminders.json").read_text(encoding="utf-8"))
    (one,) = [r for r in held if r["id"] == "past-seasons"]
    assert one["yearly"]
    assert one["day"].endswith("-02-01")
    assert "docs/PAST_SEASONS.md" in one["text"]


def test_the_words_of_the_pages_name_the_season_held() -> None:
    for name in turn_over.WORDS:
        text = (turn_over.REPO / name).read_text(encoding="utf-8")
        assert f"2015 to {last.LAST_SEASON}" in text, name
        assert turn_over.say_years(text, last.LAST_SEASON) == text, name


def test_a_surprise_under_way_keeps_its_year_when_a_season_joins(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    seeds = [f"seed{n:04}" for n in range(200)]
    before = [play.surprise(seed, "ppr") for seed in seeds]
    monkeypatch.setattr(play, "LAST", YEAR)
    assert [play.surprise(seed, "ppr") for seed in seeds] == before
    assert [play.surprise(seed, "ppr", 2025) for seed in seeds] == before
    assert YEAR in {play.surprise(seed, "ppr", YEAR) for seed in seeds}


def _names() -> list[tuple[str, str, str]]:
    return [
        (f"p{i}", f"Man {chr(65 + i % 26)}{chr(97 + i // 26)}", POSITIONS[i % 4])
        for i in range(200)
    ]


def _write(path: Path, rows: list[dict[str, Any]]) -> None:
    with path.open("w", encoding="utf-8", newline="") as out:
        writer = csv.DictWriter(out, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def _season(source: Path, weeks: int = 18, players: int = 1000) -> None:
    """A small made-up season, as nflverse and the usual picks would have it."""
    men = _names()
    totals = [
        {
            "player_id": f"x{i}",
            "player_display_name": f"Filler {i}",
            "position": "LB",
            "recent_team": "KC",
            "games": 17,
            "season_type": "REG",
            "receptions": 0,
        }
        for i in range(players - len(men))
    ]
    totals += [
        {
            "player_id": key,
            "player_display_name": name,
            "position": position,
            "recent_team": "KC",
            "games": 17,
            "season_type": "REG",
            "receptions": 200 - i,
        }
        for i, (key, name, position) in enumerate(men)
    ]
    _write(source / f"stats_player_reg_{YEAR}.csv", totals)
    _write(
        source / f"stats_player_week_{YEAR}.csv",
        [
            {
                "player_id": key,
                "player_display_name": name,
                "position": position,
                "team": "KC",
                "week": week,
                "season_type": "REG",
                "receptions": 3,
                "targets": 4,
            }
            for key, name, position in men
            for week in range(1, weeks + 1)
        ],
    )
    _write(source / "players.csv", [{"gsis_id": "p0", "birth_date": "2000-01-02"}])
    for year in range(build.FIRST_ROSTER, YEAR + 1):  # the season after isn't out yet
        _write(source / f"roster_{year}.csv", [{"gsis_id": "p0", "sleeper_id": "11"}])
    picks = {
        "players": [
            {"name": name, "position": position, "team": "KC", "adp": i + 1.0, "stdev": 2.0}
            for i, (_, name, position) in enumerate(men)
        ]
    }
    for theirs, _ in rounds.SCORINGS.values():
        for year in range(rounds.FIRST, YEAR + 1):
            (source / f"{theirs}-{year}.json").write_text(json.dumps(picks), encoding="utf-8")


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    """A copy of the files the command reads and writes."""
    copy = tmp_path / "repo"
    shutil.copytree(turn_over.REPO / turn_over.SEASONS, copy / turn_over.SEASONS)
    for name in turn_over.WORDS:
        (copy / name).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(turn_over.REPO / name, copy / name)
    return copy


def _every(folder: Path) -> dict[str, bytes]:
    return {
        p.relative_to(folder).as_posix(): p.read_bytes() for p in folder.rglob("*") if p.is_file()
    }


def test_a_season_is_turned_over_and_a_second_run_writes_nothing(
    tmp_path: Path, repo: Path
) -> None:
    source = tmp_path / "downloads"
    source.mkdir()
    _season(source)
    order = (repo / turn_over.SEASONS / "puzzle_order.json").read_bytes()
    changed = turn_over.turn_over(YEAR, repo=repo, source=source, held=2025)
    seasons = turn_over.SEASONS.as_posix()
    assert f"{seasons}/years/{YEAR}.json" in changed
    assert f"{seasons}/rounds.json" in changed
    assert json.loads((repo / turn_over.SEASONS / "last_season.json").read_text()) == {
        "lastSeason": YEAR
    }
    for name in turn_over.WORDS:
        assert f"2015 to {YEAR}" in (repo / name).read_text(encoding="utf-8")
    assert (repo / turn_over.SEASONS / "puzzle_order.json").read_bytes() == order
    made = _every(repo)
    assert turn_over.turn_over(YEAR, repo=repo, source=source, held=YEAR) == []
    assert _every(repo) == made


@pytest.mark.parametrize(
    ("weeks", "players", "why"), [(16, 1000, "16 of 18 weeks"), (18, 400, "only 400 players")]
)
def test_a_file_cut_short_changes_nothing(
    tmp_path: Path, repo: Path, weeks: int, players: int, why: str
) -> None:
    source = tmp_path / "downloads"
    source.mkdir()
    _season(source, weeks=weeks, players=players)
    before = _every(repo)
    with pytest.raises(turn_over.StopError, match=why):
        turn_over.turn_over(YEAR, repo=repo, source=source, held=2025)
    assert _every(repo) == before


def test_a_missing_file_or_a_year_out_of_turn_stops_it(tmp_path: Path, repo: Path) -> None:
    with pytest.raises(turn_over.StopError, match="can't be read"):
        turn_over.turn_over(YEAR, repo=repo, source=tmp_path, held=2025)
    with pytest.raises(turn_over.StopError, match="turn over to 2026"):
        turn_over.turn_over(2027, repo=repo, source=tmp_path, held=2025)


def test_the_years_of_the_words() -> None:
    assert turn_over.say_years('"2015 2016 2017" from 2015 to 2017 since 2015.', 2018) == (
        '"2015 2016 2017 2018" from 2015 to 2018 since 2015.'
    )
    assert past_year.FIRST == 2015
