"""The Sunday waiver alert (issue #719), driven by a clock: when it is due, what it names,
and never twice. The advice is the Waivers tab's own; one test drives the alert and
the tab from the same Sleeper league."""

from __future__ import annotations

import logging
import time
from collections.abc import Iterator
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient

from ontheclock.alerts_push.loop import (
    AlertLoop,
    Read,
    SleeperWaiverReader,
    WaiverRead,
)
from ontheclock.alerts_push.store import League, PushStore
from ontheclock.alerts_push.sunday import CHECK, UNCHECKED, sunday_kickoff, waiver_lines
from ontheclock.api.waivers import Guillotine, WaiverAdvice, WaiverStream
from ontheclock.domain.enums import Position, RosterSlot
from ontheclock.sealing import DataKey
from ontheclock.waivers.addable import Add
from ontheclock.waivers.live import LivePlayer, advise
from ontheclock.waivers.matchup import Game, Slate, WeekLines
from ontheclock.waivers.service import WaiverService
from tests.conftest import FakeSleeperAPI
from tests.unit.test_alerts_loop import World, a_out, at, slate, week
from tests.unit.test_api_waivers import LEAGUE, ROUTE, _api, league  # noqa: F401

EARLY = at("2027-10-03", "13:00")
LATE = at("2027-10-03", "16:25")
ALERT = EARLY - timedelta(minutes=65)


@pytest.fixture
def store(tmp_path: Path) -> Iterator[PushStore]:
    made = PushStore(tmp_path / "a.sqlite3", key=DataKey("d" * 44))
    yield made
    made.close()


def _player(pid: str, points: float) -> LivePlayer:
    return LivePlayer(pid, f"Player {pid}", Position.RB, "BUF", None, points, points)


def tab(state: Add | None = Add.NOW, *, started: bool = False) -> WaiverAdvice:
    """The Waivers tab's answer: add ``N`` for ``B`` when ``N`` can be added."""
    players = {p.player_id: p for p in (_player("A", 12), _player("B", 3), _player("N", 25))}
    live = advise(
        week=4,
        roster_positions=[RosterSlot.RB.value, "BN"],
        roster=["A", "B"],
        rostered=frozenset({"A", "B"}),
        players=players,
        budget_left=100,
        projections_at=None,
        addable={} if state is None else {"N": state},
        add_now_first=True,
        started=frozenset({"N"}) if started else frozenset(),
        locked={},
    )
    return WaiverAdvice.of(live)


class Sunday(World):
    """The kickoff alerts' world, with waiver answers as well."""

    def __init__(self, store: PushStore, kickoffs: Slate, start: datetime) -> None:
        self.waivers: dict[str, WaiverRead] = {}
        self.waivers_asked: list[str] = []
        super().__init__(store, kickoffs, start)

    def restart(self) -> AlertLoop:
        loop = super().restart()

        async def read(account: int, asked: League, _: Slate) -> WaiverRead:
            self.waivers_asked.append(asked.league_id)
            return self.waivers[asked.league_id]

        loop.waiver_readers = {"sleeper": read}
        return loop

    def want(self, league_id: str, read: WaiverRead, account: int = 1) -> None:
        self.watch(league_id, Read(), account)
        self.store.watch(account, League("sleeper", league_id, "someone", waivers=True))
        self.waivers[league_id] = read


def both() -> Slate:
    return slate(BUF=EARLY, MIA=LATE)


def one_move() -> WaiverRead:
    return WaiverRead(tab())


LINE = "Add Player N, drop Player B (+"


def test_one_alert_at_eleven_central(store: PushStore) -> None:
    world = Sunday(store, both(), EARLY - timedelta(hours=3))
    world.want("1", one_move())
    world.run_to(ALERT - timedelta(minutes=5))
    assert world.waivers_asked == []
    world.run_to(LATE)
    [sent] = world.sent
    assert sent["title"] == "Waivers before kickoff"
    assert sent["body"].startswith(LINE)
    assert sent["body"].endswith("over the next weeks).")
    assert sent["url"] == "/app/league/#waivers/sleeper/1/someone"
    assert world.ttls == [65 * 60]
    assert world.waivers_asked == ["1"]  # once a week


@pytest.mark.parametrize(
    "read",
    [
        WaiverRead(),
        WaiverRead(tab(Add.CLAIM)),
        WaiverRead(tab(Add.NO)),
        WaiverRead(tab(started=True)),
        WaiverRead(tab().model_copy(update={"moves": []})),
    ],
    ids=["gone", "on waivers", "locked", "from next week", "no move"],
)
def test_nothing_to_do_now_is_silence_and_one_look(store: PushStore, read: WaiverRead) -> None:
    world = Sunday(store, both(), ALERT)
    world.want("1", read)
    world.run_to(EARLY)
    assert world.sent == []
    assert world.waivers_asked == ["1"]


def test_an_unknown_one_is_named_with_a_caution(store: PushStore) -> None:
    world = Sunday(store, both(), ALERT)
    world.want("1", WaiverRead(tab(Add.UNKNOWN)))
    world.run_to(EARLY)
    [body] = world.bodies
    assert body.startswith(LINE)
    assert body.endswith(CHECK.format(name="Player N"))


def test_off_unless_asked(store: PushStore) -> None:
    world = Sunday(store, both(), ALERT)
    world.watch("1", Read())
    world.run_to(EARLY)
    assert world.waivers_asked == []


def test_a_restart_in_the_window_sends_nothing_again(store: PushStore) -> None:
    world = Sunday(store, both(), ALERT)
    world.want("1", one_move())
    world.run_to(ALERT + timedelta(minutes=5))
    world.restart()
    world.run_to(EARLY)
    assert len(world.sent) == 1


def test_two_leagues_share_one_and_a_failing_one_is_told_at_the_end(
    store: PushStore, caplog: pytest.LogCaptureFixture
) -> None:
    world = Sunday(store, both(), ALERT)
    world.want("1", one_move())
    world.want("2", WaiverRead(failed=True))
    world.want("3", one_move())
    with caplog.at_level(logging.DEBUG):
        world.run_to(ALERT + timedelta(minutes=25))
        assert len(world.sent) == 1
        assert world.bodies[0].count("Player N") == 1  # the same words once
        world.run_to(EARLY)
    assert world.bodies[1:] == [UNCHECKED]
    assert "Player" not in caplog.text
    assert "someone" not in caplog.text


def test_a_league_read_again_later_in_the_window_still_alerts(store: PushStore) -> None:
    world = Sunday(store, both(), ALERT)
    world.want("1", WaiverRead(failed=True))
    world.run_to(ALERT + timedelta(minutes=10))
    assert world.sent == []
    world.waivers["1"] = one_move()
    world.run_to(EARLY)
    assert len(world.sent) == 1


def test_one_league_that_raises_stops_no_other(store: PushStore) -> None:
    world = Sunday(store, both(), ALERT)
    world.want("1", one_move())
    world.want("2", one_move())
    del world.waivers["1"]
    world.run_to(EARLY)
    assert len(world.sent) == 1


def test_a_send_that_fails_is_tried_again(store: PushStore) -> None:
    from ontheclock.alerts_push.webpush import Delivery

    world = Sunday(store, both(), ALERT)
    world.want("1", one_move())
    world.outcome = Delivery.FAILED
    world.run_to(ALERT)
    world.outcome = Delivery.SENT
    world.run_to(EARLY)
    assert len(world.sent) == 1


def test_apart_from_the_lineup_alert_and_its_limit(store: PushStore) -> None:
    world = Sunday(store, both(), ALERT)
    world.want("1", one_move())
    world.reads["1"] = Read(week(a_out(), ["A"]))
    world.run_to(EARLY)
    assert [s["title"] for s in world.sent] == ["Kickoff in 65 min", "Waivers before kickoff"]


@pytest.mark.parametrize(
    ("kickoffs", "now", "due"),
    [
        ({"A": EARLY}, ALERT, EARLY),
        ({"A": EARLY}, ALERT - timedelta(minutes=1), None),
        ({"A": EARLY}, EARLY - timedelta(minutes=30), EARLY),
        ({"A": EARLY}, EARLY - timedelta(minutes=29), None),
        # A London morning game doesn't count.
        (
            {"L": at("2027-10-10", "09:30"), "A": at("2027-10-10", "13:00")},
            at("2027-10-10", "12:00"),
            at("2027-10-10", "13:00"),
        ),
        ({"L": at("2027-10-10", "09:30")}, at("2027-10-10", "08:45"), None),
        # The Sunday the clocks go back.
        ({"A": at("2027-11-07", "13:00")}, at("2027-11-07", "12:00"), at("2027-11-07", "13:00")),
        # No early games: the afternoon's first.
        ({"A": LATE}, LATE - timedelta(minutes=45), LATE),
        # Week 18.
        ({"A": at("2028-01-09", "13:00")}, at("2028-01-09", "12:00"), at("2028-01-09", "13:00")),
        # Only Sunday.
        ({"A": at("2027-09-30", "20:15")}, at("2027-09-30", "19:30"), None),
        ({"A": at("2027-12-18", "13:00")}, at("2027-12-18", "12:00"), None),
    ],
)
def test_when_it_is_due(kickoffs: dict[str, datetime], now: datetime, due: datetime | None) -> None:
    assert sunday_kickoff(Slate(2027, 4, kickoffs), now) == due


def test_the_words_for_a_defense_and_a_guillotine() -> None:
    advice = tab(Add.UNKNOWN)
    mine = advice.roster[0]
    swap = WaiverStream(
        add=mine,
        add_points=9.0,
        current=None,
        current_points=0.0,
        drop=None,
        needs_drop=True,
        bid=None,
        addable="now",
    )
    with_swap = advice.model_copy(update={"streams": [swap]})
    assert waiver_lines(with_swap)[1] == (
        f"Defense this week: add {mine.name}, drop someone to make room."
    )
    living = Guillotine(
        weeks_left=3, final_week=17, teams=[], teams_out=1, you_are_out=False,
        out_week=None, uses_faab=True, over=False,
    )  # fmt: skip
    # Unknown isn't enough for a guillotine team.
    assert waiver_lines(advice.model_copy(update={"guillotine": living})) == []
    assert waiver_lines(tab().model_copy(update={"guillotine": living})) != []
    out = living.model_copy(update={"you_are_out": True})
    assert waiver_lines(tab().model_copy(update={"guillotine": out})) == []


def test_reading_keeps_what_the_person_chose_meanwhile(store: PushStore) -> None:
    store.watch(1, League("sleeper", "1", "someone", waivers=True))
    store.remember(1, League("sleeper", "1", "someone", teams=("BUF",), week=4))
    [kept] = store.leagues(1)
    assert (kept.teams, kept.week, kept.waivers) == (("BUF",), 4, True)


class Lines:
    def __init__(self, now: datetime) -> None:
        self.at = now

    def now(self) -> datetime:
        return self.at

    async def byes(self, season: int) -> None:
        return None

    async def week(self, season: int, week: int) -> WeekLines:
        day = "2026-12-20" if week == 15 else "2026-12-13"
        return WeekLines({"KC": Game(None, None, True, at(day, "13:00"))}, self.at)


def test_the_alert_names_what_the_tab_names(league: FakeSleeperAPI) -> None:  # noqa: F811
    info = league.responses[f"/league/{LEAGUE}"]
    info["settings"] |= {"waiver_day_of_week": 2, "waiver_clear_days": 2}
    for number in (14, 15):
        league.responses[f"/league/{LEAGUE}/transactions/{number}"] = []
    sunday = at("2026-12-20", "12:00")
    with _api() as api:
        api.app.state.game_lines = Lines(sunday)  # type: ignore[attr-defined]
        body: Any = api.get(ROUTE, params={"user": "me_user"}).json()
        read = _read(api, sunday)
    assert read.advice is not None
    assert [m.add.player_id for m in read.advice.moves] == [
        m["add"]["playerId"] for m in body["moves"]
    ]
    named = body["moves"][0]
    assert waiver_lines(read.advice)[0].startswith(f"Add {named['add']['name']}")


def _read(api: TestClient, now: datetime) -> WaiverRead:
    service: WaiverService = api.app.state.waivers  # type: ignore[attr-defined]
    # The service's own clock stamps the read: make it the test's Sunday.
    service._clock = lambda: now
    service._kept.clear()
    reader = SleeperWaiverReader(service, Lines(now))  # type: ignore[arg-type]
    assert api.portal is not None
    return api.portal.call(reader, 1, League("sleeper", LEAGUE, "me_user"), _slate(15))


def _slate(number: int) -> Slate:
    return Slate(2026, number, {"KC": at("2026-12-20", "13:00")})


def test_a_read_of_another_week_or_no_such_team(league: FakeSleeperAPI) -> None:  # noqa: F811
    sunday = at("2026-12-20", "12:00")
    with _api() as api:
        api.app.state.game_lines = Lines(sunday)  # type: ignore[attr-defined]
        api.get(ROUTE, params={"user": "me_user"})
        service: WaiverService = api.app.state.waivers  # type: ignore[attr-defined]
        reader = SleeperWaiverReader(service, Lines(sunday))  # type: ignore[arg-type]
        assert api.portal is not None
        mine = League("sleeper", LEAGUE, "me_user")
        assert api.portal.call(reader, 1, mine, _slate(16)).failed
        nobody = League("sleeper", LEAGUE, "nobody_here")
        assert api.portal.call(reader, 1, nobody, _slate(15)) == WaiverRead()
        league.broken[f"/league/{LEAGUE}"] = 500
        assert api.portal.call(reader, 1, mine, _slate(15)).failed


def test_ten_leagues_in_one_check(league: FakeSleeperAPI) -> None:  # noqa: F811
    """The time is noted in the PR; the limit here only catches a hang."""
    stats = league.router.get(url__regex=r".*/stats/nfl/.*")
    stats.mock(return_value=httpx.Response(200, json=[]))
    sunday = at("2026-12-20", "12:00")
    with _api() as api:
        api.app.state.game_lines = Lines(sunday)  # type: ignore[attr-defined]
        api.get(ROUTE, params={"user": "me_user"})
        service: WaiverService = api.app.state.waivers  # type: ignore[attr-defined]
        service._clock = lambda: sunday
        service._kept.clear()
        reader = SleeperWaiverReader(service, Lines(sunday))  # type: ignore[arg-type]
        mine = League("sleeper", LEAGUE, "me_user")
        assert api.portal is not None
        started = time.monotonic()
        for _ in range(10):
            assert api.portal.call(reader, 1, mine, _slate(15)).advice is not None
        took = time.monotonic() - started
    print(f"ten leagues: {took:.2f} s")
    assert took < 60
