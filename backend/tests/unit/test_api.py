from __future__ import annotations

from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient

from ontheclock.config import Settings
from ontheclock.main import create_app
from tests.conftest import FakeSleeperAPI


@pytest.fixture
def api(fake_sleeper: FakeSleeperAPI) -> Iterator[TestClient]:
    app = create_app(Settings(environment="test"))
    with TestClient(app) as client:
        yield client


def test_healthz(api: TestClient) -> None:
    response = api.get("/healthz")
    assert response.status_code == 200
    assert response.json()["status"] == "ok"
    assert response.json()["environment"] == "test"


def test_draft_context(api: TestClient, fake_sleeper: FakeSleeperAPI) -> None:
    fake_sleeper.load_scenario("league_snake_3rr")
    response = api.get("/api/v1/sleeper/drafts/1180000000000000101/context")
    assert response.status_code == 200
    body = response.json()
    assert body["settings"]["draftType"] == "snake"
    assert body["leagueKind"] == "keeper"
    assert len(body["managers"]) == 12


def test_draft_picks(api: TestClient, fake_sleeper: FakeSleeperAPI) -> None:
    fake_sleeper.load_scenario("league_auction")
    response = api.get("/api/v1/sleeper/drafts/1180000000000000303/picks")
    assert response.status_code == 200
    picks = response.json()
    assert len(picks) == 12
    assert picks[0]["auctionAmount"] == 62
    assert picks[0]["player"]["playerKey"] == "sleeper:5000"


def test_league_draft(api: TestClient, fake_sleeper: FakeSleeperAPI) -> None:
    fake_sleeper.load_scenario("league_snake_3rr")
    response = api.get("/api/v1/sleeper/leagues/1180000000000000001/draft")
    assert response.status_code == 200
    assert response.json()["draftId"] == "1180000000000000101"


@pytest.mark.parametrize(
    ("failures", "payload", "status"),
    [
        ([], None, 404),  # unknown draft
        ([503, 503, 503], None, 503),  # Sleeper down
        ([], {"draft_id": "x"}, 502),  # Sleeper changed its API
    ],
)
def test_errors_map_to_http(
    api: TestClient,
    fake_sleeper: FakeSleeperAPI,
    failures: list[int],
    payload: object,
    status: int,
) -> None:
    fake_sleeper.failures.extend(failures)
    if payload is not None:
        fake_sleeper.responses["/draft/x"] = payload
    assert api.get("/api/v1/sleeper/drafts/x/context").status_code == status
