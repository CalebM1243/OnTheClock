"""Builds small synthetic Sleeper user/draft graphs for crawler tests."""

from __future__ import annotations

from typing import Any

from tests.conftest import FakeSleeperAPI


def user_id(n: int) -> str:
    return f"90000000000{n:04d}"


def draft_json(
    draft_id: str,
    users: list[str],
    *,
    league_id: str | None = "L-secret-1",
    status: str = "complete",
    draft_type: str = "snake",
    rounds: int = 2,
    season: str = "2026",
) -> dict[str, Any]:
    teams = len(users)
    return {
        "draft_id": draft_id,
        "league_id": league_id,
        "type": draft_type,
        "status": status,
        "season": season,
        "sport": "nfl",
        "start_time": 1786000000000,
        "settings": {"teams": teams, "rounds": rounds, "slots_qb": 1, "slots_bn": rounds - 1},
        "metadata": {"scoring_type": "half_ppr"},
        "draft_order": {u: i + 1 for i, u in enumerate(users)},
        "slot_to_roster_id": {str(i + 1): i + 1 for i in range(teams)},
    }


def picks_json(
    draft_id: str, users: list[str], rounds: int = 2, *, missing: int = 0
) -> list[dict[str, Any]]:
    teams = len(users)
    picks = []
    for n in range(1, teams * rounds + 1 - missing):
        rnd = (n - 1) // teams + 1
        idx = (n - 1) % teams
        slot = idx + 1 if rnd % 2 == 1 else teams - idx
        picks.append(
            {
                "draft_id": draft_id,
                "pick_no": n,
                "round": rnd,
                "draft_slot": slot,
                "roster_id": slot,
                "picked_by": users[slot - 1],
                "player_id": f"{1000 + n}",
                "is_keeper": None,
                "metadata": {
                    "first_name": "Player",
                    "last_name": str(n),
                    "position": "QB" if n % 3 == 0 else "RB",
                    "team": "KC",
                    "amount": "",
                },
            }
        )
    return picks


def league_json(league_id: str, kind: int = 0) -> dict[str, Any]:
    return {
        "league_id": league_id,
        "season": "2026",
        "roster_positions": ["QB", "BN"],
        "scoring_settings": {"rec": 0.5},
        "settings": {"type": kind},
    }


def add_draft(
    fake: FakeSleeperAPI,
    draft_id: str,
    users: list[str],
    *,
    missing_picks: int = 0,
    league_kind: int = 0,
    **kwargs: Any,
) -> dict[str, Any]:
    draft = draft_json(draft_id, users, **kwargs)
    fake.responses[f"/draft/{draft_id}"] = draft
    fake.responses[f"/draft/{draft_id}/picks"] = picks_json(
        draft_id, users, draft["settings"]["rounds"], missing=missing_picks
    )
    if draft["league_id"]:
        fake.responses[f"/league/{draft['league_id']}"] = league_json(
            draft["league_id"], league_kind
        )
    return draft


def list_drafts(fake: FakeSleeperAPI, user: str, season: str, drafts: list[dict[str, Any]]) -> None:
    fake.responses[f"/user/{user}/drafts/nfl/{season}"] = [
        {k: d[k] for k in ("draft_id", "league_id", "type", "status", "season", "sport")}
        for d in drafts
    ]
