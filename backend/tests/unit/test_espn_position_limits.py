"""ESPN's position limits, told as information (issue #2381). Made-up leagues only."""

from __future__ import annotations

from typing import Any

from fastapi.testclient import TestClient

from ontheclock.adapters.espn.mapping import build_context, map_position_limits
from ontheclock.adapters.espn.schemas import EspnLeague
from ontheclock.config import Settings
from ontheclock.domain.enums import Position
from ontheclock.domain.models import DraftContext
from ontheclock.league_rules import Facts, rules
from ontheclock.main import create_app
from tests.espn_helpers import espn_league
from tests.unit.test_api_swap_espn import WAIVERS, _body

RULES = "/api/v1/espn/leagues/42/rules"


def _league(limits: dict[str, int]) -> dict[str, Any]:
    league = espn_league()
    league["settings"]["rosterSettings"]["positionLimits"] = limits
    return league


def _context(limits: dict[str, int]) -> DraftContext:
    league = EspnLeague.model_validate(_league(limits))
    return build_context(league, draft_id="espn-x", league_id="42", season="2027")[0]


def test_a_limit_is_told_by_position_and_the_advice_is_not_held_to_it() -> None:
    context = _context({"4": 3, "1": 3, "16": 2})
    assert context.position_limits == {Position.TE: 3, Position.QB: 3, Position.DEF: 2}
    assert context.roster.position_limits == {}
    assert context.model_dump(mode="json", by_alias=True)["positionLimits"] == {
        "TE": 3,
        "QB": 3,
        "DEF": 2,
    }


def test_nothing_is_sent_where_there_is_no_limit() -> None:
    # 0 and -1 are no limit, and neither is more than the 16 a roster holds.
    context = _context({"1": 0, "2": -1, "3": 17})
    assert context.position_limits == {}
    assert "positionLimits" not in context.model_dump(mode="json", by_alias=True)


def test_a_limit_of_a_whole_roster_and_positions_one_number_cannot_say() -> None:
    league = EspnLeague.model_validate(_league({"3": 16, "9": 2, "10": 2, "12": 1, "7": 1}))
    assert map_position_limits(league, 16) == {Position.WR: 16}


def test_the_rules_name_the_limits_in_one_row() -> None:
    facts = Facts(position_limits={"TE": 3, "QB": 1})
    [lineup] = [g for g in rules(facts) if g.title == "Lineup"]
    assert [(r.label, r.value) for r in lineup.rows] == [
        ("Most on one team", "1 quarterback, 3 tight ends")
    ]


def _rows(api: TestClient) -> dict[str, str]:
    body = api.get(RULES).json()
    return {r["label"]: r["value"] for g in body["groups"] for r in g["rows"]}


def test_the_route_takes_the_limits_from_the_league_pages_copy() -> None:
    app = create_app(Settings(environment="test", api_requests_per_minute=100_000))
    weekly = _body()
    page = {"season": weekly["season"], "teamId": 3, "league": _league({"4": 3})}
    with TestClient(app) as api:
        assert api.post(WAIVERS, json=weekly).status_code == 200
        assert "Most on one team" not in _rows(api)
        old = {**page, "season": weekly["season"] - 1}
        assert api.post("/api/v1/espn/leagues/42/practice", json=old).status_code == 200
        assert "Most on one team" not in _rows(api)
        assert api.post("/api/v1/espn/leagues/42/practice", json=page).status_code == 200
        assert _rows(api)["Most on one team"] == "3 tight ends"
