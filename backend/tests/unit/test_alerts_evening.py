"""The alert the evening before a league's main waiver run (issue #819): when it is due,
what it names, and never twice. It is a convenience: no points were measured for it.
Driven by a clock; nothing waits for real."""

from __future__ import annotations

import asyncio
from collections.abc import Iterator
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import pytest

from ontheclock.alerts_push.evening import (
    OPEN_ESPN,
    UNSEEN,
    espn_run,
    evening_lines,
    finished_week,
    is_due,
    season_under_way,
    tonight,
    window_before,
)
from ontheclock.alerts_push.loop import (
    AlertLoop,
    EveningLook,
    Read,
    SleeperWaiverReader,
    WaiverRead,
)
from ontheclock.alerts_push.store import League, PushStore
from ontheclock.alerts_push.webpush import Delivery
from ontheclock.api.waivers import WaiverAdvice, WaiverIrReturn
from ontheclock.sealing import DataKey
from ontheclock.waivers.addable import Add, next_run, run_schedule
from ontheclock.waivers.matchup import EASTERN, Slate
from tests.unit.test_alerts_loop import World, at, device, slate
from tests.unit.test_alerts_sunday import _moves, _swap, tab

PACIFIC = ZoneInfo("America/Los_Angeles")
TUE = "2027-10-05"
MON = "2027-10-04"
WED = "2027-10-06"
THU = "2027-10-07"
WEDNESDAY_RUN = datetime.fromisoformat(f"{WED}T03:00").replace(tzinfo=EASTERN)
CLAIM = tab(Add.CLAIM)


@pytest.fixture
def store(tmp_path: Path) -> Iterator[PushStore]:
    made = PushStore(tmp_path / "a.sqlite3", key=DataKey("d" * 44))
    yield made
    made.close()


# ---------------------------------------------------------------- the window


@pytest.mark.parametrize(
    ("run", "evening"),
    [
        (f"{WED}T03:00", f"{TUE}"),  # Wednesday run: Tuesday evening
        (f"{THU}T03:00", f"{WED}"),  # Thursday run: Wednesday evening
        (f"{TUE}T03:00", f"{MON}"),  # Tuesday run: Monday evening
        (f"{WED}T23:00", f"{WED}"),  # a run at 8 PM Pacific: that same evening
        (f"{WED}T22:00", f"{TUE}"),  # 9 PM Eastern is under 2 hours after 8:30: the night before
    ],
)
def test_the_window_is_the_last_evening_ending_two_hours_before_the_run(
    run: str, evening: str
) -> None:
    start, end = window_before(datetime.fromisoformat(run).replace(tzinfo=EASTERN))
    assert (start.date().isoformat(), start.time().isoformat()) == (evening, "20:00:00")
    assert end - start == timedelta(minutes=30)


def test_the_window_is_8_pm_eastern_the_week_the_clocks_change() -> None:
    for day in ("2027-03-10", "2027-11-10"):  # US clocks change on 14 March and 7 November
        run = datetime.fromisoformat(f"{day}T03:00").replace(tzinfo=EASTERN)
        start, end = window_before(run)
        assert (start.hour, start.minute, end.hour, end.minute) == (20, 0, 20, 30)
        assert start.date() == run.date() - timedelta(days=1)
        assert start.utcoffset() == run.utcoffset() or day == "2027-03-10"


@pytest.mark.parametrize(
    ("clock", "inside"),
    [("19:55", False), ("20:00", True), ("20:15", True), ("20:30", True), ("20:35", False)],
)
def test_tonights_window_is_8_to_8_30(clock: str, inside: bool) -> None:
    assert (tonight(at(TUE, clock)) is not None) is inside


@pytest.mark.parametrize(
    ("clock", "due"), [("19:55", False), ("20:00", True), ("20:30", True), ("20:35", False)]
)
def test_a_wednesday_run_is_due_on_tuesday_only(clock: str, due: bool) -> None:
    assert is_due(at(TUE, clock), WEDNESDAY_RUN) is due
    assert not is_due(at(MON, clock), WEDNESDAY_RUN)
    assert not is_due(at(WED, clock), WEDNESDAY_RUN)


def settings(**more: float) -> dict[str, float]:
    return {"waiver_day_of_week": 2, "waiver_clear_days": 2, **more}


def test_a_weekly_league_runs_at_3_am_eastern_whatever_hour_it_has_left_over() -> None:
    assert run_schedule(settings()) == (2, 0)
    assert run_schedule(settings(daily_waivers_hour=20)) == (2, 0)  # daily waivers off
    run = next_run(at(TUE, "20:10"), 2, 0)
    assert run == WEDNESDAY_RUN


def test_a_daily_league_runs_at_its_own_hour_pacific_once_a_week() -> None:
    schedule = run_schedule(settings(daily_waivers=1, daily_waivers_days=0, daily_waivers_hour=20))
    assert schedule == (2, 20)
    run = next_run(at(TUE, "20:10"), 2, 20)
    assert run.astimezone(PACIFIC).hour == 20
    assert run.astimezone(PACIFIC).weekday() == 2
    assert is_due(at(WED, "20:10"), run)  # an 8 PM Pacific run is alerted that same evening
    assert not is_due(at(TUE, "20:10"), run)  # not on every night


@pytest.mark.parametrize(
    "odd",
    [{"waiver_day_of_week": 9}, {"waiver_day_of_week": 1.5}, {"waiver_clear_days": -1}, {}],
)
def test_a_missing_or_odd_setting_means_no_run_and_no_alert(odd: dict[str, float]) -> None:
    assert run_schedule(odd) is None


def test_esapn_run_is_the_date_most_free_players_on_waivers_share() -> None:
    now = at(TUE, "20:00")
    ms = int(WEDNESDAY_RUN.timestamp() * 1000)
    later = ms + 86_400_000
    past = int((now - timedelta(days=1)).timestamp() * 1000)
    assert espn_run([ms, ms, later, past, None], now, 5) == WEDNESDAY_RUN
    assert espn_run([past, None], now, 2) is None
    assert espn_run([], now, 0) is None
    assert espn_run([ms, later], now, 2) == WEDNESDAY_RUN  # a tie goes to the earlier


# ---------------------------------------------------------------- the words


def test_a_claim_is_named_with_its_bid_and_the_run_is_said_to_be_after() -> None:
    advice = tab(Add.CLAIM)
    move = advice.moves[0].model_copy(update={"bid": 12})
    [line] = evening_lines(advice.model_copy(update={"moves": [move]}))
    assert line.startswith("Claim Player N, drop Player B, bid $12 (+")


def test_a_waiver_order_league_shows_no_bid() -> None:
    advice = tab(Add.CLAIM)
    free = advice.moves[0].model_copy(update={"bid": None})
    [line] = evening_lines(advice.model_copy(update={"moves": [free]}))
    assert "bid" not in line


def test_everything_that_can_be_added_now_has_no_run_to_beat() -> None:
    assert evening_lines(tab(Add.NOW)) == []
    advice = tab(Add.NO).model_copy(update={"streams": [_swap(Add.NOW)]})
    assert evening_lines(advice) == []


def test_a_move_that_cant_be_made_stops_the_list_and_a_now_move_rides_along() -> None:
    assert evening_lines(_moves(Add.NO, Add.CLAIM)) == []
    lines = evening_lines(_moves(Add.NOW, Add.CLAIM, Add.CLAIM))
    assert [line.split(",")[0] for line in lines] == ["Add Add0", "Claim Add1"]


def test_an_unknown_one_is_worded_as_a_claim_without_the_check_line() -> None:
    [line] = evening_lines(tab(Add.UNKNOWN))
    assert line.startswith("Claim Player N")
    assert "Check that" not in line


def test_a_claim_from_next_week_is_named() -> None:
    advice = tab(Add.CLAIM)
    move = advice.moves[0].model_copy(update={"from_next_week": True})
    assert len(evening_lines(advice.model_copy(update={"moves": [move]}))) == 1


def test_the_defense_swap_follows_unless_the_week_is_over() -> None:
    advice = tab(Add.CLAIM).model_copy(update={"streams": [_swap(Add.CLAIM)]})
    assert evening_lines(advice)[-1] == "Defense this week: claim Bears."
    assert len(evening_lines(advice, defense=False)) == 1
    assert evening_lines(tab(Add.NO).model_copy(update={"streams": [_swap(Add.CLAIM)]})) == [
        "Defense this week: claim Bears."
    ]


def test_a_guillotine_team_is_not_told_of_unknown_and_an_out_team_gets_nothing() -> None:
    chopped = tab(Add.UNKNOWN).model_copy(update={"guillotine": _guillotine(out=False)})
    assert evening_lines(chopped) == []
    out = tab(Add.CLAIM).model_copy(update={"guillotine": _guillotine(out=True)})
    assert evening_lines(out) == []
    assert len(evening_lines(tab(Add.CLAIM).model_copy(update={"guillotine": _guillotine()}))) == 1


def _guillotine(out: bool = False, over: bool = False) -> Any:
    from ontheclock.api.waivers import Guillotine

    return Guillotine(
        weeks_left=5,
        final_week=14,
        teams=[],
        teams_out=0,
        you_are_out=out,
        out_week=None,
        uses_faab=True,
        over=over,
    )


def test_the_week_just_finished_has_no_defense_swap() -> None:
    assert finished_week(tab(), Slate(2027, 5, {}))
    assert not finished_week(tab(), Slate(2027, 4, {}))


# ---------------------------------------------------------------- the readers


class FakeClient:
    def __init__(self, league: Any) -> None:
        self.league = league

    async def get_raw(self, path: str) -> Any:
        if isinstance(self.league, Exception):
            raise self.league
        return self.league


class FakeWaivers:
    def __init__(self, league: Any) -> None:
        self.client = FakeClient(league)


def reader(league: Any) -> SleeperWaiverReader:
    return SleeperWaiverReader(FakeWaivers(league), None)  # type: ignore[arg-type]


SLEEPER = League("sleeper", "1", "someone", waivers=True)


def look(league: Any, now: datetime, answer: WaiverRead | None = None) -> EveningLook:
    made = reader(league)
    seen: list[bool] = []

    async def read(*args: Any, **kwargs: Any) -> WaiverRead:
        seen.append(kwargs.get("previous", False))
        return answer or WaiverRead(CLAIM)

    made._read = read  # type: ignore[method-assign]
    found = asyncio.run(made.evening(1, SLEEPER, Slate(2027, 4, {}), now))
    assert found.read is None or seen == [True]  # the week just finished counts too
    return found


def test_the_sleeper_reader_reads_the_tab_only_on_the_evening_for_the_run() -> None:
    sleeper = {"settings": settings()}
    due = look(sleeper, at(TUE, "20:10"))
    assert due.run == WEDNESDAY_RUN
    assert due.read is not None
    other = look(sleeper, at(MON, "20:10"))
    assert other.run == WEDNESDAY_RUN
    assert other.read is None  # a small read, nothing more


def test_the_sleeper_reader_says_nothing_for_odd_settings_and_retries_a_failed_read() -> None:
    assert look({"settings": {"waiver_day_of_week": 9}}, at(TUE, "20:10")) == EveningLook()
    assert look({}, at(TUE, "20:10")) == EveningLook()
    assert look(RuntimeError("down"), at(TUE, "20:10")).failed


# ---------------------------------------------------------------- the loop


class Evening(World):
    """The kickoff world, with a league's next run and the tab's answer."""

    def __init__(self, store: PushStore, start: datetime, week: int = 4) -> None:
        self.looks: dict[str, EveningLook] = {}
        self.looked: list[tuple[str, datetime]] = []
        super().__init__(store, Slate(2027, week, {"BUF": at("2027-10-10", "13:00")}), start)

    def restart(self) -> AlertLoop:
        loop = super().restart()

        async def read(account: int, league: League, slate: Slate, now: datetime) -> EveningLook:
            self.looked.append((league.league_id, now))
            answer = self.looks[league.league_id]
            if isinstance(answer, Exception):
                raise answer
            if answer.run is not None and answer.read is not None and not is_due(now, answer.run):
                return EveningLook(answer.run)  # as the real readers do: not tonight's run
            return answer

        loop.evening_readers = {"sleeper": read, "espn": read}
        return loop

    def want(
        self, league_id: str, answer: EveningLook, account: int = 1, platform: str = "sleeper"
    ) -> None:
        self.store.add(account, device(f"phone{account}"))
        self.store.watch(account, League(platform, league_id, "someone", waivers=True))
        self.looks[league_id] = answer
        self.reads[league_id] = Read()


def claim(answer: WaiverAdvice | None = None, **more: Any) -> EveningLook:
    return EveningLook(WEDNESDAY_RUN, read=WaiverRead(answer or CLAIM, **more))


def test_one_notification_at_8_pm_the_evening_before_the_run(store: PushStore) -> None:
    world = Evening(store, at(TUE, "19:30"))
    world.want("1", claim())
    world.run_to(at(TUE, "19:55"))
    assert world.looked == []
    world.run_to(at(TUE, "20:40"))
    [sent] = world.sent
    assert sent["title"] == "Waiver claims run tonight"
    assert sent["body"].startswith("Claim Player N, drop Player B")
    assert sent["body"].endswith(UNSEEN)
    assert sent["url"] == "/app/league/#waivers/sleeper/1/someone"
    assert world.ttls == [(WEDNESDAY_RUN - at(TUE, "20:00")).seconds]  # lives until the run
    assert [n for n, _ in world.looked] == ["1"]  # once, not at every check


def test_nothing_is_asked_or_sent_on_any_other_evening(store: PushStore) -> None:
    world = Evening(store, at(MON, "19:30"))
    world.want("1", claim())
    world.run_to(at(MON, "20:40"))
    assert world.sent == []


def test_a_restart_inside_the_window_sends_nothing_twice(store: PushStore) -> None:
    world = Evening(store, at(TUE, "19:55"))
    world.want("1", claim())
    world.run_to(at(TUE, "20:05"))
    assert len(world.sent) == 1
    world.restart()
    world.now = at(TUE, "20:10")
    world.run_to(at(TUE, "20:30"))
    assert len(world.sent) == 1


@pytest.mark.parametrize(
    "answer",
    [
        EveningLook(WEDNESDAY_RUN, read=WaiverRead(tab(Add.NOW))),
        EveningLook(WEDNESDAY_RUN, read=WaiverRead(tab(Add.NO))),
        EveningLook(WEDNESDAY_RUN, read=WaiverRead(tab().model_copy(update={"moves": []}))),
        EveningLook(WEDNESDAY_RUN, read=WaiverRead()),
        EveningLook(),
        EveningLook(WEDNESDAY_RUN),
    ],
    ids=["only now", "locked", "no move", "nothing to say", "no run known", "not tonight"],
)
def test_nothing_worth_doing_is_silence_and_one_look(store: PushStore, answer: EveningLook) -> None:
    world = Evening(store, at(TUE, "19:55"))
    world.want("1", answer)
    world.run_to(at(TUE, "20:40"))
    assert world.sent == []
    assert len(world.looked) == 1


def test_two_leagues_with_the_same_run_share_one_notification(store: PushStore) -> None:
    world = Evening(store, at(TUE, "19:55"))
    world.want("1", claim())
    world.want("2", claim(_moves(Add.CLAIM)))
    world.run_to(at(TUE, "20:40"))
    [sent] = world.sent
    assert sent["body"].count("Claim") >= 2
    assert sent["body"].endswith(UNSEEN)


def test_a_league_whose_run_is_another_night_waits_for_its_own(store: PushStore) -> None:
    world = Evening(store, at(TUE, "19:55"))
    world.want("1", claim())
    world.want("2", EveningLook(WEDNESDAY_RUN + timedelta(days=1)))
    world.run_to(at(TUE, "20:40"))
    assert len(world.sent) == 1
    assert "League" not in world.sent[0]["body"].splitlines()[0]


def test_the_switch_off_asks_nothing(store: PushStore) -> None:
    world = Evening(store, at(TUE, "19:55"))
    world.want("1", claim())
    store.unwatch(1, "sleeper", "1")
    store.watch(1, League("sleeper", "1", "someone", waivers=False))
    world.run_to(at(TUE, "20:40"))
    assert world.looked == []
    assert world.sent == []


def test_down_at_8_and_back_at_8_10_sends_once_and_down_until_8_30_sends_nothing(
    store: PushStore,
) -> None:
    world = Evening(store, at(TUE, "19:55"))
    world.want("1", EveningLook(failed=True))
    world.run_to(at(TUE, "20:05"))
    assert world.sent == []
    world.looks["1"] = claim()
    world.run_to(at(TUE, "20:40"))
    assert len(world.sent) == 1
    again = Evening(store, at(TUE, "19:55"))
    again.store.unwatch(1, "sleeper", "1")
    again.want("2", EveningLook(failed=True))
    again.run_to(at(TUE, "20:40"))
    assert again.sent == []  # silence: no "couldn't check"


def test_an_error_in_a_reader_is_tried_again_and_stops_nothing_else(store: PushStore) -> None:
    world = Evening(store, at(TUE, "19:55"))
    world.want("1", RuntimeError("boom"))  # type: ignore[arg-type]
    world.want("2", claim())
    world.run_to(at(TUE, "20:40"))
    assert len(world.sent) == 1


def test_a_push_that_failed_for_every_phone_does_not_count_as_sent(store: PushStore) -> None:
    world = Evening(store, at(TUE, "19:55"))
    world.want("1", claim())
    world.outcome = Delivery.FAILED
    world.run_to(at(TUE, "20:05"))
    assert world.sent == []
    world.outcome = Delivery.SENT
    world.run_to(at(TUE, "20:40"))
    assert len(world.sent) == 1


def test_five_accounts_each_get_their_own_notification(store: PushStore) -> None:
    world = Evening(store, at(TUE, "19:55"))
    for account in range(1, 6):
        world.want(str(account), claim(), account=account)
    world.run_to(at(TUE, "20:40"))
    assert len(world.sent) == 5


def test_monday_evening_after_the_last_kickoff_names_no_defense(store: PushStore) -> None:
    # The slate is already on week 5, the tab still on week 4: the finished week counts.
    world = Evening(store, at(MON, "19:55"), week=5)
    advice = tab(Add.CLAIM).model_copy(update={"streams": [_swap(Add.CLAIM)]})
    tuesday_run = datetime.fromisoformat(f"{TUE}T03:00").replace(tzinfo=EASTERN)
    world.want("1", EveningLook(tuesday_run, read=WaiverRead(advice)))
    world.run_to(at(MON, "20:40"))
    [sent] = world.sent
    assert "Defense" not in sent["body"]
    assert "Claim Player N" in sent["body"]


def test_the_note_about_an_old_read_ends_the_lines(store: PushStore) -> None:
    world = Evening(store, at(TUE, "19:55"))
    world.want("1", claim(note="From your last visit on Monday."))
    world.run_to(at(TUE, "20:10"))
    assert "From your last visit on Monday." in world.sent[0]["body"]


# ---------------------------------------------------------------- ESPN with no usable read


def say() -> EveningLook:
    return EveningLook(read=WaiverRead(say=OPEN_ESPN))


def test_espn_with_no_read_is_told_once_on_tuesday(store: PushStore) -> None:
    world = Evening(store, at(TUE, "19:55"))
    world.want("9", say(), platform="espn")
    world.run_to(at(TUE, "20:40"))
    [sent] = world.sent
    assert sent["body"] == OPEN_ESPN  # no "can't see your claims" line for it


def test_espn_is_not_told_on_another_evening(store: PushStore) -> None:
    world = Evening(store, at(MON, "19:55"))
    world.want("9", say(), platform="espn")
    world.run_to(at(MON, "20:40"))
    assert world.sent == []
    assert len(world.looked) == 1


def test_a_fresh_read_inside_the_window_brings_the_moves(store: PushStore) -> None:
    world = Evening(store, at(TUE, "19:55"))
    world.want("9", say(), platform="espn")
    world.run_to(at(TUE, "20:05"))
    assert [s["body"] for s in world.sent] == [OPEN_ESPN]
    world.looks["9"] = claim()
    world.run_to(at(TUE, "20:40"))
    assert len(world.sent) == 2
    assert world.sent[1]["body"].startswith("Claim Player N")
    world.run_to(at(TUE, "20:45"))
    assert len(world.sent) == 2


def test_the_loop_default_reads_no_evening_waivers(store: PushStore) -> None:
    assert (
        World(store, slate(BUF=at("2027-10-10", "13:00")), at(TUE, "20:00")).loop.evening_readers
        == {}
    )


# ---------------------------------------------------------------- the ESPN reader


def _espn_snapshot(process: int | None) -> Any:
    from ontheclock.waivers.espn import EspnWaiverSnapshot

    def player(pid: int, **more: Any) -> dict[str, Any]:
        return {
            "id": pid, "fullName": f"P{pid}", "defaultPositionId": 2, "proTeamId": 2,
            "projected": 5, "seasonProjected": 50, **more,
        }  # fmt: skip

    free = {"status": "WAIVERS", "waiverProcessDate": process}
    return EspnWaiverSnapshot.model_validate(
        {
            "season": 2027,
            "period": 4,
            "teamId": 1,
            "lineupSlotCounts": {"2": 1, "20": 1},
            "teams": [{"id": 1, "players": [1, 2]}],
            # Player 1 is on a roster: his waiver date doesn't count.
            "players": [player(1, **free), player(2), player(4, **free), player(5, **free)],
        }
    )


def espn_look(process: int | None, now: datetime, read_at: datetime | None = None) -> EveningLook:
    from ontheclock.alerts_push.espn import EspnWaiverReader
    from ontheclock.waivers.espn_store import Kept

    when = read_at or now - timedelta(minutes=5)
    snapshot = _espn_snapshot(process)
    kept = Kept("11", 2027, None, when, 0.0, period=4, snapshot=snapshot)  # type: ignore[arg-type]
    advice = CLAIM.model_copy(update={"injuries_at": now})

    async def tab_of(account: int, league_id: str) -> Any:
        return advice, kept

    espn = EspnWaiverReader(tab_of, clock=lambda: now)
    return asyncio.run(espn.evening(7, League("espn", "11"), Slate(2027, 4, {}), now))


def test_espn_takes_the_run_free_players_on_waivers_share_and_reads_on_its_evening() -> None:
    process = int(WEDNESDAY_RUN.timestamp() * 1000)
    found = espn_look(process, at(TUE, "20:10"))
    assert found.run == WEDNESDAY_RUN
    assert found.read is not None
    assert found.read.advice is not None
    assert found.read.note.startswith("As of ESPN at")
    elsewhere = espn_look(process, at(MON, "20:10"))
    assert elsewhere.run == WEDNESDAY_RUN
    assert elsewhere.read is None


def test_espn_with_no_date_ahead_has_no_run_and_says_nothing() -> None:
    assert espn_look(None, at(TUE, "20:10")) == EveningLook()
    gone = int((at(TUE, "20:10") - timedelta(days=1)).timestamp() * 1000)
    assert espn_look(gone, at(TUE, "20:10")) == EveningLook()


def test_espn_with_a_read_over_a_day_old_says_to_open_the_league() -> None:
    process = int(WEDNESDAY_RUN.timestamp() * 1000)
    old = espn_look(process, at(TUE, "20:10"), read_at=at(MON, "18:00"))
    assert old.read is not None
    assert old.read.say == OPEN_ESPN


def test_espn_with_no_read_at_all_says_to_open_the_league() -> None:
    from ontheclock.alerts_push.espn import EspnWaiverReader

    async def none(account: int, league_id: str) -> None:
        return None

    espn = EspnWaiverReader(none)
    found = asyncio.run(espn.evening(7, League("espn", "11"), Slate(2027, 4, {}), at(TUE, "20:10")))
    assert found.read is not None
    assert found.read.say == OPEN_ESPN


# ---------------------------------------------------------------- the review of PR 895


def test_the_season_must_be_under_way_for_the_open_your_league_line() -> None:
    soon = Slate(2027, 5, {"BUF": at("2027-10-10", "13:00")})
    assert season_under_way(soon, at(TUE, "20:10"))
    assert not season_under_way(Slate(2027, 1, soon.kickoffs), at(TUE, "20:10"))  # before it
    assert not season_under_way(soon, at("2027-06-15", "20:10"))  # the first kickoff is far off
    assert not season_under_way(Slate(2027, 5, {}), at(TUE, "20:10"))  # no game ahead


def test_a_league_left_on_in_june_is_not_told_to_open_it(store: PushStore) -> None:
    world = Evening(store, at("2027-06-15", "19:55"), week=1)
    world.want("9", say(), platform="espn")
    world.run_to(at("2027-06-15", "20:40"))
    assert world.sent == []


def test_the_open_your_league_line_alone_lives_until_midnight_eastern(store: PushStore) -> None:
    world = Evening(store, at(TUE, "19:55"))
    world.want("9", say(), platform="espn")
    world.run_to(at(TUE, "20:05"))
    assert world.ttls == [4 * 3600]  # 8:00 PM to midnight


def test_the_message_lives_until_the_earliest_run_of_the_leagues_it_names(
    store: PushStore,
) -> None:
    world = Evening(store, at(TUE, "19:55"))
    world.want("1", EveningLook(WEDNESDAY_RUN + timedelta(hours=3), read=WaiverRead(CLAIM)))
    world.want("2", EveningLook(WEDNESDAY_RUN, read=WaiverRead(CLAIM)))
    # Quiet league with the earliest run of all: it must not shorten the others.
    quiet = EveningLook(WEDNESDAY_RUN - timedelta(hours=1), read=WaiverRead(tab(Add.NOW)))
    world.want("3", quiet)
    world.run_to(at(TUE, "20:05"))
    assert world.ttls == [(WEDNESDAY_RUN - at(TUE, "20:00")).seconds]


def test_lineups_are_not_read_on_an_evening_with_no_kickoff_near(store: PushStore) -> None:
    world = Evening(store, at(TUE, "19:55"))
    world.want("1", claim())
    world.run_to(at(TUE, "20:40"))
    assert world.asked == 0


def test_a_swap_that_must_be_claimed_is_named_only_if_its_game_is_after_the_run() -> None:
    advice = tab(Add.CLAIM).model_copy(update={"streams": [_swap(Add.CLAIM)]})
    run = WEDNESDAY_RUN
    after = Slate(2027, 4, {"BUF": run + timedelta(days=1)})
    before = Slate(2027, 4, {"BUF": run - timedelta(hours=1)})
    assert evening_lines(advice, slate=after, run=run)[-1].startswith("Defense")
    assert not evening_lines(advice, slate=before, run=run)[-1].startswith("Defense")
    assert not evening_lines(advice, slate=Slate(2027, 4, {}), run=run)[-1].startswith("Defense")
    unknown = tab(Add.CLAIM).model_copy(update={"streams": [_swap(Add.UNKNOWN)]})
    assert not evening_lines(unknown, slate=before, run=run)[-1].startswith("Defense")
    free = tab(Add.CLAIM).model_copy(update={"streams": [_swap(Add.NOW)]})
    assert evening_lines(free, slate=before, run=run)[-1].startswith("Defense")


def test_a_swap_alone_does_not_send_when_its_game_is_over_before_the_run() -> None:
    swap = _swap(Add.UNKNOWN)
    advice = tab(Add.NOW).model_copy(update={"streams": [swap]})
    before = Slate(2027, 4, {"BUF": WEDNESDAY_RUN - timedelta(hours=1)})
    assert evening_lines(advice, slate=before, run=WEDNESDAY_RUN) == []


def test_a_wide_account_sends_what_is_due_when_the_reading_time_runs_out(
    store: PushStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("ontheclock.alerts_push.loop.EVENING_READ_SECONDS", 0.05)
    world = Evening(store, at(TUE, "19:55"))
    for n in range(1, 11):
        world.want(str(n), claim())

    inner = world.loop.evening_readers["sleeper"]

    async def slow(account: int, league: League, slate: Slate, now: datetime) -> EveningLook:
        await asyncio.sleep(0.04)
        return await inner(account, league, slate, now)

    world.loop.evening_readers = {"sleeper": slow}
    world.run_to(at(TUE, "20:00"))  # one check
    assert len(world.sent) == 1
    first = len(world.looked)
    assert 1 <= first < 10  # it stopped reading, not before the first league
    world.run_to(at(TUE, "20:05"))  # the rest are still due at the next check
    assert len(world.looked) > first
    assert len(world.sent) == 2


def test_the_first_league_is_read_even_with_no_time_left(
    store: PushStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("ontheclock.alerts_push.loop.EVENING_READ_SECONDS", 0.0)
    world = Evening(store, at(TUE, "19:55"))
    world.want("1", claim())
    world.want("2", claim())
    world.run_to(at(TUE, "20:00"))
    assert len(world.looked) == 1
    assert len(world.sent) == 1


def test_the_two_hour_edge_is_in() -> None:
    edge = datetime.fromisoformat(f"{WED}T22:30").replace(tzinfo=EASTERN)
    assert window_before(edge)[0].date().isoformat() == WED
    assert window_before(edge - timedelta(minutes=1))[0].date().isoformat() == TUE


def test_a_move_to_ir_a_full_roster_and_the_ir_return_are_worded() -> None:
    advice = tab(Add.CLAIM)
    mine = advice.roster[0]
    move = advice.moves[0].model_copy(update={"drop": None, "to_ir": mine})
    ir = [WaiverIrReturn(player=mine, drop=None, to_ir=None)]
    swap = _swap(Add.CLAIM).model_copy(update={"needs_drop": True, "bid": 0})
    lines = evening_lines(
        advice.model_copy(update={"moves": [move], "ir_returns": ir, "streams": [swap]})
    )
    assert lines[0] == f"First move {mine.name} out of IR."
    assert lines[1].startswith(f"Claim Player N, move {mine.name} to IR")
    assert lines[2] == "Defense this week: claim Bears, drop someone to make room, bid $0."


def test_a_decided_guillotine_season_gets_nothing() -> None:
    over = tab(Add.CLAIM).model_copy(update={"guillotine": _guillotine(over=True)})
    assert evening_lines(over) == []


# --- the Sleeper reader's week


class Planned:
    """What the Sleeper waiver service gives the reader."""

    def __init__(self, week: int) -> None:
        self.week = week
        self.client = FakeClient({"settings": settings()})

    def injuries_known(self, season: str, week: int) -> bool:
        return True

    async def advice_and_roster_size(self, *args: Any, **kwargs: Any) -> Any:
        from types import SimpleNamespace

        return SimpleNamespace(guillotine=None), None


def read_week(
    week: int, slate_week: int, previous: bool, monkeypatch: pytest.MonkeyPatch
) -> WaiverRead:
    planned = Planned(week)

    async def streamed(live: Any, lines: Any, guillotine: Any) -> WaiverAdvice:
        return tab().model_copy(update={"week": week, "projections_at": None})

    monkeypatch.setattr("ontheclock.alerts_push.loop.streamed", streamed)
    made = SleeperWaiverReader(planned, None)  # type: ignore[arg-type]
    asked = asyncio.run(
        made._read(1, SLEEPER, Slate(2027, slate_week, {}), frozenset(), previous=previous)
    )
    return asked


def test_a_league_with_pickups_switched_off_is_not_read() -> None:
    off = look({"settings": settings(disable_adds=1)}, at(TUE, "20:10"))
    assert off == EveningLook()
    on = look({"settings": settings(disable_adds=0)}, at(TUE, "20:10"))
    assert on.read == WaiverRead(CLAIM)


def test_last_weeks_answer_counts_on_monday_evening_only_for_the_evening_alert(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    assert read_week(3, 4, True, monkeypatch).advice is not None
    assert read_week(3, 4, False, monkeypatch).failed
    assert read_week(4, 4, False, monkeypatch).advice is not None
    assert read_week(2, 4, True, monkeypatch).failed


def test_a_league_not_in_season_has_nothing_to_alert_about(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from ontheclock.waivers.service import LeagueNotReadyError

    class Draft(Planned):
        async def advice_and_roster_size(self, *args: Any, **kwargs: Any) -> Any:
            raise LeagueNotReadyError("before the draft")

    made = SleeperWaiverReader(Draft(4), None)  # type: ignore[arg-type]
    done = asyncio.run(made._read(1, SLEEPER, Slate(2027, 4, {}), frozenset(), previous=True))
    assert done == WaiverRead()


# --- the ESPN reader on a real league


def _real_snapshot() -> Any:
    import json

    from ontheclock.waivers.espn import EspnWaiverSnapshot

    path = Path(__file__).parents[1] / "fixtures/espn/league/snapshots/waivers.json"
    return EspnWaiverSnapshot.model_validate(json.loads(path.read_text()))


def real_look(now: datetime) -> EveningLook:
    from ontheclock.alerts_push.espn import EspnWaiverReader
    from ontheclock.waivers.espn_store import Kept

    snapshot = _real_snapshot()
    kept = Kept(
        "1",
        snapshot.season,
        None,  # type: ignore[arg-type]
        now - timedelta(minutes=5),
        0.0,
        period=snapshot.period,
        snapshot=snapshot,
    )
    advice = CLAIM.model_copy(update={"injuries_at": now})

    async def tab_of(account: int, league_id: str) -> Any:
        return advice, kept

    espn = EspnWaiverReader(tab_of, clock=lambda: now)
    slate_ = Slate(snapshot.season, snapshot.period, {})
    return asyncio.run(espn.evening(7, League("espn", "1"), slate_, now))


def test_on_a_real_league_the_main_run_is_alerted_and_the_next_evening_is_not() -> None:
    tuesday = datetime.fromisoformat("2026-12-15T20:10").replace(tzinfo=EASTERN)
    wednesday = tuesday + timedelta(days=1)
    main = real_look(tuesday)
    assert main.run is not None
    assert main.run.astimezone(EASTERN).strftime("%a %H:%M") == "Wed 03:00"
    assert main.read is not None
    assert main.read.advice is not None
    # Wednesday evening only the 7 players dropped since share the next day's date.
    after = real_look(wednesday)
    assert after.run is None
    assert after.read is None


def test_a_date_few_free_players_share_is_not_the_main_run() -> None:
    now = at(TUE, "20:00")
    ms = int(WEDNESDAY_RUN.timestamp() * 1000)
    assert espn_run([ms] * 7, now, 100) is None
    assert espn_run([ms] * 25, now, 100) == WEDNESDAY_RUN


def test_espn_ignores_rostered_and_free_agent_dates_and_old_weeks() -> None:
    from ontheclock.alerts_push.espn import EspnWaiverReader
    from ontheclock.waivers.espn import EspnWaiverSnapshot
    from ontheclock.waivers.espn_store import Kept

    now = at(TUE, "20:10")
    main = int(WEDNESDAY_RUN.timestamp() * 1000)
    other = main + 86_400_000

    def player(pid: int, **more: Any) -> dict[str, Any]:
        return {
            "id": pid, "fullName": f"P{pid}", "defaultPositionId": 2, "proTeamId": 2,
            "projected": 5, "seasonProjected": 50, **more,
        }  # fmt: skip

    snapshot = EspnWaiverSnapshot.model_validate(
        {
            "season": 2027,
            "period": 4,
            "teamId": 1,
            "lineupSlotCounts": {"2": 1, "20": 1},
            "teams": [{"id": 1, "players": [1, 2, 3, 4]}],
            "players": [
                # Rostered, all on the later date: they don't count.
                *(player(n, status="WAIVERS", waiverProcessDate=other) for n in (1, 2, 3, 4)),
                # Free agents with the later date: not on waivers, they don't count.
                *(player(n, status="FREEAGENT", waiverProcessDate=other) for n in (5, 6, 7)),
                player(8, status="WAIVERS", waiverProcessDate=main),
                player(9, status="WAIVERS", waiverProcessDate=main),
            ],
        }
    )

    def ask(period: int, injuries_at: datetime | None, slate_week: int = 4) -> EveningLook:
        kept = Kept(
            "11",
            2027,
            None,  # type: ignore[arg-type]
            now - timedelta(minutes=20),
            0.0,
            period=period,
            snapshot=snapshot,
        )
        advice = CLAIM.model_copy(update={"injuries_at": injuries_at})

        async def tab_of(account: int, league_id: str) -> Any:
            return advice, kept

        espn = EspnWaiverReader(tab_of, clock=lambda: now)
        return asyncio.run(espn.evening(7, League("espn", "11"), Slate(2027, slate_week, {}), now))

    found = ask(4, now)
    assert found.run == WEDNESDAY_RUN  # the free players' date, nobody else's
    assert found.read is not None
    assert found.read.advice is not None
    last_week = ask(3, now)  # Monday evening: the slate is on week 4, the read from week 3
    assert last_week.read is not None
    assert last_week.read.advice is not None
    long_ago = ask(2, now)
    assert long_ago.read is not None
    assert long_ago.read.say == OPEN_ESPN  # two weeks old: open it
    old_news = ask(4, now - timedelta(hours=2))  # a read 20 minutes old, news 2 hours old
    assert old_news.read is not None
    assert old_news.read.failed
    assert old_news.read.say == ""


def test_a_failed_espn_read_is_tried_again_not_settled_for_the_night() -> None:
    from ontheclock.alerts_push.espn import EspnWaiverReader

    async def broken(account: int, league_id: str) -> Any:
        raise RuntimeError("league 11 of someone")

    espn = EspnWaiverReader(broken)
    found = asyncio.run(espn.evening(7, League("espn", "11"), Slate(2027, 4, {}), at(TUE, "20:10")))
    assert found.failed
    assert found.read is None


def test_a_league_that_has_ended_has_nothing_to_alert_about() -> None:
    from ontheclock.alerts_push.espn import EspnWaiverReader
    from ontheclock.waivers.espn_store import Kept

    snapshot = _real_snapshot()
    assert snapshot.final_scoring_period is not None
    now = datetime.fromisoformat("2026-12-15T20:10").replace(tzinfo=EASTERN)
    kept = Kept(
        "1",
        snapshot.season,
        None,  # type: ignore[arg-type]
        now - timedelta(minutes=5),
        0.0,
        period=snapshot.period,
        snapshot=snapshot,
    )

    async def tab_of(account: int, league_id: str) -> Any:
        return CLAIM.model_copy(update={"injuries_at": now}), kept

    espn = EspnWaiverReader(tab_of, clock=lambda: now)
    over = Slate(snapshot.season, snapshot.final_scoring_period + 1, {})
    assert asyncio.run(espn.evening(7, League("espn", "1"), over, now)) == EveningLook()
    still = Slate(snapshot.season, snapshot.period, {})
    assert asyncio.run(espn.evening(7, League("espn", "1"), still, now)).run is not None
