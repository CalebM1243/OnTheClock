"""A try-draft pack goes on after a restart from what was made before it (the server
restarts at every deploy, and a pack takes longer than the time between two)."""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from ontheclock.trydraft.build import PackBuilder, StalePartError
from ontheclock.trydraft.keeper import KEEP_EVERY, PackKeeper, Progress, builder_make
from ontheclock.trydraft.pack import (
    BOARD_PATHS,
    CURRENT,
    ENDING_PATHS,
    PART,
    Pack,
    PackStore,
    Part,
)
from tests.unit.test_try_draft import Clock, builder, keeper, services
from tests.unit.test_try_draft import pack as pack

pytestmark = pytest.mark.timeout(600)  # the module's pack is 341 drafts

SEED = 7
STEPS = len(BOARD_PATHS) + len(ENDING_PATHS)
WHEN = datetime(2027, 5, 1, tzinfo=UTC)


class CutOffError(Exception):
    """Stands for the restart."""


def part_of(pack: Pack, made: int, ended: int = 0, /, **changes: object) -> Part:
    """What a build of ``pack`` had made after so many boards and endings."""
    endings = ENDING_PATHS[:ended]
    values: dict[str, object] = {
        "seed": pack.kept.seed,
        "models": pack.models,
        "season": pack.season,
        "started": WHEN,
        "worked_seconds": 50.0,
        "boards": {path: pack.boards[path] for path in BOARD_PATHS[:made]},
        "endings": {path: pack.endings[path] for path in endings},
        "picks": {path: pack.kept.picks[path] for path in endings},
    }
    return Part.model_validate({**values, **changes})


def go_on(part: Part | None, *, stop_after: int | None = None) -> tuple[Pack | None, list[Part]]:
    """Build with ``part``; the parts kept on the way. ``stop_after``: cut off there."""
    kept: list[Part] = []
    steps = [0]

    async def between() -> None:
        steps[0] += 1
        if stop_after is not None and steps[0] > stop_after:
            raise CutOffError

    async def keep(so_far: Part) -> None:
        kept.append(so_far)

    async def run() -> Pack:
        maker = builder(services(), between=between)
        return await maker.build(seed=SEED, models="m1", part=part, keep=keep)

    try:
        return asyncio.run(run()), kept
    except CutOffError:
        return None, kept


# ------------------------------------------------------------------- the builder


def test_a_build_keeps_what_it_has_made_after_every_step(pack: Pack) -> None:
    made, kept = go_on(None, stop_after=6)
    assert made is None
    assert [len(p.boards) for p in kept] == [1, 2, 3, 4, 5, 6]
    last = kept[-1]
    assert (last.seed, last.models, last.season) == (SEED, "m1", pack.season)
    assert last.boards == {path: pack.boards[path] for path in BOARD_PATHS[:6]}
    assert last.endings == {}
    assert last.picks == {}


def test_a_cut_off_build_goes_on_to_the_same_pack(pack: Pack) -> None:
    # Cut off in the middle of the endings: every board and all but six endings are made.
    done = len(ENDING_PATHS) - 6
    part = part_of(pack, len(BOARD_PATHS), done, worked_seconds=1000.0)
    made, later = go_on(part)
    assert made is not None
    assert len(later) == 6  # nothing made twice
    assert made.id == pack.id
    assert (made.boards, made.endings, made.kept) == (pack.boards, pack.endings, pack.kept)
    assert made.took_seconds > 1000.0  # the work before the restart counts
    assert later[0].started == part.started


def test_a_build_cut_off_in_the_boards_goes_on_with_the_next_board(pack: Pack) -> None:
    _none, kept = go_on(part_of(pack, 40), stop_after=2)
    assert [len(p.boards) for p in kept] == [41, 42]
    assert kept[-1].boards == {path: pack.boards[path] for path in BOARD_PATHS[:42]}


@pytest.mark.parametrize(
    "change", [{"seed": SEED + 1}, {"models": "other"}, {"season": "2020"}], ids=str
)
def test_a_part_of_another_seed_models_or_season_is_not_used(
    pack: Pack, change: dict[str, object]
) -> None:
    _none, kept = go_on(part_of(pack, 40, **change), stop_after=2)
    assert [sorted(p.boards) for p in kept] == [[""], ["", "0"]]  # begun again
    assert kept[0].started != WHEN


def test_a_part_whose_room_drafts_differently_now_is_refused(pack: Pack) -> None:
    # The board after the first choice is another's: the team on it is not the one the
    # replay has (as after a change to how the computer teams pick).
    boards = {path: pack.boards[path] for path in BOARD_PATHS[:5]}
    boards["0"] = pack.boards["1"]
    with pytest.raises(StalePartError):
        go_on(part_of(pack, 5, boards=boards))


def test_a_part_with_other_picks_by_the_room_is_refused(pack: Pack) -> None:
    first = pack.boards[""]
    assert first.since, "the person does not pick first"
    moved = first.model_copy(update={"since": first.since[:-1]})
    with pytest.raises(StalePartError):
        go_on(part_of(pack, 1, boards={"": moved}))


# ------------------------------------------------------------------- the store


def test_the_part_is_kept_beside_the_pack_and_dropped(pack: Pack, tmp_path: Path) -> None:
    store = PackStore(tmp_path)
    assert store.part() is None
    part = part_of(pack, 30, 4)
    store.save_part(part)
    store.save_part(part)
    assert store.part() == part
    assert sorted(p.name for p in tmp_path.iterdir()) == [PART]
    assert store.current() is None  # a part is never taken for a pack
    store.save(pack)
    (tmp_path / "tmpabc.part").write_bytes(b"cut off")  # a save a restart cut off
    store.drop_part()
    assert sorted(p.name for p in tmp_path.iterdir()) == [CURRENT]
    store.drop_part()  # nothing there: no error
    assert store.current() == pack


def test_a_damaged_part_counts_as_none(pack: Pack, tmp_path: Path) -> None:
    store = PackStore(tmp_path)
    store.save_part(part_of(pack, 3))
    (tmp_path / PART).write_bytes(b"not gzip")
    assert store.part() is None
    store.save(pack)  # a pack read as a part is none too
    (tmp_path / PART).write_bytes((tmp_path / CURRENT).read_bytes())
    assert store.part() is None


def test_a_part_must_hold_together(pack: Pack) -> None:
    with pytest.raises(ValueError, match="no path"):
        part_of(pack, 1, boards={"9": pack.boards[""]})
    with pytest.raises(ValueError, match="differ"):
        part_of(pack, 1, 2, picks={})
    with pytest.raises(ValueError, match="format"):
        part_of(pack, 1, format=99)


# ------------------------------------------------------------------- the keeper


class Maker:
    """Stands for the builder: notes what it was given."""

    def __init__(self, pack: Pack, error: Exception | None = None) -> None:
        self.pack, self.error = pack, error
        self.seeds: list[int] = []
        self.parts: list[Part | None] = []

    async def __call__(
        self, seed: int, _models: str, between: Callable[[], Awaitable[None]], progress: Progress
    ) -> Pack:
        self.seeds.append(seed)
        self.parts.append(progress.part)
        await between()
        if self.error is not None:
            raise self.error
        return self.pack


def test_the_keeper_goes_on_with_a_recent_part_and_its_seed(pack: Pack, tmp_path: Path) -> None:
    part = part_of(pack, 20, seed=4242, models="m1", season="2027")
    PackStore(tmp_path).save_part(part)
    maker = Maker(pack)
    held = keeper(tmp_path, maker, Clock(WHEN + timedelta(hours=23)))
    asyncio.run(held.make_one())
    assert maker.parts == [part]
    assert maker.seeds == [4242]
    assert held.pack == pack
    assert PackStore(tmp_path).part() is None  # the pack is made: the part is gone


@pytest.mark.parametrize(
    ("change", "after"),
    [
        ({}, timedelta(days=1, minutes=1)),  # yesterday's numbers
        ({}, timedelta(minutes=-1)),  # from the future: a clock that was wrong
        ({"models": "old"}, timedelta(hours=1)),
        ({"season": "2026"}, timedelta(hours=1)),
    ],
    ids=str,
)
def test_the_keeper_drops_a_part_that_is_old_or_of_other_models(
    pack: Pack, tmp_path: Path, change: dict[str, object], after: timedelta
) -> None:
    values = {"seed": 4242, "models": "m1", "season": "2027", **change}
    PackStore(tmp_path).save_part(part_of(pack, 20, **values))
    maker = Maker(pack, RuntimeError("stop here"))
    held = keeper(tmp_path, maker, Clock(WHEN + after))
    asyncio.run(held.make_one())
    assert maker.parts == [None]
    assert maker.seeds != [4242]
    assert PackStore(tmp_path).part() is None


def test_a_part_that_no_longer_fits_is_dropped_and_the_pack_begun_again_soon(
    pack: Pack, tmp_path: Path
) -> None:
    PackStore(tmp_path).save_part(part_of(pack, 20, models="m1", season="2027"))
    maker = Maker(pack, StalePartError("the room changed"))
    held = keeper(tmp_path, maker, Clock(WHEN + timedelta(hours=1)))
    asyncio.run(held.make_one())
    assert PackStore(tmp_path).part() is None
    assert held.status() == "none: not made yet"  # not a failed try
    assert held.due()  # the next look, not a day later
    maker.error = None
    asyncio.run(held.make_one())
    assert maker.parts[1] is None
    assert held.pack == pack


def test_a_failed_try_drops_the_part(pack: Pack, tmp_path: Path) -> None:
    PackStore(tmp_path).save_part(part_of(pack, 20, models="m1", season="2027"))
    held = keeper(tmp_path, Maker(pack, RuntimeError("broken")), Clock(WHEN))
    asyncio.run(held.make_one())
    assert PackStore(tmp_path).part() is None
    assert held.status() == "none: RuntimeError"
    assert not held.due()


def test_the_part_is_saved_once_a_minute_and_a_failed_save_stops_nothing(
    pack: Pack, tmp_path: Path
) -> None:
    now = [0.0]
    store = PackStore(tmp_path)
    progress = Progress(store, None, lambda: now[0])
    few, more = part_of(pack, 2), part_of(pack, 9)

    async def keep(part: Part, at: float) -> None:
        now[0] = at
        await progress.keep(part)

    asyncio.run(keep(few, KEEP_EVERY - 1))
    assert store.part() is None  # too soon
    asyncio.run(keep(few, KEEP_EVERY))
    assert store.part() == few
    asyncio.run(keep(more, KEEP_EVERY + 1))
    assert store.part() == few
    asyncio.run(keep(more, 2 * KEEP_EVERY))
    assert store.part() == more

    def full_disk(_part: Part) -> None:
        raise OSError("no space left")

    store.save_part = full_disk  # type: ignore[method-assign, assignment]
    asyncio.run(keep(few, 3 * KEEP_EVERY))  # no error
    assert store.part() == more


def test_the_real_builder_under_the_keeper_survives_a_restart(pack: Pack, tmp_path: Path) -> None:
    """Cut off, the part is on disk; a new keeper (the server after the restart) with a
    part on disk finishes that pack and no other."""
    made = services()
    steps = [0]
    tick = [0.0]

    def monotonic() -> float:
        tick[0] += KEEP_EVERY  # every look at the clock is a minute later: each step is kept
        return tick[0]

    async def no_sleep(_seconds: float) -> None:
        return None

    def held_with(stop_after: int | None) -> PackKeeper:
        def make(between: Callable[[], Awaitable[None]]) -> PackBuilder:
            async def counted() -> None:
                steps[0] += 1
                if stop_after is not None and steps[0] > stop_after:
                    raise asyncio.CancelledError  # the server stops
                await between()

            return builder(made, between=counted, clock=Clock(WHEN))

        return keeper(
            tmp_path, builder_make(make), Clock(WHEN), monotonic=monotonic, sleep=no_sleep
        )

    with pytest.raises(asyncio.CancelledError):
        asyncio.run(held_with(4).make_one())
    cut = PackStore(tmp_path).part()
    assert cut is not None
    assert sorted(cut.boards) == ["", "0", "1", "2"]
    assert (cut.models, cut.season, cut.started) == ("m1", "2027", WHEN)

    # The same, later in a build: all but five endings were made before the restart.
    done = len(ENDING_PATHS) - 5
    PackStore(tmp_path).save_part(part_of(pack, len(BOARD_PATHS), done, models="m1"))
    steps[0] = 0
    second = held_with(None)
    asyncio.run(second.make_one())
    assert steps[0] == 5
    assert second.pack is not None
    assert second.pack.id == pack.id
    assert second.pack.kept == pack.kept
    assert PackStore(tmp_path).part() is None
    assert PackStore(tmp_path).current() == second.pack
