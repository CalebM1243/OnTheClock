"""Marks on trade ideas in a Yahoo league (issue #1397): the offer rules of the Sleeper
pages, kept without a word of Yahoo's, and gone with the connection."""

from __future__ import annotations

import sqlite3
from collections import OrderedDict
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pytest
from fastapi import FastAPI, Request

from ontheclock.adapters.yahoo.players import KEY_PREFIX
from ontheclock.api import trades as trades_api
from ontheclock.api.listed import UNKNOWN_PLAYER
from ontheclock.sealing import DataKey
from ontheclock.trades.analysis import analyze_trade
from ontheclock.trades.finder import Idea
from ontheclock.trades.league import TradeLeague
from ontheclock.trades.offers import YAHOO as YAHOO_MARKS
from ontheclock.trades.offers import OffersOffError, OfferStore, Status
from tests.sleeper_live import fake_leagues as twin
from tests.unit.test_yahoo_season_pages import World, running, world  # noqa: F401
from tests.yahoo_season import fake_yahoo
from tests.yahoo_season.app import YAHOO, bearer, connect, made_up_world, make_account, settings
from tests.yahoo_season.fake_yahoo import LEAGUE_IDS, FakeYahoo

BOTH = pytest.mark.parametrize("platform", ["yahoo", "sleeper"])
SWAP = (frozenset({"rb00"}), frozenset({"wr03"}))


@dataclass
class Offers:
    """The offer routes of the made-up league on one platform."""

    world: World
    platform: str
    key: str

    @property
    def root(self) -> str:
        if self.platform == "yahoo":
            return f"{YAHOO}/leagues/{LEAGUE_IDS[0]}"
        return f"/api/v1/sleeper/leagues/{twin.LEAGUES[0]}"

    def mark(self, **change: Any) -> Any:
        return self.world.api.put(
            f"{self.root}/trade-offers", json=_body(**change), headers=bearer(self.key)
        )

    def listed(self) -> Any:
        got = self.world.api.get(f"{self.root}/trade-offers?team=1", headers=bearer(self.key))
        assert got.status_code == 200, got.text
        return got.json()

    def ideas(self) -> Any:
        path = f"{self.root}/trade-ideas"
        got = self.world.api.post(path, json={"team": "1"}, headers=bearer(self.key))
        assert got.status_code == 200, got.text
        return got.json()

    def undo(self, idea: str) -> Any:
        return self.world.api.delete(f"{self.root}/trade-offers/{idea}", headers=bearer(self.key))


def _body(**change: Any) -> dict[str, Any]:
    return {
        "teamId": "2", "label": "Zzsecret Label", "gives": ["rb00"], "gets": ["wr03"],
        "week": 8, "yourWeekly": 1.4, "theirWeekly": -0.6, "status": "offered",
    } | change  # fmt: skip


@pytest.fixture
def seen(world: World, monkeypatch: pytest.MonkeyPatch) -> Iterator[list[Any]]:  # noqa: F811
    """The finder answers one idea, rb00 for wr03, unless told to skip it."""
    asked: list[Any] = []

    def found(league: TradeLeague, team: str, *, until: float, exclude: Any = ()) -> list[Idea]:
        del until
        asked.append(set(exclude))
        if SWAP in set(exclude):
            return []
        sides = analyze_trade(league, team, "2", ["rb00"], ["wr03"]).sides
        return [Idea("2", "Them", sides, 7)]

    monkeypatch.setattr(trades_api, "unavailable", lambda _: None)
    monkeypatch.setattr(trades_api, "find_trades", found)
    trades_api._kept_ideas(world.app).clear()
    yield asked
    trades_api.get_offers_of(world.app)._db.execute("DELETE FROM offers")


@BOTH
def test_a_marked_idea_is_left_out_and_undo_brings_it_back(
    world: World,  # noqa: F811
    seen: list[Any],
    platform: str,
) -> None:
    offers = Offers(world, platform, world.key)
    first = offers.ideas()
    assert [i["teamId"] for i in first["ideas"]] == ["2"]
    assert first["offers"] == {"available": True, "offers": []}
    assert offers.mark().status_code == 200
    after = offers.ideas()
    assert after["ideas"] == []
    assert seen == [set(), {SWAP}]
    [offer] = after["offers"]["offers"]
    assert offer == offers.listed()["offers"][0]
    assert [p["playerId"] for p in offer["gives"] + offer["gets"]] == ["rb00", "wr03"]
    assert (offer["yourWeekly"], offer["theirWeekly"], offer["week"]) == (1.4, -0.6, 8)
    # Saying what came of it keeps one row.
    assert offers.mark(status="refused").status_code == 200
    assert [o["status"] for o in offers.listed()["offers"]] == ["refused"]
    assert offers.undo(offer["id"]).status_code == 204
    assert [i["teamId"] for i in offers.ideas()["ideas"]] == ["2"]
    assert offers.listed()["offers"] == []


@BOTH
def test_an_offer_the_rosters_show_as_done_is_accepted(
    world: World,  # noqa: F811
    seen: list[Any],
    platform: str,
) -> None:
    offers = Offers(world, platform, world.key)
    teams = world.get(0, "trade-league?user=me").json()["teams"]
    held = {t["teamId"]: [p["playerId"] for p in t["players"]] for t in teams}
    # As if the two had been swapped: what is given is on their team already.
    offers.mark(gives=[held["2"][0]], gets=[held["1"][0]])
    offers.mark(gives=[held["1"][1]], gets=[held["2"][1]])
    assert sorted(o["status"] for o in offers.listed()["offers"]) == ["accepted", "offered"]


@BOTH
@pytest.mark.parametrize(
    "change",
    [{"status": "sent"}, {"teamId": "x"}, {"gives": ["p"] * 11}, {"week": 0}, {"extra": 1},
     {"gives": [], "gets": []}],
)  # fmt: skip
def test_bad_marks_are_refused(
    world: World,  # noqa: F811
    seen: list[Any],
    platform: str,
    change: dict[str, Any],
) -> None:
    assert Offers(world, platform, world.key).mark(**change).status_code == 422


def test_nothing_yahoo_sent_is_written_down(world: World, seen: list[Any]) -> None:  # noqa: F811
    offers = Offers(world, "yahoo", world.key)
    world.yahoo.calls.clear()
    assert offers.mark().status_code == 200
    assert world.yahoo.calls == []  # saving a mark reads nothing
    [kept] = trades_api.get_offers_of(world.app).offers(f"account:{world.account}")
    assert (kept.label, dict(kept.names)) == ("", {})  # not even what the page sent
    team = next(
        t for t in world.get(0, "trade-league?user=me").json()["teams"] if t["teamId"] == "2"
    )
    assert offers.listed()["offers"][0]["label"] == team["label"]
    assert world.yahoo.methods == {"GET"}  # nothing is sent to Yahoo


def test_a_marked_player_nobody_lists_any_more_still_has_a_name(
    world: World,  # noqa: F811
    seen: list[Any],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    offers = Offers(world, "yahoo", world.key)
    offers.mark(gives=["99999"], gets=[f"{KEY_PREFIX}77777"], teamId="88")
    [offer] = offers.listed()["offers"]
    assert offer["label"] == "Team 88"
    assert offer["gives"][0]["name"] == UNKNOWN_PLAYER
    assert offer["gets"][0]["name"] == "A player Yahoo doesn't name"
    client = world.app.state.yahoo_accounts.person(world.account).client
    assert client.name_of("rb00") == f"Zzsecret {fake_yahoo.last_name('rb00')}"
    monkeypatch.setattr(client, "name_of", lambda p: "Old Guy" if p == "99999" else None)
    assert offers.listed()["offers"][0]["gives"][0]["name"] == "Old Guy"


def test_disconnecting_yahoo_removes_its_marks_and_no_others(
    world: World,  # noqa: F811
    seen: list[Any],
) -> None:
    yahoo, sleeper = (Offers(world, p, world.key) for p in ("yahoo", "sleeper"))
    yahoo.mark()
    yahoo.mark(gives=["rb01"])
    sleeper.mark()
    counts = world.app.state.account_data.counts
    assert counts(world.account)["trade-offers"] == 3
    assert world.api.delete(f"{YAHOO}/account", headers=bearer(world.key)).status_code == 200
    assert counts(world.account)["trade-offers"] == 1
    assert len(sleeper.listed()["offers"]) == 1
    connect(world.api, world.key)
    assert yahoo.listed() == {"available": True, "offers": []}


def test_marks_can_be_deleted_after_yahoo_ended_the_permission(
    world: World,  # noqa: F811
    seen: list[Any],
) -> None:
    Offers(world, "yahoo", world.key).mark()
    Offers(world, "sleeper", world.key).mark()
    world.app.state.yahoo_accounts.forget(world.account)  # what a refused renewal does
    said = world.api.get(f"{YAHOO}/account", headers=bearer(world.key)).json()
    assert (said["connected"], said["savedMarks"]) == (False, 1)
    other = world.api.get(f"{YAHOO}/account", headers=bearer(world.other)).json()
    assert other["savedMarks"] == 0
    gone = world.api.delete(f"{YAHOO}/account", headers=bearer(world.key)).json()
    assert (gone["connected"], gone["savedMarks"]) == (False, 0)
    assert world.app.state.account_data.counts(world.account)["trade-offers"] == 1


def test_a_mark_saved_while_yahoo_is_disconnected_does_not_stay(
    world: World,  # noqa: F811
    seen: list[Any],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    usual = OfferStore.mark

    def mark(store: OfferStore, *args: Any, **values: Any) -> Any:
        gone = world.api.delete(f"{YAHOO}/account", headers=bearer(world.key))
        assert gone.status_code == 200
        return usual(store, *args, **values)

    monkeypatch.setattr(OfferStore, "mark", mark)
    assert Offers(world, "yahoo", world.key).mark().status_code == 424
    assert trades_api.get_offers_of(world.app).count(f"account:{world.account}") == 0


def test_who_may_mark(world: World, seen: list[Any]) -> None:  # noqa: F811
    offers = Offers(world, "yahoo", world.key)
    offers.mark()
    [mine] = offers.listed()["offers"]
    other = Offers(world, "yahoo", world.other)  # hasn't connected Yahoo
    assert other.mark().status_code == 424
    other.undo(mine["id"])
    assert len(offers.listed()["offers"]) == 1  # not theirs to undo
    path = f"{offers.root}/trade-offers"
    assert world.api.put(path, json=_body()).status_code == 401


def test_with_the_feature_off_the_routes_are_not_there(tmp_path: Path) -> None:
    _, key = make_account(tmp_path, "jake")
    with made_up_world(fake_yahoo.FakeYahoo(), settings(tmp_path, features="")) as (_, api):
        path = f"{YAHOO}/leagues/{LEAGUE_IDS[0]}/trade-offers"
        assert api.get(f"{path}?team=1", headers=bearer(key)).status_code == 404
        assert api.put(path, json=_body(), headers=bearer(key)).status_code == 404
        assert api.delete(f"{path}/{'a' * 64}", headers=bearer(key)).status_code == 404


def test_a_file_from_before_keeps_its_marks_and_learns_the_platform(tmp_path: Path) -> None:
    key, path = DataKey("k" * 44), tmp_path / "offers.sqlite3"

    def mark(store: OfferStore, league: str, platform: str = "") -> None:
        store.mark(
            "account:1", league, team_id="2", label="", gives=["a"], gets=["b"], week=9,
            yours=1.0, theirs=0.0, status=Status.OFFERED, platform=platform,
        )  # fmt: skip

    store = OfferStore(path, key)
    mark(store, "old")
    store.close()
    db = sqlite3.connect(path)
    db.execute("ALTER TABLE offers DROP COLUMN platform")
    db.commit()
    db.close()
    for _ in range(2):  # opened twice: the column is added once
        store = OfferStore(path, key)
        assert len(store.offers("account:1", "old")) == 1
        mark(store, "new", YAHOO_MARKS)
        store.close()
    store = OfferStore(path, key)
    assert store.delete_platform("account:2", YAHOO_MARKS) == 0
    assert store.delete_platform("account:1", YAHOO_MARKS) == 1
    assert store.count("account:1") == 1
    store.close()
    keyless = OfferStore(None)
    with pytest.raises(OffersOffError):
        mark(keyless, "x")
    keyless.close()


def test_ideas_added_while_an_account_is_forgotten_do_not_stop_it() -> None:
    app = FastAPI()
    kept: OrderedDict[Any, Any] = OrderedDict()
    app.state.trade_ideas = kept

    class Sam(str):
        """Looking at this caller lets another page add an idea."""

        __hash__ = str.__hash__

        def __eq__(self, other: object) -> bool:
            kept[("page", str(len(kept)))] = []
            return str.__eq__(self, other)

    kept[(Sam("sam"), "1")] = []
    kept[("jake", "1")] = []
    assert trades_api.forget_ideas(app, "jake") == 1
    assert ("jake", "1") not in kept


def test_marks_go_first_when_yahoo_is_disconnected(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    done: list[str] = []
    ideas, marks = trades_api.forget_ideas, trades_api.forget_private_offers

    def forget_ideas(app: FastAPI, caller: str) -> int:
        done.append("ideas")
        return ideas(app, caller)

    def forget_marks(request: Request) -> None:
        done.append("marks")
        marks(request)

    monkeypatch.setattr(trades_api, "forget_ideas", forget_ideas)
    monkeypatch.setattr(trades_api, "forget_private_offers", forget_marks)
    _, key = make_account(tmp_path, "jake")
    with made_up_world(FakeYahoo(), settings(tmp_path)) as (_, api):
        connect(api, key)
        assert api.delete(f"{YAHOO}/account", headers=bearer(key)).status_code == 200
    assert done == ["marks", "ideas"]
