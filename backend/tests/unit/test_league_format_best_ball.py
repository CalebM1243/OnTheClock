"""``/sleeper/leagues/{id}/format`` says that a league is best ball (issue #1568)."""

from __future__ import annotations

from typing import Any

import pytest
from fastapi.testclient import TestClient

from ontheclock.config import Settings
from ontheclock.main import create_app
from tests.conftest import FakeSleeperAPI

LEAGUE = "1180"


def _format(sleeper: FakeSleeperAPI, settings: Any) -> dict[str, Any]:
    sleeper.responses[f"/league/{LEAGUE}"] = {
        "league_id": LEAGUE,
        "season": "2026",
        "status": "in_season",
        "settings": settings,
    }
    with TestClient(create_app(Settings(environment="test"))) as api:
        response = api.get(f"/api/v1/sleeper/leagues/{LEAGUE}/format")
    assert response.status_code == 200
    body: dict[str, Any] = response.json()
    return body


@pytest.mark.parametrize(
    ("settings", "best_ball", "nothing"),
    [
        ({"type": 0}, False, False),
        ({"type": 0, "best_ball": 0, "disable_adds": 1, "disable_trades": 1}, False, False),
        ({"type": 0, "best_ball": 1}, True, False),
        ({"type": 0, "best_ball": 1, "disable_adds": 1}, True, True),
        # A dynasty league still trades, unless that is switched off too.
        ({"type": 2, "best_ball": 1, "disable_adds": 1}, True, False),
        ({"type": 2, "best_ball": 1, "disable_adds": 1, "disable_trades": 1}, True, True),
        ({"type": 2, "best_ball": 1, "disable_trades": 1}, True, False),
        ({"type": 0, "best_ball": "odd"}, False, False),
        (None, False, False),
    ],
)
def test_a_best_ball_league_says_so(
    fake_sleeper: FakeSleeperAPI, settings: Any, best_ball: bool, nothing: bool
) -> None:
    """Both are left out of the answer when false."""
    body = _format(fake_sleeper, settings)
    assert body.get("bestBall") is (True if best_ball else None)
    assert body.get("nothingToDecide") is (True if nothing else None)
