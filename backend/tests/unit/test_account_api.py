"""A person's own account: ``GET /api/v1/account`` and ``DELETE /api/v1/account``."""

from __future__ import annotations

import asyncio
import sqlite3
from collections import OrderedDict
from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from ontheclock.account_data import AccountDataHolders, caller_key
from ontheclock.accounts import AccountNotFoundError, AccountStore, DeletedAccount
from ontheclock.config import Settings
from ontheclock.main import create_app
from ontheclock.signin import SESSION_COOKIE
from ontheclock.waivers.espn_store import EspnWaiverStore

TOKEN = "t" * 40
ADMIN = "a" * 40
ACCOUNT = "/api/v1/account"
OWN_ORIGIN = "http://testserver"
FRIEND = "friend@example.com"


def _bearer(key: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {key}"}


def _delete(api: TestClient, confirm: str, headers: dict[str, str]) -> Any:
    return api.request("DELETE", ACCOUNT, json={"confirm": confirm}, headers=headers)


def _espn(app: FastAPI) -> EspnWaiverStore:
    store = app.state.espn_waivers
    assert isinstance(store, EspnWaiverStore)
    return store


def _keep_league(app: FastAPI, account_id: int, league: str) -> None:
    advice: Any = object()  # the store never looks inside it
    _espn(app).put(caller_key(account_id), league, 2026, advice, datetime.now(UTC))


@pytest.fixture
def accounts_path(tmp_path: Path) -> Path:
    return tmp_path / "accounts.sqlite3"


@pytest.fixture
def keys(accounts_path: Path) -> dict[str, str]:
    with AccountStore(accounts_path) as store:
        return {name: store.create(name)[1] for name in ("jake", "sam")}


@pytest.fixture
def app(accounts_path: Path, keys: dict[str, str]) -> FastAPI:
    del keys
    return create_app(
        Settings(environment="production", accounts_db=accounts_path, admin_token=ADMIN)  # type: ignore[arg-type]
    )


@pytest.fixture
def api(app: FastAPI) -> Iterator[TestClient]:
    with TestClient(app) as client:
        yield client


def _id(accounts_path: Path, name: str) -> int:
    with AccountStore(accounts_path) as store:
        return store.get(name).id


# ------------------------------------------------------------------- reading


def test_the_server_registers_every_per_account_store(app: FastAPI) -> None:
    """A new per-account store must register in main._add_account_data, or deleting an
    account leaves its data behind. Add it here when you add one."""
    holders = app.state.account_data
    assert isinstance(holders, AccountDataHolders)
    assert holders.names == (
        "advice-record",
        "autopick-marks",
        "board-notes",
        "called-picks",
        "career",
        "chance-lines",
        "claude-connector",
        "draft-reading",
        "draft-rewinds",
        "espn-champions",
        "espn-last-season",
        "espn-league-copies",
        "espn-lineups",
        "espn-live-drafts",
        "espn-playoff-odds",
        "espn-power-rankings",
        "espn-rivalries",
        "espn-score-changes",
        "espn-scouting",
        "espn-season-numbers",
        "espn-trades",
        "espn-transactions",
        "espn-waivers",
        "followed-players",
        "game-picks",
        "league-imports",
        "lineup-orders",
        "monday-mocks",
        "past-years",
        "phone-alerts",
        "pickup-record",
        "practice-drafts",
        "practice-espn-leagues",
        "prizes",
        "problem-reports",
        "saved-league",
        "season-previews",
        "shared-recaps",
        "trade-offers",
        "usage-days",
        "week-recaps",
        "yahoo-live-drafts",
        "yahoo-sign-in",
    )


def test_an_account_sees_what_is_kept_about_it(
    app: FastAPI, api: TestClient, keys: dict[str, str], accounts_path: Path
) -> None:
    jake = _id(accounts_path, "jake")
    _keep_league(app, jake, "111")
    _keep_league(app, jake, "222")
    _keep_league(app, _id(accounts_path, "sam"), "333")
    answer = api.get(ACCOUNT, headers=_bearer(keys["jake"]))
    assert answer.status_code == 200
    body = answer.json()
    assert body["name"] == "jake"
    assert body["signIn"] == "key"
    assert body["email"] is None
    assert body["sessions"] == []
    assert body["kept"] == [
        {"what": "Lineup advice kept for your teams", "count": 0},
        {
            "what": "Which teams you marked as on autopick in drafts (gone when we restart)",
            "count": 0,
        },
        {
            "what": "Your notes on players and leaguemates, tags, your own calls, draft plans, "
            "goals and preparation",
            "count": 0,
        },
        {"what": "How many picks we called in your drafts", "count": 0},
        {"what": "Your career: your past Sleeper leagues and how you did in them", "count": 0},
        {"what": "Your chance to win over your game days", "count": 0},
        {
            "what": "Apps connected to your account (Claude), and your saved Sleeper username",
            "count": 0,
        },
        {"what": "When your browser last read a draft room, and how many picks", "count": 0},
        {"what": "Past drafts you rewound against the advice", "count": 0},
        {"what": "Who won your ESPN leagues' titles", "count": 0},
        {
            "what": "Your ESPN leagues as last season ended, encrypted (kept up to 400 days)",
            "count": 0,
        },
        {"what": "Your last ESPN league page reads, encrypted (kept up to two weeks)", "count": 0},
        {"what": "ESPN leagues read for lineup advice", "count": 0},
        {"what": "ESPN drafts being followed live", "count": 0},
        {"what": "ESPN league playoff odds by week", "count": 0},
        {
            "what": "ESPN league weekly team points for the power rankings",
            "count": 0,
        },
        {"what": "ESPN league head-to-head records", "count": 0},
        {"what": "ESPN matchup scores and what ESPN changed in them", "count": 0},
        {"what": "ESPN leagues' scouting reports", "count": 0},
        {"what": "Weekly copies of ESPN's player projections from your league reads", "count": 0},
        {"what": "ESPN leagues read for the trade analyzer", "count": 0},
        {
            "what": "ESPN league trades and pickups graded",
            "count": 0,
        },
        {"what": "ESPN leagues read for waiver advice", "count": 2},
        {"what": "Players you follow in your leagues", "count": 0},
        {"what": "Your picks of NFL winners, by week", "count": 0},
        {"what": "Past league drafts your extension sent, without names or ids", "count": 0},
        {"what": "ESPN lineup changes you made here", "count": 0},
        {
            "what": "Your Monday mocks: the leagues that are on, and each week's draft",
            "count": 0,
        },
        {"what": "Past years you drafted", "count": 0},
        {
            "what": "Phone alerts: your phones, your leagues and the last two weeks of "
            "messages, encrypted",
            "count": 0,
        },
        {"what": "Pickups advised for your teams", "count": 0},
        {"what": "Practice drafts being held", "count": 0},
        {"what": "ESPN leagues sent for practice drafts", "count": 0},
        {"what": "Your leagues' prizes and who has paid", "count": 0},
        {"what": "Problem reports you sent", "count": 0},
        {"what": "The league you follow, so your other devices know it", "count": 0},
        {"what": "Your leagues' season previews", "count": 0},
        {"what": "Week recaps you made a link to", "count": 0},
        {"what": "Trade ideas you marked as offered or not interested", "count": 0},
        {
            "what": "Days you used the app in the last 35 days, and which parts",
            "count": 0,
        },
        {"what": "Written week recaps of ESPN leagues", "count": 0},
        {"what": "Yahoo drafts being followed live (gone when we restart)", "count": 0},
        {
            "what": "Your connection to Yahoo, encrypted (it can only read your fantasy leagues)",
            "count": 0,
        },
    ]
    assert answer.headers["Cache-Control"] == "no-store"


def test_without_a_key_nothing_is_shown(api: TestClient) -> None:
    assert api.get(ACCOUNT).status_code == 401
    assert api.request("DELETE", ACCOUNT, json={"confirm": "jake"}).status_code == 401


def test_the_shared_token_has_no_account_to_show_or_delete() -> None:
    settings = Settings(environment="test", api_token=TOKEN)  # type: ignore[arg-type]
    with TestClient(create_app(settings)) as api:
        assert api.get(ACCOUNT, headers=_bearer(TOKEN)).status_code == 409
        assert _delete(api, "anything", _bearer(TOKEN)).status_code == 409


def test_the_shared_token_beside_accounts_has_none_either(
    accounts_path: Path, keys: dict[str, str]
) -> None:
    """A server with both the operator's shared token and account keys: the token
    still has no account (409, never a crash on the missing account), and the
    accounts are untouched by its tries."""
    settings = Settings(environment="test", api_token=TOKEN, accounts_db=accounts_path)  # type: ignore[arg-type]
    with TestClient(create_app(settings)) as api:
        assert api.get(ACCOUNT, headers=_bearer(TOKEN)).status_code == 409
        assert _delete(api, "jake", _bearer(TOKEN)).status_code == 409
        assert api.get(ACCOUNT, headers=_bearer(keys["jake"])).json()["name"] == "jake"


# ------------------------------------------------------------------ deleting


def test_deleting_removes_the_account_and_what_is_kept_for_it_only(
    app: FastAPI, api: TestClient, keys: dict[str, str], accounts_path: Path
) -> None:
    jake, sam = _id(accounts_path, "jake"), _id(accounts_path, "sam")
    _keep_league(app, jake, "111")
    _keep_league(app, sam, "333")
    ideas = app.state.trade_ideas = OrderedDict(
        {(caller_key(jake), 1, "x"): [], (caller_key(sam), 1, "x"): [], ("111", "1"): []}
    )
    answer = _delete(api, "Jake ", _bearer(keys["jake"]))  # case and spaces don't matter
    assert answer.status_code == 200, answer.text
    assert answer.json() == {
        "sessionsEnded": 0,
        "inviteRemoved": False,
        "removed": [{"what": "ESPN leagues read for waiver advice", "count": 1}],
    }
    assert api.get(ACCOUNT, headers=_bearer(keys["jake"])).status_code == 401
    assert _espn(app).leagues(caller_key(jake)) == []
    # Someone else's account and data are untouched.
    assert list(ideas) == [(caller_key(sam), 1, "x"), ("111", "1")]
    assert len(_espn(app).leagues(caller_key(sam))) == 1
    assert api.get(ACCOUNT, headers=_bearer(keys["sam"])).json()["name"] == "sam"
    with AccountStore(accounts_path) as store:
        assert [a.name for a in store.accounts()] == ["sam"]


@pytest.mark.parametrize("confirm", ["sam", "jak", "jake2", " "])
def test_the_account_must_be_named_to_be_deleted(
    api: TestClient, keys: dict[str, str], confirm: str
) -> None:
    answer = _delete(api, confirm, _bearer(keys["jake"]))
    assert answer.status_code == 422
    assert api.get(ACCOUNT, headers=_bearer(keys["jake"])).status_code == 200


def test_a_body_is_required(api: TestClient, keys: dict[str, str]) -> None:
    assert api.request("DELETE", ACCOUNT, headers=_bearer(keys["jake"])).status_code == 422
    too_long = _delete(api, "x" * 65, _bearer(keys["jake"]))
    assert too_long.status_code == 422


def _full_disk(app: FastAPI, monkeypatch: pytest.MonkeyPatch, *, times: int) -> None:
    store: AccountStore = app.state.accounts
    delete, left = store.delete_own, [times]

    def full(account_id: int) -> DeletedAccount:
        if left[0]:
            left[0] -= 1
            raise sqlite3.OperationalError("database or disk is full")
        return delete(account_id)

    monkeypatch.setattr(store, "delete_own", full)


def test_an_account_can_be_deleted_on_a_full_disk(
    app: FastAPI, api: TestClient, keys: dict[str, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    room = [True]
    imports = SimpleNamespace(release_reserve=room.pop, delete_account=lambda _: 0)
    monkeypatch.setattr(app.state, "imports", imports)
    _full_disk(app, monkeypatch, times=1)
    assert _delete(api, "jake", _bearer(keys["jake"])).status_code == 200
    assert room == []


def test_with_no_room_left_at_all_the_account_is_kept_to_try_again(
    app: FastAPI, api: TestClient, keys: dict[str, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    imports = SimpleNamespace(release_reserve=lambda: False, delete_account=lambda _: 0)
    monkeypatch.setattr(app.state, "imports", imports)
    _full_disk(app, monkeypatch, times=1)
    kept = _delete(api, "jake", _bearer(keys["jake"]))
    assert kept.status_code == 503
    assert kept.headers["Retry-After"] == "60"
    assert _delete(api, "jake", _bearer(keys["jake"])).status_code == 200


def test_if_any_data_cant_be_deleted_the_account_is_kept_to_try_again(
    app: FastAPI, api: TestClient, keys: dict[str, str], accounts_path: Path
) -> None:
    jake = _id(accounts_path, "jake")
    _keep_league(app, jake, "111")
    broken = {"on": True}

    def flaky(account_id: int) -> int:
        if broken["on"]:
            raise RuntimeError("disk is gone")
        return 0

    app.state.account_data.register("flaky", "Something", count=lambda _: 0, forget=flaky)
    failed = _delete(api, "jake", _bearer(keys["jake"]))
    assert failed.status_code == 503
    assert failed.headers["Retry-After"] == "60"
    assert api.get(ACCOUNT, headers=_bearer(keys["jake"])).status_code == 200
    broken["on"] = False
    assert _delete(api, "jake", _bearer(keys["jake"])).status_code == 200
    assert api.get(ACCOUNT, headers=_bearer(keys["jake"])).status_code == 401


def test_a_count_that_fails_shows_as_unknown(
    app: FastAPI, api: TestClient, keys: dict[str, str]
) -> None:
    def broken(_: int) -> int:
        raise RuntimeError("no")

    app.state.account_data.register("broken", "Broken thing", count=broken, forget=lambda _: 0)
    kept = api.get(ACCOUNT, headers=_bearer(keys["jake"])).json()["kept"]
    assert {"what": "Broken thing", "count": -1} in kept


# --------------------------------------------- a Google account and its cookie


def _google_settings(accounts_path: Path) -> Settings:
    return Settings(environment="production", accounts_db=accounts_path)


def _google_account(accounts_path: Path) -> tuple[int, str, str]:
    """A friend invited and signed in with Google: (id, web session, extension session)."""
    with AccountStore(accounts_path) as store:
        store.allow_email(FRIEND)
        account = store.account_for_google("sub-1", FRIEND)
        _, web = store.start_session(account.id, "web")
        _, extension = store.start_session(account.id, "extension")
        return account.id, web, extension


def test_a_signed_in_browser_deletes_from_this_servers_own_page_only(
    accounts_path: Path, keys: dict[str, str]
) -> None:
    del keys
    _, web, extension = _google_account(accounts_path)
    with TestClient(create_app(_google_settings(accounts_path))) as api:
        cookie = {"Cookie": f"{SESSION_COOKIE}={web}"}
        seen = api.get(ACCOUNT, headers=cookie).json()
        assert seen["signIn"] == "google"
        assert seen["email"] == FRIEND
        assert sorted(s["kind"] for s in seen["sessions"]) == ["extension", "web"]
        name = seen["name"]
        # Another site's page can't use the cookie to delete it.
        cross = _delete(api, name, {**cookie, "Origin": "https://evil.example"})
        assert cross.status_code == 403
        no_origin = _delete(api, name, cookie)
        assert no_origin.status_code == 403
        assert api.get(ACCOUNT, headers=cookie).status_code == 200
        answer = _delete(api, name, {**cookie, "Origin": OWN_ORIGIN})
        assert answer.status_code == 200, answer.text
        assert answer.json()["sessionsEnded"] == 2
        assert answer.json()["inviteRemoved"] is True
        assert SESSION_COOKIE in answer.headers["set-cookie"]
        assert "Max-Age=0" in answer.headers["set-cookie"]
        # Both sessions are dead.
        assert api.get(ACCOUNT, headers=cookie).status_code == 401
        assert api.get(ACCOUNT, headers=_bearer(extension)).status_code == 401
    with AccountStore(accounts_path) as store:
        assert not store.may_sign_in(FRIEND)
        assert store.allowed_emails() == []
        assert [a.name for a in store.accounts()] == ["jake", "sam"]


# ---------------------------------------------------------------- the operator


def test_the_operators_delete_also_drops_what_is_kept_for_the_account(
    app: FastAPI, api: TestClient, accounts_path: Path
) -> None:
    jake = _id(accounts_path, "jake")
    _keep_league(app, jake, "111")
    answer = api.delete("/api/v1/admin/accounts/jake", headers=_bearer(ADMIN))
    assert answer.status_code == 204
    assert _espn(app).leagues(caller_key(jake)) == []


def test_the_operators_delete_keeps_the_account_if_data_cant_be_dropped(
    app: FastAPI, api: TestClient, accounts_path: Path
) -> None:
    def broken(_: int) -> int:
        raise RuntimeError("no")

    app.state.account_data.register("broken", "Broken", count=lambda _: 0, forget=broken)
    answer = api.delete("/api/v1/admin/accounts/jake", headers=_bearer(ADMIN))
    assert answer.status_code == 503
    with AccountStore(accounts_path) as store:
        assert store.get("jake").name == "jake"


class FakeFeeds:
    """The live ESPN feeds, as the account's holder uses them."""

    def __init__(self, clients: list[str]) -> None:
        self.clients = clients

    def of_client(self, client: str) -> list[str]:
        return [c for c in self.clients if c == client]

    def end_client(self, client: str) -> int:
        mine = self.of_client(client)
        self.clients = [c for c in self.clients if c != client]
        return len(mine)


def test_deleting_ends_the_accounts_live_espn_drafts_only(
    app: FastAPI, api: TestClient, keys: dict[str, str], accounts_path: Path
) -> None:
    jake, sam = caller_key(_id(accounts_path, "jake")), caller_key(_id(accounts_path, "sam"))
    feeds = FakeFeeds([jake, jake, sam])
    app.state.espn_feeds = feeds
    kept = api.get(ACCOUNT, headers=_bearer(keys["jake"])).json()["kept"]
    assert {"what": "ESPN drafts being followed live", "count": 2} in kept
    answer = _delete(api, "jake", _bearer(keys["jake"]))
    assert answer.status_code == 200
    assert {
        "what": "ESPN drafts being followed live",
        "count": 2,
    } in answer.json()["removed"]
    assert feeds.clients == [sam]


def test_what_is_stored_between_the_first_drop_and_the_delete_is_dropped_too(
    app: FastAPI, api: TestClient, keys: dict[str, str], accounts_path: Path
) -> None:
    """A request let in just before the delete (the extension's league read) can store
    something after the first drop; the delete drops it again once the account is gone."""
    jake = _id(accounts_path, "jake")
    store: AccountStore = app.state.accounts
    real = store.delete_own

    def late_write_then_delete(account_id: int) -> Any:
        _keep_league(app, jake, "999")  # lands after the first drop
        return real(account_id)

    store.delete_own = late_write_then_delete  # type: ignore[method-assign]
    answer = _delete(api, "jake", _bearer(keys["jake"]))
    assert answer.status_code == 200
    assert _espn(app).leagues(caller_key(jake)) == []
    assert {
        "what": "ESPN leagues read for waiver advice",
        "count": 1,
    } in answer.json()["removed"]


def test_an_account_gone_after_its_key_was_checked_is_a_404_not_a_crash(
    app: FastAPI, api: TestClient, keys: dict[str, str]
) -> None:
    store: AccountStore = app.state.accounts
    store.account_by_id = lambda account_id: None  # type: ignore[method-assign]
    assert api.get(ACCOUNT, headers=_bearer(keys["jake"])).status_code == 404
    gone = _delete(api, "jake", _bearer(keys["jake"]))
    assert gone.status_code == 404
    assert gone.json()["detail"] == "That account no longer exists."


def test_an_account_deleted_by_someone_else_mid_request_is_a_404(
    app: FastAPI, api: TestClient, keys: dict[str, str]
) -> None:
    store: AccountStore = app.state.accounts

    def already_gone(account_id: int) -> Any:
        raise AccountNotFoundError("that account no longer exists")

    store.delete_own = already_gone  # type: ignore[method-assign]
    assert _delete(api, "jake", _bearer(keys["jake"])).status_code == 404


def test_the_operators_delete_drops_what_landed_mid_delete(
    app: FastAPI, api: TestClient, accounts_path: Path
) -> None:
    jake = _id(accounts_path, "jake")
    store: AccountStore = app.state.accounts
    real = store.delete

    def late_write_then_delete(name: str) -> None:
        _keep_league(app, jake, "999")  # lands after the first drop
        real(name)

    store.delete = late_write_then_delete  # type: ignore[method-assign]
    assert api.delete("/api/v1/admin/accounts/jake", headers=_bearer(ADMIN)).status_code == 204
    assert _espn(app).leagues(caller_key(jake)) == []


def _on_the_loop() -> bool:
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return False
    return True


def test_holders_run_on_the_event_loop_like_the_live_feeds(
    app: FastAPI, api: TestClient, keys: dict[str, str]
) -> None:
    """Ending a live ESPN feed sets an asyncio event: a holder must never run in a
    worker thread, where the loop wouldn't notice (review L3 on PR 201)."""
    seen: list[tuple[str, bool]] = []

    def count(_: int) -> int:
        seen.append(("count", _on_the_loop()))
        return 0

    def forget(_: int) -> int:
        seen.append(("forget", _on_the_loop()))
        return 0

    app.state.account_data.register("probe", "Probe", count=count, forget=forget)
    assert api.get(ACCOUNT, headers=_bearer(keys["jake"])).status_code == 200
    assert _delete(api, "jake", _bearer(keys["jake"])).status_code == 200
    assert api.delete("/api/v1/admin/accounts/sam", headers=_bearer(ADMIN)).status_code == 204
    assert seen == [("count", True)] + [("forget", True)] * 4


def test_waiver_advice_written_after_the_delete_is_not_kept(
    app: FastAPI,
    api: TestClient,
    keys: dict[str, str],
    accounts_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Issue #226: the league read was let in before DELETE and stores its advice after
    the delete's last drop; it is dropped again, not kept under the dead id."""
    from ontheclock.api import waivers as waivers_api
    from tests.unit.test_waiver_espn import LEAGUE, _snapshot

    jake = _id(accounts_path, "jake")
    real = waivers_api.league_advice  # type: ignore[attr-defined]

    def delete_then_advise(*args: Any, **kwargs: Any) -> Any:
        app.state.accounts.delete("jake")
        app.state.account_data.forget(jake)  # the delete's last drop
        return real(*args, **kwargs)  # the advice is stored after it

    monkeypatch.setattr(waivers_api, "league_advice", delete_then_advise)
    import json

    sent = api.post(
        f"/api/v1/espn/leagues/{LEAGUE}/waivers",
        content=json.dumps(_snapshot()),
        headers=_bearer(keys["jake"]),
    )
    assert sent.status_code == 200, sent.text
    assert _espn(app).leagues(caller_key(jake)) == []


def test_nothing_is_dropped_for_an_account_that_still_exists(
    app: FastAPI, api: TestClient, accounts_path: Path
) -> None:
    from ontheclock.account_data import forget_if_deleted

    del api  # started: the app holds its accounts
    jake = _id(accounts_path, "jake")
    _keep_league(app, jake, "123")
    account = app.state.accounts.account_by_id(jake)
    assert not asyncio.run(forget_if_deleted(app, account))
    assert not asyncio.run(forget_if_deleted(app, None))
    assert [k.league_id for k in _espn(app).leagues(caller_key(jake))] == ["123"]
