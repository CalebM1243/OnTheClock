"""No message for a season that is over: a knocked-out team without a game, and an ESPN
league whose last read has expired."""

from __future__ import annotations

from dataclasses import replace
from datetime import timedelta
from typing import Any

import pytest

from ontheclock.alerts_push.decide import no_game, saturday_lines
from ontheclock.alerts_push.loop import EveningLook, Read, WaiverRead
from ontheclock.alerts_push.store import League, PushStore
from ontheclock.lineups.advice import advise
from ontheclock.lineups.league import LineupWeek, Playoffs
from tests.unit.test_alerts_evening import CLAIM, TUE, WEDNESDAY_RUN, Evening
from tests.unit.test_alerts_loop import at, both_sunday, device, store, week
from tests.unit.test_alerts_saturday import SATURDAY, swap_squad, world_at
from tests.unit.test_alerts_sunday import tab

__all__ = ["store"]  # the fixture, used by name


def _week(*, playing: bool = False, state: Any = "out") -> LineupWeek:
    """A lineup with a change worth 3 points, in the week of the final."""
    found = replace(week(swap_squad(3.0), ["A"]), playoffs=Playoffs("final", state, True))
    return replace(found, opponent=replace(found.mine, team_id="2")) if playing else found


@pytest.mark.parametrize(
    ("found", "none"),
    [
        (_week(), True),
        (_week(playing=True), False),
        (_week(state="bye"), True),
        (_week(state="in"), False),
        (replace(_week(), playoffs=None), False),
    ],
    ids=["knocked out", "consolation game", "bye", "opponent not known", "no label"],
)
def test_which_weeks_have_no_game(found: LineupWeek, none: bool) -> None:
    assert no_game(found) is none


def test_a_knocked_out_team_without_a_game_gets_no_lineup_message(store: PushStore) -> None:
    found = _week()
    world = world_at(store, Read(found))
    world.run_to(SATURDAY + timedelta(hours=30))
    assert world.sent == []
    assert saturday_lines(found, advise(found), {}) == []


CASES = pytest.mark.parametrize(
    ("last_week", "read", "sent"),
    [
        (True, Read(_week()), 0),
        (True, Read(_week(playing=True)), 1),
        (True, Read(failed=True), 1),
        (False, Read(_week()), 1),
    ],
    ids=["no game", "consolation game", "lineup not read", "weeks to come"],
)


@CASES
def test_the_evening_message_about_claims(
    store: PushStore,
    last_week: bool,
    read: Read,
    sent: int,
) -> None:
    world = Evening(store, at(TUE, "19:30"))
    claim = CLAIM.model_copy(update={"last_week": last_week})
    world.want("1", EveningLook(WEDNESDAY_RUN, read=WaiverRead(claim)))
    world.reads["1"] = read
    world.run_to(at(TUE, "20:40"))
    assert len(world.sent) == sent


@CASES
@pytest.mark.parametrize("late", [False, True], ids=["before noon", "before the late games"])
def test_the_sunday_messages_about_pickups(
    store: PushStore,
    late: bool,
    last_week: bool,
    read: Read,
    sent: int,
) -> None:
    sunday = "2027-10-10"
    world = Evening(store, at(sunday, "11:30"))
    assert world.schedule is not None
    kickoffs = {"BUF": at(sunday, "13:00"), "KC": at(sunday, "16:25")}
    world.schedule = replace(world.schedule, kickoffs=kickoffs)
    advice = tab().model_copy(update={"last_week": last_week})

    async def waivers(*_: Any) -> WaiverRead:
        return WaiverRead(advice)

    if late:
        world.loop.late_readers = {"sleeper": waivers}
    else:
        world.loop.waiver_readers = {"sleeper": waivers}
    world.store.add(1, device("phone1"))
    world.store.watch(1, League("sleeper", "1", "someone", waivers=True))
    world.reads["1"] = read
    world.run_to(at(sunday, "15:50"))
    titles = [m["title"] for m in world.sent if "aivers" in m["title"]]
    assert len(titles) == sent


@pytest.mark.parametrize(
    ("behind", "sent"), [(1, 0), (0, 1), (100, 1)], ids=["over", "last week", "another season"]
)
def test_an_espn_league_that_is_over_stays_silent_once_its_read_has_expired(
    store: PushStore, behind: int, sent: int
) -> None:
    world = Evening(store, at(TUE, "19:30"))
    world.want("5", EveningLook(read=WaiverRead(say="Open your league.")), platform="espn")
    world.reads["5"] = Read(missing=True)
    store.remember(1, League("espn", "5", last_week=202704 - behind))
    world.run_to(at(TUE, "20:30"))
    assert len(world.sent) == sent


def test_no_couldnt_check_for_a_league_that_is_over(store: PushStore) -> None:
    for last_week, sent in ((202704, 1), (202703, 0)):
        world = world_at(store, Read(missing=True), start=SATURDAY + timedelta(hours=15))
        world.schedule = replace(both_sunday(), season=2027, week=4)
        store.remember(1, replace(store.leagues(1)[0], last_week=last_week, warned=0))
        world.run_to(SATURDAY + timedelta(hours=30))
        assert len(world.sent) == sent


def test_the_last_week_a_read_says_is_kept(store: PushStore) -> None:
    found = Read(_week(playing=True), last_week=202717)
    world = world_at(store, found)
    world.run_to(SATURDAY + timedelta(hours=1))
    [kept] = store.leagues(1)
    assert kept.last_week == 202717


def test_switching_a_setting_does_not_forget_that_the_league_is_over(store: PushStore) -> None:
    league = League("espn", "5", zone="America/Chicago")
    store.watch(1, league)
    store.remember(1, replace(league, title="Alpha", last_week=202716))
    store.watch(1, replace(league, waivers=True))
    [kept] = store.leagues(1)
    assert (kept.last_week, kept.title, kept.waivers) == (202716, "Alpha", True)
