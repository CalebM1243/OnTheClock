"""What the server counts (#1157): every route is on a list, and only a signed-in person's
own answered requests, channels and sign-ins are noted."""

from __future__ import annotations

import asyncio
import logging
import sqlite3
from collections.abc import Iterator
from contextlib import closing
from pathlib import Path
from typing import Any

import pytest
from fastapi import FastAPI, HTTPException
from fastapi.routing import APIRoute
from fastapi.testclient import TestClient
from httpx2 import Response

from ontheclock.accounts import AccountStore
from ontheclock.api import usage as api_usage
from ontheclock.api.security import CONNECTOR_SCOPE_KEY, Caller, ConnectorGrant
from ontheclock.damaged import DataHealth
from ontheclock.main import create_app
from ontheclock.signin import SignIn
from ontheclock.usage.features import (
    NOT_COUNTED_UNDER,
    PLATFORMS,
    Feature,
    counts_as,
    features_of,
    mark_of,
)
from tests.conftest import FakeSleeperAPI
from tests.unit.test_route_auth import every_feature, every_route
from tests.unit.test_signin import (
    ADMIN_EMAIL,
    EXT_REDIRECT,
    FRIEND,
    ORIGIN,
    Clock,
    FakeGoogle,
    browser_sign_in,
    settings,
)

# ------------------------------------------------------------------ the lists


def _api_routes(tmp_path: Path) -> dict[tuple[str, str], APIRoute]:
    app = create_app(every_feature(tmp_path))
    with TestClient(app):
        return {
            (method, path): route
            for path, route in every_route(app)
            if isinstance(route, APIRoute) and path.startswith("/api/")
            for method in set(route.methods or ()) - {"HEAD"}
        }


@pytest.mark.rule
def test_every_api_route_is_counted_or_says_why_not(tmp_path: Path) -> None:
    unmarked = sorted(
        key
        for key, route in _api_routes(tmp_path).items()
        if mark_of(route.endpoint) is None and not key[1].startswith(tuple(NOT_COUNTED_UNDER))
    )
    assert unmarked == [], "put @counts_as or @not_counted (usage/features.py) on its function"


def test_every_part_has_a_route_that_marks_it(tmp_path: Path) -> None:
    marked = {mark_of(route.endpoint) for route in _api_routes(tmp_path).values()}
    unused = set(Feature) - set(PLATFORMS.values()) - {Feature.CLAUDE_CONNECTOR} - marked
    assert not unused


def test_a_route_counts_its_part_and_its_platform(tmp_path: Path) -> None:
    routes = _api_routes(tmp_path)

    def counted(method: str, path: str, platform: str | None = None) -> Feature:
        return features_of(routes[method, path].endpoint, path, platform)

    lineup = "/api/v1/espn/leagues/{league_id}/lineup"
    assert counted("GET", lineup) == Feature.LINEUP | Feature.ESPN
    offers = "/api/v1/{platform}/leagues/{league_id}/trade-offers"
    assert counted("GET", offers, "sleeper") == Feature.TRADES | Feature.SLEEPER
    assert counted("GET", offers, "nonsense") == Feature.TRADES
    assert counted("GET", "/api/v1/dynasty/trade-values") == Feature.DYNASTY
    assert counted("POST", "/api/v1/espn/leagues/{league_id}/waivers") == Feature(0)


# ----------------------------------------------------------------- requests


def path_of(tmp_path: Path) -> Path:
    return tmp_path / "usage.sqlite3"


def marked(app: Any) -> dict[int, Feature]:
    """Write what waits, then read the file: account -> parts used."""
    store = app.state.usage
    store.flush(lambda account_id: app.state.accounts.account_by_id(account_id) is not None)
    with closing(sqlite3.connect(store.path)) as db:
        return {
            who: Feature(bits) for who, bits in db.execute("SELECT account_id, features FROM marks")
        }


@pytest.fixture
def server(tmp_path: Path) -> Iterator[tuple[FastAPI, TestClient, dict[str, str], dict[str, int]]]:
    """A server with two ordinary accounts and the operator's, and a shared token."""
    with AccountStore(tmp_path / "accounts.sqlite3") as accounts:
        keys = {name: accounts.create(name)[1] for name in ("jake", "sam")}
        owner = accounts.account_for_google("sub-boss", ADMIN_EMAIL)
        keys["owner"] = accounts.rotate(owner.name)[1]
        ids = {name: accounts.get(name).id for name in ("jake", "sam")}
    app = create_app(settings(tmp_path, api_token="s3cret-token"))
    with TestClient(app, base_url=ORIGIN) as client:
        yield app, client, keys, ids


def auth(key: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {key}"}


def test_an_answered_request_marks_its_account(
    server: tuple[FastAPI, TestClient, dict[str, str], dict[str, int]],
) -> None:
    app, client, keys, ids = server
    assert client.get("/api/v1/board/notes", headers=auth(keys["jake"])).status_code == 200
    assert client.get("/api/v1/dynasty/trade-values?format=1qb", headers=auth(keys["sam"]))
    seen = marked(app)
    assert seen[ids["jake"]] == Feature.PREP_BOARD
    assert set(seen) <= {ids["jake"], ids["sam"]}


def test_the_owner_the_shared_token_no_key_and_uncounted_routes_leave_nothing(
    server: tuple[FastAPI, TestClient, dict[str, str], dict[str, int]],
) -> None:
    app, client, keys, _ = server
    for headers in (auth(keys["owner"]), auth("s3cret-token")):
        assert client.get("/api/v1/board/notes", headers=headers).status_code == 200
    assert client.get("/api/v1/board/notes").status_code == 401
    assert client.get("/api/v1/access", headers=auth(keys["jake"])).status_code == 200
    assert client.get("/api/v1/espn/leagues", headers=auth(keys["jake"])).status_code == 200
    assert marked(app) == {}


@pytest.mark.parametrize("status", [200, 201, 204, 401, 404, 409, 429, 500, 503])
def test_only_a_2xx_answer_counts(status: int) -> None:
    noted: list[Feature] = []

    class Store:
        def mark(self, _: int, features: Feature) -> None:
            noted.append(features)

    class Account:
        id = 7
        email = FRIEND

    app = FastAPI()
    app.add_middleware(api_usage.CountUse)
    app.state.usage = Store()
    app.state.settings = type("S", (), {"admin_email_set": frozenset()})()

    @app.get("/api/v1/sleeper/leagues/{league_id}/lineup", status_code=status)
    @counts_as(Feature.LINEUP)
    def lineup(league_id: str) -> None:
        if status >= 400:
            raise HTTPException(status_code=status)

    @app.middleware("http")
    async def as_an_account(request: Any, call_next: Any) -> Any:
        request.state.caller = Caller("account:7", Account())  # type: ignore[arg-type]
        return await call_next(request)

    TestClient(app, raise_server_exceptions=False).get("/api/v1/sleeper/leagues/1/lineup")
    assert noted == ([Feature.LINEUP | Feature.SLEEPER] if status < 300 else [])


def test_counting_that_breaks_does_not_break_the_answer(
    server: tuple[FastAPI, TestClient, dict[str, str], dict[str, int]],
    caplog: pytest.LogCaptureFixture,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    app, client, keys, _ = server

    def broken(*_: object) -> None:
        raise OSError("disk")

    monkeypatch.setattr(app.state.usage, "mark", broken)
    api_usage._warned.clear()
    caplog.set_level(logging.ERROR, logger="ontheclock.api.usage")
    for _ in range(3):
        assert client.get("/api/v1/board/notes", headers=auth(keys["jake"])).status_code == 200
    assert len([r for r in caplog.records if r.name == "ontheclock.api.usage"]) == 1


def test_every_kind_of_live_channel_is_watched(tmp_path: Path) -> None:
    app = create_app(settings(tmp_path))
    with TestClient(app, base_url=ORIGIN):
        state = app.state
        for channels in (
            state.live_channels,
            state.espn_channels,
            state.yahoo_channels,
            state.practice_channels,
        ):
            assert channels.on_watch is not None


def test_a_live_draft_channel_marks_who_is_let_in(
    tmp_path: Path, fake_sleeper: FakeSleeperAPI
) -> None:
    fake_sleeper.load_scenario("league_snake_3rr")
    with AccountStore(tmp_path / "accounts.sqlite3") as accounts:
        key = accounts.create("jake")[1]
    app = create_app(settings(tmp_path))
    with TestClient(app, base_url=ORIGIN) as client:
        url = "/api/v1/sleeper/drafts/1180000000000000101/channel"
        with client.websocket_connect(url) as socket:
            socket.send_json({"token": key})
            socket.receive_json()
        assert list(marked(app).values()) == [Feature.LIVE_DRAFT | Feature.SLEEPER]


def test_a_connector_call_counts_as_the_connector_only() -> None:
    noted: list[Feature] = []

    class Store:
        def mark(self, _: int, features: Feature) -> None:
            noted.append(features)

    class Account:
        id = 7
        email = FRIEND

    app = type("A", (), {})()
    app.state = type("T", (), {})()
    app.state.usage = Store()
    app.state.settings = type("S", (), {"admin_email_set": frozenset()})()
    grant = ConnectorGrant(Caller("account:7", Account()))  # type: ignore[arg-type]
    api_usage._note_request({"app": app, CONNECTOR_SCOPE_KEY: grant})
    assert noted == [Feature.CLAUDE_CONNECTOR]


# -------------------------------------------------------- the file and accounts


def test_the_file_holds_no_name_email_or_time_of_day(
    server: tuple[FastAPI, TestClient, dict[str, str], dict[str, int]],
) -> None:
    app, client, keys, _ = server
    assert client.get("/api/v1/board/notes", headers=auth(keys["jake"])).status_code == 200
    marked(app)
    with closing(sqlite3.connect(app.state.usage.path)) as db:
        dump = "\n".join(db.iterdump())
    assert "jake" not in dump
    assert "@" not in dump
    assert ":" not in "".join(line for line in dump.splitlines() if line.startswith("INSERT"))


def test_deleting_an_account_leaves_no_row_of_it(
    server: tuple[FastAPI, TestClient, dict[str, str], dict[str, int]],
) -> None:
    app, client, keys, ids = server
    for name in ("jake", "sam"):
        assert client.get("/api/v1/board/notes", headers=auth(keys[name])).status_code == 200
    assert ids["jake"] in marked(app)
    client.get("/api/v1/board/notes", headers=auth(keys["jake"]))  # one still in memory
    kept = client.get("/api/v1/account", headers=auth(keys["jake"])).json()["kept"]
    assert {
        "what": "Days you used the app in the last 35 days, and which parts",
        "count": 1,
    } in kept
    done = client.request(
        "DELETE", "/api/v1/account", headers=auth(keys["jake"]), json={"confirm": "jake"}
    )
    assert done.status_code == 200
    assert set(marked(app)) == {ids["sam"]}


def test_the_operators_delete_drops_the_days_too(tmp_path: Path) -> None:
    with AccountStore(tmp_path / "accounts.sqlite3") as accounts:
        key = accounts.create("jake")[1]
    app = create_app(settings(tmp_path, admin_token="a" * 43))
    with TestClient(app, base_url=ORIGIN) as client:
        assert client.get("/api/v1/board/notes", headers=auth(key)).status_code == 200
        assert marked(app)
        gone = client.delete("/api/v1/admin/accounts/jake", headers=auth("a" * 43))
        assert gone.status_code < 300
        assert marked(app) == {}


def test_what_waits_is_written_at_shutdown(tmp_path: Path) -> None:
    with AccountStore(tmp_path / "accounts.sqlite3") as accounts:
        key = accounts.create("jake")[1]
    app = create_app(settings(tmp_path))
    with TestClient(app, base_url=ORIGIN) as client:
        client.get("/api/v1/board/notes", headers=auth(key))
    with closing(sqlite3.connect(path_of(tmp_path))) as db:
        assert db.execute("SELECT COUNT(*) FROM marks").fetchone() == (1,)


@pytest.mark.parametrize("fault", ["damaged", "locked", "unopenable", "off"])
def test_the_server_starts_and_answers_whatever_the_file_does(tmp_path: Path, fault: str) -> None:
    with AccountStore(tmp_path / "accounts.sqlite3") as accounts:
        key = accounts.create("jake")[1]
    holder: sqlite3.Connection | None = None
    if fault == "damaged":
        path_of(tmp_path).write_bytes(b"not a database, just some text " * 100)
    elif fault == "unopenable":
        path_of(tmp_path).mkdir()
    elif fault == "locked":
        holder = sqlite3.connect(path_of(tmp_path), isolation_level=None)
        holder.execute("PRAGMA locking_mode=EXCLUSIVE")
        holder.execute("BEGIN EXCLUSIVE")
    try:
        app = create_app(settings(tmp_path, usage_counts=fault != "off"))
        with TestClient(app, base_url=ORIGIN) as client:
            assert client.get("/api/v1/board/notes", headers=auth(key)).status_code == 200
            if fault == "off":
                assert marked(app) == {}
            elif fault == "damaged":
                assert marked(app)
    finally:
        if holder is not None:
            holder.close()


# -------------------------------------------------------------------- sign-ups


@pytest.fixture
def clock() -> Clock:
    return Clock()


@pytest.fixture
def google(clock: Clock) -> FakeGoogle:
    return FakeGoogle(clock)


def signing_server(
    tmp_path: Path, google: FakeGoogle, clock: Clock, **values: object
) -> tuple[FastAPI, TestClient]:
    app = create_app(settings(tmp_path, **values))
    client = TestClient(app, base_url=ORIGIN, follow_redirects=False)
    client.__enter__()
    app.state.signin = SignIn(
        settings(tmp_path, **values),
        monotonic=clock.monotonic,
        wall_clock=clock.wall,
        transport=google.transport,
    )
    return app, client


def counts(app: FastAPI, sql: str) -> list[Any]:
    marked(app)
    with closing(sqlite3.connect(app.state.usage.path)) as db:
        return db.execute(sql).fetchall()


SIGNUPS = "SELECT source, made FROM signups ORDER BY source"
REFUSED = "SELECT reason, times FROM turned_away ORDER BY reason"


def extension_sign_in(client: TestClient, google: FakeGoogle) -> None:
    started = client.get(
        "/auth/google/start",
        params={
            "client": "extension",
            "redirect_uri": EXT_REDIRECT,
            "code_challenge": "c" * 43,
            "state": "s" * 32,
        },
    )
    state, code = google.authorize(started.headers["location"])
    assert client.get("/auth/google/callback", params={"state": state, "code": code}).is_redirect


def test_new_accounts_are_counted_by_where_they_signed_up(
    tmp_path: Path, google: FakeGoogle, clock: Clock
) -> None:
    app, client = signing_server(tmp_path, google, clock, signup="open", data_key="k" * 43)
    try:
        browser_sign_in(client, google)
        browser_sign_in(client, google)  # returning
        google.subject, google.email = "sub-2", "second@example.com"
        extension_sign_in(client, google)
        extension_sign_in(client, google)
        google.subject, google.email = "sub-boss", ADMIN_EMAIL
        browser_sign_in(client, google)  # the operator's own is not counted
        google.subject, google.email = "google-sub-1", "moved@example.com"
        browser_sign_in(client, google)  # the same person with a new address: not new
        counted = counts(app, SIGNUPS)
    finally:
        client.__exit__(None, None, None)
    assert counted == [("direct", 1), ("extension", 1)]


@pytest.mark.parametrize(
    ("values", "reason"),
    [
        ({}, "not_invited"),
        ({"signup": "open", "data_key": "k" * 43, "max_accounts": 1}, "full"),
        ({"signup": "open", "data_key": "k" * 43, "new_accounts_per_day": 1}, "full_today"),
    ],
)
def test_refused_sign_ins_are_counted_by_reason(
    tmp_path: Path, google: FakeGoogle, clock: Clock, values: dict[str, object], reason: str
) -> None:
    app, client = signing_server(tmp_path, google, clock, **values)
    try:
        if values:  # someone takes the only place there is
            app.state.accounts.admit_google("sub-first", "first@example.com")
        assert browser_sign_in(client, google).status_code in (403, 503)
        refused, signups = counts(app, REFUSED), counts(app, SIGNUPS)
    finally:
        client.__exit__(None, None, None)
    assert refused == [(reason, 1)]
    assert signups == []


TAGGED = {"signup": "open", "data_key": "k" * 43}


def tagged_sign_in(
    client: TestClient, google: FakeGoogle, sub: str, **query: str | list[str]
) -> Response:
    """A browser sign-in that starts from the given query, by a person named ``sub``."""
    google.subject, google.email = sub, f"{sub}@example.com"
    started = client.get("/auth/google/start", params=query)
    state, code = google.authorize(started.headers["location"])
    return client.get("/auth/google/callback", params={"state": state, "code": code})


def test_a_link_with_a_tag_counts_the_new_account_under_it(
    tmp_path: Path, google: FakeGoogle, clock: Clock
) -> None:
    app, client = signing_server(tmp_path, google, clock, **TAGGED)
    try:
        answer = tagged_sign_in(client, google, "a", next="/app/practice/", **{"from": "Reddit"})
        tagged_sign_in(client, google, "a", **{"from": "friend"})  # returning: nothing
        tagged_sign_in(client, google, "b")
        counted = counts(app, SIGNUPS)
    finally:
        client.__exit__(None, None, None)
    assert counted == [("direct", 1), ("reddit", 1)]
    assert answer.headers["location"] == "/app/practice/"


@pytest.mark.parametrize(
    "tag",
    ["<script>", "a" * 25, "two words", "direct", "Extension", "other", "", "\u212a", ["a", "b"]],
)
def test_a_bad_tag_counts_as_direct_and_the_sign_in_works(
    tmp_path: Path, google: FakeGoogle, clock: Clock, tag: str | list[str]
) -> None:
    app, client = signing_server(tmp_path, google, clock, **TAGGED)
    try:
        answer = tagged_sign_in(client, google, "a", **{"from": tag})
        counted = counts(app, SIGNUPS)
    finally:
        client.__exit__(None, None, None)
    assert answer.status_code == 303
    assert counted == [("direct", 1)]


def test_a_refused_or_cancelled_sign_in_adds_no_tag(
    tmp_path: Path, google: FakeGoogle, clock: Clock
) -> None:
    app, client = signing_server(tmp_path, google, clock)  # invite only
    try:
        tagged_sign_in(client, google, "a", **{"from": "reddit"})
        client.get("/auth/google/start", params={"from": "reddit"})
        client.get("/auth/google/callback", params={"error": "access_denied", "state": "x"})
        counted = counts(app, SIGNUPS)
    finally:
        client.__exit__(None, None, None)
    assert counted == []


@pytest.mark.parametrize(
    ("query", "counted"),
    [
        ({"tried": "1", "from": "reddit"}, [("signed_up", 1)]),
        ({}, []),
        ({"tried": "yes"}, []),
        ({"tried": ["1", "1"]}, []),
    ],
)
def test_a_sign_up_from_the_try_page_is_counted_once(
    tmp_path: Path,
    google: FakeGoogle,
    clock: Clock,
    query: dict[str, str],
    counted: list[tuple[str, int]],
) -> None:
    app, client = signing_server(tmp_path, google, clock, signup="open", data_key="k" * 43)
    try:
        tagged_sign_in(client, google, "a", **query)
        tagged_sign_in(client, google, "a", **query)  # coming back is not a sign-up
        app.state.usage.flush(lambda _: True)
        found = counts(app, "SELECT step, times FROM tried")
    finally:
        client.__exit__(None, None, None)
    assert found == counted


@pytest.mark.parametrize(
    ("query", "to"),
    [
        ("", "/app/"),
        ("?from=Reddit", "/app/?from=reddit"),
        ("?from=reddit&next=https://evil.example&x=1", "/app/?from=reddit"),
        ("?from=%0d%0aSet-Cookie", "/app/"),
        ("?from=direct", "/app/"),
        ("?from=a&from=b", "/app/"),
    ],
)
def test_the_front_door_keeps_only_a_good_tag(tmp_path: Path, query: str, to: str) -> None:
    folder = tmp_path / "dashboard"
    folder.mkdir()
    (folder / "index.html").write_text("<p>app</p>")
    app = create_app(settings(tmp_path, dashboard_dir=folder))
    with TestClient(app, base_url=ORIGIN, follow_redirects=False) as client:
        assert client.get("/" + query).headers["location"] == to


def test_the_writer_survives_a_failing_write(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(api_usage, "WRITE_EVERY_SECONDS", 0.01)

    async def run() -> None:
        app = create_app(settings(tmp_path))
        app.state.data_health = DataHealth()
        with AccountStore(tmp_path / "accounts.sqlite3") as accounts:
            app.state.accounts = accounts
            async with api_usage.counting(app, settings(tmp_path)):
                store = app.state.usage
                calls: list[int] = []

                def failing(_: object) -> None:
                    calls.append(1)
                    raise RuntimeError("boom")

                monkeypatch.setattr(store, "flush", failing)
                store.mark(1, Feature.LINEUP)
                for _ in range(500):
                    if len(calls) >= 3:
                        break
                    await asyncio.sleep(0.01)
                assert len(calls) >= 3

    asyncio.run(run())
