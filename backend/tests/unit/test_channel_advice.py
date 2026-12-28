"""Pick advice on the live channel: asked for in the hello, pushed after every change,
and never a reason to lose the board.

The room is the one the channel's own tests use (a hub fed by the test, the real
prediction service with a tiny model). The advice comes either from the real advice
service over made-up projections, or from a stand-in the test tells what to answer.
"""

from __future__ import annotations

import asyncio
import json
import logging
import time
from collections.abc import AsyncIterator
from dataclasses import replace
from datetime import date
from typing import Any, cast

import pytest

from ontheclock.adapters.errors import PlatformUnavailableError
from ontheclock.api.channel import BAD_HELLO, GOING_DOWN, ChannelLimits
from ontheclock.domain import Presence
from ontheclock.domain.events import AuctionBlock, AuctionBlockChanged
from ontheclock.recommend.auction import AuctionAdvice, AuctionOption
from ontheclock.recommend.live import AdviceUnavailableError
from ontheclock.research.client import ModelReply, ModelRequest
from ontheclock.research.costs import LIST_PRICES, Usage
from ontheclock.research.live import LiveBudget, LiveSettings
from ontheclock.sessions import DraftSession
from ontheclock.sessions.advice import (
    AdviceBusyError,
    AdviceLimits,
    AdviceNotSetUpError,
    AdviceService,
    ProjectionStore,
    ServedAdvice,
)
from ontheclock.sessions.findings import FindingsSource, Researched, ResearchUsed
from ontheclock.sessions.news import NewsChecks
from ontheclock.sessions.places import AdvicePlaces
from ontheclock.sessions.predictions import PredictionBusyError
from ontheclock.valuation.findings import Finding
from tests.unit.test_channel import QUICK, FakeSocket, Room
from tests.unit.test_channel import room as room
from tests.unit.test_sessions_advice import (
    PLAYERS,
    Clock,
    Followed,
    Hold,
    Odds,
    Sleeper,
    draft_season,
    report_for,
)
from tests.unit.test_sessions_advice import hold as hold

ADVICE = AdviceLimits(timeout_seconds=5.0)


class NewsModel:
    """Stands in for the news model: finds an injury on everyone it is asked about."""

    def __init__(self, delay: float = 0.0) -> None:
        self.delay = delay
        self.asked: list[ModelRequest] = []

    async def complete(self, request: ModelRequest) -> ModelReply:
        self.asked.append(request)
        await asyncio.sleep(self.delay)
        link = "https://example.com/news"
        text = json.dumps(
            {
                "news": "injury",
                "severity": "minor",
                "summary": "Limited at practice.",
                "evidence": [link],
            }
        )
        return ModelReply(text=text, usage=Usage(10_000, 300, 1), sources=(link,))


def news_checks(model: NewsModel) -> NewsChecks:
    settings = LiveSettings(min_chance=0.0)
    return NewsChecks(model, settings, LiveBudget(settings), LIST_PRICES)


HELLO = {"slot": 2, "advice": True}


class MadeUpResearch:
    """Stands in for a research folder: the same made-up findings every time."""

    FINDINGS = (
        Finding(
            player_id="sleeper:2",
            criterion="injury_risk",
            games_expected=14.0,
            confidence=0.8,
            summary="Missed three games last season with a hamstring strain.",
            evidence=("https://example.com/report/2",),
            as_of=date(2027, 8, 20),
        ),
        Finding(
            player_id="sleeper:2",
            criterion="usage_role",
            points_pct=0.06,
            confidence=0.7,
            summary="Took over the goal-line work late last year.",
            as_of=date(2027, 8, 20),
        ),
        Finding(
            player_id="sleeper:3",
            criterion="scheme_team",
            points_pct=-0.04,
            confidence=0.6,
            summary="A new coordinator who runs <b>more</b> two-tight-end sets.",
            evidence=("javascript:alert(1)", "https://example.com/report/3"),
            as_of=date(2027, 8, 20),
        ),
    )

    async def researched(self, season: str, rows: object, stamp: int) -> Researched:
        return Researched(
            findings=self.FINDINGS,
            stamp=1,
            summary=ResearchUsed(used=True, findings=3, players=2, newest=date(2027, 8, 20)),
        )

    async def close(self) -> None:
        return None


class Advised(Room):
    """The room, with the real advice service over made-up projections (and made-up
    research findings with ``research=True``)."""

    def __init__(
        self,
        *,
        odds: Odds | None = None,
        models: bool = True,
        research: bool = False,
        limits: ChannelLimits = QUICK,
        retry_seconds: float | None = None,
    ) -> None:
        if retry_seconds is None:
            super().__init__(models=models, limits=limits)
        else:  # (how long the hub waits before following a stopped draft again)
            super().__init__(models=models, limits=limits, retry_seconds=retry_seconds)
        self.sleeper = Sleeper()
        self.clock = Clock()
        self.waits: list[float] = []
        """What the advice service told the monitor: how long people waited."""
        self.store = ProjectionStore(self.sleeper.fetch, ADVICE, clock=self.clock)
        self.advice = AdviceService(
            self.store,
            self.service if odds is None else odds.service,
            ADVICE,
            today=draft_season,
            findings=cast(FindingsSource, MadeUpResearch()) if research else None,
            timed=self.waits.append,
        )
        self.channels.advice = self.advice

    async def close(self) -> None:
        await self.channels.close(0.2)
        await self.advice.close()
        await super().close()


@pytest.fixture
async def advised() -> AsyncIterator[Advised]:
    room = Advised()
    yield room
    await room.close()


class Adviser:
    """Stands in for the advice service: answers what the test lines up, then repeats
    its last answer."""

    news = None  # no live news checks
    places = AdvicePlaces(0)  # no limit on drafts

    def __init__(self, *answers: ServedAdvice | Exception) -> None:
        self.answers = list(answers)
        self.calls: list[tuple[int, str, str | None]] = []
        self.gate = asyncio.Event()
        self.gate.set()
        self.waits: list[float] = []

    def waited(self, seconds: float) -> None:
        self.waits.append(seconds)

    async def advice(
        self,
        session: DraftSession,
        manager_id: str,
        *,
        client: str | None = None,
        owner: bool = False,
    ) -> ServedAdvice:
        self.calls.append((session.engine.version, manager_id, client))
        await self.gate.wait()
        answer = self.answers.pop(0) if len(self.answers) > 1 else self.answers[0]
        if isinstance(answer, Exception):
            raise answer
        return answer

    def into(self, room: Room) -> Adviser:
        room.channels.advice = cast(AdviceService, self)
        return self


async def real_advice(version: int = 0) -> ServedAdvice:
    """An advice as the service gives it, for a draft at ``version`` picks."""
    followed, sleeper = Followed(), Sleeper()
    for _ in range(version):
        followed.pick()
    store = ProjectionStore(sleeper.fetch, ADVICE)
    service = AdviceService(store, Odds().service, ADVICE, today=draft_season)
    try:
        return await service.advice(followed.session, "m2")
    finally:
        await service.close()


async def test_a_peek_gives_only_what_is_worked_out_for_this_board() -> None:
    followed, sleeper = Followed(), Sleeper()
    store = ProjectionStore(sleeper.fetch, ADVICE)
    service = AdviceService(store, Odds().service, ADVICE, today=draft_season)
    try:
        assert service.peek(followed.session, "m2") is None  # nothing is started
        served = await service.advice(followed.session, "m2")
        assert service.peek(followed.session, "m2") is served
        assert service.peek(followed.session, "m1") is None
        assert service.peek(Followed().session, "m2") is None  # another draft of that id
        followed.pick()
        assert service.peek(followed.session, "m2") is None
    finally:
        await service.close()


def advice_versions(socket: FakeSocket) -> list[int]:
    return [message["advice"]["engineVersion"] for message in socket.of("advice")]


def odds_versions(socket: FakeSocket) -> list[tuple[int, int | None]]:
    """(board, board of its odds) for every advice sent."""
    return [
        (message["advice"]["engineVersion"], message["advice"]["oddsEngineVersion"])
        for message in socket.of("advice")
    ]


def settled(socket: FakeSocket) -> bool:
    """The last advice sent is for the last board, on that board's own odds."""
    boards = socket.of("live")
    return bool(boards and socket.of("advice")) and odds_versions(socket)[-1] == (
        (boards[-1]["snapshot"]["version"],) * 2
    )


def refusals(socket: FakeSocket) -> list[str]:
    return [message["detail"] for message in socket.of("adviceUnavailable")]


# ----------------------------------------------------------------- what is sent


async def test_a_client_that_asks_gets_its_teams_advice_with_the_board(advised: Advised) -> None:
    socket = advised.connect(HELLO)
    await socket.until(lambda: socket.of("advice") and socket.of("availability"))
    board = socket.sent[0]
    assert board["type"] == "live"  # the board comes first and waits for nothing
    (message,) = socket.of("advice")
    assert set(message) == {
        "type",
        "advice",
        "projections",
        "noOddsBecause",
        "planPending",
        "injuries",
        "research",
        "dynasty",
    }
    assert message["research"] is None  # this server has no research folder
    assert message["dynasty"] is None  # not a dynasty draft
    advice = message["advice"]
    assert (advice["draftId"], advice["managerId"]) == ("d1", "m2")
    assert advice["engineVersion"] == board["snapshot"]["version"]
    assert advice["pickNo"] == 2
    assert advice["advice"]["candidates"] == PLAYERS
    # The one starting slot in this league is a quarterback's: the best one leads.
    assert advice["advice"]["options"][0]["playerId"] == "sleeper:2"
    # The chances behind it are the ones the same client was sent.
    (report,) = socket.of("availability")
    assert advice["oddsEngineVersion"] == report["report"]["engineVersion"]
    assert message["noOddsBecause"] is None
    assert (message["projections"]["season"], message["projections"]["players"]) == (
        "2027",
        PLAYERS,
    )
    assert socket.of("adviceUnavailable") == []
    assert socket.closed is None


async def test_advice_is_only_sent_to_those_who_ask(advised: Advised) -> None:
    quiet = advised.connect({"slot": 2})
    asked = advised.connect(HELLO, client="c2")
    await asked.until(lambda: asked.of("advice"))
    await quiet.until(lambda: quiet.of("availability"))
    await asyncio.sleep(3 * QUICK.tick_seconds)
    assert {message["type"] for message in quiet.sent} == {"live", "availability"}
    assert advised.advice.calculations == 1


async def test_every_pick_brings_new_advice_and_nothing_is_repeated(advised: Advised) -> None:
    socket = advised.connect(HELLO)
    await socket.until(lambda: socket.of("advice"))
    source = advised.world.source("d1")
    for pick_no in (1, 2):
        source.send(source.pick(pick_no))
        await socket.until(lambda n=pick_no: len(socket.of("live")) == n + 1)  # type: ignore[misc]
        await socket.until(lambda: settled(socket))
    boards = [message["snapshot"]["version"] for message in socket.of("live")]
    # Advice for every board, each sent once: first, maybe, on the odds worked out
    # before the pick, then on the board's own.
    sent_for = odds_versions(socket)
    assert len(set(sent_for)) == len(sent_for)
    assert [board for board, _ in sent_for] == sorted(board for board, _ in sent_for)
    assert {board for board, odds in sent_for if odds == board} == set(boards)
    assert all(odds is not None and odds <= board for board, odds in sent_for)
    # (A snake draft of two teams: the second team picks second and third.)
    on_the_clock = {
        m["advice"]["engineVersion"]: m["advice"]["onTheClock"] for m in socket.of("advice")
    }
    assert [on_the_clock[board] for board in boards] == [False, True, True]
    # While nothing changes nothing is sent, however long the client stays.
    await socket.until(lambda: len(socket.of("availability")) == 3)
    sent = len(socket.sent)
    await asyncio.sleep(5 * QUICK.tick_seconds)
    assert len(socket.sent) == sent == 3 + 3 + len(sent_for)
    assert advised.advice.calculations == len(sent_for)
    assert advised.sleeper.calls == ["2027"]  # one read of the projections for all of it


async def test_the_monitor_hears_how_long_each_new_board_waited_for_advice(
    advised: Advised, hold: Hold
) -> None:
    socket = advised.connect(HELLO)
    await socket.until(lambda: settled(socket))
    assert len(advised.waits) == 1  # the first board waited for its first advice too
    hold.only_version = 1
    hold.hold()
    source = advised.world.source("d1")
    source.send(source.pick(1))
    await socket.until(lambda: len(socket.of("live")) == 2)
    await hold.wait_started()
    await asyncio.sleep(0.3)  # the advice takes a while
    hold.gate.set()
    await socket.until(lambda: settled(socket))
    # Once per board, from the board to the first advice on it (not again for the
    # advice worked out once the board's own odds came).
    assert len(advised.waits) == 2
    assert 0.3 <= advised.waits[1] < 5
    await asyncio.sleep(3 * QUICK.tick_seconds)
    assert len(advised.waits) == 2


async def test_a_wait_runs_from_the_first_board_still_without_advice(
    advised: Advised, hold: Hold
) -> None:
    """Picks that come faster than the advice: the person has waited since the first."""
    socket = advised.connect(HELLO)
    await socket.until(lambda: settled(socket))
    hold.hold()
    source = advised.world.source("d1")
    source.send(source.pick(1))
    await hold.wait_started()
    await asyncio.sleep(0.3)
    source.send(source.pick(2))
    await socket.until(lambda: len(socket.of("live")) == 3)
    await asyncio.sleep(0.3)
    hold.gate.set()
    await socket.until(lambda: settled(socket))
    assert len(advised.waits) == 2
    assert 0.6 <= advised.waits[1] < 5


async def test_a_board_shown_again_without_a_change_is_not_a_wait(hold: Hold) -> None:
    advised = Advised(limits=replace(QUICK, reopen_seconds=0.1, max_reopens=30), retry_seconds=10.0)
    try:
        socket = advised.connect(HELLO)
        await socket.until(lambda: settled(socket))
        source = advised.world.source("d1")
        source.send(PlatformUnavailableError("gave up on Sleeper"))
        await socket.until(lambda: socket.of("live")[-1]["feed"] == "stopped")
        await asyncio.sleep(0.5)  # the same board, shown again, with its advice
        new_board = time.monotonic()
        await advised.world.advance(11.0)  # a new feed, and a new board
        await socket.until(lambda: socket.of("live")[-1]["feed"] == "following")
        await socket.until(lambda: len(socket.of("advice")) >= 2)
        assert len(advised.waits) == 2
        # From the new board, not from the stopped one half a second before it. Measured
        # against the clock here, not a fixed limit: a busy machine takes its time.
        assert advised.waits[1] <= time.monotonic() - new_board
    finally:
        await advised.close()


async def test_nobody_waits_for_advice_not_asked_for_or_not_coming(advised: Advised) -> None:
    board_only = advised.connect({"slot": 2})
    await board_only.until(lambda: board_only.of("live") and board_only.of("availability"))
    advised.sleeper.error = PlatformUnavailableError("down")
    advised.sleeper.rows = []
    refused = advised.connect(HELLO, client="c2")
    await refused.until(lambda: refused.of("adviceUnavailable"))
    source = advised.world.source("d1")
    source.send(source.pick(1))
    await refused.until(lambda: len(refused.of("live")) == 2)
    await asyncio.sleep(3 * QUICK.tick_seconds)
    assert advised.waits == []


async def test_a_wait_starts_at_the_board_advice_came_for_not_at_one_refused(
    room: Room,
) -> None:
    served = await real_advice(1)
    adviser = Adviser(AdviceUnavailableError("not this board"), served).into(room)
    socket = room.connect(HELLO)
    await socket.until(lambda: socket.of("adviceUnavailable"))
    await asyncio.sleep(0.5)
    source = room.world.source("d1")
    source.send(source.pick(1))
    await socket.until(lambda: socket.of("advice"))
    assert len(adviser.waits) == 1
    assert adviser.waits[0] < 0.5


async def test_a_room_shares_one_calculation_per_team_and_pick(advised: Advised) -> None:
    sockets = [
        advised.connect({"slot": 1 + n % 2, "advice": True}, client=f"c{n}") for n in range(6)
    ]
    for socket in sockets:
        await socket.until(lambda s=socket: s.of("advice"))  # type: ignore[misc]
    source = advised.world.source("d1")
    source.send(source.pick(1))
    for socket in sockets:
        await socket.until(lambda s=socket: len(s.of("live")) == 2)  # type: ignore[misc]
        await socket.until(lambda s=socket: settled(s))  # type: ignore[misc]
    # Two teams, two states of the board, and for the second maybe one more each on
    # the odds from before the pick: never one per client.
    assert 4 <= advised.advice.calculations <= 6
    assert {m["advice"]["managerId"] for m in sockets[0].of("advice")} == {"m1"}
    assert {m["advice"]["managerId"] for m in sockets[1].of("advice")} == {"m2"}


async def test_the_hello_says_how_many_options_to_send(advised: Advised) -> None:
    few = advised.connect({"slot": 2, "advice": True, "adviceTop": 3})
    usual = advised.connect(HELLO, client="c2")
    await few.until(lambda: few.of("advice"))
    await usual.until(lambda: usual.of("advice"))
    short, full = few.of("advice")[0]["advice"], usual.of("advice")[0]["advice"]
    assert len(short["advice"]["options"]) == 3
    assert len(full["advice"]["options"]) == 30  # the default, as /advice has it
    assert short["advice"]["options"] == full["advice"]["options"][:3]
    assert short["advice"]["candidates"] == full["advice"]["candidates"] == PLAYERS
    assert advised.advice.calculations == 1  # the same advice, cut to size


@pytest.mark.parametrize(
    ("hello", "reason"),
    [
        ({"advice": True}, "advice is for a team: send its slot"),
        ({"slot": 1, "advice": True, "adviceTop": 0}, "the first message must be a hello"),
        ({"slot": 1, "advice": True, "adviceTop": 201}, "the first message must be a hello"),
        ({"slot": 1, "advice": "yes please"}, "the first message must be a hello"),
    ],
)
async def test_a_hello_that_asks_for_advice_badly_is_refused(
    advised: Advised, hello: dict[str, object], reason: str
) -> None:
    socket = advised.connect(hello)
    code, said = await advised.over(socket)
    assert code == BAD_HELLO
    assert said.startswith(reason)
    assert socket.sent == []
    assert advised.advice.calculations == 0
    await advised.quiet()


async def test_advice_is_sent_again_when_the_predictions_behind_it_change() -> None:
    odds = Odds()
    room = Advised(odds=odds)
    try:
        socket = room.connect(HELLO)
        await socket.until(lambda: socket.of("advice"))
        first = socket.of("advice")[0]
        assert first["noOddsBecause"] == "dynasty drafts are not predicted"
        assert first["advice"]["oddsEngineVersion"] is None
        # The same draft, now with chances (as when the managers' past drafts are read).
        session, _engine = await room.world.hub.engine("d1")
        followed = Followed()
        odds.report = report_for(followed, "m2", 0.5).model_copy(
            update={"engine_version": session.engine.version}
        )
        await socket.until(lambda: len(socket.of("advice")) == 2)
        second = socket.of("advice")[1]
        assert second["noOddsBecause"] is None
        assert second["advice"]["oddsEngineVersion"] == session.engine.version
        assert advice_versions(socket) == [session.engine.version] * 2
        await asyncio.sleep(3 * QUICK.tick_seconds)
        assert len(socket.of("advice")) == 2
    finally:
        await room.close()


async def test_advice_without_predictions_says_why_it_has_no_odds() -> None:
    room = Advised(models=False)
    try:
        socket = room.connect(HELLO)
        await socket.until(lambda: socket.of("advice") and socket.of("unavailable"))
        (message,) = socket.of("advice")
        (unavailable,) = socket.of("unavailable")
        assert message["noOddsBecause"] == unavailable["detail"]
        assert message["advice"]["oddsEngineVersion"] is None
        assert message["advice"]["advice"]["lookedAhead"] is False
        assert socket.of("adviceUnavailable") == []
    finally:
        await room.close()


# -------------------------------------------------------------- when there is none


async def test_a_server_without_advice_says_so_once_and_carries_on(room: Room) -> None:
    assert room.channels.advice is None
    socket = room.connect(HELLO)
    await socket.until(lambda: socket.of("adviceUnavailable") and socket.of("availability"))
    source = room.world.source("d1")
    source.send(source.pick(1))
    await socket.until(lambda: len(socket.of("availability")) == 2)
    await asyncio.sleep(3 * QUICK.tick_seconds)
    assert refusals(socket) == ["pick advice is not set up on this server"]
    assert socket.closed is None


async def test_a_service_that_is_not_set_up_is_asked_once(room: Room) -> None:
    adviser = Adviser(AdviceNotSetUpError("pick advice is not set up on this server")).into(room)
    socket = room.connect(HELLO)
    await socket.until(lambda: socket.of("adviceUnavailable") and socket.of("availability"))
    source = room.world.source("d1")
    source.send(source.pick(1))
    await socket.until(lambda: len(socket.of("availability")) == 2)
    await asyncio.sleep(3 * QUICK.tick_seconds)
    assert refusals(socket) == ["pick advice is not set up on this server"]
    assert adviser.calls == [(0, "m2", "c1")]


async def test_a_draft_there_is_no_advice_for_is_asked_about_once_per_change(room: Room) -> None:
    reason = "auction drafts are not advised on yet"
    adviser = Adviser(AdviceUnavailableError(reason)).into(room)
    socket = room.connect(HELLO)
    await socket.until(lambda: socket.of("adviceUnavailable") and socket.of("availability"))
    await asyncio.sleep(5 * QUICK.tick_seconds)
    assert len(adviser.calls) == 1  # not at every tick: nothing has changed
    source = room.world.source("d1")
    source.send(source.pick(1))
    await socket.until(lambda: len(adviser.calls) == 2)
    await socket.until(lambda: len(socket.of("availability")) == 2)
    await asyncio.sleep(3 * QUICK.tick_seconds)
    assert [version for version, _manager, _client in adviser.calls] == [0, 1]
    assert refusals(socket) == [reason]  # the same reason is not said twice
    assert socket.closed is None


async def test_a_reason_is_said_again_after_advice_has_been_sent_in_between(room: Room) -> None:
    reason = "there are no projections for the 2027 season yet"
    served = await real_advice(1)  # for the board after one pick
    none = AdviceUnavailableError(reason)
    adviser = Adviser(none, served, none).into(room)
    socket = room.connect(HELLO)
    await socket.until(lambda: len(socket.of("adviceUnavailable")) == 1)
    assert socket.of("advice") == []
    source = room.world.source("d1")
    source.send(source.pick(1))
    await socket.until(lambda: socket.of("advice"))
    # At the next tick there is none again: the client is told, for the same reason.
    await socket.until(lambda: len(socket.of("adviceUnavailable")) == 2)
    assert refusals(socket) == [reason, reason]
    assert len(socket.of("advice")) == 1
    assert len(adviser.calls) == 3


@pytest.mark.parametrize("during", ["adviceUnavailable", "availability"])
async def test_a_pick_made_while_a_message_is_on_its_way_is_not_missed(
    room: Room, during: str
) -> None:
    """There is no advice for the empty board, and the channel will not ask again until
    the draft changes. The pick lands while a message is still being read by a slow
    client. The channel must notice the change all the same: it used to start watching
    only after its sends, and the advice stayed "unavailable" until the pick after."""
    served = await real_advice(1)  # for the board after one pick
    none = AdviceUnavailableError("there are no projections for the 2027 season yet")
    adviser = Adviser(none, served).into(room)
    moved: list[int] = []

    async def reads_slowly(message: dict[str, Any]) -> None:
        refused = bool(adviser.calls) and len(adviser.answers) == 1  # the "no" was given
        if message["type"] != during or not refused or moved:
            return
        _, engine = await room.world.hub.engine("d1")
        source = room.world.source("d1")
        source.send(source.pick(1))
        for _ in range(1000):  # bounded: the hub reads the pick within a few turns
            if engine.version:
                break
            await asyncio.sleep(0)
        moved.append(engine.version)

    socket = room.connect(HELLO)
    socket.slowly = reads_slowly
    await socket.until(lambda: socket.of("advice"))
    assert moved == [1]
    assert advice_versions(socket) == [1]
    assert len(refusals(socket)) == 1
    assert socket.closed is None


async def test_odds_that_come_while_advice_is_worked_out_are_used_at_once() -> None:
    """The advice for the board is worked out on older odds (or none) while the
    board's own odds come in. As soon as that advice is sent, the channel asks again
    on the new odds: it used to wait for its next tick (five seconds on the server),
    which a real draft replayed on one CPU showed as advice on fresh odds ~6 s late."""
    room = Room(limits=replace(QUICK, tick_seconds=60.0))  # no tick within the test
    try:
        served = await real_advice(0)

        def on_odds(version: int | None) -> ServedAdvice:
            odds = served.advice.model_copy(update={"odds_engine_version": version})
            return served.model_copy(update={"advice": odds})

        stale, fresh = on_odds(None), on_odds(0)
        adviser = Adviser(stale, fresh).into(room)
        adviser.gate.clear()  # held until the board's odds have been sent
        socket = room.connect(HELLO)
        await socket.until(lambda: socket.of("availability") and adviser.calls)
        adviser.gate.set()
        await socket.until(lambda: len(socket.of("advice")) == 2, "no advice on the new odds")
        assert odds_versions(socket) == [(0, None), (0, 0)]
        assert len(adviser.calls) == 2
    finally:
        await room.close()


async def test_the_users_word_on_a_team_brings_new_odds_and_new_advice_at_once() -> None:
    """The user says a team is on autopick. The board has not moved, so the new report
    carries the same board version as the one the advice sent was worked out on: the
    channel still sends the report and then the advice built on it, without waiting
    for its tick (and the same when the managers' past drafts have been read)."""
    room = Advised(limits=replace(QUICK, tick_seconds=60.0))  # no tick within the test
    try:
        socket = room.connect(HELLO)
        await socket.until(lambda: settled(socket), "no advice on the board's odds")
        await asyncio.sleep(0.2)
        reports, advice = len(socket.of("availability")), len(socket.of("advice"))
        session, engine = await room.world.hub.engine("d1")
        room.service.set_presence(session, "m1", Presence.AUTOPICK)
        await socket.until(
            lambda: len(socket.of("availability")) > reports, "no report with the word"
        )
        await socket.until(lambda: len(socket.of("advice")) > advice, "no advice on it")
        assert socket.of("availability")[-1]["report"]["engineVersion"] == engine.version
        assert odds_versions(socket)[-1] == (engine.version, engine.version)
        # Once: the report and the advice are not then sent round and round.
        await asyncio.sleep(0.3)
        assert len(socket.of("availability")) == reports + 1
        assert len(socket.of("advice")) == advice + 1
    finally:
        await room.close()


async def test_a_word_said_while_advice_is_worked_out_is_in_the_advice_that_follows() -> None:
    """The advice under way was started on the report from before the word. The new
    report is sent first; when the advice comes back the channel asks again at once
    (once), although both reports are for the same board."""
    room = Room(limits=replace(QUICK, tick_seconds=60.0))  # no tick within the test
    try:
        served = await real_advice(0)

        def on_odds() -> ServedAdvice:  # a new answer every time, on the board's odds
            odds = served.advice.model_copy(update={"odds_engine_version": 0})
            return served.model_copy(update={"advice": odds})

        adviser = Adviser(*(on_odds() for _ in range(6))).into(room)
        socket = room.connect(HELLO)
        await socket.until(lambda: socket.of("availability") and socket.of("advice"))
        await asyncio.sleep(0.2)
        assert len(adviser.calls) == 1
        # Advice is asked for again (the word outdates it) and held ...
        adviser.gate.clear()
        session, _engine = await room.world.hub.engine("d1")
        room.service.set_presence(session, "m1", Presence.AUTOPICK)
        await socket.until(lambda: len(socket.of("availability")) == 2, "no new report")
        if len(adviser.calls) == 1:
            # ... or was not yet asked for when the report came: then that one ask,
            # made after the report, is all it takes.
            adviser.gate.set()
            await socket.until(lambda: len(socket.of("advice")) == 2, "no new advice")
            expected = 2
        else:
            # ... while the second word's report comes in under it.
            room.service.set_presence(session, "m1", Presence.PRESENT)
            await socket.until(lambda: len(socket.of("availability")) == 3, "no new report")
            adviser.gate.set()
            await socket.until(lambda: len(socket.of("advice")) == 3, "not asked again")
            expected = 3
        await asyncio.sleep(0.3)
        assert len(adviser.calls) == expected
    finally:
        await room.close()


async def test_advice_that_stays_on_older_odds_is_asked_again_only_once() -> None:
    """The board's odds have been sent, but the advice keeps coming on older ones (the
    service does not hold the new report yet). The channel asks again once for those
    odds, then leaves it to the tick: not calculate, send, ask again in a loop."""
    room = Room(limits=replace(QUICK, tick_seconds=60.0))  # no tick within the test
    try:
        served = await real_advice(0)

        def stale() -> ServedAdvice:  # a new answer every time, on no odds
            odds = served.advice.model_copy(update={"odds_engine_version": None})
            return served.model_copy(update={"advice": odds})

        adviser = Adviser(*(stale() for _ in range(6))).into(room)
        adviser.gate.clear()  # held until the board's odds have been sent
        socket = room.connect(HELLO)
        await socket.until(lambda: socket.of("availability") and adviser.calls)
        adviser.gate.set()
        await socket.until(lambda: len(socket.of("advice")) == 2, "not asked again")
        for _ in range(50):  # a loop would have asked many more times by now
            await asyncio.sleep(0)
        await asyncio.sleep(0.2)
        assert len(adviser.calls) == 2
        assert odds_versions(socket) == [(0, None), (0, None)]
    finally:
        await room.close()


async def test_a_finished_answer_stands_while_the_same_board_is_checked_again() -> None:
    """New odds for a board start its advice again with a quick answer. That one may name
    another player for a second, so it is not sent over a finished one."""
    room = Room(limits=QUICK)
    try:
        served = await real_advice(0)

        def answer(pending: bool) -> ServedAdvice:
            return served.model_copy(update={"plan_pending": pending})

        adviser = Adviser(*(answer(p) for p in (True, False, True, True, False))).into(room)
        socket = room.connect(HELLO)
        await socket.until(lambda: len(socket.of("advice")) == 3)
        assert [m["planPending"] for m in socket.of("advice")] == [True, False, False]
        assert len(adviser.calls) >= 5
    finally:
        await room.close()


async def test_a_new_board_gets_its_quick_answer_at_once() -> None:
    room = Room(limits=QUICK)
    try:
        first, second = await real_advice(0), await real_advice(1)
        quick = second.model_copy(update={"plan_pending": True})
        Adviser(first.model_copy(update={"plan_pending": False}), quick).into(room)
        socket = room.connect(HELLO)
        await socket.until(lambda: len(socket.of("advice")) == 1)
        source = room.world.source("d1")
        source.send(source.pick(1))
        await socket.until(lambda: len(socket.of("advice")) == 2)
        assert socket.of("advice")[1]["planPending"] is True
    finally:
        await room.close()


async def test_projections_that_cannot_be_read_are_asked_for_again(advised: Advised) -> None:
    advised.sleeper.error = PlatformUnavailableError("Sleeper is not answering")
    socket = advised.connect(HELLO)
    await socket.until(lambda: socket.of("adviceUnavailable") and socket.of("availability"))
    await asyncio.sleep(4 * QUICK.tick_seconds)
    (reason,) = refusals(socket)  # said once, however often it is asked
    assert "projections" in reason
    assert advised.sleeper.calls == ["2027"]  # the store waits before it reads again
    assert socket.of("advice") == []
    # They come back: the advice follows at a tick, without a pick being made.
    advised.sleeper.error = None
    advised.clock.now += ADVICE.projections_retry_seconds + 1
    await socket.until(lambda: socket.of("advice"))
    assert advised.sleeper.calls == ["2027", "2027"]
    assert len(refusals(socket)) == 1
    assert socket.closed is None


@pytest.mark.parametrize(
    "busy", [AdviceBusyError("the queue is full"), PredictionBusyError("still simulating")]
)
async def test_busy_advice_is_asked_for_again_without_a_word(room: Room, busy: Exception) -> None:
    served = await real_advice()
    adviser = Adviser(busy, busy, served).into(room)
    socket = room.connect(HELLO)
    await socket.until(lambda: socket.of("advice"))
    assert len(adviser.calls) == 3
    assert socket.of("adviceUnavailable") == []
    assert [message["advice"]["managerId"] for message in socket.of("advice")] == ["m2"]
    await asyncio.sleep(3 * QUICK.tick_seconds)
    assert len(socket.of("advice")) == 1  # the same advice is not sent twice


async def test_advice_that_fails_does_not_take_the_board_away(
    room: Room, caplog: pytest.LogCaptureFixture
) -> None:
    adviser = Adviser(RuntimeError("secret detail of a bug")).into(room)
    with caplog.at_level(logging.WARNING, logger="ontheclock.api.channel"):
        socket = room.connect(HELLO)
        await socket.until(lambda: socket.of("adviceUnavailable") and socket.of("availability"))
        await asyncio.sleep(4 * QUICK.tick_seconds)
        assert len(adviser.calls) == 1  # not again until the draft changes
        source = room.world.source("d1")
        source.send(source.pick(1))
        await socket.until(lambda: len(socket.of("adviceUnavailable")) == 2)
        await socket.until(lambda: len(socket.of("availability")) == 2)
    assert refusals(socket) == ["the advice could not be worked out for this pick"] * 2
    assert len(socket.of("live")) == 2
    assert socket.closed is None
    logged = [record.getMessage() for record in caplog.records]
    assert logged == ["no advice on the channel for draft d1 (RuntimeError)"] * 2
    assert "secret" not in str(socket.sent)


async def test_a_team_that_has_gone_from_the_draft_ends_the_advice_too(room: Room) -> None:
    adviser = Adviser(KeyError("m2")).into(room)
    room.workshop.hold()  # the predictions are still out when the advice finds out
    socket = room.connect(HELLO)
    await socket.until(lambda: socket.of("unavailable"))
    await asyncio.sleep(3 * QUICK.tick_seconds)
    assert socket.of("unavailable") == [
        {"type": "unavailable", "detail": "this team is not in the draft any more"}
    ]
    assert socket.of("adviceUnavailable") == []
    assert len(adviser.calls) == 1
    assert socket.closed is None


# ----------------------------------------------------------------- timing, ending


async def test_advice_for_a_board_that_has_moved_on_is_not_sent(
    advised: Advised, hold: Hold
) -> None:
    hold.hold()
    socket = advised.connect(HELLO)
    await hold.wait_started()  # the advice for the empty board is being worked out
    # The odds for the empty board must be out before the board moves, or they are
    # (rightly) never sent and the count below is one short.
    await socket.until(lambda: socket.of("availability"))
    source = advised.world.source("d1")
    source.send(source.pick(1))
    await socket.until(lambda: len(socket.of("live")) == 2)
    assert socket.of("advice") == []
    hold.gate.set()
    await socket.until(lambda: socket.of("advice"))
    await socket.until(lambda: len(socket.of("availability")) == 2)
    await socket.until(lambda: settled(socket))
    await asyncio.sleep(3 * QUICK.tick_seconds)
    last = socket.of("live")[-1]["snapshot"]["version"]
    assert set(advice_versions(socket)) == {last}
    # The one held, one for the new board, and maybe one before its own odds were in.
    assert 2 <= advised.advice.calculations <= 3


async def test_a_client_that_leaves_while_its_advice_is_worked_out_leaves_nothing(
    room: Room,
) -> None:
    adviser = Adviser(await real_advice()).into(room)
    adviser.gate.clear()
    socket = room.connect(HELLO)
    await socket.until(lambda: socket.of("availability"))
    assert len(adviser.calls) == 1
    socket.leave()
    await room.quiet()  # no "channel-advise" task is left behind
    adviser.gate.set()
    assert socket.of("advice") == []


async def test_a_server_going_down_ends_a_channel_that_waits_for_advice(room: Room) -> None:
    adviser = Adviser(await real_advice()).into(room)
    adviser.gate.clear()
    socket = room.connect(HELLO)
    await socket.until(lambda: socket.of("availability"))
    await room.channels.close(0.5)
    assert await room.over(socket) == (GOING_DOWN, "the server is going down")
    await room.quiet()


async def test_advice_asked_of_a_feed_that_stopped_is_asked_of_the_new_one() -> None:
    room = Room(retry_seconds=10.0)
    try:
        adviser = Adviser(await real_advice()).into(room)
        adviser.gate.clear()
        socket = room.connect(HELLO)
        await socket.until(lambda: socket.of("availability"))
        first, _engine = await room.world.hub.engine("d1")
        room.world.source("d1").send(PlatformUnavailableError("gave up on Sleeper"))
        await socket.until(lambda: socket.of("live")[-1]["feed"] == "stopped")
        await room.world.advance(11.0)
        await socket.until(lambda: socket.of("live")[-1]["feed"] == "following")
        await socket.until(lambda: len(adviser.calls) == 2)
        second, _engine = await room.world.hub.engine("d1")
        assert second is not first
        adviser.gate.set()
        await socket.until(lambda: socket.of("advice"))
        assert len(socket.of("advice")) == 1
        assert socket.closed is None
    finally:
        await room.close()


async def test_the_channel_sends_what_the_panel_shows_per_option_and_per_pick() -> None:
    room = Advised(research=True)
    try:
        socket = room.connect(HELLO)
        await socket.until(lambda: socket.of("advice") and socket.of("availability"))
        options = {o["playerId"]: o for o in socket.of("advice")[-1]["advice"]["advice"]["options"]}
        best = options["sleeper:2"]
        assert best["nflTeam"] == "DET"
        assert [f["criterion"] for f in best["findings"]] == ["injury_risk", "usage_role"]
        assert best["findings"][0]["links"] == ["https://example.com/report/2"]
        other = options["sleeper:3"]["findings"][0]
        # Text goes out as it was written: the clients show it as text, never as markup.
        assert other["summary"] == "A new coordinator who runs <b>more</b> two-tight-end sets."
        assert other["links"] == ["https://example.com/report/3"]
        report = socket.of("availability")[-1]["report"]
        # Two teams, m1 on the clock at pick 1, then m2 (slot 2) at 2 and 3.
        assert [(p["pickNo"], p["managerId"], p["teamSlot"]) for p in report["upcomingPicks"]] == [
            (1, "m1", 1)
        ]
        assert 1 <= len(report["upcomingPicks"][0]["likely"]) <= 3
    finally:
        await room.close()


# ------------------------------------------------------------- live news checks


async def test_news_found_between_picks_follows_the_advice(advised: Advised) -> None:
    model = NewsModel()
    advised.advice.news = news_checks(model)
    socket = advised.connect(HELLO)
    await socket.until(lambda: socket.of("news"))
    advice = socket.of("advice")[0]["advice"]
    flagged = {flag["playerId"] for message in socket.of("news") for flag in message["flags"]}
    options = [one["playerId"] for one in advice["advice"]["options"]]
    assert flagged
    assert flagged <= set(options)
    first = socket.of("news")[0]["flags"][0]
    assert set(first) == {"playerId", "kind", "severity", "summary", "links", "checkedAt"}
    assert all(request.model == "claude-haiku-5-5" for request in model.asked)
    # Not sent to a client that did not ask for advice.
    quiet = advised.connect({"slot": 2}, client="c2")
    await quiet.until(lambda: quiet.of("availability"))
    assert quiet.of("news") == []


async def test_news_checks_count_against_the_client_who_asked(advised: Advised) -> None:
    """The checks a client's advice starts are charged to that client's day cap."""
    model = NewsModel()
    news = advised.advice.news = news_checks(model)
    seen: list[str] = []
    observe = news.observe

    def spy(key: str, advice: Any, who: str) -> int:
        seen.append(who)
        return observe(key, advice, who)

    news.observe = spy  # type: ignore[method-assign]
    socket = advised.connect(HELLO, client="c7")
    await socket.until(lambda: socket.of("news"))
    assert seen
    assert set(seen) == {"c7"}
    assert news._budget is not None
    assert news._budget.spent_by("c7") > 0
    assert news._budget.spent_by("c2") == 0


async def test_a_check_that_never_returns_holds_nothing_up(advised: Advised) -> None:
    model = NewsModel(delay=60.0)
    advised.advice.news = news_checks(model)
    socket = advised.connect(HELLO)
    await socket.until(lambda: socket.of("advice") and model.asked)
    assert socket.of("news") == []
    source = advised.world.source("d1")
    source.send(source.pick(1))
    await socket.until(lambda: len(socket.of("advice")) >= 2, "advice for the next board")


# ------------------------------------------------------------ an auction's player on the block


def row(key: str, worth: int) -> AuctionOption:
    return AuctionOption.model_validate(
        {
            "player_id": key,
            "name": key.upper(),
            "position": "WR",
            "points": 100.0,
            "gain": 10.0,
            "worth": worth,
            "price": worth * 2,
            "bid_up_to": worth,
        }
    )


async def auction_advice() -> ServedAdvice:
    """An auction's advice: two listed rows, two more that rank past the list."""
    served = await real_advice(0)
    sheet = AuctionAdvice(
        budget_left=200,
        spots_left=10,
        max_bid=190,
        others_max_bid=190,
        room_money=1500,
        dollars_per_point=0.3,
        my_dollars_per_point=0.3,
        options=(row("sleeper:a", 30), row("sleeper:b", 20)),
        unlisted=(row("sleeper:4034", 7), row("espn:77", 6)),
    )
    advice = served.advice.model_copy(update={"auction": sheet})
    return served.model_copy(update={"advice": advice})


def up(player_key: str, platform_id: str) -> AuctionBlockChanged:
    block = AuctionBlock(platform_id=platform_id, player_key=player_key, bid=1)
    return AuctionBlockChanged(block=block, at=None)


async def joined(room: Room) -> FakeSocket:
    """A client asking for one option, once the draft is followed."""
    socket = room.connect({**HELLO, "adviceTop": 1})
    await socket.until(lambda: socket.of("availability"))
    return socket


def sheets(socket: FakeSocket) -> list[dict[str, Any]]:
    return [message["advice"]["auction"] for message in socket.of("advice")]


async def test_the_row_of_a_player_past_the_list_comes_with_the_advice(room: Room) -> None:
    Adviser(await auction_advice()).into(room)
    socket = await joined(room)
    source = room.world.source("d1")
    source.send(up("sleeper:4034", "4034"))
    await socket.until(lambda: socket.of("block"))
    await socket.until(
        lambda: any(s["onBlock"] is not None for s in sheets(socket)), "no row for him"
    )
    sheet = next(s for s in sheets(socket) if s["onBlock"] is not None)
    assert [o["playerId"] for o in sheet["options"]] == ["sleeper:a"]  # the list is cut
    assert "unlisted" not in sheet
    assert (sheet["onBlock"]["playerId"], sheet["onBlock"]["worth"]) == ("sleeper:4034", 7)
    assert (sheet["onBlock"]["price"], sheet["onBlock"]["bidUpTo"]) == (14, 7)


async def test_a_player_the_list_cut_from_the_middle_still_has_his_row(room: Room) -> None:
    Adviser(await auction_advice()).into(room)
    socket = await joined(room)
    room.world.source("d1").send(up("sleeper:b", "b"))  # listed, but past the page's one row
    await socket.until(lambda: any(s["onBlock"] for s in sheets(socket)))
    row_sent = [s for s in sheets(socket) if s["onBlock"]][-1]["onBlock"]
    assert (row_sent["playerId"], row_sent["worth"]) == ("sleeper:b", 20)


async def test_the_row_follows_the_block_with_no_new_advice(room: Room) -> None:
    Adviser(await auction_advice()).into(room)
    socket = await joined(room)
    source = room.world.source("d1")
    await socket.until(lambda: socket.of("advice"))
    assert sheets(socket)[-1]["onBlock"] is None  # nobody is up
    source.send(up("sleeper:a", "a"))  # a listed player first
    await socket.until(lambda: sheets(socket)[-1]["onBlock"] is not None)
    # Then an unlisted one, with no sale between: the row comes at once, from the same
    # advice (the service is not asked again).
    source.send(up("sleeper:4034", "4034"))
    await socket.until(lambda: sheets(socket)[-1]["onBlock"]["playerId"] == "sleeper:4034")
    assert {a["advice"]["engineVersion"] for a in socket.of("advice")} == {0}
    # A raised bid on him is the same block player: no repeat.
    sent = len(socket.of("advice"))
    raised = AuctionBlock(platform_id="4034", player_key="sleeper:4034", bid=3)
    source.send(AuctionBlockChanged(block=raised, at=None))
    await socket.until(lambda: len(socket.of("block")) >= 3)
    await asyncio.sleep(3 * QUICK.tick_seconds)
    assert len(socket.of("advice")) == sent
    # Nobody up: the row goes.
    source.send(AuctionBlockChanged(block=None, at=None))
    await socket.until(lambda: sheets(socket)[-1]["onBlock"] is None)


async def test_an_espn_player_up_for_bids_has_his_row_too(room: Room) -> None:
    Adviser(await auction_advice()).into(room)
    socket = await joined(room)
    room.world.source("d1").send(up("espn:77", "espn:77"))
    await socket.until(lambda: any(s["onBlock"] for s in sheets(socket)))
    assert [s["onBlock"]["playerId"] for s in sheets(socket) if s["onBlock"]][-1] == "espn:77"


async def test_a_player_with_no_row_is_sent_none(room: Room) -> None:
    Adviser(await auction_advice()).into(room)
    socket = await joined(room)
    room.world.source("d1").send(up("sleeper:9999", "9999"))
    await socket.until(lambda: socket.of("block"))
    await asyncio.sleep(3 * QUICK.tick_seconds)
    assert all(s["onBlock"] is None for s in sheets(socket))


async def test_a_player_up_before_the_new_advice_is_ready_gets_it_with_his_row(
    room: Room,
) -> None:
    """A sale moves the board and the next player (past the list) goes up before the new
    advice is ready: the old advice is not sent again for him, and the new one carries
    his row."""
    before = await auction_advice()
    after = before.model_copy(
        update={"advice": before.advice.model_copy(update={"engine_version": 1})}
    )
    adviser = Adviser(before, after).into(room)
    socket = await joined(room)
    source = room.world.source("d1")
    await socket.until(lambda: socket.of("advice"))
    adviser.gate.clear()  # the advice for the next board is slow
    source.send(source.pick(1))
    await socket.until(lambda: len(socket.of("availability")) == 2)
    sent = len(socket.of("advice"))
    source.send(up("sleeper:4034", "4034"))
    await socket.until(lambda: socket.of("block"))
    await asyncio.sleep(5 * QUICK.tick_seconds)
    assert len(socket.of("advice")) == sent  # the old advice is not sent again for him
    adviser.gate.set()
    await socket.until(
        lambda: any(
            m["advice"]["engineVersion"] == 1 and m["advice"]["auction"]["onBlock"]
            for m in socket.of("advice")
        ),
        "the advice for the new board has no row",
    )
