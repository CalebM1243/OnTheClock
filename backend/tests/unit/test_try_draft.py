"""The try-draft pack (#1184): every path of a four-pick draft, played by the server,
kept on disk with only the listed fields, and made only while the server is quiet."""

from __future__ import annotations

import asyncio
import gzip
import json
import threading
import time
from collections.abc import Awaitable, Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from ontheclock.adapters.sleeper.projections import STAT_ROWS, SleeperStatRow
from ontheclock.practice.drafts import PracticeDrafts
from ontheclock.prediction.live import LivePredictor
from ontheclock.report.simulate import SimSettings
from ontheclock.sessions.advice import AdviceLimits, AdviceService, ProjectionStore
from ontheclock.sessions.predictions import PredictionLimits, PredictionService
from ontheclock.trydraft import build
from ontheclock.trydraft.build import PackBuilder
from ontheclock.trydraft.keeper import PackKeeper, models_fingerprint
from ontheclock.trydraft.pack import (
    BEFORE,
    BOARD_PATHS,
    CURRENT,
    ENDING_PATHS,
    MAX_FILE_BYTES,
    TURNS,
    Board,
    Pack,
    PackStore,
    PackTooBigError,
    shape,
)
from tests.prediction_helpers import POSITION_CYCLE, follower, make_table

QUICK = AdviceLimits(timeout_seconds=30.0)
LISTED = 240
SIM = SimSettings(seasons=40)
SMALL = 2
"""The turns of the tests' pack: 21 drafts, where the live pack's four are 341."""
SMALL_BOARDS, SMALL_ENDINGS = shape(SMALL)
pytestmark = pytest.mark.timeout(600)


def projections(season: str = "2027") -> list[SleeperStatRow]:
    return STAT_ROWS.validate_python(
        [
            {
                "player_id": f"p{n:03d}",
                "player": {
                    "first_name": "Player",
                    "last_name": str(n),
                    "position": POSITION_CYCLE[n % len(POSITION_CYCLE)].value,
                    "team": "KC",
                    "injury_status": "Questionable",
                },
                "stats": {"pts_ppr": 400.0 - n, "pts_std": 300.0 - n, "rec": 40.0,
                          "adp_ppr": float(n + 1), "adp_std": float(n + 1)},
                "company": "madeup",
                "season": season,
                "week": None,
                "updated_at": 1_800_000_000_000,
            }
            for n in range(LISTED)
        ]
    )  # fmt: skip


@dataclass
class Services:
    predictions: PredictionService
    advice: AdviceService


def services(**advice_args: Any) -> Services:
    table = make_table(LISTED, key="2027/ppr")
    predictions = PredictionService(
        lambda _c: LivePredictor(follower(6.0), table, runs=30, max_rounds=None, team_range=None),
        PredictionLimits(runs=30, workers=1),
    )

    async def fetch(season: str) -> list[SleeperStatRow]:
        return projections(season)

    advice = AdviceService(
        ProjectionStore(fetch, QUICK),
        predictions,
        QUICK,
        today=lambda: date(2027, 9, 5),
        **advice_args,
    )
    return Services(predictions, advice)


def builder(made: Services, **args: Any) -> PackBuilder:
    values: dict[str, Any] = {"planner": False, "sim": SIM, "turns": SMALL, **args}
    return PackBuilder(made.predictions, made.advice, **values)


def store_at(folder: Path) -> PackStore:
    return PackStore(folder, turns=SMALL)


@pytest.fixture(scope="module")
def pack() -> Pack:
    return asyncio.run(builder(services()).build(seed=7, models="m1"))


# ------------------------------------------------------------------- the pack


def test_a_pack_has_every_board_and_ending(pack: Pack) -> None:
    assert len(BOARD_PATHS) == 85
    assert len(ENDING_PATHS) == 256
    assert shape(TURNS) == (BOARD_PATHS, ENDING_PATHS)
    assert set(pack.boards) == set(SMALL_BOARDS)
    assert set(pack.endings) == set(SMALL_ENDINGS)
    assert pack.season == "2027"
    assert not pack.stands_in
    assert pack.models == "m1"
    first = pack.boards[""]
    assert (first.pick_no, first.round) == (6, 1)
    assert [p.pick_no for p in first.since] == [1, 2, 3, 4, 5]
    assert first.team == ()


def test_every_choice_leads_on_and_nobody_is_drafted_twice(pack: Pack) -> None:
    for path, board in pack.boards.items():
        ids = [c.player_id for c in board.choices]
        assert len(set(ids)) == 4, path
        gone = {p.name for p in (*board.since, *board.team)}
        assert not gone & {c.name for c in board.choices}
    for path, ending in pack.endings.items():
        picks = pack.kept.picks[path]
        assert len(picks) == len(set(picks)), path
        assert len(ending.passed) == SMALL * 3
        team = [p.name for p in ending.result.team]
        assert len(team) == len(set(team)) == 15
        for turn, digit in enumerate(path):
            assert pack.boards[path[:turn]].choices[int(digit)].player_id in picks


def test_the_later_rounds_fill_a_sensible_roster(pack: Pack) -> None:
    for ending in pack.endings.values():
        positions = [p.position.value for p in ending.result.team if p.position]
        held, later = positions[:SMALL], positions[SMALL:]
        for position, most in (("QB", 2), ("TE", 2)):
            assert later.count(position) <= max(0, most - held.count(position)), positions
        # Whichever of the two was not one of the four choices comes in the last rounds.
        late = [p for p in ("K", "DEF") if p not in held]
        assert [p for p in later if p in ("K", "DEF")] == late == positions[15 - len(late) :]


def test_the_passed_players_say_what_happened(pack: Pack) -> None:
    ending = pack.endings["0" * SMALL]
    boards = [pack.boards["0" * n] for n in range(SMALL)]
    expected = [c.player_id for b in boards for c in b.choices[1:]]
    assert [p.player_id for p in ending.passed] == expected
    mine = [boards[n].pick_no for n in range(SMALL)]
    for n, player in enumerate(ending.passed):
        turn = n // 3
        assert player.chance == boards[turn].choices[n % 3 + 1].stays
        if player.taken_at is not None:
            assert player.taken_at > mine[turn]
            if turn < SMALL - 1:
                assert player.taken_at < mine[turn + 1]


def test_a_practice_draft_with_the_same_seed_and_picks_gives_the_same_room_and_grade(
    pack: Pack,
) -> None:
    async def replay(path: str) -> None:
        made = services()
        room = await builder(made)._room(pack.kept.seed)
        draft = await builder(made)._replay(room, pack.boards, path)
        assert [p.player.platform_id for p in draft.engine.picks] == list(pack.kept.picks[path])
        while not draft.complete:
            await draft.pick(await build._by_adp(draft))
        assert PackBuilder._result(room, draft, SIM) == pack.endings[path].result

    for path in ("00", "12", "33"):
        asyncio.run(replay(path))


def test_the_same_seed_gives_the_same_boards(pack: Pack) -> None:
    async def again() -> Board:
        made = builder(services())
        room = await made._room(pack.kept.seed)
        return made._board(room, await made._replay(room, pack.boards, "2"))

    assert asyncio.run(again()) == pack.boards["2"]


ALLOWED_KEYS = {
    "pickNo", "name", "position", "nflTeam", "playerId", "role", "slot", "depth", "replaces",
    "behindBest", "stays", "nextBest", "round", "roundPick", "since", "team", "openSlots",
    "orderedBy", "choices", "chance", "takenAt", "grade", "winRate", "playoffs", "rank",
    "strengths", "weakSpots", "passed", "result",
}  # fmt: skip


def _keys(value: object) -> set[str]:
    if isinstance(value, dict):
        return set(value) | {k for v in value.values() for k in _keys(v)}
    if isinstance(value, list):
        return {k for v in value for k in _keys(v)}
    return set()


def test_what_a_visitor_gets_holds_only_the_listed_fields(pack: Pack) -> None:
    shown = [b.model_dump(mode="json") for b in pack.boards.values()]
    shown += [e.model_dump(mode="json") for e in pack.endings.values()]
    assert _keys(shown) <= ALLOWED_KEYS
    text = json.dumps(shown).lower()
    for word in ("points", "adp", "injur", "questionable", "finding", "http", "teamvalue", "seed"):
        assert word not in text, word


def test_neither_the_expert_mix_nor_live_news_is_asked() -> None:
    class Refuses:
        def __getattr__(self, name: str) -> object:
            raise AssertionError(f"{name} was called")

    made = services(experts=Refuses(), news=Refuses())

    async def one() -> None:
        maker = builder(made)
        room = await maker._room(1)
        draft = await maker._replay(room, {}, "")
        maker._board(room, draft)

    asyncio.run(one())


def test_the_live_packs_last_turn_is_played() -> None:
    """The small pack stops at two turns: here one path goes through all four."""

    async def one() -> None:
        maker = builder(services(), turns=TURNS)
        room = await maker._room(7)
        boards: dict[str, Board] = {}
        path = "3" * TURNS
        for turn in range(TURNS):
            draft = await maker._replay(room, boards, path[:turn])
            boards[path[:turn]] = maker._board(room, draft)
        draft = await maker._replay(room, boards, path)
        with ThreadPoolExecutor(max_workers=1) as worker:
            ending = await maker._ending(worker, room, boards, path, draft)
        assert len(ending.passed) == TURNS * 3
        assert len({p.name for p in ending.result.team}) == 15

    asyncio.run(one())


def test_a_pack_of_another_length_is_not_taken_for_the_live_one(pack: Pack, tmp_path: Path) -> None:
    store_at(tmp_path).save(pack)
    assert PackStore(tmp_path).current() is None
    with pytest.raises(ValueError, match="missing"):
        Pack.model_validate({**pack.model_dump(), "turns": TURNS})


def test_a_pack_of_the_live_size_fits_the_file(pack: Pack, tmp_path: Path) -> None:
    store_at(tmp_path).save(pack)
    small = (tmp_path / CURRENT).stat().st_size
    drafts = len(SMALL_BOARDS) + len(SMALL_ENDINGS)
    live = len(BOARD_PATHS) + len(ENDING_PATHS)
    # Longer endings (four turns of passed players) still leave a wide margin.
    assert small / drafts * live * 2 < MAX_FILE_BYTES


# ------------------------------------------------------------------- the disk


def test_a_saved_pack_comes_back_and_the_one_before_stays(pack: Pack, tmp_path: Path) -> None:
    store = store_at(tmp_path)
    assert store.current() is None
    assert store.before() is None
    store.save(pack)
    assert store.current() == pack
    assert store.before() is None
    newer = pack.model_copy(update={"id": "0" * 16})
    store.save(newer)
    assert store.current() == newer
    assert store.before() == pack
    assert (tmp_path / CURRENT).stat().st_size < MAX_FILE_BYTES
    assert not list(tmp_path.glob("*.part"))


@pytest.mark.parametrize(
    "damage",
    [
        b"not a pack",
        gzip.compress(b"{}"),
        gzip.compress(b"[1]"),
        gzip.compress(b'{"format": 2}'),
        b"x" * (MAX_FILE_BYTES + 1),
        gzip.compress(b"0" * 50_000_000),
    ],
    ids=["junk", "empty", "list", "format", "big", "bomb"],
)
def test_a_damaged_file_counts_as_no_pack(pack: Pack, tmp_path: Path, damage: bytes) -> None:
    store = store_at(tmp_path)
    (tmp_path / CURRENT).write_bytes(damage)
    assert store.current() is None
    store.save(pack)
    assert store.current() == pack
    assert not (tmp_path / BEFORE).exists()  # the damaged one did not become "before"
    store.save(pack.model_copy(update={"id": "1" * 16}))
    (tmp_path / CURRENT).write_bytes(damage)
    assert store.current() == pack  # the one before stands in


def test_a_cut_off_file_and_a_missing_board_count_as_no_pack(pack: Pack, tmp_path: Path) -> None:
    store = store_at(tmp_path)
    store.save(pack)
    path = tmp_path / CURRENT
    path.write_bytes(path.read_bytes()[:-20])
    assert store.current() is None
    short = pack.model_dump(mode="json")
    del short["boards"]["1"]
    path.write_bytes(gzip.compress(json.dumps(short).encode()))
    assert store.current() is None


def test_a_full_disk_or_a_pack_too_big_leaves_the_last_one(
    pack: Pack, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    store = store_at(tmp_path)
    store.save(pack)

    def full(_fd: int) -> None:
        raise OSError(28, "No space left on device")

    monkeypatch.setattr("os.fsync", full)
    with pytest.raises(OSError, match="No space"):
        store.save(pack.model_copy(update={"id": "2" * 16}))
    assert store.current() == pack
    assert not list(tmp_path.glob("*.part"))
    monkeypatch.undo()
    monkeypatch.setattr("ontheclock.trydraft.pack.MAX_FILE_BYTES", 10)
    with pytest.raises(PackTooBigError):
        store.save(pack)


# ------------------------------------------------------------------- the keeper


class Clock:
    def __init__(self, when: datetime) -> None:
        self.when = when

    def __call__(self) -> datetime:
        return self.when


def keeper(
    tmp_path: Path,
    make: Callable[..., Awaitable[Pack]],
    clock: Clock,
    **args: Any,
) -> PackKeeper:
    values: dict[str, Any] = {
        "busy": lambda: False,
        "season": lambda: "2027",
        "models": lambda: "m1",
        "now": clock,
        "memory": lambda: 0.1,
        **args,
    }
    return PackKeeper(store_at(tmp_path), make, **values)


def making(pack: Pack) -> Callable[..., Awaitable[Pack]]:
    async def make(
        _seed: int, _models: str, between: Callable[[], Awaitable[None]], *_: object
    ) -> Pack:
        await between()
        return pack

    return make


def test_when_a_new_pack_is_due(pack: Pack, tmp_path: Path) -> None:
    clock = Clock(datetime(2027, 5, 1, tzinfo=UTC))
    held = keeper(tmp_path, making(pack), clock)
    assert held.due()
    assert held.status() == "none: not made yet"
    held.pack = pack.model_copy(update={"made": clock.when})
    assert not held.due()
    for days, due in ((6, False), (7, True)):
        clock.when = held.pack.made + timedelta(days=days)
        assert held.due() is due
    held.pack = pack.model_copy(update={"made": datetime(2027, 8, 1, tzinfo=UTC)})
    clock.when = datetime(2027, 8, 2, tzinfo=UTC)
    assert held.due()  # once a day in August
    held.pack = pack.model_copy(update={"made": clock.when})
    assert not held.due()
    for change in ({"season": "2026"}, {"models": "old"}):
        held.pack = pack.model_copy(update={"made": clock.when, **change})
        assert held.due()


def test_a_made_pack_is_kept_and_a_failed_try_keeps_the_last(pack: Pack, tmp_path: Path) -> None:
    clock = Clock(datetime(2027, 5, 1, tzinfo=UTC))
    pack = pack.model_copy(update={"made": clock.when})  # not the day the tests run
    held = keeper(tmp_path, making(pack), clock)
    asyncio.run(held.make_one())
    assert store_at(tmp_path).current() == pack
    assert held.pack == pack
    assert held.status().startswith("made ")

    async def broken(*_: object) -> Pack:
        raise RuntimeError("no pick models")

    held._make = broken
    clock.when += timedelta(days=30)
    asyncio.run(held.make_one())
    assert held.pack == pack
    assert held.status().endswith("last try failed: RuntimeError")
    assert "no pick models" not in held.status()  # /healthz shows the status
    assert not held.due()  # not again today
    clock.when += timedelta(days=1)
    assert held.due()


def test_a_build_that_takes_too_long_is_stopped(pack: Pack, tmp_path: Path) -> None:
    async def slow(*_: object) -> Pack:
        await asyncio.sleep(10)
        return pack

    held = keeper(tmp_path, slow, Clock(datetime(2027, 5, 1, tzinfo=UTC)), limit_seconds=0.01)
    asyncio.run(held.make_one())
    assert held.pack is None
    assert held.status() == "none: it took too long"


def test_waiting_for_a_quiet_server_is_not_counted_in_the_limit(pack: Pack, tmp_path: Path) -> None:
    busy = [True] * 5

    async def sleep(_seconds: float) -> None:
        await asyncio.sleep(0.05)

    async def make(_s: int, _m: str, between: Callable[[], Awaitable[None]], *_: object) -> Pack:
        await between()
        await between()
        return pack

    held = keeper(
        tmp_path,
        make,
        Clock(datetime(2027, 5, 1, tzinfo=UTC)),
        busy=lambda: busy.pop() if busy else False,
        sleep=sleep,
        limit_seconds=0.1,
    )
    asyncio.run(held.make_one())
    assert held.pack == pack


def test_a_cancelled_build_does_not_wait_for_the_running_step() -> None:
    running, let_go, ended = threading.Event(), threading.Event(), threading.Event()
    stopped: list[bool] = []

    async def run() -> float:
        made = services()
        maker = builder(made)

        def slow(*_: object) -> Board:
            running.set()
            let_go.wait(5)
            stopped.append(maker._stop.is_set())
            ended.set()
            raise RuntimeError("stopped")

        maker._board = slow  # type: ignore[method-assign, assignment]
        task = asyncio.create_task(maker.build(seed=3, models="m"))
        assert await asyncio.to_thread(running.wait, 5)
        began = time.monotonic()
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        waited = time.monotonic() - began
        let_go.set()
        return waited

    assert asyncio.run(run()) < 1
    assert ended.wait(5)
    assert stopped == [True]


def test_it_waits_for_a_quiet_server_and_rests_as_long_as_it_worked(
    pack: Pack, tmp_path: Path
) -> None:
    busy = [True, True, False, False]
    memory = [0.99, 0.1, 0.1]
    slept: list[float] = []
    time = [100.0]

    async def sleep(seconds: float) -> None:
        slept.append(seconds)

    async def make(_s: int, _m: str, between: Callable[[], Awaitable[None]], *_: object) -> Pack:
        await between()
        time[0] += 3.0  # a step takes three seconds
        await between()
        return pack

    held = keeper(
        tmp_path,
        make,
        Clock(datetime(2027, 5, 1, tzinfo=UTC)),
        busy=lambda: busy.pop(0) if busy else False,
        memory=lambda: memory.pop(0) if memory else 0.1,
        sleep=sleep,
        monotonic=lambda: time[0],
    )
    asyncio.run(held.make_one())
    assert slept == [60.0, 60.0, 60.0, 3.0]  # busy, busy, memory high; then the rest


def test_the_pick_models_fingerprint_changes_with_the_files(tmp_path: Path) -> None:
    assert models_fingerprint(None) == "none"
    (tmp_path / "a").write_text("1")
    first = models_fingerprint(tmp_path)
    (tmp_path / "a").write_text("22")
    assert models_fingerprint(tmp_path) != first


def test_a_build_counts_in_no_registry(pack: Pack) -> None:
    class EnoughError(Exception):
        pass

    async def run() -> int:
        made = services()
        held = PracticeDrafts(made.predictions, None, season=lambda: "2027")
        seen: list[int] = []

        async def between() -> None:
            seen.append(held.in_use() + len(held))
            if len(seen) > 5:
                raise EnoughError

        with pytest.raises(EnoughError):
            await builder(made, between=between).build(seed=3, models="m")
        return max(seen)

    assert asyncio.run(run()) == 0


def test_the_planner_orders_a_board(pack: Pack) -> None:
    async def one() -> Board:
        made = services()
        maker = PackBuilder(made.predictions, made.advice)
        room = await maker._room(pack.kept.seed)
        return maker._board(room, await maker._replay(room, {}, ""))

    board = asyncio.run(one())
    assert board.ordered_by == "planner"
    assert len({c.player_id for c in board.choices}) == 4
