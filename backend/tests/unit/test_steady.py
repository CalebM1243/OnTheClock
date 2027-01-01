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
from ontheclock.adapters.sleeper.projections import SleeperStatRow
from ontheclock.api.steady import _nearest, _still_playing
from ontheclock.backtest.scoring import league_scoring
from ontheclock.domain.enums import Position
from ontheclock.waivers import steady, steady_past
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


# ------------------------------------------------------------- last season (issue #2780)


def _held(season: int = 2025) -> steady_past.SteadyPast:
    """A store holding six weeks of two running backs: "fa" (ours in no league) and "old"."""
    weeks = [{"theirs": 20.0, "gone": 9.0}] * 6
    positions = {"theirs": Position.RB, "gone": Position.RB}
    store = steady_past.SteadyPast(None, lambda: None)
    lists = {
        scoring: {p: steady.players(_season(weeks, positions), p) for p in steady.MARKS}
        for scoring in steady_past.SCORINGS
    }
    store._kept = steady_past._Kept(season, 6, lists)
    return store


def _asked(path: str, store: steady_past.SteadyPast, **query: Any) -> dict[str, Any]:
    with _api(Lines(SCHEDULE)) as api:
        api.app.state.steady_past = store  # type: ignore[attr-defined]
        response = api.get(path, params=query)
    assert response.status_code == 200, response.text
    body: dict[str, Any] = response.json()
    return body


@pytest.mark.parametrize(
    "state",
    [
        {"season_type": "pre", "week": 1},  # 23 August
        {"season": "2027", "season_type": "off", "week": 0, "season_has_scores": False},  # June
        {"season_type": "regular", "week": 1},
        {"season_type": "regular", "week": 6},
    ],
)
def test_last_season_is_listed_until_this_one_has_a_list(
    league: FakeSleeperAPI, state: dict[str, Any]
) -> None:
    _nfl(league, **state)
    body = _asked("/api/v1/steady", _held(int(state.get("season", "2026")) - 1))
    held = int(state.get("season", "2026")) - 1
    assert (body["season"], body["last"], body["seasons"]) == (held, True, [held])
    assert body["scored"] is True
    assert body["weeks"] == 6
    assert {row["playerId"] for row in body["players"]} >= {"theirs"}
    assert body["started"] is (state["season_type"] == "regular")
    assert body["team"] is None
    assert body["countedIn"] is None


def test_from_week_seven_this_season_is_listed_and_last_can_be_asked_for(
    league: FakeSleeperAPI,
) -> None:
    now = _asked("/api/v1/steady", _held())
    assert (now["season"], now["last"], now["seasons"]) == (2026, False, [2025, 2026])
    old = _asked("/api/v1/steady", _held(), season=2025)
    assert (old["season"], old["last"], old["weeks"]) == (2025, True, 6)
    assert _asked("/api/v1/steady", _held(), season=2000)["season"] == 2026


def test_after_the_season_it_is_still_this_season(league: FakeSleeperAPI) -> None:
    _nfl(league, season_type="post", week=2)  # January
    body = _asked("/api/v1/steady", _held(2026))
    assert (body["season"], body["last"], body["seasons"]) == (2026, False, [2026])


def test_off_season_a_sleeper_league_gets_last_season_and_no_yours(
    league: FakeSleeperAPI,
) -> None:
    _nfl(league, season_type="pre", week=1)
    body = _asked(f"{ROUTE}/steady", _held(), **USER)
    assert (body["season"], body["last"], body["team"]) == (2025, True, None)
    assert body["players"]
    assert not any(row["mine"] for row in body["players"])
    assert body["countedIn"] in (None, "standard", "half", "ppr")


def test_off_season_an_espn_league_gets_last_season(league: FakeSleeperAPI) -> None:
    with _api() as api:
        api.app.state.advice = SimpleNamespace(players=_Index())  # type: ignore[attr-defined]
        api.app.state.steady_past = _held()  # type: ignore[attr-defined]
        body = _espn_body(players=[_espn_player(1, 9)])
        assert api.post(f"{ESPN}/waivers", json=body).status_code == 200
        _nfl(league, season_type="pre", week=1)
        found = api.get(f"{ESPN}/steady")
    assert found.status_code == 200, found.text
    assert (found.json()["season"], found.json()["last"]) == (2025, True)


def test_a_player_who_left_the_league_is_left_out() -> None:
    found = steady.players(
        _season([{"a": 9.0, "b": 9.0}] * 6, {"a": Position.RB, "b": Position.RB}), "RB"
    )
    listed = {"a": SimpleNamespace(team="KC"), "b": SimpleNamespace(team=None)}
    assert [one.player_id for one in _still_playing(found, listed)] == ["a"]
    assert len(_still_playing(found, {})) == 2


@pytest.mark.parametrize(
    ("rules", "found"),
    [
        (league_scoring(0.5), ("half", None)),
        (league_scoring(0.75), ("half", "half")),
        (league_scoring(1.0, table={"pass_td": 6.0}), ("ppr", "ppr")),
        (league_scoring(0.0, 0.5), ("standard", "standard")),
        (None, ("ppr", None)),
    ],
)
def test_a_league_is_given_the_usual_scoring_nearest_its_own(
    rules: Any, found: tuple[str, str | None]
) -> None:
    assert _nearest(rules) == found


class _Weekly:
    """Sleeper's weeks: ``missing`` ones come back empty."""

    def __init__(self, state: dict[str, Any], missing: tuple[int, ...] = ()) -> None:
        self.state, self.missing = state, missing
        self.asked: list[tuple[str, int]] = []

    async def get_raw_nfl_state(self) -> dict[str, Any]:
        return self.state

    async def get_week_stats(self, season: str, week: int, *, fresh: bool = False) -> list[Any]:
        self.asked.append((season, week))
        if week in self.missing:
            return []
        return [
            SleeperStatRow.model_validate(
                {
                    "player_id": "a",
                    "week": week,
                    "stats": {"pts_std": 10.0, "rush_yd": 100.0, "gms_active": 1, "gp": 1},
                    "player": {"position": "RB", "team": "KC"},
                }
            )
        ]


async def test_last_season_is_counted_once_and_read_back_after_a_restart(tmp_path: Path) -> None:
    client = _Weekly({"season": "2027", "season_type": "pre", "week": 1})
    store = steady_past.SteadyPast(tmp_path, lambda: client, between=0)  # type: ignore[arg-type, return-value]
    assert await store.refresh()
    assert client.asked == [("2026", week) for week in range(1, 18)]
    assert await store.refresh()
    assert len(client.asked) == 17
    again = steady_past.SteadyPast(tmp_path, lambda: None)
    again.load()
    found = again.get("ppr", "RB")
    assert found is not None
    assert (found.season, found.weeks) == (2026, 17)
    assert [(one.player_id, one.counted.median) for one in found.players] == [("a", 10.0)]


async def test_a_week_that_cannot_be_read_keeps_what_is_held(tmp_path: Path) -> None:
    client = _Weekly({"season": "2026", "season_type": "regular", "week": 3})
    store = steady_past.SteadyPast(tmp_path, lambda: client, between=0)  # type: ignore[arg-type, return-value]
    assert await store.refresh()
    client.state = {"season": "2027", "season_type": "pre", "week": 1}
    client.missing = (9,)
    assert not await store.refresh()
    assert [path.name for path in (tmp_path / "steady_past").iterdir()] == ["2025.json"]
    held = store.get("half", "RB")
    assert held is not None
    assert held.season == 2025


async def test_a_newer_season_replaces_the_older_file(tmp_path: Path) -> None:
    client = _Weekly({"season": "2026", "season_type": "regular", "week": 3})
    store = steady_past.SteadyPast(tmp_path, lambda: client, between=0)  # type: ignore[arg-type, return-value]
    assert await store.refresh()
    client.state = {"season": "2026", "season_type": "post", "week": 1}
    assert await store.refresh()
    assert [path.name for path in (tmp_path / "steady_past").iterdir()] == ["2026.json"]


def test_a_broken_file_is_left_out(tmp_path: Path) -> None:
    (tmp_path / "steady_past").mkdir()
    (tmp_path / "steady_past" / "2025.json").write_text("{", encoding="utf-8")
    store = steady_past.SteadyPast(tmp_path, lambda: None)
    store.load()
    assert store.get("ppr", "RB") is None


def test_asking_for_last_season_never_reads_the_league_pages_store(
    league: FakeSleeperAPI,
) -> None:
    seen: list[str] = []
    _weeks(league, seen)
    assert _asked("/api/v1/steady", _held(), season=2025)["season"] == 2025
    assert seen
    assert not [path for path in seen if "/2025/" in path]
