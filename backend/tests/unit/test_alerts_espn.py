"""Alerts for an ESPN league: the last read with newer Sleeper news, its age in the
message, and never silence when nothing was checked. The league is the captured one."""

from __future__ import annotations

import asyncio
import contextlib
import json
import sqlite3
import zlib
from collections.abc import Iterator
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from fastapi.testclient import TestClient

from ontheclock import main
from ontheclock.accounts import AccountStore
from ontheclock.adapters.sleeper.projections import SleeperStatRow
from ontheclock.alerts_push import espn
from ontheclock.alerts_push import loop as alert_loop
from ontheclock.alerts_push.espn import EspnReader, read_note
from ontheclock.alerts_push.loop import Read
from ontheclock.alerts_push.store import League, PushStore
from ontheclock.alerts_push.words import OPEN_SATURDAY
from ontheclock.api.lineup import lineup_out
from ontheclock.api.waivers import espn_alert_week
from ontheclock.config import Settings
from ontheclock.lineups.advice import advise
from ontheclock.lineups.espn import espn_week
from ontheclock.lineups.league import LineupWeek
from ontheclock.main import create_app
from ontheclock.sealing import DataKey
from ontheclock.sessions.espn_players import PlayerListLimits, SleeperPlayerList
from ontheclock.waivers.espn import EspnWaiverSnapshot
from ontheclock.waivers.espn_news import EspnNews, News
from ontheclock.waivers.espn_store import Kept, LeagueShape
from ontheclock.waivers.service import WaiverService
from tests.unit.test_alerts_loop import SUNDAY, World, at, slate
from tests.unit.test_espn_injury_news import (
    QB_OUT_AT_READ,
    SEASON,
    SNAPSHOT,
    WEEK,
    _index,
    _sleeper,
)
from tests.unit.test_espn_projection_average import SCORED, Lines
from tests.unit.test_espn_projection_average import Sleeper as SleeperNumbers
from tests.unit.test_espn_projection_average import _payload as names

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


class NoGames:
    """The schedule, where a test needs none."""

    async def week(self, season: int, week: int) -> None:
        return None

    async def byes(self, season: int) -> dict[str, int]:
        return {}


def read(found: Kept | None, told: News | None, pages: Any = None) -> Read:
    async def keeper(account: int, league_id: str) -> Kept | None:
        return found

    async def reporter(season: int, week: int, max_age: float) -> News | None:
        assert (season, week, max_age) == (SEASON, WEEK, 300.0)
        return told

    app = create_app(Settings(espn_injury_news=True))
    app.state.game_lines = NoGames()

    async def week_of(snapshot: EspnWaiverSnapshot, read_at: datetime, latest: News | None) -> Any:
        return await espn_alert_week(app, snapshot, read_at, latest)

    reader = EspnReader(keeper, reporter, week_of, clock=lambda: NOW, pages=pages)
    league = League("espn", "11111111", zone="America/Chicago")
    return asyncio.run(reader(1, league, SCHEDULE))


def test_a_fresh_read_says_how_old_it_is() -> None:
    found = read(kept(), news())
    assert found.week is not None
    assert found.note == "As of ESPN at Sat 8:10 PM."
    assert found.read_at == kept().read_at


def _pages(name: str | None, league_id: str = "11111111") -> Any:
    """The pages kept for practice drafts, with one league called ``name``."""
    league = SimpleNamespace(settings=SimpleNamespace(name=name))

    async def pages(account: int) -> list[Any]:
        return [(SimpleNamespace(league_id=league_id, league=league), 0.0)]

    return pages


def _called(found: Kept, pages: Any) -> str:
    week = read(found, news(), pages).week
    assert week is not None
    return week.league_name


def test_an_espn_league_is_called_by_its_own_name() -> None:
    shape = LeagueShape(teams=10, lineup_slot_counts=(), guillotine=False, name="Neighbors")
    assert _called(replace(kept(), shape=shape), _pages("From the draft")) == "Neighbors"
    assert _called(kept(), _pages("From the draft")) == "From the draft"


def test_with_no_read_that_has_a_name_the_league_has_none() -> None:
    # The alert then goes by the person's team (loop.py).
    assert _called(kept(), None) == ""
    assert _called(kept(), _pages(None)) == ""
    assert _called(kept(), _pages("Another one", league_id="22")) == ""

    async def broken(account: int) -> list[Any]:
        raise OSError("disk")

    assert _called(kept(), broken) == ""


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
    assert replace(read(found, news()), last_week=0) == Read(missing=True, unopened=True)


def test_once_the_week_has_moved_on_it_is_no_read() -> None:
    assert read(kept(), news(moved_on=True)) == Read(missing=True, unopened=True)


def test_a_read_without_the_set_lineup_checked_nothing() -> None:
    teams = [{k: v for k, v in t.items() if k != "starters"} for t in SNAPSHOT["teams"]]
    body = {**SNAPSHOT, "teams": teams}
    body.pop("lineup", None)
    assert read(kept(body=body), news()) == Read(missing=True, outdated=True)


@pytest.mark.parametrize("told", [None, news(age=timedelta(hours=1))])
def test_without_current_news_only_a_read_made_just_now_counts(told: News | None) -> None:
    assert read(kept(), told) == Read(failed=True)
    assert read(kept(NOW - timedelta(minutes=10)), told).week is not None


def test_a_read_that_breaks_is_a_failed_read() -> None:
    assert read(replace(kept(), upload=b"junk"), news()) == Read(failed=True)


def test_the_time_is_the_persons_or_eastern_and_says_so() -> None:
    assert read_note(SATURDAY_NIGHT, "America/Chicago").endswith("Sat 8:10 PM.")
    assert read_note(SATURDAY_NIGHT, "").endswith("Sat 9:10 PM ET.")
    assert read_note(SATURDAY_NIGHT, "Nowhere/Town").endswith("Sat 9:10 PM ET.")
    assert read_note(at("2027-10-02", "00:05"), "America/New_York").endswith("Sat 12:05 AM.")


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


def test_an_old_extension_is_told_to_update_not_just_to_open(store: PushStore) -> None:
    world = _world(store, Read(missing=True, outdated=True))
    world.now = SUNDAY - timedelta(minutes=80)
    world.run_to(SUNDAY)
    assert world.bodies == [
        "Couldn't check your ESPN lineup. Update the Handcuff extension, "
        "then open the league on ESPN."
    ]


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

    note = "As of ESPN at Sat 9:10 PM."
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
            assert found.note.startswith("As of ESPN at")


BENCH_RECEIVER = 4600981


class Boosted(SleeperNumbers):
    """Sleeper expects far more of one bench receiver than ESPN does."""

    async def get_week_projections(self, season: str, week: int) -> list[SleeperStatRow]:
        rows = await super().get_week_projections(season, week)
        theirs = _sleeper(BENCH_RECEIVER)
        return [
            row.model_copy(update={"stats": {**row.stats, "rec": 60.0}})
            if row.player_id == theirs
            else row
            for row in rows
        ]


def test_an_alert_is_worked_out_as_the_lineup_tab_does_it(tmp_path: Path) -> None:
    accounts = tmp_path / "accounts.sqlite3"
    with AccountStore(accounts, key=DataKey("d" * 44)) as held:
        account, key = held.create("jake")
    settings = Settings(
        environment="production",
        accounts_db=accounts,
        data_key="d" * 44,  # type: ignore[arg-type]
        espn_injury_news=True,
        espn_projection_average=True,
    )

    async def players() -> Any:
        return names()

    app = create_app(settings)
    headers = {"Authorization": f"Bearer {key}"}
    with TestClient(app) as api:
        app.state.espn_news = EspnNews(
            WaiverService(Boosted(), in_season_form=False),  # type: ignore[arg-type]
            SleeperPlayerList(players, PlayerListLimits(min_players=0)),
        )
        app.state.game_lines = Lines()
        posted = api.post("/api/v1/espn/leagues/11111111/waivers", json=SCORED, headers=headers)
        assert posted.status_code == 200, posted.text
        tab = api.get("/api/v1/espn/leagues/11111111/lineup", headers=headers).json()
        assert api.portal is not None
        found = api.portal.call(
            main._espn_alert_reader(app),
            account.id,
            League("espn", "11111111"),
            replace(SCHEDULE, kickoffs={}),
        )
    assert found.week is not None
    mine = lineup_out(found.week).model_dump(mode="json", by_alias=True)
    for change in tab["changes"]:  # the tab also says when each man's game starts
        for side in ("start", "sit"):
            (change[side] or {}).pop("kickoff", None)
    assert mine["changes"] == tab["changes"]
    assert mine["holes"] == tab["holes"]
    # The choice turns on Sleeper's number: ESPN's alone would not start him.
    started = [c["start"]["playerId"] for c in tab["changes"] if c["start"] is not None]
    assert str(BENCH_RECEIVER) in started
    alone = advise(espn_week(EspnWaiverSnapshot.model_validate(SCORED), datetime.now(UTC)))
    assert str(BENCH_RECEIVER) not in [s.start for s in alone.changes]


def test_a_read_from_the_same_week_of_another_season_is_no_read() -> None:
    other = replace(read(replace(kept(), season=SEASON - 1), news()), last_week=0)
    assert other == Read(missing=True, unopened=True)


def test_news_that_cannot_be_matched_to_players_checks_nothing() -> None:
    unmatched = News(False, {}, NOW, None)
    assert read(kept(), unmatched) == Read(failed=True)


def test_a_read_that_never_returns_is_a_failed_read(monkeypatch: pytest.MonkeyPatch) -> None:
    async def never(*_: object) -> Any:
        await asyncio.sleep(30)

    monkeypatch.setattr(espn, "READ_SECONDS", 0.01)
    reader = EspnReader(never, never, never, clock=lambda: NOW)
    found = asyncio.run(asyncio.wait_for(reader(1, League("espn", "1"), SCHEDULE), 5))
    assert found == Read(failed=True)


def test_a_league_name_that_never_comes_does_not_cost_the_check(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The name is read last: with the pages slow (after a restart, say) the league is
    still checked before kickoff, under the person's team name."""

    async def never(account: int) -> list[Any]:
        await asyncio.sleep(30)
        return []

    monkeypatch.setattr(espn, "NAME_SECONDS", 0.05)
    monkeypatch.setattr(espn, "READ_SECONDS", 5.0)
    found = read(kept(), news(), never)
    assert not found.failed
    assert found.week is not None
    assert found.week.league_name == ""


def test_a_team_knocked_out_is_not_reported_as_unchecked() -> None:
    out = replace(espn_week(EspnWaiverSnapshot.model_validate(SNAPSHOT), NOW), out=True)
    out = replace(out, mine=replace(out.mine, starters=None))

    async def keeper(*_: object) -> Kept:
        return kept()

    async def reporter(*_: object) -> News:
        return news()

    async def week_of(*_: object) -> tuple[LineupWeek, datetime]:
        return out, NOW

    reader = EspnReader(keeper, reporter, week_of, clock=lambda: NOW)
    assert asyncio.run(reader(1, League("espn", "1"), SCHEDULE)).week == out


@pytest.mark.parametrize("stamp", [(2027, 3), (2026, 4)])
def test_told_once_a_week_not_once_ever(store: PushStore, stamp: tuple[int, int]) -> None:
    world = _world(store, Read(missing=True))
    season, week = stamp
    store.remember(1, League("espn", "5", warned=season * 100 + week))
    world.now = SUNDAY - timedelta(minutes=40)
    world.run_to(SUNDAY)
    assert len(world.sent) == 1


def test_the_zone_is_kept_and_an_older_record_still_opens(store: PushStore) -> None:
    store.watch(1, League("espn", "5", zone="America/Chicago", warned=202704))
    [saved] = store.leagues(1)
    assert (saved.zone, saved.warned) == ("America/Chicago", 202704)
    tag = store._league_key("espn", "5")
    before = {"platform": "espn", "leagueId": "5", "username": "u", "teams": [], "week": 4}
    sealed = store._key.seal_bytes(json.dumps(before).encode(), store._league_context(1, tag))
    with contextlib.closing(sqlite3.connect(store.path)) as db, db:
        db.execute("UPDATE leagues SET data = ?", (sealed,))
    assert store.leagues(1) == [League("espn", "5", "u", (), 4)]


def test_an_espn_league_is_turned_on_without_a_username(tmp_path: Path) -> None:
    accounts = tmp_path / "accounts.sqlite3"
    with AccountStore(accounts, key=DataKey("d" * 44)) as held:
        account, key = held.create("jake")
    app = create_app(
        Settings(environment="production", accounts_db=accounts, data_key="d" * 44)  # type: ignore[arg-type]
    )
    body = {"platform": "espn", "leagueId": "5", "timeZone": "America/Chicago", "on": True}
    with TestClient(app) as api:
        answer = api.post(
            "/api/v1/alerts/leagues", json=body, headers={"Authorization": f"Bearer {key}"}
        )
        assert answer.status_code == 200, answer.text
        [saved] = app.state.alerts_store.leagues(account.id)
    assert (saved.platform, saved.zone) == ("espn", "America/Chicago")


def test_the_server_gives_the_loop_an_espn_reader(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    given: dict[str, object] = {}

    class Spy(alert_loop.AlertLoop):
        def __init__(self, *args: Any, **kwargs: Any) -> None:
            super().__init__(*args, **kwargs)
            given.update(self.readers)

    monkeypatch.setattr(alert_loop, "AlertLoop", Spy)
    accounts = tmp_path / "accounts.sqlite3"
    with AccountStore(accounts, key=DataKey("d" * 44)) as held:
        held.create("jake")
    app = create_app(
        Settings(environment="production", accounts_db=accounts, data_key="d" * 44)  # type: ignore[arg-type]
    )
    with TestClient(app):
        pass
    assert isinstance(given["espn"], EspnReader)


# ----------------------------------------------- a league that has ended (issue #962)


def _read_in_week(read_week: int, final: int, slate_week: int) -> Read:
    """The league (last period ``final``) read in ``read_week``; the NFL week is now
    ``slate_week``."""
    body = {**SNAPSHOT, "period": read_week, "finalScoringPeriod": final}

    async def keeper(account: int, league_id: str) -> Kept:
        return kept(week=read_week, body=body)

    async def reporter(*_: object) -> News | None:
        return news()

    app = create_app(Settings(espn_injury_news=True))
    app.state.game_lines = NoGames()

    async def week_of(snapshot: EspnWaiverSnapshot, read_at: datetime, latest: News | None) -> Any:
        return await espn_alert_week(app, snapshot, read_at, latest)

    reader = EspnReader(keeper, reporter, week_of, clock=lambda: NOW)
    now_week = replace(SCHEDULE, week=slate_week)
    return asyncio.run(reader(1, League("espn", "11111111", zone="America/Chicago"), now_week))


def _messages(store: PushStore, found: Read) -> list[str]:
    """Everything the phone gets from Saturday evening to Sunday's kickoff."""
    world = World(store, slate(BUF=SUNDAY, MIA=SUNDAY), at("2027-10-02", "19:30"))
    world.reads["5"] = found
    store.add(1, _phone())
    store.watch(1, League("espn", "5", teams=("BUF",)))
    world.run_to(SUNDAY)
    return world.bodies


def test_a_league_that_ended_in_week_17_is_silent_in_week_18(store: PushStore) -> None:
    found = _read_in_week(read_week=17, final=17, slate_week=18)
    assert found == Read(last_week=SEASON * 100 + 17)  # not "missing": the league is over
    assert _messages(store, found) == []


def test_a_league_that_plays_in_week_18_with_a_week_17_read_is_still_told(
    store: PushStore,
) -> None:
    found = _read_in_week(read_week=17, final=18, slate_week=18)
    assert found.missing
    assert _messages(store, found) == [
        OPEN_SATURDAY,
        "Couldn't check your ESPN lineup, open the league on ESPN.",
    ]


def test_a_two_week_final_that_ended_in_week_16_is_silent_in_week_17() -> None:
    assert _read_in_week(read_week=16, final=16, slate_week=17) == Read(last_week=SEASON * 100 + 16)


def test_a_read_from_another_season_or_one_that_cannot_be_read_is_as_before() -> None:
    body = {**SNAPSHOT, "season": SEASON - 1, "period": 17, "finalScoringPeriod": 17}

    async def old_season(account: int, league_id: str) -> Kept:
        return replace(kept(week=17, body=body), season=SEASON - 1)

    async def broken(account: int, league_id: str) -> Kept:
        return replace(kept(week=17), upload=zlib.compress(b"not json"))

    async def reporter(*_: object) -> News | None:
        return news()

    async def week_of(*_: object) -> Any:
        raise AssertionError("nothing is read")

    for keeper in (old_season, broken):
        reader = EspnReader(keeper, reporter, week_of, clock=lambda: NOW)
        found = asyncio.run(reader(1, League("espn", "1"), replace(SCHEDULE, week=18)))
        assert found.missing


@pytest.mark.parametrize(("over", "asked"), [(True, False), (False, True)])
def test_an_expired_read_of_a_finished_league_is_not_asked_to_be_opened(
    over: bool, asked: bool
) -> None:
    async def expired(account: int, league_id: str) -> None:
        return None

    async def ended(account: int, league_id: str) -> int:
        return SEASON * 100 + WEEK - 1 if over else 0

    async def unused(*_: Any) -> Any:
        raise AssertionError("nothing to work out")

    reader = EspnReader(expired, unused, unused, ended=ended)
    found = asyncio.run(reader(1, League("espn", "11111111"), SCHEDULE))
    assert found.unopened is asked
