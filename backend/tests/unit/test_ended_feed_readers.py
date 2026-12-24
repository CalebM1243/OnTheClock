"""An ended ESPN feed or practice draft: who can still read its board."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr
from starlette.websockets import WebSocketDisconnect

from ontheclock.accounts import AccountStore
from ontheclock.adapters.espn import source
from ontheclock.adapters.espn.schemas import EspnLeague
from ontheclock.config import Settings
from ontheclock.main import create_app
from tests.conftest import FakeSleeperAPI
from tests.espn_helpers import espn_league, sleeper_players_payload
from tests.prediction_helpers import add_adp_season, write_sleeper_models
from tests.unit.test_api_espn import FEEDS, owner_line, start_body
from tests.unit.test_api_practice import PRACTICE

NOT_FOUND = 4404
OWNER_FIRST = "live"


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
        assert _first_message(api, url, kb) == NOT_FOUND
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
        before = (_first_message(api, url, ka), _first_message(api, url, kb))
        api.app.state.practice_drafts.end(draft_id)  # type: ignore[attr-defined]
        after = (_first_message(api, url, ka), _first_message(api, url, kb))
        assert before == (OWNER_FIRST, NOT_FOUND)
        assert after == (NOT_FOUND, NOT_FOUND)


def test_a_replaced_feed_stays_its_starters(fake_sleeper: FakeSleeperAPI, tmp_path: Path) -> None:
    fake_sleeper.responses["/players/nfl"] = sleeper_players_payload()
    path = tmp_path / "accounts.sqlite3"
    with AccountStore(path) as store:
        ka, kb = (store.create(n)[1] for n in ("owner", "other"))
    a, b = ({"Authorization": f"Bearer {k}"} for k in (ka, kb))
    settings = Settings(environment="test", accounts_db=path, api_token=SecretStr("t" * 40))
    with TestClient(create_app(settings)) as api:
        old = api.post(FEEDS, json=start_body(), headers=a).json()["feedId"]
        new = api.post(FEEDS, json=start_body(), headers=a).json()["feedId"]
        assert new != old
        assert api.app.state.espn_feeds.get(old) is None  # type: ignore[attr-defined]
        assert api.get(f"{FEEDS}/{old}/live", headers=b).status_code == 404
        url = f"/api/v1/espn/feeds/{old}/channel"
        assert _first_message(api, url, kb) == NOT_FOUND
        assert _first_message(api, url, ka) == "moved"


def test_the_memory_of_ended_owners_is_bounded(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(source, "MAX_REMEMBERED_FEEDS", 2)
    feeds = source.EspnFeeds()
    league = EspnLeague.model_validate(espn_league())
    made = [
        feeds.create(league, league_id=str(n), season="2027", players=[], index=None, client="a")
        for n in range(5)
    ]
    for feed in made:
        feeds.end(feed.feed_id)
    assert feeds.owner_of(made[0].feed_id) is None  # forgotten
    assert len(feeds._ended_owners) == 2
    feeds.close()
