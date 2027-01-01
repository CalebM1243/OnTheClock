"""Connecting and disconnecting a Yahoo account (src/ontheclock/yahoo_accounts.py)."""

from __future__ import annotations

import asyncio
import hashlib
from base64 import urlsafe_b64encode
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient

from ontheclock import yahoo_accounts
from ontheclock.adapters.sleeper.client import SleeperClient
from ontheclock.adapters.yahoo.season_api import (
    YahooApi,
    YahooSignedOutError,
    YahooUnavailableError,
)
from ontheclock.sealing import DataKey
from ontheclock.signin import SESSION_COOKIE
from ontheclock.yahoo_accounts import (
    EARLY_SECONDS,
    FLOW_COOKIE,
    FLOW_SECONDS,
    IDLE_SECONDS,
    MAX_TOKEN_LENGTH,
    YAHOO_FILE,
    YahooAccounts,
    YahooSignInError,
    YahooStore,
)
from tests.yahoo_season import fake_yahoo
from tests.yahoo_season.app import (
    ORIGIN,
    YAHOO,
    bearer,
    come_back,
    connect,
    made_up_world,
    make_account,
    settings,
    start,
)
from tests.yahoo_season.fake_yahoo import FakeYahoo

KEY = DataKey("made-up data key, long enough to be taken")
CODE = "made-up-code"


class Clock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


class Desk:
    """The accounts with a made-up Yahoo and a clock that can be moved."""

    def __init__(self, folder: Path) -> None:
        self.yahoo, self.clock = FakeYahoo(), Clock()
        self.path = folder / YAHOO_FILE
        self.store = YahooStore(self.path, KEY)

        async def no_players() -> None:
            return None

        self.accounts = YahooAccounts(
            settings(folder),
            self.store,
            YahooApi(
                base_url=fake_yahoo.API_URL, transport=self.yahoo.transport(), backoff_seconds=0
            ),
            SleeperClient,
            no_players,
            opted_out=lambda _: False,
            transport=self.yahoo.transport(),
            monotonic=self.clock,
        )

    def start(self, account: int = 1) -> tuple[str, str]:
        """``(state, the cookie)``."""
        url, cookie = self.accounts.start(account)
        return httpx.URL(url).params["state"], cookie

    async def connect(self, account: int = 1) -> None:
        state, cookie = self.start(account)
        assert (await self.accounts.finish(state, cookie, CODE, refused=False)).account == account

    async def refused(self, *args: Any, refused: bool = False) -> str:
        with pytest.raises(YahooSignInError) as caught:
            await self.accounts.finish(*args, refused=refused)
        return caught.value.code


@pytest.fixture
def desk(tmp_path: Path) -> Iterator[Desk]:
    made = Desk(tmp_path)
    yield made
    made.store.close()


# --------------------------------------------------------------------------- the file


def test_the_sign_in_is_sealed_and_bound_to_its_account(tmp_path: Path) -> None:
    store = YahooStore(tmp_path / YAHOO_FILE, KEY)
    store.connect(1, "Zzprivate-token", 5.0)
    assert store.token(1) == "Zzprivate-token"
    assert store.token(2) is None
    assert store.connected(1) == 5.0
    # Another account's row can't be read by moving it.
    store._db.execute("INSERT INTO yahoo SELECT 2, sealed, connected FROM yahoo")
    assert store.token(2) is None
    store.close()
    assert b"Zzprivate" not in (tmp_path / YAHOO_FILE).read_bytes()

    other = YahooStore(tmp_path / YAHOO_FILE, DataKey("another key that is long enough, made up"))
    assert other.token(1) is None  # a changed key: connect again
    other.close()


def test_a_removed_sign_in_leaves_no_bytes(tmp_path: Path) -> None:
    store = YahooStore(tmp_path / YAHOO_FILE, KEY)
    store.connect(1, "a" * 500, 5.0)
    (sealed,) = store._db.execute("SELECT sealed FROM yahoo").fetchone()
    assert sealed[-40:].encode() in (tmp_path / YAHOO_FILE).read_bytes()
    assert store.delete_account(1) == 1
    assert store.delete_account(1) == 0
    store.close()
    assert sealed[-40:].encode() not in (tmp_path / YAHOO_FILE).read_bytes()


def test_without_a_key_nothing_is_kept_but_it_can_be_cleared(tmp_path: Path) -> None:
    store = YahooStore(tmp_path / YAHOO_FILE, KEY)
    store.connect(1, "t", 5.0)
    store.close()
    store = YahooStore(tmp_path / YAHOO_FILE, None)
    assert store.token(1) is None
    with pytest.raises(ValueError, match="encrypted"):
        store.connect(2, "t", 5.0)
    assert store.delete_account(1) == 1
    store.close()


# ------------------------------------------------------------------------- connecting


async def test_the_address_asks_for_reading_only(desk: Desk) -> None:
    url, cookie = desk.accounts.start(1)
    asked = httpx.URL(url)
    assert str(asked).startswith(f"{fake_yahoo.LOGIN_URL}/oauth2/request_auth?")
    assert asked.params["scope"] == "fspt-r"
    assert asked.params["redirect_uri"] == "https://example.test/auth/yahoo/callback"
    assert asked.params["response_type"] == "code"
    assert fake_yahoo.CLIENT_SECRET not in url
    assert cookie not in url

    await desk.accounts.finish(asked.params["state"], cookie, CODE, refused=False)
    (sent,) = desk.yahoo.token_calls
    digest = hashlib.sha256(sent["code_verifier"].encode()).digest()
    challenge = urlsafe_b64encode(digest).decode().rstrip("=")
    assert challenge == asked.params["code_challenge"]
    assert sent["redirect_uri"] == asked.params["redirect_uri"]
    assert desk.store.token(1) == "Zzprivate-refresh-1"


async def test_a_way_back_works_once_in_its_own_browser_and_in_time(desk: Desk) -> None:
    state, cookie = desk.start()
    assert await desk.refused("made up", cookie, CODE) == "expired"
    assert await desk.refused(None, cookie, CODE) == "expired"
    assert await desk.refused(state, "someone else's", CODE) == "expired"
    assert await desk.refused(state, cookie, CODE) == "expired"  # used by the try above

    state, cookie = desk.start()
    assert await desk.refused(state, None, CODE) == "expired"

    state, cookie = desk.start()
    desk.clock.now += FLOW_SECONDS
    assert await desk.refused(state, cookie, CODE) == "expired"

    first = desk.start()
    desk.start()  # Connect pressed again: the first no longer counts
    assert await desk.refused(*first, CODE) == "expired"
    assert desk.yahoo.token_calls == []
    assert desk.store.connected(1) is None


async def test_a_way_back_is_for_the_person_who_left(desk: Desk) -> None:
    async def back(signed_in: int | None) -> int:
        state, cookie = desk.start()
        done = await desk.accounts.finish(state, cookie, CODE, refused=False, signed_in=signed_in)
        return done.account

    with pytest.raises(YahooSignInError, match="expired"):
        await back(2)
    assert desk.yahoo.token_calls == []
    assert await back(1) == 1
    assert await back(None) == 1  # an access key can't come along


async def test_a_sign_in_under_way_can_be_ended(desk: Desk) -> None:
    for account, by_cookie in ((1, False), (None, True)):
        state, cookie = desk.start(1)
        other = desk.start(2)
        desk.accounts.stop_connecting(account, cookie if by_cookie else None)
        assert await desk.refused(state, cookie, CODE) == "expired"
        assert (await desk.accounts.finish(*other, CODE, refused=False)).account == 2
    desk.accounts.stop_connecting(None, None)


async def test_saying_no_at_yahoo_or_a_failure_there_connects_nothing(desk: Desk) -> None:
    assert await desk.refused(*desk.start(), None, refused=True) == "cancelled"
    assert await desk.refused(*desk.start(), None) == "failed"
    assert await desk.refused(*desk.start(), "wrong-code") == "failed"
    for answer in (
        httpx.Response(500),
        httpx.Response(200, text="<html>"),
        httpx.Response(200, json={"access_token": "Zzprivate"}),
        httpx.Response(200, json={"refresh_token": "Zzprivate"}),
        httpx.Response(200, json={"access_token": "a", "refresh_token": "r" * 9000}),
    ):
        desk.yahoo.token_answers = [answer]
        assert await desk.refused(*desk.start(), CODE) == "failed"
    assert desk.store.connected(1) is None


# ----------------------------------------------------------------------------- tokens


async def test_a_token_is_renewed_once_for_everyone_waiting(desk: Desk) -> None:
    await desk.connect()
    assert await desk.accounts._token(1, False) == "Zzprivate-access-1"
    desk.clock.now += 3600
    found = await asyncio.gather(*(desk.accounts._token(1, False) for _ in range(5)))
    assert set(found) == {"Zzprivate-access-2"}
    assert len(desk.yahoo.token_calls) == 2
    assert desk.store.token(1) == "Zzprivate-refresh-2"  # Yahoo's newer one


@pytest.mark.parametrize("newer", [None, "", 7, "x" * (MAX_TOKEN_LENGTH + 1)])
async def test_a_renewal_without_a_new_refresh_token_keeps_the_one_we_have(
    desk: Desk, newer: object
) -> None:
    """Else everyone would have to connect Yahoo again within the hour."""
    await desk.connect()
    desk.clock.now += 3600
    answer = {"access_token": "Zzprivate-next", "refresh_token": newer, "expires_in": 3600}
    desk.yahoo.token_answers = [httpx.Response(200, json=answer)]
    assert await desk.accounts._token(1, False) == "Zzprivate-next"
    assert desk.store.token(1) == "Zzprivate-refresh-1"


@pytest.mark.parametrize(("said", "lasts"), [(600, 600), (None, 3600), (0, 3600), (1e9, 3600)])
async def test_a_token_is_used_until_shortly_before_yahoo_says_it_ends(
    desk: Desk, said: float | None, lasts: float
) -> None:
    await desk.connect()
    desk.clock.now += 3600
    answer = {"access_token": "Zzprivate-next", "expires_in": said}
    desk.yahoo.token_answers = [httpx.Response(200, json=answer)]
    await desk.accounts._token(1, False)
    desk.clock.now += lasts - EARLY_SECONDS - 1
    assert await desk.accounts._token(1, False) == "Zzprivate-next"
    desk.clock.now += 1
    assert await desk.accounts._token(1, False) != "Zzprivate-next"


async def test_a_sign_in_yahoo_refuses_is_removed_but_a_failure_is_not(desk: Desk) -> None:
    await desk.connect()
    desk.clock.now += 3600
    desk.yahoo.token_answers = [httpx.Response(503)]
    with pytest.raises(YahooUnavailableError):
        await desk.accounts._token(1, False)
    assert desk.store.connected(1) is not None

    desk.yahoo.revoke()
    with pytest.raises(YahooSignedOutError):
        await desk.accounts._token(1, False)
    assert desk.store.connected(1) is None


async def test_disconnecting_while_a_token_is_renewed_stays_disconnected(desk: Desk) -> None:
    await desk.connect()
    desk.clock.now += 3600
    ask = desk.accounts._ask_for_token

    async def slow(form: dict[str, str]) -> dict[str, Any]:
        answer = await ask(form)
        desk.accounts.forget(1)
        return answer

    desk.accounts._ask_for_token = slow  # type: ignore[method-assign]
    with pytest.raises(YahooSignedOutError):
        await desk.accounts._token(1, False)
    assert desk.store.connected(1) is None
    assert not desk.accounts._access


async def test_connecting_again_while_a_token_is_renewed_keeps_the_new_one(desk: Desk) -> None:
    await desk.connect()
    desk.clock.now += 3600
    ask = desk.accounts._ask_for_token

    async def slow(form: dict[str, str]) -> dict[str, Any]:
        answer = await ask(form)
        desk.accounts._ask_for_token = ask  # type: ignore[method-assign]
        await desk.connect()  # perhaps another Yahoo account, finished meanwhile
        return answer

    desk.accounts._ask_for_token = slow  # type: ignore[method-assign]
    with pytest.raises(YahooUnavailableError):
        await desk.accounts._token(1, False)
    assert desk.store.token(1) == "Zzprivate-refresh-3"
    assert await desk.accounts._token(1, False) == "Zzprivate-access-3"


async def test_a_token_written_just_before_a_disconnection_is_not_held(desk: Desk) -> None:
    await desk.connect()
    desk.clock.now += 3600
    replace = desk.store.replace

    def then_gone(account: int, token: str, *, instead_of: str) -> bool:
        done = replace(account, token, instead_of=instead_of)
        desk.accounts.forget(account)
        return done

    desk.store.replace = then_gone  # type: ignore[method-assign]
    with pytest.raises(YahooSignedOutError):
        await desk.accounts._token(1, False)
    assert not desk.accounts._access


def test_a_token_only_changes_or_removes_the_one_it_came_from(tmp_path: Path) -> None:
    store = YahooStore(tmp_path / YAHOO_FILE, KEY)
    assert store.replace(1, "b", instead_of="a") is False
    store.connect(1, "a", 5.0)
    assert store.replace(1, "c", instead_of="b") is False
    store.drop(1, "b")
    assert store.token(1) == "a"
    assert store.replace(1, "b", instead_of="a") is True
    assert store.token(1) == "b"
    store.drop(1, "b")
    assert store.token(1) is None
    store.close()


async def test_past_the_most_people_held_the_oldest_goes_with_its_token(
    desk: Desk, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(yahoo_accounts, "MAX_ACCOUNTS_HELD", 2)
    await desk.connect()
    desk.accounts.person(1)
    desk.clock.now += 3600 - IDLE_SECONDS  # nobody is idle yet, but the token is renewed
    await desk.accounts._token(1, True)
    desk.accounts.person(2)
    desk.accounts.person(3)
    assert list(desk.accounts._people) == [2, 3]
    assert 1 not in desk.accounts._access
    assert 1 not in desk.accounts._renewing
    assert await desk.accounts._token(1, False)  # still connected: it is only asked again


async def test_what_is_held_goes_when_nobody_looks(desk: Desk) -> None:
    await desk.connect()
    person = desk.accounts.person(1)
    assert desk.accounts.person(1) is person
    desk.clock.now += IDLE_SECONDS
    desk.accounts.person(2)
    assert list(desk.accounts._people) == [2]
    assert desk.accounts.person(1) is not person
    desk.clock.now += IDLE_SECONDS
    desk.accounts.let_go()  # and when nobody comes at all
    assert not desk.accounts._people
    assert not desk.accounts._access


async def test_a_manager_is_marked_differently_for_each_person(desk: Desk) -> None:
    assert desk.accounts._mark(1, "GUID") == desk.accounts._mark(1, "GUID")
    assert desk.accounts._mark(1, "GUID") != desk.accounts._mark(2, "GUID")
    assert "GUID" not in desk.accounts._mark(1, "GUID")


# --------------------------------------------------------------- through the server


@pytest.fixture
def folder(tmp_path: Path) -> Path:
    return tmp_path


def test_connect_and_disconnect_through_the_server(folder: Path) -> None:
    _, key = make_account(folder, "jake")
    _, other = make_account(folder, "sam")
    yahoo = FakeYahoo()
    with made_up_world(yahoo, settings(folder)) as (_, api):

        def account(whose: str) -> Any:
            return api.get(f"{YAHOO}/account", headers=bearer(whose)).json()

        assert account(key) == {
            "available": True,
            "connected": False,
            "connectedAt": None,
            "savedMarks": 0,
        }
        asked = api.post(f"{YAHOO}/account/connect", headers=bearer(key))
        cookie = asked.headers["set-cookie"]
        assert cookie.startswith(f"{FLOW_COOKIE}=")
        for part in ("HttpOnly", "Secure", "SameSite=lax", "Path=/"):
            assert part in cookie
        state = httpx.URL(asked.json()["url"]).params["state"]
        back = api.get("/auth/yahoo/callback", params={"state": state, "code": CODE})
        assert back.headers["location"] == "/app/account/?yahoo=connected"
        assert back.headers["cache-control"] == "no-store"
        assert back.headers["referrer-policy"] == "no-referrer"
        assert account(key)["connected"] is True
        assert account(key)["connectedAt"] is not None
        assert account(other)["connected"] is False

        gone = api.delete(f"{YAHOO}/account", headers=bearer(key))
        assert gone.json() == {
            "available": True,
            "connected": False,
            "connectedAt": None,
            "savedMarks": 0,
        }
        assert account(key)["connected"] is False
        assert api.delete(f"{YAHOO}/account", headers=bearer(key)).status_code == 200
        assert api.delete(f"{YAHOO}/account").status_code == 401


def test_the_way_back_needs_the_browser_that_left(folder: Path) -> None:
    _, key = make_account(folder, "jake")
    with made_up_world(FakeYahoo(), settings(folder)) as (_, api):
        state = start(api, key)["state"]
        api.cookies.clear()
        assert come_back(api, state=state, code=CODE) == "expired"
        assert come_back(api, state=start(api, key)["state"], error="access_denied") == "cancelled"


def test_a_yes_leads_back_to_the_page_it_was_asked_on(folder: Path) -> None:
    _, key = make_account(folder, "jake")

    def press(back: str) -> Any:
        return api.post(f"{YAHOO}/account/connect?back={back}", headers=bearer(key))

    def came_back(**query: str) -> str:
        state = httpx.URL(press("league").json()["url"]).params["state"]
        answer = api.get("/auth/yahoo/callback", params={"state": state, **query})
        assert answer.headers["referrer-policy"] == "no-referrer"
        return str(answer.headers["location"])

    with made_up_world(FakeYahoo(), settings(folder)) as (_, api):
        assert came_back(code=CODE) == "/app/league/"
        # Whatever went wrong is said on the account page.
        assert came_back(error="access_denied") == "/app/account/?yahoo=cancelled"
        # Our own pages only, and only by name.
        for odd in ("https://evil.example", "//evil.example", "/app/league/", "League", ""):
            assert press(odd).status_code == 422


def _sign_in(app: Any, api: TestClient, name: str) -> int:
    """``name`` signs in on this browser with Google. Returns the account."""
    email = f"{name}@example.test"
    app.state.accounts.allow_email(email)
    account = app.state.accounts.account_for_google(f"sub-{name}", email)
    api.cookies.pop(SESSION_COOKIE, None)
    api.cookies.set(SESSION_COOKIE, app.state.accounts.start_session(account.id, "web")[1])
    return int(account.id)


def _press(api: TestClient, path: str) -> Any:
    return api.post(path, headers={"Origin": ORIGIN})


def _leave(api: TestClient) -> str:
    """Press Connect with the session's cookie: the state Yahoo is sent."""
    return httpx.URL(_press(api, f"{YAHOO}/account/connect").json()["url"]).params["state"]


def test_on_a_shared_browser_the_next_person_connects_nothing(folder: Path) -> None:
    with made_up_world(FakeYahoo(), settings(folder)) as (app, api):
        connected_at = app.state.yahoo_accounts.connected_at
        first = _sign_in(app, api, "jake")
        state = _leave(api)
        second = _sign_in(app, api, "sam")
        assert come_back(api, state=state, code=CODE) == "expired"

        assert _sign_in(app, api, "jake") == first
        state = _leave(api)
        assert come_back(api, state=state, code=CODE) == "connected"
        assert connected_at(first) is not None
        assert connected_at(second) is None


def test_signing_out_ends_a_sign_in_under_way(folder: Path) -> None:
    _, key = make_account(folder, "keyed")
    with made_up_world(FakeYahoo(), settings(folder)) as (app, api):
        account = _sign_in(app, api, "jake")
        state = _leave(api)
        binding = api.cookies[FLOW_COOKIE]
        assert _press(api, "/auth/signout").status_code == 204
        assert FLOW_COOKIE not in api.cookies
        api.cookies.set(FLOW_COOKIE, binding)
        assert come_back(api, state=state, code=CODE) == "expired"
        assert app.state.yahoo_accounts.connected_at(account) is None

        # With an access key there is no session: the browser's own cookie says which.
        api.cookies.clear()
        flows = app.state.yahoo_accounts._flows
        start(api, key)
        assert api.post("/auth/signout", headers={"Origin": "https://else.test"}).status_code
        assert len(flows) == 1  # another site can't end it
        assert _press(api, "/auth/signout").status_code == 204
        assert not flows


def test_signing_out_everywhere_else_ends_a_sign_in_under_way(folder: Path) -> None:
    with made_up_world(FakeYahoo(), settings(folder)) as (app, api):
        _sign_in(app, api, "jake")
        _leave(api)
        assert _press(api, "/auth/signout-others").status_code == 200
        assert not app.state.yahoo_accounts._flows


def test_an_account_deleted_while_its_owner_is_at_yahoo_keeps_nothing(folder: Path) -> None:
    account, key = make_account(folder, "jake")
    with made_up_world(FakeYahoo(), settings(folder)) as (app, api):
        state = start(api, key)["state"]
        flows = app.state.yahoo_accounts._flows
        held = dict(flows)
        gone = api.request(
            "DELETE", "/api/v1/account", json={"confirm": "jake"}, headers=bearer(key)
        )
        assert gone.status_code == 200, gone.text
        assert not flows  # its sign-in went with it
        flows.update(held)  # as if it had come back just before
        assert come_back(api, state=state, code=CODE) == "failed"
        assert app.state.yahoo_accounts.connected_at(account) is None


def test_the_connection_can_be_removed_after_the_switch_goes_off(folder: Path) -> None:
    _, key = make_account(folder, "jake")
    with made_up_world(FakeYahoo(), settings(folder)) as (_, api):
        connect(api, key)
    with made_up_world(FakeYahoo(), settings(folder, features=None)) as (app, api):
        assert app.state.yahoo_store.connected(1) is not None
        assert api.delete(f"{YAHOO}/account", headers=bearer(key)).json()["connected"] is False
        assert app.state.yahoo_store.connected(1) is None


@pytest.mark.parametrize(
    "missing", ["yahoo_client_id", "yahoo_client_secret", "data_key", "public_url"]
)
def test_a_server_without_all_of_the_settings_has_no_yahoo(folder: Path, missing: str) -> None:
    _, key = make_account(folder, "jake")
    changed = settings(folder, **{missing: None})
    assert changed.yahoo_problem is not None
    with made_up_world(FakeYahoo(), changed) as (app, api):
        assert app.state.yahoo_accounts is None
        assert _available(api, key) is False
        assert api.get("/auth/yahoo/callback").status_code == 404


def _available(api: TestClient, key: str) -> bool:
    return bool(api.get(f"{YAHOO}/account", headers=bearer(key)).json()["available"])
