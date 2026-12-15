"""Small synthetic Sleeper league seasons for the season crawler's tests.

Shapes follow Sleeper's published docs for ``/league/<id>/rosters``, ``matchups/<week>``
and ``transactions/<week>``. Ids are made up; ``creator`` and ``metadata.notes`` carry
markers that must never reach a stored season."""

from __future__ import annotations

from typing import Any

from tests.conftest import FakeSleeperAPI

SECRET_NOTE = "NOTE-FROM-A-MANAGER"


def user_id(n: int) -> str:
    return f"77000000000{n:04d}"


def league_json(
    league_id: str,
    owners: list[str],
    *,
    season: str = "2025",
    status: str = "complete",
    kind: int = 0,
    best_ball: int = 0,
    waiver_type: int = 2,
    last_scored_leg: int | None = 3,
    draft_id: str | None = None,
    previous: str | None = "0",
) -> dict[str, Any]:
    settings: dict[str, Any] = {
        "type": kind,
        "best_ball": best_ball,
        "num_teams": len(owners),
        "waiver_type": waiver_type,
        "waiver_budget": 100,
        "waiver_day_of_week": 2,
        "playoff_week_start": 15,
        "trade_deadline": 11,
    }
    if last_scored_leg is not None:
        settings["last_scored_leg"] = last_scored_leg
    return {
        "league_id": league_id,
        "name": "Secret League Name",
        "season": season,
        "status": status,
        "sport": "nfl",
        "total_rosters": len(owners),
        "draft_id": draft_id or f"{league_id}9",
        "previous_league_id": previous,
        "roster_positions": ["QB", "RB", "WR", "FLEX", "BN", "BN"],
        "scoring_settings": {"rec": 1.0, "pass_td": 4.0},
        "settings": settings,
    }


def rosters_json(
    owners: list[str], co_owners: dict[int, str] | None = None
) -> list[dict[str, Any]]:
    """``co_owners``: roster id -> a co-owner's account id."""
    co_owners = co_owners or {}
    return [
        {
            "roster_id": i + 1,
            "owner_id": owner,
            "co_owners": [co_owners[i + 1]] if i + 1 in co_owners else None,
            "players": [f"{100 + 10 * i + k}" for k in range(4)],
            "starters": [f"{100 + 10 * i + k}" for k in range(3)],
            "settings": {
                "wins": i,
                "losses": 3 - i,
                "ties": 0,
                "fpts": 300 + i,
                "fpts_decimal": 25,
                "waiver_budget_used": 10 * i,
                "waiver_position": i + 1,
            },
        }
        for i, owner in enumerate(owners)
    ]


def matchups_json(teams: int, week: int) -> list[dict[str, Any]]:
    out = []
    for i in range(teams):
        players = [f"{100 + 10 * i + k}" for k in range(4)]
        out.append(
            {
                "roster_id": i + 1,
                "matchup_id": i // 2 + 1,
                "points": 90.5 + i + week,
                "custom_points": None,
                "starters": players[:3],
                "players": players,
                "players_points": {p: 10.0 + k for k, p in enumerate(players)},
                "starters_points": [10.0, 11.0, 12.0],
            }
        )
    return out


def transactions_json(week: int, creator: str) -> list[dict[str, Any]]:
    """A won FAAB claim, a lost one for the same player, a free agent add, a trade
    with FAAB and a draft pick, and a pending claim (never kept)."""
    base = {"creator": creator, "consenter_ids": [1], "metadata": {"notes": SECRET_NOTE}}
    return [
        base | {
            "transaction_id": f"9{week}01", "type": "waiver", "status": "complete", "leg": week,
            "roster_ids": [1], "adds": {"500": 1}, "drops": {"100": 1},
            "settings": {"waiver_bid": 18, "seq": 0},
            "created": 1_757_000_000_000 + week, "status_updated": 1_757_100_000_000,
            "draft_picks": [], "waiver_budget": [],
        },
        base | {
            "transaction_id": f"9{week}02", "type": "waiver", "status": "failed", "leg": week,
            "roster_ids": [2], "adds": {"500": 2}, "drops": None,
            "settings": {"waiver_bid": 12, "seq": 1},
            "created": 1_757_000_060_000, "status_updated": 1_757_100_000_000,
            "draft_picks": [], "waiver_budget": [],
        },
        base | {
            "transaction_id": f"9{week}03", "type": "free_agent", "status": "complete",
            "leg": week, "roster_ids": [3], "adds": {"501": 3}, "drops": {"120": 3},
            "settings": None, "created": 1_757_200_000_000, "status_updated": 1_757_200_000_000,
            "draft_picks": [], "waiver_budget": [],
        },
        base | {
            "transaction_id": f"9{week}04", "type": "trade", "status": "complete", "leg": week,
            "roster_ids": [1, 2], "adds": {"101": 2, "111": 1}, "drops": {"101": 1, "111": 2},
            "settings": None, "created": 1_757_300_000_000, "status_updated": 1_757_300_000_000,
            "draft_picks": [{"season": "2026", "round": 1, "roster_id": 1}],
            "waiver_budget": [{"sender": 1, "receiver": 2, "amount": 5}],
        },
        base | {
            "transaction_id": f"9{week}05", "type": "waiver", "status": "pending", "leg": week,
            "roster_ids": [4], "adds": {"502": 4}, "drops": None,
            "settings": {"waiver_bid": 1}, "created": 1_757_400_000_000,
            "status_updated": 1_757_400_000_000, "draft_picks": [], "waiver_budget": [],
        },
    ]  # fmt: skip


def draft_json(draft_id: str, league_id: str, teams: int, season: str = "2025") -> dict[str, Any]:
    return {
        "draft_id": draft_id,
        "league_id": league_id,
        "type": "snake",
        "status": "complete",
        "season": season,
        "settings": {"teams": teams, "rounds": 2},
    }


def picks_json(draft_id: str, owners: list[str]) -> list[dict[str, Any]]:
    teams = len(owners)
    return [
        {
            "draft_id": draft_id,
            "pick_no": n,
            "round": (n - 1) // teams + 1,
            "draft_slot": (n - 1) % teams + 1,
            "roster_id": (n - 1) % teams + 1,
            "picked_by": owners[(n - 1) % teams],
            "player_id": f"{100 + n}",
            "is_keeper": None,
            "metadata": {"amount": ""},
        }
        for n in range(1, 2 * teams + 1)
    ]


def add_league(
    fake: FakeSleeperAPI,
    league_id: str,
    owners: list[str],
    *,
    co_owners: dict[int, str] | None = None,
    **kwargs: Any,
) -> dict[str, Any]:
    league = league_json(league_id, owners, **kwargs)
    fake.responses[f"/league/{league_id}"] = league
    fake.responses[f"/league/{league_id}/rosters"] = rosters_json(owners, co_owners)
    draft_id = league["draft_id"]
    fake.responses[f"/draft/{draft_id}"] = draft_json(
        draft_id, league_id, len(owners), league["season"]
    )
    fake.responses[f"/draft/{draft_id}/picks"] = picks_json(draft_id, owners)
    for week in range(1, 19):
        fake.responses[f"/league/{league_id}/matchups/{week}"] = matchups_json(len(owners), week)
        fake.responses[f"/league/{league_id}/transactions/{week}"] = transactions_json(
            week, owners[0]
        )
    return league


def list_leagues(
    fake: FakeSleeperAPI, user: str, season: str, leagues: list[dict[str, Any]]
) -> None:
    fake.responses[f"/user/{user}/leagues/nfl/{season}"] = leagues
