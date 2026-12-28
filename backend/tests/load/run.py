"""How many drafts at once can one server follow before the boards fall behind or the
advice gets slow? A load test against a server process of its own, never production.

    uv run python -m tests.load.run --snake 4 --auction 3 --espn 10 [--cpus 0] \\
        [--fed] [--picks 30] [--every 5] [--models DIR] [--sleeper-budget 600] [--out FILE] \\
        [--server-log FILE]

The server runs as on Railway (``tests.chaos.serve``: the same app and uvicorn options),
pinned with ``--cpus`` (Railway's free plan has one), against a fake Sleeper over HTTP.
Each simulated person is their own address (``X-Real-IP``, as Railway's edge sets it),
so per-address limits apply per person, as live:

* ``--snake`` / ``--auction``: Sleeper drafts (copies of the recorded 10-team mock; the
  auctions with prices), one person following each on its channel. With ``--fed`` the
  person's extension also posts each draft's picks to the server (as it does after
  reading them from Sleeper), so the server need not poll: the output then shows the
  server's Sleeper calls per draft and minute (``sleeperCallsPerDraftPerMinute``);
* ``--espn``: ESPN drafts (the recorded 12-team mock), each started and fed by "its
  extension" over HTTP as the real one does, one person following each.

Every draft makes a pick every ``--every`` seconds (starts staggered) for ``--picks``
picks. For each pick: the time from the pick being made (on Sleeper, or sent by the
extension) to the board showing it, and to advice on a board that has it (advice
overtaken by the next pick is answered by the next advice). On the person's own turns also
the time to the final answer (the whole-draft planner's) and how many turns got one.
Also counted: picks
whose board or advice never came, refusals and errors the channel reported, and the
server process's CPU and memory. A table of the results is printed (and written to
``--out`` as JSON). The measured capacity, and how to read it: docs/CAPACITY.md.
"""

from __future__ import annotations

import argparse
import asyncio
import contextlib
import json
import shutil
import signal
import statistics
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any

import httpx
from websockets.asyncio.client import ClientConnection, connect

from ontheclock.adapters.espn.frames import encode_init
from ontheclock.sanity.espn_scoring import standard_mock_items
from tests.chaos.fake_sleeper import FakeSleeper
from tests.chaos.harness import Server
from tests.chaos.test_draft_night_chaos import SCENARIO, as_auction
from tests.conftest import SLEEPER_FIXTURES, load_sleeper
from tests.espn_helpers import LINEUP, espn_league, whole_list
from tests.espn_replay import FOLDER, load, snake_team
from tests.replay_helpers import write_models

ESPN_RECORDING: dict[str, Any] = json.loads(
    (FOLDER / "mock-12-team-ppr-2026-12.json").read_text(encoding="utf-8")
)
ESPN_SLOT = 8
"""The column the person in each ESPN draft follows."""
WAIT_SECONDS = 60.0
"""How long after a pick its board and advice may still come; later counts as never."""


@dataclass
class Pick:
    made_at: float
    board_at: float | None = None
    advice_at: float | None = None
    final_at: float | None = None
    """When the whole-draft planner's answer for it came (``orderedBy: planner``)."""


@dataclass
class Person:
    """One simulated person following one draft on its channel."""

    kind: str
    index: int
    picks: dict[int, Pick] = field(default_factory=dict)
    """Pick number -> when it was made, and when its board and advice came."""
    problems: list[str] = field(default_factory=list)
    connected: bool = False
    advice_messages: int = 0
    busy_messages: int = 0
    """How many times the channel said every place for advice was taken."""
    seat: tuple[int, int] | None = None
    """The slot this person drafts from and the number of teams, in a snake draft."""
    boards: dict[int, int] = field(default_factory=dict)
    """Board version -> picks it held, to match advice to picks."""

    @property
    def address(self) -> str:
        group = {"snake": 1, "auction": 2, "espn": 3}[self.kind]
        return f"10.{group}.{self.index // 250}.{self.index % 250 + 1}"

    def on_the_clock_after(self, made: int) -> bool:
        """Whether this person picks next once ``made`` picks are in: the moment advice
        is needed most."""
        return self.seat is not None and snake_team(made + 1, self.seat[1]) == self.seat[0]

    def heard(self, message: dict[str, Any], now: float) -> None:
        kind = message.get("type")
        if kind == "live":
            made = message["snapshot"]["picksMade"]
            self.boards[message["snapshot"]["version"]] = made
            pick = self.picks.get(made)
            if pick is not None and pick.board_at is None:
                pick.board_at = now
        elif kind == "advice":
            self.advice_messages += 1
            # Advice counts for every pick its board already holds: a pick whose own
            # advice was overtaken by the next pick is answered by the later one.
            made = self.boards.get(message["advice"]["engineVersion"], -1)
            for count, pick in self.picks.items():
                if count <= made and pick.advice_at is None:
                    pick.advice_at = now
            # The final answer is for one board: an older pick's never counts.
            if message["advice"]["advice"].get("orderedBy") == "planner" and made in self.picks:
                self.picks[made].final_at = self.picks[made].final_at or now
        elif kind == "busy":
            self.busy_messages += 1
        elif kind in ("error", "notice", "problem"):
            self.problems.append(json.dumps(message)[:200])


async def follow(person: Person, url: str, hello: dict[str, Any], stop: asyncio.Event) -> None:
    """Hold the channel open, noting what comes; reconnect (once a second) if dropped."""
    while not stop.is_set():
        try:
            async with connect(
                url,
                additional_headers={"X-Real-IP": person.address},
                max_size=2**24,
                open_timeout=20,
            ) as socket:
                await socket.send(json.dumps(hello))
                person.connected = True
                await _listen(person, socket, stop)
        except Exception as error:
            person.problems.append(f"channel: {type(error).__name__}: {str(error)[:120]}")
        if not stop.is_set():
            await asyncio.sleep(1)


async def _listen(person: Person, socket: ClientConnection, stop: asyncio.Event) -> None:
    while not stop.is_set():
        try:
            raw = await asyncio.wait_for(socket.recv(), 1.0)
        except TimeoutError:
            continue
        message = json.loads(raw)
        if message.get("type") == "status" and message.get("state") in ("refused", "busy"):
            person.problems.append(json.dumps(message)[:200])
        person.heard(message, time.monotonic())


# ------------------------------------------------------------------ the drafts


@dataclass
class SleeperDraft:
    fake: FakeSleeper
    person: Person
    draft: dict[str, Any]
    real: list[dict[str, Any]]
    made: int = 0
    http: httpx.AsyncClient | None = None
    """Set when the extension feeds the draft (``--fed``): the picks are posted to the
    server, as the extension does after reading them from Sleeper."""

    @property
    def draft_id(self) -> str:
        return str(self.draft["draft_id"])

    async def feed(self) -> None:
        if self.http is None:
            return
        answer = await self.http.post(
            f"/api/v1/sleeper/drafts/{self.draft_id}/feed",
            json={"picks": self.real[: self.made], "draft": self.draft},
            headers={"X-Real-IP": self.person.address},
        )
        if answer.status_code != 200 or not answer.json().get("taken"):
            self.person.problems.append(f"feed: {answer.status_code} {answer.text[:120]}")

    async def heartbeat(self) -> None:
        """What the extension does while nothing happens: post again every 10 s."""
        while True:
            await asyncio.sleep(10)
            await self.feed()

    def serve(self) -> None:
        self.fake.set(f"/draft/{self.draft_id}/picks", self.real[: self.made])
        if self.draft["type"] == "auction":
            self.draft["last_picked"] = 1_797_000_000_000 + self.made
            self.fake.set(f"/draft/{self.draft_id}", self.draft)

    async def pick(self) -> None:
        self.made += 1
        self.person.picks[self.made] = Pick(time.monotonic())
        self.serve()
        await self.feed()


def sleeper_draft(fake: FakeSleeper, person: Person, made: int = 0) -> SleeperDraft:
    draft = load_sleeper(SCENARIO, "draft")
    picks = load_sleeper(SCENARIO, "picks")
    draft_id = str(1_900_000_000_000_000_000 + person.index * 10 + (person.kind == "auction"))
    draft["draft_id"] = draft_id
    for pick in picks:
        pick["draft_id"] = draft_id
    if person.kind == "auction":
        as_auction(draft, picks)
    out = SleeperDraft(fake, person, draft, picks, made)
    if person.kind == "snake":
        person.seat = (next(iter(draft["draft_order"].values())), draft["settings"]["teams"])
    fake.set(f"/draft/{draft_id}", draft)
    fake.set(f"/draft/{draft_id}/traded_picks", [])
    out.serve()
    return out


def espn_picks() -> list[tuple[int, int]]:
    picks = [(team, player) for team, _pick, player, _last in ESPN_RECORDING["initPicks"]]
    for line in ESPN_RECORDING["lines"]:
        words = line.split()
        if words[0] == "SELECTED":
            picks.append((int(words[1]), int(words[2])))
    return picks


@dataclass
class EspnDraft:
    http: httpx.AsyncClient
    person: Person
    feed: str
    key: str
    picks: list[tuple[int, int]]
    made: int = 0

    async def send(self, lines: list[str]) -> None:
        answer: httpx.Response | None = None
        for _ in range(20):
            try:
                answer = await self.http.post(
                    f"/api/v1/espn/feeds/{self.feed}/frames",
                    json={"writeKey": self.key, "lines": lines},
                    headers={"X-Real-IP": self.person.address},
                )
            except httpx.TransportError:
                # Mostly a kept-alive connection the server closed as it was reused
                # (uvicorn keeps idle ones 5 s): the extension would send again too.
                answer = None
            if answer is not None and answer.status_code != 429:
                break
            await asyncio.sleep(0.5)
        if answer is None or answer.status_code != 200:
            said = "no answer" if answer is None else f"{answer.status_code} {answer.text[:120]}"
            self.person.problems.append(f"frames: {said}")

    async def pick(self) -> None:
        team, player = self.picks[self.made]
        self.made += 1
        self.person.picks[self.made] = Pick(time.monotonic())
        teams = ESPN_RECORDING["teams"]
        await self.send(
            [f"SELECTED {team} {player} 1", f"SELECTING {snake_team(self.made + 1, teams)} 30000"]
        )


async def espn_draft(
    http: httpx.AsyncClient, person: Person, start: dict[str, Any], made: int = 0
) -> EspnDraft:
    answer = await http.post(
        "/api/v1/espn/feeds", json=start, headers={"X-Real-IP": person.address}, timeout=60
    )
    answer.raise_for_status()
    body = answer.json()
    draft = EspnDraft(http, person, body["feedId"], body["writeKey"], espn_picks(), made)
    teams = ESPN_RECORDING["teams"]
    person.seat = (ESPN_SLOT, teams)
    blob = encode_init(
        [],
        league_id=ESPN_RECORDING["leagueId"],
        board_size=ESPN_RECORDING["teams"] * ESPN_RECORDING["rounds"],
        my_team=ESPN_RECORDING["myTeam"],
    )
    earlier = [f"SELECTED {team} {player} 1" for team, player in draft.picks[:made]]
    clock = f"SELECTING {snake_team(made + 1, teams)} 30000"
    await draft.send([f"INIT {blob} {'#' * 2048}", "STATE 1", *earlier, clock])
    return draft


def espn_start() -> dict[str, Any]:
    teams = list(range(1, ESPN_RECORDING["teams"] + 1))
    return {
        "leagueId": str(ESPN_RECORDING["leagueId"]),
        "season": "2026",
        "league": espn_league(
            teams=teams,
            pick_order=teams,
            lineup=LINEUP,
            scoring=[item.model_dump(by_alias=True) for item in standard_mock_items()],
        ),
        "players": load("espn_players.json"),
    }


# ------------------------------------------------------------------ the server


class Usage:
    """The server process's CPU seconds and memory, read from /proc."""

    def __init__(self, pid: int) -> None:
        self.pid = pid
        self.peak_rss_mb = 0.0
        self.samples: list[tuple[float, float]] = []

    def cpu_seconds(self) -> float:
        total = 0.0
        for pid in self._tree():
            with contextlib.suppress(OSError):
                fields = Path(f"/proc/{pid}/stat").read_text().rsplit(")", 1)[1].split()
                total += (int(fields[11]) + int(fields[12])) / 100
        return total

    def rss_mb(self) -> float:
        total = 0.0
        for pid in self._tree():
            with contextlib.suppress(OSError):
                # Pss: pages shared between the server's processes (a fork server's
                # workers) count once between them, as the plan's limit counts them.
                for name, path in (("Pss:", "smaps_rollup"), ("VmRSS:", "status")):
                    lines = Path(f"/proc/{pid}/{path}").read_text().splitlines()
                    kb = [int(ln.split()[1]) for ln in lines if ln.startswith(name)]
                    if kb:
                        total += kb[0] / 1024
                        break
        return total

    def _tree(self) -> list[int]:
        """The server and its worker processes (the prediction pool)."""
        out, todo = [], [self.pid]
        while todo:
            pid = todo.pop()
            out.append(pid)
            with contextlib.suppress(OSError):
                children = Path(f"/proc/{pid}/task/{pid}/children").read_text().split()
                todo.extend(int(c) for c in children)
        return out

    async def watch(self, stop: asyncio.Event) -> None:
        while not stop.is_set():
            now = time.monotonic()
            self.samples.append((now, self.cpu_seconds()))
            self.peak_rss_mb = max(self.peak_rss_mb, self.rss_mb())
            with contextlib.suppress(TimeoutError):
                await asyncio.wait_for(stop.wait(), 1.0)


def models_folder(tmp: Path, given: Path | None, rows: list[dict[str, Any]]) -> Path:
    if given is None:
        return write_models(tmp / "models", rows, adp_key="adp_std", season="2027")
    folder = tmp / "models"
    folder.mkdir()
    for path in given.iterdir():
        if path.suffix == ".json":
            shutil.copy(path, folder / path.name.split("-")[-1])
    return folder


# ------------------------------------------------------------------ one run


async def run(args: argparse.Namespace) -> dict[str, Any]:
    if args.sunday:
        from tests.load.sunday import run_sunday

        return await run_sunday(args)
    with TemporaryDirectory() as tmp_dir, FakeSleeper() as fake:
        tmp = Path(tmp_dir)
        rows = json.loads((SLEEPER_FIXTURES / SCENARIO / "projections_2026.json").read_text())
        fake.projections["2026"] = rows
        fake.set("/players/nfl", whole_list(load("sleeper_players.json")))
        people = args.snake + args.auction + args.espn
        env = {
            "ONTHECLOCK_CLIENT_IP_HEADER": "X-Real-IP",
            "ONTHECLOCK_SLEEPER_CALLS_PER_MINUTE": str(args.sleeper_budget),
            "ONTHECLOCK_MAX_LIVE_DRAFTS": str(min(100, args.snake + args.auction + 1)),
            "ONTHECLOCK_MAX_FED_DRAFTS": str(min(500, max(100, args.snake + args.auction))),
            "ONTHECLOCK_ESPN_MAX_FEEDS": str(max(200, args.espn)),
            "ONTHECLOCK_CHANNEL_CONNECTIONS": str(max(300, 2 * people)),
        }
        env["ONTHECLOCK_ADVICE_WORKERS"] = str(args.advice_workers)
        env["OTC_CHAOS_PREDICTION_WORKERS"] = str(args.prediction_workers)
        # Measuring the server's own limit needs it out of the way (0: no limit); the
        # busy rows set it.
        env["ONTHECLOCK_MAX_ADVISED_DRAFTS"] = str(args.max_advised)
        if args.cpus:
            env["OTC_CHAOS_SERVER_CPUS"] = args.cpus
        server = Server(
            f"http://127.0.0.1:{fake.port}",
            models_folder(tmp, args.models, rows),
            tmp / "server.log",
            env=env,
        )
        server.start()
        assert server.process is not None
        try:
            return await _drive(args, fake, server)
        finally:
            server.stop(signal.SIGKILL)
            if args.server_log is not None:
                shutil.copyfile(tmp / "server.log", args.server_log)
            errors = [ln for ln in server.tail().splitlines() if " ERROR " in ln]
            if errors:
                print("server errors (last):", *errors[-5:], sep="\n  ", file=sys.stderr)


async def _drive(args: argparse.Namespace, fake: FakeSleeper, server: Server) -> dict[str, Any]:
    assert server.process is not None
    base = f"http://127.0.0.1:{server.port}"
    ws = f"ws://127.0.0.1:{server.port}"
    stop = asyncio.Event()
    usage = Usage(server.process.pid)
    people = [Person("snake", i) for i in range(args.snake)]
    people += [Person("auction", i) for i in range(args.auction)]
    people += [Person("espn", i) for i in range(args.espn)]
    tasks = [asyncio.create_task(usage.watch(stop))]
    drafts: list[SleeperDraft | EspnDraft] = []
    async with httpx.AsyncClient(base_url=base, timeout=30) as http:
        start = espn_start()
        for person in people:
            if person.kind == "espn":
                espn = await espn_draft(http, person, start, _stage(args, person.index))
                draft: SleeperDraft | EspnDraft = espn
                url = f"{ws}/api/v1/espn/feeds/{espn.feed}/channel"
                slot = ESPN_SLOT
            else:
                draft = sleeper_draft(fake, person, _stage(args, person.index))
                if args.fed:
                    draft.http = http
                    await draft.feed()  # before the channel names the draft
                    tasks.append(asyncio.create_task(draft.heartbeat()))
                url = f"{ws}/api/v1/sleeper/drafts/{draft.draft_id}/channel"
                slot = next(iter(draft.draft["draft_order"].values()))
            drafts.append(draft)
            hello = {"slot": slot, "top": 50, "advice": True, "adviceTop": 10}
            tasks.append(asyncio.create_task(follow(person, url, hello, stop)))
        await asyncio.sleep(5)  # everyone connected and the first boards read
        cpu_before, started = usage.cpu_seconds(), time.monotonic()
        calls_before = fake.calls
        offsets = [args.every * i / max(1, len(drafts)) for i in range(len(drafts))]
        await asyncio.gather(*(_picks(d, o, args) for d, o in zip(drafts, offsets, strict=True)))
        await asyncio.sleep(args.settle)
        elapsed = time.monotonic() - started
        cpu = (usage.cpu_seconds() - cpu_before) / elapsed
        sleeper = args.snake + args.auction
        calls = (fake.calls - calls_before) / elapsed * 60 / sleeper if sleeper else None
        health = (await http.get("/healthz")).json()
    stop.set()
    for task in tasks:
        task.cancel()
    await asyncio.gather(*tasks, return_exceptions=True)
    return summary(args, people, cpu, usage.peak_rss_mb, health, calls)


def _stage(args: argparse.Namespace, index: int) -> int:
    """How many picks draft number ``index`` has made when the run starts: with
    ``--spread``, any point of its first rounds, so people's own turns come all the time
    as they do on a real evening (all drafts starting together have none for a while)."""
    return (index * 7) % args.spread if args.spread else 0


async def _picks(draft: SleeperDraft | EspnDraft, offset: float, args: argparse.Namespace) -> None:
    await asyncio.sleep(offset)
    for _ in range(args.picks):
        started = time.monotonic()
        await draft.pick()
        await asyncio.sleep(max(0.0, args.every - (time.monotonic() - started)))


def _quantiles(values: list[float]) -> dict[str, float | None]:
    if not values:
        return {"p50": None, "p90": None, "max": None}
    ordered = sorted(values)
    p90 = ordered[min(len(ordered) - 1, int(0.9 * len(ordered)))]
    return {
        "p50": round(statistics.median(ordered), 2),
        "p90": round(p90, 2),
        "max": round(ordered[-1], 2),
    }


def summary(
    args: argparse.Namespace,
    people: list[Person],
    cpu: float,
    rss: float,
    health: dict[str, Any],
    sleeper_calls: float | None = None,
) -> dict[str, Any]:
    out: dict[str, Any] = {
        "drafts": {"snake": args.snake, "auction": args.auction, "espn": args.espn},
        "every": args.every,
        "picks": args.picks,
        "fed": args.fed,
        "sleeperCallsPerDraftPerMinute": None if sleeper_calls is None else round(sleeper_calls, 1),
        "cpuCores": round(cpu, 2),
        "peakMemoryMb": round(rss),
        "health": health.get("health"),
        "alerts": health.get("alerts"),
        "liveDrafts": health.get("liveDrafts"),
        "kinds": {},
    }
    for kind in ("snake", "auction", "espn"):
        group = [p for p in people if p.kind == kind]
        if not group:
            continue
        picks = [pick for p in group for pick in p.picks.values()]
        boards = [p.board_at - p.made_at for p in picks if p.board_at is not None]
        advice = [p.advice_at - p.made_at for p in picks if p.advice_at is not None]
        own = [
            pick for p in group for count, pick in p.picks.items() if p.on_the_clock_after(count)
        ]
        in_time = [p.advice_at - p.made_at for p in own if p.advice_at is not None]
        final = [p.final_at - p.made_at for p in own if p.final_at is not None]
        out["kinds"][kind] = {
            "picks": len(picks),
            "board": _quantiles(boards),
            "advice": _quantiles(advice),
            "ownTurns": len(own),
            "ownTurnAdvice": _quantiles(in_time),
            "ownTurnsOver10s": sum(s > 10 for s in in_time) + len(own) - len(in_time),
            "ownTurnFinals": len(final),
            "ownTurnFinal": _quantiles(final),
            "ownTurnFinalsWithin10s": sum(s <= 10 for s in final),
            "noBoard": sum(p.board_at is None for p in picks),
            "noAdvice": sum(p.advice_at is None for p in picks),
            "adviceMessages": sum(p.advice_messages for p in group),
            "busyMessages": sum(p.busy_messages for p in group),
            "draftsToldBusy": sum(p.busy_messages > 0 for p in group),
            "neverConnected": sum(not p.connected for p in group),
            "problems": sum(len(p.problems) for p in group),
            "someProblems": [x for p in group for x in p.problems][:3],
        }
    return out


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--snake", type=int, default=0)
    parser.add_argument("--auction", type=int, default=0)
    parser.add_argument("--espn", type=int, default=0)
    parser.add_argument(
        "--fed",
        action="store_true",
        help="the Sleeper drafts are fed by the extension (posts of the picks), not only polled",
    )
    parser.add_argument(
        "--sunday",
        type=int,
        default=0,
        metavar="N",
        help="a Sunday in season instead of drafts: N accounts, each with a Sleeper league "
        "of its own, open Lineup then Waivers within --window; half have phone alerts on "
        "(tests/load/sunday.py)",
    )
    parser.add_argument("--window", type=float, default=600.0, help="--sunday: seconds")
    parser.add_argument(
        "--stay",
        type=float,
        default=0.0,
        help="--sunday: seconds each page stays open, reading again every 5 minutes "
        "(every half minute with --live)",
    )
    parser.add_argument(
        "--live",
        action="store_true",
        help="--sunday: the games are on; open pages read at the live pace, a third of the "
        "leagues are ESPN (tests/load/sunday_live.py)",
    )
    parser.add_argument(
        "--visit",
        action="store_true",
        help="--sunday: with the games on, each person opens This week then two or three "
        "other pages picked by weight, and stays on the last (tests/load/sunday_live.py)",
    )
    parser.add_argument(
        "--pace",
        type=float,
        default=0.0,
        help="--sunday: seconds between an open page's reads, in place of the page's own",
    )
    parser.add_argument(
        "--alert-wait",
        type=float,
        default=360.0,
        help="--sunday: seconds after the window to wait for the alert checks",
    )
    parser.add_argument("--picks", type=int, default=30)
    parser.add_argument("--every", type=float, default=5.0)
    parser.add_argument(
        "--spread",
        type=int,
        default=0,
        metavar="P",
        help="start the drafts at different points of their first P picks, not all at pick 1",
    )
    parser.add_argument("--settle", type=float, default=15.0)
    parser.add_argument("--cpus", default="0")
    parser.add_argument(
        "--advice-workers",
        type=int,
        default=0,
        help="advice processes (0: one per CPU the server is pinned to; 1: a thread)",
    )
    parser.add_argument("--prediction-workers", type=int, default=1, help="pick odds threads")
    parser.add_argument(
        "--max-advised",
        type=int,
        default=0,
        help="ONTHECLOCK_MAX_ADVISED_DRAFTS for the server (0: no limit, to measure it)",
    )
    parser.add_argument("--models", type=Path)
    parser.add_argument("--server-log", type=Path, help="keep the server's log here")
    parser.add_argument("--sleeper-budget", type=float, default=600)
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    result = asyncio.run(run(args))
    text = json.dumps(result, indent=1)
    print(text)
    if args.out is not None:
        args.out.write_text(text)
    if args.visit and result["unknownPaths"]:
        sys.exit(f"the stand-in Sleeper has no answer for {result['unknownPaths']}")


if __name__ == "__main__":
    main()
