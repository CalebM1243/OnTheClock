"""Shared test helpers: fixture loading and a fake Sleeper API on top of respx."""

from __future__ import annotations

import json
from collections.abc import Iterator
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx
import pytest
import respx

from ontheclock.adapters.sleeper.client import DEFAULT_BASE_URL, SleeperClient

FIXTURES = Path(__file__).parent / "fixtures"
SLEEPER_FIXTURES = FIXTURES / "sleeper"
FIXED_NOW = datetime(2027, 8, 28, 19, 0, tzinfo=UTC)


def load_sleeper(scenario: str, name: str) -> Any:
    return json.loads((SLEEPER_FIXTURES / scenario / f"{name}.json").read_text())


@dataclass
class FakeSleeperAPI:
    """Serves Sleeper JSON from a mutable dict of ``path -> payload``.

    Tests change ``responses`` between polls to simulate a live draft, and push onto
    ``failures`` to make the next N requests fail with that status code.
    """

    router: respx.MockRouter
    responses: dict[str, Any] = field(default_factory=dict)
    failures: list[int] = field(default_factory=list)
    calls: list[str] = field(default_factory=list)

    def __post_init__(self) -> None:
        self.router.get(url__startswith=DEFAULT_BASE_URL).mock(side_effect=self._handle)

    def _handle(self, request: httpx.Request) -> httpx.Response:
        path = request.url.path.removeprefix("/v1")
        self.calls.append(path)
        if self.failures:
            return httpx.Response(self.failures.pop(0))
        if path not in self.responses:
            return httpx.Response(200, content=b"null")  # Sleeper's "not found"
        return httpx.Response(200, json=self.responses[path])

    def load_scenario(self, scenario: str) -> None:
        draft = load_sleeper(scenario, "draft")
        draft_id = draft["draft_id"]
        self.responses[f"/draft/{draft_id}"] = draft
        self.responses[f"/draft/{draft_id}/picks"] = load_sleeper(scenario, "picks")
        self.responses[f"/draft/{draft_id}/traded_picks"] = load_sleeper(scenario, "traded_picks")
        if league_id := draft.get("league_id"):
            league = load_sleeper(scenario, "league")
            self.responses[f"/league/{league_id}"] = league
            self.responses[f"/league/{league_id}/users"] = load_sleeper(scenario, "users")
            self.responses[f"/league/{league_id}/rosters"] = load_sleeper(scenario, "rosters")
            self.responses[f"/league/{league_id}/drafts"] = [draft]

    def add_past_season(
        self,
        scenario: str,
        *,
        league_id: str,
        season: str,
        current_league_id: str | None = None,
        previous_league_id: str | None = None,
        rounds: int = 6,
        status: str = "complete",
        draft_order: dict[str, int] | None = None,
        picks: int | None = None,
    ) -> str:
        """Add an earlier season of ``scenario``'s league: same teams, a finished snake
        draft in which every team took the best player left (ids 5000, 5001, ...).
        Links ``current_league_id`` back to it when given. Returns the past draft's id.
        ``draft_order`` (user id -> slot) seats the managers differently that year."""
        league = load_sleeper(scenario, "league")
        draft = load_sleeper(scenario, "draft")
        draft_id = f"{league_id}9"
        teams = draft["settings"]["teams"]
        draft = draft | {
            "draft_id": draft_id,
            "league_id": league_id,
            "season": season,
            "status": status,
            "start_time": int(datetime(int(season), 8, 20, tzinfo=UTC).timestamp() * 1000),
            "settings": draft["settings"] | {"rounds": rounds, "reversal_round": 0},
            "draft_order": draft_order if draft_order is not None else draft["draft_order"],
        }
        user_of_slot = {slot: user for user, slot in draft["draft_order"].items()}
        made = []
        for n in range(1, (teams * rounds if picks is None else picks) + 1):
            rnd, idx = (n - 1) // teams + 1, (n - 1) % teams
            slot = idx + 1 if rnd % 2 == 1 else teams - idx
            made.append(
                {
                    "draft_id": draft_id,
                    "pick_no": n,
                    "round": rnd,
                    "draft_slot": slot,
                    "roster_id": draft["slot_to_roster_id"][str(slot)],
                    "picked_by": user_of_slot.get(slot),
                    "player_id": str(4999 + n),
                    "is_keeper": None,
                    "metadata": {
                        "first_name": "Player",
                        "last_name": str(4999 + n),
                        "position": "RB",
                    },
                }
            )
        self.responses[f"/league/{league_id}"] = league | {
            "league_id": league_id,
            "season": season,
            "status": "complete",
            "draft_id": draft_id,
            "previous_league_id": previous_league_id,
        }
        self.responses[f"/league/{league_id}/drafts"] = [draft]
        self.responses[f"/league/{league_id}/rosters"] = load_sleeper(scenario, "rosters")
        self.responses[f"/league/{league_id}/users"] = load_sleeper(scenario, "users")
        self.responses[f"/draft/{draft_id}"] = draft
        self.responses[f"/draft/{draft_id}/picks"] = made
        if current_league_id is not None:
            current = self.responses[f"/league/{current_league_id}"]
            self.responses[f"/league/{current_league_id}"] = current | {
                "previous_league_id": league_id
            }
        return draft_id


@pytest.fixture
def fake_sleeper() -> Iterator[FakeSleeperAPI]:
    with respx.mock(assert_all_called=False) as router:
        yield FakeSleeperAPI(router)


async def _no_sleep(_: float) -> None:
    return None


@pytest.fixture
async def sleeper_client(fake_sleeper: FakeSleeperAPI) -> Any:
    async with SleeperClient(sleep=_no_sleep, backoff_seconds=0) as client:
        yield client
