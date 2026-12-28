"""The live channel, driven by hand: a hub fed by the test, the real prediction
service with a tiny model, and a socket that records what it is sent.

The limits are milliseconds here, so nothing waits long; every wait in a test is
bounded and fails the test instead of hanging it.
"""

from __future__ import annotations

import asyncio
import json
import logging
import re
from collections.abc import AsyncIterator, Awaitable, Callable, Mapping
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from functools import partial
from pathlib import Path
from typing import Any, cast

import pytest

from ontheclock.accounts import Account
from ontheclock.adapters.errors import NotFoundError, PlatformUnavailableError
from ontheclock.api.channel import (
    BAD_HELLO,
    DRAFT_OVER,
    GOING_DOWN,
    HINT_BURST,
    MAX_IGNORED_HINTS,
    NO_HELLO,
    NOT_FOUND,
    PICK_SEEN,
    SPOKE,
    TOO_MANY,
    TOO_OLD,
    UNAUTHORIZED,
    UNAVAILABLE,
    ChannelLimits,
    LiveChannels,
    is_pick_seen,
)
from ontheclock.api.security import Caller, DraftAllowance, Verdict
from ontheclock.domain import DraftStatus
from ontheclock.domain.events import AuctionBlock, AuctionBlockChanged, StatusChanged
from ontheclock.prediction.live import PredictionUnavailableError
from ontheclock.sessions import DraftSession
from ontheclock.sessions.predictions import PredictionLimits, PredictionService
from tests.prediction_helpers import best_or_worst
from tests.unit.test_predictions_service import Past, Workshop
from tests.unit.test_sessions import World, settle

QUICK = ChannelLimits(
    hello_seconds=0.2,
    send_seconds=0.2,
    tick_seconds=0.03,
    retry_seconds=0.02,
    reopen_seconds=0.02,
    max_reopens=3,
)
PREDICT = PredictionLimits(runs=100, workers=2, timeout_seconds=5.0)


class FakeSocket:
    """A client: what it says is queued by the test, what it is sent is kept."""

    def __init__(self, hello: object = None) -> None:
        self.inbox: asyncio.Queue[Mapping[str, Any]] = asyncio.Queue()
        self.sent: list[dict[str, Any]] = []
        self.closed: tuple[int, str] | None = None
        self.accepted = False
        self.reads = True
        self.broken: set[str] = set()
        """Calls that fail as they do on a connection that has dropped."""
        self.slowly: Callable[[dict[str, Any]], Awaitable[None]] | None = None
        """Awaited with each message while it is on its way: a slow client, during
        whose read the test can make things happen."""
        self._news = asyncio.Event()
        if hello is not None:
            self.say(hello if isinstance(hello, str) else json.dumps(hello))

    # -- what the test does

    def say(self, text: str | bytes) -> None:
        kind = "text" if isinstance(text, str) else "bytes"
        self.inbox.put_nowait({"type": "websocket.receive", kind: text})

    def leave(self) -> None:
        self.inbox.put_nowait({"type": "websocket.disconnect", "code": 1001})

    def of(self, kind: str) -> list[dict[str, Any]]:
        return [message for message in self.sent if message["type"] == kind]

    async def until(self, ready: Callable[[], object], what: str = "it") -> None:
        """Wait until ``ready()`` is true. Ten seconds at most: far longer than it ever
        takes, so that a machine busy with other test workers does not fail a test,
        and well inside the per-test limit."""
        async with asyncio.timeout(10.0):
            while not ready():
                self._news.clear()
                with_timeout = asyncio.wait_for(self._news.wait(), 0.01)
                try:
                    await with_timeout
                except TimeoutError:
                    continue
        assert ready(), what

    # -- the protocol

    async def accept(self) -> None:
        if "accept" in self.broken:
            raise RuntimeError("the client left during the handshake")
        self.accepted = True

    async def receive(self) -> Mapping[str, Any]:
        message = await self.inbox.get()
        if "receive" in self.broken:
            raise RuntimeError("the connection dropped")
        return message

    async def send_text(self, data: str) -> None:
        if self.closed is not None:
            raise RuntimeError("the socket is closed")
        if not self.reads:
            await asyncio.Event().wait()  # a client that has stopped reading
        message = json.loads(data)
        if self.slowly is not None:
            await self.slowly(message)
        self.sent.append(message)
        self._news.set()

    async def close(self, code: int = 1000, reason: str | None = None) -> None:
        if self.closed is None:
            self.closed = (code, reason or "")
        self._news.set()


ACCOUNT = Account(
    id=1, name="someone", key_hint="otc_test", created_at=datetime(2027, 8, 1, tzinfo=UTC)
)


class Room:
    """A hub with one draft ("d1": two teams, three rounds), predictions, channels."""

    def __init__(
        self,
        *,
        limits: ChannelLimits = QUICK,
        token: str | None = None,
        models: bool = True,
        past: Past | None = None,
        predict: PredictionLimits = PREDICT,
        drafts: DraftAllowance | None = None,
        still_valid: Callable[[Caller], bool] | None = None,
        **hub_limits: float,
    ) -> None:
        # A first read is given long enough to be answered: the World's own 50 ms ran out
        # on a busy machine before a test had sent its answer (4503 for 4404, 12-28).
        self.world = World(**{"ready_timeout_seconds": 10.0, **hub_limits})
        self.world.auto_catch_up = 0
        self.workshop = Workshop()
        self.workshop.model = best_or_worst()
        self.service = PredictionService(
            self.workshop.predictor_for if models else None, predict, history=past
        )

        def check(sent: str | None, address: str) -> Verdict:
            if sent is not None and sent.startswith("acct-"):  # an account's key
                return Caller(f"account:{sent}", ACCOUNT)
            if token is None or sent == token:
                return Caller(address)
            return 401, "Missing or wrong API token."

        self.channels = LiveChannels(
            self.world.hub, self.service, check, limits, drafts=drafts, still_valid=still_valid
        )
        self.running: list[asyncio.Task[None]] = []

    def connect(
        self, hello: object = None, *, client: str = "c1", draft_id: str = "d1", **kwargs: Any
    ) -> FakeSocket:
        socket = FakeSocket({"slot": 1} if hello is None else hello)
        serve = self.channels.serve(socket, draft_id, client, **kwargs)
        self.running.append(asyncio.create_task(serve))
        return socket

    async def over(self, socket: FakeSocket) -> tuple[int, str]:
        await socket.until(lambda: socket.closed is not None, "the socket was never closed")
        assert socket.closed is not None
        return socket.closed

    async def quiet(self) -> None:
        """Every connection has ended and left nothing behind."""
        async with asyncio.timeout(2.0):
            await asyncio.gather(*self.running)
        assert len(self.channels) == 0
        await settle()
        names = [task.get_name() for task in asyncio.all_tasks()]
        # (A simulation that has a worker is the service's and may still be running.)
        assert not [name for name in names if name.startswith("channel-")]

    async def close(self) -> None:
        await self.channels.close(0.2)
        for task in self.running:
            task.cancel()
        await asyncio.gather(*self.running, return_exceptions=True)
        self.workshop.gate.set()
        await self.service.close()
        await self.world.hub.close()


@pytest.fixture
async def room() -> AsyncIterator[Room]:
    room = Room()
    yield room
    await room.close()


async def opened(room: Room, draft_id: str) -> None:
    """Wait until the channel has started following ``draft_id`` (after its key check,
    which runs in a worker thread)."""
    for _ in range(1000):  # five seconds at most
        if draft_id in room.world.sources:
            break
        await asyncio.sleep(0.005)
    assert draft_id in room.world.sources, f"draft {draft_id} was never followed"
    await settle()


def versions(socket: FakeSocket, kind: str = "live") -> list[int]:
    if kind == "live":
        return [message["snapshot"]["version"] for message in socket.of("live")]
    return [message["report"]["engineVersion"] for message in socket.of(kind)]


# ----------------------------------------------------------------- what is sent


async def test_a_client_gets_the_board_then_its_teams_predictions(room: Room) -> None:
    socket = room.connect({"slot": 2})
    await socket.until(lambda: socket.of("availability"))
    first = socket.sent[0]
    assert first["type"] == "live"  # the board comes first; it never waits for a simulation
    assert (first["feed"], first["feedError"]) == ("following", None)
    assert first["snapshot"]["context"]["draftId"] == "d1"
    (prediction,) = socket.of("availability")
    report = prediction["report"]
    assert (report["managerId"], report["draftId"]) == ("m2", "d1")
    assert report["engineVersion"] == first["snapshot"]["version"]
    assert socket.accepted
    assert socket.closed is None
    assert (len(room.channels), room.channels.connections_of("c1")) == (1, 1)


async def test_every_pick_is_pushed_with_new_predictions(room: Room) -> None:
    socket = room.connect()
    await socket.until(lambda: socket.of("availability"))
    source = room.world.source("d1")
    for pick_no in (1, 2):
        source.send(source.pick(pick_no))
        await socket.until(lambda n=pick_no: len(socket.of("availability")) > n)  # type: ignore[misc]
    boards = socket.of("live")
    assert [board["snapshot"]["picksMade"] for board in boards] == [0, 1, 2]
    assert versions(socket, "availability") == versions(socket)
    # Nothing is repeated while nothing changes, however long the client stays.
    await asyncio.sleep(5 * QUICK.tick_seconds)
    assert len(socket.sent) == 6
    assert room.service.simulations == 3


def bid(amount: int, slot: int, at_ms: int) -> AuctionBlockChanged:
    """Player 4034 up for bids, team ``slot`` holding ``amount``."""
    block = AuctionBlock(
        platform_id="4034",
        player_key="sleeper:4034",
        bid=amount,
        bidder_slot=slot,
        nominator_slot=2,
        ends_at=datetime(2026, 12, 13, 0, 12, 48, 330089, tzinfo=UTC),
    )
    return AuctionBlockChanged(block=block, at=datetime.fromtimestamp(at_ms / 1000, tz=UTC))


async def test_an_auctions_block_is_sent_as_it_moves_and_leaves_the_board_alone(
    room: Room,
) -> None:
    socket = room.connect()
    await socket.until(lambda: socket.of("availability"))
    source = room.world.source("d1")
    simulations = room.service.simulations
    source.send(bid(1, 2, 1_797_120_678_330))
    await socket.until(lambda: socket.of("block"))
    source.send(bid(3, 1, 1_797_120_697_507))
    await socket.until(lambda: len(socket.of("block")) == 2)
    source.send(AuctionBlockChanged(block=None, at=None))
    await socket.until(lambda: len(socket.of("block")) == 3)
    first, raised, gone = socket.of("block")
    assert [m["nominatingSlot"] for m in (first, raised, gone)] == [None, None, None]
    assert first["block"] == {
        "platformId": "4034",
        "playerKey": "sleeper:4034",
        "bid": 1,
        "bidderSlot": 2,
        "nominatorSlot": 2,
        "endsAt": "2026-12-13T00:12:48.330089Z",
    }
    assert first["at"] == "2026-12-13T00:11:18.330000Z"
    assert (raised["block"]["bid"], raised["block"]["bidderSlot"]) == (3, 1)
    assert (gone["block"], gone["at"]) == (None, None)
    sent_at = datetime.fromisoformat(gone["sentAt"])
    assert abs((datetime.now(UTC) - sent_at).total_seconds()) < 5
    # The board didn't move: no new board, no new predictions, nothing asked again.
    await asyncio.sleep(5 * QUICK.tick_seconds)
    assert len(socket.of("live")) == 1
    assert len(socket.of("availability")) == 1
    assert room.service.simulations == simulations
    # Each word once, however long the client stays.
    assert len(socket.of("block")) == 3


async def test_the_team_choosing_is_sent_with_nobody_up_and_to_a_late_client(room: Room) -> None:
    early = room.connect()
    await early.until(lambda: early.of("availability"))
    source = room.world.source("d1")
    source.send(AuctionBlockChanged(block=None, at=None, nominating_slot=4))
    await early.until(lambda: early.of("block"))
    assert early.of("block")[0]["nominatingSlot"] == 4
    assert early.of("block")[0]["block"] is None
    source.send(AuctionBlockChanged(block=None, at=None, nominating_slot=5))
    await early.until(lambda: len(early.of("block")) == 2)  # only the team changed
    late = room.connect(client="c2")
    await late.until(lambda: late.of("block"))
    assert late.of("block")[0]["nominatingSlot"] == 5


async def test_a_client_that_connects_mid_auction_hears_the_block_at_once(room: Room) -> None:
    early = room.connect()
    await early.until(lambda: early.of("availability"))
    room.world.source("d1").send(bid(5, 1, 1_797_120_697_507))
    await early.until(lambda: early.of("block"))
    late = room.connect(client="c2")
    await late.until(lambda: late.of("block"))
    assert late.of("block")[0]["block"]["bid"] == 5
    assert [m["type"] for m in late.sent[:2]] == ["live", "block"]


async def test_a_draft_with_no_auction_sends_no_block(room: Room) -> None:
    socket = room.connect()
    await socket.until(lambda: socket.of("availability"))
    source = room.world.source("d1")
    source.send(source.pick(1))
    await socket.until(lambda: len(socket.of("availability")) > 1)
    assert socket.of("block") == []


async def test_a_room_shares_one_board_and_one_simulation_per_team(room: Room) -> None:
    sockets = [room.connect({"slot": 1 + n % 2}, client=f"c{n}") for n in range(6)]
    for socket in sockets:
        await socket.until(lambda s=socket: s.of("availability"))  # type: ignore[misc]
    source = room.world.source("d1")
    source.send(source.pick(1))
    for socket in sockets:
        await socket.until(lambda s=socket: len(s.of("availability")) == 2)  # type: ignore[misc]
    assert room.channels.frames_built == 2  # two states of the board, six clients
    assert room.service.simulations == 4  # two teams, two states
    boards = [[{**m, "sentAt": None} for m in socket.of("live")] for socket in sockets]
    assert len({json.dumps(seen) for seen in boards}) == 1  # but for when each went out
    assert room.world.made == 1  # and one feed


async def test_a_change_right_after_the_look_does_not_wait_for_the_tick() -> None:
    # The connection looks at the draft, then waits for a change. A change that lands
    # just after the look (here: as the wait is asked for) must bring it round again at
    # once, not at the next tick, which is an hour away in this test.
    room = Room(limits=replace(QUICK, tick_seconds=3600.0))
    try:
        session, _engine = await room.world.hub.engine("d1")
        asked = 0
        waits = session.wait_changed

        def wait_and_change() -> Any:
            nonlocal asked
            asked += 1
            wait = waits()
            if asked == 1:
                session.notify()
            return wait

        session.wait_changed = wait_and_change  # type: ignore[method-assign]
        socket = room.connect({})
        await socket.until(lambda: asked >= 2, "the connection slept through a change")
        assert [message["type"] for message in socket.sent] == ["live"]
    finally:
        await room.close()


def test_the_image_caps_what_a_client_can_make_the_server_read() -> None:
    # The hello's size is checked by the app only after the web server has read the
    # whole message, so the web server's own cap has to be set where it is started.
    dockerfile = Path(__file__).parents[2] / "Dockerfile"
    (cap,) = re.findall(r"--ws-max-size (\d+)", dockerfile.read_text())
    assert ChannelLimits().max_hello_bytes <= int(cap) <= 16_384


async def test_without_a_team_only_the_board_is_sent(room: Room) -> None:
    socket = room.connect({})
    await socket.until(lambda: socket.of("live"))
    source = room.world.source("d1")
    source.send(source.pick(1))
    await socket.until(lambda: len(socket.of("live")) == 2)
    await asyncio.sleep(3 * QUICK.tick_seconds)
    assert [message["type"] for message in socket.sent] == ["live", "live"]
    assert room.service.simulations == 0


async def test_top_limits_the_players_in_a_report(room: Room) -> None:
    few, many = room.connect({"slot": 1, "top": 3}), room.connect({"slot": 1})
    for socket in (few, many):
        await socket.until(lambda s=socket: s.of("availability"))  # type: ignore[misc]
    assert len(few.of("availability")[0]["report"]["players"]) == 3
    assert len(many.of("availability")[0]["report"]["players"]) == 40
    assert room.service.simulations == 1


async def test_a_connected_client_keeps_the_draft_followed() -> None:
    room = Room(idle_seconds=10.0)
    try:
        socket = room.connect({})
        await socket.until(lambda: socket.of("live"))
        for _ in range(5):
            await asyncio.sleep(2 * QUICK.tick_seconds)
            await room.world.advance(8.0)  # nearly the idle time, again and again
        assert room.world.hub.following == 1
        assert socket.closed is None
        socket.leave()
        await room.quiet()
        await room.world.advance(11.0)
        assert room.world.hub.following == 0  # nobody is connected: it goes
    finally:
        await room.close()


# -------------------------------------------------------------------- the hello


@pytest.mark.parametrize(
    "hello",
    [
        "not json",
        "[]",
        '{"slot": 0}',
        '{"slot": 65}',
        '{"slot": "three"}',
        '{"top": 0}',
        '{"top": 5000}',
        '{"draft": "d2"}',  # nothing but the three fields
        json.dumps({"token": "x" * 600}),
        json.dumps({"slot": 1, "token": " " * 3000}),  # too big to read at all
        b"\x00\x01",
    ],
)
async def test_a_first_message_that_is_not_a_hello_ends_the_connection(
    room: Room, hello: str | bytes
) -> None:
    socket = FakeSocket()
    socket.say(hello)
    task = asyncio.create_task(room.channels.serve(socket, "d1", "c1"))
    room.running.append(task)
    code, reason = await room.over(socket)
    assert code == BAD_HELLO
    assert "hello" in reason
    assert socket.sent == []
    assert room.world.made == 0  # no draft is followed for it
    await room.quiet()


async def test_a_client_that_says_nothing_is_not_kept(room: Room) -> None:
    socket = FakeSocket()
    room.running.append(asyncio.create_task(room.channels.serve(socket, "d1", "c1")))
    assert await room.over(socket) == (NO_HELLO, "no hello in time")
    assert socket.sent == []
    await room.quiet()


async def test_a_client_that_leaves_before_its_hello_is_forgotten(room: Room) -> None:
    socket = FakeSocket()
    socket.leave()
    room.running.append(asyncio.create_task(room.channels.serve(socket, "d1", "c1")))
    await room.quiet()
    assert socket.closed is None
    assert socket.sent == []


async def test_a_connection_that_drops_at_any_point_is_just_over(room: Room) -> None:
    during_handshake = FakeSocket({"slot": 1})
    during_handshake.broken.add("accept")
    await room.channels.serve(during_handshake, "d1", "c1")
    assert not during_handshake.accepted

    before_hello = FakeSocket({"slot": 1})
    before_hello.broken.add("receive")
    await room.channels.serve(before_hello, "d1", "c1")
    assert room.world.made == 0

    later = room.connect()
    await later.until(lambda: later.of("availability"))
    later.broken.add("receive")
    later.say("anything")  # the read fails instead of returning
    await room.quiet()
    for socket in (during_handshake, before_hello, later):
        assert socket.closed is None


async def test_the_token_is_checked_before_anything_is_followed() -> None:
    room = Room(token="s3cret-token")
    try:
        for hello in ({"slot": 1}, {"slot": 1, "token": "wrong"}, {"token": ""}):
            socket = room.connect(hello)
            assert await room.over(socket) == (UNAUTHORIZED, "Missing or wrong API token.")
            assert socket.sent == []
        assert room.world.made == 0
        allowed = room.connect({"slot": 1, "token": "s3cret-token"})
        await allowed.until(lambda: allowed.of("availability"))
        assert "s3cret-token" not in json.dumps(allowed.sent)
    finally:
        await room.close()


async def test_a_closed_api_closes_the_channel_too(room: Room) -> None:
    channels = LiveChannels(
        room.world.hub, room.service, lambda _token, _address: (503, "The API is closed."), QUICK
    )
    socket = FakeSocket({"slot": 1})
    await channels.serve(socket, "d1", "c1")
    assert socket.closed == (UNAVAILABLE, "The API is closed.")


# ------------------------------------------------------- drafts, teams, the feed


async def test_a_draft_that_does_not_exist_or_cannot_be_read_says_so(room: Room) -> None:
    room.world.auto_catch_up = None
    missing = room.connect(draft_id="404")
    await opened(room, "404")
    room.world.source("404").send(NotFoundError("draft 404 not found"))
    assert await room.over(missing) == (NOT_FOUND, "draft 404 not found")
    down = room.connect(draft_id="503")
    await opened(room, "503")
    room.world.source("503").send(PlatformUnavailableError("Sleeper is not answering"))
    assert await room.over(down) == (UNAVAILABLE, "Sleeper is not answering")
    await room.quiet()


async def test_a_draft_whose_first_read_never_finishes_says_so() -> None:
    room = Room(ready_timeout_seconds=0.05)
    room.world.auto_catch_up = None
    try:
        slow = room.connect(draft_id="slow")
        code, reason = await room.over(slow)
        assert (code, "still being read" in reason) == (UNAVAILABLE, True)
        await room.quiet()
    finally:
        await room.close()


async def test_a_team_that_is_not_on_the_board_is_refused(room: Room) -> None:
    socket = room.connect({"slot": 3})  # the draft has two teams
    assert await room.over(socket) == (NOT_FOUND, "no team in slot 3 of this draft")
    assert socket.sent == []
    await room.quiet()


async def test_the_final_board_is_sent_and_the_connection_ends(room: Room) -> None:
    socket = room.connect()
    await socket.until(lambda: socket.of("availability"))
    source = room.world.source("d1")
    source.send(StatusChanged(previous=DraftStatus.DRAFTING, current=DraftStatus.COMPLETE))
    source.finish()
    assert await room.over(socket) == (DRAFT_OVER, "the draft is over")
    last = socket.of("live")[-1]
    assert (last["feed"], last["snapshot"]["status"]) == ("finished", "complete")
    await room.quiet()
    # Someone connecting afterwards gets the final board and the same goodbye.
    late = room.connect({})
    assert await room.over(late) == (DRAFT_OVER, "the draft is over")
    assert [message["feed"] for message in late.sent] == ["finished"]


async def test_drafts_under_way_counts_each_followed_running_draft_once(room: Room) -> None:
    # What /healthz tells a deploy, which waits for none (a restart mid-draft cuts
    # every follower off).
    assert room.channels.drafts_under_way() == 0
    first, second = room.connect(), room.connect({"slot": 2}, client="c2")
    for socket in (first, second):
        await socket.until(lambda s=socket: s.of("live"))  # type: ignore[misc]
    assert first.of("live")[0]["snapshot"]["status"] == "drafting"
    assert room.channels.drafts_under_way() == 1  # one draft, two followers
    source = room.world.source("d1")
    source.send(StatusChanged(previous=DraftStatus.DRAFTING, current=DraftStatus.PAUSED))
    await first.until(lambda: first.of("live")[-1]["snapshot"]["status"] == "paused")
    assert room.channels.drafts_under_way() == 1  # paused is still mid-draft
    first.leave()
    second.leave()
    await room.quiet()
    assert room.channels.drafts_under_way() == 0


async def test_a_finished_draft_is_no_longer_under_way(room: Room) -> None:
    socket = room.connect()
    await socket.until(lambda: socket.of("live"))
    source = room.world.source("d1")
    source.send(StatusChanged(previous=DraftStatus.DRAFTING, current=DraftStatus.COMPLETE))
    await socket.until(lambda: socket.of("live")[-1]["snapshot"]["status"] == "complete")
    assert room.channels.drafts_under_way() == 0


async def test_when_the_feed_stops_the_last_board_stays_and_a_new_feed_is_picked_up() -> None:
    room = Room(retry_seconds=10.0)
    try:
        socket = room.connect()
        await socket.until(lambda: socket.of("availability"))
        first = room.world.source("d1")
        first.send(first.pick(1))
        await socket.until(lambda: len(socket.of("live")) == 2)
        first.send(PlatformUnavailableError("gave up on Sleeper"))
        await socket.until(lambda: socket.of("live")[-1]["feed"] == "stopped")
        stopped = socket.of("live")[-1]
        assert stopped["feedError"] == "gave up on Sleeper"
        assert stopped["snapshot"]["picksMade"] == 1  # the last board it saw
        sent = len(socket.sent)
        await asyncio.sleep(2 * QUICK.reopen_seconds)
        assert room.world.made == 1  # the hub isn't ready to try again yet
        assert socket.closed is None

        await room.world.advance(11.0)  # now it is: the next look starts a new feed
        await socket.until(lambda: socket.of("live")[-1]["feed"] == "following")
        assert room.world.made == 2
        fresh = socket.of("live")[-1]
        assert fresh["snapshot"]["picksMade"] == 0  # the new feed's own board
        await socket.until(lambda: len(socket.of("availability")) > 1)
        assert len(socket.sent) > sent
        second = room.world.source("d1")
        second.send(second.pick(1))
        await socket.until(lambda: socket.of("live")[-1]["snapshot"]["picksMade"] == 1)
    finally:
        await room.close()


async def test_predictions_asked_of_a_feed_that_stopped_are_asked_of_the_new_one() -> None:
    room = Room(retry_seconds=10.0)
    try:
        room.workshop.hold()
        socket = room.connect()
        await room.workshop.wait_started()  # its first predictions are being worked out
        room.world.source("d1").send(PlatformUnavailableError("gave up on Sleeper"))
        await socket.until(lambda: socket.of("live")[-1]["feed"] == "stopped")
        await room.world.advance(11.0)
        await socket.until(lambda: socket.of("live")[-1]["feed"] == "following")
        assert socket.of("availability") == []
        room.workshop.gate.set()
        await socket.until(lambda: socket.of("availability"))
        assert socket.closed is None
    finally:
        await room.close()


async def test_a_new_feed_that_fails_too_leaves_the_last_board_until_the_tries_run_out() -> None:
    room = Room(retry_seconds=10.0)
    try:
        socket = room.connect({})
        await socket.until(lambda: socket.of("live"))
        room.world.source("d1").send(PlatformUnavailableError("gave up on Sleeper"))
        await socket.until(lambda: socket.of("live")[-1]["feed"] == "stopped")
        room.world.auto_catch_up = None  # from now on, a new feed never gets a board
        for _ in range(QUICK.max_reopens + 2):
            await room.world.advance(11.0)
            await settle()
            if room.world.source("d1").streams and not room.world.source("d1").closed:
                room.world.source("d1").send(PlatformUnavailableError("still down"))
            await asyncio.sleep(2 * QUICK.reopen_seconds)
        assert await room.over(socket) == (UNAVAILABLE, "the draft can't be read right now")
        assert [message["feed"] for message in socket.sent] == ["following", "stopped"]
        assert room.world.made > 1  # it did try
        await room.quiet()
    finally:
        await room.close()


async def test_a_feed_that_stays_down_ends_the_connection_after_a_few_tries() -> None:
    room = Room(retry_seconds=1e9)  # the hub never tries again
    try:
        socket = room.connect({})
        await socket.until(lambda: socket.of("live"))
        room.world.source("d1").send(PlatformUnavailableError("gave up on Sleeper"))
        assert await room.over(socket) == (UNAVAILABLE, "the draft can't be read right now")
        assert [message["feed"] for message in socket.sent] == ["following", "stopped"]
        await room.quiet()
    finally:
        await room.close()


# ------------------------------------------------------------------ predictions


async def test_a_draft_that_cannot_be_predicted_says_why_once(room: Room) -> None:
    room.workshop.error = PredictionUnavailableError("dynasty drafts are not predicted yet")
    socket = room.connect()
    await socket.until(lambda: socket.of("unavailable"))
    await asyncio.sleep(5 * QUICK.tick_seconds)
    assert socket.of("unavailable") == [
        {"type": "unavailable", "detail": "dynasty drafts are not predicted yet"}
    ]
    assert room.workshop.calls == 1  # asked once, not on every look
    # The board still comes, and when the reason goes away so do the refusals.
    room.workshop.error = None
    source = room.world.source("d1")
    source.send(source.pick(1))
    await socket.until(lambda: socket.of("availability"))
    assert len(socket.of("live")) == 2
    assert len(socket.of("unavailable")) == 1


async def test_a_server_without_models_says_so_once_and_sends_the_board() -> None:
    room = Room(models=False)
    try:
        socket = room.connect()
        await socket.until(lambda: socket.of("unavailable"))
        source = room.world.source("d1")
        source.send(source.pick(1))
        await socket.until(lambda: len(socket.of("live")) == 2)
        await asyncio.sleep(3 * QUICK.tick_seconds)
        assert socket.of("unavailable") == [
            {"type": "unavailable", "detail": "predictions are not set up on this server"}
        ]
    finally:
        await room.close()


async def test_predictions_that_are_not_ready_are_asked_for_again() -> None:
    room = Room(predict=PredictionLimits(runs=100, workers=1, timeout_seconds=0.03))
    try:
        room.workshop.hold()
        socket = room.connect()
        await socket.until(lambda: socket.of("live"))
        await room.workshop.wait_started()
        await asyncio.sleep(0.15)  # several "not ready yet" answers
        assert socket.of("availability") == []
        assert socket.closed is None
        room.workshop.gate.set()
        await socket.until(lambda: socket.of("availability"))
        assert room.service.simulations == 1  # it joined the one that was running
    finally:
        await room.close()


async def test_a_report_for_a_board_that_has_moved_on_is_not_sent(room: Room) -> None:
    room.workshop.hold()
    socket = room.connect()
    await room.workshop.wait_started()
    source = room.world.source("d1")
    source.send(source.pick(1))  # while the first simulation is still running
    await socket.until(lambda: len(socket.of("live")) == 2)
    room.workshop.gate.set()
    await socket.until(lambda: socket.of("availability"))
    assert versions(socket, "availability") == [versions(socket)[-1]]


async def test_a_board_that_moves_on_is_asked_about_without_waiting_for_the_old_report() -> None:
    # The first simulation is held up far longer than the test waits: the report for
    # the new board must be asked for at once, not once the old one is given up on.
    room = Room(predict=PredictionLimits(runs=100, workers=2, timeout_seconds=20.0))
    try:
        room.workshop.hold()
        asked: list[int] = []
        again = asyncio.Event()
        availability = room.service.availability

        async def counted(session: DraftSession, manager_id: str, **kwargs: Any) -> Any:
            asked.append(session.engine.version)
            if len(asked) >= 2:
                again.set()
            return await availability(session, manager_id, **kwargs)

        room.service.availability = counted  # type: ignore[method-assign]
        socket = room.connect()
        await room.workshop.wait_started()
        source = room.world.source("d1")
        source.send(source.pick(1))  # while the first simulation is still held up
        await asyncio.wait_for(again.wait(), 4.0)
        assert asked[-1] > asked[0]
        room.workshop.gate.set()
        await socket.until(lambda: socket.of("availability"))
        assert versions(socket, "availability") == [versions(socket)[-1]]
    finally:
        await room.close()


async def test_new_predictions_are_pushed_when_the_past_drafts_are_in() -> None:
    past = Past()
    past.gate.clear()
    room = Room(past=past)
    try:
        socket = room.connect({"slot": 2})
        await socket.until(lambda: socket.of("availability"))
        early = socket.of("availability")[0]["report"]
        assert early["history"]["notes"] == ["past drafts are still being read"]
        past.gate.set()
        await socket.until(lambda: len(socket.of("availability")) == 2)
        late = socket.of("availability")[1]["report"]
        # No pick was made: the same board, better predictions.
        assert late["engineVersion"] == early["engineVersion"]
        assert late["history"]["draftsUsed"] == 1
        assert len(socket.of("live")) == 1
    finally:
        await room.close()


async def test_a_team_that_has_gone_from_the_draft_ends_the_predictions(room: Room) -> None:
    class NoSuchTeam:
        calls = 0

        async def availability(self, *_args: object, **_kwargs: object) -> object:
            self.calls += 1
            raise KeyError("m1")

    gone = NoSuchTeam()
    channels = LiveChannels(
        room.world.hub,
        cast(PredictionService, gone),
        lambda _token, address: Caller(address),
        QUICK,
    )
    socket = FakeSocket({"slot": 1})
    task = asyncio.create_task(channels.serve(socket, "d1", "c1"))
    try:
        await socket.until(lambda: socket.of("unavailable"))
        await asyncio.sleep(3 * QUICK.tick_seconds)
        assert socket.of("unavailable") == [
            {"type": "unavailable", "detail": "this team is not in the draft any more"}
        ]
        assert gone.calls == 1
    finally:
        socket.leave()
        await asyncio.wait_for(task, 2.0)


# ----------------------------------------------------------------------- limits


@pytest.mark.parametrize(
    "said",
    [
        '{"slot": 2}',
        '{"kind": "pickSeen", "pick": 3}',  # a hint carries nothing
        '{"kind": "pickseen"}',
        '["pickSeen"]',
        "pickSeen",
        '{"kind": "pickSeen"' + " " * 64 + "}",  # longer than any hint
        b'{"kind": "pickSeen"}',  # a hint is text
    ],
)
async def test_after_the_hello_a_client_may_only_send_pick_hints(
    room: Room, said: str | bytes
) -> None:
    socket = room.connect()
    await socket.until(lambda: socket.of("availability"))
    socket.say(said)
    assert await room.over(socket) == (SPOKE, "this channel only takes pick hints")
    assert room.world.source("d1").hints == 0
    await room.quiet()


async def test_a_hidden_page_is_not_on_the_screen(room: Room) -> None:
    here = room.channels.on_screen
    socket = room.connect()
    await socket.until(lambda: socket.of("availability"))
    assert here("c1", "d1")
    assert not here("c2", "d1")
    assert not here("c1", "d2")
    socket.say('{"kind": "hidden"}')
    await socket.until(lambda: not here("c1", "d1"), "the page stayed on the screen")
    other = room.connect()  # a second page of the same person
    await other.until(lambda: other.of("availability"))
    assert here("c1", "d1")
    other.leave()
    await socket.until(lambda: not here("c1", "d1"))
    socket.say('{"kind":"shown"}')
    await socket.until(lambda: here("c1", "d1"))
    assert socket.closed is None
    assert room.world.source("d1").hints == 0
    socket.leave()
    await room.quiet()
    assert not here("c1", "d1")


@pytest.mark.parametrize(
    ("origin", "counts"),
    [
        ("https://handcuff.example", True),
        ("chrome-extension://abc", False),
        ("moz-extension://abc", False),
    ],
)
async def test_the_extensions_panel_is_not_a_page_on_the_screen(
    room: Room, origin: str, counts: bool
) -> None:
    socket = FakeSocket({"slot": 1})
    socket.headers = {"origin": origin}  # type: ignore[attr-defined]
    room.running.append(asyncio.create_task(room.channels.serve(socket, "d1", "c1")))
    await socket.until(lambda: socket.of("availability"))
    assert room.channels.on_screen("c1", "d1") is counts
    socket.leave()
    await room.quiet()


@pytest.mark.parametrize("hint", [PICK_SEEN, '{ "kind" : "pickSeen" }\n'])
async def test_a_pick_hint_tells_the_feed_to_look_now(room: Room, hint: str) -> None:
    socket = room.connect()
    await socket.until(lambda: socket.of("availability"))
    socket.say(hint)
    source = room.world.source("d1")
    await socket.until(lambda: source.hints == 1, "the hint never reached the feed")
    assert socket.closed is None
    # The hint changes nothing by itself: the board still comes only from the feed.
    source.send(source.pick(1))
    await socket.until(lambda: len(socket.of("live")) == 2)
    socket.leave()
    await room.quiet()


async def test_pick_hints_are_paced_and_a_flood_is_disconnected(room: Room) -> None:
    clock = [0.0]
    room.channels.monotonic = lambda: clock[0]
    socket = room.connect()
    await socket.until(lambda: socket.of("availability"))
    source = room.world.source("d1")
    for _ in range(10):
        socket.say(PICK_SEEN)
    await socket.until(lambda: socket.inbox.empty())
    await settle()
    assert source.hints == HINT_BURST  # the rest of the burst is ignored
    clock[0] += 2.0  # two seconds later: two more
    for _ in range(3):
        socket.say(PICK_SEEN)
    await socket.until(lambda: socket.inbox.empty())
    await settle()
    assert source.hints == HINT_BURST + 2
    assert socket.closed is None
    for _ in range(MAX_IGNORED_HINTS):
        socket.say(PICK_SEEN)
    assert await room.over(socket) == (SPOKE, "this channel only takes pick hints")
    assert source.hints == HINT_BURST + 2
    await room.quiet()


@pytest.mark.parametrize(
    ("text", "hint"),
    [
        (PICK_SEEN, True),
        ('{"kind":"pickSeen"}', True),
        ('{"kind": "pickSeen", "kind": "pickSeen"}', True),
        ('{"kind": "pickSeen", "x": 1}', False),
        ('{"kind": 1}', False),
        ("{", False),
        ("", False),
        (None, False),
        (b'{"kind":"pickSeen"}', False),
        ('"pickSeen"', False),
    ],
)
def test_what_counts_as_a_pick_hint(text: object, hint: bool) -> None:
    assert is_pick_seen(text) is hint


async def test_a_client_that_leaves_takes_everything_of_its_own_with_it(room: Room) -> None:
    room.workshop.hold()
    socket = room.connect()
    await room.workshop.wait_started()
    socket.leave()  # while its predictions are being worked out
    await room.quiet()
    assert socket.closed is None  # it left; nothing to close
    room.workshop.gate.set()
    await settle()
    assert room.service.pending <= 1  # at most the simulation that had a worker


@pytest.mark.parametrize("hello", [{}, {"slot": 1}])
@pytest.mark.parametrize("turns", [0, 1, 2, 3])
async def test_a_connection_cancelled_twice_ends_with_the_cancellers_own_message(
    room: Room, hello: dict[str, int], turns: int
) -> None:
    # The web server cancels a connection's task when the client is gone, and keeps
    # cancelling until it is over; it knows its own cancellation by the message. A
    # second cancellation that arrives while the connection is stopping its tasks
    # (one turn of the loop after the first) used to come out without the message, so
    # the server took the connection for one that had been cancelled by someone else.
    socket = room.connect(hello)
    await socket.until(lambda: socket.of("availability" if hello else "live"))
    (task,) = room.running
    task.cancel("first")
    for _ in range(turns):
        await asyncio.sleep(0)
    task.cancel("again")
    with pytest.raises(asyncio.CancelledError) as caught:
        async with asyncio.timeout(2.0):
            await task
    assert caught.value.args in {("first",), ("again",)}  # never a nameless one
    if turns == 1:
        assert caught.value.args == ("again",)  # the one that came during the stopping
    await settle()
    assert len(room.channels) == 0
    assert not [t for t in asyncio.all_tasks() if t.get_name().startswith("channel-")]


async def test_only_so_many_connections_in_all_and_per_client() -> None:
    limits = ChannelLimits(max_connections=3, per_client=2, tick_seconds=0.03)
    room = Room(limits=limits)
    try:
        mine = [room.connect({}, client="me") for _ in range(2)]
        for socket in mine:
            await socket.until(lambda s=socket: s.of("live"))  # type: ignore[misc]
        third = room.connect({}, client="me")
        assert await room.over(third) == (TOO_MANY, "too many connections")
        assert third.sent == []
        other = room.connect({}, client="you")
        await other.until(lambda: other.of("live"))
        full = room.connect({}, client="them")
        assert await room.over(full) == (TOO_MANY, "too many connections")
        assert (len(room.channels), room.channels.connections_of("me")) == (3, 2)

        mine[0].leave()  # a place is given back when its connection ends
        await mine[0].until(lambda: room.channels.connections_of("me") == 1)
        again = room.connect({}, client="me")
        await again.until(lambda: again.of("live"))
        assert room.channels.connections_of("them") == 0
    finally:
        await room.close()


def silent(room: Room, client: str) -> FakeSocket:
    """A connection that has not said hello yet."""
    socket = FakeSocket()
    room.running.append(asyncio.create_task(room.channels.serve(socket, "d1", client)))
    return socket


async def test_waiting_connections_are_counted_apart() -> None:
    limits = ChannelLimits(
        max_connections=3, per_client=20, max_waiting=40, hello_seconds=30.0, tick_seconds=0.03
    )
    room = Room(limits=limits)
    try:
        quiet = [silent(room, f"10.0.0.{n}") for n in range(30)]  # more than max_connections
        await settle()
        person = room.connect({}, client="9.9.9.9")
        await person.until(lambda: person.of("live"))
        assert all(socket.closed is None for socket in quiet)
        assert room.channels.connections_of("9.9.9.9") == 1
    finally:
        await room.close()


async def test_the_waiting_limit_is_kept_by_address() -> None:
    limits = ChannelLimits(
        max_connections=5, per_client=20, max_waiting=6, hello_seconds=30.0, tick_seconds=0.03
    )
    room = Room(limits=limits)
    try:
        first = silent(room, "1.1.1.1")
        await settle()
        many = [silent(room, "6.6.6.6") for _ in range(8)]
        await settle()
        assert first.closed is None
        dropped = [socket for socket in many if socket.closed is not None]
        assert dropped
        assert all(s.closed == (TOO_MANY, "too many connections") for s in dropped)
        assert len(room.channels._waiting) <= limits.max_waiting
        person = room.connect({}, client="2.2.2.2")
        await person.until(lambda: person.of("live"))
    finally:
        await room.close()


async def test_the_waiting_limit_leaves_signed_in_connections() -> None:
    limits = ChannelLimits(
        max_connections=5, per_client=20, max_waiting=3, hello_seconds=30.0, tick_seconds=0.03
    )
    room = Room(limits=limits)
    try:
        mine = [room.connect({}, client=f"3.3.3.{n}") for n in range(2)]
        for socket in mine:
            await socket.until(lambda s=socket: s.of("live"))  # type: ignore[misc]
        many = [silent(room, "6.6.6.6") for _ in range(10)]
        await settle()
        assert all(socket.closed is None for socket in mine)
        assert sum(socket.closed is not None for socket in many) >= 7
    finally:
        await room.close()


async def test_the_limit_on_signed_in_connections() -> None:
    limits = ChannelLimits(
        max_connections=2, per_client=20, max_waiting=50, hello_seconds=30.0, tick_seconds=0.03
    )
    room = Room(limits=limits)
    try:
        people = [room.connect({}, client=f"4.4.4.{n}") for n in range(2)]
        for socket in people:
            await socket.until(lambda s=socket: s.of("live"))  # type: ignore[misc]
        quiet = [silent(room, f"7.7.7.{n}") for n in range(10)]
        third = room.connect({}, client="5.5.5.5")
        assert await room.over(third) == (TOO_MANY, "too many connections")
        assert all(socket.closed is None for socket in people + quiet)
        people[0].leave()
        await people[0].until(lambda: room.channels.connections_of("4.4.4.0") == 0)
        again = room.connect({}, client="5.5.5.5")
        await again.until(lambda: again.of("live"))
    finally:
        await room.close()


async def test_a_client_over_its_request_limit_is_turned_away(room: Room) -> None:
    socket = room.connect(limited=True)
    code, reason = await room.over(socket)
    assert (code, reason) == (TOO_MANY, "too many requests; try again in a minute")
    assert room.world.made == 0
    await room.quiet()


async def test_a_client_that_stops_reading_is_dropped() -> None:
    room = Room(limits=ChannelLimits(send_seconds=0.05, tick_seconds=0.03))
    try:
        socket = room.connect({})
        await socket.until(lambda: socket.of("live"))
        socket.reads = False
        source = room.world.source("d1")
        source.send(source.pick(1))
        await room.quiet()  # nothing is left holding the board for it
        assert len(socket.sent) == 1
    finally:
        await room.close()


async def test_a_quiet_connection_hears_a_beat_so_the_client_can_tell_it_is_alive() -> None:
    # A dead network says nothing to a browser; the client counts the silence instead.
    # The tick is long here: the beat must come on its own time, not the tick's.
    room = Room(limits=replace(QUICK, tick_seconds=3600.0, beat_seconds=0.05))
    try:
        socket = room.connect({})
        await socket.until(lambda: socket.of("live"))
        (board,) = socket.of("live")
        assert board["beatSeconds"] == 0.05  # how long the client may wait for a word
        await socket.until(lambda: len(socket.of("beat")) >= 3, "no beats")
        assert socket.of("beat")[0] == {"type": "beat"}
        assert socket.closed is None
    finally:
        await room.close()


async def test_every_board_says_when_it_was_sent_not_when_it_was_built(room: Room) -> None:
    # A device with a wrong clock counts the pick down from this (#1216). The board's text
    # is built once and shared, so the time is put on as it goes out.
    before = datetime.now(UTC)
    first = room.connect()
    await first.until(lambda: first.of("live"))
    await asyncio.sleep(0.05)
    later = room.connect()
    await later.until(lambda: later.of("live"))
    early, late = (datetime.fromisoformat(s.of("live")[0]["sentAt"]) for s in (first, later))
    assert before - timedelta(seconds=1) <= early < late <= datetime.now(UTC)
    assert room.channels.frames_built == 1


async def test_a_connection_with_news_sends_no_beat_meanwhile(room: Room) -> None:
    # The default beat (5 s) is far longer than this test: news alone keeps it quiet.
    assert room.channels.limits.beat_seconds == 5.0
    socket = room.connect()
    await socket.until(lambda: socket.of("availability"))
    source = room.world.source("d1")
    for pick_no in (1, 2):
        source.send(source.pick(pick_no))
        await socket.until(lambda n=pick_no: len(socket.of("live")) > n)  # type: ignore[misc]
    assert socket.of("beat") == []


async def test_beats_to_a_client_that_stopped_reading_drop_it() -> None:
    # Nothing new on the board, yet a client whose network died is still found out: the
    # beat's send times out like any other.
    room = Room(limits=replace(QUICK, tick_seconds=3600.0, beat_seconds=0.05, send_seconds=0.05))
    try:
        socket = room.connect({})
        await socket.until(lambda: socket.of("live"))
        socket.reads = False
        await room.quiet()
    finally:
        await room.close()


async def test_no_connection_lives_for_ever() -> None:
    room = Room(limits=ChannelLimits(max_seconds=0.1, tick_seconds=0.03))
    try:
        socket = room.connect()
        assert await room.over(socket) == (TOO_OLD, "time limit; connect again")
        assert socket.of("live")
        await room.quiet()
    finally:
        await room.close()


async def test_shutdown_tells_everyone_and_turns_newcomers_away(room: Room) -> None:
    sockets = [room.connect({"slot": 1 + n % 2}, client=f"c{n}") for n in range(4)]
    for socket in sockets:
        await socket.until(lambda s=socket: s.of("live"))  # type: ignore[misc]
    await room.channels.close()
    assert [socket.closed for socket in sockets] == [(GOING_DOWN, "the server is going down")] * 4
    await room.quiet()
    late = room.connect()
    assert await room.over(late) == (GOING_DOWN, "the server is going down")
    assert late.sent == []


async def test_a_bug_in_one_connection_closes_that_connection_only(
    room: Room, caplog: pytest.LogCaptureFixture, monkeypatch: pytest.MonkeyPatch
) -> None:
    healthy = room.connect({})
    await healthy.until(lambda: healthy.of("live"))

    async def broken(_draft_id: str, **_: object) -> tuple[DraftSession, object]:
        raise RuntimeError("a bug with account 800000000000000001 in it")

    monkeypatch.setattr(room.world.hub, "engine", broken)
    with caplog.at_level(logging.ERROR):
        socket = room.connect()
        code, reason = await room.over(socket)
    assert (code, reason) == (UNAVAILABLE, "something went wrong; connect again")
    assert "live channel for draft d1 failed (RuntimeError)" in caplog.text
    assert healthy.closed is None
    assert room.channels.connections_of("c1") == 1


async def test_a_long_reason_still_fits_a_close_frame(room: Room) -> None:
    room.world.auto_catch_up = None
    socket = room.connect(draft_id="77")
    await opened(room, "77")
    room.world.source("77").send(NotFoundError("é" * 300))
    code, reason = await room.over(socket)
    assert code == NOT_FOUND
    assert len(reason.encode()) <= 123
    assert reason == "é" * 60


@pytest.mark.parametrize(
    "limits",
    [
        {"max_connections": 0},
        {"per_client": 0},
        {"max_reopens": -1},
        {"max_hello_bytes": 1},
        {"hello_seconds": 0},
        {"send_seconds": 0},
        {"tick_seconds": 0},
        {"beat_seconds": 0},
        {"retry_seconds": 0},
        {"reopen_seconds": 0},
        {"max_seconds": 0},
    ],
)
def test_limits_cannot_be_switched_off(limits: dict[str, float]) -> None:
    with pytest.raises(ValueError, match="must be"):
        ChannelLimits(**limits)  # type: ignore[arg-type]


# ------------------------------------------------------------------ accounts


async def test_an_account_may_hold_only_so_many_channels() -> None:
    room = Room(limits=replace(QUICK, per_account=2))
    try:
        held = [room.connect({"slot": 1, "token": "acct-1"}, client=f"c{n}") for n in range(2)]
        for socket in held:
            await socket.until(partial(socket.of, "availability"))
        assert room.channels.connections_of_account("account:acct-1") == 2
        extra = room.connect({"slot": 1, "token": "acct-1"}, client="c9")
        assert await room.over(extra) == (TOO_MANY, "too many connections for this account")
        other = room.connect({"slot": 1, "token": "acct-2"}, client="c9")
        await other.until(lambda: other.of("availability"))
        for socket in (*held, other):
            socket.leave()
        await room.quiet()
        assert room.channels.connections_of_account("account:acct-1") == 0
    finally:
        await room.close()


async def test_an_account_may_follow_only_so_many_drafts_on_channels() -> None:
    room = Room(drafts=DraftAllowance(1, 300))
    room.world.auto_catch_up = None
    try:
        # A draft that can't be read gives its place back at once.
        missing = room.connect({"token": "acct-1"}, draft_id="404")
        await opened(room, "404")
        room.world.source("404").send(NotFoundError("draft 404 not found"))
        assert await room.over(missing) == (NOT_FOUND, "draft 404 not found")
        room.world.auto_catch_up = 0
        first = room.connect({"slot": 1, "token": "acct-1"})
        await first.until(lambda: first.of("availability"))
        second = room.connect({"slot": 1, "token": "acct-1"}, draft_id="d2")
        code, reason = await room.over(second)
        assert code == TOO_MANY
        assert "limit" in reason
        same = room.connect({"slot": 1, "token": "acct-1"}, client="c2")
        await same.until(lambda: same.of("availability"))  # the same draft is fine
        for socket in (first, same):
            socket.leave()
        await room.quiet()
    finally:
        await room.close()


async def test_a_draft_whose_feed_stopped_frees_its_place_until_it_is_followed_again() -> None:
    allowance = DraftAllowance(1, 300)
    caller = Caller("account:acct-1", ACCOUNT)
    room = Room(drafts=allowance, retry_seconds=10.0)
    try:
        socket = room.connect({"slot": 1, "token": "acct-1"})
        await socket.until(lambda: socket.of("live"))
        assert allowance.following(caller) == 1
        room.world.source("d1").send(PlatformUnavailableError("gave up on Sleeper"))
        await socket.until(lambda: socket.of("live")[-1]["feed"] == "stopped")
        await socket.until(lambda: allowance.following(caller) == 0)  # the panel is still open
        assert socket.closed is None
        assert allowance.use(caller, "d2") is None  # so another draft is let in
        allowance.forget(caller, "d2")
        await room.world.advance(11.0)
        await socket.until(lambda: socket.of("live")[-1]["feed"] == "following")
        await socket.until(lambda: allowance.following(caller) == 1)  # counted again
        socket.leave()
        await room.quiet()
    finally:
        await room.close()


async def test_a_flood_of_wrong_keys_is_told_to_wait(room: Room) -> None:
    channels = LiveChannels(
        room.world.hub, room.service, lambda _t, _a: (429, "Too many wrong keys"), QUICK
    )
    socket = FakeSocket({"slot": 1, "token": "x"})
    await channels.serve(socket, "d1", "c1")
    assert socket.closed == (TOO_MANY, "Too many wrong keys")


async def test_a_key_is_asked_about_once_a_tick_however_often_the_draft_changes() -> None:
    asked = 0

    def still_valid(_caller: Caller) -> bool:
        nonlocal asked
        asked += 1
        return True

    clock = [0.0]
    room = Room(limits=replace(QUICK, tick_seconds=1.0), still_valid=still_valid)
    room.channels.monotonic = lambda: clock[0]
    try:
        session, _engine = await room.world.hub.engine("d1")
        rounds = 0
        waits = session.wait_changed

        def counted() -> Any:
            nonlocal rounds
            rounds += 1
            return waits()

        session.wait_changed = counted  # type: ignore[method-assign]

        def past(count: int) -> Callable[[], bool]:
            return lambda: rounds > count

        socket = room.connect({"slot": 1, "token": "acct-1"})
        await socket.until(partial(socket.of, "availability"))
        for tick in (1, 2, 3):
            clock[0] = tick + 0.5  # more than a tick since the key was last asked about
            for _ in range(5):  # each change takes the connection round its loop
                count = rounds
                session.notify()
                await socket.until(past(count), "a change was missed")
            assert asked == tick
        socket.leave()
        await room.quiet()
    finally:
        await room.close()


async def test_a_key_that_stops_working_ends_its_connection() -> None:
    revoked: set[str] = set()
    room = Room(still_valid=lambda caller: caller.key not in revoked)
    try:
        kept = room.connect({"slot": 1, "token": "acct-1"})
        ended = room.connect({"slot": 1, "token": "acct-2"}, client="c2")
        shared = room.connect({"slot": 1}, client="c3")  # no account: never re-checked
        for socket in (kept, ended, shared):
            await socket.until(partial(socket.of, "availability"))
        revoked.add("account:acct-2")
        assert await room.over(ended) == (UNAUTHORIZED, "this key no longer works")
        await asyncio.sleep(5 * QUICK.tick_seconds)
        assert kept.closed is None
        assert shared.closed is None
        for socket in (kept, shared):
            socket.leave()
        await room.quiet()
    finally:
        await room.close()


async def test_a_feed_let_go_in_the_middle_of_a_draft_is_picked_up_again() -> None:
    # A feed that ends without an error used to be told as "the draft is over" (#1580).
    room = Room(retry_seconds=0.02)
    try:
        socket = room.connect({})
        await socket.until(lambda: socket.of("live"))
        first = room.world.source("d1")
        first.finish()
        await socket.until(lambda: socket.of("live")[-1]["feed"] == "stopped")
        await room.world.advance(1.0)
        await socket.until(lambda: socket.of("live")[-1]["feed"] == "following")
        assert room.world.made == 2
        assert "finished" not in [message["feed"] for message in socket.of("live")]
        assert socket.closed is None
    finally:
        await room.close()
