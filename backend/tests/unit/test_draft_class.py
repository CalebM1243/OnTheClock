"""The draft class (#2234): joining the two files, percents, players built alike, keeping."""

from __future__ import annotations

from datetime import date
from pathlib import Path

from ontheclock.api.draft_class import shown
from ontheclock.draft_class import (
    ClassKeeper,
    DraftClasses,
    Prospect,
    better_than,
    inches,
    joined,
)


def combine(name: str, year: int, pos: str = "WR", pfr: str = "", **more: str) -> dict[str, str]:
    row = {"season": str(year), "pos": pos, "player_name": name, "pfr_id": pfr, "school": "State"}
    return {**row, "ht": "6-1", "wt": "200", **more}


def pick(name: str, year: int, pfr: str, **more: str) -> dict[str, str]:
    row = {"season": str(year), "pfr_player_id": pfr, "pfr_player_name": name, "position": "WR"}
    return {**row, "round": "2", "pick": "40", "team": "KAN", "college": "Tech", **more}


def test_the_files_are_joined_and_a_man_who_did_not_attend_has_no_numbers() -> None:
    players = joined(
        [combine("Ran", 2026, pfr="a", forty="4.40", bench="NA"), combine("Guard", 2026, "OG")],
        [
            pick("Ran", 2026, "a"),
            pick("Skipped", 2026, "b", pick="3", round="1"),
            pick("Old", 1999, "c"),
        ],
    )
    assert [p.name for p in players] == ["Ran", "Skipped"]
    ran, skipped = players
    assert (ran.height, ran.forty, ran.bench, ran.round, ran.club) == (73, 4.40, None, 2, "KAN")
    assert (skipped.forty, skipped.height, skipped.pick, skipped.college) == (None, None, 3, "Tech")


def test_a_measured_man_without_an_id_is_still_one_man() -> None:
    found = joined(
        [
            combine("Chris Brazzell II", 2026, forty="4.37"),
            combine("Sam Twin", 2026),
            combine("Sam Twin", 2026, forty="4.5"),
        ],
        [pick("Chris Brazzell", 2026, "BrazCh01", pick="83"), pick("Sam Twin", 2026, "TwinSa00")],
    )
    brazzell = [p for p in found if "Brazzell" in p.name]
    assert [(p.pick, p.forty, p.pfr_id) for p in brazzell] == [(83, 4.37, "BrazCh01")]
    # Two measured men of one name: neither is guessed to be the one picked.
    twins = [p for p in found if p.name == "Sam Twin"]
    assert len(twins) == 3
    assert [p.height for p in twins if p.pick is not None] == [None]


def test_inches_and_a_height_nobody_wrote_down() -> None:
    assert inches("6-4") == 76
    assert inches("") is None
    assert inches("NA") is None


def test_percent_better_counts_only_those_beaten_and_a_quicker_time_is_better() -> None:
    times = [4.3, 4.4, 4.5, 4.5, 4.6, 4.7, 4.8, 4.9, 5.0, 5.1]
    assert better_than(4.5, times, "forty") == 60  # six of ten are slower; the tie isn't
    assert better_than(4.2, times, "forty") == 100
    jumps = [28.0, 30.0, 32.0, 34.0]
    assert better_than(32.0, jumps, "vertical") == 50
    assert better_than(32.0, [], "vertical") is None


def _wr(name: str, year: int, forty: float | None, weight: int = 200) -> Prospect:
    return Prospect(year, name, "WR", "State", 73, weight, forty=forty)


def test_built_alike_is_three_earlier_players_with_a_record_behind_them() -> None:
    classes = DraftClasses(
        (
            _wr("New", 2026, 4.40),
            _wr("Twin", 2015, 4.40),
            _wr("Near", 2016, 4.45),
            _wr("Far", 2017, 4.90, 240),
            _wr("Close", 2018, 4.42),
            _wr("Too new", 2025, 4.40),
            _wr("No time", 2014, None),
        )
    )
    (row,) = classes.year(2026)
    assert [p.name for p in row.alike] == ["Twin", "Close", "Near"]
    assert row.percents["forty"] == 60  # beats 4.42, 4.45 and 4.90 of the five before


def test_who_did_not_run_has_no_forty_and_no_percent() -> None:
    classes = DraftClasses((_wr("A", 2026, None), _wr("B", 2015, 4.5), _wr("C", 2015, 4.6)))
    answer = shown(classes, None)
    assert answer.year == 2026
    assert answer.years == (2026, 2015)
    assert answer.players[0].tests == ()
    assert shown(classes, 1987).year == 2026
    assert shown(None, None).year is None


def test_the_files_are_read_in_spring_or_when_nothing_is_held(tmp_path: Path) -> None:
    players = tuple(_wr(f"P{i}", 2020, 4.5) for i in range(1000))
    today = date(2026, 12, 28)
    keeper = ClassKeeper(tmp_path, fetch=lambda: players, today=lambda: today)
    assert keeper.due()
    assert keeper.refresh()
    assert not keeper.due()
    again = ClassKeeper(tmp_path, fetch=lambda: (), today=lambda: date(2027, 3, 1))
    assert again.due()
    assert not again.refresh()  # a thin file changes nothing
    assert again.classes is not None
    assert len(again.classes.players) == 1000
