"""Did we call it? on whole drafts followed as people follow them: a Sleeper draft the server
polls and an ESPN draft the extension sends, each with an account (issue #3048)."""

from __future__ import annotations

import time
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from ontheclock.api.called import get_called_of
from tests.conftest import FakeSleeperAPI
from tests.espn_helpers import PICK_ORDER, whole_list
from tests.prediction_helpers import POSITION_CYCLE, add_adp_season, write_sleeper_models
from tests.unit.test_api import LIVE_ID, PICKS_PATH, live_api, wait_for
from tests.unit.test_api_espn import (
    FEEDS,
    account_headers,
    espn_api,
    owner_line,
    start_body,
    until,
)


def _asked(api: TestClient, url: str, headers: dict[str, str], slot: int) -> dict[str, Any]:
    """Follow the draft on its channel until the odds for ``slot`` came."""
    with api.websocket_connect(url) as socket:
        socket.send_json({"token": headers["Authorization"].split()[1], "slot": slot})
        answer: dict[str, Any] = until(
            socket.receive_json, lambda m: m["type"] in ("availability", "unavailable")
        )
    assert answer["type"] == "availability", answer
    return answer


def _card(api: TestClient, path: str, headers: dict[str, str]) -> dict[str, Any]:
    def ask() -> dict[str, Any]:
        response = api.get(f"/api/v1/called/{path}?season=2027", headers=headers)
        assert response.status_code == 200, response.text
        body: dict[str, Any] = response.json()
        return body

    for _ in range(1500):
        if (body := ask())["status"] == "ready":
            card: dict[str, Any] = body["card"]
            return card
        time.sleep(0.02)
    raise AssertionError(f"no card came: {body}")


def _accounts(tmp_path: Path) -> tuple[Path, dict[str, str], dict[str, str]]:
    path = tmp_path / "accounts.sqlite3"
    mine, theirs = account_headers(path, "ann", "bob")
    return path, mine, theirs


def test_a_sleeper_draft_joined_after_ten_picks(
    fake_sleeper: FakeSleeperAPI, tmp_path: Path
) -> None:
    models = write_sleeper_models(tmp_path / "models")
    path, mine, theirs = _accounts(tmp_path)
    fake_sleeper.load_scenario("league_snake_3rr")
    mine_is = fake_sleeper.responses[f"/draft/{LIVE_ID}"]["slot_to_roster_id"]["3"]
    picks = list(fake_sleeper.responses[PICKS_PATH])
    fake_sleeper.responses[PICKS_PATH] = picks[:10]
    with live_api(accounts_db=path, models_dir=models, prediction_runs=100) as api:
        _asked(api, f"/api/v1/sleeper/drafts/{LIVE_ID}/channel", mine, 3)
        assert api.get(f"/api/v1/called/sleeper/{LIVE_ID}?season=2027", headers=mine).json() == {
            "status": "none",
            "card": None,
        }
        fake_sleeper.responses[PICKS_PATH] = picks
        fake_sleeper.responses[f"/draft/{LIVE_ID}"] = {
            **fake_sleeper.responses[f"/draft/{LIVE_ID}"],
            "status": "complete",
        }
        card = _card(api, f"sleeper/{LIVE_ID}", mine)
        others = [
            p
            for p in picks[10:]
            if p["roster_id"] != mine_is and not p["is_keeper"] and p["picked_by"]
        ]
        assert card["since"] == 11
        assert card["picks"] == len(others)
        assert sum(one["picks"] for one in card["teams"]) == len(others)
        assert 0 < card["three"] <= len(others)
        # Nobody else gets it, and it goes with the account.
        nobody = api.get(f"/api/v1/called/sleeper/{LIVE_ID}?season=2027", headers=theirs)
        assert nobody.json()["status"] == "none"
        gone = api.app.state.account_data.forget(1)  # type: ignore[attr-defined]
        assert gone is not None
        assert get_called_of(api.app).count("account:1") == 0  # type: ignore[arg-type]
        assert [t.drafts for t in get_called_of(api.app).totals()] == [1]  # type: ignore[arg-type]


@pytest.mark.timeout(60)
def test_an_espn_draft_the_extension_sent(fake_sleeper: FakeSleeperAPI, tmp_path: Path) -> None:
    models = write_sleeper_models(tmp_path / "models")
    add_adp_season(models, "2027/ppr")
    path, mine, _ = _accounts(tmp_path)
    fake_sleeper.responses["/players/nfl"] = whole_list(
        {
            str(5000 + i): {
                "full_name": f"Player {5000 + i}",
                # The table's players start at 4984, so its positions run one ahead.
                "position": str(POSITION_CYCLE[(i + 1) % len(POSITION_CYCLE)]),
                "team": "DET",
                "espn_id": 7000 + i,
            }
            for i in range(300)
        }
    )
    with espn_api(accounts_db=path, models_dir=models, prediction_runs=100) as api:
        body = {**start_body(), "teamId": PICK_ORDER[3]}
        started = api.post(FEEDS, json=body, headers=mine).json()
        feed = f"{FEEDS}/{started['feedId']}"
        lines = [owner_line(started["context"], n, 7000 + n) for n in range(1, 161)]

        def send(some: list[str]) -> None:
            sent = {"writeKey": started["writeKey"], "lines": some}
            wait_for(
                lambda: api.post(f"{feed}/frames", json=sent, headers=mine),
                lambda answer: answer.status_code == 200,
            )

        api.app.state.called_service._pause = 0  # type: ignore[attr-defined]
        _asked(api, f"{feed}/channel", mine, 4)
        send(lines[:80])
        send(lines[80:])
        card = _card(api, "espn/424242", mine)
        assert (card["kind"], card["since"], card["picks"]) == ("league", 1, 144)
        assert [one["of"] for one in card["rounds"]] == list(range(1, 17))
        assert len(card["best"]) == 5
