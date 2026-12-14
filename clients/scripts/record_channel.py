"""Record what the backend's live channel really sends, for the client's contract tests.

Run from ``backend/`` (it uses the backend's own test room: a two-team, three-round
draft with a tiny model, made-up projections and made-up research findings, so there is
no network and no cost):

    uv run python ../clients/scripts/record_channel.py ../clients/tests/fixtures/channel-recorded.json

The players and numbers are made up by the backend's tests. The file is the server's
JSON exactly as a client receives it, which is what the client's parser is tested on.
"""

from __future__ import annotations

import asyncio
import json
import sys
from datetime import UTC, datetime
from pathlib import Path

sys.path.insert(0, str(Path.cwd()))

from ontheclock.domain.enums import DraftStatus  # noqa: E402
from ontheclock.domain.events import AuctionBlock, AuctionBlockChanged, StatusChanged  # noqa: E402
from ontheclock.report.simulate import SimSettings  # noqa: E402
from ontheclock.sessions.report import ReportService  # noqa: E402
from tests.unit.test_channel import FakeSocket  # noqa: E402
from tests.unit.test_channel_advice import HELLO, Advised  # noqa: E402


def _state(socket: FakeSocket) -> list[dict[str, object]] | None:
    """The board, its predictions and its advice on its own odds, once all three are
    in for the latest board; None until then. (Advice can come first on the odds of an
    earlier board, then again on its own: the recording keeps the settled one, so it is
    the same whatever order the server's work finished in.)"""
    boards = socket.of("live")
    if not boards:
        return None
    board = boards[-1]
    version = board["snapshot"]["version"]
    reports = [m for m in socket.of("availability") if m["report"]["engineVersion"] == version]
    advice = [
        m
        for m in socket.of("advice")
        if m["advice"]["engineVersion"] == m["advice"]["oddsEngineVersion"] == version
    ]
    if not reports or not advice:
        return None
    return [board, reports[-1], advice[-1]]


async def record() -> list[dict[str, object]]:
    room = Advised(research=True)
    recorded: list[dict[str, object]] = []
    try:
        socket = room.connect(HELLO)
        await socket.until(lambda: _state(socket) is not None)
        recorded += _state(socket) or []
        source = room.world.source("d1")
        for pick_no in (1, 2):
            source.send(source.pick(pick_no))
            await socket.until(lambda n=pick_no: len(socket.of("live")) == n + 1)
            await socket.until(lambda: _state(socket) is not None)
            recorded += _state(socket) or []
        # Who is up for bids, as the feed of a Sleeper auction says (the test room is a
        # snake draft, but the channel passes on whatever its feed says): a bid, then
        # nobody up once he is sold.
        block = AuctionBlock(
            platform_id="4034",
            player_key="sleeper:4034",
            bid=3,
            bidder_slot=1,
            nominator_slot=2,
            ends_at=datetime(2027, 8, 28, 18, 1, 30, 330089, tzinfo=UTC),
        )
        at = datetime(2027, 8, 28, 18, 0, 41, 507000, tzinfo=UTC)
        source.send(AuctionBlockChanged(block=block, at=at))
        await socket.until(lambda: len(socket.of("block")) == 1)
        source.send(AuctionBlockChanged(block=None, at=at))
        await socket.until(lambda: len(socket.of("block")) == 2)
        recorded += socket.of("block")
    finally:
        await room.close()
    return recorded + await _report()


async def _report() -> list[dict[str, object]]:
    """The draft report the channel sends once the test room's draft is over (a small,
    seeded simulation, so the recording is the same each run)."""
    room = Advised()
    reports = ReportService(room.advice, sim=SimSettings(seasons=200, schedules=20, seed=0))
    room.channels.reports = reports
    try:
        socket = room.connect({**HELLO, "report": True})
        await socket.until(lambda: socket.of("live"))
        source = room.world.source("d1")
        for pick_no in range(1, 7):
            source.send(source.pick(pick_no))
        source.send(StatusChanged(previous=DraftStatus.DRAFTING, current=DraftStatus.COMPLETE))
        source.finish()
        await socket.until(lambda: socket.of("report") or socket.of("reportUnavailable"))
        return socket.of("report") + socket.of("reportUnavailable")
    finally:
        await reports.close()
        await room.close()


def main() -> None:
    out = Path(sys.argv[1])
    messages = asyncio.run(asyncio.wait_for(record(), 60))
    out.write_text(json.dumps(messages, indent=1, sort_keys=True) + "\n", encoding="utf-8")
    print(f"{len(messages)} messages -> {out}")


if __name__ == "__main__":
    main()
