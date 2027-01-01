"""ESPN League pages keep working after a restart (:mod:`ontheclock.league_copies`,
issue #503), on the real league's uploads."""

from __future__ import annotations

import asyncio
import json
import logging
import sqlite3
import threading
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
import time_machine
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient

from ontheclock import league_copies
from ontheclock.accounts import AccountStore
from ontheclock.api import transactions
from ontheclock.config import Settings
from ontheclock.league_copies import COPIES_FILE, Apply, Copy, Kind, LeagueCopies, Restorer
from ontheclock.main import create_app
from ontheclock.sealing import DataKey
from ontheclock.waivers.espn_form import EspnForm
from tests.espn_helpers import espn_league

# A day in the 2026 season: from 12 January the server takes that season as over.
IN_SEASON = "2026-10-13T17:00:00Z"
SNAPSHOTS = Path(__file__).parent.parent / "fixtures" / "espn" / "league" / "snapshots"
LEAGUE = "11111111"
ROUTES = f"/api/v1/espn/leagues/{LEAGUE}/"
DATA_KEY = "k" * 40
ADMIN = "a" * 40
UPLOADS = ("waivers", "transactions", "rivalries", "scouting")
KEPT = len(UPLOADS) + 3  # and the practice league, the matchup scores and the scoring rules


def _snapshot(name: str) -> Any:
    name = {"transactions": "history"}.get(name, name)
    return json.loads((SNAPSHOTS / f"{name}.json").read_text(encoding="utf-8"))


@pytest.fixture
def accounts(tmp_path: Path) -> dict[str, dict[str, str]]:
    with AccountStore(tmp_path / "accounts.sqlite3", key=DataKey(DATA_KEY)) as store:
        return {
            name: {"Authorization": f"Bearer {store.create(name)[1]}"} for name in ("jake", "sam")
        }


@contextmanager
def server(tmp_path: Path, **changes: Any) -> Iterator[TestClient]:
    """One run of the server on the volume ``tmp_path``."""
    values: dict[str, Any] = {
        "environment": "production",
        "accounts_db": tmp_path / "accounts.sqlite3",
        "admin_token": ADMIN,
        "data_key": DATA_KEY,
        "api_requests_per_minute": 100_000,
        "espn_player_list": False,
        # Sleeper is out of a test's reach: without this every ask that reads the NFL week
        # waits through the retries, and these tests pass the 30 s limit.
        "sleeper_retry_backoff_seconds": 0,
        **changes,
    }
    with TestClient(create_app(Settings(**values))) as client:
        yield client


def _send(api: TestClient, who: dict[str, str]) -> None:
    for name in UPLOADS:
        said = api.post(ROUTES + name, json=_snapshot(name), headers=who)
        assert said.status_code == 200, (name, said.text)
    league = espn_league()
    practice = {"season": 2026, "teamId": 3, "league": league}
    said = api.post(ROUTES + "practice", json=practice, headers=who)
    assert said.status_code == 200, said.text


def _reads(api: TestClient) -> list[str]:
    """Every ESPN league GET the server has, so a new page is covered."""
    found = [
        path.replace("{league_id}", LEAGUE)
        for path, methods in api.app.openapi()["paths"].items()  # type: ignore[attr-defined]
        if path.startswith("/api/v1/espn/leagues")
        and "get" in methods
        # Past drafts kept with consent: already on disk (test_league_imports.py).
        and not path.endswith("/share")
        # One lineup change, there only once it was asked for (test_lineup_orders.py).
        and "/lineup/orders/" not in path
        and "{player_id}" not in path  # one player's view (test_api_player_view.py)
        # Questions about named players (swap, player): worked out from the waivers read
        # (test_api_swap_espn.py), and they need a name to ask about.
        and not any(
            p.get("required") and p["in"] == "query" for p in methods["get"].get("parameters", [])
        )
    ]
    assert len(found) >= 9
    return [*sorted(found), "/api/v1/practice/espn-leagues"]


def _answers(api: TestClient, who: dict[str, str]) -> dict[str, Any]:
    out = {}
    for path in _reads(api):
        said = api.get(path, headers=who)
        body = said.json()
        if isinstance(body, dict):
            # When this answer's betting lines were read (PR 494): now, on every ask.
            body.pop("linesAt", None)
            # So is when the week's preview was written (#2201).
            body.pop("madeAt", None)
        if isinstance(body, list):
            # How old a league's read is grows with the clock (#998): not part of "the same".
            for entry in body:
                if isinstance(entry, dict):
                    entry.pop("readAgeSeconds", None)
        out[path] = (said.status_code, body)
    return out


def _refused(answers: dict[str, Any]) -> set[int]:
    """The statuses of every page but the season preview, which is only made before week 1
    and rightly refuses this league, its season under way (#2714)."""
    return {s for path, (s, _) in answers.items() if not path.endswith("/season-preview")}


@pytest.mark.rule
def test_every_league_page_answers_the_same_after_a_restart(
    tmp_path: Path, accounts: dict[str, dict[str, str]]
) -> None:
    jake = accounts["jake"]
    with server(tmp_path) as api:
        _send(api, jake)
        before = _answers(api, jake)
    assert _refused(before) == {200}, before
    with server(tmp_path) as api:
        after = _answers(api, jake)
    for path, answer in before.items():
        assert after[path] == answer, path


def test_a_trade_can_be_analyzed_first_thing_after_a_restart(
    tmp_path: Path, accounts: dict[str, dict[str, str]]
) -> None:
    jake = accounts["jake"]
    with server(tmp_path) as api:
        _send(api, jake)
        teams = api.get(ROUTES + "trade-league", headers=jake).json()["teams"]
    trade = {
        "teamA": teams[0]["teamId"],
        "teamB": teams[1]["teamId"],
        "aGives": [teams[0]["players"][0]["playerId"]],
        "bGives": [teams[1]["players"][0]["playerId"]],
    }
    with server(tmp_path) as api:
        said = api.post(ROUTES + "trade-analysis", json=trade, headers=jake)
        assert said.status_code == 200, said.text


def test_another_account_sees_nothing_before_or_after(
    tmp_path: Path, accounts: dict[str, dict[str, str]]
) -> None:
    jake, sam = accounts["jake"], accounts["sam"]
    for first in (True, False):
        with server(tmp_path) as api:
            if first:
                _send(api, jake)
            for path, (status, body) in _answers(api, sam).items():
                if "{" not in path and path.endswith(("/leagues", "/espn-leagues")):
                    assert (status, body) == (200, []), path
                elif path.endswith("-record"):
                    # An empty record, not "no such league": it holds only the asker's rows.
                    assert (status, body.get("weeks", body.get("pickups"))) == (200, []), path
                elif path.endswith("/past-drafts"):
                    # Likewise: no drafts, since it reads only what the asker shared.
                    assert (status, body["seasons"], bool(body["closed"])) == (200, [], True), path
                else:
                    assert status == 404, (path, body)


def test_a_new_read_is_not_overwritten_by_the_saved_one(
    tmp_path: Path, accounts: dict[str, dict[str, str]]
) -> None:
    jake = accounts["jake"]
    with server(tmp_path) as api:
        _send(api, jake)
        old = api.get(ROUTES + "waivers", headers=jake).json()
    with server(tmp_path) as api:
        new = api.post(ROUTES + "waivers", json=_snapshot("waivers"), headers=jake).json()
        assert api.get(ROUTES + "waivers", headers=jake).json() == new != old
        assert api.get("/api/v1/espn/leagues", headers=jake).json()[0]["leagueId"] == LEAGUE


def test_nothing_on_disk_is_readable(tmp_path: Path, accounts: dict[str, dict[str, str]]) -> None:
    jake = accounts["jake"]
    with server(tmp_path) as api:
        _send(api, jake)
        files = [p for p in tmp_path.iterdir() if p.name.startswith(COPIES_FILE)]
        stored = b"".join(p.read_bytes() for p in files)
    assert len(stored) > 10_000
    waivers = _snapshot("waivers")
    for secret in ("Team 1", LEAGUE, str(waivers["players"][0]["fullName"]), "teamId", "lineup"):
        assert secret.encode() not in stored, secret
    assert str(waivers["teams"][0]["players"][0]).encode() not in stored


def test_deleting_the_account_leaves_nothing_in_the_file(
    tmp_path: Path, accounts: dict[str, dict[str, str]]
) -> None:
    jake = accounts["jake"]
    with server(tmp_path) as api:
        _send(api, jake)
    with server(tmp_path) as api:
        shown = api.get("/api/v1/account", headers=jake)
        assert "ESPN league page reads" in shown.text
        rows = sqlite3.connect(tmp_path / COPIES_FILE)
        sealed = [row[0] for row in rows.execute("SELECT data FROM copies")]
        rows.close()
        assert len(sealed) == KEPT
        said = api.request("DELETE", "/api/v1/account", json={"confirm": "jake"}, headers=jake)
        assert said.status_code == 200, said.text
        stored = b"".join(p.read_bytes() for p in tmp_path.glob(COPIES_FILE + "*"))
        assert not any(data[:64] in stored for data in sealed)
    rows = sqlite3.connect(tmp_path / COPIES_FILE)
    assert rows.execute("SELECT COUNT(*) FROM copies").fetchone() == (0,)
    rows.close()


def test_deleting_works_without_the_data_key(
    tmp_path: Path, accounts: dict[str, dict[str, str]]
) -> None:
    jake = accounts["jake"]
    with server(tmp_path) as api:
        _send(api, jake)
    with server(tmp_path, data_key=None) as api:
        assert api.get(ROUTES + "waivers", headers=jake).status_code == 404
        said = api.request("DELETE", "/api/v1/account", json={"confirm": "jake"}, headers=jake)
        assert said.status_code == 200, said.text
    rows = sqlite3.connect(tmp_path / COPIES_FILE)
    assert rows.execute("SELECT COUNT(*) FROM copies").fetchone() == (0,)
    rows.close()


def test_without_a_data_key_nothing_is_written(
    tmp_path: Path, accounts: dict[str, dict[str, str]]
) -> None:
    with server(tmp_path, data_key=None) as api:
        _send(api, accounts["jake"])
    assert not (tmp_path / COPIES_FILE).exists()


def _no_ids(records: list[logging.LogRecord]) -> list[str]:
    said = [r.getMessage() for r in records if "espn league copies" in r.getMessage()]
    assert not any(LEAGUE in line or "account:" in line for line in said), said
    return said


def test_a_damaged_file_is_removed_and_the_server_works_from_memory(
    tmp_path: Path, accounts: dict[str, dict[str, str]], caplog: pytest.LogCaptureFixture
) -> None:
    jake = accounts["jake"]
    (tmp_path / COPIES_FILE).write_bytes(b"not a database" * 500)
    with server(tmp_path) as api:
        _send(api, jake)
        assert api.get(ROUTES + "waivers", headers=jake).status_code == 200
    assert len(_no_ids(caplog.records)) == 1


@time_machine.travel(IN_SEASON)
def test_another_key_opens_nothing(
    tmp_path: Path, accounts: dict[str, dict[str, str]], caplog: pytest.LogCaptureFixture
) -> None:
    jake = accounts["jake"]
    with server(tmp_path) as api:
        _send(api, jake)
    # A league's own page asks by a keyed tag, so the list is what meets the old rows.
    with server(tmp_path, data_key="x" * 40) as api:
        assert api.get("/api/v1/espn/leagues", headers=jake).json() == []
        assert api.get(ROUTES + "waivers", headers=jake).status_code == 404
    assert len(_no_ids(caplog.records)) == 1


def test_a_full_disk_only_loses_the_copy(
    tmp_path: Path,
    accounts: dict[str, dict[str, str]],
    caplog: pytest.LogCaptureFixture,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    jake = accounts["jake"]

    def full(*_: object) -> int:
        raise sqlite3.OperationalError("database or disk is full")

    monkeypatch.setattr(LeagueCopies, "_trim", full)
    with server(tmp_path) as api:
        said = api.post(ROUTES + "waivers", json=_snapshot("waivers"), headers=jake)
        assert said.status_code == 200
        assert api.get(ROUTES + "waivers", headers=jake).status_code == 200
    assert len(_no_ids(caplog.records)) == 2  # the week, and its scoring rules


@time_machine.travel(IN_SEASON)
def test_an_upload_this_code_cant_read_is_dropped(
    tmp_path: Path, accounts: dict[str, dict[str, str]]
) -> None:
    jake = accounts["jake"]
    with server(tmp_path) as api:
        _send(api, jake)
    with AccountStore(tmp_path / "accounts.sqlite3") as store:
        account = store.get("jake").id
    copies = LeagueCopies(tmp_path / COPIES_FILE, key=DataKey(DATA_KEY))
    copies.save(account, LEAGUE, Kind.WAIVERS, b'{"old": 1}', datetime.now(UTC))
    copies.close()
    with server(tmp_path) as api:
        assert api.get(ROUTES + "waivers", headers=jake).status_code == 404
        assert api.get(ROUTES + "rivalries", headers=jake).status_code == 200
    rows = sqlite3.connect(tmp_path / COPIES_FILE)
    assert rows.execute("SELECT COUNT(*) FROM copies WHERE kind = 'waivers'").fetchone() == (0,)
    rows.close()


@time_machine.travel(IN_SEASON)
def test_the_league_list_and_the_waiver_page_grade_no_season(
    tmp_path: Path, accounts: dict[str, dict[str, str]], monkeypatch: pytest.MonkeyPatch
) -> None:
    jake = accounts["jake"]
    with server(tmp_path) as api:
        _send(api, jake)

    async def graded(*_: object) -> None:
        raise AssertionError("graded a season")

    monkeypatch.setattr(transactions, "_grade", graded)
    opened: list[set[Kind]] = []
    load = LeagueCopies.load

    def counting(self: LeagueCopies, account: int, wanted: set[tuple[str, Kind]]) -> list[Copy]:
        opened.append({kind for _, kind in wanted})
        return load(self, account, wanted)

    monkeypatch.setattr(LeagueCopies, "load", counting)
    with server(tmp_path) as api:
        for _ in range(3):
            assert api.get("/api/v1/espn/leagues", headers=jake).status_code == 200
            assert api.get(ROUTES + "waivers", headers=jake).status_code == 200
            assert api.get("/api/v1/practice/espn-leagues", headers=jake).json() != []
    # Only what was asked for. The list looks at the league and lets it go again, so the
    # waiver page opens it once more; after that the file is not opened again.
    assert opened == [{Kind.WAIVERS}, {Kind.WAIVERS}, {Kind.PRACTICE}]


def test_the_list_names_a_league_that_another_page_is_opening(
    tmp_path: Path, accounts: dict[str, dict[str, str]], monkeypatch: pytest.MonkeyPatch
) -> None:
    """After a restart the League page asks for the list and for the league at once. Whichever
    comes first, the list has the league: without it the page said its read had expired."""
    jake = accounts["jake"]
    with server(tmp_path) as api:
        _send(api, jake)
    opening, go_on = threading.Event(), threading.Event()
    load = LeagueCopies.load

    def slow(self: LeagueCopies, account: int, wanted: set[tuple[str, Kind]]) -> list[Copy]:
        opening.set()
        assert go_on.wait(20)
        return load(self, account, wanted)

    monkeypatch.setattr(LeagueCopies, "load", slow)
    queued = Restorer._turn
    waiting = threading.Event()

    def turn(self: Restorer, account: int, *, background: bool) -> Any:
        if opening.is_set():
            waiting.set()  # the list has looked at the memory and now waits its turn
        return queued(self, account, background=background)

    monkeypatch.setattr(Restorer, "_turn", turn)
    with server(tmp_path) as api, ThreadPoolExecutor(2) as pool:
        page = pool.submit(api.get, ROUTES + "waivers", headers=jake)
        assert opening.wait(20)
        listed = pool.submit(api.get, "/api/v1/espn/leagues", headers=jake)
        assert waiting.wait(20)
        go_on.set()
        assert page.result(30).status_code == 200
        assert [one["leagueId"] for one in listed.result(30).json()] == [LEAGUE]


def test_an_upload_that_cant_be_graded_is_tried_once(
    tmp_path: Path, accounts: dict[str, dict[str, str]], monkeypatch: pytest.MonkeyPatch
) -> None:
    jake = accounts["jake"]
    with server(tmp_path) as api:
        _send(api, jake)
    tries: list[int] = []

    async def unusable(*_: object) -> None:
        tries.append(1)
        raise HTTPException(status_code=409, detail="no week has been played yet")

    monkeypatch.setattr(transactions, "_grade", unusable)
    with server(tmp_path) as api:
        for _ in range(4):
            assert api.get(ROUTES + "transactions", headers=jake).status_code == 404
    assert len(tries) == 1


def test_a_part_that_is_off_is_tried_again(store: LeagueCopies) -> None:
    store.save(1, "a", Kind.WAIVERS, b"x", _now())
    applied: list[str] = []

    async def work(_: object, __: str, copy: Copy, ___: float) -> Apply:
        if not applied:
            applied.append("failed")
            raise HTTPException(status_code=503, detail="off")
        return lambda: applied.append(copy.league_id)

    restorer = Restorer(store, work)

    async def ask_twice() -> None:
        for _ in range(3):
            await restorer.restore(FastAPI(), 1, "a", [Kind.WAIVERS])

    asyncio.run(ask_twice())
    assert applied == ["failed", "a"]


@pytest.mark.parametrize("meanwhile", ["deleted", "sent again"])
def test_what_happens_during_a_restore_wins(store: LeagueCopies, meanwhile: str) -> None:
    store.save(1, "a", Kind.WAIVERS, b"x", _now())
    applied: list[str] = []

    async def work(_: object, __: str, copy: Copy, ___: float) -> Apply:
        if meanwhile == "deleted":
            restorer.forget(1)
        else:
            restorer.fresh(1, "a", Kind.WAIVERS)
        return lambda: applied.append(copy.league_id)

    restorer = Restorer(store, work)
    asyncio.run(restorer.restore(FastAPI(), 1, "a", [Kind.WAIVERS]))
    assert applied == []


# ------------------------------------------------------------------- the store


@pytest.fixture
def store(tmp_path: Path) -> Iterator[LeagueCopies]:
    copies = LeagueCopies(tmp_path / COPIES_FILE, key=DataKey(DATA_KEY))
    yield copies
    copies.close()


def _now(**ago: float) -> datetime:
    return datetime.now(UTC) - timedelta(**ago)


def _all(store: LeagueCopies, account: int, league: str | None = None) -> list[Copy]:
    rows = store.rows(account) or set()
    tag = None if league is None else store.tag(league)
    return store.load(account, {row for row in rows if tag in (None, row[0])})


def test_expired_reads_leave_the_file(store: LeagueCopies) -> None:
    store.save(1, "a", Kind.WAIVERS, b"old", _now(days=8))
    store.save(1, "b", Kind.PRACTICE, b"kept", _now(days=8))
    store.save(1, "c", Kind.WAIVERS, b"new", _now())
    assert [c.league_id for c in _all(store, 1)] == ["b", "c"]
    assert store.count(1) == 2


def test_an_account_keeps_its_ten_newest_leagues(store: LeagueCopies) -> None:
    for n in range(12):
        store.save(1, str(n), Kind.WAIVERS, b"x", _now(minutes=20 - n))
    store.save(2, "0", Kind.WAIVERS, b"x", _now())
    assert [c.league_id for c in _all(store, 1)] == [str(n) for n in range(2, 12)]
    assert store.count(2) == 1
    assert store.delete_account(1) == 10
    assert (store.count(1), store.count(2)) == (0, 1)


@pytest.mark.parametrize(
    ("limit", "left_of_first"), [("MAX_ACCOUNT_BYTES", 2), ("MAX_TOTAL_BYTES", 1)]
)
def test_the_oldest_reads_go_past_the_size_limits(
    store: LeagueCopies, monkeypatch: pytest.MonkeyPatch, limit: str, left_of_first: int
) -> None:
    store.save(1, "a", Kind.WAIVERS, b"x", _now(minutes=3))
    size = store._db.execute("SELECT LENGTH(data) FROM copies").fetchone()[0]
    monkeypatch.setattr(league_copies, limit, int(size * 2.5))
    store.save(1, "b", Kind.WAIVERS, b"x", _now(minutes=2))
    store.save(2 if limit == "MAX_TOTAL_BYTES" else 1, "c", Kind.WAIVERS, b"x", _now())
    assert store.count(1) == left_of_first


def test_the_latest_read_replaces_the_one_before(store: LeagueCopies) -> None:
    store.save(1, "a", Kind.WAIVERS, b"first", _now(minutes=1))
    store.save(1, "a", Kind.WAIVERS, b"second", _now())
    assert [c.payload for c in _all(store, 1, "a")] == [b"second"]
    assert _all(store, 1, "other") == []


@pytest.mark.parametrize("my_week_out", [0, 12])
def test_a_guillotine_card_is_the_same_after_a_restart(
    tmp_path: Path,
    accounts: dict[str, dict[str, str]],
    my_week_out: int,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The made-up part: the real league read as a Knockout, my team in or out."""
    jake = accounts["jake"]
    # Kicker and defense values on both sides; the restarted server's first read is too slow.
    reads: Iterator[dict[str, float] | None] = iter([{}, None])

    async def read(*args: object) -> dict[str, float] | None:
        return next(reads, {})

    monkeypatch.setenv("ONTHECLOCK_ESPN_WAIVER_FORM", "true")
    monkeypatch.setattr(EspnForm, "read", read)
    upload = _snapshot("waivers")
    upload |= {"scoringType": "WEEKLY_ALL_PLAY_POINTS", "leagueType": 6, "period": 15}
    for team in upload["teams"]:
        team["eliminatedInWeek"] = my_week_out if team["id"] == upload["teamId"] else 0
    with server(tmp_path) as api:
        assert api.post(ROUTES + "waivers", json=upload, headers=jake).status_code == 200
        before = api.get(ROUTES + "waivers", headers=jake).json()
    assert before["guillotine"]["youAreOut"] is bool(my_week_out)
    if my_week_out:
        assert (before["moves"], before["streams"], before["budgetLeft"]) == ([], [], None)
    with server(tmp_path) as api:
        after = api.get(ROUTES + "waivers", headers=jake).json()
    before.pop("linesAt", None)
    after.pop("linesAt", None)
    assert after == before
