"""Pasting picks into a draft entered by hand: the entry list, all or nothing, taking a
paste back, and who may."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient

from tests.conftest import FakeSleeperAPI
from tests.unit.test_api_practice import PRACTICE, practice_api


def by_hand(api: TestClient) -> dict[str, Any]:
    answer = api.post(PRACTICE, json={"teams": 8, "slot": 2, "mode": "byHand"})
    assert answer.status_code == 201, answer.text
    state: dict[str, Any] = answer.json()
    return state


def test_a_paste_goes_in_whole_and_comes_back_in_one_press(
    fake_sleeper: FakeSleeperAPI, tmp_path: Path
) -> None:
    with practice_api(tmp_path) as api:
        state = by_hand(api)
        base = f"{PRACTICE}/{state['draftId']}"
        entry = api.get(f"{base}/entry").json()
        assert [o["pickNo"] for o in entry["open"][:3]] == [1, 2, 3]
        assert entry["open"][1]["isYou"]
        assert not any(p["taken"] for p in entry["players"])
        ids = [p["playerId"] for p in entry["players"][:6]]

        wrong = api.post(f"{base}/picks", json={"playerIds": ids, "pickNo": 3})
        assert wrong.status_code == 409
        twice = api.post(f"{base}/picks", json={"playerIds": [*ids, ids[0]], "pickNo": 1})
        assert twice.status_code == 409
        assert api.get(base).json()["picksMade"] == 0

        done = api.post(f"{base}/picks", json={"playerIds": ids, "pickNo": 1})
        assert done.status_code == 200, done.text
        assert done.json()["entered"] == ids
        after = api.get(f"{base}/entry").json()
        assert {p["playerId"] for p in after["players"] if p["taken"]} == set(ids)
        assert after["open"][0]["pickNo"] == 7

        assert api.post(f"{base}/undo", json={"count": 7}).status_code == 409
        back = api.post(f"{base}/undo", json={"lastPickNo": 6, "count": 5})
        assert back.status_code == 200, back.text
        assert back.json()["entered"] == ids[:1]


def test_only_a_by_hand_draft_takes_a_paste_and_others_get_not_found(
    fake_sleeper: FakeSleeperAPI, tmp_path: Path
) -> None:
    with practice_api(tmp_path) as api:
        played = api.post(PRACTICE, json={"teams": 8, "slot": 2}).json()
        base = f"{PRACTICE}/{played['draftId']}"
        assert api.get(f"{base}/entry").status_code == 422
        refused = api.post(f"{base}/picks", json={"playerIds": ["unlisted"], "pickNo": 1})
        assert refused.status_code == 422
        nowhere = f"{PRACTICE}/practice-{'0' * 32}"
        assert api.get(f"{nowhere}/entry").status_code == 404
        assert (
            api.post(f"{nowhere}/picks", json={"playerIds": ["1"], "pickNo": 1}).status_code == 404
        )
