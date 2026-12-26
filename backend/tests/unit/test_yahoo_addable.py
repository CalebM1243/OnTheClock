"""Whether a suggested player can be added now in a Yahoo league (issue #1393): one call
about the players in the answer, which may fail without a trace."""

from __future__ import annotations

import asyncio
from collections.abc import Iterator
from datetime import UTC, datetime
from typing import Any

import httpx
import pytest

from ontheclock.adapters.yahoo.season_client import YahooLeagueClient
from ontheclock.api import waivers, yahoo_addable
from ontheclock.api.claim_results import ClaimPlayerOut, ClaimResultOut, ClaimResultsOut
from ontheclock.api.waivers import WaiverAdvice
from tests.unit.test_yahoo_season_pages import World, running, world  # noqa: F401
from tests.yahoo_season import fake_yahoo

WAIVERS = "waivers?user=me"
LEAGUE = 1
"""The made-up league with a move to suggest."""


@pytest.fixture
def asked(world: World) -> Iterator[World]:  # noqa: F811
    world.yahoo.owned = {}
    yield world
    world.yahoo.owned = None


def _tags(answer: dict[str, Any]) -> dict[str, str]:
    named = {m["add"]["playerId"]: m["addable"] for m in answer["moves"]}
    return {**{t["player"]["playerId"]: t["addable"] for t in answer["trending"]}, **named}


def _questions(world: World) -> list[str]:  # noqa: F811
    return [path for path in world.yahoo.calls if path.endswith("/ownership")]


def test_yahoos_word_on_each_suggested_player_is_his_tag(asked: World) -> None:
    # rb24's game has started: Yahoo has put him on waivers itself. rb25 was just taken.
    asked.yahoo.owned = {"rb24": "waivers", "rb25": "team"}
    tags = _tags(asked.get(LEAGUE, WAIVERS).json())
    assert tags == {
        "qb08": "now",  # on no roster and in no move: known by Sleeper's record of his id
        "rb24": "claim",
        "rb25": "unknown",
        "rb26": "now",
        "rb27": "now",
    }


def test_no_word_on_claims_whose_losses_yahoo_does_not_send(
    asked: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    result = ClaimResultOut(
        player=ClaimPlayerOut(player_id="rb24", name="Back", position="RB", team="KC"),
        won=True, bid=3, dropped=None, winner=None, winner_bid=None,
    )  # fmt: skip
    at = datetime(2026, 12, 16, tzinfo=UTC)
    said = ClaimResultsOut(ran_at=at, until=at, claims=[result])
    monkeypatch.setattr(waivers, "claim_results_out", lambda news: said)
    assert "claims" not in asked.get(LEAGUE, WAIVERS).json()


def test_one_call_asks_about_the_suggested_players_only(asked: World) -> None:
    asked.get(LEAGUE, WAIVERS)
    [path] = _questions(asked)
    numbers = sorted(fake_yahoo.YAHOO_IDS[p] for p in ("qb08", "rb24", "rb25", "rb26", "rb27"))
    keys = ",".join(f"471.p.{n}" for n in numbers)
    assert path == f"/league/471.l.90210/players;player_keys={keys}/ownership"
    asked.get(LEAGUE, WAIVERS)
    assert len(_questions(asked)) == 1  # kept a moment, as the rosters are


def test_the_advice_itself_is_the_same_with_and_without_the_tags(asked: World) -> None:
    def bare(answer: dict[str, Any]) -> dict[str, Any]:
        for entry in (*answer["moves"], *answer["trending"]):
            del entry["addable"]
            entry.pop("bid", None)
        return {k: v for k, v in answer.items() if k not in ("readAt", "trendingAt")}

    told = asked.get(LEAGUE, WAIVERS).json()
    asked.yahoo.owned = None
    asked.app.state.yahoo_accounts._people.clear()
    assert bare(told) == bare(asked.get(LEAGUE, WAIVERS).json())


@pytest.mark.parametrize("status", [400, 500, 999])
def test_a_refused_question_leaves_the_page_as_it_was(
    asked: World, monkeypatch: pytest.MonkeyPatch, status: int
) -> None:
    usual = asked.yahoo.answer
    refused = []

    def answer(path: str) -> dict[str, Any] | None:
        if path.endswith("/ownership"):
            refused.append(path)
            raise _RefusedError(status)
        return usual(path)

    monkeypatch.setattr(asked.yahoo, "answer", answer)
    monkeypatch.setattr(asked.yahoo, "handle", _refusing(asked.yahoo.handle))
    page = asked.get(LEAGUE, WAIVERS)
    assert page.status_code == 200, page.text
    assert set(_tags(page.json()).values()) == {"unknown"}
    assert len(refused) == 1  # not tried again


def test_without_the_seasons_moves_the_players_it_knows_keep_their_tag(
    asked: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    usual = asked.yahoo.answer

    def answer(path: str) -> dict[str, Any] | None:
        if path.endswith("/transactions"):
            raise _RefusedError(500)
        return usual(path)

    monkeypatch.setattr(asked.yahoo, "answer", answer)
    monkeypatch.setattr(asked.yahoo, "handle", _refusing(asked.yahoo.handle))
    tags = _tags(asked.get(LEAGUE, WAIVERS).json())
    assert tags["qb08"] == "now"
    assert tags["rb26"] == "unknown"


def test_slow_moves_leave_time_to_ask_about_the_players_it_knows(
    asked: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def slow(_self: YahooLeagueClient, _key: str) -> Any:
        await asyncio.sleep(30)

    monkeypatch.setattr(YahooLeagueClient, "_transactions", slow)
    tags = _tags(asked.get(LEAGUE, WAIVERS).json())
    assert tags["qb08"] == "now"
    assert tags["rb26"] == "unknown"


class _RefusedError(Exception):
    pass


def _refusing(handle: Any) -> Any:
    def handled(request: httpx.Request) -> httpx.Response:
        try:
            answer: httpx.Response = handle(request)
        except _RefusedError as exc:
            return httpx.Response(exc.args[0], json={"error": {"description": "no"}})
        return answer

    return handled


def test_a_slow_answer_does_not_hold_the_page_up(
    asked: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    gave_up = []

    async def slow(_self: YahooLeagueClient, _league: str, _players: Any) -> dict[str, str]:
        try:
            await asyncio.sleep(30)
        except asyncio.CancelledError:
            gave_up.append(True)
            raise
        return {}

    monkeypatch.setattr(YahooLeagueClient, "ownership", slow)
    monkeypatch.setattr(yahoo_addable, "WAIT_SECONDS", 0.05)
    page = asked.get(LEAGUE, WAIVERS)
    assert page.status_code == 200
    assert gave_up == [True]


def test_a_player_yahoo_names_differently_gets_no_tag(
    asked: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The number asked with was someone else's: his word is not taken for this player."""
    head = fake_yahoo.player_head
    monkeypatch.setattr(
        fake_yahoo, "player_head", lambda p: head("wr00") if p == "rb26" else head(p)
    )
    assert _tags(asked.get(LEAGUE, WAIVERS).json())["rb26"] == "unknown"


def test_a_player_who_can_be_added_now_needs_no_bid() -> None:
    def player(name: str) -> dict[str, Any]:
        return {
            "playerId": name, "name": name, "position": "RB", "team": "KC", "injury": None,
            "projected": 9.0, "perGame": 9.0,
        }  # fmt: skip

    def move(name: str) -> dict[str, Any]:
        return {
            "add": player(name), "drop": None, "gain": 3.0, "bid": 12, "toIr": None,
            "weeksLeft": None, "fromNextWeek": False, "addable": "unknown",
        }  # fmt: skip

    def stream(name: str) -> dict[str, Any]:
        return {
            "add": player(name), "addPoints": 8.0, "current": None, "currentPoints": 0.0,
            "drop": None, "needsDrop": False, "bid": 1, "addable": "unknown",
        }  # fmt: skip

    alert = {
        "kind": "injury", "player": player("hurt"), "inLineup": True, "pointsAtStake": 4.0,
        "weeks": 3, "action": "replace", "replacement": move("c"),
    }  # fmt: skip
    advice = _advice(moves=[move("a"), move("b"), move("z")], streams=[stream("d")], alerts=[alert])
    assert yahoo_addable.suggested(advice) == ["a", "b", "z", "d", "c"]
    told = yahoo_addable.tagged(advice, {"a": "now", "b": "claim", "c": "now", "d": "now"})
    assert [(m.addable, m.bid) for m in told.moves] == [
        ("now", None), ("claim", 12), ("unknown", 12),
    ]  # fmt: skip
    assert (told.streams[0].addable, told.streams[0].bid) == ("now", None)
    replacement = told.alerts[0].replacement
    assert replacement is not None
    assert (replacement.addable, replacement.bid) == ("now", None)
    assert [m.bid for m in advice.moves] == [12, 12, 12]  # the kept answer is not touched


def _advice(**parts: Any) -> WaiverAdvice:
    usual: dict[str, Any] = {
        "week": 8, "starters": [], "roster": [], "budgetLeft": 50, "projectionsAt": None,
        "trending": [], "trendingAt": None, "played": [], "irReturns": [],
    }  # fmt: skip
    return WaiverAdvice.model_validate({**usual, **parts})


def test_nobody_suggested_asks_nothing() -> None:
    advice = _advice(moves=[], alerts=[])
    client: Any = None
    assert asyncio.run(yahoo_addable.with_tags(advice, client, "471000006288")) is advice
