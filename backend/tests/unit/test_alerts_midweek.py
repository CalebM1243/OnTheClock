"""The Thursday to Saturday waiver message (issue #1882): when a look is due, what counts
as news, and never twice. Nothing was measured for it. Driven by a clock; nothing waits
for real."""

from __future__ import annotations

import asyncio
from collections.abc import Iterator
from datetime import datetime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import pytest

from ontheclock.alerts_push.loop import (
    EVENING_MARK,
    MIDWEEK_MARK,
    AlertLoop,
    EveningLook,
    Read,
    SleeperWaiverReader,
    WaiverRead,
)
from ontheclock.alerts_push.midweek import (
    LIVES,
    TITLE,
    answer_adds,
    earlier_ends,
    midweek_end,
    midweek_lines,
)
from ontheclock.alerts_push.store import League, PushStore, Told
from ontheclock.alerts_push.sunday import CHECK, waiver_lines
from ontheclock.alerts_push.webpush import Delivery
from ontheclock.alerts_push.words import PICKUPS_LOCKED
from ontheclock.api.waivers import WaiverAdvice
from ontheclock.sealing import DataKey
from ontheclock.waivers.addable import Add
from ontheclock.waivers.matchup import EASTERN, Slate
from tests.unit.test_alerts_evening import Evening, _guillotine
from tests.unit.test_alerts_loop import World, at
from tests.unit.test_alerts_sunday import _swap, tab

LAST_SAT = "2027-10-02"
MON = "2027-10-04"
TUE = "2027-10-05"
WED = "2027-10-06"
THU = "2027-10-07"
FRI = "2027-10-08"
SAT = "2027-10-09"
SUN = "2027-10-10"
THURSDAY_GAME = at(THU, "20:15")
SUNDAY_GAME = at(SUN, "13:00")
WEDNESDAY_RUN = at(WED, "03:00")
THURSDAY_RUN = at(THU, "03:00")
URL = "/app/league/#waivers/sleeper/1/someone"


def week() -> Slate:
    return Slate(2027, 5, {"SEA": THURSDAY_GAME, "BUF": SUNDAY_GAME})


@pytest.fixture
def store(tmp_path: Path) -> Iterator[PushStore]:
    made = PushStore(tmp_path / "a.sqlite3", key=DataKey("d" * 44))
    yield made
    made.close()


def answer(*adds: tuple[str, Add], **more: Any) -> WaiverAdvice:
    """The Waivers tab's answer with one move for each of ``adds`` (player, whether he
    can be added), in that order."""
    advice = tab()
    [one] = advice.moves
    moves = [
        one.model_copy(
            update={
                "add": one.add.model_copy(update={"player_id": pid, "name": f"Player {pid}"}),
                "addable": state.value,
            }
        )
        for pid, state in adds
    ]
    return advice.model_copy(update={"week": 5, "moves": moves, **more})


def free(*players: str) -> WaiverAdvice:
    return answer(*((p, Add.NOW) for p in players))


# ---------------------------------------------------------------- when a look is due


@pytest.mark.parametrize(
    ("day", "due"),
    [(MON, False), (TUE, False), (WED, False), (THU, True), (FRI, True), (SAT, True), (SUN, False)],
)
def test_a_look_is_due_on_thursday_friday_and_saturday_evening(day: str, due: bool) -> None:
    slate = Slate(2027, 5, {"BUF": at("2027-10-11", "20:15")})  # a game still ahead all week
    assert (midweek_end(slate, at(day, "20:10")) is not None) is due


@pytest.mark.parametrize(
    ("clock", "inside"),
    [("19:55", False), ("20:00", True), ("20:15", True), ("20:30", True), ("20:35", False)],
)
def test_the_window_is_the_evening_waiver_messages_own(clock: str, inside: bool) -> None:
    end = midweek_end(week(), at(FRI, clock))
    assert (end is not None) is inside
    if end is not None:
        assert end == at(FRI, "20:30")


def test_no_look_once_every_game_of_the_week_has_started() -> None:
    now = at(SAT, "20:10")
    assert midweek_end(Slate(2027, 5, {"BUF": at(SAT, "20:15")}), now) is not None
    assert midweek_end(Slate(2027, 5, {"BUF": at(SAT, "20:10")}), now) is None  # kicking off
    assert midweek_end(Slate(2027, 5, {"BUF": at(SAT, "16:30")}), now) is None
    assert midweek_end(Slate(2027, 5, {}), now) is None


def test_a_person_asleep_at_8_pm_eastern_is_looked_for_at_9_pm_their_time() -> None:
    berlin = ZoneInfo("Europe/Berlin")
    nine = datetime.fromisoformat(f"{FRI}T21:10").replace(tzinfo=berlin)
    # Friday's look, by the Eastern evening it stands for.
    assert midweek_end(week(), nine, "Europe/Berlin") == at(FRI, "20:30")
    assert midweek_end(week(), at(FRI, "20:10"), "Europe/Berlin") is None  # 2 AM in Berlin
    # Their Wednesday 9 PM is no look, their Saturday 9 PM is.
    wednesday = datetime.fromisoformat(f"{WED}T21:10").replace(tzinfo=berlin)
    saturday = datetime.fromisoformat(f"{SAT}T21:10").replace(tzinfo=berlin)
    assert midweek_end(week(), wednesday, "Europe/Berlin") is None
    assert midweek_end(week(), saturday, "Europe/Berlin") == at(SAT, "20:30")


def test_this_weeks_earlier_evenings_go_back_to_monday() -> None:
    assert earlier_ends(at(THU, "20:30")) == [at(d, "20:30") for d in (THU, WED, TUE, MON)]
    assert earlier_ends(at(SAT, "20:30"))[-1] == at(MON, "20:30")
    assert len(earlier_ends(at(SAT, "20:30"))) == 6


def test_the_earlier_evenings_stay_at_8_30_the_week_the_clocks_change() -> None:
    ends = earlier_ends(at("2027-11-11", "20:30"))  # the clocks went back on 7 November
    assert [(e.hour, e.minute) for e in ends] == [(20, 30)] * 4
    ends = earlier_ends(at("2027-11-06", "20:30"))  # the Saturday before they do
    assert [(e.hour, e.minute) for e in ends] == [(20, 30)] * 6
    assert len({e.timestamp() for e in ends}) == 6


# ---------------------------------------------------------------- what counts as news


def test_a_new_first_move_for_a_free_player_is_said_in_sundays_words() -> None:
    advice = free("X")
    assert midweek_lines(advice) == waiver_lines(advice)
    [line] = midweek_lines(advice)
    assert line.startswith("Add Player X, drop Player B (+")


@pytest.mark.parametrize("state", [Add.CLAIM, Add.NO, Add.UNKNOWN])
def test_a_first_move_that_cant_certainly_be_made_now_is_not_news(state: Add) -> None:
    assert midweek_lines(answer(("X", state), ("Y", Add.NOW))) == []


def test_a_first_move_that_only_helps_from_next_week_is_not_news() -> None:
    advice = free("X")
    later = advice.moves[0].model_copy(update={"from_next_week": True})
    assert midweek_lines(advice.model_copy(update={"moves": [later]})) == []


def test_a_first_move_already_told_this_week_is_not_news_whatever_follows() -> None:
    assert midweek_lines(free("X", "Y"), {"X"}) == []
    assert midweek_lines(free("X"), {"X", "Z"}) == []


def test_a_second_move_already_told_is_left_out_of_the_news() -> None:
    both = midweek_lines(free("X", "Y"))
    assert [line.split(",")[0] for line in both] == ["Add Player X", "Add Player Y"]
    [only] = midweek_lines(free("X", "Y"), {"Y"})
    assert only.startswith("Add Player X")


def test_a_second_move_that_cant_be_told_carries_sundays_caution() -> None:
    lines = midweek_lines(answer(("X", Add.NOW), ("Y", Add.UNKNOWN)))
    assert lines[1].endswith(CHECK.format(name="Player Y"))


def test_no_moves_and_a_defense_swap_alone_say_nothing() -> None:
    assert midweek_lines(answer()) == []
    assert midweek_lines(answer(streams=[_swap(Add.NOW)])) == []
    # With a move, the swap is still left to the evening and Sunday messages.
    [line] = midweek_lines(free("X").model_copy(update={"streams": [_swap(Add.NOW)]}))
    assert "Defense" not in line


def test_a_guillotine_team_that_is_out_hears_nothing() -> None:
    assert midweek_lines(free("X").model_copy(update={"guillotine": _guillotine(out=True)})) == []
    assert midweek_lines(free("X").model_copy(update={"guillotine": _guillotine(over=True)})) == []
    assert len(midweek_lines(free("X").model_copy(update={"guillotine": _guillotine()}))) == 1


def test_a_team_over_its_roster_limit_is_told_to_drop_first() -> None:
    from ontheclock.api.over_roster import over_roster_out
    from ontheclock.waivers.roster_size import OverRoster

    over = over_roster_out(OverRoster(count=1))
    lines = midweek_lines(free("X").model_copy(update={"over_roster": over}))
    assert lines[0] == PICKUPS_LOCKED
    assert lines[1].startswith("Add Player X")


def test_the_answers_adds_are_its_moves_and_its_swaps() -> None:
    swap = _swap(Add.NOW)
    swap = swap.model_copy(update={"add": swap.add.model_copy(update={"player_id": "D"})})
    advice = answer(("X", Add.NOW), ("Y", Add.CLAIM), streams=[swap])
    assert answer_adds(advice) == {"X", "Y", "D"}
    assert answer_adds(answer()) == frozenset()


# ---------------------------------------------------------------- the loop


class Midweek(Evening):
    """The evening world, with the Waivers answer each league gives at a midweek look."""

    def __init__(self, store: PushStore, start: datetime) -> None:
        self.answers: dict[str, WaiverRead | Exception] = {}
        self.asked_midweek: list[tuple[str, datetime]] = []
        super().__init__(store, start, week=5)
        self.schedule = week()

    def restart(self) -> AlertLoop:
        loop = super().restart()

        async def read(account: int, league: League, _: Slate) -> WaiverRead:
            self.asked_midweek.append((league.league_id, self.now))
            found = self.answers[league.league_id]
            if isinstance(found, Exception):
                raise found
            return found

        loop.midweek_readers = {"sleeper": read, "espn": read}
        return loop

    def league(
        self,
        league_id: str,
        read: WaiverRead | Exception,
        *,
        evening: EveningLook | None = None,
        account: int = 1,
        platform: str = "sleeper",
        waivers: bool = True,
    ) -> None:
        self.want(league_id, evening or EveningLook(WEDNESDAY_RUN), account, platform)
        if not waivers:
            self.store.watch(account, League(platform, league_id, "someone", waivers=False))
        self.answers[league_id] = read

    def says(self, league_id: str, advice: WaiverAdvice) -> None:
        self.answers[league_id] = WaiverRead(advice)

    def titles(self) -> list[str]:
        return [s["title"] for s in self.sent]


def nothing() -> WaiverRead:
    return WaiverRead(answer())


def test_it_sends_once_when_a_new_first_move_appears_on_friday(store: PushStore) -> None:
    world = Midweek(store, at(THU, "19:30"))
    world.league("1", nothing())
    world.run_to(at(FRI, "19:55"))
    assert world.sent == []
    assert [n for n, _ in world.asked_midweek] == ["1"]  # Thursday: once, nothing new
    world.says("1", free("X"))  # a starter is ruled out on Friday: his fill-in tops the tab
    world.run_to(at(SUN, "10:00"))
    [sent] = world.sent
    assert sent["title"] == TITLE == "Waivers: new since Wednesday"
    assert sent["body"].startswith("Add Player X, drop Player B (+")
    assert sent["url"] == URL
    assert sent["tag"].startswith(f"midweek-{int(at(FRI, '20:30').timestamp())}-")
    assert world.ttls == [int((at(FRI, "20:30") + LIVES - at(FRI, "20:00")).total_seconds())]
    # One look a day: Thursday, Friday, Saturday; the same move isn't news on Saturday.
    assert [n for n, _ in world.asked_midweek] == ["1", "1", "1"]
    assert [when.date().isoformat() for _, when in world.asked_midweek] == [THU, FRI, SAT]


def test_a_look_before_or_after_the_window_reads_nothing(store: PushStore) -> None:
    world = Midweek(store, at(FRI, "08:00"))
    world.league("1", WaiverRead(free("X")))
    world.run_to(at(FRI, "19:55"))
    assert world.asked_midweek == []
    world.now = at(FRI, "20:35")
    world.run_to(at(SAT, "19:55"))
    assert world.asked_midweek == []


@pytest.mark.parametrize("day", [MON, TUE, WED, SUN])
def test_no_look_on_any_other_evening(store: PushStore, day: str) -> None:
    world = Midweek(store, at(day, "19:55"))
    world.schedule = Slate(2027, 5, {"BUF": at("2027-10-11", "20:15")})
    world.league("1", WaiverRead(free("X")), evening=EveningLook())
    world.run_to(at(day, "20:40"))
    assert world.asked_midweek == []
    assert world.sent == []


def test_a_move_already_sent_the_evening_before_claims_is_silent(store: PushStore) -> None:
    """The league's claims run on Thursday at 3 AM, so the evening message goes on
    Wednesday and names X as a claim. On Thursday he is free and still the first move."""
    world = Midweek(store, at(WED, "19:55"))
    claimed = EveningLook(THURSDAY_RUN, read=WaiverRead(answer(("X", Add.CLAIM))))
    world.league("1", WaiverRead(free("X")), evening=claimed)
    world.run_to(at(SUN, "10:00"))
    assert world.titles() == ["Waiver claims run tonight"]
    assert [when.date().isoformat() for _, when in world.asked_midweek] == [THU, FRI, SAT]


def test_a_move_under_the_evening_messages_more_line_is_not_news_either(
    store: PushStore,
) -> None:
    """Tuesday's message names two claims of the answer's three; the third was on the
    Waivers tab it pointed to. Once the first two are made, he is the first move."""
    world = Midweek(store, at(TUE, "19:55"))
    three = answer(("X", Add.CLAIM), ("Y", Add.CLAIM), ("Z", Add.CLAIM))
    world.league(
        "1", WaiverRead(free("Z")), evening=EveningLook(WEDNESDAY_RUN, read=WaiverRead(three))
    )
    world.run_to(at(SUN, "10:00"))
    assert world.titles() == ["Waiver claims run tonight"]


def test_a_new_player_after_the_evening_message_is_news(store: PushStore) -> None:
    world = Midweek(store, at(TUE, "19:55"))
    claimed = EveningLook(WEDNESDAY_RUN, read=WaiverRead(answer(("X", Add.CLAIM))))
    world.league("1", WaiverRead(free("X")), evening=claimed)
    world.run_to(at(FRI, "19:55"))
    world.says("1", free("NEW", "X"))
    world.run_to(at(SUN, "10:00"))
    assert world.titles() == ["Waiver claims run tonight", TITLE]
    assert world.bodies[1].startswith("Add Player NEW")
    assert "Player X" not in world.bodies[1]  # told on Tuesday


def test_a_player_on_waivers_is_silent_until_he_is_free(store: PushStore) -> None:
    world = Midweek(store, at(THU, "19:55"))
    world.league("1", WaiverRead(answer(("X", Add.CLAIM))))
    world.run_to(at(FRI, "19:55"))
    assert world.sent == []
    world.says("1", free("X"))  # he cleared waivers
    world.run_to(at(FRI, "20:40"))
    assert world.titles() == [TITLE]


def test_the_switch_off_reads_and_sends_nothing(store: PushStore) -> None:
    world = Midweek(store, at(THU, "19:55"))
    world.league("1", WaiverRead(free("X")), waivers=False)
    world.run_to(at(SUN, "10:00"))
    assert world.asked_midweek == []
    assert world.sent == []


def test_a_muted_league_reads_and_sends_nothing(store: PushStore) -> None:
    world = Midweek(store, at(THU, "19:55"))
    world.league("1", WaiverRead(free("X")))
    store.watch(1, League("sleeper", "1", "someone", waivers=True, muted=True))
    world.run_to(at(THU, "20:40"))
    assert world.asked_midweek == []
    assert world.sent == []


@pytest.mark.parametrize("broken", [WaiverRead(failed=True), RuntimeError("down")])
def test_a_failed_read_never_sends_and_never_blocks_another_league(
    store: PushStore, broken: WaiverRead | Exception
) -> None:
    world = Midweek(store, at(THU, "19:55"))
    world.league("1", broken)
    world.league("2", WaiverRead(free("X")))
    world.run_to(at(THU, "20:40"))
    [sent] = world.sent
    assert sent["url"] == "/app/league/#waivers/sleeper/2/someone"
    assert "check" not in sent["body"].lower()  # it never says it couldn't look
    # The broken league was asked again at every check of the window, the other once.
    asked = [n for n, _ in world.asked_midweek]
    assert asked.count("2") == 1
    assert asked.count("1") == 7  # 8:00 to 8:30, every five minutes


def test_a_league_that_reads_again_inside_the_window_is_told_then(store: PushStore) -> None:
    world = Midweek(store, at(THU, "19:55"))
    world.league("1", WaiverRead(failed=True))
    world.run_to(at(THU, "20:10"))
    assert world.sent == []
    world.says("1", free("X"))
    world.run_to(at(THU, "20:40"))
    assert world.titles() == [TITLE]


def test_a_league_unreadable_all_evening_is_looked_at_again_the_next(store: PushStore) -> None:
    world = Midweek(store, at(THU, "19:55"))
    world.league("1", WaiverRead(failed=True))
    world.run_to(at(FRI, "19:55"))
    world.says("1", free("X"))
    world.run_to(at(FRI, "20:40"))
    assert world.titles() == [TITLE]


def test_at_most_one_message_a_league_a_day(store: PushStore) -> None:
    world = Midweek(store, at(THU, "19:55"))
    world.league("1", WaiverRead(free("X")))
    world.run_to(at(THU, "20:05"))
    world.says("1", free("Y"))  # the tab changes its mind ten minutes later
    world.run_to(at(THU, "20:40"))
    assert world.titles() == [TITLE]
    assert "Player X" in world.bodies[0]
    world.run_to(at(FRI, "20:40"))  # Friday's look does tell of the new player
    assert world.titles() == [TITLE, TITLE]
    assert world.bodies[1].startswith("Add Player Y")


def test_nothing_new_today_does_not_stop_tomorrows_news(store: PushStore) -> None:
    world = Midweek(store, at(THU, "19:55"))
    world.league("1", nothing())
    world.run_to(at(FRI, "20:40"))
    world.says("1", free("X"))
    world.run_to(at(SAT, "20:40"))
    assert world.titles() == [TITLE]
    assert world.ttls == [int((at(SAT, "20:30") + LIVES - at(SAT, "20:00")).total_seconds())]


def test_two_leagues_share_one_notification(store: PushStore) -> None:
    world = Midweek(store, at(THU, "19:55"))
    world.league("1", WaiverRead(free("X")))
    world.league("2", WaiverRead(free("Y")))
    world.league("3", nothing())
    world.run_to(at(THU, "20:40"))
    [sent] = world.sent
    assert sent["title"] == TITLE
    assert "Player X" in sent["body"]
    assert "Player Y" in sent["body"]
    assert sent["url"] == "/app/league/#leagues"


def test_each_league_is_judged_by_its_own_messages(store: PushStore) -> None:
    world = Midweek(store, at(TUE, "19:55"))
    claimed = EveningLook(WEDNESDAY_RUN, read=WaiverRead(answer(("X", Add.CLAIM))))
    world.league("1", WaiverRead(free("X")), evening=claimed)
    world.league("2", WaiverRead(free("X")))  # the same player, never told in this league
    world.run_to(at(THU, "20:40"))
    assert world.titles() == ["Waiver claims run tonight", TITLE]
    assert world.sent[1]["url"] == "/app/league/#waivers/sleeper/2/someone"


def test_two_accounts_are_told_apart(store: PushStore) -> None:
    world = Midweek(store, at(THU, "19:55"))
    world.league("1", WaiverRead(free("X")), account=1)
    world.league("2", nothing(), account=2)
    world.run_to(at(THU, "20:40"))
    assert world.titles() == [TITLE]
    assert store.told(1, League("sleeper", "1", "someone"), _mark(THU)).added == {"X"}
    assert store.told(2, League("sleeper", "2", "someone"), _mark(THU)).added == frozenset()


def _mark(day: str, mark: float = MIDWEEK_MARK) -> float:
    return at(day, "20:30").timestamp() + mark


def test_a_restart_inside_the_window_sends_nothing_twice(store: PushStore) -> None:
    world = Midweek(store, at(THU, "19:55"))
    world.league("1", WaiverRead(free("X")))
    world.run_to(at(THU, "20:05"))
    world.restart()
    world.run_to(at(THU, "20:40"))
    assert world.titles() == [TITLE]
    assert len(world.asked_midweek) == 1


def test_a_message_that_got_nowhere_is_tried_again(store: PushStore) -> None:
    world = Midweek(store, at(THU, "19:55"))
    world.league("1", WaiverRead(free("X")))
    world.outcome = Delivery.FAILED
    world.run_to(at(THU, "20:10"))
    assert world.sent == []
    assert store.told(1, League("sleeper", "1", "someone"), _mark(THU)) == Told()
    world.outcome = Delivery.SENT
    world.run_to(at(THU, "20:40"))
    assert world.titles() == [TITLE]
    # ... and one that never got through all evening doesn't count as told on Friday.
    world = Midweek(store, at(FRI, "19:55"))
    world.league("9", WaiverRead(free("X")))
    world.outcome = Delivery.FAILED
    world.run_to(at(FRI, "20:40"))
    world.outcome = Delivery.SENT
    world.run_to(at(SAT, "20:40"))
    assert world.titles() == [TITLE]


def test_no_message_once_the_weeks_games_have_all_started(store: PushStore) -> None:
    world = Midweek(store, at(SAT, "19:55"))
    world.schedule = Slate(2027, 5, {"BUF": at(SAT, "16:30"), "SEA": THURSDAY_GAME})
    world.league("1", WaiverRead(free("X")))
    world.run_to(at(SAT, "20:40"))
    assert world.asked_midweek == []
    assert world.sent == []


def test_a_league_with_nothing_to_read_is_settled_in_silence(store: PushStore) -> None:
    """Pickups switched off, the season over, the team gone: the reader has no answer."""
    world = Midweek(store, at(THU, "19:55"))
    world.league("1", WaiverRead())
    world.run_to(at(THU, "20:40"))
    assert world.sent == []
    assert len(world.asked_midweek) == 1


def test_an_espn_league_not_opened_this_week_is_silent_and_asked_again(
    store: PushStore,
) -> None:
    world = Midweek(store, at(THU, "19:55"))
    world.league(
        "7", WaiverRead(say="Open your league on ESPN."), evening=EveningLook(), platform="espn"
    )
    world.run_to(at(THU, "20:10"))
    assert world.sent == []
    assert len(world.asked_midweek) == 3  # 8:00, 8:05, 8:10: never settled
    world.answers["7"] = WaiverRead(free("X"), note="ESPN read 8:05 PM.")
    world.run_to(at(THU, "20:40"))
    [sent] = world.sent
    assert sent["title"] == TITLE
    assert sent["body"].endswith("ESPN read 8:05 PM.")
    assert sent["url"] == "/app/league/#waivers/espn/7/someone"


def test_last_weeks_messages_are_not_this_weeks(store: PushStore) -> None:
    """X was told last Saturday and never added; on Thursday he tops the tab again."""
    world = Midweek(store, at(THU, "19:55"))
    world.league("1", WaiverRead(free("X")))
    league = League("sleeper", "1", "someone")
    last = at(LAST_SAT, "20:30").timestamp() + MIDWEEK_MARK
    store.tell(1, league, last, Told(1, checked=True, added=frozenset({"X"})))
    world.run_to(at(THU, "20:40"))
    assert world.titles() == [TITLE]


@pytest.mark.parametrize("mark", [EVENING_MARK, MIDWEEK_MARK])
@pytest.mark.parametrize("day", [MON, TUE, WED])
def test_every_waiver_message_since_monday_counts(store: PushStore, day: str, mark: float) -> None:
    world = Midweek(store, at(THU, "19:55"))
    world.league("1", WaiverRead(free("X")))
    league = League("sleeper", "1", "someone")
    store.tell(1, league, _mark(day, mark), Told(1, checked=True, added=frozenset({"X"})))
    world.run_to(at(SAT, "20:40"))
    assert world.sent == []


def test_the_evening_message_keeps_its_answers_players(store: PushStore) -> None:
    world = Midweek(store, at(TUE, "19:55"))
    three = answer(("X", Add.CLAIM), ("Y", Add.CLAIM), ("Z", Add.NOW))
    world.league("1", nothing(), evening=EveningLook(WEDNESDAY_RUN, read=WaiverRead(three)))
    world.league(
        "7",
        nothing(),
        evening=EveningLook(
            read=WaiverRead(say="Open your league on ESPN before tonight's waivers.")
        ),
        platform="espn",
    )
    world.run_to(at(TUE, "20:40"))
    kept = store.told(1, League("sleeper", "1", "someone"), _mark(TUE, EVENING_MARK))
    assert (kept.count, kept.added) == (1, frozenset({"X", "Y", "Z"}))
    said = store.told(1, League("espn", "7", "someone"), _mark(TUE, EVENING_MARK))
    assert said.added == frozenset()  # "open your league" told of nobody


def test_a_knocked_out_team_in_its_last_week_hears_nothing(store: PushStore) -> None:
    from dataclasses import replace

    from ontheclock.lineups.league import Playoffs
    from tests.unit.test_alerts_loop import player
    from tests.unit.test_alerts_loop import week as lineup_week

    world = Midweek(store, at(THU, "19:55"))
    world.league("1", WaiverRead(free("X").model_copy(update={"last_week": True})))
    team = lineup_week([player("A", "BUF", 10.0)], ["A"], number=5)
    world.reads["1"] = Read(replace(team, playoffs=Playoffs("final", "out", False)))
    world.run_to(at(THU, "20:40"))
    assert world.sent == []
    assert len(world.asked_midweek) == 1
    # The same answer for a team still playing its final is told.
    world.league("2", WaiverRead(free("X").model_copy(update={"last_week": True})))
    world.reads["2"] = Read(replace(team, playoffs=Playoffs("final", "in", False)))
    world.run_to(at(FRI, "20:40"))
    assert world.titles() == [TITLE]


def test_the_loop_default_reads_no_midweek_waivers(store: PushStore) -> None:
    assert World(store, week(), at(THU, "20:00")).loop.midweek_readers == {}


def test_many_slow_leagues_stop_at_the_time_budget_and_the_rest_stay_due(
    store: PushStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    from ontheclock.alerts_push import loop as alert_loop

    monkeypatch.setattr(alert_loop, "EVENING_READ_SECONDS", 0.05)
    world = Midweek(store, at(THU, "20:00"))
    for n in range(6):
        world.league(str(n), WaiverRead(free(f"P{n}")))
    inner = world.loop.midweek_readers["sleeper"]

    async def slow(account: int, league: League, slate: Slate) -> WaiverRead:
        await asyncio.sleep(0.04)
        return await inner(account, league, slate)

    world.loop.midweek_readers = {"sleeper": slow}
    world.run_to(at(THU, "20:00"))
    first = len(world.asked_midweek)
    assert 1 <= first < 6  # the first league always gets its turn, the budget stops the rest
    world.loop.midweek_readers = {"sleeper": inner}
    world.run_to(at(THU, "20:40"))
    assert sorted(n for n, _ in world.asked_midweek) == [str(n) for n in range(6)]  # each once
    told = "\n".join(world.bodies)
    assert all(f"Player P{n}" in told for n in range(6))


# ---------------------------------------------------------------- the Sleeper reader


class FakeService:
    def __init__(self, off: bool | Exception) -> None:
        self.off = off
        self.asked: list[str] = []

    async def adds_off(self, league_id: str) -> bool:
        self.asked.append(league_id)
        if isinstance(self.off, Exception):
            raise self.off
        return self.off


def _sleeper(off: bool | Exception) -> tuple[SleeperWaiverReader, list[Any]]:
    made = SleeperWaiverReader(FakeService(off), None)  # type: ignore[arg-type]
    read: list[Any] = []

    async def tab_answer(*args: Any, **kwargs: Any) -> WaiverRead:
        read.append((args[3], kwargs))
        return WaiverRead(free("X"))

    made._read = tab_answer  # type: ignore[method-assign]
    return made, read


LEAGUE = League("sleeper", "1", "someone", waivers=True)


def test_the_sleeper_read_is_the_tabs_whole_answer() -> None:
    made, read = _sleeper(False)
    found = asyncio.run(made.midweek(1, LEAGUE, week()))
    assert found.advice is not None
    assert read == [(frozenset(), {})]  # kickers and defenses stay in, this week only


def test_a_sleeper_league_with_pickups_off_has_nothing_to_say() -> None:
    made, read = _sleeper(True)
    assert asyncio.run(made.midweek(1, LEAGUE, week())) == WaiverRead()
    assert read == []


def test_a_sleeper_league_whose_setting_cant_be_read_counts_as_failed() -> None:
    made, read = _sleeper(RuntimeError("down"))
    assert asyncio.run(made.midweek(1, LEAGUE, week())) == WaiverRead(failed=True)
    assert read == []


def test_the_eastern_window_is_the_marks_own_zone() -> None:
    assert at(THU, "20:30").tzinfo is not None
    assert at(THU, "20:30").astimezone(EASTERN).hour == 20
