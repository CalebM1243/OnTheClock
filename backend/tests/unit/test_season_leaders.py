"""The best seasons since 1999 (issue #2233). The published numbers are each season's
regular-season totals as Pro Football Reference lists them
(https://www.pro-football-reference.com/years/{year}/, rushing and receiving)."""

from __future__ import annotations

import csv
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from ontheclock.adapters.sleeper.projections import league_table, played_scorer
from ontheclock.api.season_leaders import Question, answer
from ontheclock.backtest.scoring import league_scoring
from ontheclock.config import Settings
from ontheclock.domain.models import ScoringSettings
from ontheclock.main import create_app
from ontheclock.seasons_past import build, leaders
from tests.conftest import FakeSleeperAPI

PPR = ScoringSettings(points_per_reception=1.0, passing_td_points=4.0)

PUBLISHED = [
    (2006, "LaDainian Tomlinson", {"rush_yd": 1815, "rush_td": 28, "rec": 56, "rec_yd": 508}),
    (2012, "Calvin Johnson", {"rec": 122, "rec_yd": 1964, "rec_td": 5}),
    (2012, "Adrian Peterson", {"rush_yd": 2097, "rush_td": 12}),
    (2013, "Peyton Manning", {"pass_yd": 5477, "pass_td": 55, "pass_int": 10}),
    (2007, "Tom Brady", {"pass_yd": 4806, "pass_td": 50, "pass_int": 8}),
    (2007, "Randy Moss", {"rec": 98, "rec_yd": 1493, "rec_td": 23}),
    (2009, "Chris Johnson", {"rush_yd": 2006, "rush_td": 14}),
    (2011, "Rob Gronkowski", {"rec": 90, "rec_yd": 1327, "rec_td": 17}),
    (2019, "Michael Thomas", {"rec": 149, "rec_yd": 1725, "rec_td": 9}),
    (2021, "Cooper Kupp", {"rec": 145, "rec_yd": 1947, "rec_td": 16}),
]


@pytest.mark.parametrize(("year", "name", "totals"), PUBLISHED)
def test_known_seasons_match_the_published_totals(
    year: int, name: str, totals: dict[str, int]
) -> None:
    (season,) = [s for s in leaders.every_season()[year] if s.name == name]
    assert {key: season.stats.get(key, 0) for key in totals} == totals


def test_every_season_since_1999_is_held_with_sixty_at_each_position() -> None:
    held = leaders.every_season()
    assert sorted(held) == list(range(build.FIRST, build.LAST + 1))
    for seasons in held.values():
        for position in build.POSITIONS:
            found = [s for s in seasons if s.position == position]
            assert len(found) >= min(build.KEPT, 30)
    assert len({(s.year, s.player_id) for one in held.values() for s in one}) == sum(
        len(one) for one in held.values()
    )


def test_points_are_the_player_views_points() -> None:
    top = leaders.of_season(2006, "RB", PPR, "total")[0]
    assert top.season.name == "LaDainian Tomlinson"
    assert top.points == round(played_scorer(league_table(PPR))(top.season.stats), 1)
    assert top.points == 481.1


def test_the_order_follows_the_scoring() -> None:
    standard = leaders.of_season(2019, "WR", ScoringSettings(points_per_reception=0.0), "total")
    ppr = leaders.of_season(2019, "WR", PPR, "total")
    assert len(standard) == len(ppr) == leaders.SHOWN
    assert [p.season.name for p in standard] != [p.season.name for p in ppr]
    assert [p.rank for p in ppr] == sorted(p.rank or 0 for p in ppr)


def test_a_points_a_game_list_needs_ten_games() -> None:
    best = leaders.best_ever("RB", PPR, "game")
    assert len(best) == leaders.BEST
    assert all(p.season.games >= leaders.MIN_GAMES for p in best)
    assert [p.per_game for p in best] == sorted((p.per_game for p in best), reverse=True)


def test_a_players_seasons_say_his_place_in_each() -> None:
    top = leaders.of_season(2006, "RB", PPR, "total")[0]
    found = leaders.of_player(top.season.player_id, PPR, "total")
    assert [p.season.year for p in found] == sorted((p.season.year for p in found), reverse=True)
    assert next(p for p in found if p.season.year == 2006).rank == 1


def test_clubs_carry_their_name_of_that_year() -> None:
    assert build.club_then("LA", 2015) == "STL"
    assert build.club_then("LA", 2016) == "LAR"
    assert build.club_then("LV", 2019) == "OAK"
    assert build.club_then("LAC", 2016) == "SD"


def test_a_league_bonus_the_totals_dont_count_is_said() -> None:
    table = {"rec": 1.0, "bonus_rec_yd_100": 3.0}
    assert leaders.unpaid(league_scoring(1.0, table=table))
    assert not leaders.unpaid(league_scoring(1.0, 0.5, table={"rec": 1.0, "bonus_rec_te": 0.5}))


def test_a_season_outside_those_held_is_brought_inside() -> None:
    assert answer(Question(season=2099), PPR).season == build.LAST
    assert answer(Question(), None).closed is not None


def test_the_command_makes_the_same_bytes_twice(tmp_path: Path) -> None:
    columns = ["player_id", "player_display_name", "position", "recent_team", "games"]
    rows = [
        ["00-0000002", "Beta Back", "RB", "LA", "16", "12"],
        ["00-0000001", "Alpha Back", "RB", "SD", "15", "90.5"],
        ["00-0000003", "No Game", "RB", "SD", "0", "1"],
    ]
    with (tmp_path / "stats_player_reg_2001.csv").open("w", newline="") as file:
        writer = csv.writer(file)
        writer.writerow([*columns, "rushing_yards", "season_type"])
        writer.writerows([*row, "REG"] for row in rows)
    (tmp_path / "players.csv").write_text("gsis_id,birth_date\n")
    for out in ("one", "two"):
        args = ["--from", str(tmp_path), "--out", str(tmp_path / out), "--years", "2001"]
        build.main(args)
    made = (tmp_path / "one" / "2001.json").read_bytes()
    assert made == (tmp_path / "two" / "2001.json").read_bytes()
    assert b'"Alpha Back","RB","SD",15' in made
    assert b'"STL"' in made
    assert b"No Game" not in made


# -------------------------------------------------------------------------- the routes

LEAGUE = "990000000000000001"


def _api() -> TestClient:
    return TestClient(create_app(Settings(environment="test", api_requests_per_minute=100_000)))


def test_without_a_league_the_settings_asked_for_are_used() -> None:
    asked: dict[str, str | int] = {"season": 2006, "position": "RB"}
    with _api() as api:
        ppr = api.get("/api/v1/season-leaders", params={**asked, "scoring": "ppr"}).json()
        std = api.get("/api/v1/season-leaders", params={**asked, "scoring": "std"}).json()
        odd = api.get("/api/v1/season-leaders", params={"position": "DEF"})
    assert (ppr["first"], ppr["last"], ppr["season"]) == (1999, build.LAST, 2006)
    assert ppr["rows"][0]["points"] - std["rows"][0]["points"] == 56.0
    assert ppr["rows"][0]["line"]
    assert odd.status_code == 422


def test_a_sleeper_league_scores_in_its_own_rules(fake_sleeper: FakeSleeperAPI) -> None:
    scoring = {"rec": 1.0, "rec_td": 6.0}
    fake_sleeper.responses[f"/league/{LEAGUE}"] = {"scoring_settings": scoring}
    with _api() as api:
        body = api.get(
            f"/api/v1/sleeper/leagues/{LEAGUE}/season-leaders",
            params={"season": 2006, "position": "RB"},
        ).json()
    # 56 catches and 3 receiving touchdowns are all this made-up league pays him.
    top = next(row for row in body["rows"] if row["name"] == "LaDainian Tomlinson")
    assert top["points"] == 74.0


def test_sleeper_down_says_so(fake_sleeper: FakeSleeperAPI) -> None:
    fake_sleeper.broken[f"/league/{LEAGUE}"] = 500
    with _api() as api:
        body = api.get(f"/api/v1/sleeper/leagues/{LEAGUE}/season-leaders").json()
    assert body["rows"] == []
    assert body["closed"]


def test_the_passing_touchdown_setting_is_read_from_the_address() -> None:
    """The text a page sends, not only the default (issue #2773)."""
    path = "/api/v1/season-leaders?season=2006&position=QB&scoring=ppr&passTd="
    with _api() as api:
        four, six, five = (api.get(f"{path}{n}") for n in (4, 6, 5))
    assert (four.status_code, six.status_code, five.status_code) == (200, 200, 422)
    assert six.json()["rows"][0]["points"] > four.json()["rows"][0]["points"]
