"""An ended ESPN feed or practice draft: who can still read its board."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr
from starlette.websockets import WebSocketDisconnect

from ontheclock.accounts import AccountStore
from ontheclock.config import Settings
from ontheclock.main import create_app
from tests.conftest import FakeSleeperAPI
from tests.espn_helpers import sleeper_players_payload
from tests.prediction_helpers import add_adp_season, write_sleeper_models
from tests.unit.test_api_espn import FEEDS, owner_line, start_body
from tests.unit.test_api_practice import PRACTICE


def _first_message(api: TestClient, url: str, key: str) -> Any:
    """What the channel answers to ``key``: its first message type, or the close code."""
    with api.websocket_connect(url) as ws:
        ws.send_json({"token": key})
        try:
            return ws.receive_json().get("type")
        except WebSocketDisconnect as error:
            return error.code


@pytest.mark.parametrize("how", ["finished", "ended"])
def test_ended_feed_reader(fake_sleeper: FakeSleeperAPI, tmp_path: Path, how: str) -> None:
    fake_sleeper.responses["/players/nfl"] = sleeper_players_payload()
    path = tmp_path / "accounts.sqlite3"
    with AccountStore(path) as store:
        ka, kb = (store.create(n)[1] for n in ("owner", "other"))
    a, b = ({"Authorization": f"Bearer {k}"} for k in (ka, kb))
    settings = Settings(environment="test", accounts_db=path, api_token=SecretStr("t" * 40))
    with TestClient(create_app(settings)) as api:
        feeds = api.app.state.espn_feeds  # type: ignore[attr-defined]
        started = api.post(FEEDS, json=start_body(), headers=a).json()
        feed_id = started["feedId"]
        lines = ["STATE 1", owner_line(started["context"], 1, 4429795)]
        posted = api.post(
            f"{FEEDS}/{feed_id}/frames",
            json={"writeKey": started["writeKey"], "lines": lines},
            headers=a,
        )
        assert posted.status_code == 200
        assert api.get(f"{FEEDS}/{feed_id}/live", headers=a).status_code == 200
        assert api.get(f"{FEEDS}/{feed_id}/live", headers=b).status_code == 404
        if how == "ended":
            feeds.end(feed_id)
        else:
            feeds.get(feed_id).source.close()
            assert feeds.get(feed_id) is None
        assert api.get(f"{FEEDS}/{feed_id}/live", headers=a).status_code == 200
        assert api.get(f"{FEEDS}/{feed_id}/live", headers=b).status_code == 404
        url = f"/api/v1/espn/feeds/{feed_id}/channel"
        assert _first_message(api, url, kb) in (4404, 1008, "error")
        assert _first_message(api, url, ka) == "live"


def test_ended_practice_channel(fake_sleeper: FakeSleeperAPI, tmp_path: Path) -> None:
    models = write_sleeper_models(tmp_path / "models")
    add_adp_season(models, "2027/ppr")
    path = tmp_path / "accounts.sqlite3"
    with AccountStore(path) as store:
        ka, kb = (store.create(n)[1] for n in ("owner", "other"))
    settings = Settings(
        environment="test", accounts_db=path, models_dir=models, prediction_runs=100
    )
    with TestClient(create_app(settings)) as api:
        made = api.post(
            PRACTICE, json={"mode": "byHand", "slot": 3}, headers={"Authorization": f"Bearer {ka}"}
        )
        assert made.status_code == 201, made.text
        draft_id = made.json()["draftId"]
        url = f"/api/v1/practice/drafts/{draft_id}/channel"
        assert _first_message(api, url, kb) in (4404, 1008, "error")
        api.app.state.practice_drafts.end(draft_id)  # type: ignore[attr-defined]
        assert isinstance(_first_message(api, url, kb), int)
        assert isinstance(_first_message(api, url, ka), int)
