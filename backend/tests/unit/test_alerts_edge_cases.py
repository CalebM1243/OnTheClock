"""Edges of the phone-alert rules that mutation testing (12-23) showed nothing pinned.

Each test names a decision that changes what a person is told or when: which game a
window is for, whether a boundary minute is in or out, which day a message may go.
"""

from __future__ import annotations

import asyncio
from dataclasses import replace
from datetime import datetime, timedelta
from types import SimpleNamespace
from typing import Any

import pytest

from ontheclock.alerts_push.all_leagues import AppFinder, refresh
from ontheclock.alerts_push.decide import (
    MIN_POINTS,
    _first_kickoff,
    _no_game_here,
    _remind_due,
    _Week,
    alert_for,
    saturday_lines,
    stuck_alert_due,
)
from ontheclock.alerts_push.espn import OPEN_ESPN, EspnWaiverReader
from ontheclock.alerts_push.evening import OPEN_ESPN as EVENING_OPEN
from ontheclock.alerts_push.evening import (
    espn_run,
    evening_lines,
    season_under_way,
    window_before,
)
from ontheclock.alerts_push.loop import MAX_LINES, Read, WaiverRead, _compose, _Due
from ontheclock.alerts_push.order import only_after
from ontheclock.alerts_push.store import Found, League, PushStore, Setting, Told
from ontheclock.alerts_push.sunday import late_look, saturday_look, sunday_kickoff, waiver_lines
from ontheclock.api.waivers import WaiverAdvice, WaiverIrReturn, WaiverMove, WaiverStream
from ontheclock.lineups.advice import Hole, advise
from ontheclock.waivers.addable import Add
from ontheclock.waivers.espn_store import Kept
from ontheclock.waivers.matchup import Slate
from tests.unit.test_alerts_espn import NOW, kept, news
from tests.unit.test_alerts_espn import read as espn_read
from tests.unit.test_alerts_evening import CLAIM, WEDNESDAY_RUN, _espn_snapshot
from tests.unit.test_alerts_loop import (
    SUNDAY,
    World,
    a_out,
    at,
    both_sunday,
    device,
    player,
    slate,
    store,  # noqa: F401 - the fixture
    week,
)
from tests.unit.test_alerts_sunday import ALERT, EARLY, Sunday, _swap, tab

SUN = "2027-10-03"
MON = "2027-10-04"
SAT = "2027-10-02"
THU = "2027-09-30"


def minutes_before(kickoff: datetime, n: float) -> datetime:
    return kickoff - timedelta(minutes=n)


# ------------------------------------------------- Sunday waiver alert: which kickoff, which minute


@pytest.mark.parametrize(
    ("ahead", "due"),
    [(66, False), (65, True), (30, True), (29, False)],
)
def test_the_sunday_waiver_alert_goes_30_to_65_minutes_before_the_first_afternoon_game(
    ahead: float, due: bool
) -> None:
    kickoff = at(SUN, "13:00")
    found = sunday_kickoff(slate(BUF=kickoff, MIA=at(SUN, "16:25")), minutes_before(kickoff, ahead))
    assert (found == kickoff) is due


def test_the_sunday_waiver_alert_is_for_sunday_only() -> None:
    kickoff = at(MON, "13:00")  # a Monday afternoon game, 40 minutes ahead
    assert sunday_kickoff(slate(BUF=kickoff), minutes_before(kickoff, 40)) is None


def test_a_game_at_12_30_counts_as_the_first_afternoon_game_and_12_29_does_not() -> None:
    noon_thirty, one = at(SUN, "12:30"), at(SUN, "13:00")
    assert sunday_kickoff(slate(JAX=noon_thirty, BUF=one), minutes_before(noon_thirty, 40)) == (
        noon_thirty
    )
    early = at(SUN, "12:29")  # a London-style morning game is not the one it goes by
    assert sunday_kickoff(slate(JAX=early, BUF=one), minutes_before(one, 40)) == one
    assert sunday_kickoff(slate(JAX=early, BUF=one), minutes_before(early, 40)) is None


def test_the_sunday_waiver_alert_ignores_games_on_other_days() -> None:
    monday = at(MON, "20:15")
    assert sunday_kickoff(slate(BUF=monday), at(SUN, "19:30")) is None
    thursday = at(THU, "20:15")  # last week's game is not today's
    assert sunday_kickoff(slate(BUF=thursday), at(SUN, "19:30")) is None


# ------------------------------------------------- late looks


@pytest.mark.parametrize(
    ("clock", "due"),
    [("15:29", False), ("15:30", True), ("15:45", True), ("15:46", False)],
)
def test_a_late_look_is_the_15_minutes_up_to_3_45(clock: str, due: bool) -> None:
    games = slate(BUF=at(SUN, "16:25"))
    assert (late_look(games, at(SUN, clock)) is not None) is due


def test_a_late_look_needs_a_game_still_ahead_the_same_day() -> None:
    now = at(SUN, "15:45")
    assert late_look(slate(BUF=now), now) is None  # kicking off right now is not ahead
    assert late_look(slate(BUF=now + timedelta(minutes=1)), now) is not None
    assert late_look(slate(BUF=at(MON, "20:15")), now) is None  # tomorrow's game is not
    assert late_look(slate(BUF=at(SUN, "13:00")), now) is None  # nor one already played


def test_a_late_look_is_for_sunday_and_monday_only() -> None:
    assert late_look(slate(BUF=at(SAT, "20:00")), at(SAT, "15:40")) is None
    monday = late_look(slate(BUF=at(MON, "20:15")), at(MON, "18:50"))
    assert monday is not None
    assert monday.title == "Waivers before Monday's game"


# ------------------------------------------------- Saturday evening message


@pytest.mark.parametrize(
    ("clock", "due"),
    [("19:59", False), ("20:00", True), ("20:30", True), ("20:31", False)],
)
def test_the_saturday_message_goes_from_8_to_8_30(clock: str, due: bool) -> None:
    games = slate(BUF=at(SUN, "13:00"))
    assert (saturday_look(games, at(SAT, clock)) is not None) is due


def test_the_saturday_message_is_never_sent_on_another_day() -> None:
    """Sunday night at 8:15 with a Monday game ahead must not say "Fix your Sunday lineup"."""
    games = slate(BUF=at(MON, "20:15"))
    assert saturday_look(games, at(SUN, "20:15")) is None
    friday = slate(BUF=at(SAT, "13:00"))
    assert saturday_look(friday, at("2027-10-01", "20:15")) is None


def test_the_saturday_message_is_for_a_sunday_game_and_names_the_first() -> None:
    now = at(SAT, "20:10")
    assert saturday_look(slate(BUF=at(MON, "20:15")), now) is None  # only Monday is left
    both = slate(BUF=at(SUN, "16:25"), MIA=at(SUN, "13:00"), NE=at(SUN, "20:20"))
    look = saturday_look(both, now)
    assert look is not None
    assert look.kickoff == at(SUN, "13:00")
    assert look.end == at(SAT, "20:30")


def test_a_game_already_started_is_not_ahead_for_the_saturday_message() -> None:
    now = at(SAT, "20:10")
    assert saturday_look(slate(BUF=at(SAT, "20:10"), MIA=at(SAT, "13:00")), now) is None


# ------------------------------------------------- evening-before window and ESPN run


def test_the_window_before_a_run_needs_a_full_two_hours() -> None:
    run = at("2027-10-06", "22:30")  # exactly 2 h after 8:30 PM that evening
    assert window_before(run)[1] == at("2027-10-06", "20:30")
    nearly = at("2027-10-06", "22:29")
    assert window_before(nearly)[1] == at("2027-10-05", "20:30")


def test_a_season_is_under_way_from_week_2_when_a_game_is_within_a_week() -> None:
    now = at(SUN, "10:00")
    soon = {"BUF": now + timedelta(days=3)}
    assert season_under_way(Slate(2027, 1, soon), now) is False
    assert season_under_way(Slate(2027, 2, soon), now) is True


def test_a_season_is_under_way_counts_the_next_kickoff_not_the_last() -> None:
    now = at(SUN, "10:00")
    games = slate(BUF=now + timedelta(days=3), MIA=now + timedelta(days=30))
    assert season_under_way(games, now) is True
    exactly = slate(BUF=now + timedelta(days=7))
    assert season_under_way(exactly, now) is True
    later = slate(BUF=now + timedelta(days=7, seconds=1))
    assert season_under_way(later, now) is False
    at_once = slate(BUF=now)
    assert season_under_way(at_once, now) is True  # kicking off now still counts


MS = 1000


def ms(when: datetime) -> int:
    return int(when.timestamp() * MS)


def test_the_espn_run_is_the_main_date_still_ahead_with_a_tie_to_the_earlier() -> None:
    now = at(SUN, "10:00")
    early, late = now + timedelta(days=1), now + timedelta(days=2)
    assert espn_run([ms(early), ms(early), ms(late)], now, 3) == early
    assert espn_run([ms(early), ms(late)], now, 2) == early  # tied: the earlier
    assert espn_run([ms(late), ms(early)], now, 2) == early  # whatever the order


def test_the_espn_run_must_be_in_the_future_and_a_real_date() -> None:
    now = at(SUN, "10:00")
    assert espn_run([ms(now)], now, 1) is None  # now is not still ahead
    assert espn_run([ms(now) + 1], now, 1) is not None
    assert espn_run([ms(now - timedelta(hours=1))], now, 1) is None
    assert espn_run([4_102_444_800_000], now, 1) is None  # the 2100 placeholder
    assert espn_run([4_102_444_799_999], now, 1) is not None
    assert espn_run([None, None], now, 2) is None


def test_the_espn_run_needs_a_quarter_of_the_free_players() -> None:
    now = at(SUN, "10:00")
    run = ms(now + timedelta(days=1))
    assert espn_run([run], now, 4) is not None  # exactly a quarter
    assert espn_run([run], now, 5) is None
    assert espn_run([run], now, 0) is not None


# ------------------------------------------------- the lineup alert: first kickoff, empty spots


def test_the_first_kickoff_is_the_first_sunday_afternoon_game() -> None:
    london, one, late = at(SUN, "09:30"), at(SUN, "13:00"), at(SUN, "16:25")
    thursday = at(THU, "20:15")
    assert _first_kickoff({"A": london, "B": one, "C": late, "D": thursday}) == one
    assert _first_kickoff({"A": one}) == one
    assert _first_kickoff({"A": at(SUN, "12:30"), "B": one}) == at(SUN, "12:30")


def test_with_no_afternoon_game_the_first_sunday_game_is_used_and_thursday_never() -> None:
    london = at(SUN, "09:30")
    assert _first_kickoff({"A": london, "B": at(THU, "20:15")}) == london
    assert _first_kickoff({"A": at(THU, "20:15"), "B": at(MON, "20:15")}) is None
    assert _first_kickoff({}) is None


def empty_hole(*, fix: object = None) -> Hole:
    return Hole("RB", None, "", fix)  # type: ignore[arg-type]


def test_an_empty_spot_is_told_only_when_nothing_can_fill_it_and_only_at_the_first_kickoff() -> (
    None
):
    one, late = at(SUN, "13:00"), at(SUN, "16:25")
    kickoffs = {"BUF": one, "MIA": late}
    look = _Week(week([player("A", "BUF", 12.0, "Out")], ["A"]), kickoffs)
    assert _no_game_here(look, empty_hole(), one) is True
    assert _no_game_here(look, empty_hole(), late) is False
    # a bench player who can fill it: the ordinary alert covers it, not the empty one
    found = week([player("B", "MIA", 8.4)], ["EMPTY"])
    [hole] = advise(found).holes
    assert hole.player is None
    assert hole.fix is not None
    assert _no_game_here(look, hole, one) is False
    # a spot held by a player with a game is not an empty one
    held = Hole("RB", "A", "Out", None)
    assert _no_game_here(look, held, one) is False


def test_the_stuck_check_skips_a_league_that_is_out_or_has_used_its_alerts() -> None:
    kickoffs = {"BUF": at(SUN, "13:00"), "MIA": at(SUN, "16:25")}
    found = week([player("A", "BUF", 12.0, "IR")], ["A"])
    advice = advise(found)
    kickoff = kickoffs["BUF"]
    assert stuck_alert_due(found, advice, kickoffs, kickoff, Told()) is True
    assert stuck_alert_due(found, advice, kickoffs, kickoff, Told(count=1)) is True
    assert stuck_alert_due(found, advice, kickoffs, kickoff, Told(count=2)) is True  # ruled out
    assert stuck_alert_due(found, advice, kickoffs, kickoff, Told(count=3)) is False
    gone = week([player("A", "BUF", 12.0, "IR")], ["A"], out=True)
    assert stuck_alert_due(gone, advice, kickoffs, kickoff, Told()) is False
    # already told for this player: no new read
    assert stuck_alert_due(found, advice, kickoffs, kickoff, Told(out=frozenset({"A"}))) is False
    # his own game is later: not now
    assert stuck_alert_due(found, advice, kickoffs, kickoffs["MIA"], Told()) is False


# ------------------------------------------------- the reminder and the point threshold


def test_the_reminder_is_due_15_minutes_after_the_alert_inside_10_to_25() -> None:
    kickoff = at(SUN, "13:00")

    def due(told_before: float, now_before: float, **more: object) -> bool:
        told = Told(
            1, frozenset({"A"}), True, (kickoff - timedelta(minutes=told_before)).timestamp()
        )
        told = Told(**{**told.__dict__, **more}) if more else told
        return _remind_due(told, kickoff, now_before)

    assert due(40, 25) is True  # 15 minutes old exactly, at the start of the window
    assert due(39.9, 25) is False
    assert due(60, 10) is True
    assert due(60, 25.1) is False
    assert due(60, 9.9) is False
    assert due(60, 20, reminded=True) is False
    assert due(60, 20, count=0) is False
    assert due(60, 20, last=0.0) is False


def test_a_change_worth_exactly_a_point_is_told_and_less_is_not() -> None:
    kickoff = at(SUN, "13:00")
    kickoffs = {"BUF": kickoff, "MIA": kickoff}

    def told_for(gain: float) -> bool:
        found = week([player("A", "BUF", 5.0), player("B", "MIA", 5.0 + gain)], ["A"])
        return alert_for(found, advise(found), kickoffs, kickoff, 30, Told()) is not None

    assert MIN_POINTS == 1.0
    assert told_for(1.0) is True
    assert told_for(0.99) is False


def test_a_starter_who_is_out_is_told_even_with_alerts_left_in_a_reminder_round() -> None:
    kickoff = at(SUN, "13:00")
    found = week(a_out(), ["A"])
    alert = alert_for(found, advise(found), {"BUF": kickoff, "MIA": kickoff}, kickoff, 60, Told())
    assert alert is not None
    assert alert.lines == ("Player A is out. Start Player B (+8.4).",)


def test_two_changes_each_under_a_point_but_over_it_together_are_told() -> None:
    kickoff = at(SUN, "13:00")
    kickoffs = {"BUF": kickoff, "MIA": kickoff, "NE": kickoff, "SF": kickoff}
    squad = [
        player("A", "BUF", 5.0),
        player("B", "MIA", 5.6),
        player("C", "NE", 5.0),
        player("D", "SF", 5.6),
    ]
    found = week(squad, ["A", "C"])
    alert = alert_for(found, advise(found), kickoffs, kickoff, 30, Told())
    assert alert is not None


# ------------------------------------------------- one notification: line limit, league names

MORE = "More in your lineup."
ONE = League("sleeper", "1", "someone")
TWO = League("sleeper", "2", "someone")


def due(league: League, *lines: str) -> _Due:
    return _Due(league, SUNDAY, tuple(lines), Told(1), Told())


def test_one_league_keeps_exactly_the_limit_and_cuts_one_over() -> None:
    exact = [f"line {n}" for n in range(MAX_LINES)]
    assert _compose([due(ONE, *exact)], None, MORE) == exact
    over = [f"line {n}" for n in range(MAX_LINES + 1)]
    assert _compose([due(ONE, *over)], None, MORE) == [*over[: MAX_LINES - 1], MORE]


def test_two_leagues_keep_exactly_the_limit_and_never_end_on_a_name() -> None:
    names = {_key_of(ONE): "Alpha", _key_of(TWO): "Beta"}
    first = [f"a{n}" for n in range(5)]
    second = [f"b{n}" for n in range(MAX_LINES - 7)]  # 2 names + 5 + 5 = exactly the limit
    rows = _compose([due(ONE, *first), due(TWO, *second)], names, MORE)
    assert rows == ["Alpha:", *first, "Beta:", *second]
    assert len(rows) == MAX_LINES
    # one line more than fits: cut, and the cut never leaves a name as the last row
    third = [f"b{n}" for n in range(MAX_LINES - 6)]
    cut = _compose([due(ONE, *first), due(TWO, *third)], names, MORE)
    assert cut[-1] == MORE
    assert len(cut) <= MAX_LINES
    assert cut[:-1][-1] != "Beta:"


def test_a_long_first_league_is_shortened_so_the_next_keeps_its_lines() -> None:
    names = {_key_of(ONE): "Alpha", _key_of(TWO): "Beta"}
    first = [f"a{n}" for n in range(MAX_LINES - 3)]  # name + 9 = 10 rows, Beta's 3 don't fit
    rows = _compose([due(ONE, *first), due(TWO, "b0", "b1")], names, MORE)
    assert rows == ["Alpha:", *first[: MAX_LINES - 5], "Beta:", "b0", "b1", MORE]


def test_an_unnamed_league_is_called_league_and_equal_lines_merge_inside_one() -> None:
    rows = _compose([due(ONE, "x", "x", "y")], {_key_of(TWO): "Beta"}, MORE)
    assert rows == ["League:", "x", "y"]


def _key_of(league: League) -> tuple[str, str]:
    return (league.platform, league.league_id)


def names_of(store: PushStore, leagues: list[League]) -> object:  # noqa: F811
    world = World(store, both_sunday(), SUNDAY)
    store.add(1, device("p"))
    for league in leagues:
        store.watch(1, league)
    return asyncio.run(world.loop._names(1))


def test_league_names_are_told_apart_by_place(store: PushStore) -> None:  # noqa: F811
    a, b = replace(ONE, title="Alpha"), replace(TWO, title="Alpha")
    c = League("sleeper", "3", "someone", title="Alpha 1")
    named = names_of(store, [a, b, c])
    assert named == {
        _key_of(a): "Alpha 2",  # "Alpha 1" is another league's own name: skipped
        _key_of(b): "Alpha 3",
        _key_of(c): "Alpha 1",
    }


def test_distinct_and_missing_titles(store: PushStore) -> None:  # noqa: F811
    a = replace(ONE, title="Alpha")
    b = League("sleeper", "2", "someone")
    c = League("sleeper", "3", "someone")
    named = names_of(store, [a, b, c])
    assert named == {
        _key_of(a): "Alpha",
        _key_of(b): "Sleeper league 1",
        _key_of(c): "Sleeper league 2",
    }


def test_one_league_is_never_named(store: PushStore) -> None:  # noqa: F811
    assert names_of(store, [ONE]) is None
    # a league of a kind nothing reads is not counted
    assert names_of(store, [ONE, League("yahoo", "9", "")]) is None


# ------------------------------------------------- ESPN reads: how old is too old


SECOND = timedelta(seconds=1)


def test_a_read_15_minutes_old_with_no_news_counts_and_a_second_older_does_not() -> None:
    assert espn_read(kept(NOW - timedelta(minutes=15)), None).week is not None
    assert espn_read(kept(NOW - timedelta(minutes=15) - SECOND), None) == Read(failed=True)


def test_news_10_minutes_old_makes_an_old_read_count_and_a_second_older_does_not() -> None:
    old = kept(NOW - timedelta(hours=1))
    assert espn_read(old, news(age=timedelta(minutes=10))).week is not None
    assert espn_read(old, news(age=timedelta(minutes=10) + SECOND)) == Read(failed=True)


def waiver_read(
    read_at: datetime,
    injuries_at: datetime | None,
    *,
    now: datetime = NOW,
    period: int = 4,
    final: int | None = None,
) -> WaiverRead:
    snapshot = _espn_snapshot(None)
    if final is not None:
        snapshot = snapshot.model_copy(update={"final_scoring_period": final})
    found = Kept("11", 2027, None, read_at, 0.0, period=period, snapshot=snapshot)  # type: ignore[arg-type]
    advice = CLAIM.model_copy(update={"injuries_at": injuries_at})

    async def tab_of(account: int, league_id: str) -> tuple[WaiverAdvice, Kept]:
        return advice, found

    reader = EspnWaiverReader(tab_of, clock=lambda: now)
    return asyncio.run(reader(7, League("espn", "11"), Slate(2027, 4, {})))


def test_a_waiver_read_up_to_a_day_old_names_players_and_older_says_to_open_espn() -> None:
    day = timedelta(hours=24)
    fresh = NOW - timedelta(minutes=1)
    assert waiver_read(NOW - day, fresh).advice is not None
    older = waiver_read(NOW - day - SECOND, fresh)
    assert older.say == OPEN_ESPN
    assert older.advice is None


def test_a_waiver_read_of_another_week_says_to_open_espn() -> None:
    found = waiver_read(NOW - timedelta(minutes=1), NOW, period=3)
    assert found.say == OPEN_ESPN


def test_a_waiver_read_needs_current_news_or_to_be_15_minutes_old_at_most() -> None:
    ten, fifteen = timedelta(minutes=10), timedelta(minutes=15)
    assert waiver_read(NOW - fifteen, None).advice is not None
    assert waiver_read(NOW - fifteen - SECOND, None).failed
    long_ago = NOW - timedelta(hours=1)
    assert waiver_read(long_ago, NOW - ten).advice is not None
    assert waiver_read(long_ago, NOW - ten - SECOND).failed
    assert waiver_read(long_ago, NOW).advice is not None


def test_a_finished_league_gets_no_waiver_alert_and_says_nothing() -> None:
    found = waiver_read(NOW - timedelta(minutes=1), NOW, final=3)
    assert found.advice is None
    assert not found.failed
    assert not found.say
    live = waiver_read(NOW - timedelta(minutes=1), NOW, final=4)
    assert live.advice is not None


def evening_look(
    read_at: datetime,
    injuries_at: datetime | None,
    *,
    now: datetime,
    period: int = 4,
    final: int | None = None,
) -> WaiverRead:
    process = int(WEDNESDAY_RUN.timestamp() * 1000)
    snapshot = _espn_snapshot(process)
    if final is not None:
        snapshot = snapshot.model_copy(update={"final_scoring_period": final})
    found = Kept("11", 2027, None, read_at, 0.0, period=period, snapshot=snapshot)  # type: ignore[arg-type]
    advice = CLAIM.model_copy(update={"injuries_at": injuries_at})

    async def tab_of(account: int, league_id: str) -> tuple[WaiverAdvice, Kept]:
        return advice, found

    reader = EspnWaiverReader(tab_of, clock=lambda: now)
    look = asyncio.run(reader.evening(7, League("espn", "11"), Slate(2027, 4, {}), now))
    assert look.read is not None
    return look.read


def test_the_evening_read_is_up_to_a_day_old_and_of_this_or_last_week() -> None:
    now = at("2027-10-05", "20:10")  # Tuesday evening, Wednesday's run
    day = timedelta(hours=24)
    fresh = now - timedelta(minutes=1)
    assert evening_look(now - day, fresh, now=now).advice is not None
    over = evening_look(now - day - SECOND, fresh, now=now)
    assert over.say == EVENING_OPEN
    last_week = evening_look(now - timedelta(minutes=1), now, now=now, period=3)
    assert last_week.advice is not None
    two_weeks = evening_look(now - timedelta(minutes=1), now, now=now, period=2)
    assert two_weeks.say == EVENING_OPEN


def test_the_evening_read_needs_current_news_or_to_be_15_minutes_old_at_most() -> None:
    now = at("2027-10-05", "20:10")
    ten, fifteen = timedelta(minutes=10), timedelta(minutes=15)
    assert evening_look(now - fifteen, None, now=now).advice is not None
    assert evening_look(now - fifteen - SECOND, None, now=now).failed
    long_ago = now - timedelta(hours=3)
    assert evening_look(long_ago, now - ten, now=now).advice is not None
    assert evening_look(long_ago, now - ten - SECOND, now=now).failed


def test_a_finished_league_has_no_evening_alert() -> None:
    now = at("2027-10-05", "20:10")
    process = int(WEDNESDAY_RUN.timestamp() * 1000)
    snapshot = _espn_snapshot(process).model_copy(update={"final_scoring_period": 3})
    found = Kept("11", 2027, None, now, 0.0, period=4, snapshot=snapshot)  # type: ignore[arg-type]

    async def tab_of(account: int, league_id: str) -> tuple[WaiverAdvice, Kept]:
        return CLAIM, found

    reader = EspnWaiverReader(tab_of, clock=lambda: now)
    look = asyncio.run(reader.evening(7, League("espn", "11"), Slate(2027, 4, {}), now))
    assert look.run is None
    assert look.read is None


# ------------------------------------------------- the words of the waiver alerts


def moves_of(*moves: WaiverMove) -> WaiverAdvice:
    return tab().model_copy(update={"moves": list(moves)})


def a_move(name: str, **more: object) -> WaiverMove:
    base = tab().moves[0]
    return base.model_copy(
        update={
            "add": base.add.model_copy(update={"player_id": name, "name": name}),
            "drop": None,
            **more,
        }
    )


MINE = tab().roster
DROPPED = MINE[0].model_copy(update={"name": "Dropper", "player_id": "D"})
INJURED = MINE[1].model_copy(update={"name": "Injured", "player_id": "I"})
GAIN = "(+39.2 over the next 4 weeks)."


@pytest.mark.parametrize(
    ("update", "line"),
    [
        ({"drop": DROPPED}, f"Add One, drop Dropper {GAIN}"),
        ({"to_ir": INJURED}, f"Add One, move Injured to IR {GAIN}"),
        ({}, f"Add One {GAIN}"),
        ({"drop": DROPPED, "to_ir": INJURED}, f"Add One, drop Dropper {GAIN}"),
    ],
)
def test_the_sunday_move_says_who_to_drop_or_move_to_ir(
    update: dict[str, object], line: str
) -> None:
    assert waiver_lines(moves_of(a_move("One", **update))) == [line]


def test_a_move_that_only_makes_sense_after_another_says_so_and_waits_for_it() -> None:
    first = a_move("One")
    second = a_move("Two", after=[first.add], drop=DROPPED, drop_starts=True)
    lines = waiver_lines(moves_of(first, second))
    assert lines == [
        f"Add One {GAIN}",
        f"Add Two, drop Dropper {GAIN} Only after you get One: until then you need Dropper.",
    ]
    plain = a_move("Two", after=[first.add], drop=DROPPED)
    assert waiver_lines(moves_of(first, plain))[1].endswith(f"{GAIN} Only after you get One.")
    # named without the move it depends on: not told at all
    assert waiver_lines(moves_of(plain)) == []

    def only(*names: str) -> str:
        return only_after(a_move("Z", after=[a_move(n).add for n in names]))

    assert only() == ""
    assert only("A") == "Only after you get A."
    assert only("A", "B") == "Only after you get A and B."
    assert only("A", "B", "C") == "Only after you get A, B and C."


def test_a_move_made_unknown_carries_the_caution_and_one_whose_game_started_ends_the_list() -> None:
    unknown = a_move("One", addable=Add.UNKNOWN.value)
    assert waiver_lines(moves_of(unknown)) == [f"Add One {GAIN} Check that One isn't on waivers."]
    started = a_move("Two", from_next_week=True)
    assert waiver_lines(moves_of(started)) == []
    assert waiver_lines(moves_of(a_move("One"), started)) == [f"Add One {GAIN}"]


def test_an_il_return_is_named_first_and_only_beside_a_move() -> None:
    back = WaiverIrReturn(player=INJURED, drop=None, to_ir=None)
    advice = moves_of(a_move("One")).model_copy(update={"ir_returns": [back]})
    assert waiver_lines(advice) == ["First move Injured out of IR.", f"Add One {GAIN}"]
    assert waiver_lines(moves_of().model_copy(update={"ir_returns": [back]})) == []


def a_stream(state: Add, name: str = "Bears", **more: Any) -> WaiverStream:
    return _swap(state, name).model_copy(update=more)


def test_the_sunday_defense_line_names_the_drop_or_asks_for_room() -> None:
    advice = moves_of()
    assert waiver_lines(advice.model_copy(update={"streams": [a_stream(Add.NOW)]})) == [
        "Defense this week: add Bears."
    ]
    both = a_stream(Add.NOW, drop=DROPPED, needs_drop=True)
    assert waiver_lines(advice.model_copy(update={"streams": [both]})) == [
        "Defense this week: add Bears, drop Dropper."
    ]
    room = a_stream(Add.NOW, needs_drop=True)
    assert waiver_lines(advice.model_copy(update={"streams": [room]})) == [
        "Defense this week: add Bears, drop someone to make room."
    ]


def test_the_evening_alert_needs_a_claim_and_says_claim_or_add() -> None:
    now_only = moves_of(a_move("One", addable=Add.NOW.value))
    assert evening_lines(now_only) == []  # everything addable now has no run to beat
    claim = moves_of(a_move("One", addable=Add.CLAIM.value, drop=DROPPED, bid=7))
    assert evening_lines(claim) == [f"Claim One, drop Dropper, bid $7 {GAIN}"]
    both = moves_of(a_move("One", addable=Add.CLAIM.value), a_move("Two", addable=Add.NOW.value))
    assert evening_lines(both) == [f"Claim One {GAIN}", f"Add Two {GAIN}"]
    on_ir = moves_of(a_move("One", addable=Add.CLAIM.value, to_ir=INJURED))
    assert evening_lines(on_ir) == [f"Claim One, move Injured to IR {GAIN}"]


def test_the_evening_alert_names_what_a_move_waits_for_and_stops_where_it_cant_stand() -> None:
    first = a_move("One", addable=Add.CLAIM.value)
    second = a_move("Two", addable=Add.CLAIM.value, after=[first.add])
    assert evening_lines(moves_of(first, second))[1].endswith("Only after you get One.")
    assert evening_lines(moves_of(second)) == []


def test_the_evening_defense_is_a_claim_named_with_its_drop_and_bid() -> None:
    advice = moves_of()

    def lines(**more: Any) -> list[str]:
        stream = a_stream(Add.CLAIM, **more)
        return evening_lines(advice.model_copy(update={"streams": [stream]}))

    assert lines() == ["Defense this week: claim Bears."]
    assert lines(drop=DROPPED) == ["Defense this week: claim Bears, drop Dropper."]
    assert lines(needs_drop=True) == ["Defense this week: claim Bears, drop someone to make room."]
    assert lines(bid=5) == ["Defense this week: claim Bears, bid $5."]
    assert lines(drop=DROPPED, needs_drop=True, bid=5) == [
        "Defense this week: claim Bears, drop Dropper, bid $5."
    ]
    assert evening_lines(advice.model_copy(update={"streams": [a_stream(Add.NOW)]})) == []
    back = WaiverIrReturn(player=INJURED, drop=None, to_ir=None)
    with_return = advice.model_copy(update={"streams": [a_stream(Add.CLAIM)], "ir_returns": [back]})
    assert evening_lines(with_return)[0] == "First move Injured out of IR."


def test_a_claimed_defense_whose_game_is_before_the_run_is_passed_over() -> None:
    run = at("2027-10-06", "03:00")
    early = a_stream(Add.CLAIM, "Early")
    late = a_stream(Add.CLAIM, "Late")
    early = early.model_copy(update={"add": early.add.model_copy(update={"team": "BUF"})})
    late = late.model_copy(update={"add": late.add.model_copy(update={"team": "MIA"})})
    games = slate(BUF=run - timedelta(hours=1), MIA=run + timedelta(hours=1))
    advice = moves_of().model_copy(update={"streams": [early, late]})
    assert evening_lines(advice, slate=games, run=run) == ["Defense this week: claim Late."]
    now = a_stream(Add.NOW, "Now")
    now = now.model_copy(update={"add": now.add.model_copy(update={"team": "BUF"})})
    mixed = moves_of(a_move("One", addable=Add.CLAIM.value)).model_copy(update={"streams": [now]})
    assert evening_lines(mixed, slate=games, run=run)[-1] == "Defense this week: add Now."
    assert evening_lines(advice, slate=games, run=run + timedelta(hours=2)) == []


# ------------------------------------------------- the loop: when it reads, edge times


def test_nothing_is_read_outside_a_window_or_with_no_schedule(store: PushStore) -> None:  # noqa: F811
    midweek = World(store, both_sunday(), at("2027-10-06", "12:00"))
    midweek.watch("1", Read(week(a_out(), ["A"])))
    midweek.run_to(at("2027-10-06", "12:30"))
    assert midweek.asked == 0
    assert midweek.sent == []
    nothing = World(store, both_sunday(), SUNDAY - timedelta(minutes=40))
    nothing.schedule = None
    nothing.watch("2", Read(week(a_out(), ["A"])), account=2)
    nothing.run_to(SUNDAY)
    assert nothing.asked == 0
    assert nothing.sent == []


def test_a_league_of_a_kind_nothing_reads_is_left_alone(store: PushStore) -> None:  # noqa: F811
    world = World(store, both_sunday(), SUNDAY - timedelta(minutes=40))
    world.watch("1", Read(week(a_out(), ["A"])))
    store.watch(1, League("yahoo", "9", "someone"))
    world.run_to(SUNDAY)
    assert world.asked == 7  # the Sleeper league only: a check each 5 minutes from 40 to 10
    assert len(world.sent) == 1


def test_a_waiver_read_that_fails_says_so_only_in_the_last_35_minutes(store: PushStore) -> None:  # noqa: F811
    world = Sunday(store, slate(BUF=EARLY, MIA=SUNDAY), ALERT)
    world.want("1", WaiverRead(failed=True))
    world.run_to(EARLY - timedelta(minutes=40))
    assert world.sent == []
    world.run_to(EARLY - timedelta(minutes=35))
    assert world.bodies == ["Couldn't check your waivers. Look before kickoff."]


# ------------------------------------------------- which leagues are found, who is left out


def finder_of(state: dict[str, object], leagues: list[object]) -> AppFinder:
    class Client:
        async def get_raw_nfl_state(self) -> dict[str, object]:
            return state

        async def get_user(self, name: str) -> object:
            return SimpleNamespace(user_id="u")

        async def get_user_leagues(self, user: str, season: str) -> list[object]:
            assert season == "2027"
            return leagues

    return AppFinder(SimpleNamespace(client=Client()), lambda a: asyncio.sleep(0, []))  # type: ignore[arg-type]


def a_league(league_id: str) -> object:
    return SimpleNamespace(
        league_id=league_id, name=f"L{league_id}", sport="nfl", status="in_season"
    )


def test_only_nfl_leagues_in_play_are_found_with_odd_values_handled() -> None:
    leagues = [
        a_league("1"),
        SimpleNamespace(league_id="2", name=None, sport=None, status=None),
        SimpleNamespace(league_id="3", name="Hoops", sport="nba", status="in_season"),
        SimpleNamespace(league_id="4", name="Done", sport="nfl", status="complete"),
    ]
    found = asyncio.run(finder_of({"league_season": "2027"}, leagues).sleeper("jo")) or []
    assert [(x.league_id, x.title) for x in found] == [("1", "L1"), ("2", "")]


@pytest.mark.parametrize(
    ("state", "found"),
    [
        ({"league_season": "2027"}, True),
        ({"season": 2027}, True),  # no league season: the season, as a number
        ({"league_season": "2027", "season": "2026"}, True),  # the league season wins
        ({"league_season": None, "season": "2027"}, True),
        ({}, False),
        ({"league_season": "soon"}, False),
        ({"league_season": 2027.5}, False),
        ({"league_season": ["2027"]}, False),
    ],
)
def test_the_season_must_be_a_whole_number_and_the_league_season_comes_first(
    state: dict[str, object], found: bool
) -> None:
    result = asyncio.run(finder_of(state, [a_league("1")]).sleeper("jo"))
    assert (result is not None) is found


def test_a_switched_off_account_finds_nothing_and_a_name_comes_from_a_ticked_league(
    store: PushStore,  # noqa: F811
) -> None:
    class Looks:
        asked: list[str] = []  # noqa: RUF012

        async def sleeper(self, username: str) -> list[Found] | None:
            self.asked.append(username)
            return [Found("sleeper", "1", "A")]

        async def espn(self, account: int) -> list[Found] | None:
            return []

    store.add(1, device("p"))
    store.save_setting(1, Setting(chosen=True, on=False))
    store.watch(1, League("sleeper", "9", "handname"))
    finder = Looks()
    assert asyncio.run(refresh(store, finder, 1)) == []
    assert finder.asked == []
    store.save_setting(1, Setting(chosen=True, on=True))
    asyncio.run(refresh(store, finder, 1))
    assert finder.asked == ["handname"]
    # no name anywhere: Sleeper is not asked
    store.add(2, device("q"))
    store.save_setting(2, Setting(chosen=True, on=True))
    asyncio.run(refresh(store, finder, 2))
    assert finder.asked == ["handname"]


def test_the_saturday_message_is_empty_for_a_team_that_is_out_and_repeats_no_told_line() -> None:
    kickoff = at(SUN, "13:00")
    kickoffs = {"BUF": kickoff, "MIA": kickoff}
    found = week(a_out(), ["A"])
    advice = advise(found)
    [line] = saturday_lines(found, advice, kickoffs)
    assert line == "Player A is out. Start Player B (+8.4)."
    assert saturday_lines(found, advice, kickoffs, said=[line]) == []
    gone = week(a_out(), ["A"], out=True)
    assert saturday_lines(gone, advice, kickoffs) == []
