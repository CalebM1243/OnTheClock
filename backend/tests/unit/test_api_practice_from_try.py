"""``POST /practice/from-try`` (issue #1187): go on, signed in, with the draft tried
without an account. The picks come from the server's pack."""

from __future__ import annotations

import asyncio
from collections.abc import Sequence
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from ontheclock.practice.drafts import PracticeDraft
from ontheclock.trydraft.answers import answers_of
from ontheclock.trydraft.build import LEAGUE
from ontheclock.trydraft.keeper import PackKeeper
from ontheclock.trydraft.pack import ENDING_PATHS, Kept, PackStore
from tests.unit.test_api_practice import PRACTICE
from tests.unit.test_api_practice_from_draft import practice_api
from tests.unit.test_try_draft_routes import pack

FROM = f"{PRACTICE}/from-try"
ID = "a" * 16
SEED = 7


def taken(api: TestClient, picks: int = 53) -> tuple[str, ...]:
    """The first ``picks`` players of the practice list, as a pack would keep them."""
    started = api.post(PRACTICE, json=LEAGUE.model_dump(mode="json", by_alias=True))
    assert started.status_code == 201, started.text
    state = started.json()
    listed = api.get(f"{PRACTICE}/{state['draftId']}/players", params={"limit": 200}).json()
    free = [p["playerId"] for p in listed["players"]]
    assert api.delete(f"{PRACTICE}/{state['draftId']}").status_code == 204
    assert len(free) >= picks
    return tuple(free[:picks])


def with_pack(api: TestClient, tmp_path: Path, picks: tuple[str, ...]) -> None:
    async def unused(*_: object) -> Any:
        raise AssertionError("a pack must not be made by a request")

    keeper = PackKeeper(
        PackStore(tmp_path / "packs"),
        unused,
        busy=lambda: False,
        season=lambda: "2027",
        models=lambda: "m",
    )
    kept = Kept(seed=SEED, settings=LEAGUE, picks=dict.fromkeys(ENDING_PATHS, picks))
    keeper._hand_out([answers_of(pack().model_copy(update={"kept": kept}))])
    api.app.state.try_draft = keeper  # type: ignore[attr-defined]


@pytest.fixture
def api(tmp_path: Path) -> Any:
    with practice_api(tmp_path, features="try_draft=all") as client:
        yield client


def test_the_packs_picks_are_on_the_board_and_it_is_their_turn(
    api: TestClient, tmp_path: Path
) -> None:
    picks = taken(api)
    with_pack(api, tmp_path, picks)
    answer = api.post(FROM, json={"pack": ID, "path": "0000"})
    assert answer.status_code == 201, answer.text
    state = answer.json()
    assert (state["picksMade"], state["yourTurn"], state["byHand"]) == (53, True, False)
    assert state["draftId"].startswith("practice-")
    # Any player left can be taken, and the draft goes on as any other.
    listed = api.get(f"{PRACTICE}/{state['draftId']}/players", params={"limit": 5}).json()
    assert listed["players"][0]["playerId"] not in picks
    made = api.post(
        f"{PRACTICE}/{state['draftId']}/pick",
        json={"playerId": listed["players"][0]["playerId"]},
    )
    assert made.status_code == 200, made.text
    assert made.json()["picksMade"] > 53


@pytest.mark.parametrize(
    "body",
    [{}, {"pack": ID}, {"pack": ID, "path": "000"}, {"pack": ID, "path": "0004"},
     {"pack": "x", "path": "0000"}, {"pack": ID, "path": "0000", "picks": []}],
)  # fmt: skip
def test_a_made_up_body_is_refused(api: TestClient, tmp_path: Path, body: object) -> None:
    with_pack(api, tmp_path, ("1",))
    assert api.post(FROM, json=body).status_code == 422


def test_an_expired_draft_ends_no_other_draft(api: TestClient, tmp_path: Path) -> None:
    mine = [
        api.post(PRACTICE, json=LEAGUE.model_dump(mode="json", by_alias=True)).json()["draftId"]
        for _ in range(2)
    ]
    with_pack(api, tmp_path, ("9999999",))  # no longer on the list
    for body in ({"pack": "b" * 16, "path": "0000"}, {"pack": ID, "path": "0000"}):
        answer = api.post(FROM, json=body)
        assert answer.status_code == 410, answer.text
        assert "expired" in answer.json()["detail"]
    assert [api.get(f"{PRACTICE}/{d}").status_code for d in mine] == [200, 200]


def test_it_takes_one_of_the_two_practice_places(api: TestClient, tmp_path: Path) -> None:
    with_pack(api, tmp_path, taken(api))
    started = [api.post(FROM, json={"pack": ID, "path": "0000"}).json() for _ in range(3)]
    found = [api.get(f"{PRACTICE}/{s['draftId']}").status_code for s in started]
    assert found == [404, 200, 200]


@pytest.mark.parametrize("features", ["try_draft=off", ""])
def test_switched_off_there_is_nothing(tmp_path: Path, features: str) -> None:
    with practice_api(tmp_path, features=features) as client:
        with_pack(client, tmp_path, ("1",))
        assert client.post(FROM, json={"pack": ID, "path": "0000"}).status_code == 404


def test_one_tried_draft_is_replayed_at_a_time(
    api: TestClient, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    with_pack(api, tmp_path, taken(api))
    real, running, most = PracticeDraft.replay, 0, 0

    async def slow(self: PracticeDraft, player_ids: Sequence[str]) -> None:
        nonlocal running, most
        running += 1
        most = max(most, running)
        await asyncio.sleep(0.2)
        await real(self, player_ids)
        running -= 1

    monkeypatch.setattr(PracticeDraft, "replay", slow)
    path = ENDING_PATHS[0]
    with ThreadPoolExecutor(2) as pool:
        both = [pool.submit(api.post, FROM, json={"pack": ID, "path": path}) for _ in range(2)]
    assert [one.result().status_code for one in both] == [201, 201]
    assert most == 1
