"""An ESPN read with something missing: it is refused and the last whole one stays, the pages
say so, and no phone hears of an empty spot that isn't. Whole reads of odd leagues are taken.
The league is the captured one; the breakages are fields the extension leaves out when ESPN
renames or drops them."""

from __future__ import annotations

import copy
import json
from collections.abc import Callable, Iterator
from dataclasses import replace
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import pytest
import time_machine
from fastapi.testclient import TestClient

from ontheclock.adapters.espn.players import SleeperPlayer
from ontheclock.alerts_push.names import A_PLAYER, player_name
from ontheclock.api import lineup
from ontheclock.api.listed import UNKNOWN_PLAYER
from ontheclock.api.waivers import NO_FREE_PLAYERS, NO_INJURIES
from ontheclock.config import Settings
from ontheclock.main import create_app
from ontheclock.waivers import espn_whole
from ontheclock.waivers.espn import EspnWaiverSnapshot
from ontheclock.waivers.espn_store import (
    MAX_LEAGUES_PER_CALLER,
    REFUSED_SECONDS,
    EspnWaiverStore,
)
from tests.unit.test_alerts_loop import player

FILE = Path(__file__).parent.parent / "fixtures/espn/league/snapshots/waivers.json"
WHOLE: dict[str, Any] = json.loads(FILE.read_text(encoding="utf-8"))
SUNDAY = datetime(2026, 12, 20, 16, 0, tzinfo=UTC)
TODAY = SUNDAY.date()
LEAGUE = "/api/v1/espn/leagues/11111111/"
CANT_READ = "ESPN sent something we can't read. Try again in a minute."
Break = Callable[[dict[str, Any]], None]


def players(**fields: Any) -> Break:
    def change(sent: dict[str, Any]) -> None:
        for listed in sent["players"]:
            listed.update(fields)

    return change


def teams(**fields: Any) -> Break:
    def change(sent: dict[str, Any]) -> None:
        for team in sent["teams"]:
            team.update(copy.deepcopy(fields))

    return change


def cut_teams(sent: dict[str, Any]) -> None:
    sent["teams"] = [t for t in sent["teams"] if t["id"] <= sent["teamId"]]


def cut_rosters(sent: dict[str, Any]) -> None:
    for team in sent["teams"]:
        team["players"] = team["players"][:4]
        team["starters"] = [p for p in team["starters"] if p in team["players"]]


def no_roster_of_mine(sent: dict[str, Any]) -> None:
    mine = next(t for t in sent["teams"] if t["id"] == sent["teamId"])
    mine.update(players=[], starters=[])


def numbers_for_names(sent: dict[str, Any]) -> None:
    for listed in sent["players"]:
        listed["fullName"] = str(listed["id"])


BREAKAGES: dict[str, Break] = {
    "this week's projections missing": players(projected=None),
    "this week's projections at 0": players(projected=0),
    "season projections missing": players(seasonProjected=None),
    "NFL teams missing": players(proTeamId=None),
    "names missing": numbers_for_names,
    "lineups missing": teams(starters=[]),
    "the players missing": lambda sent: sent.update(players=[]),
    "most players missing": lambda sent: sent.update(players=sent["players"][:30]),
    "rosters missing": teams(players=[], starters=[]),
    "the person's roster missing": no_roster_of_mine,
    "rosters cut off": cut_rosters,
    "teams cut off": cut_teams,
}


def broken(change: Break) -> dict[str, Any]:
    sent = copy.deepcopy(WHOLE)
    change(sent)
    return sent


def check(sent: dict[str, Any], today: date = TODAY) -> None:
    espn_whole.check(EspnWaiverSnapshot.model_validate(sent), today)


@pytest.fixture(autouse=True)
def real_limits(few_players_are_enough: None, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(espn_whole, "MIN_TEAMS", 4)


@pytest.fixture
def api() -> Iterator[TestClient]:
    app = create_app(
        Settings(environment="test", api_requests_per_minute=100_000, espn_injury_news=False)
    )
    with time_machine.travel(SUNDAY, tick=True), TestClient(app) as client:
        yield client


def notes(api: TestClient, page: str) -> list[str]:
    """What the page says first, but for the NFL schedule, which no test reads."""
    said = api.get(LEAGUE + page).json().get("notes") or []
    return [note for note in said if not note.startswith("The NFL schedule")]


def test_a_whole_league_is_taken(api: TestClient) -> None:
    said = api.post(LEAGUE + "waivers", json=WHOLE)
    assert said.status_code == 200, said.text
    for page in ("waivers", "lineup", "trade-league"):
        assert notes(api, page) == []


@pytest.mark.parametrize("name", BREAKAGES)
def test_a_read_with_something_missing_is_refused(name: str) -> None:
    with pytest.raises(espn_whole.NotWholeLeagueError):
        check(broken(BREAKAGES[name]))


def test_without_an_earlier_read_the_pages_say_whose_trouble_it_is(api: TestClient) -> None:
    said = api.post(LEAGUE + "waivers", json=broken(BREAKAGES["lineups missing"]))
    assert said.status_code == 422
    for page in ("waivers", "lineup"):
        answer = api.get(LEAGUE + page)
        assert (answer.status_code, answer.json()["detail"]) == (502, CANT_READ)
    listed = api.get("/api/v1/espn/leagues")
    assert (listed.status_code, listed.json()["detail"]) == (502, CANT_READ)
    assert api.post(LEAGUE + "waivers", json=WHOLE).status_code == 200
    assert api.get(LEAGUE + "lineup").status_code == 200
    assert len(api.get("/api/v1/espn/leagues").json()) == 1


@pytest.mark.parametrize("sent", [broken(BREAKAGES["lineups missing"]), {"season": 2026}])
def test_the_last_whole_read_stays_with_its_age(api: TestClient, sent: dict[str, Any]) -> None:
    """Also when so much is missing that the read isn't one at all."""
    api.post(LEAGUE + "waivers", json=WHOLE)
    before = api.get(LEAGUE + "lineup").json()
    assert api.post(LEAGUE + "waivers", json=sent).status_code == 422
    for page in ("waivers", "lineup", "trade-league"):
        [note] = notes(api, page)
        assert note.startswith("ESPN isn't sending everything right now. What you see is 1 minute")
    after = api.get(LEAGUE + "lineup").json()
    assert after["pointsSet"] == before["pointsSet"]
    api.post(LEAGUE + "waivers", json=WHOLE)
    assert notes(api, "lineup") == []


def without_their_players(sent: dict[str, Any]) -> None:
    theirs = next(t for t in sent["teams"] if t["id"] == sent["opponentTeamId"])
    theirs.update(players=[], starters=[])


def test_a_team_doesnt_lose_all_its_players_within_a_day(api: TestClient) -> None:
    sent = broken(without_their_players)
    api.post(LEAGUE + "waivers", json=WHOLE)
    before = api.get(LEAGUE + "lineup").json()["opponentPoints"]
    assert api.post(LEAGUE + "waivers", json=sent).status_code == 422
    assert api.get(LEAGUE + "lineup").json()["opponentPoints"] == before


def test_an_empty_team_nobody_saw_before_is_taken(api: TestClient) -> None:
    sent = broken(without_their_players)
    assert api.post(LEAGUE + "waivers", json=sent).status_code == 200
    assert api.post(LEAGUE + "waivers", json=sent).status_code == 200


def test_a_team_may_be_empty_after_a_day_or_once_knocked_out() -> None:
    whole, sent = (
        EspnWaiverSnapshot.model_validate(s) for s in (WHOLE, broken(without_their_players))
    )
    with pytest.raises(espn_whole.NotWholeLeagueError):
        espn_whole.check_since(sent, whole)
    espn_whole.check_since(sent.model_copy(update={"league_type": 6}), whole)
    espn_whole.check_since(sent, whole.model_copy(update={"season": 2025}))


def test_what_a_page_can_do_without_is_said(api: TestClient) -> None:
    sent = broken(players(injuryStatus=None))
    on_teams = {pid for team in sent["teams"] for pid in team["players"]}
    sent["players"] = [p for p in sent["players"] if p["id"] in on_teams]
    assert api.post(LEAGUE + "waivers", json=sent).status_code == 200
    assert notes(api, "waivers") == [NO_INJURIES, NO_FREE_PLAYERS]
    assert notes(api, "lineup") == [NO_INJURIES]
    assert notes(api, "trade-league") == [
        "Injury news isn't available right now. Check the players before you trade."
    ]


def undrafted(sent: dict[str, Any]) -> None:
    teams(players=[], starters=[])(sent)
    players(projected=None, seasonProjected=None)(sent)
    sent.update(drafted=False, period=1)


def drafted_elsewhere(sent: dict[str, Any]) -> None:
    teams(starters=[])(sent)
    sent.update(period=1)


def out_of_a_knockout_league(sent: dict[str, Any]) -> None:
    no_roster_of_mine(sent)
    sent.update(leagueType=6, opponentTeamId=None)


def nobody_says_if_drafted(sent: dict[str, Any]) -> None:
    undrafted(sent)
    sent.update(drafted=None)


@pytest.mark.parametrize(
    ("change", "today"),
    [
        (undrafted, date(2026, 9, 5)),
        (nobody_says_if_drafted, date(2026, 9, 5)),
        (drafted_elsewhere, date(2026, 9, 5)),
        (out_of_a_knockout_league, TODAY),
        (players(projected=None, seasonProjected=None), date(2026, 8, 20)),
    ],
    ids=[
        "undrafted",
        "an older extension",
        "no lineups in week 1",
        "out of a knockout league",
        "August",
    ],
)
def test_odd_leagues_are_taken(change: Break, today: date) -> None:
    check(broken(change), today)


def test_a_player_known_only_by_his_number_has_no_name_in_an_alert() -> None:
    known = player("4362628", "BUF", 12.0)
    assert player_name(known) == "Player 4362628"
    assert player_name(replace(known, name="4362628")) == A_PLAYER


def test_refused_reads_are_kept_per_account_and_for_a_day() -> None:
    now = [0.0]
    store = EspnWaiverStore(monotonic=lambda: now[0])
    store.refuse("one", "1")
    for league in range(6000):
        store.refuse("two", str(league))
    assert store.refused("one", "1")
    assert len(store._refused) == 1 + MAX_LEAGUES_PER_CALLER
    assert store.refused("two", "5999")
    assert not store.refused("two", "0")
    now[0] = REFUSED_SECONDS
    store.refuse("three", "1")
    assert list(store._refused) == [("three", "1")]


def test_a_nameless_player_doesnt_get_the_name_of_a_sleeper_player_with_his_number(
    api: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """ESPN's older numbers are in the range of Sleeper's."""
    sent = copy.deepcopy(WHOLE)
    mine = next(t for t in sent["teams"] if t["id"] == sent["teamId"])
    nameless = next(p for p in sent["players"] if p["id"] == mine["starters"][0])
    nameless["fullName"] = ""
    known = {str(nameless["id"]): SleeperPlayer(str(nameless["id"]), "Some Stranger", None, "KC")}
    monkeypatch.setattr(lineup, "listed_players", lambda _app: known)
    assert api.post(LEAGUE + "waivers", json=sent).status_code == 200
    for page in ("lineup", "lineup/matchup"):
        answer = api.get(LEAGUE + page)
        assert answer.status_code == 200, answer.text
        assert "Some Stranger" not in answer.text
        assert UNKNOWN_PLAYER in answer.text
