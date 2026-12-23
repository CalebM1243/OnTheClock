"""``backtest props-quotes``: collected prices into question 6's quote file."""

from __future__ import annotations

import csv
import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

from ontheclock.backtest.in_season import props, quotes
from ontheclock.cli import main

GAMES = """season,game_type,week,gameday,gametime,home_team,away_team
2026,REG,4,2026-10-04,13:00,AAA,LA
2026,REG,4,2026-10-05,20:15,CCC,DDD
2026,PRE,4,2026-08-20,13:00,AAA,LA
2025,REG,9,2026-10-11,13:00,AAA,LA
"""
ROSTER = """season,week,game_type,team,position,status,full_name,football_name,last_name,gsis_id
2026,4,REG,AAA,WR,ACT,D.J. Moore Jr.,DJ,Moore,g1
2026,4,REG,LA,RB,ACT,Kenneth Walker III,Ken,Walker,g2
2026,4,REG,CCC,WR,ACT,DJ Moore,DJ,Moore,g3
2026,4,REG,AAA,QB,ACT,Josh Allen,Josh,Allen,g4
2026,4,REG,LA,LB,ACT,Josh Allen,Josh,Allen,g5
2026,4,REG,AAA,WR,ACT,Mike Twin,Mike,Twin,g6
2026,4,REG,LA,WR,ACT,Mike Twin,Mike,Twin,g7
"""
KICKOFF = "2026-10-04T17:00:00Z"


@pytest.fixture
def given(tmp_path: Path) -> tuple[Path, Path]:
    games = tmp_path / "games.csv"
    games.write_text(GAMES)
    rosters = tmp_path / "nflverse" / "weekly_rosters"
    rosters.mkdir(parents=True)
    (rosters / "roster_weekly_2026.csv").write_text(ROSTER)
    return games, tmp_path / "nflverse"


def _schedule(given: tuple[Path, Path]) -> quotes.Schedule:
    return quotes.Schedule.read(*given, "2026")


def _side(**more: Any) -> quotes.Side:
    base: dict[str, Any] = {
        "event": "e1",
        "commence": KICKOFF,
        "book": "fanduel",
        "market": "player_rush_yds",
        "player": "Ken Walker",
        "team": None,
        "side": "Over",
        "line": "60.5",
        "odds": "-115",
        "taken": "2026-10-04T12:00:00+00:00",
    }
    return quotes.Side(**(base | more))


def test_a_name_is_the_one_player_of_it_on_a_team_playing_that_day(
    given: tuple[Path, Path],
) -> None:
    schedule = _schedule(given)
    day = "2026-10-04"
    assert schedule.player(4, day, "DJ Moore", None) == "g1"  # the other plays Monday
    assert schedule.player(4, "2026-10-05", "D.J. Moore", None) == "g3"
    assert schedule.player(4, day, "Kenneth Walker", None) == "g2"  # LA is the Rams
    assert schedule.player(4, day, "Josh Allen", None) == "g4"  # the passer
    assert schedule.player(4, day, "Josh Allen", "LAR") == "g5"  # unless told the team
    assert schedule.player(4, day, "Mike Twin", None) is None
    assert schedule.player(4, day, "Mike Twin", "LAR") == "g7"
    assert schedule.player(4, day, "Nobody Here", None) is None


def test_over_and_under_make_one_row_and_the_rest_is_counted(given: tuple[Path, Path]) -> None:
    sides = [
        _side(),
        _side(side="UNDER", odds="-105"),
        _side(taken="2026-10-04T15:00:00+00:00"),  # a later snapshot is its own row
        _side(side="Yes", market="player_anytime_td", line="", odds="+120"),
        _side(side="Under", book="draftkings"),  # nothing to read without the over
        _side(book="elsewhere"),
        _side(market="player_rush_attempts"),
        _side(taken=""),
        _side(commence=""),
        _side(commence="2026-11-01T17:00:00Z"),
        _side(player="Nobody Here"),
        _side(player="Nobody Here", side="Under"),
    ]
    made = quotes.make(iter(sides), _schedule(given), "2026")
    got = [(r["market"], r["over_odds"], r["under_odds"]) for r in made.rows]
    assert got == [
        ("player_anytime_td", "+120", ""),
        ("player_rush_yds", "-115", "-105"),
        ("player_rush_yds", "-115", ""),
    ]
    assert {r["week"] for r in made.rows} == {"4"}
    assert (made.untimed, made.unscheduled) == (1, 2)
    assert dict(made.unmatched) == {"Nobody Here": 2}
    assert "week 4: 3 prices of 1 games" in made.summary()
    assert "Nobody Here (2)" in made.summary()


def _event() -> dict[str, Any]:
    outcomes = [
        {"name": "Over", "description": "DJ Moore", "point": 55.5, "price": -110},
        {"name": "Under", "description": "DJ Moore", "point": 55.5, "price": -112},
    ]
    market = {"key": "player_reception_yds", "outcomes": outcomes}
    return {
        "id": "e9",
        "commence_time": KICKOFF,
        "bookmakers": [{"key": "draftkings", "markets": [market]}],
    }


def _table(folder: Path, **more: str) -> None:
    row = {
        "event_id": "e1",
        "commence_time": KICKOFF,
        "book": "fanduel",
        "market": "player_rush_yds",
        "player": "K.Walker",
        "player_raw": "Ken Walker",
        "side": "OVER",
        "line": "60.0",
        "price_american": "-120",
        "fetched_at": "2026-10-04T11:30:00.5+00:00",
        "team": "LA",
    } | more
    folder.mkdir(exist_ok=True)
    with (folder / "a.csv").open("w", newline="") as handle:
        writer = csv.DictWriter(handle, list(row))
        writer.writeheader()
        writer.writerow(row)
        writer.writerow(row | {"side": "UNDER", "price_american": "-102"})


def test_the_command_writes_what_question_6_reads(
    given: tuple[Path, Path], tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    games, nflverse = given
    events = tmp_path / "events"
    events.mkdir()
    (events / "20261004T140000Z_e9.json").write_text(json.dumps(_event()))
    _table(tmp_path / "tables")
    out = tmp_path / "quotes" / "2026.csv"
    args = ["backtest", "props-quotes", "--season", "2026", "--events", str(events)]
    args += ["--tables", str(tmp_path / "tables"), "--nflverse", str(nflverse)]
    args += ["--games", str(games), "--out", str(out)]
    assert main(args) == 0
    assert "week 4: 2 prices of 2 games" in capsys.readouterr().out
    found = {q.event: q for q in props.read_quotes(out.parent, "2026", frozenset({4}))}
    assert (found["e9"].player, found["e9"].book) == ("g1", "draftkings")
    assert found["e9"].snapshot == datetime(2026, 10, 4, 14, tzinfo=UTC).timestamp()
    assert (found["e1"].player, found["e1"].market) == ("g2", "player_rush_yds")


def test_wrong_inputs_are_refused(given: tuple[Path, Path], tmp_path: Path) -> None:
    games, nflverse = given
    base = ["backtest", "props-quotes", "--season", "2026", "--nflverse", str(nflverse)]
    base += ["--games", str(games), "--out", str(tmp_path / "out.csv")]
    with pytest.raises(SystemExit, match="needs --events"):
        main(base)
    with pytest.raises(SystemExit, match="no folder"):
        main([*base, "--events", str(tmp_path / "absent")])
    empty = tmp_path / "empty"
    empty.mkdir()
    with pytest.raises(SystemExit, match="nothing written"):
        main([*base, "--events", str(empty)])
    (empty / "props.json").write_text("{}")
    with pytest.raises(SystemExit, match="expected <YYYY"):
        main([*base, "--events", str(empty)])
    (empty / "b.csv").write_text("event_id,book\n")
    with pytest.raises(SystemExit, match="no column"):
        main([*base, "--tables", str(empty)])
    with pytest.raises(SystemExit, match="missing"):
        quotes.Schedule.read(games, nflverse, "2030")
    assert not (tmp_path / "out.csv").exists()
