"""The League pages for a Yahoo league (docs/YAHOO_SEASON.md), through the whole server:
a made-up Yahoo league gets the answers the same league gets on Sleeper, and nothing that
names a manager leaves the server."""

from __future__ import annotations

import asyncio
import copy
import logging
import re
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from ontheclock.account_data import AccountDataHolders, caller_key
from ontheclock.adapters.errors import RequestBudgetExceededError
from ontheclock.adapters.fair import FairTurns, Request, _Call
from ontheclock.adapters.yahoo import season_client
from ontheclock.api.security import ClientRateLimit
from ontheclock.api.waivers import get_waivers_of
from tests.sleeper_live import fake_leagues as twin
from tests.yahoo_season import fake_yahoo
from tests.yahoo_season.app import YAHOO, bearer, connect, made_up_world, make_account, settings
from tests.yahoo_season.fake_yahoo import LEAGUE_IDS, FakeYahoo

ME = twin.user_id(1)
FREE_AGENT = f"Zzsecret {fake_yahoo.last_name('rb24')}"
ROUTES = (
    "waivers?user=me",
    "lineup?user=me",
    "trade-league?user=me",
    "power?user=me",
    "playoff-odds?user=me",
    "transactions?user=me",
    "draft-report?user=me",
    "rivalries?user=me",
    "story?user=me",
    "story?user=me&week=3",
)
MANAGERS_ONLY = re.compile(r"zzprivate", re.IGNORECASE)


@dataclass
class World:
    yahoo: FakeYahoo
    app: FastAPI
    api: TestClient
    key: str
    account: int
    other: str
    """Someone else's key, who hasn't connected Yahoo."""

    def get(self, league: int, route: str) -> Any:
        return self.api.get(
            f"{YAHOO}/leagues/{LEAGUE_IDS[league]}/{route}", headers=bearer(self.key)
        )

    def sleeper(self, league: int, route: str) -> Any:
        path = f"/api/v1/sleeper/leagues/{twin.LEAGUES[league]}/{route}"
        return self.api.get(path.replace("=me", f"={ME}"), headers=bearer(self.key))

    def post(self, league: int, route: str, body: Any) -> Any:
        path = f"{YAHOO}/leagues/{LEAGUE_IDS[league]}/{route}"
        return self.api.post(path, json=body, headers=bearer(self.key))


@pytest.fixture(scope="module")
def running(tmp_path_factory: pytest.TempPathFactory) -> Iterator[World]:
    folder = tmp_path_factory.mktemp("yahoo")
    account, key = make_account(folder, "jake")
    _, other = make_account(folder, "sam")
    yahoo = FakeYahoo()
    with made_up_world(yahoo, settings(folder)) as (app, api):
        yield World(yahoo, app, api, key, account, other)


@pytest.fixture
def world(running: World) -> World:
    """Connected afresh: nothing kept from the test before."""
    running.yahoo.answers.clear()
    running.app.state.signin_limit = ClientRateLimit(1000)
    running.app.state.yahoo_accounts._api._paused_until = float("-inf")
    connect(running.api, running.key)
    running.yahoo.calls.clear()
    return running


def _same(answer: Any) -> Any:
    return {k: v for k, v in answer.items() if k not in ("readAt", "trendingAt")}


# ------------------------------------------------------------------- the same answers


@pytest.mark.parametrize("league", [0, 1])
@pytest.mark.parametrize("route", ROUTES)
def test_a_yahoo_league_gets_the_answer_its_sleeper_twin_gets(
    world: World, league: int, route: str
) -> None:
    ours, theirs = world.get(league, route), world.sleeper(league, route)
    assert theirs.status_code == 200, theirs.text
    assert ours.status_code == 200, ours.text
    assert _same(ours.json()) == _same(theirs.json())
    assert not MANAGERS_ONLY.search(ours.text)
    assert world.yahoo.methods == {"GET"}  # nothing can be changed


def test_drafted_players_nobody_has_any_more_keep_their_names(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Yahoo's draft lists only numbers: who was dropped since must be asked for, some at
    a time, or the report shows a number where his name belongs."""
    monkeypatch.setattr(season_client, "PLAYERS_AT_ONCE", 10)
    drafted = twin.picks("0")
    rostered = {pick["player_id"] for pick in drafted}
    dropped = sorted(player for player in twin.PLAYERS if player not in rostered)
    for pick, player in zip(drafted[-len(dropped) :], dropped, strict=True):
        position, team, _ = twin.PLAYERS[player]
        pick["player_id"] = player
        pick["metadata"] |= {"last_name": player, "position": position, "team": team}
    monkeypatch.setattr(twin, "picks", lambda _: copy.deepcopy(drafted))
    account, key = make_account(tmp_path, "jake")
    yahoo = FakeYahoo()  # a world of its own: Sleeper's half keeps the drafts it has read
    with made_up_world(yahoo, settings(tmp_path)) as (app, api):
        connect(api, key)
        world = World(yahoo, app, api, key, account, "")
        route = "draft-report?user=me"
        ours, theirs = world.get(0, route), world.sleeper(0, route)
    assert ours.status_code == theirs.status_code == 200, ours.text + theirs.text
    assert _same(ours.json()) == _same(theirs.json())
    assert fake_yahoo.last_name(dropped[-1]) in ours.text
    asked = [call for call in yahoo.calls if "player_keys=" in call]
    assert [call.count(".p.") for call in asked] == [10, 9]  # the others it knows already


@pytest.mark.parametrize("league", [0, 1])
def test_both_lineups_are_the_same_but_for_the_order_of_two_like_slots(
    world: World, league: int
) -> None:
    answers = [ask(league, "lineup/matchup?user=me").json() for ask in (world.get, world.sleeper)]
    for answer in answers:
        assert len(answer["seats"]) >= 8
        for whose in ("mine", "theirs"):
            answer[whose]["seated"] = sorted(
                (seat["slot"], (seat[whose] or {}).get("playerId", "")) for seat in answer["seats"]
            )
        del answer["seats"]
    assert answers[0] == answers[1]


def test_a_trade_is_weighed_the_same(world: World) -> None:
    trade = {"teamA": "1", "teamB": "2", "aGives": ["rb00"], "bGives": ["wr03"]}
    ours = world.post(0, "trade-analysis", trade)
    theirs = world.api.post(
        f"/api/v1/sleeper/leagues/{twin.LEAGUES[0]}/trade-analysis",
        json=trade,
        headers=bearer(world.key),
    )
    assert theirs.status_code == ours.status_code == 200, theirs.text + ours.text
    assert ours.json() == theirs.json()


def test_trade_ideas_are_kept_for_the_person_alone_and_go_with_the_connection(
    world: World,
) -> None:
    answer = world.post(0, "trade-ideas", {"team": "1"})
    assert answer.status_code == 200, answer.text
    assert answer.json()["ideas"] == []
    assert answer.json()["offers"] == {"available": True, "offers": []}
    kept = world.app.state.trade_ideas
    mine = [k for k in kept if LEAGUE_IDS[0] in str(k)]
    assert mine
    assert all(caller_key(world.account) in str(k) for k in mine)

    assert world.api.delete(f"{YAHOO}/account", headers=bearer(world.key)).status_code == 200
    assert not [k for k in kept if LEAGUE_IDS[0] in str(k)]


def test_what_is_kept_of_a_league_is_not_in_the_service_everyone_shares(world: World) -> None:
    shared = get_waivers_of(world.app)
    for route in ("waivers", "lineup?user=me", "trade-league?user=me"):
        assert world.get(0, route).status_code == 200
    for name, kept in vars(shared).items():
        if isinstance(kept, dict):
            assert LEAGUE_IDS[0] not in str(list(kept)), name


def test_the_pages_share_what_was_read(world: World) -> None:
    for route in ROUTES:
        assert world.get(0, route).status_code == 200
    assert len(world.yahoo.calls) == len(set(world.yahoo.calls))
    assert len(world.yahoo.calls) < 45


def test_the_league_list_is_this_seasons_football_leagues(world: World) -> None:
    answer = world.api.get(f"{YAHOO}/leagues", headers=bearer(world.key))
    assert answer.json() == [
        {
            "leagueId": league,
            "name": "Zzsecret League",
            "teams": 8,
            "season": "2026",
            "status": "in_season",
        }
        for league in LEAGUE_IDS
    ]
    assert not MANAGERS_ONLY.search(answer.text)


def test_the_format_says_what_our_numbers_leave_out(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    found = world.get(0, "format").json()
    assert (found["name"], found["status"]) == ("Zzsecret League", "in_season")
    assert found["unmatched"] == []
    assert found["scoringNotRead"] == 0

    monkeypatch.setitem(fake_yahoo.STRANGERS, "wr00", "Zzstranger Nobody")
    odd = (99, "Coffee Cups", "Cups", 1)
    monkeypatch.setattr(fake_yahoo, "_SCORING", (*fake_yahoo._SCORING, odd))
    connect(world.api, world.key)
    found = world.get(0, "format").json()
    assert found["unmatched"] == ["Zzstranger Nobody"]
    assert found["scoringNotRead"] == 1


def test_a_player_we_have_no_numbers_for_goes_by_yahoos_name(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setitem(fake_yahoo.STRANGERS, "wr00", "Zzstranger Nobody")
    connect(world.api, world.key)
    number = fake_yahoo.YAHOO_IDS["wr00"]
    answer = world.get(0, "lineup")
    assert answer.status_code == 200, answer.text
    assert '"name":"Zzstranger Nobody"' in answer.text
    assert f'"name":"yahoo:{number}"' not in answer.text


def test_the_look_back_pages_know_him_by_yahoos_name_too(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    ((added, _),) = twin.transactions(1)[0]["adds"].items()
    monkeypatch.setitem(fake_yahoo.STRANGERS, added, "Zzstranger Nobody")
    connect(world.api, world.key)
    answer = world.get(0, "transactions")
    assert answer.status_code == 200, answer.text
    assert '"Zzstranger Nobody"' in answer.text
    assert "Unknown player" not in answer.text


# --------------------------------------------------------------------- when it can't


def test_a_person_who_has_not_connected_is_asked_to(world: World) -> None:
    for path in ("leagues", f"leagues/{LEAGUE_IDS[0]}/waivers"):
        answer = world.api.get(f"{YAHOO}/{path}", headers=bearer(world.other))
        assert answer.status_code == 424
        assert answer.json()["detail"] == "Connect your Yahoo account first."
    assert world.yahoo.calls == []


@pytest.mark.parametrize("league", ["471000000777", "999000006288", "471000000000"])
def test_a_league_that_is_not_the_persons_is_not_found(world: World, league: str) -> None:
    for route in ("waivers", "lineup", "power", "transactions", "format"):
        answer = world.api.get(f"{YAHOO}/leagues/{league}/{route}", headers=bearer(world.key))
        assert answer.status_code == 404, (route, answer.text)
        assert "Sleeper" not in answer.text


def _refusals() -> list[tuple[str, httpx.Response, int, str]]:
    return [
        ("private", fake_yahoo.not_in_this_league(), 404, "no such league"),
        ("app", httpx.Response(403, json={"error": {}}), 503, "does not let us"),
        ("busy", httpx.Response(999, text="Request denied"), 503, "Yahoo is unavailable"),
        ("html", httpx.Response(200, text="<html>"), 502, "Unexpected data from Yahoo"),
        ("empty", httpx.Response(200, json={}), 502, "Unexpected data from Yahoo"),
    ]


@pytest.mark.parametrize("case", range(5), ids=[r[0] for r in _refusals()])
@pytest.mark.parametrize("route", ["waivers", "lineup", "trade-league", "power", "story", "format"])
def test_yahoos_refusals_are_said_in_words_that_name_yahoo(
    world: World, case: int, route: str
) -> None:
    _, refusal, status, words = _refusals()[case]
    world.yahoo.answers = [refusal] * 12
    answer = world.get(0, route)
    assert answer.status_code == status, answer.text
    assert words in answer.json()["detail"]
    assert "Sleeper" not in answer.text


class NoTurn:
    """Our own queue to Yahoo on a busy Sunday."""

    def __init__(self, error: Exception) -> None:
        self.error = error

    async def acquire(self) -> None:
        raise self.error


BUSY = (RequestBudgetExceededError("the queue is long"), "We're busy right now.")
TOO_SLOW = (TimeoutError(), "This took too long.")


@pytest.mark.parametrize(
    ("route", "error", "words"),
    [
        *((r, *BUSY) for r in ("waivers", "lineup", "trade-league", "power", "story")),
        ("lineup", *TOO_SLOW),  # the page that gives up after a time of its own
    ],
)
def test_our_own_queue_is_not_called_sleepers_or_yahoos_fault(
    world: World, monkeypatch: pytest.MonkeyPatch, route: str, error: Exception, words: str
) -> None:
    monkeypatch.setattr(world.app.state.yahoo_accounts._api, "_limiter", NoTurn(error))
    answer = world.get(0, route)
    assert answer.status_code == 503, answer.text
    assert words in answer.json()["detail"]
    assert "Sleeper" not in answer.text
    assert "Yahoo" not in answer.text


def test_a_page_that_has_begun_waits_longer_for_yahoo_than_a_new_one(world: World) -> None:
    """Else, on a full Sunday, calls are spent on pages that then give up."""
    turns = world.app.state.yahoo_accounts._api._limiter
    assert isinstance(turns, FairTurns)
    loop = asyncio.new_event_loop()
    new, begun = (
        turns._patience(_Call("account:1", loop.create_future(), Request("account:1", served)))
        for served in (0, 1)
    )
    loop.close()
    assert new is not None
    assert begun is not None
    assert begun >= 2 * new


def test_yahoo_asking_for_a_pause_is_left_alone(world: World) -> None:
    world.yahoo.answers = [httpx.Response(999, text="Request denied")] * 3
    assert world.get(0, "waivers").status_code == 503
    asked = len(world.yahoo.calls)
    assert world.get(0, "lineup").status_code == 503
    assert len(world.yahoo.calls) == asked


def test_a_permission_taken_back_at_yahoo_ends_the_connection(world: World) -> None:
    world.yahoo.revoke()
    answer = world.get(0, "waivers")
    assert answer.status_code == 424
    assert "Connect Yahoo again" in answer.json()["detail"]
    account = world.api.get(f"{YAHOO}/account", headers=bearer(world.key)).json()
    assert account["connected"] is False


def test_an_access_token_that_ran_out_is_renewed_without_a_word(world: World) -> None:
    world.yahoo.access_tokens.clear()
    assert world.get(0, "waivers").status_code == 200
    assert world.yahoo.token_calls[-1]["grant_type"] == "refresh_token"


# ------------------------------------------------------------------ privacy, deletion


def test_nothing_private_is_logged(world: World, caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.DEBUG)
    world.yahoo.access_tokens.clear()
    world.yahoo.answers = [httpx.Response(500, text="Zzprivate trouble")]
    for route in ROUTES[:4]:
        world.get(0, route)
    world.yahoo.answers = [httpx.Response(200, text="Zzprivate not json")]
    world.get(1, "power")
    assert not MANAGERS_ONLY.search(caplog.text)


def test_what_yahoo_says_about_the_managers_is_not_even_kept(world: World) -> None:
    for route in ROUTES:
        world.get(0, route)
    world.api.get(f"{YAHOO}/leagues", headers=bearer(world.key))
    person = world.app.state.yahoo_accounts._people[world.account]
    kept = str(person.client._yahoo._answers)
    assert "Zzsecret Team 3" in kept
    assert not MANAGERS_ONLY.search(kept)
    assert "example.test/face" not in kept


def test_deleting_the_account_removes_all_of_it(world: World) -> None:
    assert world.get(0, "waivers").status_code == 200
    accounts = world.app.state.yahoo_accounts
    assert accounts._people
    holders = world.app.state.account_data
    assert isinstance(holders, AccountDataHolders)
    assert "yahoo-sign-in" in holders.names
    holders.forget(world.account)
    assert not accounts._people
    assert not accounts._access
    assert accounts.connected_at(world.account) is None
    assert world.get(0, "waivers").status_code == 424


def test_everything_is_off_until_it_is_switched_on(tmp_path: Path) -> None:
    _, key = make_account(tmp_path, "jake")
    yahoo = FakeYahoo()
    with made_up_world(yahoo, settings(tmp_path, features=None)) as (_, api):
        account = api.get(f"{YAHOO}/account", headers=bearer(key))
        assert account.json() == {
            "available": False,
            "connected": False,
            "connectedAt": None,
            "savedMarks": 0,
        }
        assert api.post(f"{YAHOO}/account/connect", headers=bearer(key)).status_code == 404
        for path in ("leagues", f"leagues/{LEAGUE_IDS[0]}/waivers"):
            assert api.get(f"{YAHOO}/{path}", headers=bearer(key)).status_code == 404
    assert yahoo.calls == []


# ------------------------------------------------------------------------ the keepers


def test_the_keepers_are_your_own_players_with_no_cost(world: World) -> None:
    answer = world.get(0, "keepers")
    assert answer.status_code == 200, answer.text
    read = answer.json()
    assert (read["costSeason"], read["leagueName"]) == (None, "Zzsecret League")
    assert read["players"]
    assert not [p for p in read["players"] if p["round"] or p["price"] or p["drafted"]]
    # The same players, with the same numbers, as the Sleeper twin reads for this person.
    theirs = world.api.get(
        f"/api/v1/keepers/sleeper/{twin.LEAGUES[0]}", params={"user": ME}, headers=bearer(world.key)
    )
    assert theirs.status_code == 200, theirs.text
    assert _known(read) == _known(theirs.json())
    assert not MANAGERS_ONLY.search(answer.text)
    assert world.yahoo.methods == {"GET"}
    assert len(world.yahoo.calls) <= 4


def _known(read: Any) -> list[tuple[str, str | None, float | None]]:
    return [(p["playerId"], p["name"], p["points"]) for p in read["players"]]


def test_keepers_ask_for_the_connection(world: World) -> None:
    url = f"{YAHOO}/leagues/{LEAGUE_IDS[0]}/keepers"
    answer = world.api.get(url, headers=bearer(world.other))
    assert answer.status_code == 424
    assert world.yahoo.calls == []


def test_keepers_say_when_the_league_is_not_the_persons(world: World) -> None:
    answer = world.api.get(f"{YAHOO}/leagues/471000000777/keepers", headers=bearer(world.key))
    assert answer.status_code == 404
