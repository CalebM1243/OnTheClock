"""A league that has not drafted keeps its ESPN reads for weeks, and a read that ran out
says so (issue #997). Fixed clocks throughout."""

from __future__ import annotations

import asyncio
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any, cast

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from ontheclock.accounts import AccountStore
from ontheclock.keep_seconds import UNDRAFTED_SECONDS, WEEK_SECONDS, keep_for
from ontheclock.league_copies import COPIES_FILE, Kind, LeagueCopies
from ontheclock.scouting.report import ScoutingReport
from ontheclock.scouting.store import ReportStore
from ontheclock.sealing import DataKey
from tests.unit.test_league_copies import DATA_KEY, LEAGUE, ROUTES, _snapshot, server

DAY = 24 * 3600.0


def test_how_long_a_read_lives() -> None:
    assert keep_for(False) == UNDRAFTED_SECONDS == 100 * DAY
    assert keep_for(True) == keep_for(None) == WEEK_SECONDS == 7 * DAY


# ------------------------------------------------------------------ the file


class Clock:
    def __init__(self) -> None:
        self.now = datetime(2027, 8, 1, tzinfo=UTC)

    def __call__(self) -> float:
        return self.now.timestamp()

    def pass_days(self, days: float) -> None:
        self.now += timedelta(days=days)


@pytest.fixture
def clock() -> Clock:
    return Clock()


@pytest.fixture
def copies(tmp_path: Path, clock: Clock) -> Iterator[LeagueCopies]:
    store = LeagueCopies(tmp_path / COPIES_FILE, key=DataKey(DATA_KEY), clock=clock)
    yield store
    store.close()


def _kept(store: LeagueCopies, kind: Kind) -> bool:
    return any(k is kind for _, k in store.rows(1) or set())


@pytest.mark.parametrize(
    ("kind", "days", "kept"),
    [
        (Kind.WAIVERS_PRE, 6, True),
        (Kind.WAIVERS_PRE, 8, True),
        (Kind.WAIVERS_PRE, 46, True),
        (Kind.WAIVERS_PRE, 99, True),
        (Kind.WAIVERS_PRE, 101, False),
        (Kind.SCOUTING_PRE, 8, True),
        (Kind.SCOUTING_PRE, 101, False),
        (Kind.WAIVERS, 6, True),
        (Kind.WAIVERS, 8, False),
        (Kind.SCOUTING, 8, False),
    ],
)
def test_the_file_keeps_each_kind_as_long_as_it_lives(
    copies: LeagueCopies, clock: Clock, kind: Kind, days: int, kept: bool
) -> None:
    copies.save(1, "a", kind, b"x", clock.now)
    clock.pass_days(days)
    assert _kept(copies, kind) is kept


def test_a_draft_seen_puts_the_usual_limit_back(copies: LeagueCopies, clock: Clock) -> None:
    copies.save(1, "a", Kind.WAIVERS_PRE, b"before", clock.now)
    clock.pass_days(20)
    copies.save(1, "a", Kind.WAIVERS, b"after", clock.now)
    rows = copies.rows(1) or set()
    assert [kind for _, kind in rows] == [Kind.WAIVERS]
    clock.pass_days(8)
    assert copies.rows(1) == set()


def test_a_read_that_ran_out_is_told_apart_from_one_never_sent(
    copies: LeagueCopies, clock: Clock
) -> None:
    assert not copies.ran_out(1, "a", "waivers")
    copies.save(1, "a", Kind.WAIVERS_PRE, b"x", clock.now)
    clock.pass_days(85)
    assert not copies.ran_out(1, "a", "waivers")  # still kept
    clock.pass_days(16)
    assert copies.ran_out(1, "a", "waivers")
    assert not copies.ran_out(1, "a", "scouting")  # another read
    assert not copies.ran_out(1, "other", "waivers")  # another league
    assert not copies.ran_out(2, "a", "waivers")  # another account
    copies.save(1, "a", Kind.WAIVERS, b"new", clock.now)
    assert not copies.ran_out(1, "a", "waivers")  # a newer read ends it


def test_the_marker_holds_no_league_or_player_and_goes_with_the_account(
    copies: LeagueCopies, clock: Clock, tmp_path: Path
) -> None:
    copies.save(1, "12345678", Kind.SCOUTING, b"x", clock.now)
    clock.pass_days(8)
    assert copies.ran_out(1, "12345678", "scouting")
    copies.close()
    raw = b"".join(p.read_bytes() for p in tmp_path.glob(COPIES_FILE + "*"))
    assert b"12345678" not in raw
    reopened = LeagueCopies(tmp_path / COPIES_FILE, key=DataKey(DATA_KEY), clock=clock)
    try:
        assert reopened.ran_out(1, "12345678", "scouting")  # across a restart
        reopened.delete_account(1)
        assert not reopened.ran_out(1, "12345678", "scouting")
    finally:
        reopened.close()


def test_the_marker_is_forgotten_after_a_year(copies: LeagueCopies, clock: Clock) -> None:
    copies.save(1, "a", Kind.WAIVERS, b"x", clock.now)
    clock.pass_days(8)
    assert copies.ran_out(1, "a", "waivers")
    clock.pass_days(366)
    assert not copies.ran_out(1, "a", "waivers")


# ----------------------------------------------------------- the memory stores


def test_the_scouting_store_keeps_each_report_as_long_as_it_was_given() -> None:
    now = [0.0]
    store = ReportStore(monotonic=lambda: now[0])
    report = ScoutingReport(platform="espn", seasons_read=(), teams=0, leaguemates=())
    store.put("me", "pre", report, keep=UNDRAFTED_SECONDS)
    store.put("me", "drafted", report)
    now[0] = 8 * DAY
    assert store.get("me", "pre") is report
    assert store.get("me", "drafted") is None
    now[0] = 99 * DAY
    assert store.get("me", "pre") is report
    now[0] = 101 * DAY
    assert store.get("me", "pre") is None


# --------------------------------------------------------------- the whole server


def _send(
    api: TestClient, who: dict[str, str], *, drafted: bool | None, empty: bool = False
) -> None:
    for name in ("waivers", "scouting"):
        body = _snapshot(name)
        if empty and name == "waivers":  # week 1, every roster empty
            body["period"] = 1
            for team in body["teams"]:
                team["players"], team["reserve"], team["starters"] = [], [], None
        if drafted is None:
            body.pop("drafted", None)  # an older extension
        else:
            body["drafted"] = drafted
        said = api.post(ROUTES + name, json=body, headers=who)
        assert said.status_code == 200, (name, said.text)


def _age(tmp_path: Path, days: float) -> None:
    """Make what the file holds ``days`` older (the server is stopped)."""
    store = LeagueCopies(tmp_path / COPIES_FILE, key=DataKey(DATA_KEY))
    try:
        rows = store.rows(1) or set()
        for copy in store.load(1, rows):
            store.save(
                1, copy.league_id, copy.kind, copy.payload, copy.read_at - timedelta(days=days)
            )
    finally:
        store.close()


def _answers(api: TestClient, who: dict[str, str]) -> dict[str, Any]:
    leagues = api.get("/api/v1/espn/leagues", headers=who)
    waivers = api.get(ROUTES + "waivers", headers=who)
    scouting = api.get(ROUTES + "scouting", headers=who)
    return {
        "leagues": [one["leagueId"] for one in leagues.json()],
        "waivers": waivers.status_code,
        "scouting": scouting.status_code,
        "lineup": api.get(ROUTES + "lineup", headers=who).status_code,
        "trades": api.get(ROUTES + "trade-league", headers=who).status_code,
        "waivers_text": waivers.json().get("detail", ""),
        "scouting_text": scouting.json().get("detail", ""),
    }


@pytest.fixture
def who(tmp_path: Path) -> dict[str, str]:
    with AccountStore(tmp_path / "accounts.sqlite3", key=DataKey(DATA_KEY)) as accounts:
        return {"Authorization": f"Bearer {accounts.create('jake')[1]}"}


def test_a_league_before_its_draft_is_still_listed_after_a_week(
    tmp_path: Path, who: dict[str, str]
) -> None:
    with server(tmp_path) as api:
        _send(api, who, drafted=False)
    _age(tmp_path, 9)
    with server(tmp_path) as api:
        found = _answers(api, who)
    assert found["leagues"] == [LEAGUE]
    assert found["scouting"] == 200  # the report, with its age
    # In season it would be a read from before the draft: no advice from it.
    assert found["waivers"] == 409
    assert "before its draft" in found["waivers_text"]


def test_after_100_days_it_says_expired_not_never_read(tmp_path: Path, who: dict[str, str]) -> None:
    with server(tmp_path) as api:
        _send(api, who, drafted=False)
    _age(tmp_path, 99)
    with server(tmp_path) as api:
        assert _answers(api, who)["leagues"] == [LEAGUE]  # read on 1 July, back in August
    _age(tmp_path, 2)
    with server(tmp_path) as api:
        found = _answers(api, who)
    assert found["leagues"] == []
    assert (found["waivers"], found["scouting"]) == (410, 410)
    # Every page that reads the same upload says the same.
    assert (found["lineup"], found["trades"]) == (410, 410)
    assert "expired" in found["waivers_text"]
    assert "expired" in found["scouting_text"]


def test_a_league_that_never_sent_anything_says_never_read(
    tmp_path: Path, who: dict[str, str]
) -> None:
    with server(tmp_path) as api:
        found = _answers(api, who)
    assert (found["waivers"], found["scouting"]) == (404, 404)
    assert (found["lineup"], found["trades"]) == (404, 404)
    assert "No ESPN read" in found["scouting_text"]


@pytest.mark.parametrize("sent", [True, None])
def test_a_drafted_league_or_an_older_extension_keeps_a_week(
    tmp_path: Path, who: dict[str, str], sent: bool | None
) -> None:
    with server(tmp_path) as api:
        _send(api, who, drafted=sent)
    _age(tmp_path, 6)
    with server(tmp_path) as api:
        assert _answers(api, who)["scouting"] == 200
    _age(tmp_path, 2)
    with server(tmp_path) as api:
        found = _answers(api, who)
    assert found["leagues"] == []
    assert (found["waivers"], found["scouting"]) == (410, 410)


def test_a_draft_seen_after_weeks_puts_the_week_back(tmp_path: Path, who: dict[str, str]) -> None:
    with server(tmp_path) as api:
        _send(api, who, drafted=False)
    _age(tmp_path, 20)
    with server(tmp_path) as api:
        _send(api, who, drafted=True)
    _age(tmp_path, 8)
    with server(tmp_path) as api:
        assert _answers(api, who)["leagues"] == []


def test_deleting_the_account_removes_the_reads_and_the_markers(
    tmp_path: Path, who: dict[str, str]
) -> None:
    with server(tmp_path) as api:
        _send(api, who, drafted=False)
        said = api.request("DELETE", "/api/v1/account", json={"confirm": "jake"}, headers=who)
        assert said.status_code == 200, said.text
    store = LeagueCopies(tmp_path / COPIES_FILE, key=DataKey(DATA_KEY))
    try:
        assert store.count(1) == 0
        assert not store.ran_out(1, LEAGUE, "waivers")
    finally:
        store.close()


# ------------------------------------------- which answer decides "has it drafted"


class Monotonic:
    def __init__(self) -> None:
        self.value = 1000.0

    def __call__(self) -> float:
        return self.value

    def pass_days(self, days: float) -> None:
        self.value += days * DAY


@contextmanager
def _posted(
    clock: Monotonic, flag: bool | None, *, empty: bool = False, period: int | None = None
) -> Iterator[tuple[TestClient, str]]:
    """A server whose ESPN waivers store runs on ``clock``, after one read of the test
    league: ESPN's ``drafted`` flag (``None``: an older extension sends none), with every
    roster empty or not."""
    from ontheclock.config import Settings
    from ontheclock.main import create_app
    from ontheclock.waivers.espn import EspnWaiverSnapshot
    from ontheclock.waivers.espn_store import EspnWaiverStore
    from tests.unit.test_waiver_espn import LEAGUE as ESPN
    from tests.unit.test_waiver_espn import _snapshot as espn_snapshot

    body = EspnWaiverSnapshot.model_validate(espn_snapshot()).model_dump(by_alias=True)
    body.pop("drafted", None)
    if flag is not None:
        body["drafted"] = flag
    if period is not None:
        body["period"] = period
    if empty:
        for team in body["teams"]:
            team["players"], team["reserve"], team["starters"] = [], [], None
    api = TestClient(create_app(Settings(environment="test", api_requests_per_minute=100_000)))
    with api:
        api.app.state.espn_waivers = EspnWaiverStore(monotonic=clock)  # type: ignore[attr-defined]
        sent = api.post(f"/api/v1/espn/leagues/{ESPN}/waivers", json=body)
        assert sent.status_code == 200, sent.text
        yield api, ESPN


@pytest.mark.parametrize(
    ("flag", "empty", "period", "lives_days"),
    [
        (False, False, 1, 100),  # a keeper league: players on rosters, ESPN says not drafted
        (True, True, 1, 7),  # ESPN's flag over the empty rosters
        (None, True, 1, 100),  # an older extension, empty before week 2
        (None, False, 1, 7),  # an older extension, players on teams
        (None, True, 5, 7),  # an older extension, an empty read in season says nothing
    ],
)
def test_one_answer_decides_how_long_a_read_lives(
    flag: bool | None, empty: bool, period: int, lives_days: int
) -> None:
    clock = Monotonic()
    with _posted(clock, flag, empty=empty, period=period) as (api, league):
        clock.pass_days(lives_days - 1)
        assert [one["leagueId"] for one in api.get("/api/v1/espn/leagues").json()] == [league]
        clock.pass_days(1.5)
        assert api.get("/api/v1/espn/leagues").json() == []


def test_a_read_from_before_the_draft_gives_no_advice_after_a_week_but_does_before() -> None:
    from ontheclock.api.waivers import espn_tab

    clock = Monotonic()
    with _posted(clock, False) as (api, league):
        clock.pass_days(6)
        assert api.get(f"/api/v1/espn/leagues/{league}/waivers").status_code == 200
        # The test client's reads are kept under "testclient". The phone alerts get a
        # read now, so the None on day 9 means something.
        assert asyncio.run(espn_tab(cast(FastAPI, api.app), "testclient", league)) is not None
        clock.pass_days(3)  # day 9
        said = api.get(f"/api/v1/espn/leagues/{league}/waivers")
        assert said.status_code == 409
        assert "before its draft" in said.json()["detail"]
        assert api.get("/api/v1/espn/leagues").json()[0]["drafted"] is False  # still listed
        # The phone alerts see no read, not an error.
        assert asyncio.run(espn_tab(cast(FastAPI, api.app), "testclient", league)) is None


def test_an_older_extensions_empty_week_1_read_is_saved_as_before_the_draft(
    tmp_path: Path, who: dict[str, str]
) -> None:
    """No flag, every roster empty in week 1: 100 days in memory and, the same, on the
    volume after a restart (the kind saved on disk follows the same answer)."""
    with server(tmp_path) as api:
        _send(api, who, drafted=None, empty=True)
    store = LeagueCopies(tmp_path / COPIES_FILE, key=DataKey(DATA_KEY))
    try:
        assert {kind for _, kind in store.rows(1) or set()} >= {Kind.WAIVERS_PRE}
    finally:
        store.close()
    _age(tmp_path, 20)
    with server(tmp_path) as api:
        assert _answers(api, who)["leagues"] == [LEAGUE]
