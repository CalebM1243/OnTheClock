"""The record book (issue #2202), worked by hand."""

from __future__ import annotations

from typing import Any, cast

from fastapi.testclient import TestClient

from ontheclock.adapters.sleeper import SleeperClient
from ontheclock.config import Settings
from ontheclock.main import create_app
from ontheclock.rivalry.compute import Game, rivalries
from ontheclock.rivalry.records import WORDS, Entries, Mark, fallen, record_book
from ontheclock.rivalry.service import RivalryService
from ontheclock.rivalry.sleeper import read_games, read_season_names

GAMES = (
    Game(2025, 1, 1, 2, 120.0, 100.0),
    Game(2025, 1, 3, 4, 90.0, 89.5),
    Game(2025, 2, 1, 3, 150.0, 140.0),
    Game(2025, 2, 2, 4, 60.0, 0.0),  # team 4 set no lineup
    Game(2026, 1, 1, 4, 200.0, 70.0),
    Game(2026, 1, 2, 3, 80.0, 80.0),
)


def records(mine: int | None = None) -> dict[str, Entries]:
    book = record_book(GAMES, mine)
    assert book is not None
    return {e.key: e for e in book.records}


def holder(key: str) -> tuple[int, int, int | None, float]:
    m: Mark = records()[key].top[0]
    return m.team, m.season, m.week, m.value


def test_each_record_goes_to_the_week_that_made_it() -> None:
    assert holder("most_week") == (1, 2026, 1, 200.0)
    assert holder("fewest_week") == (2, 2025, 2, 60.0)  # a 0 is no lineup, not a record
    assert holder("biggest_win") == (1, 2026, 1, 130.0)
    assert holder("closest_win") == (3, 2025, 1, 0.5)  # a tie is nobody's win
    assert holder("most_in_loss") == (3, 2025, 2, 140.0)
    assert holder("fewest_in_win") == (2, 2025, 2, 60.0)
    assert holder("highest_game") == (1, 2025, 2, 290.0)
    assert holder("lowest_game") == (2, 2026, 1, 160.0)
    assert holder("most_season") == (1, 2025, None, 270.0)
    assert holder("best_start") == (1, 2025, None, 2.0)


def test_a_season_still_being_played_never_has_the_fewest_points() -> None:
    assert all(m.season == 2025 for m in records()["fewest_season"].top)


def test_places_tied_with_the_third_all_show() -> None:
    games = [Game(2025, w, 1, 2, 100.0, 90.0) for w in range(1, 9)]
    book = record_book(games)
    assert book is not None
    most = next(e for e in book.records if e.key == "most_week")
    assert len(most.top) == 6
    assert [m.week for m in most.top] == [1, 2, 3, 4, 5, 6]


def test_your_own_best_and_broken_this_season() -> None:
    found = records(mine=3)
    assert found["most_week"].yours is not None
    assert found["most_week"].yours.value == 140.0
    assert found["most_week"].broken_this_season
    assert not found["highest_game"].broken_this_season
    assert found["biggest_win"].yours is not None


def test_a_first_season_breaks_nothing() -> None:
    book = record_book(GAMES[:4])
    assert book is not None
    assert not any(e.broken_this_season for e in book.records)
    assert (book.first_season, book.last_season) == (2025, 2025)


def test_each_teams_best_week_best_first() -> None:
    book = record_book(GAMES)
    assert book is not None
    assert [(m.team, m.value) for m in book.team_bests] == [
        (1, 200.0),
        (3, 140.0),
        (2, 100.0),
        (4, 89.5),
    ]


def test_no_games_is_no_book() -> None:
    assert record_book(()) is None


def test_it_agrees_with_rivalries_biggest_and_closest() -> None:
    found = rivalries(GAMES)
    assert records()["biggest_win"].top[0].value == round(found.blowouts[0].margin, 2)
    assert records()["closest_win"].top[0].value == round(
        min(g.margin for g in found.closest if g.winner is not None), 2
    )


def test_the_records_that_fell_in_a_week() -> None:
    assert ("most_week", 1, 200.0) in fallen(GAMES, 2026, 1)
    assert fallen(GAMES, 2025, 1) == []  # nothing stood before the first week


class Seasons:
    """Two seasons: the older one scored a reception differently and named a team."""

    async def get_raw_nfl_state(self) -> Any:
        return {"season": "2026", "season_type": "post", "week": 18}

    async def get_raw(self, path: str) -> Any:
        parts = path.strip("/").split("/")
        old = parts[1] == "1"
        if len(parts) == 2:
            return {
                "season": "2025" if old else "2026",
                "status": "complete",
                "previous_league_id": None if old else "1",
                "settings": {"last_scored_leg": 1},
                "scoring_settings": {"rec": 1.0 if old else 0.5},
                "roster_positions": ["QB", "BN"],
            }
        if parts[-1] == "rosters":
            return [{"roster_id": 1, "owner_id": "a"}, {"roster_id": 2, "owner_id": "b"}]
        if parts[-1] == "users":
            name = "Old Name" if old else "New Name"
            return [{"user_id": "a", "display_name": "Ann", "metadata": {"team_name": name}}]
        return [
            {"roster_id": 1, "matchup_id": 1, "points": 100.0},
            {"roster_id": 2, "matchup_id": 1, "points": 90.0},
        ]


async def test_past_names_and_other_rules_are_read() -> None:
    client = cast(SleeperClient, Seasons())
    found = await read_games(client, "2")
    assert found.team_names == {1: "New Name"}
    assert await read_season_names(client, found.past) == {2025: {1: "Old Name"}}
    assert found.other_rules == (2025,)


def test_the_sleeper_route_names_teams_and_no_person() -> None:
    app = create_app(Settings(environment="test"))
    with TestClient(app) as api:
        app.state.rivalries = RivalryService(cast(SleeperClient, Seasons()))
        got = api.get("/api/v1/sleeper/leagues/2/records")
    assert got.status_code == 200, got.text
    body = got.json()
    assert body["seasonNames"]["2025"] == {"1": "Old Name"}
    assert body["otherRules"] == [2025]
    assert "Ann" not in got.text


def test_an_espn_league_needs_a_read_first() -> None:
    app = create_app(Settings(environment="test"))
    sent = {
        "teams": [1, 2],
        "myTeam": 2,
        "seasons": [
            {
                "season": 2026,
                "games": [{"week": 1, "home": 1, "away": 2, "homeScore": 90, "awayScore": 99}],
            }
        ],
    }
    with TestClient(app) as api:
        path = "/api/v1/espn/leagues/77"
        assert api.get(f"{path}/records").status_code == 404
        assert api.post(f"{path}/rivalries", json=sent).status_code == 200
        body = api.get(f"{path}/records").json()
    assert body["myTeam"] == 2
    assert body["records"][0]["top"][0]["team"] == 2


def test_a_recap_says_the_record_that_fell() -> None:
    games = [Game(2025, 1, 1, 2, 100.0, 90.0), Game(2025, 2, 1, 2, 130.0, 80.0)]
    assert fallen(games, 2025, 2)[0] == ("most_week", 1, 130.0)
    assert WORDS["most_week"](130.0) == "scored 130.00, the most in a week"


class LateStart(Seasons):
    """One season that began in week 2; Sleeper scored week 1 anyway."""

    async def get_raw(self, path: str) -> Any:
        parts = path.strip("/").split("/")
        if len(parts) == 2:
            return {
                "season": "2025",
                "status": "complete",
                "previous_league_id": None,
                "settings": {"last_scored_leg": 2, "start_week": 2},
            }
        if parts[-2] == "matchups":
            top = 200.0 if parts[-1] == "1" else 100.0
            return [
                {"roster_id": 1, "matchup_id": 1, "points": top},
                {"roster_id": 2, "matchup_id": 1, "points": 90.0},
            ]
        return await super().get_raw(path)


async def test_weeks_before_the_league_began_hold_no_record() -> None:
    found = await read_games(cast(SleeperClient, LateStart()), "2")
    assert [(g.week, g.points_a) for g in found.games] == [(2, 100.0)]
