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
2026,REG,5,2026-10-11,13:00,AAA,LA
2026,POST,19,2027-01-10,13:00,AAA,LA
2026,PRE,4,2026-08-20,13:00,AAA,LA
2025,REG,9,2026-10-11,13:00,AAA,LA
"""
ROSTER = """season,week,game_type,team,position,status,full_name,football_name,last_name,gsis_id
2026,4,REG,AAA,WR,ACT,D.J. Moore Jr.,DJ,Moore,g1
2026,4,REG,LA,RB,ACT,Kenneth Walker III,Ken,Walker,g2
2026,4,REG,CCC,WR,ACT,DJ Moore,DJ,Moore,g3
2026,4,REG,AAA,QB,ACT,Josh Allen,Josh,Allen,g4
2026,4,PRE,AAA,WR,ACT,Preseason Only,Preseason,Only,g8
2026,4,REG,AAA,WR,ACT,No Id,No,Id,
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


def test_only_the_seasons_regular_games_and_players_are_known(
    given: tuple[Path, Path],
) -> None:
    schedule = _schedule(given)
    assert schedule.weeks == {"2026-10-04": 4, "2026-10-05": 4, "2026-10-11": 5}
    assert schedule.player(4, "2026-10-04", "Preseason Only", None) is None
    assert schedule.player(4, "2026-10-04", "No Id", None) is None
    # a team nobody of that name plays for doesn't lose the only one
    assert schedule.player(4, "2026-10-04", "Ken Walker", "DAL") == "g2"


def test_a_night_game_is_the_day_it_is_in_the_east(given: tuple[Path, Path]) -> None:
    night = _side(commence="2026-10-05T00:20:00Z")  # Sunday evening, Monday in UTC
    made = quotes.make(iter([night]), _schedule(given), "2026")
    assert [r["player_id"] for r in made.rows] == ["g2"]


def test_lines_and_sides_are_kept_apart(given: tuple[Path, Path]) -> None:
    td = {"market": "player_anytime_td"}
    sides = [
        _side(line="60.5", odds="-110"),
        _side(line="70.5", side="Under", odds="+150"),  # not the other side of 60.5
        _side(side="Yes", line="", odds="+120", **td),
        _side(side="No", line="", odds="-150", **td),
        _side(side="Over", line="1.5", odds="+900", **td),  # two touchdowns
        _side(odds="", taken="2026-10-04T13:00:00+00:00"),
    ]
    made = quotes.make(iter(sides), _schedule(given), "2026")
    got = [(r["market"], r["line"], r["over_odds"], r["under_odds"]) for r in made.rows]
    assert got == [
        ("player_anytime_td", "", "+120", "-150"),
        ("player_rush_yds", "60.5", "-110", ""),
    ]
    assert made.under_only == 1
    text = made.summary()
    assert "week 4 player_anytime_td: 1 over and under, 0 over only" in text
    assert "week 4 player_rush_yds: 0 over and under, 1 over only" in text
    assert "1 to 1 times a game" in text


def test_a_game_priced_in_the_json_files_is_not_read_from_the_tables(
    given: tuple[Path, Path],
) -> None:
    later = "2026-10-04T15:00:00+00:00"
    sides = [
        _side(from_events=True),
        _side(taken=later, odds="-200"),  # the same game, a table
        _side(event="e2", taken=later),  # no JSON file: the table is read
        _side(event="e3", from_events=True, taken="2026-10-05T12:00:00+00:00"),  # too late
        _side(event="e3", taken=later),
        # half an hour before kickoff is the last moment a decision reads
        _side(event="e4", from_events=True, taken="2026-10-04T16:30:00+00:00"),
        _side(event="e4", taken=later),
        _side(event="e5", from_events=True, taken="2026-10-04T16:30:01+00:00"),
        _side(event="e5", taken=later),
    ]
    made = quotes.make(iter(sides), _schedule(given), "2026")
    got = {(r["event_id"], r["snapshot_time"][11:13]) for r in made.rows}
    assert got == {
        *(("e1", "12"), ("e2", "15"), ("e3", "12"), ("e3", "15")),
        *(("e4", "16"), ("e5", "15"), ("e5", "16")),
    }
    assert made.replaced == {"e1", "e4"}
    assert made.staler == {"e1"}  # e4's table copy was the older one
    assert "not the tables: 2 (the table's copy was later for 1)" in made.summary()


@pytest.mark.parametrize(
    ("more", "match"),
    [
        ({"odds": "1.91"}, "not an American price"),
        ({"odds": "-99"}, "not an American price"),
        ({"commence": "2026-10-04T13:00:00"}, "no time zone"),
        ({"taken": "2026-10-04T13:00:00"}, "no time zone"),
        ({"taken": "noon"}, "is not a time"),
    ],
)
def test_a_price_or_time_we_cant_trust_stops_it(
    given: tuple[Path, Path], more: dict[str, str], match: str
) -> None:
    with pytest.raises(SystemExit, match=rf"a\.csv: .*{match}"):
        quotes.make(iter([_side(source="a.csv", **more)]), _schedule(given), "2026")


def test_a_table_without_the_books_own_name_uses_the_other(tmp_path: Path) -> None:
    _table(tmp_path / "t", player_raw="")
    assert {s.player for s in quotes.table_sides(tmp_path / "t")} == {"K.Walker"}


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
    assert made.under_only == 1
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
