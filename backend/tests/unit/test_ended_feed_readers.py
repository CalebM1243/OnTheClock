"""An ended ESPN feed or practice draft: who can still read its board."""

import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from ontheclock.accounts import AccountStore
from ontheclock.config import Settings
from ontheclock.main import create_app
from tests.espn_helpers import sleeper_players_payload
from tests.unit.test_api_espn import FEEDS, owner_line, start_body


@pytest.mark.parametrize("how", ["finished", "ended"])
def test_ended_feed_reader(fake_sleeper, tmp_path, how):
    fake_sleeper.responses["/players/nfl"] = sleeper_players_payload()
    path = tmp_path / "accounts.sqlite3"
    with AccountStore(path) as s:
        ka, kb = (s.create(n)[1] for n in ("owner", "other"))
    a, b = ({"Authorization": f"Bearer {k}"} for k in (ka, kb))
    with TestClient(
        create_app(Settings(environment="test", accounts_db=path, api_token="t" * 40))
    ) as api:
        st = api.post(FEEDS, json=start_body(), headers=a).json()
        f = st["feedId"]
        lines = ["STATE 1", owner_line(st["context"], 1, 4429795)]
        assert (
            api.post(
                f"{FEEDS}/{f}/frames", json={"writeKey": st["writeKey"], "lines": lines}, headers=a
            ).status_code
            == 200
        )
        assert api.get(f"{FEEDS}/{f}/live", headers=a).status_code == 200
        assert api.get(f"{FEEDS}/{f}/live", headers=b).status_code == 404
        if how == "ended":
            api.app.state.espn_feeds.end(f)
        else:
            api.app.state.espn_feeds.get(f).source.close()
            assert api.app.state.espn_feeds.get(f) is None
        got = {
            n: api.get(f"{FEEDS}/{f}/live", headers=h).status_code
            for n, h in (("owner", a), ("other", b))
        }

        def ws(key):
            with api.websocket_connect(f"/api/v1/espn/feeds/{f}/channel") as w:
                w.send_json({"token": key})
                try:
                    return w.receive_json().get("type")
                except WebSocketDisconnect as e:
                    return e.code

        got["owner ws"], got["other ws"] = ws(ka), ws(kb)
        print(how, got)
        assert got["owner"] == 200, got
        assert got["other"] == 404, got
        assert isinstance(got["other ws"], int) or got["other ws"] == "error", got


def test_ended_practice_channel(fake_sleeper, tmp_path):
    from tests.prediction_helpers import add_adp_season, write_sleeper_models
    from tests.unit.test_api_practice_by_hand import PRACTICE

    m = write_sleeper_models(tmp_path / "models")
    add_adp_season(m, "2027/ppr")
    path = tmp_path / "accounts.sqlite3"
    with AccountStore(path) as s:
        ka, kb = (s.create(n)[1] for n in ("owner", "other"))
    with TestClient(
        create_app(
            Settings(environment="test", accounts_db=path, models_dir=m, prediction_runs=100)
        )
    ) as api:
        r = api.post(
            PRACTICE, json={"mode": "byHand", "slot": 3}, headers={"Authorization": f"Bearer {ka}"}
        )
        assert r.status_code == 201, r.text
        d = r.json()["draftId"]
        url = f"/api/v1/practice/drafts/{d}/channel"

        def ws(key):
            with api.websocket_connect(url) as w:
                w.send_json({"token": key})
                try:
                    return w.receive_json().get("type")
                except WebSocketDisconnect as e:
                    return e.code

        before = ws(ka), ws(kb)
        api.app.state.practice_drafts.end(d)
        after = ws(ka), ws(kb)
        print("practice owner,other before", before, "after end", after)
        assert isinstance(after[1], int)
