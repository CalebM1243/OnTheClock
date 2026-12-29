"""Synthetic ESPN leagues and players for tests.

Built in code, following ESPN's read API as the open-source projects that use it
describe it; a real mock draft confirmed the shapes the tests rely on (see
``tests/fixtures/espn/README.md``). One real draft room's lines are recorded there and
replayed by ``test_espn_recorded_mock.py``.
"""

from __future__ import annotations

import copy
from typing import Any

from fastapi import FastAPI
from fastapi.testclient import TestClient

# A 10-team, 16-round PPR snake league: QB, 2 RB, 2 WR, TE, FLEX, D/ST, K, 7 bench
# and one IR slot (not drafted).
LINEUP = {"0": 1, "2": 2, "4": 2, "6": 1, "23": 1, "16": 1, "17": 1, "20": 7, "21": 1}

PPR_SCORING = [
    {"statId": 3, "points": 0.04, "pointsOverrides": {}},
    {"statId": 4, "points": 4.0, "pointsOverrides": {}},
    {"statId": 20, "points": -2.0, "pointsOverrides": {}},
    {"statId": 24, "points": 0.1, "pointsOverrides": {}},
    {"statId": 25, "points": 6.0, "pointsOverrides": {}},
    {"statId": 42, "points": 0.1, "pointsOverrides": {}},
    {"statId": 43, "points": 6.0, "pointsOverrides": {}},
    {"statId": 53, "points": 1.0, "pointsOverrides": {}},
    {"statId": 72, "points": -2.0, "pointsOverrides": {}},
    {"statId": 74, "points": 5.0, "pointsOverrides": {}},
    {"statId": 77, "points": 4.0, "pointsOverrides": {}},
    {"statId": 80, "points": 3.0, "pointsOverrides": {}},
    {"statId": 85, "points": -1.0, "pointsOverrides": {}},
    {"statId": 86, "points": 1.0, "pointsOverrides": {}},
    {"statId": 95, "points": 2.0, "pointsOverrides": {"16": 2.0}},
    {"statId": 99, "points": 1.0, "pointsOverrides": {"16": 1.0}},
    {"statId": 209, "points": 1.0, "pointsOverrides": {}},  # 1-point safety: no Sleeper key
]

TEAM_IDS = [1, 2, 3, 4, 5, 6, 7, 8, 9, 11]
"""Team 10 left the league; ESPN does not renumber."""
PICK_ORDER = [5, 2, 11, 1, 9, 3, 7, 4, 8, 6]


def espn_league(
    *,
    draft_type: str = "SNAKE",
    pick_order: list[int] | None = None,
    teams: list[int] | None = None,
    lineup: dict[str, int] | None = None,
    scoring: list[dict[str, Any]] | None = None,
    keeper_count: int = 0,
    picks: list[dict[str, Any]] | None = None,
    in_progress: bool = False,
    drafted: bool = False,
    owner_keys: bool = False,
    sub_type: str | None = None,
    owned: list[int] | None = None,
) -> dict[str, Any]:
    """``sub_type`` is the room's ``leagueSubType`` (left out when ``None``, as older
    extensions did); ``owned`` the teams with an owner, which gives every team a
    ``hasOwner`` (left out when ``None``)."""
    team_ids = TEAM_IDS if teams is None else teams
    sub = {} if sub_type is None else {"leagueSubType": sub_type}
    league: dict[str, Any] = {
        "id": 424242,
        "seasonId": 2027,
        "settings": {
            "name": "Synthetic League",
            "size": len(team_ids),
            "draftSettings": {
                "type": draft_type,
                "pickOrder": PICK_ORDER if pick_order is None else pick_order,
                "timePerSelection": 90,
                "auctionBudget": 200,
                "keeperCount": keeper_count,
                "date": 1819324800000,
                **sub,
            },
            "rosterSettings": {
                "lineupSlotCounts": copy.deepcopy(LINEUP if lineup is None else lineup),
                "positionLimits": {"1": 4, "2": 0},
            },
            "scoringSettings": {
                "scoringItems": copy.deepcopy(PPR_SCORING if scoring is None else scoring)
            },
        },
        "teams": [
            {
                "id": team_id,
                "abbrev": f"T{team_id}",
                "location": "Team",
                "nickname": f"Number {team_id}",
                **({} if owned is None else {"hasOwner": team_id in owned}),
            }
            for team_id in team_ids
        ],
        "draftDetail": {
            "drafted": drafted,
            "inProgress": in_progress,
            "picks": [] if picks is None else picks,
        },
    }
    if owner_keys:
        for team in league["teams"]:
            team["ownerKey"] = owner_key(team["id"])
    return league


def owner_key(team_id: int) -> str:
    """A made-up owner key (the extension's is a SHA-256 of league and owner)."""
    return f"{team_id:02d}" + "ab" * 15


def past_picks(rounds: int = 16, *, first_espn_id: int = 7000) -> list[dict[str, Any]]:
    """A finished snake board in :data:`PICK_ORDER`: pick ``n`` took ESPN player
    ``first_espn_id + n``."""
    teams = len(PICK_ORDER)
    picks = []
    for number in range(1, teams * rounds + 1):
        rnd, index = divmod(number - 1, teams)
        column = index if rnd % 2 == 0 else teams - 1 - index
        picks.append(
            {
                "overallPickNumber": number,
                "roundId": rnd + 1,
                "roundPickNumber": index + 1,
                "teamId": PICK_ORDER[column],
                "playerId": first_espn_id + number,
                "keeper": False,
                "autoDraftTypeId": 0,
            }
        )
    return picks


def espn_past_season(season: str = "2026", **league: Any) -> dict[str, Any]:
    """One earlier season as the extension sends it: a finished board, owner keys."""
    body = espn_league(drafted=True, picks=past_picks(), owner_keys=True, **league)
    body["seasonId"] = int(season)
    players = [
        espn_player(pick["playerId"], f"Player {pick['playerId'] - 2000}", 3, 8)
        for pick in body["draftDetail"]["picks"]
    ]
    return {"season": season, "league": body, "players": players}


def espn_player(espn_id: int, name: str, position_id: int, pro_team_id: int) -> dict[str, Any]:
    return {
        "id": espn_id,
        "fullName": name,
        "defaultPositionId": position_id,
        "proTeamId": pro_team_id,
    }


# A small pool: ESPN id, name, ESPN position id, ESPN pro team id, Sleeper id.
POOL: list[tuple[int, str, int, int, str]] = [
    (4429795, "Jahmyr Gibbs", 2, 8, "9221"),
    (4262921, "Justin Jefferson", 3, 16, "6794"),
    (4241389, "CeeDee Lamb", 3, 6, "6786"),
    (4430807, "Bijan Robinson", 2, 1, "9509"),
    (4362628, "Ja'Marr Chase", 3, 4, "7564"),
    (3916387, "Lamar Jackson", 1, 33, "4881"),
    (3054211, "D.J. Moore Jr.", 3, 3, "4983"),  # Sleeper has no ESPN id for him
    (4040715, "Travis Kelce", 4, 12, "1466"),
    (4426515, "Puka Nacua", 3, 14, "9493"),
    (3121422, "Josh Allen", 1, 2, "4984"),
    (4569618, "Rookie Nobody", 2, 30, ""),  # unknown to Sleeper
]


def espn_players() -> list[dict[str, Any]]:
    return [espn_player(e, n, pos, team) for e, n, pos, team, _ in POOL]


def whole_list(players: dict[str, Any]) -> dict[str, Any]:
    """``players`` padded to the size of a real list: the server refuses a short one."""
    return {f"filler{n}": {} for n in range(2000)} | players


def read_player_list(api: TestClient) -> None:
    """Have the server hold Sleeper's player list before the next request."""
    app, portal = api.app, api.portal
    assert isinstance(app, FastAPI)
    assert portal is not None
    portal.start_task_soon(app.state.sleeper_players.index).result(10)


def sleeper_players_payload() -> dict[str, Any]:
    """Sleeper's ``/players/nfl`` body for the pool, plus defenses and a namesake."""
    positions = {1: "QB", 2: "RB", 3: "WR", 4: "TE"}
    teams = {1: "ATL", 2: "BUF", 3: "CHI", 4: "CIN", 6: "DAL", 8: "DET", 12: "KC",
             14: "LAR", 16: "MIN", 30: "JAX", 33: "BAL"}  # fmt: skip
    payload: dict[str, Any] = {}
    for espn_id, name, position_id, pro_team, sleeper_id in POOL:
        if not sleeper_id:
            continue
        first, _, last = name.partition(" ")
        payload[sleeper_id] = {
            "player_id": sleeper_id,
            "first_name": first,
            "last_name": last,
            "full_name": name.replace(".", "").replace(" Jr", ""),
            "position": positions[position_id],
            "team": teams[pro_team],
            "espn_id": None if sleeper_id == "4983" else str(espn_id),
        }
    # Another Josh Allen (a linebacker), and a free agent namesake of D.J. Moore.
    payload["4985"] = {"player_id": "4985", "full_name": "Josh Allen", "position": "LB",
                       "team": "JAX", "espn_id": 3915168}  # fmt: skip
    payload["7777"] = {"player_id": "7777", "full_name": "DJ Moore", "position": "WR",
                       "team": None, "espn_id": None}  # fmt: skip
    for team in ("DET", "MIN", "WAS"):
        payload[team] = {"player_id": team, "position": "DEF", "team": team}
    payload["broken"] = "not an object"
    return whole_list(payload)
