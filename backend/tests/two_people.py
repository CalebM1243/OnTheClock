"""Two people on one server, for ``tests/unit/test_two_people.py`` (issue #2173).

:class:`World` runs the app once with everything that can be switched on, and fills each
store the way the pages and the extension do. Every name a person sends carries that
person's :func:`marker`, a word found nowhere else, so an answer that shows somebody
else's data shows it by that word.

The tables below say what is done with each route. A new route goes in one of them:

* :data:`TRIED`: what to send. The second person asks it with the first one's ids.
* :data:`PUBLIC_SLEEPER`: it shows Sleeper's public data to anyone who knows the id. It is
  asked too: the first person's own notes on that league must not be in it.
* :data:`OPERATOR`: for the operator only, so both people must be refused.
* :data:`NOT_TRIED`: why it isn't asked here, and where it is tested.
"""

from __future__ import annotations

import json
import re
from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from unittest.mock import patch

import httpx
import httpx2
import respx
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import SecretStr

from ontheclock.adapters.sleeper import whole
from ontheclock.alerts_push.store import Message
from ontheclock.api.search import PAGES
from ontheclock.main import create_app
from ontheclock.sealing import DataKey
from ontheclock.waivers import espn_whole
from tests.conftest import FakeSleeperAPI
from tests.espn_helpers import espn_league, espn_players
from tests.prediction_helpers import add_adp_season, write_sleeper_models
from tests.swap_helpers import LEAGUE as SLEEPER_LEAGUE
from tests.swap_helpers import install as install_sleeper
from tests.unit.test_alerts_webpush import AUTH, UA_PUBLIC
from tests.unit.test_route_auth import every_feature
from tests.yahoo_helpers import yahoo_league

SNAPSHOTS = Path(__file__).parent / "fixtures" / "espn" / "league" / "snapshots"
API = "/api/v1"
ESPN = f"{API}/espn/leagues/{{league_id}}"
SLEEPER = f"{API}/sleeper/leagues/{{league_id}}"
YAHOO = f"{API}/yahoo/leagues/{{league_id}}"
OPERATOR_TOKEN = "a" * 43
SLEEPER_USER = "me_user"
SHARED_LEAGUE = "11111111"
"""The ESPN league both people are in."""
YAHOO_LEAGUE_ID = "4710000062"
DRAFT_ORDER_NOTE = "sleeper:4046"
FOLLOWED_SLEEPER = "fa"
Route = tuple[str, str]


def marker(name: str) -> str:
    return f"Zq{name}xmark"


@dataclass(frozen=True)
class Ask:
    query: Mapping[str, str | int] = field(default_factory=dict)
    body: Any = None
    ids: Mapping[str, str] = field(default_factory=dict)
    """Values for the address that differ from :attr:`Person.ids`."""


NOTHING = Ask()


@dataclass
class Person:
    name: str
    account: int
    key: str
    address: str
    team: int
    """Their own team in the ESPN league."""
    ids: dict[str, str] = field(default_factory=dict)
    """A real value for each part of an address: this person's own drafts, notes, offers."""
    sealed: list[bytes] = field(default_factory=list)
    """What the server sealed while this person's data was sent, as it goes to the disk."""

    @property
    def marker(self) -> str:
        return marker(self.name)

    @property
    def headers(self) -> dict[str, str]:
        return {
            "Authorization": f"Bearer {self.key}",
            "X-Real-IP": self.address,
            "Origin": "https://example.test",
        }


# ------------------------------------------------------------------------- what is asked

_TEAM = {"team": "{team}"}
_OFFER = {
    "teamId": "2",
    "label": "a rival",
    "gives": ["3117251"],
    "gets": ["16800"],
    "week": 15,
    "yourWeekly": 1.0,
    "theirWeekly": 1.0,
    "status": "offered",
}
_PHONE = "https://fcm.googleapis.com/fcm/send/phone-"


def _phone(name: str) -> dict[str, Any]:
    return {"endpoint": _PHONE + name, "keys": {"p256dh": UA_PUBLIC, "auth": AUTH}}


TRIED: dict[Route, Ask] = {
    ("GET", f"{API}/access"): NOTHING,
    ("GET", f"{API}/account"): NOTHING,
    ("GET", f"{API}/account/league"): NOTHING,
    ("PUT", f"{API}/account/league"): Ask(
        body={"platform": "espn", "leagueId": "999", "username": None}
    ),
    ("GET", f"{API}/account/draft-reading"): NOTHING,
    ("GET", f"{API}/account/connections"): NOTHING,
    ("DELETE", f"{API}/account/connections/{{connection_id}}"): NOTHING,
    ("GET", f"{API}/alerts"): NOTHING,
    ("GET", f"{API}/alerts/messages"): NOTHING,
    ("DELETE", f"{API}/alerts/messages"): NOTHING,
    ("POST", f"{API}/alerts/all"): Ask(body={"on": False}),
    ("POST", f"{API}/alerts/drafts"): Ask(body={"on": False}),
    ("POST", f"{API}/alerts/kinds"): Ask(body={"kind": "waivers", "on": False}),
    ("POST", f"{API}/alerts/leagues"): Ask(
        body={"platform": "espn", "leagueId": SHARED_LEAGUE, "on": False}
    ),
    ("POST", f"{API}/alerts/leagues/leave"): Ask(
        body={"platform": "espn", "leagueId": SHARED_LEAGUE, "out": True}
    ),
    ("POST", f"{API}/alerts/devices/check"): Ask(body={"endpoint": _PHONE + "Ann"}),
    ("POST", f"{API}/alerts/devices/remove"): Ask(body={"endpoint": _PHONE + "Ann"}),
    ("POST", f"{API}/alerts/off"): NOTHING,
    ("GET", f"{API}/board/notes"): NOTHING,
    ("PUT", f"{API}/board/notes/{{player_id}}"): Ask(
        body={"tag": "avoid", "note": "not yours"}, ids={"player_id": DRAFT_ORDER_NOTE}
    ),
    ("DELETE", f"{API}/board/notes/{{player_id}}"): Ask(ids={"player_id": DRAFT_ORDER_NOTE}),
    ("GET", f"{API}/board/notes/order"): NOTHING,
    ("PUT", f"{API}/board/notes/order"): Ask(body={"players": []}),
    ("GET", f"{API}/imports"): NOTHING,
    ("DELETE", f"{API}/imports/{{league}}"): NOTHING,
    ("GET", f"{API}/problems/mine"): NOTHING,
    ("GET", f"{API}/espn/leagues"): NOTHING,
    ("GET", f"{API}/espn/feeds/mine"): NOTHING,
    ("GET", f"{API}/espn/feeds/{{feed_id}}/live"): NOTHING,
    ("PUT", f"{API}/espn/feeds/{{feed_id}}/presence"): Ask(
        query={"slot": 2}, body={"presence": "present"}
    ),
    ("POST", f"{API}/espn/feeds/{{feed_id}}/frames"): Ask(
        body={"writeKey": "a guess", "lines": []}
    ),
    ("POST", f"{API}/espn/feeds/{{feed_id}}/goodbye"): Ask(body={"writeKey": "a guess"}),
    ("GET", f"{API}/yahoo/feeds/mine"): NOTHING,
    ("GET", f"{API}/yahoo/feeds/{{feed_id}}/live"): Ask(ids={"feed_id": "{yahoo_feed}"}),
    ("PUT", f"{API}/yahoo/feeds/{{feed_id}}/presence"): Ask(
        query={"slot": 2}, body={"presence": "present"}, ids={"feed_id": "{yahoo_feed}"}
    ),
    ("POST", f"{API}/yahoo/feeds/{{feed_id}}/frames"): Ask(
        body={"writeKey": "a guess", "lines": []}, ids={"feed_id": "{yahoo_feed}"}
    ),
    ("POST", f"{API}/yahoo/feeds/{{feed_id}}/goodbye"): Ask(
        body={"writeKey": "a guess"}, ids={"feed_id": "{yahoo_feed}"}
    ),
    ("GET", f"{API}/practice/espn-leagues"): NOTHING,
    ("GET", f"{API}/practice/{{draft_id}}"): NOTHING,
    ("GET", f"{API}/practice/{{draft_id}}/players"): NOTHING,
    ("POST", f"{API}/practice/{{draft_id}}/pick"): Ask(body={"playerId": "4046"}),
    ("POST", f"{API}/practice/{{draft_id}}/nominate"): Ask(body={"playerId": "4046", "maxBid": 1}),
    ("POST", f"{API}/practice/{{draft_id}}/bid"): Ask(body={"maxBid": 1}),
    ("POST", f"{API}/practice/{{draft_id}}/undo"): NOTHING,
    ("DELETE", f"{API}/practice/{{draft_id}}"): NOTHING,
    ("DELETE", f"{API}/practice/by-hand"): NOTHING,
    **{
        ("GET", f"{ESPN}/{page}"): Ask(query=query)
        for page, query in {
            "waivers": {},
            "lineup": {},
            "lineup/matchup": {},
            "weeks-ahead": {},
            "free": {},
            "players": {},
            "rules": {},
            "strengths": {},
            "power": {},
            "playoff-odds": {},
            "history": {},
            "rivalries": {},
            "scouting": {},
            "transactions": {},
            "draft-report": {},
            "story": {},
            "share": {},
            "trade-league": {},
            "drops": {"add": "{free}"},
            "swap": {"add": "{free}"},
            "player": {"name": "{free_name}"},
            "players/{player_id}": {},
            "followed": {},
        }.items()
    },
    ("POST", f"{ESPN}/trade-ideas"): Ask(body=_TEAM),
    ("POST", f"{ESPN}/trade-analysis"): Ask(
        body={"teamA": "1", "teamB": "2", "aGives": ["3117251"], "bGives": ["{theirs}"]}
    ),
    ("PUT", f"{ESPN}/followed/{{player_id}}"): NOTHING,
    ("DELETE", f"{ESPN}/followed/{{player_id}}"): NOTHING,
    ("DELETE", f"{ESPN}/share"): NOTHING,
    ("GET", f"{SLEEPER}/followed"): Ask(query={"user": SLEEPER_USER}),
    ("PUT", f"{SLEEPER}/followed/{{player_id}}"): Ask(
        query={"user": SLEEPER_USER}, ids={"player_id": "fb"}
    ),
    ("DELETE", f"{SLEEPER}/followed/{{player_id}}"): Ask(ids={"player_id": FOLLOWED_SLEEPER}),
    ("GET", f"{API}/{{platform}}/leagues/{{league_id}}/trade-offers"): Ask(query=_TEAM),
    ("PUT", f"{API}/{{platform}}/leagues/{{league_id}}/trade-offers"): Ask(
        body={**_OFFER, "status": "refused"}
    ),
    ("DELETE", f"{API}/{{platform}}/leagues/{{league_id}}/trade-offers/{{idea}}"): NOTHING,
    ("GET", f"{API}/yahoo/account"): NOTHING,
    ("DELETE", f"{API}/yahoo/account"): NOTHING,
}
"""Filling the stores (:meth:`World.fill`) asks the uploads and the other ``POST`` routes;
those that only add something are in :data:`FILLED_BY`."""

FILLED_BY: frozenset[Route] = frozenset(
    {
        ("POST", f"{API}/alerts/devices"),
        ("POST", f"{API}/espn/feeds"),
        ("POST", f"{API}/yahoo/feeds"),
        ("POST", f"{API}/practice"),
        ("POST", f"{API}/problems"),
        ("POST", f"{ESPN}/waivers"),
        ("POST", f"{ESPN}/transactions"),
        ("POST", f"{ESPN}/rivalries"),
        ("POST", f"{ESPN}/scouting"),
        ("POST", f"{ESPN}/practice"),
        ("POST", f"{ESPN}/share"),
    }
)
"""Both people send these for one league, each with their own names in it."""

_USER = {"user": SLEEPER_USER}
PUBLIC_SLEEPER: dict[Route, Ask] = {
    **{
        ("GET", f"{SLEEPER}/{page}"): Ask(query=query)
        for page, query in {
            "waivers": _USER,
            "lineup": _USER,
            "lineup/matchup": _USER,
            "weeks-ahead": _USER,
            "free": _USER,
            "players": _USER,
            "last-week": _USER,
            "dynasty-roster": _USER,
            "rules": {},
            "strengths": {},
            "power": {},
            "playoff-odds": {},
            "history": {},
            "rivalries": {},
            "scouting": {},
            "transactions": {},
            "draft": {},
            "draft-report": {},
            "story": {},
            "format": {},
            "pictures": {},
            "teams": {},
            "trade-league": {},
            "drops": {**_USER, "add": FOLLOWED_SLEEPER},
            "swap": {**_USER, "add": FOLLOWED_SLEEPER},
            "player": {**_USER, "name": "Fay Free"},
            "players/{player_id}": _USER,
        }.items()
    },
    ("POST", f"{SLEEPER}/trade-ideas"): Ask(body={"team": "1"}),
    ("POST", f"{SLEEPER}/trade-analysis"): Ask(
        body={"teamA": "1", "teamB": "2", "aGives": ["r1"], "bGives": ["theirs"]}
    ),
    ("GET", f"{API}/sleeper/users/{{username}}/leagues"): NOTHING,
    ("GET", f"{API}/practice/leagues/{{league_id}}"): NOTHING,
    ("GET", f"{API}/keepers/sleeper/{{league_id}}"): Ask(query=_USER),
}

CHANNELS: dict[str, str] = {
    f"{API}/espn/feeds/{{feed_id}}/channel": "feed_id",
    f"{API}/yahoo/feeds/{{feed_id}}/channel": "yahoo_feed",
    f"{API}/practice/drafts/{{draft_id}}/channel": "draft_id",
}
"""Live channels of one person's draft, with the name of its id in :attr:`Person.ids`."""

OPERATOR = re.compile(rf"(/admin|{API}/admin)(/.*)?")
"""Every address under these two is for the operator."""

_ELSEWHERE = "tests/unit/"
NOT_TRIED: dict[Route, str] = {
    ("DELETE", f"{API}/account"): "it has no id to give: the last test here deletes with it",
    ("POST", f"{API}/alerts/test"): "sends a message to a phone: test_alerts_api.py",
    ("POST", f"{API}/usage/shared"): "only adds one to a total that names nobody",
    ("POST", f"{API}/yahoo/account/connect"): "goes to Yahoo to sign in: test_yahoo_accounts.py",
    ("GET", "/auth/yahoo/callback"): "Yahoo's answer to a sign-in: test_yahoo_accounts.py",
    ("GET", f"{API}/yahoo/leagues"): "read from Yahoo with the person's own sign-in: "
    "test_yahoo_season_api.py",
    **{
        (method, f"{YAHOO}/{page}"): "read from Yahoo with the person's own sign-in: "
        "test_yahoo_season_api.py and test_yahoo_offers.py"
        for method, pages in {
            "GET": (
                "draft-report format keepers last-week lineup lineup/matchup playoff-odds power "
                "rivalries scouting setup story trade-league trade-offers transactions waivers"
            ),
            "POST": "trade-analysis trade-ideas",
            "PUT": "trade-offers",
            "DELETE": "trade-offers/{idea}",
        }.items()
        for page in pages.split()
    },
    **{
        (method, f"{API}/{path}"): "answers from what is sent or from our own numbers, and "
        "keeps nothing"
        for method, path in (
            ("GET", "board"),
            ("POST", "keepers"),
            ("GET", "keepers/players"),
            ("POST", "sheet"),
            ("POST", "dynasty/trade-check"),
            ("GET", "dynasty/trade-values"),
            ("GET", "dynasty/values/{player_id}/history"),
            ("GET", "nfl/games"),
            ("GET", "stats"),
            ("GET", "strategies"),
            ("GET", "handcuffs"),
            ("GET", "problems/about"),
            ("POST", "page-errors"),
            ("GET", "try"),
            ("GET", "try/{pack}/{path}"),
        )
    },
    **{
        (method, f"{API}/{path}"): "starts another practice draft of the caller's own: "
        "test_api_practice_from_draft.py and test_api_practice_from_try.py"
        for method, path in (("POST", "practice/from-draft"), ("POST", "practice/from-try"))
    },
    **{
        (method, f"{API}/sleeper/drafts/{{draft_id}}{page}"): "a Sleeper draft is public; what "
        "an account says about it is its own: test_marks_per_account.py"
        for method, pages in {
            "GET": "/advice /availability /block /context /find /live /picks /report /sheet",
            "POST": "/feed",
            "PUT": "/presence",
        }.items()
        for page in pages.split()
    },
    ("WS", f"{API}/sleeper/drafts/{{draft_id}}/channel"): "a Sleeper draft is public, as above",
    **{
        ("GET", f"{API}/rewind{path}"): "needs a past season's files: test_rewind_api.py asks "
        "it as two accounts"
        for path in ("", "/sleeper/drafts", "/{platform}/{draft_id}")
    },
    **{
        (method, path): "a browser's own sign-in: test_signin.py"
        for method, path in (
            ("GET", "/auth/google/start"),
            ("GET", "/auth/google/callback"),
            ("GET", "/auth/me"),
            ("POST", "/auth/signout"),
            ("POST", "/auth/signout-others"),
            ("POST", "/auth/extension/token"),
        )
    },
    **{
        (method, path): "the connector's sign-in, with a second account: test_connector.py"
        for method, path in (
            ("GET", "/oauth/authorize"),
            ("GET", "/oauth/continue"),
            ("POST", "/oauth/consent"),
            ("POST", "/oauth/token"),
            ("POST", "/oauth/revoke"),
            ("GET", "/oauth/connections"),
            ("POST", "/oauth/disconnect"),
        )
    },
    **{
        ("GET", path): "a public file or page with no person in it"
        for path in (
            "/",
            "/robots.txt",
            "/sitemap.xml",
            "/healthz",
            "/favicon.ico",
            *(page.path for page in PAGES),
            "/.well-known/oauth-protected-resource",
            "/.well-known/oauth-protected-resource/mcp",
            "/.well-known/oauth-authorization-server",
        )
    },
}

NOT_FILLED: dict[str, str] = {
    "draft-rewinds": "needs a past season's files: test_rewind_api.py",
    "week-recaps": "a recap costs money to write, so it is off: test_story_writer.py",
}
"""Holders of ``account_data.py`` that stay empty here, and where they are tested."""


# ------------------------------------------------------------------------------ the server


def _snapshot(name: str, person: Person) -> Any:
    """What the extension sends of a real league, with this person's word in every team's
    and the league's name, read while their own team is open."""
    text = (SNAPSHOTS / f"{name}.json").read_text("utf-8")
    text = re.sub(r'"Team (\d+)"', rf'"{person.marker} \1"', text)
    made = json.loads(text.replace('"Test League"', f'"{person.marker} League"'))
    return {**made, **{k: person.team for k in ("teamId", "myTeam") if k in made}}


class World:
    def __init__(self, app: FastAPI, api: TestClient, folder: Path) -> None:
        self.app = app
        self.api = api
        self.folder = folder
        """Everything the server keeps on its disk."""
        self.ann = self._person("Ann", "10.1.0.1", 4)
        self.bob = self._person("Bob", "10.2.0.1", 5)
        self.before: dict[str, int] = {}
        """What each holder kept for Ann once her data was in."""

    def _person(self, name: str, address: str, team: int) -> Person:
        made = self.api.post(
            f"{API}/admin/accounts",
            json={"name": name},
            headers={"Authorization": f"Bearer {OPERATOR_TOKEN}"},
        )
        assert made.status_code == 201, made.text
        account = self.app.state.accounts.get(name)
        return Person(name, account.id, made.json()["key"], address, team)

    # ------------------------------------------------------------------------ asking

    def ask(self, who: Person, route: Route, ask: Ask, ids: Mapping[str, str]) -> httpx2.Response:
        """``route`` as ``who``, with the parts of its address from ``ids``."""
        method, path = route
        on_sleeper = "/sleeper/" in path or path == f"{API}/practice/leagues/{{league_id}}"
        league = {"league_id": SLEEPER_LEAGUE} if on_sleeper else {}
        known = {**ids, **league, **ask.ids}
        body = None if ask.body is None else json.loads(fill_in(json.dumps(ask.body), known))
        return self.api.request(
            method,
            fill_in(path, known),
            params={k: fill_in(str(v), known) for k, v in ask.query.items()},
            json=body,
            headers=who.headers,
        )

    # ----------------------------------------------------------------------- filling

    def send(self, who: Person, method: str, path: str, body: Any = None, **query: Any) -> Any:
        answer = self.api.request(
            method, API + path, json=body, params=query or None, headers=who.headers
        )
        assert answer.is_success, f"{method} {path}: {answer.status_code} {answer.text[:400]}"
        return answer.json() if answer.content else None

    @contextmanager
    def _noting_what_is_sealed(self, who: Person) -> Iterator[None]:
        """Keep every sealed text and file made meanwhile: the word itself can't be looked
        for in a sealed file."""
        text, data = DataKey.seal, DataKey.seal_bytes

        def seal(self: DataKey, plain: str, context: str) -> str:
            made = text(self, plain, context)
            who.sealed.append(made.encode())
            return made

        def seal_bytes(self: DataKey, plain: bytes, context: str) -> bytes:
            made = data(self, plain, context)
            who.sealed.append(made)
            return made

        DataKey.seal, DataKey.seal_bytes = seal, seal_bytes  # type: ignore[method-assign]
        try:
            yield
        finally:
            DataKey.seal, DataKey.seal_bytes = text, data  # type: ignore[method-assign]

    def fill(self, who: Person, league: str = SHARED_LEAGUE) -> None:
        """Something in every store, sent as the pages and the extension send it."""
        with self._noting_what_is_sealed(who):
            self.send_league(who, league)
            self._drafts(who)
            self._own_choices(who)
            self._signed_in_elsewhere(who)

    def send_league(self, who: Person, league: str) -> None:
        path = f"/espn/leagues/{league}"
        waivers = _snapshot("waivers", who)
        self.send(who, "POST", f"{path}/waivers", waivers)
        self.send(who, "POST", f"{path}/transactions", _snapshot("history", who))
        self.send(who, "POST", f"{path}/rivalries", _snapshot("rivalries", who))
        scouting = _snapshot("scouting", who)
        self.send(who, "POST", f"{path}/scouting", scouting)
        self.send(who, "POST", f"{path}/share", {"season": 2026, "seasons": scouting["seasons"]})
        owned = {p for team in waivers["teams"] for p in team["players"]}
        free = next(p for p in waivers["players"] if p["id"] not in owned)
        practice = espn_league()
        practice["settings"]["name"] = f"{who.marker} League"
        self.send(
            who,
            "POST",
            f"{path}/practice",
            {"season": 2027, "teamId": practice["teams"][0]["id"], "league": practice},
        )
        who.ids |= {
            "platform": "espn",
            "league_id": league,
            "player_id": str(free["id"]),
            "free": str(free["id"]),
            "free_name": free["fullName"],
            "team": str(who.team),
            "theirs": str(waivers["teams"][1]["players"][0]),
            "username": SLEEPER_USER,
            "league": self.send(who, "GET", "/imports")[0]["league"],
        }
        self.send(who, "PUT", f"{path}/followed/{free['id']}")
        offer = {**_OFFER, "label": f"{who.marker} rivals"}
        self.send(who, "PUT", f"{path}/trade-offers", offer)
        self.send(who, "PUT", f"/sleeper/leagues/{SLEEPER_LEAGUE}/trade-offers", {
            **offer, "teamId": "2", "gives": ["r1"], "gets": ["theirs"]
        })  # fmt: skip
        self.send(
            who,
            "PUT",
            f"/sleeper/leagues/{SLEEPER_LEAGUE}/followed/{FOLLOWED_SLEEPER}",
            user=SLEEPER_USER,
        )
        kept = self.send(who, "GET", f"{path}/trade-offers", team=str(who.team))
        who.ids["idea"] = kept["offers"][0]["id"]

    def _drafts(self, who: Person) -> None:
        room = espn_league()
        for team in room["teams"]:
            team["name"] = f"{who.marker} {team['id']}"
        started = self.send(who, "POST", "/espn/feeds", {
            "leagueId": "424242", "season": "2027", "league": room, "players": espn_players()
        })  # fmt: skip
        feed, context = started["feedId"], started["context"]
        who.ids["feed_id"] = feed
        lines = ["STATE 1", f"SELECTED {context['slotToManagerId']['1']} 4429795 20"]
        self.send(who, "POST", f"/espn/feeds/{feed}/frames",
                  {"writeKey": started["writeKey"], "lines": lines})  # fmt: skip
        self.send(who, "PUT", f"/espn/feeds/{feed}/presence", {"presence": "autopick"}, slot=2)
        yahoo = yahoo_league(draft_positions={n: n for n in range(1, 13)})
        for team in yahoo["teams"]:
            team["name"] = f"{who.marker} {team['team_id']}"
        begun = self.send(who, "POST", "/yahoo/feeds",
                          {"leagueId": "424242", "season": "2027", "league": yahoo})  # fmt: skip
        who.ids["yahoo_feed"] = begun["feedId"]
        who.ids["draft_id"] = self.send(who, "POST", "/practice", {"teams": 8, "slot": 3})[
            "draftId"
        ]

    def _own_choices(self, who: Person) -> None:
        note = {"tag": "target", "note": f"{who.marker} note"}
        self.send(who, "PUT", f"/board/notes/{DRAFT_ORDER_NOTE}", note)
        self.send(who, "PUT", "/board/notes/order", {"players": [DRAFT_ORDER_NOTE]})
        self.send(who, "PUT", "/account/league", {
            "platform": "sleeper", "leagueId": SLEEPER_LEAGUE, "username": who.marker
        })  # fmt: skip
        self.send(who, "POST", "/alerts/devices", _phone(who.name))
        self.send(who, "POST", "/alerts/leagues", {
            "platform": "sleeper", "leagueId": SLEEPER_LEAGUE, "username": who.marker, "on": True
        })  # fmt: skip
        self.send(who, "POST", "/problems", {
            "kind": "wrong", "text": f"{who.marker} report", "from": "league-waivers",
            "mayEmail": False, "version": "3f2a91c", "browser": "Chrome", "browserVersion": 143,
            "system": "Windows", "width": 1366, "height": 768,
        })  # fmt: skip
        # What the alerts said is kept by the loop that sends them, not by a route.
        self.app.state.alerts_store.keep_message(
            who.account, Message("t", f"{who.marker} lineup", f"{who.marker} plays")
        )

    def _signed_in_elsewhere(self, who: Person) -> None:
        """Yahoo and Claude: both sign-ins go through another site (test_yahoo_accounts.py,
        test_connector.py), so what they leave is put in as they would."""
        connector = self.app.state.connector_store
        connector.start(who.account, "client", f"{who.marker} app", "https://x.test/mcp", "read")
        connector.set_sleeper(who.account, who.marker)
        who.ids["connection_id"] = str(connector.connections_of(who.account)[0].id)
        self.app.state.yahoo_store.connect(
            who.account, f"{who.marker} token", datetime.now(UTC).timestamp()
        )


def fill_in(text: str, known: Mapping[str, str]) -> str:
    for _ in range(2):  # an id may itself name another one
        text = re.sub(r"\{(\w+)\}", lambda m: known.get(m[1], m[0]), text)
    return text


@contextmanager
def two_people(tmp_path: Path) -> Iterator[World]:
    """The app, running, with Ann's data in it and Bob's account still empty."""
    folder = tmp_path / "data"
    folder.mkdir()
    models = write_sleeper_models(folder.with_name("sleeper-models"))
    add_adp_season(models, "2027/ppr")
    exclusions = folder / "exclusions"
    exclusions.write_text("")
    settings = every_feature(folder).model_copy(
        update={
            "api_token": None,
            "models_dir": models,
            "prediction_runs": 100,
            "api_requests_per_minute": 1_000_000,
            "profile_exclusions_file": exclusions,
            "yahoo_client_id": "client",
            "yahoo_client_secret": SecretStr("client-secret"),
            "features": "yahoo_leagues=all",
        }
    )
    kept = (
        espn_whole.MIN_TEAMS,
        whole.MIN_PROJECTED,
        whole.MIN_INJURED,
    )
    espn_whole.MIN_TEAMS, whole.MIN_PROJECTED, whole.MIN_INJURED = 99, 0, 0
    try:
        with (
            patch("ontheclock.main.current_draft_season", lambda: "2027"),
            respx.mock(assert_all_called=False) as router,
        ):
            fake = FakeSleeperAPI(router)
            install_sleeper(fake)
            # Every other site answers that it has nothing. Last: respx asks in order.
            router.route().mock(return_value=httpx.Response(404))
            app = create_app(settings)
            with TestClient(app) as api:
                world = World(app, api, folder)
                world.fill(world.ann)
                world.before = app.state.account_data.counts(world.ann.account)
                yield world
    finally:
        (
            espn_whole.MIN_TEAMS,
            whole.MIN_PROJECTED,
            whole.MIN_INJURED,
        ) = kept
