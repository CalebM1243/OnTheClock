"""The kickoff alerts, driven by a clock: what is sent, when, and never twice. The
lineup answer is the Lineup tab's own; the schedule and the reads are stood in for."""

from __future__ import annotations

import asyncio
import json
import logging
import time
from collections.abc import Iterator
from dataclasses import replace
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import pytest

from ontheclock.alerts_push import loop as alert_loop
from ontheclock.alerts_push.loop import AlertLoop, Read, due_kickoffs
from ontheclock.alerts_push.store import League, PushStore
from ontheclock.alerts_push.webpush import Delivery, Subscription
from ontheclock.domain.enums import Position, RosterSlot
from ontheclock.lineups.league import EMPTY, LineupTeam, LineupWeek, Playoffs
from ontheclock.sealing import DataKey
from ontheclock.waivers.live import LivePlayer
from ontheclock.waivers.matchup import Slate, ended_slate, next_slate
from ontheclock.waivers.replay import lineup_seats
from tests.unit.push_forms import both_forms
from tests.unit.test_alerts_webpush import AUTH, UA_PUBLIC

EASTERN = ZoneInfo("America/New_York")


def at(day: str, clock: str) -> datetime:
    return datetime.fromisoformat(f"{day}T{clock}").replace(tzinfo=EASTERN)


def eastern_clock(when: datetime) -> str:
    """The title's time as a person reads it: "8:15 PM ET"."""
    local = when.astimezone(EASTERN)
    return f"{local.hour % 12 or 12}:{local:%M %p} ET"


SUNDAY = at("2027-10-03", "13:00")
LATE = at("2027-10-03", "16:25")
THURSDAY = at("2027-09-30", "20:15")
SATURDAY = at("2027-12-18", "13:00")
LONDON = at("2027-10-10", "09:30")
MONDAY = at("2027-10-04", "20:15")
FALL_BACK = at("2027-11-07", "13:00")
"""The Sunday the clocks go back."""


def slate(**kickoffs: datetime) -> Slate:
    return Slate(2027, 4, kickoffs)


def player(
    pid: str, team: str | None, points: float, injury: str | None = None, position: str = "RB"
) -> LivePlayer:
    return LivePlayer(pid, f"Player {pid}", Position(position), team, injury, points, points)


def week(
    players: list[LivePlayer], starters: list[str], *, out: bool = False, number: int = 4
) -> LineupWeek:
    seats = lineup_seats([RosterSlot.RB] * len(starters))
    return LineupWeek(
        week=number,
        seats=seats,
        players={p.player_id: p for p in players},
        mine=LineupTeam(
            "1", "mine", tuple(p.player_id for p in players), tuple(starters), in_slot_order=True
        ),
        opponent=None,
        no_odds="none",
        season=2027,
        out=out,
    )


class World:
    """A clock, the schedule, what each league reads and what the phone gets."""

    def __init__(self, store: PushStore, kickoffs: Slate, start: datetime) -> None:
        self.now = start
        self.schedule: Slate | None = kickoffs
        self.done: Slate | None = None
        """The empty week after the season's last, once ``schedule`` is ``None``."""
        self.reads: dict[str, Read] = {}
        self.sent: list[dict[str, Any]] = []
        self.raw: list[bytes] = []
        """What went to the push service, as bytes."""
        self.ttls: list[int] = []
        self.outcome = Delivery.SENT
        self.outcomes: dict[str, Delivery] = {}
        """Per push address, where it differs from ``outcome``."""
        self.asked = 0
        self.store = store
        self.disabled: set[int] = set()
        self.reminders: bool | None = False
        """Off here so each test sees one rule; test_alerts_reminder.py uses ``None``: the
        loop as the server builds it."""
        self.rain: Any = None
        """The forecast read for the rain rule (``None``: off), see test_rain_alerts.py."""
        self.loop = self.restart()

    def recorded(self, message: dict[str, Any]) -> dict[str, Any]:
        """A kickoff message as the tests read it: the real title is a time, so the minutes
        left to the next kickoff when it went out are kept after it, "Fix your lineup by
        1:00 PM ET @80". The real title says no minutes (a message held for a phone with no signal
        arrives late), but when the loop sends is part of what these tests pin."""
        title = message.get("title", "")
        if title.startswith(("Fix your lineup by", "Check your lineup by", "Reminder: lineup by")):
            clock = title.split(" by ", 1)[1]
            named = [
                k
                for k in (self.schedule.kickoffs.values() if self.schedule else [])
                if eastern_clock(k) == clock
            ]
            left = max(1, round((min(named) - self.now).total_seconds() / 60.0)) if named else 1
            message = {**message, "title": f"{title} @{left}"}
        return message

    def restart(self) -> AlertLoop:
        world = self

        class Lines:
            async def upcoming(self) -> Slate | None:
                return world.schedule

            async def ended(self) -> Slate | None:
                return world.done

        class Sender:
            async def send(self, device: Subscription, payload: bytes, *, ttl: int) -> Delivery:
                outcome = world.outcomes.get(device.endpoint, world.outcome)
                if outcome is Delivery.SENT:
                    both_forms(payload)
                    world.raw.append(payload)
                    world.sent.append(world.recorded(json.loads(payload)))
                    world.ttls.append(ttl)
                return outcome

        async def read(account: int, league: League, _: Slate) -> Read:
            world.asked += 1
            return world.reads[league.league_id]

        extra: dict[str, Any] = {} if self.reminders is None else {"reminders": self.reminders}
        extra["rain"] = self.rain
        self.loop = AlertLoop(
            self.store,
            Sender(),  # type: ignore[arg-type]
            Lines(),  # type: ignore[arg-type]
            {"sleeper": read, "espn": read},
            active=lambda account: account not in self.disabled,
            clock=lambda: world.now,
            **extra,
        )
        return self.loop

    def watch(self, league_id: str, read: Read, account: int = 1) -> None:
        self.reads[league_id] = read
        self.store.add(account, device(f"phone{account}"))
        self.store.watch(account, League("sleeper", league_id, "someone"))

    def run_to(self, end: datetime) -> None:
        """A check every five minutes, as the server makes them."""

        async def go() -> None:
            while self.now <= end:
                await self.loop.tick()
                self.now += timedelta(minutes=5)

        asyncio.run(go())

    @property
    def bodies(self) -> list[str]:
        return [s["body"] for s in self.sent]


def device(name: str) -> Subscription:
    return Subscription.checked(f"https://web.push.apple.com/{name}", UA_PUBLIC, AUTH)


@pytest.fixture
def store(tmp_path: Path) -> Iterator[PushStore]:
    made = PushStore(tmp_path / "a.sqlite3", key=DataKey("d" * 44))
    yield made
    made.close()


def fine() -> list[LivePlayer]:
    return [player("A", "BUF", 12.0), player("B", "MIA", 5.0)]


def a_out() -> list[LivePlayer]:
    return [player("A", "BUF", 12.0, "Out"), player("B", "MIA", 8.4)]


def both_sunday() -> Slate:
    return slate(BUF=SUNDAY, MIA=SUNDAY)


def test_a_full_game_day_sends_exactly_these_messages(store: PushStore) -> None:
    """One Sunday, London to the night game, with the news changing through the day."""
    day = slate(
        JAX=at("2027-10-03", "09:30"),
        BUF=SUNDAY,
        MIA=SUNDAY,
        SF=LATE,
        DAL=LATE,
        KC=at("2027-10-03", "20:20"),
    )
    hurt: dict[str, str] = {}
    squad = {"L": ("JAX", 9.0), "A": ("BUF", 12.0), "C": ("SF", 11.0), "K": ("KC", 10.0)}
    bench = {"B": ("MIA", 8.0), "D": ("DAL", 7.0)}

    def news(at_time: str, **now: str) -> None:
        world.run_to(at("2027-10-03", at_time))
        hurt.update(now)
        players = [
            player(pid, team, points, hurt.get(pid))
            for pid, (team, points) in (squad | bench).items()
        ]
        world.reads["1"] = Read(week(players, list(squad)))

    world = World(store, day, at("2027-10-03", "06:00"))
    world.watch("1", Read(week(fine(), ["A"])))
    news("06:00")
    news("08:00")  # London inactives: nobody of mine
    news("11:35", A="Out")
    news("14:00", L="Out")  # already played: nothing to do about it
    news("15:00", C="Out")
    news("19:00", K="Questionable")  # not out: no alert
    world.run_to(at("2027-10-03", "23:00"))
    assert [(s["title"], s["body"]) for s in world.sent] == [
        ("Fix your lineup by 1:00 PM ET @80", "Player A is out. Start Player B (+8.0)."),
        ("Fix your lineup by 4:25 PM ET @80", "Player C is out. Start Player D (+7.0)."),
    ]


def test_nothing_to_do_sends_nothing(store: PushStore) -> None:
    world = World(store, both_sunday(), SUNDAY - timedelta(hours=3))
    world.watch("1", Read(week(fine(), ["A"])))
    world.run_to(SUNDAY)
    assert world.sent == []
    # Read only inside the window: 80 to 10 minutes before.
    assert world.asked == 15


@pytest.mark.parametrize(
    ("ruled_out", "title"),
    [(85, "Fix your lineup by 1:00 PM ET @80"), (20, "Fix your lineup by 1:00 PM ET @20")],
)
def test_a_starter_ruled_out_is_alerted_once(store: PushStore, ruled_out: int, title: str) -> None:
    world = World(store, both_sunday(), SUNDAY - timedelta(minutes=90))
    world.watch("1", Read(week(fine(), ["A"])))
    world.run_to(SUNDAY - timedelta(minutes=ruled_out + 5))
    world.reads["1"] = Read(week(a_out(), ["A"]))
    world.run_to(SUNDAY)
    assert world.bodies == ["Player A is out. Start Player B (+8.4)."]
    assert world.sent[0]["title"] == title
    assert world.sent[0]["url"] == "/app/league/#lineup/sleeper/1/someone"


def test_the_message_lives_only_until_kickoff(store: PushStore) -> None:
    world = World(store, both_sunday(), SUNDAY - timedelta(minutes=30))
    world.watch("1", Read(week(a_out(), ["A"])))
    world.run_to(SUNDAY)
    assert world.ttls == [30 * 60]


@pytest.mark.parametrize(("gain", "sent"), [(0.99, 0), (1.0, 1)])
def test_a_swap_needs_a_point_and_waits_for_the_inactives(
    store: PushStore, gain: float, sent: int
) -> None:
    world = World(store, both_sunday(), SUNDAY - timedelta(minutes=80))
    squad = [player("A", "BUF", 10.0), player("B", "MIA", 10.0 + gain)]
    world.watch("1", Read(week(squad, ["A"])))
    world.run_to(SUNDAY - timedelta(minutes=50))
    assert world.sent == []
    world.run_to(SUNDAY)
    assert len(world.sent) == sent
    if sent:
        assert world.bodies == ["Start Player B over Player A (+1.0)."]
        assert world.sent[0]["title"] == "Fix your lineup by 1:00 PM ET @45"


def test_a_swap_for_a_later_kickoff_waits_for_it(store: PushStore) -> None:
    world = World(store, slate(BUF=LATE, MIA=LATE, NYJ=SUNDAY), SUNDAY - timedelta(minutes=80))
    squad = [player("A", "BUF", 4.0), player("B", "MIA", 9.0), player("C", "NYJ", 1.0)]
    world.watch("1", Read(week(squad, ["A"])))
    world.run_to(SUNDAY)
    assert world.sent == []
    world.now = LATE - timedelta(minutes=80)
    world.run_to(LATE)
    assert world.bodies == ["Start Player B over Player A (+5.0)."]


def test_a_backup_who_locks_first_is_alerted_then(store: PushStore) -> None:
    """The starter is out but plays at night; his only cover plays at one."""
    world = World(store, slate(BUF=LATE, MIA=SUNDAY), SUNDAY - timedelta(minutes=45))
    world.watch("1", Read(week(a_out(), ["A"])))
    world.run_to(SUNDAY)
    assert world.bodies == ["Start Player B over Player A (+8.4)."]


@pytest.mark.parametrize(
    ("squad", "starters", "line"),
    [
        (
            [player("A", None, 0.0), player("B", "MIA", 8.4)],
            ["A"],
            "Player A has no game this week. Start Player B (+8.4).",
        ),
        ([player("B", "MIA", 8.4)], [EMPTY], "Your RB spot is empty. Start Player B (+8.4)."),
        (
            [player("A", "BUF", 0.0), player("B", "MIA", 8.4)],
            ["A"],
            "Player A isn't projected to score. Start Player B (+8.4).",
        ),
        (
            [player("A", "BUF", 12.0, "IR")],
            ["A"],
            "Player A is on IR. No one on your bench can fill in.",
        ),
        (
            [player("A", "BUF", 12.0, "Sus"), player("B", "MIA", 8.4)],
            ["A"],
            "Player A can't play (Sus). Start Player B (+8.4).",
        ),
    ],
)
def test_the_words_for_each_kind_of_hole(
    store: PushStore, squad: list[LivePlayer], starters: list[str], line: str
) -> None:
    world = World(store, both_sunday(), SUNDAY - timedelta(minutes=60))
    world.watch("1", Read(week(squad, starters)))
    world.run_to(SUNDAY)
    assert world.bodies == [line]


def test_an_empty_seat_nobody_can_fill_now_is_not_an_alert(store: PushStore) -> None:
    world = World(store, slate(BUF=SUNDAY), SUNDAY - timedelta(minutes=60))
    world.watch("1", Read(week([player("A", "BUF", 3.0)], ["A", EMPTY])))
    world.run_to(SUNDAY)
    assert world.sent == []


def test_a_new_starter_ruled_out_gets_a_second_alert_and_a_late_one_a_third(
    store: PushStore,
) -> None:
    world = World(store, both_sunday(), SUNDAY - timedelta(minutes=80))
    squad = [
        player("A", "BUF", 12.0, "Out"),
        player("B", "MIA", 8.0),
        player("C", "BUF", 11.0),
        player("D", "MIA", 6.0),
        player("E", "BUF", 10.0),
        player("F", "MIA", 5.0),
    ]
    world.watch("1", Read(week(squad, ["A", "C", "E"])))
    world.run_to(SUNDAY - timedelta(minutes=70))
    assert len(world.sent) == 1
    for i in (2, 4):  # C, then E
        squad[i] = replace(squad[i], injury="Out")
        world.reads["1"] = Read(week(list(squad), ["A", "C", "E"]))
        world.run_to(world.now)
    assert len(world.sent) == 3
    assert "Player C is out" in world.bodies[1]
    assert "Player A" not in world.bodies[1]
    assert "Player E is out" in world.bodies[2]
    assert "Player C" not in world.bodies[2]
    squad[0] = replace(squad[0], injury=None)
    squad.append(player("G", "BUF", 9.0, "Out"))
    squad.append(player("H", "MIA", 4.0))
    world.reads["1"] = Read(week(list(squad), ["A", "C", "E", "G"]))
    world.run_to(world.now + timedelta(minutes=10))
    assert len(world.sent) == 3  # never a fourth


def test_a_restart_in_the_window_sends_nothing_again(store: PushStore) -> None:
    world = World(store, both_sunday(), SUNDAY - timedelta(minutes=80))
    world.watch("1", Read(week(a_out(), ["A"])))
    world.run_to(SUNDAY - timedelta(minutes=60))
    world.restart()
    world.run_to(SUNDAY)
    assert len(world.sent) == 1


def test_an_alert_that_got_nowhere_is_tried_again(store: PushStore) -> None:
    world = World(store, both_sunday(), SUNDAY - timedelta(minutes=40))
    world.watch("1", Read(week(a_out(), ["A"])))
    world.outcome = Delivery.FAILED
    world.run_to(SUNDAY - timedelta(minutes=35))
    world.outcome = Delivery.SENT
    world.run_to(SUNDAY)
    assert len(world.sent) == 1


def test_a_phone_that_is_gone_is_forgotten(store: PushStore) -> None:
    world = World(store, both_sunday(), SUNDAY - timedelta(minutes=40))
    world.watch("1", Read(week(a_out(), ["A"])))
    world.outcome = Delivery.GONE
    world.run_to(SUNDAY)
    assert store.devices(1) == []
    assert world.asked == 1  # nobody left to tell
    assert store.dropped_at(1) is not None  # so the person can be told


def test_two_leagues_share_one_notification(store: PushStore) -> None:
    world = World(store, both_sunday(), SUNDAY - timedelta(minutes=40))
    world.watch("1", Read(week(a_out(), ["A"])))
    world.watch("2", Read(week([player("C", "BUF", 9.0, "Out"), *fine()[1:]], ["C"])))
    world.run_to(SUNDAY)
    assert world.bodies == [
        "Sleeper league 1:\nPlayer A is out. Start Player B (+8.4).\n"
        "Sleeper league 2:\nPlayer C is out. Start Player B (+5.0)."
    ]


def test_a_long_list_is_cut(store: PushStore) -> None:
    world = World(store, both_sunday(), SUNDAY - timedelta(minutes=40))
    squad = [player(f"H{i}", "BUF", 1.0, "Out") for i in range(14)]
    world.watch("1", Read(week(squad, [p.player_id for p in squad])))
    world.run_to(SUNDAY)
    lines = world.bodies[0].split("\n")
    assert len(lines) == 12
    assert lines[-1] == "More in your lineup."


@pytest.mark.parametrize("kickoff", [THURSDAY, SATURDAY, LONDON, MONDAY, FALL_BACK])
def test_every_day_and_time_of_a_week(store: PushStore, kickoff: datetime) -> None:
    world = World(store, slate(BUF=kickoff, MIA=kickoff), kickoff - timedelta(minutes=120))
    world.watch("1", Read(week(a_out(), ["A"])))
    world.run_to(kickoff)
    assert [s["title"] for s in world.sent] == [f"Fix your lineup by {eastern_clock(kickoff)} @80"]


def test_a_player_already_playing_is_left_alone(store: PushStore) -> None:
    """Thursday's starter is locked; Sunday's window says nothing about him."""
    world = World(store, slate(BUF=THURSDAY, MIA=SUNDAY), SUNDAY - timedelta(minutes=60))
    world.watch("1", Read(week(a_out(), ["A"])))
    world.run_to(SUNDAY)
    assert world.sent == []


def test_a_team_knocked_out_gets_nothing(store: PushStore) -> None:
    world = World(store, both_sunday(), SUNDAY - timedelta(minutes=40))
    world.watch("1", Read(week(a_out(), ["A"], out=True)))
    world.watch("2", Read())  # season over, or the team is gone
    world.run_to(SUNDAY)
    assert world.sent == []


@pytest.mark.parametrize("restarted", [False, True])
def test_a_knocked_out_team_isnt_sent_to_look_at_a_lineup_when_sleeper_fails(
    store: PushStore, restarted: bool
) -> None:
    day = slate(BUF=SUNDAY, SF=LATE)
    world = World(store, day, SUNDAY - timedelta(minutes=80))
    # A guillotine league takes the knocked-out team's players away.
    world.watch("1", Read(week([], ["A"], out=True)))
    world.run_to(SUNDAY)
    if restarted:
        world = World(store, day, SUNDAY + timedelta(minutes=5))
    world.reads["1"] = Read(failed=True)
    world.run_to(LATE)
    assert world.sent == []


def test_a_bye_week_isnt_worth_a_look_when_sleeper_fails(store: PushStore) -> None:
    world = World(store, slate(BUF=SUNDAY, SF=LATE), SUNDAY - timedelta(minutes=80))
    team = week([player("A", "SF", 12.0, "Out")], ["A"])
    world.watch("1", Read(replace(team, playoffs=Playoffs("quarterfinals", "bye", False))))
    world.run_to(SUNDAY)
    world.reads["1"] = Read(failed=True)
    world.run_to(LATE)
    assert world.sent == []


def test_sleeper_down_for_the_whole_window_says_so_once(store: PushStore) -> None:
    world = World(store, both_sunday(), SUNDAY - timedelta(minutes=80))
    world.watch("1", Read(failed=True))
    world.run_to(SUNDAY - timedelta(minutes=25))
    assert world.sent == []
    world.run_to(SUNDAY)
    assert world.bodies == ["Couldn't check your Sleeper lineup. Look before kickoff."]
    assert world.sent[0]["title"] == "Check your lineup by 1:00 PM ET @20"


def test_sleeper_down_for_one_check_says_nothing(store: PushStore) -> None:
    world = World(store, both_sunday(), SUNDAY - timedelta(minutes=80))
    world.watch("1", Read(week(fine(), ["A"])))
    world.run_to(SUNDAY - timedelta(minutes=25))
    world.reads["1"] = Read(failed=True)
    world.run_to(SUNDAY)
    assert world.sent == []


def test_no_couldnt_check_for_a_kickoff_without_my_players(store: PushStore) -> None:
    world = World(store, slate(BUF=SUNDAY, MIA=SUNDAY, NYJ=LATE), SUNDAY - timedelta(minutes=60))
    world.watch("1", Read(week(fine(), ["A"])))
    world.run_to(SUNDAY)
    world.reads["1"] = Read(failed=True)
    world.now = LATE - timedelta(minutes=60)
    world.run_to(LATE)
    assert world.sent == []


def test_no_schedule_and_a_disabled_account(store: PushStore) -> None:
    world = World(store, both_sunday(), SUNDAY - timedelta(minutes=40))
    world.watch("1", Read(week(a_out(), ["A"])))
    world.schedule = None
    world.run_to(SUNDAY - timedelta(minutes=30))
    world.schedule = both_sunday()
    world.disabled.add(1)
    world.run_to(SUNDAY)
    assert world.asked == 0
    assert world.sent == []


def test_one_league_that_breaks_stops_no_other_and_names_nobody(
    store: PushStore, caplog: pytest.LogCaptureFixture
) -> None:
    world = World(store, both_sunday(), SUNDAY - timedelta(minutes=40))
    world.watch("999111", Read(week(a_out(), ["A"])))
    world.watch("2", Read(week(a_out(), ["A"])))
    del world.reads["999111"]  # reading it raises
    with caplog.at_level(logging.DEBUG, logger="ontheclock.alerts_push"):
        world.run_to(SUNDAY)
    assert len(world.sent) == 1
    for secret in ("999111", "someone", "Player"):
        assert secret not in "".join(r.getMessage() for r in caplog.records)


def test_turning_a_league_off_forgets_it(store: PushStore) -> None:
    world = World(store, both_sunday(), SUNDAY - timedelta(minutes=40))
    world.watch("1", Read(week(a_out(), ["A"])))
    store.unwatch(1, "sleeper", "1")
    store.remember(1, League("sleeper", "1", "someone", ("BUF",), 4))
    assert store.leagues(1) == []
    world.run_to(SUNDAY)
    assert world.sent == []


def test_at_most_ten_leagues(store: PushStore) -> None:
    assert all(store.watch(1, League("sleeper", str(i), "u")) for i in range(10))
    assert not store.watch(1, League("sleeper", "10", "u"))
    assert store.watch(1, League("sleeper", "3", "other"))
    assert store.kept(1) == 10
    assert store.delete_account(1) == 10


def test_twenty_leagues_are_checked_well_inside_one_step(store: PushStore) -> None:
    world = World(store, both_sunday(), SUNDAY - timedelta(minutes=40))
    squad = [player(f"P{i}", "BUF" if i % 2 else "MIA", 10.0 + i / 3) for i in range(16)]
    squad[0] = replace(squad[0], injury="Out")
    for i in range(20):
        world.watch(str(i), Read(week(squad, [p.player_id for p in squad[:9]])), account=i // 2)
    started = time.perf_counter()
    world.run_to(world.now)
    taken = time.perf_counter() - started
    print(f"20 leagues checked in {taken:.2f} s")
    assert len(world.sent) == 10
    assert taken < 60.0


def test_the_windows() -> None:
    schedule = slate(BUF=SUNDAY)
    for minutes, due in ((81, False), (80, True), (10, True), (9, False)):
        assert bool(due_kickoffs(schedule, SUNDAY - timedelta(minutes=minutes))) is due


def row(
    day: str, clock: str, away: str, home: str, number: str = "4", kind: str = "REG"
) -> dict[str, str]:
    return {
        "season": "2027",
        "week": number,
        "gameday": day,
        "gametime": clock,
        "away_team": away,
        "home_team": home,
        "game_type": kind,
    }


def test_the_week_with_the_next_game_is_read_from_the_schedule() -> None:
    rows = [
        row("2027-09-30", "20:15", "BUF", "MIA"),
        row("2027-10-03", "13:00", "NYJ", "NE"),
        row("2027-10-07", "20:15", "KC", "LV", "5"),
        row("2027-09-29", "13:00", "DAL", "PHI", kind="PRE"),
        row("bad", "13:00", "DAL", "PHI"),
    ]
    found = next_slate(rows, at("2027-10-01", "09:00"))
    assert found is not None
    assert (found.season, found.week) == (2027, 4)
    # The week's earlier game stays listed: its players have played.
    assert set(found.kickoffs) == {"BUF", "MIA", "NYJ", "NE"}
    assert found.kickoffs["NE"] == SUNDAY
    assert next_slate(rows, at("2027-12-01", "09:00")) is None
    # With nothing left to start, the week just played is behind an empty one, for a while.
    assert ended_slate(rows, at("2027-10-01", "09:00")) is None  # a game is still to start
    last = at("2027-10-07", "20:15")  # week 5's, the last in this file
    assert ended_slate(rows, last + timedelta(days=1)) == Slate(2027, 6, {})
    assert ended_slate(rows, last + timedelta(days=5)) is None


def tags(world: World) -> list[str]:
    return [s["tag"] for s in world.sent]


def test_two_leagues_alerts_at_one_kickoff_have_different_tags(store: PushStore) -> None:
    """A phone replaces a notification with the same tag, silently: league 1's alert at
    80 minutes must stay when league 2's swap comes at 45 (issue #817)."""
    world = World(store, both_sunday(), SUNDAY - timedelta(minutes=90))
    world.watch("1", Read(week(a_out(), ["A"])))
    world.watch("2", Read(week([player("C", "BUF", 4.0), player("D", "MIA", 8.0)], ["C"])))
    world.run_to(SUNDAY)
    assert len(world.sent) == 2
    assert len(set(tags(world))) == 2


def test_an_out_alert_and_another_leagues_couldnt_check_have_different_tags(
    store: PushStore,
) -> None:
    world = World(store, both_sunday(), SUNDAY - timedelta(minutes=90))
    world.watch("1", Read(week(a_out(), ["A"])))
    world.watch("2", Read(failed=True))
    world.run_to(SUNDAY)
    assert len(world.sent) == 2
    assert "Couldn't check" in world.bodies[1]
    assert len(set(tags(world))) == 2


def test_one_leagues_first_and_second_alert_and_reminder_have_different_tags(
    store: PushStore,
) -> None:
    world = World(store, both_sunday(), SUNDAY - timedelta(minutes=90))
    world.reminders = None
    world.restart()
    squad = [
        player("A", "BUF", 12.0, "Out"),
        player("C", "BUF", 10.0),
        player("B", "MIA", 8.0),
        player("D", "MIA", 6.0),
    ]
    world.watch("1", Read(week(squad, ["A", "C"])))
    world.run_to(SUNDAY - timedelta(minutes=60))
    hurt = [player("C", "BUF", 10.0, "Out") if p.player_id == "C" else p for p in squad]
    world.reads["1"] = Read(week(hurt, ["A", "C"]))
    world.run_to(SUNDAY)
    assert [s["title"] for s in world.sent] == [
        "Fix your lineup by 1:00 PM ET @80",
        "Fix your lineup by 1:00 PM ET @55",
        "Reminder: lineup by 1:00 PM ET @25",
    ]
    assert len(set(tags(world))) == 3


def _run_with_fake_waits(
    world: World, monkeypatch: pytest.MonkeyPatch, ticks: list[float], stop_after: int
) -> list[float]:
    """Run ``AlertLoop.run`` with sleeps recorded (not waited) and a clock that moves by
    what each check "takes" (``ticks``, one per call; a negative one raises)."""
    clock = [0.0]
    sleeps: list[float] = []
    calls: list[int] = []

    async def fake_sleep(seconds: float) -> None:
        sleeps.append(seconds)
        if len(sleeps) > stop_after:
            raise asyncio.CancelledError

    async def tick() -> None:
        calls.append(1)
        took = ticks[min(len(calls), len(ticks)) - 1]
        clock[0] += abs(took)
        if took < 0:
            raise RuntimeError("a check failed")

    async def go() -> None:
        asyncio.get_running_loop().time = lambda: clock[0]  # type: ignore[method-assign]
        await world.loop.run()

    monkeypatch.setattr(asyncio, "sleep", fake_sleep)
    monkeypatch.setattr(world.loop, "tick", tick)
    with pytest.raises(asyncio.CancelledError):
        asyncio.run(go())
    world.ticks = len(calls)  # type: ignore[attr-defined]
    return sleeps


async def test_a_cancellation_meant_for_someone_else_does_not_end_the_checks(
    store: PushStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A check that waits on work another caller gave up gets that caller's cancellation;
    the server's own stop still ends the loop."""
    world, ticks, again = World(store, both_sunday(), SUNDAY), 0, asyncio.Event()

    async def tick() -> None:
        nonlocal ticks
        ticks += 1
        if ticks == 1:
            given_up = asyncio.get_running_loop().create_future()
            given_up.cancel()
            await given_up
        again.set()
        await asyncio.Event().wait()

    monkeypatch.setattr(alert_loop, "FIRST_DELAY_SECONDS", 0.0)
    monkeypatch.setattr(alert_loop, "INTERVAL_SECONDS", 0.0)
    monkeypatch.setattr(world.loop, "tick", tick)
    running = asyncio.create_task(world.loop.run())
    await asyncio.wait_for(again.wait(), 10)
    running.cancel()
    with pytest.raises(asyncio.CancelledError):
        await running
    assert ticks == 2


def test_run_keeps_checking_and_survives_a_failed_check(
    store: PushStore, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    world = World(store, both_sunday(), SUNDAY)
    with caplog.at_level(logging.ERROR):
        sleeps = _run_with_fake_waits(world, monkeypatch, [-0.0001, 0.0], stop_after=4)
    assert world.ticks >= 3  # type: ignore[attr-defined]
    assert sleeps[0] == alert_loop.FIRST_DELAY_SECONDS
    assert "a run failed" in caplog.text


def test_run_waits_the_interval_less_the_time_the_check_took(
    store: PushStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    world = World(store, both_sunday(), SUNDAY)
    interval = alert_loop.INTERVAL_SECONDS
    sleeps = _run_with_fake_waits(world, monkeypatch, [100.0, 400.0, 0.0], stop_after=3)
    assert sleeps[1:] == [interval - 100.0, 1.0, interval]


def test_one_accounts_failure_stops_no_other_account(
    store: PushStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    world = World(store, both_sunday(), SUNDAY - timedelta(minutes=40))
    world.watch("1", Read(week(a_out(), ["A"])), account=1)
    world.watch("2", Read(week(a_out(), ["A"])), account=2)
    real = store.leagues

    def leagues(account: int) -> Any:
        if account == 1:
            raise RuntimeError("a broken account")
        return real(account)

    monkeypatch.setattr(store, "leagues", leagues)
    world.run_to(SUNDAY)
    assert len(world.sent) == 1


@pytest.mark.parametrize(("teams", "sent"), [(("BUF",), 1), (("NYJ",), 0)])
def test_an_unreadable_league_is_told_only_for_a_kickoff_its_teams_play_in(
    store: PushStore, teams: tuple[str, ...], sent: int
) -> None:
    world = World(store, both_sunday(), SUNDAY - timedelta(minutes=30))
    store.add(1, device("p"))
    world.reads["1"] = Read(failed=True)
    store.watch(1, League("sleeper", "1", "someone", teams=teams, week=4))
    world.run_to(SUNDAY)
    assert len(world.sent) == sent
    if sent:
        assert world.bodies == ["Couldn't check your Sleeper lineup. Look before kickoff."]


def test_teams_saved_from_another_week_say_nothing_about_this_weeks_kickoffs(
    store: PushStore,
) -> None:
    """Last week's teams play at no kickoff now due, yet the league is still told."""
    world = World(store, both_sunday(), SUNDAY - timedelta(minutes=30))
    store.add(1, device("p"))
    world.reads["1"] = Read(failed=True)
    store.watch(1, League("sleeper", "1", "someone", teams=("NYJ",), week=3))
    world.run_to(SUNDAY)
    assert world.bodies == ["Couldn't check your Sleeper lineup. Look before kickoff."]


@pytest.mark.parametrize(("outcome", "noted"), [(Delivery.SENT, [1]), (Delivery.FAILED, [])])
def test_an_alert_that_reaches_a_phone_counts_as_use(
    store: PushStore, outcome: Delivery, noted: list[int]
) -> None:
    """For the removal of unused accounts (ontheclock.unused_accounts)."""
    world = World(store, both_sunday(), SUNDAY - timedelta(minutes=40))
    world.watch("1", Read(week(a_out(), ["A"])))
    world.outcome = outcome
    told: list[int] = []
    world.loop.delivered = told.append
    world.run_to(SUNDAY - timedelta(minutes=35))
    assert sorted(set(told)) == noted


HANGING = 12
"""Accounts in the two tests below: every one hangs but the last. A check begins four
(``AT_ONCE``), so the last is begun by the third check however slow the machine is. These
tests used to count on real time (40 accounts, reads of 0.05 s, a run of 0.2 s): on a busy
runner fewer reads fitted in a run and the last account was never reached."""


@pytest.mark.usefixtures("hand_clock")
def test_leagues_that_hang_do_not_keep_the_others_from_their_alert(
    store: PushStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    # The run's length only sets how long each check waits for the reads that hang.
    monkeypatch.setattr(alert_loop, "READ_RUN_SECONDS", 0.3)
    world = World(store, both_sunday(), SUNDAY - timedelta(minutes=40))
    begun: list[int] = []

    async def read(account: int, league: League, _: Slate) -> Read:
        begun.append(account)
        if account == HANGING:
            return Read(week(a_out(), ["A"]))
        await asyncio.Event().wait()  # never answers: only the run's end stops it
        raise AssertionError

    world.loop.readers["sleeper"] = read
    for n in range(1, HANGING + 1):
        store.add(n, device(f"p{n}"))
        store.watch(n, League("sleeper", f"{n}00", "u"))
    world.run_to(SUNDAY - timedelta(minutes=30))
    # Four a check, on from where the last stopped; the one that answers frees a place.
    assert begun[:HANGING] == list(range(1, HANGING + 1))
    assert [body for body in world.bodies if "Player A is out" in body]


@pytest.mark.usefixtures("hand_clock")
def test_waiver_reads_that_hang_do_not_keep_the_others_from_their_alert(
    store: PushStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The second half of a check, sending and the waiver reads, takes turns too."""
    world = World(store, both_sunday(), SUNDAY - timedelta(minutes=40))
    reached: list[int] = []

    async def waivers(account: int, slate: Slate) -> None:
        reached.append(account)
        if account < HANGING:
            await asyncio.Event().wait()  # never answers: only the run's end stops it

    for n in range(1, HANGING + 1):
        store.add(n, device(f"p{n}"))
        store.watch(n, League("sleeper", f"{n}00", "u"))
    monkeypatch.setattr(world.loop, "_waivers", waivers)
    waited = asyncio.timeout
    monkeypatch.setattr(asyncio, "timeout", lambda s: waited(0.3 if s and s > 60 else s))
    world.run_to(SUNDAY - timedelta(minutes=30))
    assert HANGING in reached
