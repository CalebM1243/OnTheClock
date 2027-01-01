"""A club's off-season: who left, who came, and the work left behind (#2716)."""

from __future__ import annotations

from datetime import UTC, date, datetime
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from fastapi.testclient import TestClient

from ontheclock.adapters.espn.players import SleeperPlayer
from ontheclock.api import nfl_team as api
from ontheclock.config import Settings
from ontheclock.domain.enums import Position
from ontheclock.domain.nfl import NFL_TEAMS
from ontheclock.draft_class import DraftClasses, Prospect
from ontheclock.main import create_app
from ontheclock.off_season import by_player, off_season


def player(pid: str, team: str | None, position: Position = Position.WR) -> SleeperPlayer:
    return SleeperPlayer(
        player_id=pid,
        name=f"Player {pid}",
        position=position,
        team=team,
        espn_id=None,
        birth_date=None,
    )


TOTALS = {"KC": [500.0, 400.0], "SF": [400.0, 500.0], "NE": [500.0, 500.0]}
USED = {
    ("left", "KC"): [100.0, 0.0],
    ("unsigned", "KC"): [50.0, 100.0],
    ("back", "KC"): [80.0, 0.0],
    ("came", "SF"): [40.0, 5.0],
    ("traded", "KC"): [30.0, 0.0],
    ("traded", "NE"): [70.0, 0.0],
    ("unlisted", "KC"): [60.0, 0.0],
    ("idle", "KC"): [0.0, 0.0],
}
PLAYERS = {
    "left": player("left", "SF"),
    "unsigned": player("unsigned", None, Position.RB),
    "back": player("back", "KC"),
    "came": player("came", "KC"),
    "traded": player("traded", "NE"),
    "idle": player("idle", "SF"),
}


def test_who_left_and_came_and_what_is_free() -> None:
    found = off_season("KC", by_player(USED), TOTALS, PLAYERS)
    assert [(m.player_id, m.other) for m in found.gone] == [
        ("unsigned", None),
        ("left", "SF"),
        ("traded", "NE"),
    ]
    # A trade during the season: his share of the club he left, and only that.
    assert found.gone[2].target_share == 0.06
    assert [(m.player_id, m.other, m.target_share) for m in found.new] == [("came", "SF", 0.1)]
    assert (found.targets_free, found.carries_free) == (0.36, 0.25)


def test_the_club_he_finished_with_does_not_call_him_new() -> None:
    found = off_season("NE", by_player(USED), TOTALS, PLAYERS)
    assert found.new == ()
    assert found.gone == ()


def test_a_club_with_no_change_has_nothing_free() -> None:
    found = off_season("NE", by_player({("back", "KC"): [8.0, 0.0]}), TOTALS, PLAYERS)
    assert (found.gone, found.new, found.targets_free) == ((), (), 0.0)


@pytest.mark.parametrize(
    ("day", "playing"),
    [
        (date(2027, 1, 10), True),
        (date(2027, 1, 11), False),
        (date(2027, 9, 8), False),
        (date(2027, 9, 9), True),
        (date(2026, 12, 28), True),
    ],
)
def test_when_a_season_is_being_played(day: date, playing: bool) -> None:
    assert api.playing(day) is playing


def stat(pid: str, club: str, targets: int, carries: int = 0) -> dict[str, str]:
    return {
        "season_type": "REG",
        "team": club,
        "player_id": pid,
        "position": "WR",
        "targets": str(targets),
        "carries": str(carries),
    }


class FakeCache:
    def __init__(self, root: Path) -> None:
        pass

    def entry(self, name: str, season: int | None = None) -> Any:
        return SimpleNamespace(sha256=name)

    def rows(self, name: str, season: int) -> Any:
        clubs = [stat("filler", club, 100, 100) for club in sorted(NFL_TEAMS)]
        return iter([*clubs, stat("g1", "KC", 100), stat("g2", "SF", 25)])


LISTED = {
    "1": player("1", "SF"),
    "2": player("2", "KC"),
    "9": SleeperPlayer(
        player_id="9",
        name="New Rookie",
        position=Position.WR,
        team="KC",
        espn_id=None,
        birth_date=None,
    ),
}


def serve(monkeypatch: pytest.MonkeyPatch, tmp_path: Path, path: str) -> Any:
    monkeypatch.setattr(api, "Cache", FakeCache)
    monkeypatch.setattr(api, "gsis_ids", lambda cache: {"g1": "1", "g2": "2"})
    app = create_app(
        Settings(environment="test", api_requests_per_minute=100_000, own_week_dir=tmp_path)
    )
    year = datetime.now(UTC).year
    rookie = Prospect(year, "New Rookie", "WR", "State", 72, 200, round=1, pick=20, club="KAN")
    with TestClient(app) as client:
        app.state.sleeper_players = SimpleNamespace(
            positions=lambda: LISTED,
            depth=lambda: {},
            conditions=lambda: {},
            seen_at=None,
        )
        app.state.draft_class = SimpleNamespace(classes=DraftClasses((rookie,)))
        return client.get(path).json()


def test_the_club_page_has_its_off_season(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    found = serve(monkeypatch, tmp_path, "/api/v1/nfl/teams/KC")["offSeason"]
    assert found["season"] == datetime.now(UTC).year - 1
    assert [(m["playerId"], m["other"], m["targetShare"]) for m in found["gone"]] == [
        ("1", "SF", 0.5)
    ]
    assert [(m["playerId"], m["other"]) for m in found["new"]] == [("2", "SF")]
    assert found["rookies"] == [
        {"name": "New Rookie", "position": "WR", "round": 1, "pick": 20, "playerId": "9"}
    ]
    assert found["targetsFree"] == 0.5


def test_the_table_of_all_clubs_equals_the_club_pages(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    table = serve(monkeypatch, tmp_path, "/api/v1/nfl/open-work")
    assert [row["team"] for row in table["clubs"]] == sorted(NFL_TEAMS)
    for code in ("KC", "SF", "NE"):
        page = serve(monkeypatch, tmp_path, f"/api/v1/nfl/teams/{code}")["offSeason"]
        row = next(r for r in table["clubs"] if r["team"] == code)
        assert (row["targetsFree"], row["carriesFree"]) == (
            page["targetsFree"],
            page["carriesFree"],
        )
        assert row["gone"] == (page["gone"][0] if page["gone"] else None)


def test_without_last_seasons_numbers_there_is_nothing(tmp_path: Path) -> None:
    app = create_app(Settings(environment="test", own_week_dir=tmp_path))
    with TestClient(app) as client:
        app.state.sleeper_players = SimpleNamespace(positions=lambda: LISTED)
        answer = client.get("/api/v1/nfl/open-work").json()
    assert (answer["season"], answer["clubs"]) == (None, [])
