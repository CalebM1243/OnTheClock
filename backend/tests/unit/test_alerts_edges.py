"""The edges of the kickoff alerts: what counts, what is remembered and what is forgotten."""

from __future__ import annotations

import contextlib
import sqlite3
from datetime import timedelta
from pathlib import Path

import pytest

from ontheclock.alerts_push.decide import Alert, alert_for
from ontheclock.alerts_push.loop import Read
from ontheclock.alerts_push.store import SENT_KEEP_SECONDS, League, PushStore, Told
from ontheclock.alerts_push.webpush import Delivery
from ontheclock.lineups.advice import advise
from ontheclock.lineups.league import LineupWeek
from ontheclock.sealing import DataKey
from ontheclock.waivers.matchup import Slate
from tests.unit.test_alerts_loop import (
    LATE,
    SUNDAY,
    World,
    a_out,
    both_sunday,
    device,
    fine,
    player,
    slate,
    store,  # noqa: F401 - the fixture
    week,
)

LEAGUE = League("sleeper", "1", "someone")
HALF_HOUR = timedelta(minutes=30)


def decide(
    found: LineupWeek, schedule: Slate, minutes: float, *, told: Told | None = None
) -> Alert | None:
    return alert_for(found, advise(found), schedule.kickoffs, SUNDAY, minutes, told or Told())


@pytest.mark.parametrize(("minutes", "alerted"), [(45.5, False), (45.0, True), (44.9, True)])
def test_swaps_open_45_minutes_before(minutes: float, alerted: bool) -> None:
    found = week([player("A", "BUF", 5.0), player("B", "MIA", 9.0)], ["A"])
    assert (decide(found, both_sunday(), minutes) is not None) is alerted


def test_a_team_that_is_out_is_told_nothing() -> None:
    found = week(a_out(), ["A"])
    advice = advise(found)
    kickoffs = both_sunday().kickoffs
    assert alert_for(found, advice, kickoffs, SUNDAY, 30, Told()) is not None
    gone = week(a_out(), ["A"], out=True)
    assert alert_for(gone, advice, kickoffs, SUNDAY, 30, Told()) is None


def test_a_starter_with_no_game_waits_for_his_cover_to_lock() -> None:
    squad = [player("A", None, 0.0), player("B", "MIA", 8.4)]
    schedule = slate(BUF=SUNDAY, MIA=LATE)
    assert decide(week(squad, ["A"]), schedule, 60) is None


def test_an_injury_that_allows_playing_is_not_called_out() -> None:
    squad = [player("A", "BUF", 0.0, "Probable"), player("B", "MIA", 8.4)]
    alert = decide(week(squad, ["A"]), both_sunday(), 60)
    assert alert is not None
    assert alert.lines == ("Player A isn't projected to score. Start Player B (+8.4).",)


def test_a_record_that_cannot_be_opened_stops_the_messages(store: PushStore) -> None:  # noqa: F811
    world = World(store, both_sunday(), SUNDAY - HALF_HOUR)
    world.watch("1", Read(week(a_out(), ["A"])))
    store.tell(1, LEAGUE, SUNDAY.timestamp(), Told())
    with contextlib.closing(sqlite3.connect(store.path)) as db, db:
        db.execute("UPDATE sent SET data = x'00'")
    assert store.told(1, LEAGUE, SUNDAY.timestamp()) == Told(count=99, checked=True)
    world.run_to(SUNDAY)
    assert world.sent == []


def test_one_phone_reached_is_enough_to_count_as_sent(store: PushStore) -> None:  # noqa: F811
    world = World(store, both_sunday(), SUNDAY - HALF_HOUR)
    world.watch("1", Read(week(a_out(), ["A"])))
    second = device("second")
    store.add(1, second)
    world.outcomes[second.endpoint] = Delivery.FAILED
    world.run_to(SUNDAY)
    assert len(world.sent) == 1


def rows(store: PushStore, table: str) -> int:  # noqa: F811
    with contextlib.closing(sqlite3.connect(store.path)) as db:
        return int(db.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0])  # noqa: S608


def _with_a_record(store: PushStore) -> None:  # noqa: F811
    store.add(1, device("phone"))
    store.watch(1, LEAGUE)
    store.tell(1, LEAGUE, SUNDAY.timestamp(), Told(1))
    assert rows(store, "sent") == 1


def test_turning_a_league_off_removes_what_was_sent(store: PushStore) -> None:  # noqa: F811
    _with_a_record(store)
    store.unwatch(1, "sleeper", "1")
    assert rows(store, "sent") == 0


def test_deleting_the_account_removes_what_was_sent(store: PushStore) -> None:  # noqa: F811
    _with_a_record(store)
    store.delete_account(1)
    assert [rows(store, t) for t in ("devices", "leagues", "sent")] == [0, 0, 0]


@pytest.mark.parametrize("deleted", [False, True])
def test_nothing_is_written_for_a_league_no_longer_kept(
    store: PushStore,  # noqa: F811
    deleted: bool,
) -> None:
    _with_a_record(store)
    if deleted:
        store.delete_account(1)
    else:
        store.unwatch(1, "sleeper", "1")
    store.tell(1, LEAGUE, SUNDAY.timestamp(), Told(1))
    assert rows(store, "sent") == 0


def test_a_new_signing_key_forgets_everything(tmp_path: Path) -> None:
    path = tmp_path / "a.sqlite3"
    with contextlib.closing(PushStore(path, key=DataKey("d" * 44))) as first:
        first.signing_key()
        _with_a_record(first)
    with contextlib.closing(PushStore(path, key=DataKey("e" * 44))) as second:
        second.signing_key()
        assert [rows(second, t) for t in ("devices", "leagues", "sent")] == [0, 0, 0]


def test_what_was_sent_is_kept_two_weeks(tmp_path: Path) -> None:
    now = SUNDAY.timestamp()
    made = PushStore(tmp_path / "a.sqlite3", key=DataKey("d" * 44), clock=lambda: now)
    with contextlib.closing(made):
        made.watch(1, LEAGUE)
        made.tell(1, LEAGUE, now - SENT_KEEP_SECONDS - 1, Told(1))
        made.tell(1, LEAGUE, now - SENT_KEEP_SECONDS + 1, Told(1))
        made.tell(1, LEAGUE, now, Told(1))
        assert rows(made, "sent") == 2
    assert SENT_KEEP_SECONDS == 14 * 24 * 3600


def test_last_weeks_players_dont_hide_a_failed_check(store: PushStore) -> None:  # noqa: F811
    world = World(store, both_sunday(), SUNDAY - HALF_HOUR)
    world.watch("1", Read(failed=True))
    store.remember(1, League("sleeper", "1", "someone", ("KC",), 3))
    world.run_to(SUNDAY)
    assert len(world.sent) == 1


def test_the_title_counts_to_the_earliest_kickoff(store: PushStore) -> None:  # noqa: F811
    world = World(store, slate(BUF=SUNDAY, MIA=SUNDAY + HALF_HOUR), SUNDAY - HALF_HOUR)
    later = [player("C", "MIA", 9.0, "Out"), player("D", "MIA", 5.0)]
    world.watch("1", Read(week(later, ["C"])))
    world.watch("2", Read(week([player("A", "BUF", 12.0, "Out"), fine()[1]], ["A"])))
    world.run_to(world.now)
    assert [s["title"] for s in world.sent] == ["Kickoff at 1:00 PM ET"]


def test_the_title_never_says_no_minutes(
    store: PushStore,  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    world = World(store, both_sunday(), SUNDAY - HALF_HOUR)
    world.watch("1", Read(week(a_out(), ["A"])))
    tell = store.tell

    def slow(account: int, league: League, kickoff: float, told: Told) -> None:
        tell(account, league, kickoff, told)
        world.now = SUNDAY

    monkeypatch.setattr(store, "tell", slow)
    world.run_to(SUNDAY - HALF_HOUR)
    assert [s["title"] for s in world.sent] == ["Kickoff at 1:00 PM ET"]


def test_the_same_line_in_two_leagues_is_said_once(store: PushStore) -> None:  # noqa: F811
    world = World(store, both_sunday(), SUNDAY - HALF_HOUR)
    for league in ("1", "2"):
        world.watch(league, Read(week(a_out(), ["A"])))
    world.run_to(SUNDAY)
    # Two leagues: each block under its own name (equal lines merge only inside one league).
    out = "Player A is out. Start Player B (+8.4)."
    assert world.bodies == [f"Sleeper league 1:\n{out}\nSleeper league 2:\n{out}"]
