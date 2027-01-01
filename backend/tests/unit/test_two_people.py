"""No account sees or changes what is another's, on any route (issue #2173).

``test_route_auth.py`` asks every route without a key. This asks every route as a second
person who has an account and knows the first one's ids: her leagues, drafts and offers.
Two people, one server (:mod:`tests.two_people`): Ann has something in every store, and
every name she sent carries a word found nowhere else, so an answer to Bob must not hold
that word and must leave Ann's own answers as they were.

A new route fails :func:`test_every_route_says_what_a_second_account_gets` until it is in
one of the lists of :mod:`tests.two_people`.
"""

from __future__ import annotations

import re
from collections.abc import Iterator, Mapping
from pathlib import Path
from typing import Any

import httpx2
import pytest
from fastapi.routing import APIWebSocketRoute
from starlette.websockets import WebSocketDisconnect

from ontheclock.board.notes import NoteStore
from tests.two_people import (
    API,
    CHANNELS,
    ESPN,
    FILLED_BY,
    NOT_FILLED,
    NOT_TRIED,
    OPERATOR,
    PUBLIC_SLEEPER,
    SHARED_LEAGUE,
    TRIED,
    Ask,
    Person,
    Route,
    World,
    two_people,
)
from tests.unit.test_route_auth import concrete, every_route

OWN_PAGES = {
    route: ask
    for route, ask in TRIED.items()
    if route[0] == "GET" and not route[1].endswith("account/data")
}
"""What shows a person their own things: asked again to see whether anything changed. The
download of everything is only tried by Bob: it is slow, and holds nothing else."""
NOTHING_HERE: dict[Route, str] = {
    ("GET", f"{ESPN}/season-preview"): "is made before week 1",
    ("GET", f"{API}/keepers/espn/{{league_id}}/everyone"): "the league here keeps no players",
    ("GET", f"{API}/picks"): "needs the NFL schedule",
    ("GET", f"{API}/practice/{{draft_id}}/entry"): "her practice draft isn't entered by hand",
    ("GET", f"{API}/picks/{{season}}/{{week}}"): "needs the NFL schedule",
    ("GET", f"{API}/rewind/espn/{{league_id}}/{{season}}"): "needs Sleeper's player list",
    ("GET", f"{API}/rewind/espn/{{league_id}}/{{season}}/hindsight"): "needs Sleeper's list",
}
"""What even Ann can't see on this server, and why."""

FOR_NOBODY_ELSE = re.compile(r"\{(feed_id|draft_id|connection_id|league)\}|^/api/v1/espn/leagues/")
"""Addresses with an id of one person's own. Someone else gets a refusal there, not only
an answer without the word: many answers hold no name."""
ANSWERS_ANYONE: dict[Route, str] = {
    ("GET", f"{ESPN}/share"): "says that the caller shared nothing",
    ("GET", f"{ESPN}/past-drafts"): "tells the caller to share first, and holds no name",
    ("DELETE", f"{ESPN}/share"): "takes back nothing",
    ("DELETE", f"{ESPN}/followed/{{player_id}}"): "takes out nothing",
    **{
        ("GET", f"{ESPN}/{page}"): "says that the caller has none, or tells only of the player"
        for page in (
            "advice-record",
            "chance-line",
            "owners",
            "pickup-record",
            "players/{player_id}/seasons",
            "players/{player_id}/splits",
            "players/{player_id}/weeks/{week}/points",
        )
    },
    **{
        (method, f"{API}/{path}"): "the caller's own for that league, empty until they write it"
        for method, path in (
            ("GET", "goals/{league}"),
            ("PUT", "goals/{league}"),
            ("GET", "mate-notes/{league}"),
            ("PUT", "mate-notes/{league}/teams/{manager_id}"),
            ("GET", "plans/{league}"),
            ("PUT", "plans/{league}"),
            ("GET", "prep-done/{league}"),
            ("PUT", "prep-done/{league}"),
        )
    },
}


@pytest.fixture(scope="module")
def world(tmp_path_factory: pytest.TempPathFactory) -> Iterator[World]:
    """Ann's data is in; Bob sent nothing of his own but what these tests ask."""
    with two_people(tmp_path_factory.mktemp("two-people")) as made:
        yield made


def _name(route: Route) -> str:
    return " ".join(route)


def _area(route: Route) -> str:
    """``alerts`` of ``/api/v1/alerts/off``: one test for each, so none takes long."""
    return route[1].split("/")[3].strip("{}")


def _shown(answer: httpx2.Response) -> str:
    """An answer without what goes on by itself: how long ago something was read, when the
    person was last here, and that a draft's feed has been quiet for a while."""
    text = re.sub(r'"\w*Seconds":[\d.]+|"lastSeenAt":"[^"]*"', "", answer.text)
    text = re.sub(r'"madeAt":\s*"[^"]*"|"used": \[[^\]]*\]', "", text)
    text = re.sub(r'"stale":(true|false)|"version":\d+', "", text)
    return f"{answer.status_code} {text}"


def own_pages(world: World, who: Person) -> dict[Route, str]:
    return {route: _shown(world.ask(who, route, ask, who.ids)) for route, ask in OWN_PAGES.items()}


def changed(before: Mapping[Route, str], after: Mapping[Route, str]) -> list[str]:
    return [_name(route) for route in before if before[route] != after[route]]


def faults(world: World, asks: Mapping[Route, Ask]) -> list[str]:
    """What goes wrong when Bob asks these with Ann's ids, by route."""
    found: list[str] = []
    before = own_pages(world, world.ann)
    for route, ask in asks.items():
        answer = world.ask(world.bob, route, ask, world.ann.ids)
        if world.ann.marker in answer.text:
            found.append(f"{_name(route)} shows it")
        elif answer.status_code >= 500 or answer.status_code == 422:
            found.append(f"{_name(route)} was not really asked: {_shown(answer)[:200]}")
        elif answer.is_success and FOR_NOBODY_ELSE.search(route[1]) and route not in ANSWERS_ANYONE:
            found.append(f"{_name(route)} answers {answer.status_code}")
        if route[0] != "GET":
            after = own_pages(world, world.ann)
            found += [f"{_name(route)} changes {page}" for page in changed(before, after)]
            before = after
    return found


# ---------------------------------------------------------------------- the lists are whole


def unlisted(routes: set[Route]) -> list[str]:
    channels = {("WS", path) for path in CHANNELS}
    listed = {*TRIED, *FILLED_BY, *PUBLIC_SLEEPER, *NOT_TRIED, *channels}
    return sorted(_name(route) for route in routes - listed if OPERATOR.fullmatch(route[1]) is None)


def _routes(world: World) -> set[Route]:
    return {
        (method, path)
        for path, route in every_route(world.app)
        for method in (
            {"WS"} if isinstance(route, APIWebSocketRoute) else getattr(route, "methods", ())
        )
        if method != "HEAD"
    }


def test_every_route_says_what_a_second_account_gets(world: World) -> None:
    routes = _routes(world)
    assert unlisted(routes) == [], "put each in one of the lists of tests/two_people.py"
    lists = (TRIED, FILLED_BY, PUBLIC_SLEEPER, NOT_TRIED)
    assert [_name(r) for kind in lists for r in kind if r not in routes] == [], "no such route"
    twice = [_name(r) for r in routes if sum(r in kind for kind in lists) > 1]
    assert twice == [], "in two lists"


def test_a_route_in_no_list_fails_by_name() -> None:
    assert unlisted({("GET", f"{API}/diary"), ("GET", f"{API}/access")}) == [f"GET {API}/diary"]


def test_ann_has_something_in_every_store(world: World) -> None:
    empty = {name for name, count in world.before.items() if not count}
    assert empty == set(NOT_FILLED), "fill it in World.fill, or say in NOT_FILLED why not"


def test_ann_gets_her_own_things(world: World) -> None:
    """Without this, a refusal to everyone would pass for privacy."""
    pages = own_pages(world, world.ann)
    refused = {r: text[:200] for r, text in pages.items() if text[0] != "2"}
    assert refused.keys() == NOTHING_HERE.keys(), refused
    named = [route for route, text in pages.items() if world.ann.marker in text]
    assert len(named) >= 20, "her word is in too few answers for this file to prove much"
    assert changed(pages, own_pages(world, world.ann)) == [], "asking again must change nothing"


# ------------------------------------------------------------------------ what Bob is told


@pytest.mark.parametrize("area", sorted({_area(route) for route in TRIED}))
def test_bob_sees_and_changes_nothing_of_anns(world: World, area: str) -> None:
    asks = {route: ask for route, ask in TRIED.items() if _area(route) == area}
    assert faults(world, asks) == []


def test_a_public_sleeper_league_shows_nothing_ann_added(world: World) -> None:
    """Her offers, stars and saved name there are hers, though the league is public."""
    for route, ask in PUBLIC_SLEEPER.items():  # answers are kept for a while: hers first
        world.ask(world.ann, route, ask, world.ann.ids)
    shown = [
        _name(route)
        for route, ask in PUBLIC_SLEEPER.items()
        if world.ann.marker in world.ask(world.bob, route, ask, world.ann.ids).text
    ]
    assert shown == []


def _first_message(world: World, who: Person, path: str, own_id: str) -> str:
    address = re.sub(r"\{\w+\}", world.ann.ids[own_id], path)
    with world.api.websocket_connect(address, headers=who.headers) as socket:
        socket.send_json({"token": who.key, "top": 5})
        return str(socket.receive_json())


@pytest.mark.parametrize("path", CHANNELS)
def test_a_draft_channel_opens_for_its_own_person_only(world: World, path: str) -> None:
    assert _first_message(world, world.ann, path, CHANNELS[path])
    with pytest.raises(WebSocketDisconnect):
        _first_message(world, world.bob, path, CHANNELS[path])


def test_both_are_refused_what_is_the_operators(world: World) -> None:
    asked, let_in = 0, []
    for path, route in every_route(world.app):
        if OPERATOR.fullmatch(path) is None:
            continue
        for method in getattr(route, "methods", ()):
            for who in (world.ann, world.bob):
                answer = world.api.request(
                    method,
                    concrete(path, route),
                    json={},
                    headers=who.headers,
                    follow_redirects=False,
                )
                asked += 1
                wrong_keys = answer.status_code == 429 and "Too many wrong keys" in answer.text
                if answer.status_code not in {303, 307, 401, 403} and not wrong_keys:
                    let_in.append(f"{method} {path}: {answer.status_code} for {who.name}")
    assert asked >= 20
    assert let_in == []


# ----------------------------------------------------------------- would it notice a fault?


def test_a_store_that_mixes_up_accounts_is_caught(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    notes = {route: ask for route, ask in TRIED.items() if route[1].startswith(f"{API}/board/")}
    read, put = NoteStore.all, NoteStore.put
    ann = f"account:{world.ann.account}"

    def read_hers(store: NoteStore, account: str) -> Any:
        return read(store, ann)

    def write_hers(store: NoteStore, account: str, *rest: Any) -> Any:
        return put(store, ann, *rest)

    with monkeypatch.context() as broken:
        broken.setattr(NoteStore, "all", read_hers)
        assert f"GET {API}/board/notes shows it" in faults(world, notes)
    # Last: this really changes her note.
    monkeypatch.setattr(NoteStore, "put", write_hers)
    page = f"{API}/board/notes"
    assert f"PUT {page}/{{player_id}} changes GET {page}" in faults(world, notes)


# ------------------------------------------------------------------------- one league, two


def _each_sees_only_their_own(world: World, first: Person, second: Person) -> None:
    """First, second, first again: an answer kept for one must not go to the other."""
    before = own_pages(world, first)
    others = own_pages(world, second)
    assert changed(before, own_pages(world, first)) == []
    assert [_name(r) for r, text in before.items() if second.marker in text] == []
    assert [_name(r) for r, text in others.items() if first.marker in text] == []
    lineup = ("GET", f"{ESPN}/lineup")
    assert before[lineup][0] == others[lineup][0] == "2"
    assert before[lineup] != others[lineup], "they have different teams"


def test_two_people_in_one_league_each_see_what_they_sent(tmp_path: Path) -> None:
    with two_people(tmp_path) as world:
        hers = own_pages(world, world.ann)
        world.fill(world.bob)
        assert changed(hers, own_pages(world, world.ann)) == [], "his upload changed hers"
        _each_sees_only_their_own(world, world.ann, world.bob)
        # The other way round, in a league that he sent first and that nobody asked about.
        for who in (world.bob, world.ann):
            world.send_league(who, "22222222")
        _each_sees_only_their_own(world, world.bob, world.ann)


# ------------------------------------------------------------------------------- deletion


def _files_with(folder: Path, looked_for: list[bytes]) -> list[str]:
    return [
        str(file.relative_to(folder))
        for file in sorted(folder.rglob("*"))
        if file.is_file() and any(piece in file.read_bytes() for piece in looked_for)
    ]


def test_a_deleted_account_leaves_nothing_behind(tmp_path: Path) -> None:
    with two_people(tmp_path) as world:
        ann, bob, folder = world.ann, world.bob, world.folder
        world.fill(bob)
        his = own_pages(world, bob)
        assert len(ann.sealed) >= 10
        assert _files_with(folder, ann.sealed), "nothing was found while she has an account"
        gone = world.api.request(
            "DELETE", f"{API}/account", json={"confirm": "Ann"}, headers=ann.headers
        )
        assert gone.is_success, gone.text
        assert world.app.state.account_data.counts(ann.account) == dict.fromkeys(world.before, 0)
        assert world.ask(ann, ("GET", f"{API}/access"), Ask(), ann.ids).status_code == 401
        assert changed(his, own_pages(world, bob)) == [], "her deletion changed his"
        assert world.ask(bob, ("GET", f"{ESPN}/waivers"), Ask(), {"league_id": SHARED_LEAGUE})
    # The server has stopped, so what it wrote last is in the files too. docs/DATA_MAP.md
    # names nothing of these that outlives the account.
    assert _files_with(folder, [ann.marker.encode(), *ann.sealed]) == []
