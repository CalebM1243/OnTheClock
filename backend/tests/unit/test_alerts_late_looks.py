"""The late waiver looks (issue #747): Sunday 3:45 PM and 7:30 PM and Monday 7 PM Eastern.
Driven by a clock; nothing waits for real."""

from __future__ import annotations

import asyncio
import logging
import time
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from ontheclock.alerts_push import loop as alert_loop
from ontheclock.alerts_push.loop import LEFT_OUT, AlertLoop, Read, SleeperWaiverReader, WaiverRead
from ontheclock.alerts_push.store import League, PushStore
from ontheclock.alerts_push.sunday import LATE_LOOKS, UNCHECKED, late_look
from ontheclock.api.waivers import WaiverAdvice
from ontheclock.domain.enums import Position, RosterSlot
from ontheclock.sealing import DataKey
from ontheclock.waivers.addable import Add, add_now_first
from ontheclock.waivers.live import SMALL_MOVES_HELPER, LiveAdvice, LivePlayer, advise
from ontheclock.waivers.matchup import Game, Slate, WeekLines
from ontheclock.waivers.service import WaiverService
from tests.conftest import FakeSleeperAPI
from tests.unit.test_alerts_loop import at
from tests.unit.test_alerts_sunday import Lines as SundayLines
from tests.unit.test_alerts_sunday import Sunday, _moves, _player, _swap, tab
from tests.unit.test_api_waivers import LEAGUE, ROUTE, _api, league  # noqa: F401

SUN = "2027-10-03"
MON = "2027-10-04"
EARLY = at(SUN, "13:00")
FOUR = at(SUN, "16:25")
NIGHT = at(SUN, "20:20")
MONDAY = at(MON, "20:15")
AFTERNOON = at(SUN, "15:30")
EVENING = at(SUN, "19:15")
MONDAY_LOOK = at(MON, "18:45")


@pytest.fixture
def store(tmp_path: Path) -> Iterator[PushStore]:
    made = PushStore(tmp_path / "a.sqlite3", key=DataKey("d" * 44))
    yield made
    made.close()


def week_with(**kickoffs: datetime) -> Slate:
    return Slate(2027, 4, kickoffs)


def full_week() -> Slate:
    return week_with(BUF=EARLY, MIA=FOUR, KC=NIGHT, DAL=MONDAY)


def small(advice: WaiverAdvice | None = None) -> WaiverRead:
    return WaiverRead((advice or tab()).model_copy(update={"small_moves": True}))


class Late(Sunday):
    """The Sunday world with the reads for the late looks as well."""

    def __init__(self, store: PushStore, kickoffs: Slate, start: datetime) -> None:
        self.late_answers: dict[str, WaiverRead] = {}
        self.late_asked: list[tuple[str, datetime]] = []
        super().__init__(store, kickoffs, start)

    def restart(self) -> AlertLoop:
        loop = super().restart()

        async def read(account: int, asked: League, _: Slate) -> WaiverRead:
            self.late_asked.append((asked.league_id, self.now))
            return self.late_answers[asked.league_id]

        loop.late_readers = {"sleeper": read}
        return loop

    def late(self, league_id: str, read: WaiverRead, account: int = 1) -> None:
        self.want(league_id, WaiverRead(), account)
        self.late_answers[league_id] = read


# --- when a look is due -----------------------------------------------------------------


@pytest.mark.parametrize(
    ("now", "title"),
    [
        (at(SUN, "15:30"), "Waivers before the late games"),
        (at(SUN, "15:45"), "Waivers before the late games"),
        (at(SUN, "19:15"), "Waivers before tonight's game"),
        (at(SUN, "19:30"), "Waivers before tonight's game"),
        (at(MON, "18:45"), "Waivers before Monday's game"),
        (at(MON, "19:00"), "Waivers before Monday's game"),
    ],
)
def test_a_normal_week_has_three_looks_inside_their_windows(now: datetime, title: str) -> None:
    found = late_look(full_week(), now)
    assert found is not None
    assert found.title == title
    assert found.end.astimezone(now.tzinfo) - now <= timedelta(minutes=15)


@pytest.mark.parametrize(
    "now",
    [
        at(SUN, "15:29"),
        at(SUN, "15:46"),
        at(SUN, "12:00"),  # noon is the other alert's
        at(SUN, "19:14"),
        at(SUN, "19:31"),
        at(MON, "18:44"),
        at(MON, "19:01"),
        at("2027-10-02", "15:40"),  # Saturday
        at("2027-10-05", "19:00"),  # Tuesday
    ],
)
def test_outside_the_windows_there_is_no_look(now: datetime) -> None:
    assert late_look(full_week(), now) is None


def test_a_look_needs_a_game_still_to_kick_off_that_day() -> None:
    # No Monday game.
    no_monday = week_with(BUF=EARLY, MIA=FOUR, KC=NIGHT)
    assert late_look(no_monday, MONDAY_LOOK) is None
    assert late_look(no_monday, AFTERNOON) is not None
    # A Sunday with no late game: the afternoon look has nothing to wait for.
    early_only = week_with(BUF=EARLY, DAL=MONDAY)
    assert late_look(early_only, AFTERNOON) is None
    assert late_look(early_only, EVENING) is None
    assert late_look(early_only, MONDAY_LOOK) is not None
    # The night game is on: the 3:45 look has the 4:25 game, the 7:30 look the 8:20.
    assert late_look(week_with(KC=NIGHT), EVENING) is not None
    assert late_look(week_with(MIA=FOUR), EVENING) is None


def test_two_monday_games_one_already_started() -> None:
    first, second = at(MON, "18:00"), at(MON, "20:15")
    both = week_with(BUF=first, MIA=second)
    assert late_look(both, MONDAY_LOOK) is not None  # one has started, one has not
    assert late_look(week_with(BUF=first), MONDAY_LOOK) is None  # all started
    assert late_look(both, at(MON, "20:20")) is None  # past the window


def test_a_saturday_slate_has_no_late_look() -> None:
    slate = Slate(2027, 16, {"A": at("2027-12-18", "16:30"), "B": at("2027-12-18", "20:15")})
    assert late_look(slate, at("2027-12-18", "15:40")) is None
    assert late_look(slate, at("2027-12-18", "19:20")) is None


def test_the_clocks_going_back_keep_the_looks_at_the_same_wall_time() -> None:
    day = "2027-11-07"
    slate = Slate(2027, 9, {"A": at(day, "13:00"), "B": at(day, "16:25"), "C": at(day, "20:20")})
    assert late_look(slate, at(day, "15:40")) is not None
    assert late_look(slate, at(day, "19:20")) is not None
    assert late_look(slate, at(day, "15:20")) is None
    # The same instants, written in UTC, are found too (the server's clock is UTC).
    assert late_look(slate, at(day, "15:40").astimezone(UTC)) is not None


def test_week_eighteen_and_the_spring_change() -> None:
    slate = Slate(2027, 18, {"A": at("2028-01-09", "13:00"), "B": at("2028-01-09", "16:25")})
    assert late_look(slate, at("2028-01-09", "15:35")) is not None
    # (the clocks go forward in March: no football, but the wall time still holds)
    spring = Slate(2028, 1, {"A": at("2028-03-12", "16:25")})
    assert late_look(spring, at("2028-03-12", "15:40")) is not None


def test_the_table_of_looks() -> None:
    assert [(d, t.strftime("%H:%M")) for d, t, _ in LATE_LOOKS] == [
        (6, "15:45"),
        (6, "19:30"),
        (0, "19:00"),
    ]


# --- what is sent -----------------------------------------------------------------------


def test_each_look_is_sent_once_with_its_own_title(store: PushStore) -> None:
    world = Late(store, full_week(), at(SUN, "15:00"))
    world.late("1", small())
    world.run_to(at(MON, "19:30"))
    assert [s["title"] for s in world.sent] == [
        "Waivers before the late games",
        "Waivers before tonight's game",
        "Waivers before Monday's game",
    ]
    assert all(s["body"].startswith("Add Player N, drop Player B (+") for s in world.sent)
    assert all(s["url"] == "/app/league/#waivers/sleeper/1/someone" for s in world.sent)
    # A notification with the tag of one still on the phone replaces it, silently.
    assert len({s["tag"] for s in world.sent}) == 3
    # One read a look, not one a check.
    assert [asked[0] for asked in world.late_asked] == ["1", "1", "1"]


def test_one_look_does_not_silence_another_or_the_noon_alert(store: PushStore) -> None:
    world = Late(store, full_week(), EARLY - timedelta(hours=3))
    world.late("1", small())
    world.waivers["1"] = WaiverRead(tab())
    world.run_to(at(SUN, "19:45"))
    assert [s["title"] for s in world.sent] == [
        "Waivers before kickoff",
        "Waivers before the late games",
        "Waivers before tonight's game",
    ]


def test_a_restart_inside_a_window_sends_nothing_twice(store: PushStore) -> None:
    world = Late(store, full_week(), AFTERNOON)
    world.late("1", small())
    world.run_to(AFTERNOON + timedelta(minutes=5))
    assert len(world.sent) == 1
    world.restart()
    world.run_to(at(SUN, "15:50"))
    assert len(world.sent) == 1
    assert len(world.late_asked) == 1


def test_silence_when_there_is_nothing_to_do_and_one_read(store: PushStore) -> None:
    world = Late(store, full_week(), AFTERNOON)
    world.late("1", small(tab(Add.CLAIM)))
    world.run_to(at(SUN, "15:50"))
    assert world.sent == []
    assert len(world.late_asked) == 1  # looked once, found nothing, not again


def test_a_league_that_cant_be_read_is_silent_and_tried_again(store: PushStore) -> None:
    world = Late(store, full_week(), AFTERNOON)
    world.late("1", WaiverRead(failed=True))
    world.run_to(at(SUN, "15:45"))
    assert world.sent == []  # never "Couldn't check": the looks are a bonus
    assert UNCHECKED not in world.bodies
    world.late_answers["1"] = small()
    world.run_to(at(SUN, "15:45"))
    assert world.sent == []  # the window is over by now
    world2 = Late(store, full_week(), at(SUN, "19:15"))
    world2.late("2", WaiverRead(failed=True))
    world2.run_to(at(SUN, "19:20"))
    world2.late_answers["2"] = small()
    world2.run_to(at(SUN, "19:30"))
    assert len(world2.sent) == 1


def test_a_league_that_raises_stops_no_other(store: PushStore) -> None:
    world = Late(store, full_week(), AFTERNOON)
    world.late("1", small())
    world.late("2", small())
    del world.late_answers["1"]
    world.run_to(at(SUN, "15:45"))
    assert len(world.sent) == 1


def test_two_leagues_share_one_notification(store: PushStore, caplog: Any) -> None:
    world = Late(store, full_week(), AFTERNOON)
    world.late("1", small())
    world.late("2", small())
    with caplog.at_level(logging.DEBUG):
        world.run_to(at(SUN, "15:45"))
    assert len(world.sent) == 1
    assert world.bodies[0].count("Player N") == 2  # one per league, under its own name
    assert world.bodies[0].startswith("Sleeper league 1:\n")
    assert "\nSleeper league 2:\n" in world.bodies[0]
    assert "Player" not in caplog.text
    assert "someone" not in caplog.text


def test_a_send_that_fails_is_tried_again(store: PushStore) -> None:
    from ontheclock.alerts_push.webpush import Delivery

    world = Late(store, full_week(), AFTERNOON)
    world.late("1", small())
    world.outcome = Delivery.FAILED
    world.run_to(AFTERNOON)
    world.outcome = Delivery.SENT
    world.run_to(at(SUN, "15:45"))
    assert len(world.sent) == 1


def test_off_unless_asked_and_sleeper_only(store: PushStore) -> None:
    world = Late(store, full_week(), AFTERNOON)
    world.watch("1", Read())  # waiver box not ticked
    world.late_answers["1"] = small()
    world.store.watch(1, League("espn", "9", "someone", waivers=True))
    world.late_answers["9"] = small()
    world.reads["9"] = Read()
    world.run_to(at(SUN, "15:45"))
    assert world.late_asked == []
    assert world.sent == []


def test_a_look_with_no_game_later_reads_nothing(store: PushStore) -> None:
    world = Late(store, week_with(BUF=EARLY, DAL=MONDAY), AFTERNOON)
    world.late("1", small())
    world.run_to(at(SUN, "19:30"))
    assert world.late_asked == []
    assert world.sent == []


def test_a_monday_look_for_a_week_with_no_monday_game(store: PushStore) -> None:
    world = Late(store, week_with(BUF=EARLY, KC=NIGHT), MONDAY_LOOK)
    world.late("1", small())
    world.run_to(at(MON, "19:00"))
    assert world.late_asked == []


def test_ten_leagues_in_one_check_stay_inside_the_interval(store: PushStore) -> None:
    from ontheclock.alerts_push.loop import INTERVAL_SECONDS, RUN_SECONDS

    world = Late(store, full_week(), AFTERNOON)
    for n in range(10):
        world.late(str(n), small())
    started = time.monotonic()
    world.run_to(AFTERNOON)
    assert time.monotonic() - started < 10
    assert RUN_SECONDS < INTERVAL_SECONDS
    assert len(world.late_asked) == 10
    assert len(world.sent) == 1


# --- the reader: floor, kickers and defenses, swaps -------------------------------------


class _Service:
    def __init__(self, live: Any) -> None:
        self.live = live
        self.asked: list[dict[str, Any]] = []

    def injuries_known(self, season: str, week: int) -> bool:
        return True

    async def advice_and_roster_size(self, league_id: str, username: str, **asked: Any) -> Any:
        self.asked.append(asked)
        return self.live, None


def _live(**more: Any) -> Any:
    players = {p.player_id: p for p in (_player("A", 12), _player("B", 3), _player("N", 25))}
    return advise(
        week=4,
        roster_positions=[RosterSlot.RB.value, "BN"],
        roster=["A", "B"],
        rostered=frozenset({"A", "B"}),
        players=players,
        budget_left=100,
        projections_at=None,
        addable={"N": Add.NOW},
        add_now_first=True,
        **more,
    )


class _Lines:
    def __init__(self, now: datetime) -> None:
        self.at = now

    def now(self) -> datetime:
        return self.at

    async def week(self, season: int, week: int) -> WeekLines:
        return WeekLines({"BUF": Game(None, None, True, FOUR)}, self.at)

    async def byes(self, season: int) -> None:
        return None


def streamed_of(module: Any) -> Any:
    return module.streamed


def _reader(service: _Service) -> SleeperWaiverReader:
    return SleeperWaiverReader(service, _Lines(AFTERNOON), lambda account: True)  # type: ignore[arg-type]


def test_the_late_read_leaves_out_kickers_and_defenses_and_swaps() -> None:
    live = _live()
    service = _Service(live)
    reader = _reader(service)
    slate = Slate(2027, 4, {"BUF": FOUR})
    mine = League("sleeper", "1", "someone")
    late = asyncio.run(reader.late(1, mine, slate))
    # A league the tab doesn't give the lower floor has nothing to say.
    assert late == WaiverRead()
    assert service.asked[-1]["leave_out"] == LEFT_OUT == {Position.K, Position.DEF}
    # The noon read asks for nobody to be left out.
    asyncio.run(reader(1, mine, slate))
    assert service.asked[-1]["leave_out"] == frozenset()


def test_the_late_read_keeps_the_moves_and_clears_the_swaps(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    reader = _reader(_Service(_live()))
    original = streamed_of(alert_loop)

    async def streamed(live: Any, lines: Any, view: Any = None) -> WaiverAdvice:
        out: WaiverAdvice = await original(live, lines, view)
        return out.model_copy(update={"small_moves": True, "streams": [_swap(Add.NOW)]})

    monkeypatch.setattr(alert_loop, "streamed", streamed)
    slate = Slate(2027, 4, {"BUF": FOUR})
    found = asyncio.run(reader.late(1, League("sleeper", "1", "someone"), slate))
    assert found.advice is not None
    assert found.advice.streams == []
    assert [m.add.player_id for m in found.advice.moves] == ["N"]
    # The noon read, from the same answer, keeps the swap.
    noon = asyncio.run(reader(1, League("sleeper", "1", "someone"), slate))
    assert noon.advice is not None
    assert len(noon.advice.streams) == 1


def _kd(pid: str, position: str, points: float) -> LivePlayer:
    return LivePlayer(pid, f"Player {pid}", Position(position), "BUF", None, points, points)


def test_a_kicker_or_defense_is_never_added_and_cannot_block_the_next_move() -> None:
    mine = [_kd("rb", "RB", 2), _kd("wr", "WR", 3), _kd("k0", "K", 4)]
    free = [_kd("k1", "K", 40), _kd("d1", "DEF", 40), _kd("rb1", "RB", 14), _kd("wr1", "WR", 15)]
    players = {p.player_id: p for p in (*mine, *free)}

    def run(leave_out: frozenset[Position]) -> list[str]:
        advice = advise(
            week=4,
            roster_positions=["RB", "WR", "K", "BN"],
            roster=[p.player_id for p in mine],
            rostered=frozenset(p.player_id for p in mine),
            players=players,
            budget_left=100,
            projections_at=None,
            helper=SMALL_MOVES_HELPER,
            leave_out=leave_out,
        )
        return [m.add.player_id for m in advice.moves]

    assert {"k1", "d1"} & set(run(frozenset()))  # the noon answer may name them
    left_out = run(LEFT_OUT)
    assert not {"k1", "d1"} & set(left_out)
    assert {"rb1", "wr1"} <= set(left_out)  # not blocked by a dropped kicker move
    # What the team already holds is not touched by leaving them out.
    assert run(frozenset({Position.QB})) == run(frozenset())


# --- who can be named -------------------------------------------------------------------


def _roster_advice(
    *, started: frozenset[str], locked: dict[str, RosterSlot], now: dict[str, Add]
) -> LiveAdvice:
    mine = [_player("starter", 12), _player("benched", 2), _player("other", 6)]
    free = [_player("fresh", 20), _player("played", 22), _player("wire", 30)]
    players = {p.player_id: p for p in (*mine, *free)}
    return advise(
        week=4,
        roster_positions=["RB", "RB", "BN"],
        roster=[p.player_id for p in mine],
        rostered=frozenset(p.player_id for p in mine),
        players=players,
        budget_left=100,
        projections_at=None,
        helper=SMALL_MOVES_HELPER,
        addable=now,
        add_now_first=True,
        started=started,
        locked=locked,
    )


def test_a_benched_player_whose_game_is_over_can_be_the_drop() -> None:
    advice = _roster_advice(
        started=frozenset({"benched"}),
        locked={},
        now={"wire": Add.CLAIM, "played": Add.CLAIM},
    )
    assert advice.moves[0].add.player_id == "fresh"
    assert advice.moves[0].drop is not None
    assert advice.moves[0].drop.player_id == "benched"


def test_a_starter_whose_game_has_started_is_never_the_drop() -> None:
    advice = _roster_advice(
        started=frozenset({"starter"}),
        locked={"starter": RosterSlot.RB},
        now={"wire": Add.CLAIM, "played": Add.CLAIM},
    )
    drops = {m.drop.player_id for m in advice.moves if m.drop is not None}
    assert "starter" not in drops
    assert drops  # others are still dropped


def test_a_free_agent_whose_game_has_started_or_on_waivers_is_never_named() -> None:
    advice = _roster_advice(
        started=frozenset({"played"}),
        locked={},
        now={"wire": Add.CLAIM, "played": Add.CLAIM, "fresh": Add.NOW},
    )
    from ontheclock.alerts_push.sunday import waiver_lines

    named = " ".join(waiver_lines(WaiverAdvice.of(advice)))
    assert "Player played" not in named
    assert "Player wire" not in named
    assert "Player fresh" in named


def test_a_made_up_monday_the_best_claim_is_behind_a_move_that_can_be_made_now() -> None:
    from ontheclock.alerts_push.sunday import waiver_lines

    advice = _roster_advice(
        started=frozenset(),
        locked={},
        now={"wire": Add.CLAIM, "played": Add.CLAIM, "fresh": Add.NOW},
    )
    tab_answer = WaiverAdvice.of(advice)
    assert tab_answer.moves[0].addable == "now"  # the tab lists what can be made now first
    lines = waiver_lines(tab_answer)
    assert lines
    assert lines[0].startswith("Add Player fresh")


def test_add_now_first_is_true_on_monday_with_a_game_to_come() -> None:
    games = WeekLines(
        {
            "BUF": Game(None, None, True, at(MON, "19:15")),
            "MIA": Game(None, None, True, at(MON, "20:15")),
        },
        at(MON, "12:00"),
    )
    assert add_now_first(at(MON, "18:45"), games)
    assert add_now_first(at(MON, "19:30"), games)  # one started, one to come
    assert not add_now_first(at(MON, "20:30"), games)  # all started
    assert not add_now_first(at("2027-10-05", "12:00"), games)  # Tuesday
    assert add_now_first(
        at(MON, "23:30").astimezone(UTC),
        WeekLines({"A": Game(None, None, True, at(MON, "23:45"))}, at(MON, "12:00")),
    )
    # An ESPN league's tab agrees: same rule.
    assert not add_now_first(at(MON, "18:45"), None)


def test_the_noon_alert_words_are_unchanged() -> None:
    from ontheclock.alerts_push.sunday import waiver_lines

    assert waiver_lines(_moves(Add.NOW))[0].startswith("Add Add0, drop Player B (+")


def test_a_look_runs_when_no_lineup_kickoff_is_due(store: PushStore) -> None:
    """Monday 7 PM: the game is 75 minutes away, so no lineup check is due then."""
    from ontheclock.alerts_push.loop import due_kickoffs

    only_monday = week_with(DAL=MONDAY)
    assert due_kickoffs(only_monday, at(MON, "18:50")) == []
    world = Late(store, only_monday, MONDAY_LOOK)
    world.late("1", small())
    world.run_to(at(MON, "19:00"))
    assert [s["title"] for s in world.sent] == ["Waivers before Monday's game"]
    # Sunday 3:45 PM with the late game 85 minutes away.
    far = week_with(BUF=EARLY, MIA=at(SUN, "17:10"))
    assert due_kickoffs(far, at(SUN, "15:40")) == []
    other = Late(store, far, AFTERNOON)
    other.late("2", small())
    other.run_to(at(SUN, "15:45"))
    assert [s["title"] for s in other.sent] == ["Waivers before the late games"]


def test_a_league_told_at_noon_is_still_told_by_the_late_look(store: PushStore) -> None:
    """The noon alert's record (kickoff + 0.5) can't be the late look's: here a game
    kicks off at 3:45 PM sharp, so the noon alert's kickoff is the late look's end."""
    world = Late(store, week_with(A=at(SUN, "15:45"), B=FOUR), at(SUN, "14:30"))
    world.late("1", small())
    world.waivers["1"] = small()
    world.run_to(at(SUN, "15:45"))
    assert [s["title"] for s in world.sent] == [
        "Waivers before kickoff",
        "Waivers before the late games",
    ]


def test_the_service_passes_the_left_out_positions_to_the_helper(
    league: FakeSleeperAPI,  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    live_advise = advise
    seen: list[frozenset[Position]] = []

    def spy(**kwargs: Any) -> LiveAdvice:
        seen.append(kwargs["leave_out"])
        return live_advise(**kwargs)

    monkeypatch.setattr("ontheclock.waivers.service.advise", spy)
    sunday = at("2026-12-20", "15:40")
    info = league.responses[f"/league/{LEAGUE}"]
    info["settings"] |= {"waiver_day_of_week": 2, "waiver_clear_days": 2}
    for number in (14, 15):
        league.responses[f"/league/{LEAGUE}/transactions/{number}"] = []
    with _api() as api:
        api.app.state.game_lines = SundayLines(sunday)  # type: ignore[attr-defined]
        api.get(ROUTE, params={"user": "me_user"})
        seen.clear()
        service: WaiverService = api.app.state.waivers  # type: ignore[attr-defined]
        service._clock = lambda: sunday
        service.client._limiter = None
        assert api.portal is not None
        mine = League("sleeper", LEAGUE, "me_user")
        slate = Slate(2026, 15, {"KC": at("2026-12-20", "16:25")})
        reader = SleeperWaiverReader(service, SundayLines(sunday), lambda _: True)  # type: ignore[arg-type]
        api.portal.call(reader.late, 1, mine, slate)
        api.portal.call(reader, 1, mine, slate)
    assert seen == [LEFT_OUT, frozenset()]
