"""How old the best players have been (issue #2881)."""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path

from fastapi.testclient import TestClient
from pydantic import SecretStr

from ontheclock.adapters.espn.players import SleeperIndex, SleeperPlayer
from ontheclock.api.ages import coming_season, yours
from ontheclock.config import Settings
from ontheclock.domain.enums import Position
from ontheclock.main import create_app
from ontheclock.seasons_past import ages, build, leaders


def test_age_is_counted_on_the_first_of_september() -> None:
    assert leaders.age_on(date(2000, 8, 31), 2027) == 27
    assert leaders.age_on(date(2000, 9, 1), 2027) == 27
    assert leaders.age_on(date(2000, 9, 2), 2027) == 26


def test_the_coming_season_turns_over_on_the_first_of_september() -> None:
    assert coming_season(date(2026, 12, 29)) == 2027
    assert coming_season(date(2027, 8, 31)) == 2027
    assert coming_season(date(2027, 9, 1)) == 2028


def _season(player: str, year: int, yards: int, born: date | None) -> leaders.Season:
    stats = {"rush_yd": float(yards), "pts_std": yards / 10, "gp": 16.0}
    return leaders.Season(player, player, "RB", "KC", year, 16, stats, born)


def test_who_was_there_again_is_not_known_for_the_last_season() -> None:
    born = date(1995, 1, 1)
    found = ages.best_of(
        {
            2020: [_season("stays", 2020, 900, born), _season("retires", 2020, 800, born)],
            2021: [_season("stays", 2021, 900, born), _season("unknown", 2021, 1000, None)],
        },
        "RB",
        1.0,
    )
    again = {(a.season.player_id, a.season.year): a.again for a in found}
    assert again == {("stays", 2020): True, ("retires", 2020): False, ("stays", 2021): None}
    bar = ages.bars(found)
    assert [(b.age, b.top24, b.again, b.of) for b in bar] == [(25, 2, 1, 2), (26, 1, 0, 0)]


def test_one_with_no_birth_date_is_counted_apart() -> None:
    seasons = {2020: [_season("a", 2020, 1, None)], 2021: [_season("a", 2021, 1, None)]}
    assert ages.unborn(seasons) == 1


def test_the_shipped_counts_are_those_worked_out_for_the_issue() -> None:
    for position, expected in (("RB", [43, 183, 77, 21]), ("TE", [20, 150, 91, 63])):
        best = [a for a in ages.held(position, 1.0) if a.rank <= 12]
        assert len(best) == 324
        assert [
            sum(a.age <= 22 for a in best),
            sum(23 <= a.age <= 26 for a in best),
            sum(27 <= a.age <= 29 for a in best),
            sum(a.age >= 30 for a in best),
        ] == expected


def test_your_own_are_found_by_sleeper_or_espn_id() -> None:
    index = SleeperIndex(
        [
            SleeperPlayer(
                "1", "A Back", Position.RB, "KC", espn_id=77, birth_date=date(2000, 1, 1)
            ),
            SleeperPlayer("2", "No Date", Position.WR, "KC", espn_id=78),
            SleeperPlayer("3", "A Kicker", Position.K, "KC", birth_date=date(1990, 1, 1)),
        ]
    )
    for platform, asked in (("sleeper", ["1", "2", "3", "9"]), ("espn", ["77", "78", "-16012"])):
        assert [(p.player_id, p.age) for p in yours(index, platform, asked, 2027)] == [("1", 27)]


def test_the_command_writes_each_birth_date(tmp_path: Path) -> None:
    head = "player_id,player_display_name,position,recent_team,games,rushing_yards,season_type"
    (tmp_path / "stats_player_reg_2001.csv").write_text(
        f"{head}\nx,A Back,RB,SD,16,90,REG\ny,B Back,RB,SD,16,80,REG\n"
    )
    (tmp_path / "players.csv").write_text("gsis_id,birth_date\nx,1980-02-03\ny,\n")
    build.main(["--from", str(tmp_path), "--out", str(tmp_path / "out"), "--years", "2001"])
    players = json.loads((tmp_path / "out" / "2001.json").read_text())["players"]
    assert [(p[0], p[-1]) for p in players] == [("x", "1980-02-03"), ("y", None)]


def test_the_routes_answer_with_an_account_only() -> None:
    client = TestClient(
        create_app(Settings(environment="test", api_token=SecretStr("s3cret-token")))
    )
    key = {"Authorization": "Bearer s3cret-token"}
    for path in ("/api/v1/ages", "/api/v1/ages/seasons?position=RB&age=29"):
        assert client.get(path).status_code == 401
    body = client.get("/api/v1/ages?scoring=ppr", headers=key).json()
    assert [p["position"] for p in body["positions"]] == ["QB", "RB", "WR", "TE"]
    assert (body["first"], body["last"], body["withoutBirthDate"]) == (1999, build.LAST, 0)
    rows = client.get("/api/v1/ages/seasons?position=RB&age=33&scoring=ppr", headers=key).json()
    assert rows["rows"][0]["age"] == 33
    assert client.get("/api/v1/ages/yours?players=a;b", headers=key).status_code == 422
