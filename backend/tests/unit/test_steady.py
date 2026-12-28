"""How often each player gives a good week (issue #2229): the counting, on the examples
the page's TypeScript reads too, and the three routes on the player view's made-up
league."""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import httpx
import pytest

from ontheclock.adapters.espn.players import SleeperIndex, SleeperPlayer
from ontheclock.domain.enums import Position
from ontheclock.waivers import steady
from ontheclock.waivers.stats import SeasonStats
from tests.conftest import FakeSleeperAPI
from tests.swap_helpers import ROUTE, install
from tests.unit.test_api_player_view import (
    SCHEDULE,
    STATS,
    USER,
    Lines,
    _api,
    _espn_body,
    _espn_player,
    _stat,
    _weeks,
)

ESPN = "/api/v1/espn/leagues/42"
EXAMPLES = json.loads(
    (Path(__file__).parents[1] / "fixtures" / "steady-examples.json").read_text("utf-8")
)


@pytest.fixture
def league(fake_sleeper: FakeSleeperAPI) -> FakeSleeperAPI:
    install(fake_sleeper)
    _weeks(fake_sleeper)
    return fake_sleeper


@pytest.mark.parametrize("example", EXAMPLES, ids=lambda one: one["name"])
def test_the_counting_is_the_player_views(example: dict[str, Any]) -> None:
    found = steady.count(example["points"], example["position"])
    assert found is not None
    assert (found.games, found.median, found.low, found.high) == (
        example["games"],
        example["median"],
        example["low"],
        example["high"],
    )
    assert (found.best, found.worst) == (example["best"], example["worst"])
    assert list(found.reached) == example["reached"]


def test_no_games_count_as_nothing() -> None:
    assert steady.count([], "RB") is None
    assert steady.spread(0.0, 4.0, 0.0) is None


def _season(
    weeks: list[dict[str, float]],
    positions: dict[str, Position],
    snaps: list[dict[str, float]] | None = None,
) -> SeasonStats:
    playing = tuple(frozenset({"AAA"}) for _ in weeks)
    return SeasonStats(
        tuple(weeks),
        positions,
        playing,
        {player: ((1, "AAA"),) for player in positions},
        {},
        tuple(snaps or ()),
    )


def test_a_missed_week_is_counted_and_a_zero_is_a_game() -> None:
    weeks = [{"a": 0.0}] * 3 + [{}] + [{"a": 12.0}] * 3
    (one,) = steady.players(_season(weeks, {"a": Position.RB}), "RB")
    assert (one.counted.games, one.missed, one.counted.worst) == (6, 1, 0.0)
    assert [game.week for game in one.played] == [1, 2, 3, 5, 6, 7]


def test_five_games_are_too_few() -> None:
    assert steady.players(_season([{"a": 12.0}] * 5, {"a": Position.RB}), "RB") == []


def test_a_starter_week_is_among_the_positions_best() -> None:
    ids = [f"r{n:02}" for n in range(30)]
    week = {player: float(30 - n) for n, player in enumerate(ids)}
    found = steady.players(_season([week] * 6, dict.fromkeys(ids, Position.RB)), "RB")
    by_id = {one.player_id: one.starter_weeks for one in found}
    assert (by_id["r23"], by_id["r24"]) == (6, 0)


def test_a_game_a_regular_barely_played_is_marked_and_still_counted() -> None:
    weeks = [{"a": 12.0, "b": 2.0}] * 5 + [{"a": 0.5, "b": 2.0}]
    snaps = [{"a": 0.8, "b": 0.1}] * 5 + [{"a": 0.02, "b": 0.02}]
    positions = {"a": Position.RB, "b": Position.RB}
    found = {one.player_id: one for one in steady.players(_season(weeks, positions, snaps), "RB")}
    assert [game.few_snaps for game in found["a"].played] == [False] * 5 + [True]
    assert not any(game.few_snaps for game in found["b"].played)  # never a regular
    assert found["a"].counted.worst == 0.5


def _team(name: str, high: float) -> tuple[dict[str, list[float]], frozenset[str]]:
    """Six players of a team whose usual range runs from 10 to ``high``."""
    games = [10.0, 10.0, 10.0, 10.0, high, high, high, high]
    ids = {f"{name}-{p}{n}": p for p, count in steady.TEAM_BEST.items() for n in range(count)}
    return {f"{player}|{position}": games for player, position in ids.items()}, frozenset(ids)


@pytest.mark.parametrize(("mine", "found"), [(11.0, "steadier"), (19.0, "same"), (40.0, "less")])
def test_a_team_is_placed_among_the_leagues_by_thirds(mine: float, found: str) -> None:
    games: dict[str, list[float]] = {}
    teams = []
    for name, high in (("me", mine), ("a", 14.0), ("b", 18.0), ("c", 22.0), ("d", 26.0)):
        scored, team = _team(name, high)
        games.update(scored)
        teams.append(team)
    positions = {key.split("|")[0]: Position(key.split("|")[1]) for key in games}
    weeks = [
        {key.split("|")[0]: points[week] for key, points in games.items()} for week in range(8)
    ]
    season = _season(weeks, positions)
    by_position = {p: steady.players(season, p) for p in steady.TEAM_BEST}
    assert steady.verdict(teams[0], teams[1:], by_position) == found


def test_two_teams_are_too_few_to_place_one() -> None:
    assert steady.verdict(["a"], [["b"]], {}) is None


# -------------------------------------------------------------------------- routes


def _get(path: str, **query: str) -> dict[str, Any]:
    with _api(Lines(SCHEDULE)) as api:
        response = api.get(path, params=query)
    assert response.status_code == 200, response.text
    body: dict[str, Any] = response.json()
    return body


def test_a_sleeper_league_lists_its_running_backs_and_marks_mine(
    league: FakeSleeperAPI,
) -> None:
    body = _get(f"{ROUTE}/steady", **USER)
    assert (body["scored"], body["weeks"], body["position"]) == (True, 10, "RB")
    assert (body["marks"], body["starters"], body["fewest"]) == ([10, 15, 20], 24, 6)
    by_id = {row["playerId"]: row for row in body["players"]}
    assert list(by_id) == ["theirs", "fa"]  # the higher usual game first
    assert (by_id["fa"]["games"], by_id["fa"]["missed"], by_id["fa"]["reached"]) == (
        8,
        1,
        [8, 0, 0],
    )
    assert by_id["theirs"]["median"] == 12.0
    assert not by_id["fa"]["mine"]
    assert body["team"] is None  # one team with enough players is nothing to compare


def test_a_position_is_asked_for_by_name(league: FakeSleeperAPI) -> None:
    body = _get(f"{ROUTE}/steady", position="QB", **USER)
    assert [(row["playerId"], row["mine"]) for row in body["players"]] == [("q1", True)]
    with _api() as api:
        assert api.get(f"{ROUTE}/steady", params={**USER, "position": "LB"}).status_code == 422


def _nfl(fake: FakeSleeperAPI, **state: Any) -> None:
    fake.responses["/state/nfl"] = {"season": "2026", **state}


def test_the_list_without_a_league_is_in_the_scoring_asked_for(league: FakeSleeperAPI) -> None:
    body = _get("/api/v1/steady", scoring="half")
    by_id = {row["playerId"]: row for row in body["players"]}
    assert (by_id["fa"]["median"], by_id["theirs"]["median"]) == (5.0, 6.0)
    assert body["team"] is None


def test_off_season_there_is_nothing_to_count(league: FakeSleeperAPI) -> None:
    _nfl(league, season_type="pre", week=1)
    body = _get("/api/v1/steady")
    assert (body["scored"], body["weeks"], body["players"]) == (False, 0, [])


def test_before_week_seven_nobody_has_six_games(league: FakeSleeperAPI) -> None:
    _nfl(league, season_type="regular", week=5)
    body = _get("/api/v1/steady")
    assert (body["weeks"], body["players"]) == (4, [])


class _Index:
    """Sleeper's players: ESPN's 1 (mine) and 8 (The Rivals') by their names."""

    async def index(self, *, again: bool = False) -> SleeperIndex:
        return SleeperIndex(
            [
                SleeperPlayer("mine", "Stranger B", Position.WR, "KC", 8),
                SleeperPlayer("fa", "Theo Theirs", Position.WR, "KC", 8),
            ]
        )


def test_an_espn_league_marks_my_players_under_sleepers_ids(league: FakeSleeperAPI) -> None:
    def answer(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=[_stat(pid, "RB", 14, "BUF") for pid in ("mine", "fa")])

    league.router.get(url__regex=STATS).mock(side_effect=answer)
    with _api() as api:
        api.app.state.advice = SimpleNamespace(players=_Index())  # type: ignore[attr-defined]
        body = _espn_body(players=[_espn_player(1, 9), _espn_player(8, 20)])
        assert api.post(f"{ESPN}/waivers", json=body).status_code == 200
        found = api.get(f"{ESPN}/steady").json()
    assert {row["playerId"]: row["mine"] for row in found["players"]} == {"mine": True, "fa": False}


def test_an_espn_league_nobody_sent_is_a_404(league: FakeSleeperAPI) -> None:
    with _api() as api:
        assert api.get(f"{ESPN}/steady").status_code == 404
