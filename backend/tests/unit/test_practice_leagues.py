"""Practice in a league with keepers, with traded picks, and with a small auction budget."""

from __future__ import annotations

import random
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest

from ontheclock.practice.espn import espn_practice_context
from ontheclock.practice.league import LeftOut
from tests.conftest import FakeSleeperAPI
from tests.unit.test_api_practice import LEAGUE, PRACTICE, practice_api
from tests.unit.test_practice_espn import kept


def test_practice_says_that_keepers_and_traded_picks_are_left_out(
    fake_sleeper: FakeSleeperAPI, tmp_path: Path
) -> None:
    fake_sleeper.load_scenario("league_snake_3rr")  # a keeper league with traded picks
    with practice_api(tmp_path) as api:
        team = api.get(f"{PRACTICE}/leagues/{LEAGUE}").json()["teams"][4]["teamId"]
        state: dict[str, Any] = api.post(
            PRACTICE, json={"sleeperLeague": LEAGUE, "team": team}
        ).json()
        notes = " ".join(state["notes"]).lower()
        assert "keepers" in notes
        assert "traded picks" in notes


AUCTION = "1180000000000000003"


@pytest.mark.parametrize("budget", [1, 10, 14])
def test_a_sleeper_auction_with_less_than_a_dollar_a_spot_is_refused_in_words(
    fake_sleeper: FakeSleeperAPI, tmp_path: Path, budget: int
) -> None:
    fake_sleeper.load_scenario("league_auction")
    for path, body in fake_sleeper.responses.items():
        for draft in body if isinstance(body, list) else [body]:
            if isinstance(draft, dict) and "budget" in (draft.get("settings") or {}):
                draft["settings"]["budget"] = budget
        assert path
    with practice_api(tmp_path) as api:
        team = api.get(f"{PRACTICE}/leagues/{AUCTION}").json()["teams"][0]["teamId"]
        answer = api.post(PRACTICE, json={"sleeperLeague": AUCTION, "team": team})
        assert answer.status_code == 422, answer.text
        assert "budget" in answer.json()["detail"]


def test_a_plain_league_gets_no_note_and_a_dollar_a_spot_still_plays(
    fake_sleeper: FakeSleeperAPI, tmp_path: Path
) -> None:
    fake_sleeper.load_scenario("league_auction")
    for body in fake_sleeper.responses.values():
        for draft in body if isinstance(body, list) else [body]:
            if isinstance(draft, dict) and "budget" in (draft.get("settings") or {}):
                draft["settings"]["budget"] = draft["settings"]["rounds"]
    with practice_api(tmp_path) as api:
        team = api.get(f"{PRACTICE}/leagues/{AUCTION}").json()["teams"][0]["teamId"]
        answer = api.post(PRACTICE, json={"sleeperLeague": AUCTION, "team": team})
        assert answer.status_code == 201, answer.text
        notes = " ".join(answer.json()["notes"]).lower()
        assert "keepers" not in notes
        assert "traded picks" not in notes


@pytest.mark.parametrize(("keeper_count", "kept_noted"), [(0, False), (2, True)])
def test_an_espn_keeper_league_is_noted(keeper_count: int, kept_noted: bool) -> None:
    league = kept()
    settings = league.league.settings
    draft = settings.draft_settings.model_copy(update={"keeper_count": keeper_count})
    league = replace(
        league,
        league=league.league.model_copy(
            update={"settings": settings.model_copy(update={"draft_settings": draft})}
        ),
    )
    left_out = LeftOut()
    espn_practice_context(
        league,
        draft_id="practice-x",
        season="2027",
        rng=random.Random(1),  # noqa: S311
        left_out=left_out,
    )
    assert (left_out.keepers, left_out.traded_picks) == (kept_noted, False)
