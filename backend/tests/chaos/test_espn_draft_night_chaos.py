"""An ESPN draft night with things going wrong, on a timer.

The ESPN path differs from Sleeper's: the server hears nothing from ESPN itself. The
extension's worker (``EspnRelay``, ``clients/src/extension/espn-relay.ts``) starts a
feed with the league and sends it the draft room's lines; the panel follows that feed
on a channel. So when the server restarts, the feed is gone with it, and the worker
must start a new one with every line so far, and the panel must follow the new feed.

Here the real server runs in its own process; the worker's relay and the panel's
channel client run in Node (``clients/tests/chaos/espn-client.ts``) behind a proxy that
can make the network go dead. A recorded ESPN mock (``tests/fixtures/espn``) is played
into the relay pick by pick, with the room's clock ticking every five seconds as ESPN's
does, while, one after another:

* the server is killed outright (SIGKILL), then restarted as a deploy does (SIGTERM),
  each with picks made while it is down;
* the network goes dead without a word, with a pick made meanwhile, and comes back;
* the room's own socket rejoins past picks never heard, then the server restarts;
* the tab is reloaded: a new page starts again, and the room's INIT replays the board.

After each, the panel must show the true board and fresh advice for it within a time
budget, never advice for a player already taken, and the page must never be told to
reload. Same budgets, timeouts and environment as ``test_draft_night_chaos.py``.
"""

from __future__ import annotations

import contextlib
import json
import shutil
import signal
import subprocess
import threading
import time
from collections.abc import Iterator
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import pytest

from ontheclock.adapters.espn.frames import encode_init
from ontheclock.sanity.espn_scoring import standard_mock_items
from tests.chaos.fake_sleeper import FakeSleeper
from tests.chaos.harness import (
    ADVICE_SECONDS,
    BACK_SECONDS,
    BOARD_SECONDS,
    RECOVER_SECONDS,
    Panel,
    Server,
    board_after,
    client_script,
    is_open,
    write_times,
)
from tests.chaos.proxy import ChaosProxy
from tests.espn_helpers import LINEUP, espn_league, whole_list
from tests.espn_replay import FOLDER, espn_ids, load, snake_team
from tests.replay_helpers import write_models

RECORDING: dict[str, Any] = json.loads(
    (FOLDER / "mock-12-team-ppr-2026-12.json").read_text(encoding="utf-8")
)
TEAMS: int = RECORDING["teams"]
MINE: int = RECORDING["myTeam"]
LEAGUE_ID: int = RECORDING["leagueId"]
TICK_SECONDS = 5.0
"""ESPN's room sends a ``CLOCK`` line this often during a draft."""


def real_picks() -> list[tuple[int, int]]:
    """(team, ESPN player id) for every pick of the recorded mock, in order."""
    picks = [(team, player) for team, _pick, player, _last in RECORDING["initPicks"]]
    for line in RECORDING["lines"]:
        words = line.split()
        if words[0] == "SELECTED":
            picks.append((int(words[1]), int(words[2])))
    return picks


@dataclass
class Room:
    """The ESPN draft room: what it has said, and its clock ticking meanwhile."""

    panel: Panel
    picks: list[tuple[int, int]] = field(default_factory=real_picks)
    made: int = 0
    _ticking: threading.Event = field(default_factory=threading.Event)

    def say(self, lines: list[str]) -> None:
        self.panel.send("lines " + json.dumps(lines))

    def pick(self) -> None:
        """The next real pick, and the next team on the clock."""
        team, player = self.picks[self.made]
        assert team == snake_team(self.made + 1, TEAMS)
        self.made += 1
        self.say([f"SELECTED {team} {player} 1", f"SELECTING {self.on_clock} 30000"])

    @property
    def on_clock(self) -> int:
        return snake_team(self.made + 1, TEAMS)

    def init(self) -> str:
        """The room's INIT on joining: the board so far."""
        blob = encode_init(
            self.picks[: self.made],
            league_id=LEAGUE_ID,
            board_size=TEAMS * RECORDING["rounds"],
            my_team=MINE,
        )
        return f"INIT {blob} {'#' * 2048}"

    def taken(self) -> set[int]:
        return {player for _team, player in self.picks[: self.made]}

    def tick(self) -> None:
        while not self._ticking.wait(TICK_SECONDS):
            with contextlib.suppress(OSError, ValueError):
                self.say([f"CLOCK 6 25000 {self.on_clock}"])

    def __enter__(self) -> Room:
        threading.Thread(target=self.tick, daemon=True).start()
        return self

    def __exit__(self, *_: object) -> None:
        self._ticking.set()


@pytest.fixture
def world(tmp_path: Path) -> Iterator[tuple[Room, Server, ChaosProxy]]:
    script = client_script(tmp_path, "espn-client.mjs")
    rows = load("projections_2026.json")
    models = write_models(tmp_path / "models", rows, adp_key="adp_ppr", season="2026")
    start = tmp_path / "start.json"
    teams = list(range(1, TEAMS + 1))
    league = espn_league(
        teams=teams,
        pick_order=teams,
        lineup=LINEUP,
        scoring=[item.model_dump(by_alias=True) for item in standard_mock_items()],
    )
    start.write_text(
        json.dumps(
            {
                "kind": "espnStart",
                "room": {"leagueId": str(LEAGUE_ID), "season": "2026", "teamId": MINE},
                "league": league,
                "players": load("espn_players.json"),
            }
        ),
        encoding="utf-8",
    )
    with FakeSleeper() as fake:
        fake.set("/players/nfl", whole_list(load("sleeper_players.json")))
        fake.projections["2026"] = rows
        server = Server(f"http://127.0.0.1:{fake.port}", models, tmp_path / "server.log")
        server.start()
        try:
            with ChaosProxy(server.port) as proxy:
                node = shutil.which("node")
                assert node is not None, "Node is needed for the client"
                process = subprocess.Popen(  # noqa: S603
                    [node, str(script), f"http://127.0.0.1:{proxy.port}", str(start)],
                    stdin=subprocess.PIPE,
                    stdout=subprocess.PIPE,
                    text=True,
                )
                panel = Panel(process)
                threading.Thread(target=panel.read, daemon=True).start()
                try:
                    with Room(panel) as room:
                        yield room, server, proxy
                finally:
                    with contextlib.suppress(OSError):
                        panel.send("quit")
                    try:
                        process.wait(5)
                    except subprocess.TimeoutExpired:
                        process.kill()
                        process.wait(5)
                    for pipe in (process.stdin, process.stdout):
                        with contextlib.suppress(OSError):
                            pipe.close()  # type: ignore[union-attr]
        finally:
            server.stop(signal.SIGKILL)
            print(server.tail())


TIMES: list[tuple[str, float, float]] = []
TO_ESPN = espn_ids()


def _fresh(room: Room, mark: int, what: str, board_seconds: float) -> None:
    """The panel shows the board after the room's picks so far, then advice for that
    very board that takes no player already gone. Times both from ``mark``'s moment."""
    panel, n = room.panel, room.made
    since = panel.marked.get(mark, time.monotonic())
    board = panel.first(mark, board_after(n), board_seconds, f"{what}: the board after pick {n}")
    assert len(set(board["players"])) == n, f"{what}: a player shows twice: {board['players']}"

    # The room's other lines (STATE, SELECTING) can bring a newer board with the same
    # picks before the first one is advised on: advice for any of them will do.
    def for_these_picks(e: dict[str, Any]) -> bool:
        if e["ev"] != "message" or e["type"] != "advice":
            return False
        boards = {b["version"] for b in panel.since(mark) if board_after(n)(b)}
        return bool(e["version"] in boards)

    advice = panel.first(
        mark,
        for_these_picks,
        board_seconds + ADVICE_SECONDS,
        f"{what}: advice for the board after pick {n}",
    )
    assert advice["best"] is not None, (what, advice)
    assert TO_ESPN.get(advice["best"]) not in room.taken(), (what, advice)
    TIMES.append((what, board["at"] - since, advice["at"] - since))


def _picks(room: Room, count: int) -> None:
    for _ in range(count):
        room.pick()
        time.sleep(0.3)


@pytest.mark.chaos
@pytest.mark.timeout(600)
def test_an_espn_draft_night_survives_what_can_go_wrong(
    world: tuple[Room, Server, ChaosProxy],
) -> None:
    room, server, proxy = world
    TIMES.clear()
    try:
        _draft_night(room, server, proxy)
    finally:
        write_times("ESPN draft-night chaos: time to the panel", TIMES)


def _draft_night(room: Room, server: Server, proxy: ChaosProxy) -> None:
    panel = room.panel
    # The page starts a feed; the draft is under way; the panel follows the feed.
    mark = panel.mark()
    room.say(["STATE 1", f"SELECTING {room.on_clock} 30000"])
    panel.first(mark, is_open, BACK_SECONDS, "the first connection")
    _fresh(room, mark, "start", BACK_SECONDS)

    mark = panel.mark()
    _picks(room, 20)
    _fresh(room, mark, "picks", BOARD_SECONDS)

    # A crash (SIGKILL) and a deploy (SIGTERM), each with picks made while down: the
    # feed is gone with the old process, so the worker starts a new one with every
    # line, and the panel follows it.
    for how in (signal.SIGKILL, signal.SIGTERM):
        server.stop(how)
        _picks(room, 2)
        time.sleep(3)
        mark = panel.mark()
        server.start()
        _fresh(room, mark, f"after {how.name}", BACK_SECONDS)

    # The network goes dead without a word for longer than a request may take, with a
    # pick made meanwhile; then it comes back just as quietly.
    proxy.stall()
    _picks(room, 1)
    time.sleep(25)
    mark = panel.mark()
    proxy.resume()
    _fresh(room, mark, "after the network returned", RECOVER_SECONDS)

    # The room's own socket drops and rejoins: its INIT is the only word on the picks
    # missed. Then a deploy: the new feed is sent both of the room's INITs at once.
    room.say([room.init()])
    room.made += 3
    mark = panel.mark()
    room.say([room.init(), f"SELECTING {room.on_clock} 30000"])
    _fresh(room, mark, "after the room rejoined", BOARD_SECONDS)
    server.stop(signal.SIGTERM)
    _picks(room, 1)
    mark = panel.mark()
    server.start()
    _fresh(room, mark, "a restart after the room rejoined", BACK_SECONDS)

    # The tab is reloaded: the new page starts again and the room's INIT replays the
    # board, then the draft goes on.
    mark = panel.mark()
    panel.send("reload")
    room.say([room.init(), f"SELECTING {room.on_clock} 30000"])
    _fresh(room, mark, "after a reload", BACK_SECONDS)
    mark = panel.mark()
    _picks(room, 3)
    _fresh(room, mark, "picks after the reload", BOARD_SECONDS)

    # Through all of it the page was never told to give up.
    fatal = [e for e in panel.since(0) if e["ev"] == "capture" and e.get("fatal") is True]
    assert fatal == [], fatal


@pytest.mark.chaos
@pytest.mark.timeout(300)
def test_a_finished_draft_left_open_starts_no_second_feed(
    world: tuple[Room, Server, ChaosProxy],
) -> None:
    room, _server, _proxy = world
    mark = room.panel.mark()
    room.say(["STATE 1", f"SELECTING {room.on_clock} 30000"])
    room.panel.first(mark, is_open, 60, "the first connection")
    for first in range(0, len(room.picks), 24):
        lines = [f"SELECTED {team} {player} 1" for team, player in room.picks[first : first + 24]]
        room.made += len(lines)
        room.say(lines)
        time.sleep(0.6)
    room.say(["STATE 2"])
    # Long enough for nine heartbeats, each of which used to start the draft again.
    time.sleep(95)
    feeds = [
        e for e in room.panel.since(mark) if e["ev"] == "capture" and e.get("kind") == "espnFeed"
    ]
    assert len(feeds) == 1, feeds
