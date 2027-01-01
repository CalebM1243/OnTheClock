"""A Yahoo league for the draft prep pages (issue #1396). Made-up leagues."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from ontheclock.adapters.sleeper.schemas import SleeperDraft, SleeperLeague
from ontheclock.adapters.yahoo import season
from ontheclock.adapters.yahoo.season_client import YahooLeagueClient
from ontheclock.recommend.keeper_league import format_of
from tests.yahoo_season.app import YAHOO, bearer, connect, made_up_world, make_account, settings
from tests.yahoo_season.fake_yahoo import FakeYahoo

# A 10-team half PPR league with a superflex, before its draft.
ROSTER = (("QB", 1), ("RB", 2), ("WR", 2), ("TE", 1), ("W/R/T", 1), ("Q/W/R/T", 1), ("K", 1))
LEAGUE: dict[str, Any] = {
    "league_key": "461.l.6288",
    "name": "Made Up League",
    "season": "2027",
    "num_teams": 10,
    "draft_status": "predraft",
    "settings": {
        "is_auction_draft": "0",
        "draft_time": "1820000000",
        "roster_positions": [
            {"position": position, "count": count}
            for position, count in (*ROSTER, ("DEF", 1), ("BN", 6), ("IR", 1))
        ],
        "stat_categories": {
            "stats": [
                {
                    "stat_id": 11,
                    "name": "Receptions",
                    "display_name": "Rec",
                    "stat_position_types": [{"position_type": "O"}],
                },
                {
                    "stat_id": 5,
                    "name": "Passing Touchdowns",
                    "display_name": "Pass TD",
                    "stat_position_types": [{"position_type": "O"}],
                },
            ]
        },
        "stat_modifiers": {
            "stats": [{"stat_id": 11, "value": "0.5"}, {"stat_id": 5, "value": "6"}]
        },
    },
}


def _mine(spot: int | None) -> dict[str, Any]:
    return {"is_owned_by_current_login": 1, **({"draft_position": spot} if spot else {})}


def _format(teams: list[dict[str, Any]]) -> Any:
    hasher: season.Hasher = str
    league = SleeperLeague.model_validate(season.league_of(LEAGUE, teams))
    draft = season.draft_ahead_of(LEAGUE, teams, "461000006288", hasher)
    return format_of(league, SleeperDraft.model_validate(draft), season.ME)


def test_every_field_is_filled_in() -> None:
    found = _format([{"draft_position": 2}, _mine(7)])
    assert (found.teams, found.scoring, found.lineup, found.pass_td) == (10, "half", "sf", 6)
    assert (found.bench, found.flex, found.kicker) == (6, 1, True)
    assert (found.draft_type, found.slot, found.draft_date) == ("snake", 7, 1820000000000)
    assert not found.drafted


def test_a_spot_yahoo_has_not_given_is_left_empty() -> None:
    assert _format([{"draft_position": 2}, _mine(None)]).slot is None


@pytest.fixture
def api(tmp_path: Path) -> Iterator[tuple[TestClient, str]]:
    _, key = make_account(tmp_path, "jake")
    with made_up_world(FakeYahoo(), settings(tmp_path)) as (_, client):
        connect(client, key)
        yield client, key


def test_the_route_answers_for_a_connected_league(api: tuple[TestClient, str]) -> None:
    client, key = api
    answer = client.get(f"{YAHOO}/leagues/471000006288/setup", headers=bearer(key))
    assert answer.status_code == 200, answer.text
    body = answer.json()
    assert body["league"]["drafted"] is True
    assert body["status"] == "in_season"
    assert body["unread"] == []
    assert body["leagueName"]
    assert body["teamName"]
    assert "zzprivate" not in answer.text.lower()


def test_only_the_readers_own_team_is_named() -> None:
    theirs = {"draft_position": 2, "name": "Not mine"}
    assert season.my_team_name([theirs, {**_mine(7), "name": "Old Friends"}]) == "Old Friends"
    assert season.my_team_name([theirs, _mine(7)]) is None
    assert season.my_team_name([theirs]) is None


@pytest.mark.parametrize(
    ("spot", "changes", "unread"),
    [
        (7, {}, []),
        (None, {}, ["slot"]),
        (7, {"draft_time": None}, ["draft_date"]),
        (None, {"draft_time": None}, ["slot", "draft_date"]),
        (None, {"is_auction_draft": "1"}, ["budget"]),
    ],
)
def test_the_page_is_told_what_yahoo_did_not_say(
    api: tuple[TestClient, str],
    monkeypatch: pytest.MonkeyPatch,
    spot: int | None,
    changes: dict[str, Any],
    unread: list[str],
) -> None:
    """Else the pages would show their usual value as if it were the league's own."""
    client, key = api
    found = {**LEAGUE, "settings": {**LEAGUE["settings"], **changes}}
    teams = [_mine(spot)]

    async def setup_facts(*_: Any) -> tuple[dict[str, Any], dict[str, Any]]:
        hasher: season.Hasher = str
        ahead = season.draft_ahead_of(found, teams, "461000006288", hasher)
        return season.league_of(found, teams), ahead

    monkeypatch.setattr(YahooLeagueClient, "setup_facts", setup_facts)
    answer = client.get(f"{YAHOO}/leagues/471000006288/setup", headers=bearer(key))
    assert answer.status_code == 200, answer.text
    assert (answer.json()["status"], answer.json()["unread"]) == ("pre_draft", unread)
