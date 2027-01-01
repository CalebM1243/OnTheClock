"""``POST /practice/from-draft``: go on by hand from a draft the server is following,
for a Sleeper draft and an ESPN feed, and who may do it."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from ontheclock.accounts import AccountStore
from ontheclock.config import Settings
from ontheclock.main import create_app
from tests.conftest import FakeSleeperAPI, load_sleeper
from tests.espn_helpers import sleeper_players_payload
from tests.prediction_helpers import add_adp_season, write_sleeper_models
from tests.unit.test_api_espn import FEEDS, owner_line, start_body
from tests.unit.test_api_practice import PRACTICE, until

FROM = f"{PRACTICE}/from-draft"
SNAKE = "1180000000000000990"  # a 10-team snake with 150 picks
SLEEPER = "/api/v1/sleeper/drafts"


def practice_api(tmp_path: Path, **settings: object) -> TestClient:
    """The practice app with models for every scoring the followed fixtures use."""
    models = write_sleeper_models(tmp_path / "models")
    for key in ("2027/ppr", "2027/half", "2027/std"):
        add_adp_season(models, key)
    values = {
        "environment": "test",
        "api_requests_per_minute": 100_000,
        "models_dir": models,
        "prediction_runs": 100,
        **settings,
    }
    return TestClient(create_app(Settings(**values)))  # type: ignore[arg-type]


def midway(fake_sleeper: FakeSleeperAPI, picks: int = 77, odd: int | None = 4) -> None:
    """The 10-team snake as it stood after ``picks`` picks, with players the practice
    list has (one, ``odd``, with a player it doesn't have)."""
    fake_sleeper.load_scenario("mock_real_10x15")
    board = load_sleeper("mock_real_10x15", "picks")[:picks]
    for n, pick in enumerate(board):
        pick["player_id"] = "999999" if n == odd else str(5000 + n)
    fake_sleeper.responses[f"/draft/{SNAKE}/picks"] = board


def follow(api: TestClient, draft_id: str = SNAKE) -> None:
    assert api.get(f"{SLEEPER}/{draft_id}/live").status_code == 200


def test_a_followed_sleeper_draft_carries_over_with_every_pick(
    fake_sleeper: FakeSleeperAPI, tmp_path: Path
) -> None:
    midway(fake_sleeper)
    with practice_api(tmp_path) as api:
        follow(api)
        answer = api.post(FROM, json={"draftId": SNAKE, "slot": 3})
        assert answer.status_code == 201, answer.text
        state = answer.json()
        assert state["byHand"]
        assert state["draftId"].startswith("practice-")
        assert state["picksMade"] == 77
        assert state["slot"] == 3
        assert state["teams"] == 10
        assert len(state["entered"]) == 77
        assert state["entered"][4] == "unlisted"  # the count stays right
        assert state["entered"][0] == "5000"
        assert state["clock"]["pickNo"] == 78
        assert state["canUndo"]
        # The next pick is entered, not the earlier ones.
        left = api.get(f"{PRACTICE}/{state['draftId']}/players", params={"limit": 5}).json()
        picked = api.post(
            f"{PRACTICE}/{state['draftId']}/pick",
            json={"playerId": left["players"][0]["playerId"], "pickNo": 78},
        )
        assert picked.status_code == 200, picked.text
        assert picked.json()["picksMade"] == 78
        # The followed draft is still there, still at 77.
        live = api.get(f"{SLEEPER}/{SNAKE}/live").json()
        assert len(live["snapshot"]["picks"]) == 77


def test_a_draft_that_is_not_being_followed_is_not_found(
    fake_sleeper: FakeSleeperAPI, tmp_path: Path
) -> None:
    midway(fake_sleeper)
    with practice_api(tmp_path) as api:
        never = api.post(FROM, json={"draftId": SNAKE, "slot": 3})
        assert never.status_code == 404
        assert "not open" in never.json()["detail"]


def test_a_followed_auction_goes_on_by_hand(fake_sleeper: FakeSleeperAPI, tmp_path: Path) -> None:
    fake_sleeper.load_scenario("league_auction")
    with practice_api(tmp_path) as api:
        follow(api, "1180000000000000303")
        made = api.post(FROM, json={"draftId": "1180000000000000303", "slot": 1})
        assert made.status_code == 201, made.text
        state = made.json()
        assert state["byHand"] is True
        assert state["auction"] is not None
        assert state["picksMade"] == len(state["sales"])


def test_a_finished_draft_has_nothing_to_enter(
    fake_sleeper: FakeSleeperAPI, tmp_path: Path
) -> None:
    fake_sleeper.load_scenario("mock_real_10x15")  # all 150 picks are in
    with practice_api(tmp_path) as api:
        follow(api)
        refused = api.post(FROM, json={"draftId": SNAKE, "slot": 3})
        assert refused.status_code == 422
        assert "Every pick is already in" in refused.json()["detail"]


def test_keepers_a_missing_team_and_bad_bodies_are_refused(
    fake_sleeper: FakeSleeperAPI, tmp_path: Path
) -> None:
    fake_sleeper.load_scenario("league_snake_3rr")  # a keeper league
    midway(fake_sleeper)
    with practice_api(tmp_path) as api:
        follow(api)
        nobody = api.post(FROM, json={"draftId": SNAKE, "slot": 11})
        assert nobody.status_code == 422
        assert "no team in slot 11" in nobody.json()["detail"]
        for body in ({"draftId": "../x", "slot": 1}, {"draftId": SNAKE}, {"slot": 1}):
            assert api.post(FROM, json=body).status_code == 422
        fake_sleeper.load_scenario("league_snake_3rr")
        keepers = "1180000000000000101"
        follow(api, keepers)
        carried = api.post(FROM, json={"draftId": keepers, "slot": 1})
        assert carried.status_code == 201, carried.text
        assert any("kept player" in n for n in carried.json()["notes"])


def espn_board(api: TestClient, headers: dict[str, str], picks: int = 2) -> dict[str, Any]:
    started = api.post(FEEDS, json=start_body(), headers=headers).json()
    feed_id, key, context = started["feedId"], started["writeKey"], started["context"]
    lines = ["STATE 1"]
    players = [4429795, -16008]
    lines += [owner_line(context, n + 1, players[n]) for n in range(picks)]
    pushed = api.post(
        f"{FEEDS}/{feed_id}/frames", json={"writeKey": key, "lines": lines}, headers=headers
    )
    assert pushed.status_code == 200, pushed.text
    until(
        lambda: api.get(f"{FEEDS}/{feed_id}/live", headers=headers).json(),
        lambda body: len(body["snapshot"]["picks"]) == picks,
    )
    return {"feedId": feed_id, "context": context}


def test_an_espn_feed_carries_over_for_the_account_that_feeds_it_only(
    fake_sleeper: FakeSleeperAPI, tmp_path: Path
) -> None:
    fake_sleeper.responses["/players/nfl"] = sleeper_players_payload()
    path = tmp_path / "accounts.sqlite3"
    with AccountStore(path) as store:
        owner_key, other_key = (store.create(name)[1] for name in ("owner", "other"))
    owner = {"Authorization": f"Bearer {owner_key}"}
    other = {"Authorization": f"Bearer {other_key}"}
    with practice_api(tmp_path, accounts_db=path, api_token="t" * 40) as api:
        board = espn_board(api, owner)
        body = {"draftId": board["feedId"], "slot": 1}
        refused = api.post(FROM, json=body, headers=other)
        never = api.post(FROM, json={**body, "draftId": f"espn-{'0' * 32}"}, headers=other)
        assert refused.status_code == never.status_code == 404  # an id says nothing
        assert refused.json() == never.json()
        assert api.get(PRACTICE, headers=other).status_code in (404, 405)
        carried = api.post(FROM, json=body, headers=owner)
        assert carried.status_code == 201, carried.text
        state = carried.json()
        assert state["byHand"]
        assert state["picksMade"] == 2
        assert state["teams"] == board["context"]["settings"]["teams"]
        assert state["clock"]["pickNo"] == 3
        # Only that account may use the copy, too.
        assert api.get(f"{PRACTICE}/{state['draftId']}", headers=other).status_code == 404
        assert api.get(f"{PRACTICE}/{state['draftId']}", headers=owner).status_code == 200


@pytest.mark.parametrize("draft_id", ["abc", "espn-xyz", "1" * 30])
def test_the_draft_id_is_checked(
    draft_id: str, fake_sleeper: FakeSleeperAPI, tmp_path: Path
) -> None:
    with practice_api(tmp_path) as api:
        assert api.post(FROM, json={"draftId": draft_id, "slot": 1}).status_code == 422


def test_an_ended_feed_is_still_its_accounts_and_nobody_elses_to_carry_over(
    fake_sleeper: FakeSleeperAPI, tmp_path: Path
) -> None:
    fake_sleeper.responses["/players/nfl"] = sleeper_players_payload()
    path = tmp_path / "accounts.sqlite3"
    with AccountStore(path) as store:
        owner_key, other_key = (store.create(name)[1] for name in ("owner", "other"))
    owner = {"Authorization": f"Bearer {owner_key}"}
    other = {"Authorization": f"Bearer {other_key}"}
    with practice_api(tmp_path, accounts_db=path) as api:
        feed = espn_board(api, owner)["feedId"]
        api.app.state.espn_feeds.end(feed)  # type: ignore[attr-defined]
        body = {"draftId": feed, "slot": 1}
        never = api.post(FROM, json={**body, "draftId": f"espn-{'0' * 32}"}, headers=other)
        refused = api.post(FROM, json=body, headers=other)
        assert refused.status_code == never.status_code == 404
        assert refused.json() == never.json()
        assert api.post(FROM, json=body, headers=owner).status_code == 201


def test_a_second_account_never_gets_the_picks_a_feeder_sent(
    fake_sleeper: FakeSleeperAPI, tmp_path: Path
) -> None:
    """Fed picks are the feeder's word only: a second account asking to carry over the
    same Sleeper draft is told it isn't ready (the server reads Sleeper again first)."""
    midway(fake_sleeper, picks=10)
    sent = load_sleeper("mock_real_10x15", "picks")[:30]
    for n, pick in enumerate(sent):
        pick["player_id"] = str(5000 + n)
    path = tmp_path / "accounts.sqlite3"
    with AccountStore(path) as store:
        feeder_key, other_key = (store.create(name)[1] for name in ("feeder", "other"))
    feeder = {"Authorization": f"Bearer {feeder_key}"}
    other = {"Authorization": f"Bearer {other_key}"}
    with practice_api(tmp_path, accounts_db=path, api_token="t" * 40) as api:
        taken = api.post(f"{SLEEPER}/{SNAKE}/feed", json={"picks": sent}, headers=feeder)
        assert taken.status_code == 200, taken.text
        body = {"draftId": SNAKE, "slot": 3}
        refused = api.post(FROM, json=body, headers=other)
        assert refused.status_code == 409, refused.text
        assert "not been read" in refused.json()["detail"]
