"""How each offense plays (issue #2231). The sample is every play of 2026's first two games
(nflverse, CC BY 4.0), with only the columns read; the rest is made up."""

from __future__ import annotations

import csv
from dataclasses import replace
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient

from ontheclock.config import Settings
from ontheclock.lineups import offenses
from ontheclock.lineups.play_reader import PlayKeeper
from ontheclock.main import create_app

SAMPLE = Path(__file__).parents[1] / "fixtures" / "nflverse" / "plays_two_games.csv"


def _plays() -> list[dict[str, str]]:
    with SAMPLE.open(newline="") as file:
        return list(csv.DictReader(file))


def _counted() -> dict[str, Any]:
    return offenses.count(iter(_plays()), {})


def test_plays_sacks_and_points_match_the_club_file() -> None:
    # nflverse's club file for the two games: passes thrown + sacks + carries, less the
    # kneels (three each for ARI and PIT), then sacks, then the final score.
    games = _counted()["games"]["1"]
    found = {club: (g["plays"], g["sacks"], g["points"]) for club, g in games.items()}
    assert found == {
        "ARI": (37 + 1 + 34 - 3, 1, 26),
        "ATL": (22 + 4 + 31, 4, 13),
        "LAC": (27 + 3 + 21, 3, 14),
        "PIT": (41 + 2 + 21 - 3, 2, 20),
    }
    ari = offenses.figures([games["ARI"]])
    assert ari.pass_share == round(100 * 39 / 69, 1)
    assert ari.pace is not None
    assert 20 < ari.pace < 45


def test_who_gets_the_ball_by_position() -> None:
    plays = _plays()
    throws = [p for p in plays if p["pass_attempt"] == "1" and p["receiver_player_id"]]
    runs = [p for p in plays if p["rush_attempt"] == "1" and p["rusher_player_id"]]
    positions = {p["receiver_player_id"]: "TE" for p in throws}
    positions |= {p["rusher_player_id"]: "RB" for p in runs}
    games = offenses.count(iter(plays), positions)["games"]["1"]
    found = offenses.figures([games["ARI"]])
    assert found.first_back_share is not None
    assert 0 < found.first_back_share <= 100
    assert (found.wr_share or 0) + (found.te_share or 0) + (found.rb_share or 0) <= 100


def _game(plays: int, points: int) -> dict[str, Any]:
    return vars(offenses.Game(plays=plays, points=points))


def test_the_last_four_games_a_bye_and_a_renamed_code() -> None:
    kept = {
        "through": 6,
        "games": {str(w): {"LAR": _game(60 + w, w)} for w in (1, 2, 3, 5, 6)},
    }
    season, recent = offenses.by_club(kept)["LAR"]
    assert (season.games, recent.games) == (5, 4)
    assert recent.points == 4.0
    renamed = [{**p, "posteam": "LA", "home_team": "LA"} for p in _plays()[:20]]
    assert "LAR" in offenses.count(iter(renamed), {})["games"]["1"]
    assert "LA" not in offenses.count(iter(renamed), {})["games"]["1"]


def test_week_one_alone_and_a_scoreless_offense() -> None:
    found = offenses.figures([_game(50, 0)])
    assert (found.points, found.pass_share, found.pace, found.over_expected) == (0, 0, None, None)
    assert found.wr_share is None


def test_a_sentence_only_for_the_first_and_the_last() -> None:
    base = offenses.figures([_game(60, 20)])
    clubs = {
        "AAA": replace(base, points=31.0),
        "BBB": replace(base, points=20.0),
        "CCC": replace(base, points=10.0),
    }
    assert offenses.sentences(clubs) == {
        "AAA": "Scores the most points a game.",
        "CCC": "Scores the fewest points a game.",
    }
    assert offenses.sentences({"AAA": base, "BBB": base, "CCC": base}) == {}


def test_the_answer_with_last_season_beside_it(tmp_path: Path) -> None:
    app = create_app(Settings(environment="test"))
    now = PlayKeeper(None, lambda season, seen: None)
    then = PlayKeeper(None, lambda season, seen: None)
    now.held = {**_counted(), "season": 2026, "etag": "a"}
    then.held = {**_counted(), "season": 2025, "etag": "b"}
    with TestClient(app) as api:
        app.state.offenses = (now, then)
        body = api.get("/api/v1/offenses").json()
        then.held = {**then.held, "season": 2026}
        same = api.get("/api/v1/offenses").json()
    assert (body["season"], body["lastSeason"]) == (2026, 2025)
    assert [t["team"] for t in body["teams"]] == ["ARI", "ATL", "LAC", "PIT"]
    assert body["teams"][0]["lastSeason"]["points"] == 26.0
    assert same["lastSeason"] is None


def test_nothing_counted_yet() -> None:
    with TestClient(create_app(Settings(environment="test"))) as api:
        body = api.get("/api/v1/offenses").json()
    assert body == {"season": None, "through": None, "lastSeason": None, "teams": []}


def test_the_sample_has_the_columns_read() -> None:
    assert set(_plays()[0]) == set(offenses.COLUMNS)
