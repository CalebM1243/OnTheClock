"""The person's own team on the look-back pages (issue #1316)."""

from __future__ import annotations

import pytest

from ontheclock.adapters.sleeper.team_names import rosters_by_owner
from tests.conftest import FakeSleeperAPI
from tests.unit.test_api_transactions import ROUTE as CARD
from tests.unit.test_api_transactions import league as card_league
from tests.unit.test_rivalry import NOW, _api
from tests.unit.test_rivalry import league as rivalry_league

__all__ = ["card_league", "rivalry_league"]  # fixtures, used by name

RIVALRIES = f"/api/v1/sleeper/leagues/{NOW}/rivalries"


def test_owners_and_co_owners_have_the_team() -> None:
    rosters = [
        {"roster_id": 1, "owner_id": "a", "co_owners": ["b"]},
        {"roster_id": 2, "owner_id": None, "co_owners": "odd"},
        "odd",
    ]
    assert rosters_by_owner(rosters) == {"a": 1, "b": 1}
    assert rosters_by_owner(None) == {}


def _user(fake: FakeSleeperAPI, name: str, user_id: str) -> None:
    fake.responses[f"/user/{name}"] = {"user_id": user_id, "username": name}


@pytest.mark.parametrize(
    ("name", "user_id", "mine"),
    [("bee", "b", 2), ("aye", "a", 1), ("stranger", "zz", None)],
)
def test_each_person_gets_their_own_team_from_the_shared_report(
    rivalry_league: FakeSleeperAPI, name: str, user_id: str, mine: int | None
) -> None:
    _user(rivalry_league, name, user_id)
    _user(rivalry_league, "other", "a")
    with _api() as api:
        assert api.get(RIVALRIES, params={"user": "other"}).json()["myTeam"] == 1
        assert api.get(RIVALRIES, params={"user": name}).json()["myTeam"] == mine
        assert api.get(RIVALRIES).json()["myTeam"] is None


def test_a_username_nobody_has_is_no_team_and_no_error(rivalry_league: FakeSleeperAPI) -> None:
    with _api() as api:
        response = api.get(RIVALRIES, params={"user": "nobody_at_all"})
    assert response.status_code == 200
    assert response.json()["myTeam"] is None


def test_the_report_card_names_the_team_too(card_league: FakeSleeperAPI) -> None:
    _user(card_league, "two", "2")
    with _api() as api:
        assert api.get(CARD, params={"user": "two"}).json()["mine"] == 2
        assert "mine" not in api.get(CARD).json()


def test_the_week_recap_names_the_team_for_each_ask(card_league: FakeSleeperAPI) -> None:
    _user(card_league, "two", "2")
    story = CARD.replace("/transactions", "/story")
    with _api() as api:
        assert api.get(story, params={"user": "two"}).json()["mine"] == 2
        assert api.get(story).json().get("mine") is None
        assert api.get(story, params={"user": "nobody_at_all"}).json().get("mine") is None
        assert api.get(story, params={"user": "bad name!"}).status_code == 422
