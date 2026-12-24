"""Synthetic Yahoo leagues, players and draft-room frames for tests.

Built in code from what the issue (#1134) says a Yahoo room sends; nothing here is a
recording of a football room (#1133 will make one).
"""

from __future__ import annotations

import copy
from typing import Any

# A 12-team snake league: QB, 2 RB, 2 WR, TE, W/R/T, K, DEF, 6 bench, one IR (not drafted).
ROSTER = [
    {"position": "QB", "count": 1},
    {"position": "RB", "count": 2},
    {"position": "WR", "count": 2},
    {"position": "TE", "count": 1},
    {"position": "W/R/T", "count": 1},
    {"position": "K", "count": 1},
    {"position": "DEF", "count": 1},
    {"position": "BN", "count": 6},
    {"position": "IR", "count": 1},
]
ROUNDS = 15


def rule(name: str, value: float | str, group: str = "O", **extra: Any) -> dict[str, Any]:
    return {"name": name, "position_type": group, "value": value, **extra}


STANDARD_SCORING = [
    rule("Passing Yards", 0.04, stat_id=4),
    rule("Passing Touchdowns", 4, stat_id=5),
    rule("Interceptions Thrown", -2, stat_id=6),
    rule("Rushing Yards", 0.1, stat_id=9),
    rule("Rushing Touchdowns", 6, stat_id=10),
    rule("Receptions", 1, stat_id=11),
    rule("Receiving Yards", 0.1, stat_id=12),
    rule("Receiving Touchdowns", 6, stat_id=13),
    rule("Fumble Lost", -2, stat_id=18),
    rule("Field Goals 0-19 Yards", 3, "K", stat_id=19),
    rule("Field Goals 20-29 Yards", 3, "K", stat_id=20),
    rule("Field Goals 30-39 Yards", 3, "K", stat_id=21),
    rule("Field Goals 40-49 Yards", 4, "K", stat_id=22),
    rule("Field Goals 50+ Yards", 5, "K", stat_id=23),
    rule("Point After Attempt Made", 1, "K", stat_id=24),
    rule("Sacks Recorded", 1, "DT", stat_id=25),
    rule("Interceptions Made", 2, "DT", stat_id=26),
    rule("Points Allowed 0", 10, "DT", stat_id=27),
    rule("Points Allowed 1-6", 7, "DT", stat_id=28),
    rule("Points Allowed 7-13", 4, "DT", stat_id=29),
    rule("Points Allowed 14-20", 1, "DT", stat_id=30),
    rule("Points Allowed 21-27", 0, "DT", stat_id=31),
    rule("Points Allowed 28-34", -1, "DT", stat_id=32),
    rule("Points Allowed 35+", -4, "DT", stat_id=33),
]
"""Yahoo's names (the extension sends the name of each category from Yahoo's own list)."""

TEAM_IDS = list(range(1, 13))
"""Yahoo numbers a league's teams from 1, in the order they joined: not draft positions."""


def yahoo_league(
    *,
    team_ids: list[int] | None = None,
    draft_positions: dict[int, int] | None = None,
    draft_type: str | None = "live",
    is_auction: bool = False,
    status: str = "predraft",
    roster: list[dict[str, Any]] | None = None,
    scoring: list[dict[str, Any]] | None = None,
    keeper_count: int = 0,
    num_teams: int | None = None,
) -> dict[str, Any]:
    ids = TEAM_IDS if team_ids is None else team_ids
    return {
        "name": "Synthetic Yahoo League",
        "num_teams": len(ids) if num_teams is None else num_teams,
        "draft": {
            "draft_type": draft_type,
            "is_auction": is_auction,
            "status": status,
            "pick_seconds": 60,
            "draft_time": 1819324800,
        },
        "roster_positions": copy.deepcopy(ROSTER if roster is None else roster),
        "scoring": copy.deepcopy(STANDARD_SCORING if scoring is None else scoring),
        "teams": [
            {
                "team_id": team_id,
                "name": f"Team {team_id}",
                **(
                    {}
                    if draft_positions is None
                    else {"draft_position": draft_positions.get(team_id)}
                ),
            }
            for team_id in ids
        ],
        "keeper_count": keeper_count,
    }


def snake_owners(order: list[int], rounds: int = ROUNDS) -> list[int]:
    """The team that owns each pick of a snake draft whose first round goes in ``order``."""
    out: list[int] = []
    for round_no in range(rounds):
        out.extend(order if round_no % 2 == 0 else list(reversed(order)))
    return out


# A real league's order is not the team ids in order: this one is set by Yahoo's draw.
ORDER = [7, 3, 11, 1, 9, 12, 5, 2, 10, 4, 8, 6]


def yahoo_player(
    yahoo_id: int, name: str, position: str, team: str, rank: float | None = None
) -> dict[str, Any]:
    return {
        "id": yahoo_id,
        "name": name,
        "position": position,
        "team": team,
        **({} if rank is None else {"rank": rank}),
    }


# Yahoo id, name, position, NFL team, Sleeper id ("" = unknown to Sleeper).
POOL: list[tuple[int, str, str, str, str]] = [
    (40001, "Jahmyr Gibbs", "RB", "Det", "9221"),
    (40002, "Justin Jefferson", "WR", "Min", "6794"),
    (40003, "CeeDee Lamb", "WR", "Dal", "6786"),
    (40004, "Bijan Robinson", "RB", "Atl", "9509"),
    (40005, "Ja'Marr Chase", "WR", "Cin", "7564"),
    (40006, "Lamar Jackson", "QB", "Bal", "4881"),
    (40007, "Travis Kelce", "TE", "KC", "1466"),
    (40008, "Puka Nacua", "WR", "LAR", "9493"),
    (40009, "Josh Allen", "QB", "Buf", "4984"),
    (40010, "Rookie Nobody", "RB", "Jax", ""),
    (40011, "Detroit Lions", "DEF", "Det", ""),
]


def yahoo_players() -> list[dict[str, Any]]:
    return [
        yahoo_player(y, n, pos, team, rank=float(i + 1))
        for i, (y, n, pos, team, _) in enumerate(POOL)
    ]


def pick_line(pick_no: int, player: int, team: int, cost: int = 0) -> str:
    return f"0|{pick_no}|{player}|{team}|BN|{cost}"


def order_line(owners: list[int]) -> str:
    return "R|" + "|".join(str(o) for o in owners)


def picks_line(picks: list[tuple[int, int, int]]) -> str:
    """``P`` for ``(pick, player, team)`` picks."""
    return "P|" + "|".join(f"{n}={p},{t},0" for n, p, t in picks)
