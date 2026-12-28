"""Win chances for survivor pools (#2238): a game's chance from its line, a later week's
from the clubs' strengths, byes, played weeks, and the route."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from ontheclock.config import Settings
from ontheclock.lineups import nfl_bracket, win_chances
from ontheclock.main import create_app
from tests.conftest import FakeSleeperAPI


def row(
    week: int,
    home: str,
    away: str,
    *,
    line: float | None = None,
    score: tuple[int, int] | None = None,
    game_type: str = "REG",
    location: str = "Home",
) -> dict[str, str]:
    return {
        "season": "2026",
        "week": str(week),
        "game_type": game_type,
        "home_team": home,
        "away_team": away,
        "home_score": "" if score is None else str(score[0]),
        "away_score": "" if score is None else str(score[1]),
        "spread_line": "" if line is None else str(line),
        "location": location,
    }


SEASON = [
    row(1, "KC", "DEN", line=7.0, score=(30, 10)),
    row(1, "BUF", "MIA", line=3.0, score=(10, 10)),
    row(2, "DEN", "BUF", line=-2.5),
    row(2, "MIA", "KC", line=-6.0),
    row(3, "KC", "BUF"),
    row(3, "DEN", "MIA", location="Neutral"),
    row(4, "KC", "MIA"),
]


def cells(rows: list[dict[str, str]] = SEASON) -> win_chances.Grid:
    found = win_chances.grid(rows, 2026)
    assert found is not None
    return found


def test_the_two_chances_of_a_game_add_to_one() -> None:
    found = cells()
    for club, weeks in found.clubs.items():
        for week, cell in weeks.items():
            other = found.clubs[cell.opponent][week]
            assert other.opponent == club
            assert cell.chance + other.chance == pytest.approx(1.0)


def test_a_line_gives_the_chance_and_later_weeks_come_from_strengths() -> None:
    found = cells()
    assert found.week == 2
    kc = found.clubs["KC"]
    assert kc[1].chance == pytest.approx(nfl_bracket.win_chance(7.0))
    assert kc[1].lined
    assert kc[1].won is True
    assert kc[2].won is None
    assert not kc[3].lined
    assert kc[3].chance > 0.5  # the stronger club, at home
    assert 4 not in found.clubs["BUF"]  # a week off
    assert found.clubs["DEN"][3].neutral


def test_a_tie_is_not_won() -> None:
    assert cells().clubs["BUF"][1].won is False
    assert cells().clubs["MIA"][1].won is False


def test_no_schedule_or_no_line_yet_is_waiting() -> None:
    assert win_chances.grid([], 2026) is None
    assert win_chances.grid([row(1, "KC", "DEN")], 2026) is None
    assert win_chances.grid(SEASON, 2027) is None


def test_playoff_games_are_left_out_and_a_finished_season_is_over() -> None:
    rows = [
        row(1, "KC", "DEN", line=1.0, score=(3, 0)),
        row(19, "KC", "BUF", line=2.0, game_type="WC"),
    ]
    found = cells(rows)
    assert found.week == 19
    assert set(found.clubs) == {"KC", "DEN"}


def api(
    monkeypatch: pytest.MonkeyPatch, fake: FakeSleeperAPI, rows: list[dict[str, str]] | None
) -> TestClient:
    async def kept(_: object) -> list[dict[str, str]] | None:
        return rows

    fake.responses["/state/nfl"] = {"season": "2026", "season_type": "regular", "week": 2}
    monkeypatch.setattr("ontheclock.waivers.matchup.GameLines.rows", kept)
    return TestClient(create_app(Settings(environment="test", api_requests_per_minute=1000)))


def test_the_route_lists_each_club_and_its_weeks(
    monkeypatch: pytest.MonkeyPatch, fake_sleeper: FakeSleeperAPI
) -> None:
    with api(monkeypatch, fake_sleeper, SEASON) as client:
        body = client.get("/api/v1/win-chances").json()
    assert (body["season"], body["status"], body["week"]) == (2026, "open", 2)
    assert [c["team"] for c in body["clubs"]] == ["BUF", "DEN", "KC", "MIA"]
    assert [w["week"] for w in body["clubs"][2]["weeks"]] == [1, 2, 3, 4]


@pytest.mark.parametrize(
    ("rows", "status"),
    [([], "waiting"), ([row(18, "KC", "DEN", line=1.0, score=(1, 0))], "over")],
)
def test_the_route_before_and_after_the_season(
    monkeypatch: pytest.MonkeyPatch,
    fake_sleeper: FakeSleeperAPI,
    rows: list[dict[str, str]],
    status: str,
) -> None:
    with api(monkeypatch, fake_sleeper, rows) as client:
        body = client.get("/api/v1/win-chances").json()
    assert body["status"] == status
    assert body["week"] <= 18


def test_the_route_says_when_the_schedule_cant_be_read(
    monkeypatch: pytest.MonkeyPatch, fake_sleeper: FakeSleeperAPI
) -> None:
    with api(monkeypatch, fake_sleeper, None) as client:
        assert client.get("/api/v1/win-chances").status_code == 503
