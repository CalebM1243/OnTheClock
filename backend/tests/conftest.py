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
