"""Goals for next season (#3049): saved, kept apart by account, exported and deleted."""

from __future__ import annotations

from pathlib import Path

from tests.unit.test_league_imports import imports_api, new_account

PATH = "/api/v1/goals/espn:123"
GOAL = {"id": "lineups", "text": "Start your best lineup: 214 points stayed on your bench"}


def test_each_account_keeps_its_own_goals_and_takes_them_along(tmp_path: Path) -> None:
    with imports_api(tmp_path) as api:
        mine, theirs = new_account(api, "one"), new_account(api, "two")
        assert api.get(PATH, headers=mine).json() == {"season": None, "goals": []}
        body = {"season": 2026, "goals": [GOAL]}
        assert api.put(PATH, json=body, headers=mine).json() == body
        assert api.get(PATH, headers=mine).json() == body
        assert api.get(PATH, headers=theirs).json()["goals"] == []
        export = api.get("/api/v1/account/data", headers=mine)
        assert "214 points" in export.text
        assert api.put(PATH, json={"goals": []}, headers=mine).json()["goals"] == []
        assert api.get(PATH, headers=mine).json()["goals"] == []
        api.put(PATH, json=body, headers=mine)
        gone = api.request("DELETE", "/api/v1/account", json={"confirm": "one"}, headers=mine)
        assert gone.status_code < 300, gone.text


def test_a_goal_twice_is_refused(tmp_path: Path) -> None:
    with imports_api(tmp_path) as api:
        mine = new_account(api, "one")
        body = {"season": 2026, "goals": [GOAL, GOAL]}
        assert api.put(PATH, json=body, headers=mine).status_code == 422
