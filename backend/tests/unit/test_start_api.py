""" "Who should I start?" (issue #2137): the same numbers as the Lineup tab, and every
player who can't be started said so and put last."""

from __future__ import annotations

from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient

from ontheclock.adapters.sleeper.client import (
    DEFAULT_PROJECTIONS_URL,
    DEFAULT_WEEKLY_PROJECTIONS_URL,
)
from ontheclock.adapters.sleeper.projections import STANDARD
from ontheclock.config import Settings
from ontheclock.main import create_app
from ontheclock.waivers.matchup import Game, Venue, WeekLines
from tests.conftest import FakeSleeperAPI
from tests.unit.test_trades_api import LEAGUE, ME, ROUTE

START = "/api/v1/start"
NOW = datetime.now(UTC).replace(microsecond=0)
"""Real time: a doubt is judged by when the numbers were read."""
LATER = NOW + timedelta(hours=5)
GONE = NOW - timedelta(hours=2)
OUTDOORS = Venue("CHI98", "Soldier Field", "outdoors", "Home")


def _row(
    pid: str, pos: str, pts: float, team: str, status: str | None = None, **stats: float
) -> Any:
    return {"player_id": pid, "stats": {"pts_std": pts, **stats}, "updated_at": 1_797_000_000_000,
            "player": {"first_name": "Player", "last_name": pid, "position": pos, "team": team,
                       "injury_status": status}}  # fmt: skip


WEEK = [
    _row("q1", "QB", 20, "KC", pass_td=2, pass_yd=250),
    _row("r1", "RB", 11, "BUF", rec=4),
    _row("w1", "WR", 9, "SF", rec=7),
    _row("t1", "TE", 7, "KC", rec=5),
    _row("qn", "WR", 12, "SF", "Questionable"),
    _row("ir", "WR", 13, "SF", "IR"),
    _row("go", "RB", 14, "DAL"),
    _row("by", "WR", 0, "DET"),
]  # fmt: skip
SEASON = [*WEEK, _row("off", "WR", 170, "MIA"), _row("zz", "RB", 100, "BUF")]


class Lines:
    def __init__(self, kickoff: datetime = LATER, *, venue: Venue | None = None) -> None:
        games: dict[str, Game] = {}
        for n, (home, away) in enumerate((("KC", "BUF"), ("SF", "PHI"))):
            games[home] = Game(3.0 + n, 44.0, True, kickoff, venue)
            games[away] = Game(-3.0 - n, 44.0, False, kickoff, venue)
        games["DAL"] = Game(None, None, True, GONE)
        games["NYG"] = Game(None, None, False, GONE)
        self.games = WeekLines(games, NOW)

    def now(self) -> datetime:
        return NOW

    async def week(self, season: int, week: int) -> WeekLines:
        return self.games

    async def byes(self, season: int) -> dict[str, int]:
        return {"DET": 9}


class Forecast:
    """Rain at Soldier Field, or nothing yet."""

    def __init__(self, mm: float) -> None:
        self.mm = mm

    async def weather(self, hour: datetime, wait: float | None = None) -> Any:
        return {"CHI98": (self.mm, 50.0)}

    def pending(self, hour: datetime) -> bool:
        return False


@pytest.fixture
def sleeper(fake_sleeper: FakeSleeperAPI) -> FakeSleeperAPI:
    fake_sleeper.responses["/state/nfl"] = {"season": "2026", "season_type": "regular", "week": 9}
    for base, rows in ((DEFAULT_WEEKLY_PROJECTIONS_URL, WEEK), (DEFAULT_PROJECTIONS_URL, SEASON)):
        fake_sleeper.router.get(url__startswith=f"{base}/projections/").mock(
            side_effect=lambda request, rows=rows: httpx.Response(200, json=rows)
        )
    return fake_sleeper


def _api(lines: Lines | None = None, **settings: Any) -> TestClient:
    settings.setdefault("api_requests_per_minute", 100_000)
    api = TestClient(create_app(Settings(environment="test", **settings)))
    api.app.state.game_lines = lines or Lines()  # type: ignore[attr-defined]
    return api


def _ask(players: str, lines: Lines | None = None, **params: str) -> dict[str, Any]:
    with _api(lines) as api:
        response = api.get(START, params={"players": players, **params})
    assert response.status_code == 200, response.text
    body: dict[str, Any] = response.json()
    return body


def _found(node: object) -> Iterator[dict[str, Any]]:
    """Every player the Lineup tab's answer names, wherever it names him."""
    if isinstance(node, dict):
        if "playerId" in node and "projected" in node:
            yield node
        for value in node.values():
            yield from _found(value)
    elif isinstance(node, list):
        for value in node:
            yield from _found(value)


@pytest.mark.parametrize(
    ("scoring", "rec", "pass_td", "te"),
    [
        ("ppr", 1.0, 4.0, 0.0),
        ("half", 0.5, 6.0, 0.0),
        ("std", 0.0, 4.0, 0.0),
        ("ppr", 1.0, 4.0, 0.5),
    ],
)
def test_the_numbers_are_the_lineup_tabs(
    sleeper: FakeSleeperAPI, scoring: str, rec: float, pass_td: float, te: float
) -> None:
    ids = ["q1", "r1", "w1", "t1"]
    table = {**STANDARD, "rec": rec, "pass_td": pass_td, "bonus_rec_te": te}
    roster = {"roster_id": 1, "owner_id": ME, "players": [*ids, "qn"],
              "settings": {"wins": 4, "losses": 4}}  # fmt: skip
    sleeper.responses.update({
        f"/league/{LEAGUE}": {
            "league_id": LEAGUE, "season": "2026",
            "roster_positions": ["QB", "RB", "WR", "TE", "BN"],
            "scoring_settings": table, "settings": {"playoff_week_start": 15},
        },
        f"/league/{LEAGUE}/rosters": [roster, {**roster, "roster_id": 2, "owner_id": "2",
                                               "players": []}],
        f"/league/{LEAGUE}/users": [{"user_id": ME, "display_name": "Me"}],
        f"/league/{LEAGUE}/matchups/9": [
            {"roster_id": 1, "matchup_id": 1, "starters": ["q1", "r1", "qn", "t1"]}
        ],
        "/user/me_user": {"user_id": ME, "username": "me_user"},
    })  # fmt: skip
    asked = {"scoring": scoring, "passTd": str(int(pass_td)), "te": f"{te:g}"}
    with _api() as api:
        lineup = api.get(f"{ROUTE}/lineup", params={"user": "me_user"})
        first = api.get(START, params={"players": "q1,r1,w1,t1", **asked}).json()
        second = api.get(START, params={"players": "qn,w1", **asked}).json()
    assert lineup.status_code == 200, lineup.text
    tab = {p["playerId"]: p for p in _found(lineup.json())}
    for row in [*first["players"], *second["players"]]:
        same = tab[row["playerId"]]
        assert (row["projected"], row["counted"]) == (same["projected"], same.get("counted"))


def test_the_most_expected_comes_first_and_a_doubt_counts_for_less(
    sleeper: FakeSleeperAPI,
) -> None:
    body = _ask("w1,qn,r1", scoring="std")
    assert (body["week"], body["message"]) == (9, None)
    assert body["asOf"] is not None
    assert [p["playerId"] for p in body["players"]] == ["r1", "w1", "qn"]
    doubted = body["players"][2]
    assert doubted["counted"] < doubted["projected"] == 12.0
    assert doubted["injury"] == "Questionable"
    first = body["players"][0]
    assert (first["name"], first["team"], first["opponent"], first["home"]) == (
        "Player r1", "BUF", "KC", False,
    )  # fmt: skip
    assert datetime.fromisoformat(first["kickoff"]) == LATER


@pytest.mark.parametrize(
    ("player", "why", "projected"),
    [
        ("off", "bye", None),
        ("by", "bye", None),
        ("go", "started", None),
        ("ir", "out", 0.0),
        ("zz", "none", None),
        ("nobody", "unknown", None),
    ],
)
def test_who_cannot_be_started_says_why_and_comes_last(
    sleeper: FakeSleeperAPI, player: str, why: str, projected: float | None
) -> None:
    body = _ask(f"{player},w1")
    assert [p["playerId"] for p in body["players"]] == ["w1", player]
    last = body["players"][1]
    assert (last["why"], last["projected"], last["counted"]) == (why, projected, None)


def test_rain_counts_him_as_the_lineup_tab_does(sleeper: FakeSleeperAPI) -> None:
    lines = Lines(venue=OUTDOORS)
    with _api(lines) as api:
        api.app.state.hrrr = Forecast(8.0)  # type: ignore[attr-defined]
        body = api.get(START, params={"players": "w1,r1", "scoring": "std"}).json()
    by_id = {p["playerId"]: p for p in body["players"]}
    assert (by_id["w1"]["counted"], by_id["w1"]["rain"]) == (round(9 * 0.9, 1), "Chicago")
    assert by_id["r1"]["counted"] == round(11 * 0.95, 1)
    dry = _ask("w1,r1", Lines(venue=OUTDOORS), scoring="std")
    assert all(p["counted"] is None and p["rain"] is None for p in dry["players"])


@pytest.mark.parametrize("kind", ["pre", "post", "off"])
def test_outside_the_regular_season_it_says_when_it_opens(
    sleeper: FakeSleeperAPI, kind: str
) -> None:
    sleeper.responses["/state/nfl"] = {"season": "2026", "season_type": kind, "week": 1}
    body = _ask("w1,r1")
    assert (body["week"], body["players"]) == (None, [])
    assert "weeks 1 to 18" in body["message"]


@pytest.mark.parametrize(
    "params",
    [
        {"players": ""},
        {"players": "w1,r1,q1,t1,qn"},
        {"players": "w1,r1;x"},
        {"players": "w1,abcdefghij"},
        {"players": "w1,r1", "scoring": "points"},
        {"players": "w1,r1", "passTd": "5"},
        {"players": "w1,r1", "te": "2"},
    ],
)
def test_what_is_not_a_question_is_refused(sleeper: FakeSleeperAPI, params: dict[str, str]) -> None:
    with _api() as api:
        assert api.get(START, params=params).status_code == 422


def test_one_player_is_answered_while_the_second_is_named(sleeper: FakeSleeperAPI) -> None:
    assert [p["playerId"] for p in _ask("w1")["players"]] == ["w1"]


def test_a_player_named_twice_is_one(sleeper: FakeSleeperAPI) -> None:
    assert [p["playerId"] for p in _ask("w1,r1,w1")["players"]] == ["w1", "r1"]


def test_each_person_has_a_limit(sleeper: FakeSleeperAPI) -> None:
    with _api(api_requests_per_minute=1) as api:
        first = api.get(START, params={"players": "w1,r1"})
        second = api.get(START, params={"players": "w1,r1"})
    assert (first.status_code, second.status_code) == (200, 429)


def test_sleeper_being_down_is_said(sleeper: FakeSleeperAPI) -> None:
    sleeper.broken["/state/nfl"] = 500
    with _api() as api:
        assert api.get(START, params={"players": "w1,r1"}).status_code == 503
