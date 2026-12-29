"""The draft class (#2234): joining the two files, percents, players built alike, keeping."""

from __future__ import annotations

from dataclasses import replace
from datetime import date
from pathlib import Path

from fastapi.testclient import TestClient
from pydantic import SecretStr

from ontheclock import nfl_team
from ontheclock.adapters.espn.players import SleeperPlayer
from ontheclock.api.draft_class import shown, teammates
from ontheclock.config import Settings
from ontheclock.domain.enums import Position
from ontheclock.domain.nfl import listed_match
from ontheclock.draft_class import (
    ClassKeeper,
    DraftClasses,
    Prospect,
    better_than,
    inches,
    joined,
)
from ontheclock.main import create_app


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


def _charts(club: str) -> tuple[nfl_team.Group, ...]:
    assert club == "KC"
    names = ("Old Hand", "New Man Jr.", "Second", "Third", "Fourth")
    spots = tuple(
        nfl_team.Spot(str(n), name, n, None, None, False, None, None)
        for n, name in enumerate(names, start=1)
    )
    return (nfl_team.Group("QB", ()), nfl_team.Group("WR", spots))


def _drafted(name: str, year: int, club: str | None = "KAN") -> Prospect:
    return Prospect(year, name, "WR", "State", 73, 200, round=1, pick=9, club=club)


def test_the_newest_class_names_who_else_is_at_the_position_on_his_club() -> None:
    classes = DraftClasses((_drafted("New Man", 2026), _drafted("Old Man", 2025)))
    (new,) = shown(classes, 2026, _charts).players
    assert new.teammates == ("Old Hand", "Second", "Third")
    assert new.teammate_ids == ("1", "3", "4")  # beside each name, his own left out
    (old,) = shown(classes, 2025, _charts).players
    assert old.teammates == ()  # today's chart says nothing about an earlier class
    assert shown(classes, 2026).players[0].teammates == ()


def test_no_teammates_without_a_pick_or_a_club_we_know() -> None:
    for player in (_wr("Undrafted", 2026, 4.4), _drafted("Gone", 2026, "OAKLAND")):
        assert teammates(player, _charts) == ()


class _Held:
    """Sleeper's list as held, with one receiver on the Chiefs."""

    def positions(self) -> dict[str, SleeperPlayer]:
        return {"1": SleeperPlayer("1", "Old Hand", Position.WR, "KC")}

    def depth(self) -> dict[str, tuple[str, int]]:
        return {"1": ("WR", 1)}

    def conditions(self) -> dict[str, object]:
        return {}


def test_only_a_signed_in_caller_is_told_who_else_is_on_the_chart() -> None:
    app = create_app(
        Settings(environment="test", api_token=SecretStr("k" * 40), api_requests_per_minute=1000)
    )
    with TestClient(app) as api:
        app.state.sleeper_players = _Held()
        app.state.draft_class.classes = DraftClasses((_drafted("New Man", 2026),))
        out = api.get("/api/v1/draft-class")
        wrong = api.get("/api/v1/draft-class", headers={"Authorization": "Bearer nope"})
        signed = api.get("/api/v1/draft-class", headers={"Authorization": f"Bearer {'k' * 40}"})
    assert out.json()["players"][0]["teammates"] == []
    assert wrong.status_code == 200
    assert wrong.json()["players"][0]["teammates"] == []
    assert signed.json()["players"][0]["teammates"] == ["Old Hand"]
    assert out.headers["Cache-Control"].startswith("public")
    assert signed.headers["Cache-Control"].startswith("private")
    assert "Cookie" in signed.headers["Vary"]


def test_the_newest_classs_picks_carry_sleepers_id_when_one_man_fits() -> None:
    listed = {
        "9": SleeperPlayer("9", "New Man Jr.", Position.WR, "KC"),
        "8": SleeperPlayer("8", "Old Man", Position.WR, "KC"),
    }
    classes = DraftClasses((_drafted("New Man", 2026), _drafted("Old Man", 2025)))
    match = listed_match(listed)
    assert shown(classes, 2026, match=match).players[0].sleeper_id == "9"
    assert shown(classes, 2025, match=match).players[0].sleeper_id is None
    assert shown(classes, 2026).players[0].sleeper_id is None
    undrafted = DraftClasses((_wr("New Man", 2026, 4.4),))
    assert shown(undrafted, 2026, match=match).players[0].sleeper_id is None


def test_a_man_built_alike_carries_sleepers_id_in_any_class_when_signed_in() -> None:
    listed = {"7": SleeperPlayer("7", "Old Hand", Position.WR, "KC")}
    old = replace(_drafted("Old Hand", 2019), forty=4.4, games=80)
    new = tuple(replace(_drafted(f"Man {y}", y), forty=4.5) for y in (2026, 2027))
    classes = DraftClasses((old, *new))
    for year in (2027, 2026):
        (man,) = shown(classes, year, match=listed_match(listed)).players
        assert [(a.name, a.sleeper_id) for a in man.alike] == [("Old Hand", "7")]
        (visitor,) = shown(classes, year).players
        assert [a.sleeper_id for a in visitor.alike] == [None]


def test_a_visitor_with_no_key_is_never_counted_as_a_wrong_one() -> None:
    app = create_app(
        Settings(environment="test", api_token=SecretStr("k" * 40), api_requests_per_minute=1000)
    )
    with TestClient(app) as api:
        app.state.draft_class.classes = DraftClasses((_drafted("New Man", 2026),))
        for _ in range(30):
            assert api.get("/api/v1/draft-class").status_code == 200
        # A gated page still answers 401, not "too many wrong keys".
        assert api.get("/api/v1/nfl/teams/KC").status_code == 401
