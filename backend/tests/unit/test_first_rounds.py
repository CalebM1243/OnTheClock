"""Your first six rounds, drafted many times (issue #2379), with a small pack of players."""

from __future__ import annotations

import time
from datetime import timedelta
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from ontheclock.accounts import AccountStore
from ontheclock.practice import many
from ontheclock.practice.many import MAX_WAITING, ROUNDS, SOON, FirstRounds
from ontheclock.recommend import live
from tests.conftest import FakeSleeperAPI
from tests.unit.test_api import serve_projections
from tests.unit.test_api_practice import LEAGUE, PRACTICE, practice_api, season
from tests.unit.test_practice_leagues import keeper_league

__all__ = ["season"]

ROUTE = f"{PRACTICE}/first-rounds"


@pytest.fixture(autouse=True)
def projections(fake_sleeper: FakeSleeperAPI) -> None:
    serve_projections(fake_sleeper)


def serving(tmp_path: Path, **settings: object) -> TestClient:
    return practice_api(tmp_path, advice_projections="sleeper", **settings)


def jobs(api: TestClient, runs: int = 4) -> FirstRounds:
    held: FirstRounds = api.app.state.first_rounds  # type: ignore[attr-defined]
    held._runs = runs
    held._pause = held._quiet = 0.01
    return held


def finished(api: TestClient, body: dict[str, Any], **kwargs: Any) -> dict[str, Any]:
    end = time.monotonic() + 60
    while time.monotonic() < end:
        answer = api.post(ROUTE, json=body, **kwargs)
        assert answer.status_code == 200, answer.text
        got: dict[str, Any] = answer.json()
        if got["state"] != "working":
            return got
        assert got["runs"] == [] or got["done"] >= SOON
        time.sleep(0.05)
    raise AssertionError("never finished")


@pytest.mark.timeout(150)  # eight whole runs of real advice, slow under coverage
def test_every_run_holds_the_persons_picks_of_the_first_rounds(
    fake_sleeper: FakeSleeperAPI, tmp_path: Path
) -> None:
    with serving(tmp_path) as api:
        jobs(api)
        got = finished(api, {"teams": 8, "slot": 3})
        assert got["state"] == "done", got
        assert (got["done"], got["total"], got["rounds"]) == (4, 4, ROUNDS)
        assert got["playedAt"]
        assert len(got["runs"]) == 4
        for run in (r["picks"] for r in got["runs"]):
            assert [t["round"] for t in run] == list(range(1, ROUNDS + 1))
            assert run[0]["pickNo"] == 3
            assert len({t["playerId"] for t in run}) == ROUNDS
        # Asked again: the kept answer, not a new game.
        assert finished(api, {"teams": 8, "slot": 3}) == got
        # Played again after a restart, the same day: the same numbers.
    with serving(tmp_path / "restarted") as api:
        jobs(api)
        assert finished(api, {"teams": 8, "slot": 3})["runs"] == got["runs"]


@pytest.mark.timeout(150)  # seven whole runs of real advice
def test_the_runs_in_hand_are_sent_while_the_rest_are_played(
    fake_sleeper: FakeSleeperAPI, tmp_path: Path
) -> None:
    body = {"teams": 8, "slot": 3}
    with serving(tmp_path) as api:
        held = jobs(api, runs=SOON + 1)
        hold = [SOON - 1]
        held._busy = lambda: any(len(job.runs) >= hold[0] for job in held._jobs.values())

        def waiting(done: int) -> dict[str, Any]:
            end = time.monotonic() + 60
            while time.monotonic() < end:
                got: dict[str, Any] = api.post(ROUTE, json=body).json()
                if got["done"] == done:
                    return got
                time.sleep(0.05)
            raise AssertionError(f"never reached {done}")

        assert waiting(SOON - 1)["runs"] == []
        hold[0] = SOON
        early = waiting(SOON)
        assert (early["state"], len(early["runs"]), early["playedAt"]) == ("working", SOON, None)
        hold[0] = SOON + 1
        got = finished(api, body)
        assert got["runs"][:SOON] == early["runs"]


@pytest.mark.timeout(150)  # eight whole runs of real advice
def test_advice_reused_for_a_board_already_seen_changes_no_pick(
    fake_sleeper: FakeSleeperAPI, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # The first spot: every run asks about the same empty board for its first pick.
    body = {"teams": 8, "slot": 1}
    asked: list[int] = []
    advise = live.advise_draft

    def counted(engine: Any, *args: Any) -> Any:
        asked.append(len(engine.picks))
        return advise(engine, *args)

    monkeypatch.setattr(many, "advise_draft", counted)
    with serving(tmp_path) as api:
        jobs(api)
        reused = finished(api, body)["runs"]
    assert asked.count(0) == 1
    asked.clear()
    with serving(tmp_path / "afresh") as api:
        held = jobs(api)
        one = held._one
        monkeypatch.setattr(
            held, "_one", lambda job, draft, room, inputs, _: one(job, draft, room, inputs, {})
        )
        assert finished(api, body)["runs"] == reused
    assert asked.count(0) == len(reused)


def test_a_live_draft_holds_it_back(fake_sleeper: FakeSleeperAPI, tmp_path: Path) -> None:
    with serving(tmp_path) as api:
        held = jobs(api, runs=2)
        live = [True]
        held._busy = lambda: live[0]
        body = {"teams": 16, "slot": 16}
        assert api.post(ROUTE, json=body).json()["state"] == "working"
        time.sleep(0.3)
        assert api.post(ROUTE, json=body).json()["done"] == 0
        live[0] = False
        got = finished(api, body)
        assert got["state"] == "done", got
        # A spot at the turn: picks 16 and 17 are both the person's.
        assert [t["pickNo"] for t in got["runs"][0]["picks"][:2]] == [16, 17]


def test_stopping_ends_the_callers_job_and_lets_the_next_start(
    fake_sleeper: FakeSleeperAPI, tmp_path: Path
) -> None:
    first, second = {"teams": 8, "slot": 3}, {"teams": 8, "slot": 4}
    with serving(tmp_path) as api:
        held = jobs(api, runs=2)
        live = [True]
        held._busy = lambda: live[0]
        assert api.post(ROUTE, json=first).json()["state"] == "working"
        assert api.post(ROUTE, json=second).status_code == 429
        assert api.delete(ROUTE).status_code == 204
        # Stopped with nothing left over: other settings start, and so do the same again.
        assert api.post(ROUTE, json=first).json()["state"] == "working"
        live[0] = False
        got = finished(api, first)
        assert (got["state"], got["done"]) == ("done", 2), got
        # A finished job is kept: there is nothing to stop.
        assert api.delete(ROUTE).status_code == 204
        assert api.post(ROUTE, json=first).json() == got


def test_a_run_a_live_draft_interrupts_is_played_again_the_same(
    fake_sleeper: FakeSleeperAPI, tmp_path: Path
) -> None:
    body = {"teams": 8, "slot": 3}
    with serving(tmp_path) as api:
        jobs(api, runs=1)
        whole = finished(api, body)["runs"]
    with serving(tmp_path / "again") as api:
        held = jobs(api, runs=1)
        # Quiet when the run starts, then a live draft for one look, two picks in.
        looks = iter([False, False, False, True])
        held._busy = lambda: next(looks, False)
        assert finished(api, body)["runs"] == whole
        assert next(looks, None) is None


def test_what_cant_be_played_out_says_why(fake_sleeper: FakeSleeperAPI, tmp_path: Path) -> None:
    with serving(tmp_path) as api:
        jobs(api)
        for body, words in (
            ({"teams": 8}, "draft spot"),
            ({"teams": 8, "slot": 3, "draftType": "auction"}, "snake"),
            ({"teams": 8, "slot": 3, "mode": "byHand"}, "practice draft"),
        ):
            got = finished(api, body)
            assert got["state"] == "failed", got
            assert words in got["message"]
        assert api.post(ROUTE, json={"teams": 2}).status_code == 422


def test_a_league_says_what_its_drafts_leave_out(
    fake_sleeper: FakeSleeperAPI, tmp_path: Path
) -> None:
    fake_sleeper.load_scenario("league_snake_3rr")
    with serving(tmp_path) as api:
        jobs(api, runs=1)
        teams = api.get(f"{PRACTICE}/leagues/{LEAGUE}").json()["teams"]
        got = finished(api, {"sleeperLeague": LEAGUE, "team": teams[4]["teamId"]})
        assert got["state"] == "done", got
        assert got["runs"][0]
        assert any("keepers" in said for said in got["leftOut"]), got["leftOut"]
        assert LEAGUE not in str(got)


def keys(tmp_path: Path, count: int) -> tuple[Path, list[dict[str, str]]]:
    """An accounts file with ``count`` people in it, and what each sends to sign in."""
    accounts = tmp_path / "accounts.sqlite3"
    with AccountStore(accounts) as store:
        made = [store.create(f"person {n}")[1] for n in range(count)]
    return accounts, [{"Authorization": f"Bearer {key}"} for key in made]


def test_your_kept_player_is_in_the_round_he_costs(
    fake_sleeper: FakeSleeperAPI, tmp_path: Path
) -> None:
    keeper_league(fake_sleeper)  # "4984" costs team 4 pick 26; team 1 keeps "5002"
    with serving(tmp_path) as api:
        jobs(api, runs=3)
        got = finished(api, {"sleeperLeague": LEAGUE, "team": "4", "slot": 4})
        assert got["state"] == "done", got
        for run in got["runs"]:
            numbers = [p["pickNo"] for p in run["picks"]]
            assert numbers == sorted(numbers)
            # Pick 26 in the league's order, round 3: the chosen spot moves the pick, not the round.
            assert [p["round"] for p in run["picks"] if p["playerId"] == "4984"] == [3]
            assert "5002" not in [p["playerId"] for p in run["picks"]]


def test_one_person_waits_for_their_own_and_a_full_line_is_refused(
    fake_sleeper: FakeSleeperAPI, tmp_path: Path
) -> None:
    accounts, people = keys(tmp_path, MAX_WAITING + 1)
    with serving(tmp_path, accounts_db=accounts, api_token=None) as api:
        held = jobs(api, runs=1)
        held._busy = lambda: True

        def ask(who: int, slot: int) -> tuple[int, str]:
            answer = api.post(ROUTE, json={"teams": 8, "slot": slot}, headers=people[who])
            return answer.status_code, answer.text

        assert ask(0, 1)[0] == 200
        for slot in range(2, 9):
            status, said = ask(0, slot)
            assert status == 429
            assert "Your last draft" in said
        # The first is still theirs to ask after, and everyone else has a place.
        assert ask(0, 1)[0] == 200
        for who in range(1, MAX_WAITING):
            assert ask(who, 1)[0] == 200
        status, said = ask(MAX_WAITING, 1)
        assert status == 429
        assert "Others" in said


def test_the_next_settings_are_played_once_the_last_are_done(
    fake_sleeper: FakeSleeperAPI, tmp_path: Path
) -> None:
    with serving(tmp_path) as api:
        jobs(api, runs=1)
        for slot in (1, 2):
            assert finished(api, {"teams": 8, "slot": slot})["state"] == "done"


def test_a_new_day_is_a_new_game(fake_sleeper: FakeSleeperAPI, tmp_path: Path) -> None:
    with serving(tmp_path) as api:
        held = jobs(api, runs=1)
        body = {"teams": 8, "slot": 1}
        assert finished(api, body)["state"] == "done"
        now = held._now
        held._now = lambda: now() + timedelta(days=1)
        assert api.post(ROUTE, json=body).json()["state"] == "working"
        assert len(held._jobs) == 1


def test_another_account_has_its_own(fake_sleeper: FakeSleeperAPI, tmp_path: Path) -> None:
    accounts, people = keys(tmp_path, 2)
    with serving(tmp_path, accounts_db=accounts, api_token=None) as api:
        held = jobs(api, runs=1)
        held._busy = lambda: True
        body = {"teams": 8, "slot": 3}
        for headers in people:
            api.post(ROUTE, json=body, headers=headers)
        assert len(held._jobs) == 2
        assert api.post(ROUTE, json=body).status_code == 401


def test_a_server_without_advice_says_so(fake_sleeper: FakeSleeperAPI, tmp_path: Path) -> None:
    with practice_api(tmp_path, advice_projections="off") as api:
        jobs(api)
        got = finished(api, {"teams": 8, "slot": 3})
        assert got["state"] == "failed"
        assert "advice" in got["message"]
        # Told once, then played again.
        assert api.post(ROUTE, json={"teams": 8, "slot": 3}).json()["state"] == "working"
