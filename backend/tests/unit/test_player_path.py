"""A player's way through a league (issue #2308), on made-up teams."""

from __future__ import annotations

from typing import Any

import pytest

from ontheclock.adapters.espn.players import SleeperIndex
from ontheclock.transactions.draft import DraftPick
from ontheclock.transactions.grade import Move, MoveKind, SeasonData, Side
from ontheclock.transactions.player_path import paths_of
from tests.conftest import FakeSleeperAPI
from tests.unit.test_api_transactions import LEAGUE, _api, _history, league

__all__ = ["league"]


def _side(team: int, gets: str = "", gives: str = "") -> Side:
    return Side(team, frozenset(gets.split()), frozenset(gives.split()))


def _move(kind: MoveKind, week: int, *sides: Side) -> Move:
    return Move(kind, week, sides)


def _data(
    weeks: list[dict[int, str]], started: dict[int, str] | None = None, points: float = 10.0
) -> SeasonData:
    """``weeks[i]``: team -> its players in week i + 1. ``started``: week -> the starters
    (of whichever team holds them)."""
    rosters = {
        n: {team: frozenset(held.split()) for team, held in teams.items()}
        for n, teams in enumerate(weeks, 1)
    }
    chosen = started or {}
    return SeasonData(
        (),
        {},
        rosters,
        {n: {p: points for held in teams.values() for p in held} for n, teams in rosters.items()},
        {},
        {
            n: {
                team: frozenset(held & set(chosen.get(n, "").split()))
                for team, held in teams.items()
            }
            for n, teams in rosters.items()
        },
    )


def test_drafted_traded_dropped_and_claimed_again_by_the_first_owner() -> None:
    data = _data(
        [{1: "x", 2: ""}, {1: "", 2: "x"}, {1: "", 2: ""}, {1: "x", 2: ""}],
        started={1: "x", 4: "x"},
    )
    moves = [
        _move(MoveKind.TRADE, 2, _side(2, gets="x"), _side(1, gives="x")),
        _move(MoveKind.FREE_AGENT, 3, _side(2, gives="x")),
        _move(MoveKind.WAIVER, 4, _side(1, gets="x")),
    ]
    path = paths_of(data, moves, [DraftPick(28, 3, 1, "x")], bids={(4, 1, "x"): 12})["x"]
    assert [(s.kind, s.week, s.team, s.other, s.price) for s in path.steps] == [
        ("drafted", 0, 1, None, None),
        ("traded", 2, 2, 1, None),
        ("dropped", 3, 2, None, None),
        ("claimed", 4, 1, None, 12),
    ]
    assert (path.steps[0].round, path.steps[0].pick) == (3, 28)
    assert [(s.team, s.first, s.last, s.started, s.points, s.bench) for s in path.stays] == [
        (1, 1, 1, 1, 10.0, 0.0),
        (2, 2, 2, 0, 0.0, 10.0),
        (1, 4, 4, 1, 10.0, 0.0),
    ]
    held = sum(1 for teams in data.rosters.values() for players in teams.values() if "x" in players)
    assert sum(s.points + s.bench for s in path.stays) == held * 10.0


def test_a_commissioners_change_says_only_joined() -> None:
    path = paths_of(_data([{1: "x", 2: ""}, {1: "", 2: "x"}]), [], [DraftPick(1, 1, 1, "x")])["x"]
    assert [(s.kind, s.week, s.team) for s in path.steps] == [("drafted", 0, 1), ("joined", 2, 2)]


def test_added_and_dropped_within_a_week_leaves_steps_and_no_stay() -> None:
    moves = [
        _move(MoveKind.FREE_AGENT, 2, _side(1, gives="x")),
        _move(MoveKind.FREE_AGENT, 2, _side(1, gets="x")),
    ]
    path = paths_of(_data([{1: ""}, {1: ""}]), moves)["x"]
    assert [s.kind for s in path.steps] == ["added", "dropped"]
    assert path.stays == ()


def test_a_keeper_an_auction_and_a_week_his_team_did_not_play() -> None:
    picks = [DraftPick(1, 1, 1, "x", amount=40, keeper=True)]
    data = _data([{1: "x", 2: ""}, {2: ""}, {1: "x", 2: ""}])
    path = paths_of(data, [], picks, auction=True)["x"]
    (step,) = path.steps
    assert (step.kind, step.price, step.round, step.pick) == ("kept", 40, None, None)
    assert [(s.first, s.last) for s in path.stays] == [(1, 3)]


def test_a_player_never_drafted_or_held_has_no_path() -> None:
    assert "nobody" not in paths_of(_data([{1: "x"}]), [])


def test_the_sleeper_route_gives_one_players_way(league: FakeSleeperAPI) -> None:
    league.responses["/user/ann"] = {"user_id": "1", "username": "ann"}
    base = f"/api/v1/sleeper/leagues/{LEAGUE}/players"
    with _api() as api:
        body = api.get(f"{base}/star/path", params={"user": "ann"}).json()
        assert [(s["kind"], s["week"], s["team"], s["other"]) for s in body["steps"]] == [
            ("joined", 1, 2, None),
            ("traded", 1, 1, 2),
        ]
        stays = [(s["team"], s["first"], s["last"], s["started"]) for s in body["stays"]]
        assert stays == [(2, 1, 1, 1), (1, 2, 3, 2)]
        assert body["mine"] == 1
        nobody = api.get(f"{base}/nobody/path").json()
        assert (nobody["steps"], nobody["stays"]) == ([], [])


def test_the_espn_route_names_players_by_sleepers_numbers(monkeypatch: pytest.MonkeyPatch) -> None:
    index = SleeperIndex.from_payload(
        {
            "9020": {"player_id": "9020", "full_name": "Zed Zulu", "position": "RB", "espn_id": 20},
        }
    )

    async def held(_: Any) -> SleeperIndex | None:
        return index

    monkeypatch.setattr("ontheclock.api.transactions._player_index", held)
    base = "/api/v1/espn/leagues/555"
    with _api() as api:
        assert api.get(f"{base}/players/9020/path").status_code == 404
        history = _history()
        history["players"][-1]["fullName"] = "Zed Zulu"
        assert api.post(f"{base}/transactions", json=history).status_code == 200
        body = api.get(f"{base}/players/9020/path").json()
        assert [(s["kind"], s["week"], s["team"]) for s in body["steps"]] == [
            ("joined", 1, 2),
            ("traded", 1, 1),
        ]
        assert [(s["team"], s["first"]) for s in body["stays"]] == [(2, 1), (1, 2)]
        assert api.get(f"{base}/players/20/path").json()["stays"] == []
