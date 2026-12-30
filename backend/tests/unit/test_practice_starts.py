"""Ways to start a draft, compared from the person's own spot (issue #3230)."""

from __future__ import annotations

import time
from collections import Counter
from pathlib import Path
from typing import Any, cast

import pytest
from fastapi.testclient import TestClient

from ontheclock.practice.many import FirstRounds
from ontheclock.practice.starts import (
    OPENINGS,
    TRIES,
    Beginning,
    Opening,
    Question,
    Turn,
    compared,
)
from tests.conftest import FakeSleeperAPI
from tests.unit.test_api import serve_projections
from tests.unit.test_api_practice import LEAGUE, PRACTICE, practice_api, season
from tests.unit.test_practice_leagues import keeper_league

__all__ = ["season"]

ROUTE = f"{PRACTICE}/starts"
STOP = f"{PRACTICE}/first-rounds"


@pytest.fixture(autouse=True)
def projections(fake_sleeper: FakeSleeperAPI) -> None:
    serve_projections(fake_sleeper)


def serving(tmp_path: Path, **settings: object) -> TestClient:
    return practice_api(tmp_path, advice_projections="sleeper", **settings)


def jobs(api: TestClient, beginnings: int = 3) -> FirstRounds:
    held: FirstRounds = api.app.state.first_rounds  # type: ignore[attr-defined]
    held._beginnings = beginnings
    held._pause = held._quiet = 0.01
    return held


def finished(api: TestClient, body: dict[str, Any]) -> dict[str, Any]:
    end = time.monotonic() + 90
    while time.monotonic() < end:
        answer = api.post(ROUTE, json=body)
        assert answer.status_code == 200, answer.text
        got: dict[str, Any] = answer.json()
        if got["state"] != "working":
            return got
        assert got["starts"] == []
        time.sleep(0.05)
    raise AssertionError("never finished")


def by_opening(got: dict[str, Any]) -> dict[str, dict[str, Any]]:
    assert got["state"] == "done", got
    return {start["opening"]: start for start in got["starts"]}


@pytest.mark.timeout(150)  # the planner is compiled first where no cache is kept
@pytest.mark.parametrize("slot", [1, 8])
def test_every_way_to_start_is_told_by_round_and_told_the_same_again(
    fake_sleeper: FakeSleeperAPI, tmp_path: Path, slot: int
) -> None:
    body = {"settings": {"teams": 8, "slot": slot}}
    with serving(tmp_path) as api:
        jobs(api)
        got = finished(api, body)
        starts = by_opening(got)
        assert set(starts) == set(OPENINGS)
        assert (got["done"], got["total"], got["tries"]) == (3, 3, TRIES)
        assert got["playedAt"]
        behind = [start["behind"] for start in got["starts"]]
        assert behind[0] == 0
        assert behind == sorted(behind)
        for opening, start in starts.items():
            assert start["there"] == 3
            assert [turn["round"] for turn in start["turns"]] == [1, 2, 3, 4, 5, 6]
            first = start["turns"][0]
            assert (first["pickNo"], first["position"]) == (slot, opening)
            assert first["times"] == first["of"] == 3 * TRIES
            for turn in start["turns"]:
                assert 1 <= len(turn["players"]) <= 3
                assert {p["position"] for p in turn["players"]} == {turn["position"]}
                assert sum(p["times"] for p in turn["players"]) <= turn["times"] <= turn["of"]
    with serving(tmp_path / "restarted") as api:
        jobs(api)
        assert finished(api, body)["starts"] == got["starts"]


def test_with_the_first_pick_chosen_the_second_is_compared(
    fake_sleeper: FakeSleeperAPI, tmp_path: Path
) -> None:
    with serving(tmp_path) as api:
        jobs(api)
        settings = {"teams": 8, "slot": 3}
        first = by_opening(finished(api, {"settings": settings}))["WR"]["turns"][0]
        starts = by_opening(finished(api, {"settings": settings, "after": "WR"}))
        for opening, start in starts.items():
            # The same drafts, so the same receivers were there.
            assert start["turns"][0] == first
            second = start["turns"][1]
            assert (second["pickNo"], second["position"]) == (14, opening)
            assert second["players"][0]["playerId"] != first["players"][0]["playerId"]


def test_a_player_the_person_names(fake_sleeper: FakeSleeperAPI, tmp_path: Path) -> None:
    with serving(tmp_path) as api:
        jobs(api)
        # From the first spot everybody is there.
        settings = {"teams": 8, "slot": 1}
        best = by_opening(finished(api, {"settings": settings}))["WR"]["turns"][0]["players"][0]
        body = {"settings": settings, "player": best["playerId"]}
        starts = by_opening(finished(api, body))
        assert list(starts["player"]["turns"][0]["players"]) == [best]
        # He is the receiver the other row takes, so the two are the same team.
        assert starts["player"]["behind"] == starts["WR"]["behind"]
        # And first, with the second pick compared.
        starts = by_opening(finished(api, {**body, "after": "player"}))
        assert set(starts) == set(OPENINGS)
        assert starts["RB"]["turns"][0]["players"] == [best]


def test_a_player_who_is_always_gone_says_so(fake_sleeper: FakeSleeperAPI, tmp_path: Path) -> None:
    with serving(tmp_path) as api:
        jobs(api)
        body = {"settings": {"teams": 8, "slot": 3}, "player": "nobody"}
        starts = by_opening(finished(api, body))
        gone = {"opening": "player", "there": 0, "behind": None, "turns": []}
        assert starts["player"] == gone
        assert starts["RB"]["there"] == 3
        starts = by_opening(finished(api, {**body, "after": "player"}))
        assert [s["there"] for s in starts.values()] == [0, 0, 0, 0]


def test_a_live_draft_holds_it_back_and_changes_nothing(
    fake_sleeper: FakeSleeperAPI, tmp_path: Path
) -> None:
    body = {"settings": {"teams": 8, "slot": 3}}
    with serving(tmp_path) as api:
        jobs(api, 1)
        whole = finished(api, body)["starts"]
    with serving(tmp_path / "again") as api:
        held = jobs(api, 1)
        live = [True]
        held._busy = lambda: live[0]
        assert api.post(ROUTE, json=body).json()["state"] == "working"
        time.sleep(0.2)
        assert api.post(ROUTE, json=body).json()["done"] == 0
        # Quiet when it starts, then a live draft in the middle: played again, the same.
        looks = iter([False, False, False, False, True])
        held._busy = lambda: next(looks, False)
        assert finished(api, body)["starts"] == whole
        assert next(looks, None) is None


def test_it_shares_the_line_of_the_first_rounds_and_can_be_stopped(
    fake_sleeper: FakeSleeperAPI, tmp_path: Path
) -> None:
    settings = {"teams": 8, "slot": 3}
    with serving(tmp_path) as api:
        held = jobs(api, 1)
        held._busy = lambda: True
        assert api.post(STOP, json=settings).status_code == 200
        assert api.post(ROUTE, json={"settings": settings}).status_code == 429
        assert api.delete(STOP).status_code == 204
        assert api.post(ROUTE, json={"settings": settings}).json()["state"] == "working"
        assert api.delete(STOP).status_code == 204
        assert not held._jobs


def test_what_cant_be_compared_says_why(fake_sleeper: FakeSleeperAPI, tmp_path: Path) -> None:
    fake_sleeper.load_scenario("league_snake_3rr")
    with serving(tmp_path) as api:
        jobs(api, 1)
        for body, words in (
            ({"teams": 8}, "draft spot"),
            ({"teams": 8, "slot": 3, "draftType": "auction"}, "snake"),
        ):
            got = finished(api, {"settings": body})
            assert (got["state"], got["starts"]) == ("failed", [])
            assert words in got["message"]
        fine = {"teams": 8, "slot": 3}
        for wrong in (
            {"settings": fine, "after": "player"},
            {"settings": fine, "after": "K"},
            {"settings": {"teams": 2}},
            fine,
        ):
            assert api.post(ROUTE, json=wrong).status_code == 422


def test_a_draft_too_short_for_a_second_pick_ends_the_job(
    fake_sleeper: FakeSleeperAPI, tmp_path: Path
) -> None:
    with serving(tmp_path) as api:
        jobs(api, 1)
        one_pick = {"teams": 8, "slot": 3, "slots": {"QB": 1}}
        starts = by_opening(finished(api, {"settings": one_pick}))
        assert [len(start["turns"]) for start in starts.values()] == [1, 1, 1, 1]
        got = finished(api, {"settings": one_pick, "after": "QB"})
        assert (got["state"], got["starts"]) == ("failed", [])
        assert "no second pick" in got["message"]
        # And the line is free again.
        assert finished(api, {"settings": {"teams": 8, "slot": 3}})["state"] == "done"


def test_a_league_with_kept_players_is_not_compared(
    fake_sleeper: FakeSleeperAPI, tmp_path: Path
) -> None:
    keeper_league(fake_sleeper)
    with serving(tmp_path) as api:
        jobs(api, 1)
        got = finished(api, {"settings": {"sleeperLeague": LEAGUE, "team": "4", "slot": 4}})
        assert got["state"] == "failed"
        assert "keeper" in got["message"]


def one(**season: float) -> Beginning:
    points = cast(dict[Opening, float], season)
    turns = {o: (Turn(5, 1, Counter({f"sleeper:{o}": 2})),) for o in points}
    return Beginning(points, turns, {})


def test_points_behind_are_counted_only_over_drafts_both_were_in() -> None:
    drafts = [
        one(RB=2000, WR=1990, TE=1900, QB=1900),
        one(RB=1800, WR=1780, TE=1700, QB=1700, player=1810),
    ]
    starts = {s.opening: s for s in compared(drafts, Question(player_id="1"))}
    # He was there in the poorer draft only: 10 better than a back in it, not 90 worse.
    assert starts["player"].behind == 0
    assert starts["player"].there == 1
    assert starts["RB"].behind == 10
    assert starts["WR"].behind == 25
    assert starts["RB"].turns == (Turn(5, 1, Counter({"sleeper:RB": 4})),)


def test_the_yardstick_is_whoever_was_always_there() -> None:
    # A league whose teams may have no more backs: only three ways are left.
    starts = compared([one(WR=1990, TE=1900, QB=1995)], Question())
    assert [(s.opening, s.behind) for s in starts] == [
        ("QB", 0), ("WR", 5), ("TE", 95), ("RB", None),
    ]  # fmt: skip
    assert all(s.behind is None for s in compared([Beginning({}, {}, {})], Question()))
