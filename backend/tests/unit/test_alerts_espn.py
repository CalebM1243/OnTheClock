"""Alerts for an ESPN league: the last read with newer Sleeper news, its age in the
message, and never silence when nothing was checked. The league is the captured one."""

from __future__ import annotations

import asyncio
import json
import zlib
from collections.abc import Iterator
from dataclasses import replace
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from ontheclock import main
from ontheclock.accounts import AccountStore
from ontheclock.adapters.sleeper.projections import SleeperStatRow
from ontheclock.alerts_push.espn import EspnReader, visit_note
from ontheclock.alerts_push.loop import Read
from ontheclock.alerts_push.store import League, PushStore
from ontheclock.config import Settings
from ontheclock.sealing import DataKey
from ontheclock.waivers.espn import EspnWaiverSnapshot
from ontheclock.waivers.espn_news import News
from ontheclock.waivers.espn_store import Kept
from tests.unit.test_alerts_loop import SUNDAY, World, at, slate
from tests.unit.test_espn_injury_news import (
    QB_OUT_AT_READ,
    SEASON,
    SNAPSHOT,
    WEEK,
    _index,
    _sleeper,
)

SATURDAY_NIGHT = at("2027-10-02", "21:10")
NOW = SUNDAY - timedelta(minutes=50)
SCHEDULE = replace(slate(BUF=SUNDAY), season=SEASON, week=WEEK)


def kept(read_at: datetime = SATURDAY_NIGHT, *, week: int = WEEK, body: Any = SNAPSHOT) -> Kept:
    return Kept(
        "11111111",
        SEASON,
        advice=None,  # type: ignore[arg-type]
        read_at=read_at,
        at=0.0,
        period=week,
        upload=zlib.compress(json.dumps(body).encode()),
    )


def news(
    status: dict[int, str] | None = None,
    *,
    age: timedelta = timedelta(),
    moved_on: bool = False,
) -> News:
    """Sleeper's news, read ``age`` ago, about these ESPN players."""
    rows = {}
    for espn_id, injury in (status or {}).items():
        pid = _sleeper(espn_id)
        rows[pid] = SleeperStatRow.model_validate(
            {
                "player_id": pid,
                "week": WEEK,
                "stats": {},
                "player": {
                    "injury_status": injury,
                    "news_updated": int((NOW - timedelta(minutes=5)).timestamp() * 1000),
                },
            }
        )
    return News(moved_on, rows, NOW - age, _index())


def read(found: Kept | None, told: News | None) -> Read:
    async def keeper(account: int, league_id: str) -> Kept | None:
        return found

    async def reporter(season: int, week: int, max_age: float) -> News | None:
        assert (season, week, max_age) == (SEASON, WEEK, 300.0)
        return told

    reader = EspnReader(keeper, reporter, clock=lambda: NOW)
    league = League("espn", "11111111", zone="America/Chicago")
    return asyncio.run(reader(1, league, SCHEDULE))


def test_a_fresh_read_says_how_old_it_is() -> None:
    found = read(kept(), news())
    assert found.week is not None
    assert found.note == "As of your ESPN visit Sat 8:10 PM."


def test_newer_sleeper_news_is_applied() -> None:
    before = EspnWaiverSnapshot.model_validate(SNAPSHOT)
    starter = next(
        s.player_id
        for s in before.lineup or ()
        if str(s.player_id) in _starting()
        and s.player_id != QB_OUT_AT_READ
        and _matched(s.player_id)
    )
    found = read(kept(), news({starter: "Out"}))
    assert found.week is not None
    assert found.week.players[str(starter)].injury == "Out"
    assert found.week.players[str(starter)].chance == 0.0


def _starting() -> set[str]:
    mine = next(t for t in SNAPSHOT["teams"] if t["id"] == SNAPSHOT["teamId"])
    return {str(p) for p in mine["starters"]}


def _matched(espn_id: int) -> bool:
    try:
        _sleeper(espn_id)
    except AssertionError:
        return False
    return True


@pytest.mark.parametrize(
    "found",
    [
        None,
        kept(week=WEEK - 1),
        replace(kept(), upload=b""),
    ],
)
def test_no_read_of_this_week_is_said(found: Kept | None) -> None:
    assert read(found, news()) == Read(missing=True)


def test_once_the_week_has_moved_on_it_is_no_read() -> None:
    assert read(kept(), news(moved_on=True)) == Read(missing=True)


def test_a_read_without_the_set_lineup_checked_nothing() -> None:
    teams = [{k: v for k, v in t.items() if k != "starters"} for t in SNAPSHOT["teams"]]
    body = {**SNAPSHOT, "teams": teams}
    body.pop("lineup", None)
    assert read(kept(body=body), news()) == Read(missing=True)


@pytest.mark.parametrize("told", [None, news(age=timedelta(hours=1))])
def test_without_current_news_only_a_read_made_just_now_counts(told: News | None) -> None:
    assert read(kept(), told) == Read(failed=True)
    assert read(kept(NOW - timedelta(minutes=10)), told).week is not None


def test_a_read_that_breaks_is_a_failed_read() -> None:
    assert read(replace(kept(), upload=b"junk"), news()) == Read(failed=True)


def test_the_time_is_the_persons_or_eastern_and_says_so() -> None:
    assert visit_note(SATURDAY_NIGHT, "America/Chicago").endswith("Sat 8:10 PM.")
    assert visit_note(SATURDAY_NIGHT, "").endswith("Sat 9:10 PM ET.")
    assert visit_note(SATURDAY_NIGHT, "Nowhere/Town").endswith("Sat 9:10 PM ET.")
    assert visit_note(at("2027-10-02", "00:05"), "America/New_York").endswith("Sat 12:05 AM.")


@pytest.fixture
def store(tmp_path: Path) -> Iterator[PushStore]:
    made = PushStore(tmp_path / "a.sqlite3", key=DataKey("d" * 44))
    yield made
    made.close()


def _world(store: PushStore, found: Read, *, teams: tuple[str, ...] = ()) -> World:
    world = World(store, slate(BUF=SUNDAY, MIA=SUNDAY, NYJ=at("2027-09-30", "20:15")), NOW)
    world.reads["5"] = found
    store.add(1, _phone())
    store.watch(1, League("espn", "5", teams=teams))
    return world


def _phone() -> Any:
    from tests.unit.test_alerts_loop import device

    return device("espn-phone")


def test_no_read_is_told_once_a_week_before_the_first_kickoff_that_matters(
    store: PushStore,
) -> None:
    world = _world(store, Read(missing=True), teams=("BUF",))
    world.now = at("2027-09-30", "19:00")
    world.run_to(at("2027-09-30", "20:15"))  # none of my players is on Thursday
    assert world.sent == []
    world.now = SUNDAY - timedelta(minutes=80)
    world.run_to(SUNDAY)
    assert world.bodies == ["Couldn't check your ESPN lineup, open the league on ESPN."]
    assert world.sent[0]["url"] == "/app/league/#lineup/espn/5"
    world.restart()
    world.now = SUNDAY - timedelta(minutes=80)
    world.run_to(SUNDAY)
    assert len(world.sent) == 1


def test_a_league_never_read_is_told_at_the_weeks_first_kickoff(store: PushStore) -> None:
    world = _world(store, Read(missing=True))
    world.now = at("2027-09-30", "19:00")
    world.run_to(at("2027-09-30", "20:15"))
    assert len(world.sent) == 1


def test_that_message_is_tried_again_if_it_does_not_get_out(store: PushStore) -> None:
    from ontheclock.alerts_push.webpush import Delivery

    world = _world(store, Read(missing=True))
    world.now = SUNDAY - timedelta(minutes=40)
    world.outcome = Delivery.FAILED
    world.run_to(SUNDAY - timedelta(minutes=35))
    assert store.leagues(1)[0].warned == 0
    world.outcome = Delivery.SENT
    world.run_to(SUNDAY)
    assert len(world.sent) == 1


def test_an_alert_from_a_read_ends_with_its_age(store: PushStore) -> None:
    from tests.unit.test_alerts_loop import a_out, week

    note = "As of your ESPN visit Sat 9:10 PM."
    world = _world(store, Read(week(a_out(), ["A"]), note=note))
    world.run_to(SUNDAY)
    assert world.bodies == [f"Player A is out. Start Player B (+8.4).\n{note}"]


def test_the_servers_reader_finds_what_the_extension_sent(tmp_path: Path) -> None:
    accounts = tmp_path / "accounts.sqlite3"
    with AccountStore(accounts, key=DataKey("d" * 44)) as held:
        account, key = held.create("jake")
    settings = Settings(
        environment="production",
        accounts_db=accounts,
        data_key="d" * 44,  # type: ignore[arg-type]
        espn_injury_news=False,
    )
    headers = {"Authorization": f"Bearer {key}"}
    body = {**SNAPSHOT}
    for _ in range(2):  # the second run restores the read from disk
        app = main.create_app(settings)
        with TestClient(app) as api:
            if body:
                answer = api.post(
                    "/api/v1/espn/leagues/11111111/waivers", json=body, headers=headers
                )
                assert answer.status_code == 200
                body = {}
            reader = main._espn_alert_reader(app)
            assert api.portal is not None
            found = api.portal.call(
                reader,
                account.id,
                League("espn", "11111111"),
                replace(SCHEDULE, kickoffs={}),
            )
            # No injury news here, and the read was made just now.
            assert found.week is not None
            assert found.week.mine.starters is not None
            assert found.note.startswith("As of your ESPN visit")
