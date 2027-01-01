"""The message when a player on your team is ruled out or back (issue #2106,
docs/ALERTS.md): what is news, when it waits, and never twice."""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import replace
from datetime import datetime, timedelta
from pathlib import Path

import pytest

from ontheclock.alerts_push.loop import Read
from ontheclock.alerts_push.status_news import (
    MAX_KEPT,
    MAX_KEY,
    Hold,
    Memory,
    Sighting,
    already_said,
    grade,
    line,
    look,
)
from ontheclock.alerts_push.store import League, Message, PushStore
from ontheclock.alerts_push.webpush import Delivery
from ontheclock.sealing import DataKey
from ontheclock.waivers.live import LivePlayer
from ontheclock.waivers.matchup import Slate
from tests.unit.test_alerts_loop import SUNDAY, World, at, device, player, slate, week

WED = at("2027-09-29", "10:00")
NEXT = at("2027-10-10", "13:00")


# ---------------------------------------------------------------- what is news


@pytest.mark.parametrize(
    ("injury", "found"),
    [
        (None, ""),
        ("", ""),
        ("Questionable", ""),
        ("Doubtful", "doubtful"),
        ("Out", "out"),
        ("IR", "ir"),
        ("INJURY_RESERVE", "ir"),
        ("PUP", "pup"),
        ("Sus", "suspended"),
        ("NA", "away"),
        ("DNR", "away"),
    ],
)
def test_the_statuses_that_matter(injury: str | None, found: str) -> None:
    assert grade(injury) == found


def _once(was: str, now: str, **memory: object) -> list[str]:
    before = Memory(2027, 0.0, {"a": was}, **memory)  # type: ignore[arg-type]
    return [s.grade for s in look(before, [Sighting("a", now)], 4, "d1", lambda *_: "tell")[1]]


def test_a_change_to_a_bad_status_or_back_is_news() -> None:
    assert _once("", "out") == ["out"]
    assert _once("out", "ir") == ["ir"]
    assert _once("out", "") == [""]
    assert _once("", "") == []
    assert _once("out", "out") == []


def test_one_not_seen_before_only_sets_the_starting_point() -> None:
    fresh, news = look(Memory(2027), [Sighting("a", "out")], 4, "d1", lambda *_: "tell")
    assert (fresh.known, news) == ({"a": "out"}, [])


def test_told_once_a_week_and_once_a_day() -> None:
    told = {"a": (4, "out", "d1")}
    assert _once("", "out", told=told) == []  # back and out again the same week
    assert _once("out", "", told=told) == []  # back the day it was told: tomorrow
    before = Memory(2027, 0.0, {"a": "out"}, told)
    kept, news = look(before, [Sighting("a", "")], 4, "d1", lambda *_: "tell")
    assert (kept.known["a"], news) == ("out", [])
    assert [s.grade for s in look(kept, [Sighting("a", "")], 4, "d2", lambda *_: "tell")[1]] == [""]


def test_a_held_change_waits_and_an_accepted_one_is_silent() -> None:
    before = Memory(2027, 0.0, {"a": ""})
    waits = look(before, [Sighting("a", "out")], 4, "d1", lambda *_: "wait")
    assert (waits[0].known["a"], waits[1]) == ("", [])
    takes = look(before, [Sighting("a", "out")], 4, "d1", lambda *_: "accept")
    assert (takes[0].known["a"], takes[1]) == ("out", [])


def test_the_words() -> None:
    out = Sighting("a", "out", "Out")
    assert line("Achane", out, "Sunday", unsure=False, fill="Ford") == (
        "Achane is out for Sunday. Your best fill-in: Ford on your bench."
    )
    assert line("Achane", Sighting("a", "ir"), "Sunday", unsure=False, fill=None) == (
        "Achane is on IR."
    )
    assert line("Achane", out, "", unsure=True, fill="See free agents.") == (
        "Achane is out, if you still have him. See free agents."
    )
    assert line("Achane", Sighting("a", ""), "Sunday", unsure=False, fill=None) == (
        "Achane is back."
    )
    hurt = Sighting("a", "", "Questionable")
    assert line("Achane", hurt, "", unsure=False, fill=None) == "Achane is questionable now."
    assert already_said(["Sunday\nAchane is out."], "Achane", "out")
    assert not already_said(["Achane is fine.\nFord is out."], "Achane", "out")
    assert not already_said(["Achane is out."], "Achane", "")


# ---------------------------------------------------------------- the check


@pytest.fixture
def store(tmp_path: Path) -> Iterator[PushStore]:
    made = PushStore(tmp_path / "a.sqlite3", key=DataKey("d" * 44))
    yield made
    made.close()


def team(injury: str | None = None, *, bench: str | None = None) -> list[LivePlayer]:
    return [player("A", "BUF", 12.0, injury), player("B", "MIA", 8.4, bench)]


def read(players: list[LivePlayer], **more: object) -> Read:
    return Read(replace(week(players, ["A"]), **more))  # type: ignore[arg-type]


def world(store: PushStore, start: datetime = WED, league_id: str = "1") -> World:
    made = World(store, slate(BUF=SUNDAY, MIA=SUNDAY), start)
    watch(made, league_id)
    return made


def watch(made: World, league_id: str, *, platform: str = "sleeper", status: bool = True) -> None:
    made.reads[league_id] = read(team())
    made.store.add(1, device("phone1"))
    made.store.watch(1, League(platform, league_id, "someone", kickoff=False, status=status))


def check(made: World, minutes: int = 35) -> None:
    """A later check: one look for the status (the rest of the loop's ticks skip it)."""
    made.run_to(made.now)
    made.now += timedelta(minutes=minutes - 5)


def news(made: World, players: list[LivePlayer], league_id: str = "1") -> None:
    check(made)
    made.reads[league_id] = read(players)
    check(made)


def test_a_starter_ruled_out_is_told_once_with_the_fill_in(store: PushStore) -> None:
    made = world(store)
    news(made, team("Out"))
    check(made)
    check(made)
    assert made.bodies == ["Player A is out for Sunday. Your best fill-in: Player B on your bench."]
    assert made.sent[0]["title"] == "Your player's status changed"
    assert made.sent[0]["url"].startswith("/app/league/#lineup/")


def test_with_nobody_to_fill_in_it_points_to_free_agents(store: PushStore) -> None:
    made = world(store)
    check(made)
    made.reads["1"] = read(team("IR", bench="Out"))
    check(made)
    assert made.bodies == ["Player A is on IR. See free agents.\nPlayer B is out for Sunday."]
    assert made.sent[0]["url"].startswith("/app/league/#waivers/")
    assert made.sent[0]["title"] == "Your players' status changed"


def test_nothing_is_said_the_first_time_or_of_questionable(store: PushStore) -> None:
    made = world(store)
    made.reads["1"] = read(team("Out"))
    check(made)
    check(made)
    assert made.sent == []
    other = world(store)
    news(other, team("Questionable"))
    assert other.sent == []


def test_it_looks_every_half_hour(store: PushStore) -> None:
    made = world(store)
    check(made, 5)
    made.reads["1"] = read(team("Out"))
    check(made, 5)
    assert made.sent == []
    made.now += timedelta(minutes=30)
    check(made)
    assert len(made.sent) == 1


def test_back_and_out_again_in_a_day_is_one_message(store: PushStore) -> None:
    made = world(store)
    news(made, team("Out"))
    made.reads["1"] = read(team())
    check(made)
    made.reads["1"] = read(team("Out"))
    check(made)
    assert len(made.sent) == 1
    made.reads["1"] = read(team())
    check(made)
    made.now += timedelta(days=1)
    check(made)
    assert made.bodies[1:] == ["Player A is back."]


def test_the_same_player_in_two_leagues_is_one_message(store: PushStore) -> None:
    made = world(store)
    watch(made, "2")
    check(made)
    made.reads["1"] = read(team("Out"))
    made.reads["2"] = read(team("Out"))
    check(made)
    check(made)
    assert len(made.sent) == 1
    assert made.bodies[0].count("Player A is out") == 1


def test_a_message_no_phone_got_is_tried_again(store: PushStore) -> None:
    made = world(store)
    check(made)
    made.reads["1"] = read(team("Out"))
    made.outcome = Delivery.FAILED
    check(made)
    made.outcome = Delivery.SENT
    made.restart()
    check(made)
    check(made)
    assert len(made.sent) == 1


def test_a_league_that_cant_be_read_keeps_what_was_known(store: PushStore) -> None:
    made = world(store)
    check(made)
    made.reads["1"] = Read(failed=True)
    check(made)
    made.reads["1"] = read(team("Out"))
    check(made)
    assert len(made.sent) == 1


def test_at_night_it_waits_and_says_only_what_still_holds(store: PushStore) -> None:
    made = world(store)
    check(made)
    made.now = at("2027-09-29", "23:00")
    made.reads["1"] = read(team("Out"))
    check(made)
    assert made.sent == []
    made.now = at("2027-09-30", "08:00")
    check(made)
    assert len(made.sent) == 1


@pytest.mark.parametrize("day", ["2027-09-26", "2027-09-27"])  # Sunday, Monday
def test_no_look_on_sunday_or_monday(store: PushStore, day: str) -> None:
    made = world(store, at(day, "10:00"))
    news(made, team("Out"))
    assert made.sent == []


def test_close_to_kickoff_it_is_the_kickoff_alerts(store: PushStore) -> None:
    made = World(store, slate(BUF=at("2027-09-30", "20:15"), MIA=SUNDAY), WED)
    watch(made, "1")
    check(made)
    made.now = at("2027-09-30", "19:00")
    made.reads["1"] = read(team("Out"))
    check(made)
    made.now = at("2027-10-01", "09:00")
    check(made)
    assert made.sent == []


def test_a_change_another_message_just_named_is_not_told_again(store: PushStore) -> None:
    made = world(store)
    check(made)
    store._clock = lambda: made.now.timestamp()  # the message is kept on the same clock
    made.store.keep_message(1, Message("saturday-1", "Lineups", "Player A is out."))
    made.reads["1"] = read(team("Out"))
    check(made)
    assert made.sent == []


def test_the_bye_and_a_team_that_is_out_and_best_ball_are_silent(store: PushStore) -> None:
    bye = World(store, slate(MIA=SUNDAY), WED)
    watch(bye, "1")
    news(bye, team("Out"))
    for silent in ({"out": True}, {"best_ball": True}):
        made = world(store)
        check(made)
        made.reads["1"] = read(team("Out"), **silent)
        check(made)
        assert made.sent == []
    assert bye.sent == []


def test_an_old_espn_read_says_if_you_still_have_him(store: PushStore) -> None:
    made = World(store, slate(BUF=SUNDAY, MIA=SUNDAY), WED)
    watch(made, "7", platform="espn")
    old = WED - timedelta(days=4)
    made.reads["7"] = replace(read(team()), read_at=old)
    check(made)
    made.reads["7"] = replace(read(team("IR")), read_at=old)
    check(made)
    assert made.bodies[0].startswith("Player A is on IR, if you still have him.")


def test_off_nothing_is_read_and_on_again_starts_afresh(store: PushStore) -> None:
    made = World(store, slate(BUF=SUNDAY, MIA=SUNDAY), WED)
    watch(made, "1", status=False)
    check(made)
    assert made.asked == 0
    made.store.set_kind(1, "status", True)
    check(made)
    made.store.set_kind(1, "status", False)
    assert made.store.status_memory(1) is None
    made.store.set_kind(1, "status", True)
    made.reads["1"] = read(team("Out"))
    check(made)
    assert made.sent == []


def test_the_kept_statuses_go_with_the_account(store: PushStore) -> None:
    made = world(store)
    check(made)
    assert store.status_memory(1) is not None
    store.delete_account(1)
    assert store.status_memory(1) is None


def test_nothing_to_report_on_is_still_looked_at_only_every_half_hour(store: PushStore) -> None:
    made = world(store)
    check(made)
    known = Memory.from_json(store.status_memory(1))
    made.reads["1"] = Read(failed=True)
    made.now += timedelta(minutes=30)
    before = made.asked
    check(made)
    assert made.asked == before + 1
    after = Memory.from_json(store.status_memory(1))
    assert after.at > known.at
    assert after.known == known.known


def test_what_is_remembered_stays_small() -> None:
    old = Memory(
        2027,
        0.0,
        {f"gone {n}|": "" for n in range(MAX_KEPT + 50)},
        {f"gone {n}|": (3, "out", "2027-09-22") for n in range(50)},
    )
    seen = [Sighting("a|BUF", "out")]
    fresh, _ = look(old, seen, 4, "2027-09-29", lambda *_: "tell")
    assert len(fresh.known) == MAX_KEPT
    assert "a|BUF" in fresh.known
    assert fresh.told == {}
    many = [Sighting(f"p{n}|", "") for n in range(MAX_KEPT + 50)]
    fresh, news = look(fresh, many, 4, "2027-09-29", lambda *_: "tell")
    assert len(fresh.known) == MAX_KEPT
    assert news == []


def test_a_very_long_name_is_cut(store: PushStore) -> None:
    made = world(store)
    made.reads["1"] = read([player("x" * 500, "BUF", 1.0)])
    check(made)
    kept = Memory.from_json(store.status_memory(1))
    assert kept.known
    assert max(map(len, kept.known)) == MAX_KEY


def test_a_tag_from_an_earlier_weeks_game_is_carried_without_a_word() -> None:
    def hold(_: Sighting, carried: bool) -> Hold:
        return "carry" if carried else "tell"

    last = Memory(2027, 0.0, {"a": "", "b": "out"}, weeks={"a": 3, "b": 3})
    seen = [Sighting("a", "out"), Sighting("b", "")]
    fresh, news = look(last, seen, 4, "d1", hold)
    assert (news, fresh.known) == ([], {"a": "~out", "b": ""})
    cleared, news = look(fresh, [Sighting("a", "")], 4, "d2", hold)
    assert (news, cleared.known["a"]) == ([], "")
    _, news = look(cleared, [Sighting("a", "out")], 4, "d3", hold)
    assert [s.grade for s in news] == ["out"]


@pytest.mark.parametrize("away", ["NA", "DNR"])
def test_out_for_another_reason_is_not_back(store: PushStore, away: str) -> None:
    made = world(store)
    news(made, team("IR"))
    made.now += timedelta(days=1)
    made.reads["1"] = read(team(away))
    check(made)
    assert [body for body in made.bodies if "back" in body] == []
    assert len(made.sent) == 1


@pytest.mark.parametrize("cleared", [True, False])
def test_sundays_tag_on_tuesday_is_not_next_sundays(store: PushStore, cleared: bool) -> None:
    """Saturday he was fine; on Tuesday Sunday's "Out" is still shown."""
    made = world(store, at("2027-10-02", "10:00"))
    check(made)
    made.now = at("2027-10-05", "10:00")
    made.reads["1"] = read(team("Out"))
    check(made)  # the schedule still on the week just played
    made.schedule = Slate(2027, 5, {"BUF": NEXT, "MIA": NEXT})
    made.now = at("2027-10-06", "10:00")
    check(made)
    assert made.sent == []
    if cleared:
        made.reads["1"] = read(team())
    made.now = at("2027-10-08", "14:00")  # within two days of the next kickoff
    check(made)
    assert made.bodies == (
        []
        if cleared
        else ["Player A is out for Sunday. Your best fill-in: Player B on your bench."]
    )
