"""BUG: the keeper calculator's form and API take 2..20 teams, but 17-20 team leagues are
refused with 422 "teams must be in 2..16".

``api/keepers.py`` ``KeeperLeague.teams`` is ``le=MAX_TEAMS`` from ``recommend/keepers.py``
(20), the page (clients/src/keepers/KeepersApp.tsx) offers up to 20 teams, and
``recommend/keeper_league.format_of`` clamps a Sleeper league to 2..20. But
``_league_of`` builds a ``sanity.leagues.League``, whose ``MAX_TEAMS`` is 16, so any
17-20 team league fails both ``POST /api/v1/keepers`` and the Sleeper league read
(``GET /api/v1/keepers/sleeper/{id}`` of an 18-team league answers 422 too).
Either the limits should agree (form/API to 16) or the calculator should not depend
on the League's 16-team cap.

Goes in backend/tests/unit (uses the fixtures of test_api_keepers.py).
"""

from __future__ import annotations

from fastapi.testclient import TestClient

from tests.conftest import FakeSleeperAPI
from tests.unit.test_api_keepers import LEAGUE, _api, in_2027

__all__ = ["in_2027"]


def test_an_eighteen_team_keeper_league_is_compared(fake_sleeper: FakeSleeperAPI) -> None:
    body = {
        "league": {**LEAGUE, "teams": 18, "slot": 3},
        "candidates": [{"playerId": "9005", "round": 9}],
    }
    api: TestClient
    with _api(fake_sleeper) as api:
        answer = api.post("/api/v1/keepers", json=body)
    assert answer.status_code == 200, answer.text
