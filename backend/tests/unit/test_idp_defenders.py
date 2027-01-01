"""Leagues that start individual defenders (IDP): the server counts those starting spots
so the pages can say, before the draft, that we don't rate them (issue #1126)."""

from __future__ import annotations

from typing import Any

import pytest
from fastapi.testclient import TestClient

from ontheclock.adapters.sleeper.client import SleeperClient
from ontheclock.adapters.sleeper.schemas import SleeperLeague
from ontheclock.config import Settings
from ontheclock.main import create_app
from ontheclock.prediction.dataset import defender_spots
from ontheclock.recommend.keeper_league import format_of
from tests.conftest import FakeSleeperAPI, load_sleeper
from tests.unit.test_keeper_league import ME, SCENARIO
from tests.unit.test_practice_drafts import LEAGUE, drafts

IDP_LINEUP = ["QB", "RB", "RB", "WR", "WR", "TE", "FLEX", "DL", "DL", "LB", "DB", "IDP_FLEX"]
PLAIN_LINEUP = ["QB", "RB", "RB", "WR", "WR", "TE", "FLEX", "K", "DEF", "BN", "BN"]


def test_only_individual_defender_spots_count() -> None:
    assert defender_spots([*IDP_LINEUP, "BN"]) == 5
    assert defender_spots(PLAIN_LINEUP) == 0  # a team D/ST is not a defender spot
    assert defender_spots([]) == 0


def _league(positions: list[str]) -> SleeperLeague:
    raw = load_sleeper(SCENARIO, "league")
    return SleeperLeague.model_validate(raw | {"roster_positions": positions})


def test_the_keeper_format_counts_defender_spots() -> None:
    assert format_of(_league(IDP_LINEUP), None, ME).defenders == 5
    assert format_of(_league(PLAIN_LINEUP), None, ME).defenders == 0


def _format(fake: FakeSleeperAPI, positions: object) -> dict[str, Any]:
    league = load_sleeper("league_snake_3rr", "league")
    league["roster_positions"] = positions
    fake.responses[f"/league/{LEAGUE}"] = league
    app = create_app(Settings(environment="test"))
    with TestClient(app) as api:
        response = api.get(f"/api/v1/sleeper/leagues/{LEAGUE}/format")
    assert response.status_code == 200
    body: dict[str, Any] = response.json()
    return body


@pytest.mark.parametrize(
    ("positions", "spots"),
    [(IDP_LINEUP, 5), (PLAIN_LINEUP, 0), (None, 0), ("DL", 0), ([1, None, "LB"], 1)],
)
def test_the_league_format_says_how_many_defenders_start(
    fake_sleeper: FakeSleeperAPI, positions: object, spots: int
) -> None:
    assert _format(fake_sleeper, positions)["defenders"] == spots


async def test_a_practice_league_read_counts_defender_spots(
    fake_sleeper: FakeSleeperAPI, sleeper_client: SleeperClient
) -> None:
    fake_sleeper.load_scenario("league_snake_3rr")
    held = drafts(sleeper=sleeper_client)
    league = await held.peek_league_lineup(LEAGUE)
    teams, defenders = league.teams, league.defenders
    assert (len(teams), defenders) == (12, 0)
    league = load_sleeper("league_snake_3rr", "league")
    league["roster_positions"] = [*IDP_LINEUP, "BN"]
    fake_sleeper.responses[f"/league/{LEAGUE}"] = league
    league = await held.peek_league_lineup(LEAGUE)
    teams, defenders = league.teams, league.defenders
    assert (len(teams), defenders) == (12, 5)
