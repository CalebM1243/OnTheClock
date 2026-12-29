"""Before a Yahoo league's draft the new team is empty: the keepers are picked from last
season's, each with the round it drafted him at (#1636)."""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from tests.sleeper_live import fake_leagues as twin
from tests.unit.test_yahoo_scouting import PastYahoo, _drafted, _manager
from tests.yahoo_season import fake_yahoo
from tests.yahoo_season.app import YAHOO, bearer, connect, made_up_world, make_account, settings
from tests.yahoo_season.fake_yahoo import LEAGUE_IDS, LEAGUES

LAST = "461.l.77"
MINE = next(t for t in range(1, twin.TEAMS + 1) if _manager(t, "2025") == 1)
"""The team the person had last season: not the number they have now."""


@dataclass
class Undrafted(PastYahoo):
    """This season's league has not drafted and its teams are empty."""

    was_in: bool = True
    auction: bool = False

    def answer(self, path: str) -> dict[str, Any] | None:
        if path == f"/league/{LAST}/teams/roster":
            teams = [self._past_team(t) for t in range(1, twin.TEAMS + 1)]
            head = {**fake_yahoo.league_head(LAST), "season": "2025"}
            return {"league": [head, {"teams": fake_yahoo._numbered("team", teams)}]}
        made = super().answer(path)
        if made is None:
            return made
        if path.startswith(f"/league/{LEAGUES[0]}/"):
            made["league"][0]["draft_status"] = "predraft"
            if path.endswith("/teams/roster"):
                for team in made["league"][1]["teams"].values():
                    if isinstance(team, dict):
                        team["team"][1] = {"roster": []}
        if self.auction:
            for part in made["league"][1:]:
                if "settings" in part:
                    part["settings"][0]["is_auction_draft"] = "1"
                for one in dict(part.get("draft_results") or {}).values():
                    if isinstance(one, dict):
                        one["draft_result"]["cost"] = "7"
        return made

    def _past_team(self, team: int) -> list[Any]:
        manager = _manager(team, "2025")
        head = self._team(LAST, team, manager if self.was_in or manager != 1 else 2)
        names = [p["player_id"] for p in _drafted("2025") if p["roster_id"] == team]
        players = fake_yahoo._numbered("player", [[fake_yahoo.player_head(n)] for n in names])
        return [head, {"roster": {"0": {"players": players}}}]


@pytest.fixture
def world(tmp_path: Path) -> Iterator[tuple[Undrafted, TestClient, str]]:
    _, key = make_account(tmp_path, "jake")
    yahoo = Undrafted()
    with made_up_world(yahoo, settings(tmp_path)) as (_, api):
        connect(api, key)
        yahoo.calls.clear()
        yield yahoo, api, key


def _ask(world: tuple[Undrafted, TestClient, str]) -> Any:
    _, api, key = world
    return api.get(f"{YAHOO}/leagues/{LEAGUE_IDS[0]}/keepers", headers=bearer(key))


def _last_season() -> dict[str, int]:
    """A defence is named by its club."""
    return {
        fake_yahoo.nfl_team(p["player_id"])
        if p["player_id"].startswith("def")
        else p["player_id"]: p["round"]
        for p in _drafted("2025")
        if p["roster_id"] == MINE
    }


def test_an_empty_team_is_filled_from_last_seasons(
    world: tuple[Undrafted, TestClient, str],
) -> None:
    answer = _ask(world)
    assert answer.status_code == 200, answer.text
    read = answer.json()
    assert read["costSeason"] == "2025"
    listed = {p["playerId"]: p["round"] for p in read["players"]}
    assert listed == _last_season()
    past = [call for call in world[0].calls if LAST in call]
    assert sorted(call.split(f"{LAST}/")[1] for call in past) == [
        "draftresults",
        "settings",
        "teams/roster",
    ]


def test_an_auction_gives_last_seasons_price(world: tuple[Undrafted, TestClient, str]) -> None:
    world[0].auction = True
    read = _ask(world).json()
    assert {p["price"] for p in read["players"]} == {7}
    assert not [p for p in read["players"] if p["round"]]


def test_a_league_with_no_earlier_season_says_so(
    world: tuple[Undrafted, TestClient, str],
) -> None:
    world[0].renewed = False
    answer = _ask(world)
    assert answer.status_code == 404
    assert answer.json()["detail"] == "This league has no earlier season to read."


def test_a_new_member_is_told_so(world: tuple[Undrafted, TestClient, str]) -> None:
    world[0].was_in = False
    answer = _ask(world)
    assert answer.status_code == 404
    assert answer.json()["detail"] == "You had no team in this league last season."
