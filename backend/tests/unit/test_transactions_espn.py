"""The ESPN history the extension sends: its limits, defaults and the schedule read from it."""

from __future__ import annotations

import math
from collections.abc import Callable
from typing import Any

import pytest
from pydantic import ValidationError

from ontheclock.adapters.espn.players import SleeperIndex, SleeperPlayer
from ontheclock.domain.enums import Position
from ontheclock.transactions.draft import grade_draft
from ontheclock.transactions.espn import (
    EspnHistorySnapshot,
    espn_about,
    espn_draft_names,
    espn_draft_picks,
    espn_input,
    espn_other_positions,
    espn_schedule,
    espn_teams,
)


def _team(i: int = 1, players: list[int] | None = None) -> dict[str, Any]:
    ps = [10 * i + 1, 10 * i + 2] if players is None else players
    return {"id": i, "players": ps, "starters": ps[:1], "points": {str(p): 1.0 for p in ps}}


def _base() -> dict[str, Any]:
    return {
        "season": 2026,
        "lineupSlotCounts": {"2": 1, "20": 1},
        "weeks": [{"week": 1, "teams": [_team(1), _team(2)]}],
        "moves": [],
        "players": [{"id": 11, "fullName": "Ann", "defaultPositionId": 2}],
    }


def _ok(change: Callable[[dict[str, Any]], object]) -> bool:
    body = _base()
    change(body)
    try:
        EspnHistorySnapshot.model_validate(body)
    except ValidationError:
        return False
    return True


def _set(*path: str | int, value: object) -> Callable[[dict[str, Any]], None]:
    def change(body: dict[str, Any]) -> None:
        here: Any = body
        for key in path[:-1]:
            here = here[key]
        here[path[-1]] = value

    return change


def _move(kind: str, week: int, sides: int, players: int = 1) -> dict[str, Any]:
    side = {"team": 1, "gets": list(range(players)), "gives": []}
    return {"kind": kind, "week": week, "sides": [side] * sides}


def _pick(**more: Any) -> dict[str, Any]:
    return {"pick": 1, "round": 1, "team": 1, "player": 11} | more


def _game(**more: Any) -> dict[str, Any]:
    return {"week": 1, "home": 1, "away": 2, "homeScore": 1.0, "awayScore": 2.0} | more


TEAM = ("weeks", 0, "teams", 0)

# (what, change, accepted): each limit is checked on both sides of its edge.
LIMITS: list[tuple[str, Callable[[dict[str, Any]], object], bool]] = [
    ("season 2000", _set("season", value=2000), True),
    ("season 1999", _set("season", value=1999), False),
    ("season 2100", _set("season", value=2100), True),
    ("season 2101", _set("season", value=2101), False),
    ("22 weeks", _set("weeks", value=[{"week": w, "teams": []} for w in range(1, 23)]), True),
    ("23 weeks", _set("weeks", value=[{"week": 1, "teams": []}] * 23), False),
    ("week 22", _set("weeks", 0, "week", value=22), True),
    ("week 23", _set("weeks", 0, "week", value=23), False),
    ("32 teams", _set("weeks", 0, "teams", value=[_team(i) for i in range(32)]), True),
    ("33 teams", _set("weeks", 0, "teams", value=[_team(i) for i in range(33)]), False),
    ("team id 0", _set(*TEAM, "id", value=0), True),
    ("team id 1000", _set(*TEAM, "id", value=1000), True),
    ("team id 1001", _set(*TEAM, "id", value=1001), False),
    ("60 on a roster", _set(*TEAM, value=_team(1, list(range(60)))), True),
    ("61 on a roster", _set(*TEAM, "players", value=list(range(61))), False),
    ("61 starters", _set(*TEAM, "starters", value=list(range(61))), False),
    ("61 points", _set(*TEAM, "points", value={str(p): 1.0 for p in range(61)}), False),
    ("points -100", _set(*TEAM, "points", "11", value=-100.0), True),
    ("points -101", _set(*TEAM, "points", "11", value=-101.0), False),
    ("points 1000", _set(*TEAM, "points", "11", value=1000.0), True),
    ("points 1001", _set(*TEAM, "points", "11", value=1001.0), False),
    ("points NaN", _set(*TEAM, "points", "11", value=math.nan), False),
    ("player id -100000000", _set(*TEAM, "players", value=[-100_000_000]), True),
    ("player id -100000001", _set(*TEAM, "players", value=[-100_000_001]), False),
    ("player id 100000000", _set(*TEAM, "players", value=[100_000_000]), True),
    ("player id 100000001", _set(*TEAM, "players", value=[100_000_001]), False),
    ("800 moves", _set("moves", value=[_move("waiver", 1, 1)] * 800), True),
    ("801 moves", _set("moves", value=[_move("waiver", 1, 1)] * 801), False),
    ("a move in week 0", _set("moves", value=[_move("waiver", 0, 1)]), True),
    ("a move in week 22", _set("moves", value=[_move("waiver", 22, 1)]), True),
    ("a move in week 23", _set("moves", value=[_move("waiver", 23, 1)]), False),
    ("a waiver of one side", _set("moves", value=[_move("free_agent", 1, 1)]), True),
    ("a waiver of two sides", _set("moves", value=[_move("waiver", 1, 2)]), False),
    ("a trade of one side", _set("moves", value=[_move("trade", 1, 1)]), False),
    ("a trade of two sides", _set("moves", value=[_move("trade", 1, 2)]), True),
    ("a trade of three sides", _set("moves", value=[_move("trade", 1, 3)]), False),
    ("a waiver of three sides", _set("moves", value=[_move("waiver", 1, 3)]), False),
    ("30 players a side", _set("moves", value=[_move("waiver", 1, 1, 30)]), True),
    ("31 players a side", _set("moves", value=[_move("waiver", 1, 1, 31)]), False),
    ("side team 1000", _set("moves", value=[
        {"kind": "waiver", "week": 1, "sides": [{"team": 1000, "gets": [], "gives": []}]}]), True),
    ("side team 1001", _set("moves", value=[
        {"kind": "waiver", "week": 1, "sides": [{"team": 1001, "gets": [], "gives": []}]}]), False),
    ("side team 0", _set("moves", value=[
        {"kind": "waiver", "week": 1, "sides": [{"team": 0, "gets": [], "gives": []}]}]), True),
    ("4000 players", _set("players", value=[
        {"id": i, "fullName": "", "defaultPositionId": 2} for i in range(4000)]), True),
    ("4001 players", _set("players", value=[
        {"id": i, "fullName": "", "defaultPositionId": 2} for i in range(4001)]), False),
    ("an 80-letter name", _set("players", 0, "fullName", value="x" * 80), True),
    ("an 81-letter name", _set("players", 0, "fullName", value="x" * 81), False),
    ("600 picks", _set("draft", value=[_pick()] * 600), True),
    ("601 picks", _set("draft", value=[_pick()] * 601), False),
    ("pick 1", _set("draft", value=[_pick(pick=1)]), True),
    ("pick 0", _set("draft", value=[_pick(pick=0)]), False),
    ("pick 1000", _set("draft", value=[_pick(pick=1000)]), True),
    ("pick 1001", _set("draft", value=[_pick(pick=1001)]), False),
    ("round 1", _set("draft", value=[_pick(round=1)]), True),
    ("round 0", _set("draft", value=[_pick(round=0)]), False),
    ("round 100", _set("draft", value=[_pick(round=100)]), True),
    ("round 101", _set("draft", value=[_pick(round=101)]), False),
    ("pick team 0", _set("draft", value=[_pick(team=0)]), True),
    ("pick team 1000", _set("draft", value=[_pick(team=1000)]), True),
    ("pick team 1001", _set("draft", value=[_pick(team=1001)]), False),
    ("price 0", _set("draft", value=[_pick(amount=0)]), True),
    ("price -1", _set("draft", value=[_pick(amount=-1)]), False),
    ("price 100000", _set("draft", value=[_pick(amount=100_000)]), True),
    ("price 100001", _set("draft", value=[_pick(amount=100_001)]), False),
    ("352 games", _set("games", value=[_game()] * 352), True),
    ("353 games", _set("games", value=[_game()] * 353), False),
    ("home 0, away 1000", _set("games", value=[_game(home=0, away=1000)]), True),
    ("home 1000, away 0", _set("games", value=[_game(home=1000, away=0)]), True),
    ("home 1001", _set("games", value=[_game(home=1001)]), False),
    ("away 1001", _set("games", value=[_game(away=1001)]), False),
    ("1 regular week", _set("regularWeeks", value=1), True),
    ("22 regular weeks", _set("regularWeeks", value=22), True),
    ("23 regular weeks", _set("regularWeeks", value=23), False),
    ("32 playoff teams", _set("playoffTeams", value=32), True),
    ("33 playoff teams", _set("playoffTeams", value=33), False),
    ("a team name of 60", _set("teams", value=[{"id": 1, "name": "x" * 60}]), True),
    ("a team name of 61", _set("teams", value=[{"id": 1, "name": "x" * 61}]), False),
    ("named team 0 and 1000", _set("teams", value=[{"id": 0, "name": "a"},
                                                   {"id": 1000, "name": "b"}]), True),
    ("named team 1001", _set("teams", value=[{"id": 1001, "name": "a"}]), False),
    ("33 named teams", _set("teams", value=[{"id": i, "name": "a"} for i in range(33)]), False),
    ("a slot count of 0", _set("lineupSlotCounts", "4", value=0), True),
    ("a slot count of 20", _set("lineupSlotCounts", "2", value=20), True),
    ("a slot count of 21", _set("lineupSlotCounts", "2", value=21), False),
    ("40 slot ids", _set("lineupSlotCounts", value={"2": 1} | {str(i): 0 for i in range(30, 69)}),
     True),
    ("41 slot ids", _set("lineupSlotCounts", value={"2": 1} | {str(i): 0 for i in range(30, 70)}),
     False),
    ("40 starting seats", _set("lineupSlotCounts", value={"2": 20, "4": 20}), True),
    ("41 starting seats", _set("lineupSlotCounts", value={"2": 20, "4": 20, "6": 1}), False),
    ("a bench and IR only", _set("lineupSlotCounts", value={"20": 3, "21": 1}), False),
    ("one starting seat", _set("lineupSlotCounts", value={"2": 1}), True),
]  # fmt: skip


@pytest.mark.parametrize(("change", "accepted"), [(c, a) for _, c, a in LIMITS],
                         ids=[w for w, _, _ in LIMITS])  # fmt: skip
def test_the_history_limits(change: Callable[[dict[str, Any]], object], accepted: bool) -> None:
    assert _ok(change) is accepted


def test_a_pick_is_not_a_keeper_and_a_draft_is_a_snake_unless_said() -> None:
    body = _base() | {"draft": [{"pick": 1, "round": 1, "team": 1, "player": 11}]}
    snapshot = EspnHistorySnapshot.model_validate(body)
    assert snapshot.draft_auction is False
    (pick,) = espn_draft_picks(snapshot)
    assert (pick.pick_no, pick.team, pick.player, pick.amount, pick.keeper) == (
        1,
        1,
        "11",
        None,
        False,
    )


def test_a_pick_cut_before_week_1_counts_and_a_defender_does_not() -> None:
    players = [
        {"id": 11, "fullName": "Ann", "defaultPositionId": 2},
        {"id": 12, "fullName": "Backer", "defaultPositionId": 11},
        {"id": 21, "fullName": "Punter", "defaultPositionId": 7},
    ]
    drafted = [(1, 2, 99), (2, 1, 11), (3, 1, 12), (4, 2, 21)]  # nobody rostered 99
    draft = [{"pick": n, "round": 1, "team": t, "player": p} for n, t, p in drafted]
    body = _base() | {"draft": draft, "players": players}
    snapshot = EspnHistorySnapshot.model_validate(body)
    data, _, names = espn_input(snapshot)
    card = grade_draft(
        data,
        espn_draft_picks(snapshot),
        espn_draft_names(snapshot, names),
        others=espn_other_positions(snapshot),
    )
    assert card is not None
    assert [(p.name, p.unrated) for p in card.picks] == [
        ("Dropped before week 1", False),
        ("Ann", False),
        ("Backer", True),
        ("Punter", True),
    ]


def test_the_schedule_leaves_out_unplayed_games_only() -> None:
    games = [
        _game(week=1, homeScore=0.0, awayScore=0.0),  # not played yet
        _game(week=2, homeScore=0.0, awayScore=7.5),
        _game(week=3, homeScore=7.5, awayScore=0.0),
        _game(week=4, homeScore=1.0, awayScore=1.0),
    ]
    weeks = [{"week": w, "teams": [_team(1), _team(2)]} for w in range(1, 5)]
    snapshot = EspnHistorySnapshot.model_validate(_base() | {"games": games, "weeks": weeks})
    schedule = espn_schedule(snapshot)
    assert [(g.week, g.home_score, g.away_score) for g in schedule.games] == [
        (2, 0.0, 7.5),
        (3, 7.5, 0.0),
        (4, 1.0, 1.0),
    ]
    assert (schedule.regular_weeks, schedule.playoff_teams) == (14, None)
    told = EspnHistorySnapshot.model_validate(_base() | {"regularWeeks": 13, "playoffTeams": 6})
    assert (espn_schedule(told).regular_weeks, espn_schedule(told).playoff_teams) == (13, 6)


def test_the_schedule_leaves_out_games_of_weeks_the_history_does_not_hold() -> None:
    # The week being played is listed with its score so far.
    games = [_game(week=1), _game(week=2, homeScore=12.0, awayScore=45.0)]
    snapshot = EspnHistorySnapshot.model_validate(_base() | {"games": games})
    assert [g.week for g in espn_schedule(snapshot).games] == [1]


def test_espn_input_reads_rosters_starters_and_names() -> None:
    body = _base()
    body["weeks"].append({"week": 2, "teams": [_team(1) | {"starters": []}]})  # not played
    data, moves, names = espn_input(EspnHistorySnapshot.model_validate(body))
    assert data.weeks == [1]
    assert data.rosters[1] == {1: frozenset({"11", "12"}), 2: frozenset({"21", "22"})}
    assert data.starters[1] == {1: frozenset({"11"}), 2: frozenset({"21"})}
    assert names == {"11": "Ann"}
    assert moves == []


# ------------------------------------------------- NFL teams on the past weeks (#1930)


def _named(pid: int, name: str, position_id: int = 2) -> dict[str, Any]:
    return {"id": pid, "fullName": name, "defaultPositionId": position_id}


def _with_players() -> EspnHistorySnapshot:
    body = _base()
    ids = [11, 12, 13, 14, -16007]
    body["weeks"][0]["teams"][0] = _team(1, ids)
    body["players"] = [
        _named(11, "Ann Back"),
        _named(12, "Bea Back"),
        _named(13, "Nobody Known"),
        _named(14, "Twin Back"),
        _named(-16007, "Broncos D/ST", 16),
    ]
    body["draft"] = [_pick(player=15)]
    return EspnHistorySnapshot.model_validate(body)


def _sleeper(pid: str, name: str, team: str | None, espn_id: int | None) -> SleeperPlayer:
    return SleeperPlayer(pid, name, Position.RB, team, espn_id)


def _index() -> SleeperIndex:
    return SleeperIndex(
        [
            _sleeper("1", "Ann Back", "SF", 11),
            _sleeper("2", "Bea Back", "NYJ", None),  # no ESPN number: found by name
            _sleeper("3", "Twin Back", "KC", None),
            _sleeper("4", "Twin Back", "LV", None),  # two of a name: neither is believed
            _sleeper("5", "Cut Since", "DAL", 15),  # drafted, on no roster sent
        ]
    )


def test_a_player_is_matched_and_a_defense_says_its_own_team() -> None:
    snapshot = _with_players()
    teams = espn_teams(snapshot, _index())
    assert teams == {"11": "SF", "12": "NYJ", "15": "DAL", "-16007": "DEN"}
    about = espn_about(snapshot, teams)
    assert about("11") == ("RB", "SF")
    assert about("-16007") == ("DEF", "DEN")
    assert about("13") == ("RB", None)  # no match


def test_without_the_player_list_there_are_no_teams() -> None:
    snapshot = _with_players()
    assert espn_teams(snapshot, None) == {}
    assert espn_about(snapshot, {})("-16007") == ("DEF", None)
