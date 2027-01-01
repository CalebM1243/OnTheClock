"""``GET /api/v1/account/data``: the copy of what is kept about a person (issue #2114).
Every account, name and message here is made up."""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Iterator
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import SecretStr

from ontheclock import account_export
from ontheclock.account_data import caller_key
from ontheclock.accounts import AccountStore
from ontheclock.alerts_push.status_news import Memory
from ontheclock.alerts_push.store import League, Message
from ontheclock.alerts_push.webpush import Subscription
from ontheclock.api import (
    advice_record,
    board,
    chance_line,
    followed,
    lineup_orders,
    picks,
    prizes,
    trades,
)
from ontheclock.config import Settings
from ontheclock.connector.store import ConnectorStore
from ontheclock.followed import Followed
from ontheclock.lineup_orders import KeptOrder, OrderMove
from ontheclock.lineups.chance_line import Line, Point
from ontheclock.lineups.record import KeptWeek
from ontheclock.main import create_app
from ontheclock.picks import WeekPicks
from ontheclock.problems.store import NewReport
from ontheclock.saved_league import LeagueChoice, SavedLeagues
from ontheclock.sealing import DataKey
from ontheclock.trades.offers import Status
from ontheclock.yahoo_accounts import YahooStore

DATA = "/api/v1/account/data"
ADMIN = "a" * 40
PUSH_ADDRESS = "https://fcm.googleapis.com/fcm/send/SECRET-PUSH-ADDRESS"
P256DH = "BNcRdreALRFXTkOOUHK1EtK2wtaz5Ry4YfYCA_0QTpQtUbVlUls0VJXg7A8u-Ts1XbjhazAkj7I99e8QcYP7DkM"
AUTH = "tBHItJI5svbpez7KI4CCXg"
YAHOO_TOKEN = "SECRET-YAHOO-REFRESH-TOKEN"
SLEEPER_LEAGUE = "123456789012"


@pytest.fixture
def accounts_path(tmp_path: Path) -> Path:
    return tmp_path / "accounts.sqlite3"


@pytest.fixture
def keys(accounts_path: Path) -> dict[str, str]:
    with AccountStore(accounts_path) as store:
        return {name: store.create(name)[1] for name in ("jake", "sam", "empty")}


@pytest.fixture
def app(accounts_path: Path, keys: dict[str, str]) -> FastAPI:
    del keys
    return create_app(
        Settings(
            environment="production",
            accounts_db=accounts_path,
            admin_token=SecretStr(ADMIN),
            data_key=SecretStr("k" * 44),
            import_salt=SecretStr("ab" * 20),
        )
    )


@pytest.fixture
def api(app: FastAPI) -> Iterator[TestClient]:
    with TestClient(app) as client:
        yield client


def _id(accounts_path: Path, name: str) -> int:
    with AccountStore(accounts_path) as store:
        return store.get(name).id


def _get(api: TestClient, key: str) -> Any:
    return api.get(DATA, headers={"Authorization": f"Bearer {key}"})


def _part(body: dict[str, Any], app: FastAPI, name: str) -> dict[str, Any]:
    label = app.state.account_data.label(name)
    return next(part for part in body["kept"] if part["what"] == label)


def _fill(app: FastAPI, account: int, who: str) -> list[str]:
    """Something in every file store for ``account``; the secrets put there."""
    key = DataKey("k" * 44)
    mine = caller_key(account)
    notes = board.get_notes_of(app)
    notes.put(mine, "4046", "target", f"{who}'s note")
    notes.set_order(mine, ["4046"])
    advice_record.get_record_of(app).update(
        mine, "sleeper", "123", 2026, 9,
        lambda _: KeptWeek("2", (f"{who}-starter",), seen=datetime(2026, 11, 1, tzinfo=UTC)),
        date(2026, 11, 1),
    )  # fmt: skip
    point = Point(
        datetime(2026, 11, 1, tzinfo=UTC), datetime(2026, 11, 1, tzinfo=UTC), 80.0, 70.0, 0.6
    )
    chance_line.get_chances_of(app).update(
        mine, "sleeper", "123", 2026, 9,
        lambda _: Line("2", (point,), {"4046": f"{who} Passer"}), date(2026, 11, 1),
    )  # fmt: skip
    followed.get_followed_of(app).add(
        mine, "sleeper", "123", Followed("4046", f"{who} Passer", "QB", "KC")
    )
    picks.get_picks_of(app).change(
        mine, 2027, 1, lambda _: WeekPicks({"DAL@NYG": "DAL"}, "DAL@NYG")
    )
    prizes.get_prizes_of(app).put(mine, "sleeper", "123", '{"fee": 25, "paid": [1]}')
    changes = lineup_orders.get_orders_of(app)
    changes.agree(mine, "v1")
    changes.add(
        mine,
        KeptOrder(
            id=f"{who}-order", league_id="123", season=2026, week=9, team_id=1, made_at=0,
            before={7: 20},
            moves=[OrderMove(player_id=7, name=f"{who} Passer", from_slot=20, to_slot=0)],
        ),
    )  # fmt: skip
    trades.get_offers_of(app).mark(
        mine, "123", team_id="2", label=f"{who} rivals", gives=["1"], gets=["2"], week=9,
        yours=2.0, theirs=1.0, status=Status.OFFERED, names={"1": ("Given Man", "RB")},
    )  # fmt: skip
    alerts = app.state.alerts_store
    alerts.add(account, Subscription(f"{PUSH_ADDRESS}-{who}", P256DH, AUTH))
    alerts.watch(account, League("sleeper", "123", username=f"{who}_user", title=f"{who} League"))
    alerts.keep_message(account, Message(f"t-{who}", f"{who} title", "Set your lineup"))
    memory = Memory(2026, 1.0, {f"{who} passer|KC": "out"}, {f"{who} passer|KC": (9, "out", "d")})
    alerts.keep_status_memory(account, memory.to_json())
    app.state.problems.add(
        NewReport("broken", f"{who} report", "/app/", "1", "", "Chrome", 1, "Linux", 1, 1, False),
        account,
    )
    app.state.shared_recaps.put(mine, json.dumps({"season": 2026, "leagueName": f"{who} League"}))
    saved = LeagueChoice(platform="sleeper", league_id=SLEEPER_LEAGUE, username=f"{who}_user")
    SavedLeagues(app.state.accounts).save(account, saved)
    connector = app.state.connector_store = app.state.connector_store or ConnectorStore(None, key)
    pair = connector.start(account, "client", "Claude", "https://x/mcp", "read")
    connector.set_sleeper(account, f"{who}_name")
    yahoo = app.state.yahoo_store = app.state.yahoo_store or YahooStore(None, key)
    yahoo.connect(account, f"{YAHOO_TOKEN}-{who}", datetime.now(UTC).timestamp())
    app.state.espn_waivers.put(mine, "555", 2026, object(), datetime.now(UTC))
    record = {"leagueId": "1", "season": "2025", "name": f"{who} Club", "wins": 9, "taken": []}
    app.state.career.save(account, {"username": f"{who}_user", "leagues": {"1": record}})
    return [pair.access, pair.refresh, f"{PUSH_ADDRESS}-{who}", f"{YAHOO_TOKEN}-{who}"]


@pytest.mark.rule
def test_every_holder_gives_its_contents_or_says_why_not(app: FastAPI) -> None:
    """A new holder must be added to account_export.EXPORTS, or to ONLY_COUNTED with the
    reason its contents are left out."""
    given, counted = set(account_export.EXPORTS), set(account_export.ONLY_COUNTED)
    assert not given & counted
    assert given | counted == set(app.state.account_data.names)


def test_every_table_is_in_the_file_or_left_out_with_a_reason() -> None:
    """A new table must be added to account_export.TABLES (and given by that holder's
    export) or to TABLES_LEFT_OUT with the reason."""
    source = Path(account_export.__file__).parent
    made = {
        name
        for path in source.rglob("*.py")
        for name in re.findall(r"CREATE TABLE IF NOT EXISTS (\w+)", path.read_text("utf-8"))
    }
    given, left = set(account_export.TABLES), set(account_export.TABLES_LEFT_OUT)
    assert not given & left
    assert made == given | left
    assert set(account_export.TABLES.values()) <= set(account_export.EXPORTS)


def test_a_full_account_gets_every_part_and_no_secret(
    app: FastAPI, api: TestClient, keys: dict[str, str], accounts_path: Path
) -> None:
    jake = _id(accounts_path, "jake")
    secrets = _fill(app, jake, "jake")
    secrets += _fill(app, _id(accounts_path, "sam"), "sam")
    answer = _get(api, keys["jake"])
    assert answer.status_code == 200, answer.text
    assert answer.headers["cache-control"] == "no-store"
    assert answer.headers["content-disposition"].startswith("attachment;")
    body = answer.json()
    assert body["account"]["name"] == "jake"
    assert "jake Club" in answer.text
    assert "sam Club" not in answer.text
    assert len(body["kept"]) == len(app.state.account_data.names)
    assert not [p for p in body["kept"] if "missing" in p]

    data: dict[str, Any] = {n: _part(body, app, n).get("data") for n in account_export.EXPORTS}
    assert data["board-notes"]["notes"][0]["note"] == "jake's note"
    assert data["chance-lines"][0]["players"] == {"4046": "jake Passer"}
    assert data["board-notes"]["myList"][0]["playerId"] == "4046"
    assert data["followed-players"][0]["players"][0]["name"] == "jake Passer"
    assert data["advice-record"][0]["starters"] == ["jake-starter"]
    assert data["game-picks"][0]["picks"] == {"DAL@NYG": "DAL"}
    assert data["shared-recaps"][0]["leagueName"] == "jake League"
    assert data["lineup-orders"]["agreedToTheNote"]["version"] == "v1"
    assert [c["moves"][0]["toSlot"] for c in data["lineup-orders"]["changes"]] == [0]
    assert data["prizes"] == [{"league": 1, "fee": 25, "paid": [1]}]
    assert data["trade-offers"][0]["otherTeam"] == "jake rivals"
    assert data["trade-offers"][0]["youGive"] == ["Given Man"]
    assert data["phone-alerts"]["phones"] == 1
    assert data["phone-alerts"]["leagues"][0]["name"] == "jake League"
    assert data["phone-alerts"]["messages"][0]["text"] == "Set your lineup"
    assert data["phone-alerts"]["playerStatuses"] == [
        {
            "player": "jake passer",
            "team": "KC",
            "lastSeen": "out",
            "lastMessage": {"week": 9, "status": "out", "day": "d"},
        }
    ]
    assert data["problem-reports"][0]["text"] == "jake report"
    assert data["saved-league"]["leagueId"] == "123456789012"
    assert data["claude-connector"]["sleeperUsername"] == "jake_name"
    assert data["claude-connector"]["apps"][0]["app"] == "Claude"
    assert data["yahoo-sign-in"]["connected"]
    assert data["espn-waivers"][0]["leagueId"] == "555"
    assert "note" in _part(body, app, "espn-trades")

    text = answer.text
    assert "sam" not in text.replace("same", "")
    hashes = [hashlib.sha256(s.encode()).hexdigest() for s in [*secrets, keys["jake"]]]
    for secret in [*secrets, keys["jake"], keys["sam"], P256DH, AUTH, "SECRET", *hashes]:
        assert secret not in text, secret[:12]


def test_an_empty_account_gets_a_file_with_nothing_in_it(
    api: TestClient, keys: dict[str, str]
) -> None:
    body = _get(api, keys["empty"]).json()
    assert body["account"]["name"] == "empty"
    assert all(part.get("count") == 0 for part in body["kept"]), json.dumps(body["kept"])


def test_a_part_that_cant_be_read_is_said_and_the_rest_is_there(
    app: FastAPI, api: TestClient, keys: dict[str, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    def broken(account: str) -> None:
        raise OSError("disk")

    monkeypatch.setattr(board.get_notes_of(app), "all", broken)
    body = _get(api, keys["jake"]).json()
    assert "missing" in _part(body, app, "board-notes")
    assert [p for p in body["kept"] if "missing" in p] == [_part(body, app, "board-notes")]


def test_three_an_hour_and_only_for_an_account(api: TestClient, keys: dict[str, str]) -> None:
    assert [_get(api, keys["jake"]).status_code for _ in range(3)] == [200, 200, 200]
    again = _get(api, keys["jake"])
    assert again.status_code == 429
    assert int(again.headers["retry-after"]) > 0
    assert _get(api, keys["sam"]).status_code == 200  # someone else's hour
    assert api.get(DATA).status_code == 401
    assert _get(api, ADMIN).status_code in (401, 403, 409)
