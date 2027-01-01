"""A made-up Sleeper league for the swap and player answers (issue #1147)."""

from __future__ import annotations

from typing import Any

import httpx

from ontheclock.adapters.sleeper.client import (
    DEFAULT_PROJECTIONS_URL,
    DEFAULT_WEEKLY_PROJECTIONS_URL,
)
from tests.conftest import FakeSleeperAPI

LEAGUE = "1180000000000000777"
ME = "100000000000000001"
ROUTE = f"/api/v1/sleeper/leagues/{LEAGUE}"
UPDATED_MS = 1_797_000_000_000


def row(
    pid: str, first: str, last: str, pos: str, pts: float, status: str | None = None
) -> dict[str, Any]:
    return {
        "player_id": pid,
        "stats": {"pts_std": pts},
        "updated_at": UPDATED_MS,
        "player": {
            "first_name": first,
            "last_name": last,
            "position": pos,
            "team": "KC",
            "injury_status": status,
        },
    }


PROJECTED = [
    row("q1", "Quinn", "Alpha", "QB", 20),
    row("b1", "Quinn", "Bench", "QB", 2),
    row("r1", "Rex", "One", "RB", 14),
    row("r2", "Rex", "Two", "RB", 2, "Out"),
    row("r3", "Rex", "Three", "RB", 1),
    row("w1", "Walt", "One", "WR", 12),
    row("w2", "Walt", "Two", "WR", 3),
    row("fa", "Fay", "Free", "RB", 15),
    row("fb", "Fab", "Free", "WR", 11),
    row("s1", "Sam", "Smith", "WR", 5),
    row("s2", "Sue", "Smith", "WR", 4),
    row("theirs", "Theo", "Theirs", "RB", 30),
]
MINE = ["q1", "b1", "r1", "r2", "r3", "w1", "w2"]
"""Seven players for seven roster spots: a full roster."""


def install(fake: FakeSleeperAPI, week: int = 11, **league: Any) -> None:
    """The league on ``fake``: a full roster, one rival with a named team, a lineup of
    QB, 2 RB, WR, FLEX and 2 bench spots."""
    fake.responses.update(
        {
            f"/league/{LEAGUE}": {
                "league_id": LEAGUE,
                "season": "2026",
                "roster_positions": ["QB", "RB", "RB", "WR", "FLEX", "BN", "BN"],
                "scoring_settings": {"rec": 1.0},
                "settings": {"waiver_type": 2, "waiver_budget": 100},
                **league,
            },
            f"/league/{LEAGUE}/rosters": [
                {
                    "roster_id": 1,
                    "owner_id": ME,
                    "players": list(MINE),
                    "settings": {"waiver_budget_used": 30},
                },
                {"roster_id": 2, "owner_id": "2", "players": ["theirs"], "settings": {}},
            ],
            f"/league/{LEAGUE}/users": [
                {"user_id": "2", "display_name": "rival", "metadata": {"team_name": "The Rivals"}},
            ],
            "/state/nfl": {"season": "2026", "season_type": "regular", "week": week},
            "/user/me_user": {"user_id": ME, "username": "me_user"},
        }
    )
    fake.router.get(url__regex=r".*/stats/nfl/.*").mock(return_value=httpx.Response(200, json=[]))
    for base in (DEFAULT_WEEKLY_PROJECTIONS_URL, DEFAULT_PROJECTIONS_URL):
        fake.router.get(url__startswith=f"{base}/projections/").mock(
            side_effect=lambda request: httpx.Response(200, json=PROJECTED)
        )
