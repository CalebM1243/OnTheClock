"""When an account's browser last read a draft room (issue #1358): written as picks come
in, read by that account only, gone with the account. Made-up leagues."""

from __future__ import annotations

import copy
import time
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from ontheclock.accounts import AccountStore
from ontheclock.config import Settings
from ontheclock.draft_readings import EVERY_SECONDS, KEPT, DraftReadings, Pace
from ontheclock.main import create_app
from tests.conftest import FakeSleeperAPI
from tests.espn_helpers import sleeper_players_payload
from tests.unit.test_api import LIVE_ID, PICKS_PATH, live_api
from tests.unit.test_api_espn import FEEDS, owner_line, start_body

URL = "/api/v1/account/draft-reading"
NOTHING = {"espn": None, "sleeper": None}


def _bearer(key: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {key}"}


@pytest.fixture
def path(tmp_path: Path) -> Path:
    return tmp_path / "accounts.sqlite3"


@pytest.fixture
def keys(path: Path) -> dict[str, str]:
    with AccountStore(path) as store:
        return {name: store.create(name)[1] for name in ("jake", "sam")}


@pytest.fixture
def api(fake_sleeper: FakeSleeperAPI, path: Path, keys: dict[str, str]) -> Iterator[TestClient]:
    del keys
    fake_sleeper.responses["/players/nfl"] = sleeper_players_payload()
    with TestClient(create_app(Settings(environment="test", accounts_db=path))) as client:
        yield client


class Feed:
    def __init__(self, api: TestClient, key: str) -> None:
        self.api, self.headers = api, _bearer(key)
        started = api.post(FEEDS, json=start_body(), headers=self.headers).json()
        self.url = f"{FEEDS}/{started['feedId']}/frames"
        self.write_key, self.context = started["writeKey"], started["context"]

    def push(self, *lines: str) -> Any:
        body = {"writeKey": self.write_key, "lines": list(lines)}
        answer = self.api.post(self.url, json=body, headers=self.headers)
        assert answer.status_code == 200, answer.text
        return answer.json()

    def pick(self, number: int, player: int) -> str:
        return owner_line(self.context, number, player)


def _read(api: TestClient, key: str) -> Any:
    answer = api.get(URL, headers=_bearer(key))
    assert answer.status_code == 200, answer.text
    assert answer.headers["Cache-Control"] == "no-store"
    return answer.json()


def test_the_first_pick_is_kept_for_its_own_account(api: TestClient, keys: dict[str, str]) -> None:
    feed = Feed(api, keys["jake"])
    feed.push("STATE 1")
    feed.push()
    assert _read(api, keys["jake"]) == NOTHING  # no pick read yet
    feed.push(feed.pick(1, 4429795))
    kept = _read(api, keys["jake"])
    assert kept["sleeper"] is None
    assert kept["espn"]["picks"] == 1
    assert datetime.now(UTC) - datetime.fromisoformat(kept["espn"]["at"]) < timedelta(minutes=1)
    assert _read(api, keys["sam"]) == NOTHING


def test_a_draft_under_way_is_written_at_most_once_a_minute(
    api: TestClient, keys: dict[str, str]
) -> None:
    clock = [1000.0]
    api.app.state.draft_reading_pace = Pace(lambda: clock[0])  # type: ignore[attr-defined]
    feed = Feed(api, keys["jake"])
    feed.push(feed.pick(1, 4429795))
    feed.push(feed.pick(2, -16008))
    assert _read(api, keys["jake"])["espn"]["picks"] == 1
    clock[0] += EVERY_SECONDS
    feed.push()  # a heartbeat writes nothing
    assert _read(api, keys["jake"])["espn"]["picks"] == 1
    feed.push(feed.pick(2, -16008))
    assert _read(api, keys["jake"])["espn"]["picks"] == 2


def test_a_store_that_fails_does_not_fail_the_picks(
    api: TestClient,
    keys: dict[str, str],
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    def broken(*_args: object, **_more: object) -> None:
        raise OSError("disk full")

    monkeypatch.setattr(AccountStore, "save_draft_reading", broken)
    feed = Feed(api, keys["jake"])
    assert feed.push(feed.pick(1, 4429795))["picks"] == 1
    assert "a draft reading was not kept (OSError)" in caplog.text
    assert _read(api, keys["jake"]) == NOTHING


def test_it_stays_through_a_restart_and_goes_with_the_account(
    api: TestClient, keys: dict[str, str], path: Path
) -> None:
    feed = Feed(api, keys["jake"])
    feed.push(feed.pick(1, 4429795))
    with TestClient(create_app(Settings(environment="test", accounts_db=path))) as restarted:
        assert _read(restarted, keys["jake"])["espn"]["picks"] == 1
    holders = api.app.state.account_data  # type: ignore[attr-defined]
    with AccountStore(path) as store:
        jake = store.get("jake").id
    assert holders.counts(jake)["draft-reading"] == 1
    done = api.request(
        "DELETE", "/api/v1/account", json={"confirm": "jake"}, headers=_bearer(keys["jake"])
    )
    assert done.status_code == 200, done.text
    with AccountStore(path) as store:
        assert store.draft_readings(jake) == []


def test_it_needs_a_key(api: TestClient) -> None:
    assert api.get(URL).status_code == 401


def test_it_is_kept_400_days(path: Path, keys: dict[str, str]) -> None:
    del keys
    now = [datetime(2027, 8, 1, tzinfo=UTC)]
    with AccountStore(path) as store:
        jake, sam = store.get("jake").id, store.get("sam").id
        readings = DraftReadings(store, now=lambda: now[0])
        readings.save(jake, "sleeper", 24)
        now[0] += KEPT - timedelta(days=1)
        assert readings.get(jake)["sleeper"][1] == 24
        now[0] += timedelta(days=2)
        assert readings.get(jake) == {}
        readings.save(sam, "espn", 3)  # any write clears out the old ones
        assert readings.count(jake) == 0
        readings.save(999, "espn", 3)  # no such account: no row
        assert readings.count(999) == 0


def test_a_complete_draft_is_written_at_once() -> None:
    pace = Pace(lambda: 5.0)
    assert pace.due(1, "espn", "espn-a")
    assert not pace.due(1, "espn", "espn-a")
    assert pace.due(1, "espn", "espn-a", complete=True)
    assert not pace.due(1, "espn", "espn-a", complete=True)
    assert pace.due(2, "espn", "espn-a")
    assert pace.due(1, "espn", "espn-b")


def test_old_readings_go_when_the_server_starts_with_nobody_drafting(
    path: Path, keys: dict[str, str]
) -> None:
    now = datetime.now(UTC)
    with AccountStore(path) as store:
        jake, sam = (store.authenticate(keys[name]) for name in ("jake", "sam"))
        assert jake is not None
        assert sam is not None
        for account, age in ((jake, timedelta(days=401)), (sam, timedelta(days=399))):
            store.save_draft_reading(account.id, "espn", now - age, 12, oldest=now - age)
    with (
        TestClient(create_app(Settings(environment="test", accounts_db=path))),
        AccountStore(path) as store,
    ):
        for _ in range(200):
            if not store.draft_readings(jake.id):
                break
            time.sleep(0.01)
        assert store.draft_readings(jake.id) == []
        assert len(store.draft_readings(sam.id)) == 1


def test_only_the_extensions_own_reads_of_sleeper_count(
    fake_sleeper: FakeSleeperAPI, path: Path, keys: dict[str, str]
) -> None:
    fake_sleeper.load_scenario("league_snake_3rr")
    picks = copy.deepcopy(fake_sleeper.responses[PICKS_PATH])
    url = f"/api/v1/sleeper/drafts/{LIVE_ID}/feed"
    me = _bearer(keys["jake"])
    with live_api(accounts_db=path) as api:
        for query in ("?by=page", ""):
            assert _read(api, keys["jake"]) == NOTHING
            sent = api.post(url + query, json={"picks": picks}, headers=me)
            assert sent.json() == {"taken": True}
        assert _read(api, keys["jake"])["sleeper"]["picks"] == len(picks)
        assert api.post(f"{url}?by=else", json={"picks": picks}, headers=me).status_code == 422
