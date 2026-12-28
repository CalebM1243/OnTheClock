"""Who moved up or down a depth chart, as kept day by day (issue #2707)."""

from __future__ import annotations

import asyncio
from datetime import date, timedelta
from pathlib import Path
from typing import cast

import pytest
from fastapi import FastAPI

from ontheclock import depth_changes
from ontheclock.adapters.espn.players import SleeperPlayer
from ontheclock.board.snapshots import AdpSnapshotLoop, running
from ontheclock.depth_changes import DEPTH_FILE, DepthChanges, Spot, chart_of
from ontheclock.domain.enums import Position
from ontheclock.injury_changes import InjuryChanges
from ontheclock.main import _keep_depth_changes
from ontheclock.sessions.advice import AdviceService
from ontheclock.sessions.depth_chart import Condition
from ontheclock.sessions.espn_players import PlayerListLimits, SleeperPlayerList

DAY = date(2027, 6, 1)


def day(n: int) -> date:
    return DAY + timedelta(days=n)


def chart(*backs: str, club: str = "KC", more: dict[str, Spot] | None = None) -> dict[str, Spot]:
    """``backs`` as ``club``'s running backs, first to last; ``more`` added."""
    found = {pid: Spot(f"Back {pid}", "RB", club, place) for place, pid in enumerate(backs, 1)}
    return {**found, **(more or {})}


def moves(held: DepthChanges) -> list[tuple[str, int | None, int | None, str]]:
    return [(r.player_id, r.before, r.after, r.day) for r in held.rows()]


def test_the_first_look_only_remembers() -> None:
    held = DepthChanges()
    assert held.since() is None
    assert held.look(chart("a", "b"), day(0)) == 0
    assert held.since() == day(0).isoformat()
    assert held.rows() == []


def test_a_move_is_written_once_two_copies_agree_and_dated_to_the_first() -> None:
    held = DepthChanges()
    held.look(chart("a", "b", "c"), day(0))
    assert held.look(chart("c", "a", "b"), day(1)) == 0
    assert held.look(chart("c", "a", "b"), day(2)) == 3
    assert moves(held) == [
        ("a", 1, 2, day(1).isoformat()),
        ("b", 2, 3, day(1).isoformat()),
        ("c", 3, 1, day(1).isoformat()),
    ]
    assert held.look(chart("c", "a", "b"), day(3)) == 0


def test_a_change_undone_the_next_day_leaves_nothing() -> None:
    held = DepthChanges()
    held.look(chart("a", "b"), day(0))
    held.look(chart("b", "a"), day(1))
    held.look(chart("a", "b"), day(2))
    held.look(chart("b", "a"), day(3))  # said again, but alone once more
    assert held.rows() == []


def test_a_man_who_changes_clubs_says_the_club_he_left() -> None:
    held = DepthChanges()
    other = {"z": Spot("Z", "RB", "BUF", 1)}
    held.look(chart("a", "b", more=other), day(0))
    moved = {"a": Spot("Back a", "RB", "BUF", 2)}
    after = chart("b", more={**other, **moved})
    held.look(after, day(1))
    held.look(after, day(2))
    row = next(r for r in held.rows() if r.player_id == "a")
    assert (row.club, row.was_club, row.before, row.after) == ("BUF", "KC", 1, 2)


def test_off_the_chart_and_onto_it() -> None:
    held = DepthChanges()
    held.look(chart("a", "b", "c", "d"), day(0))
    for n in (1, 2):
        held.look(chart("a", "b", "c", "e"), day(n))
    assert moves(held) == [("d", 4, None, day(1).isoformat()), ("e", None, 4, day(1).isoformat())]


def test_a_club_that_vanishes_is_left_as_it_was() -> None:
    held = DepthChanges()
    others = {f"o{n}": Spot("O", "WR", "BUF", n) for n in range(1, 12)}
    full = chart("a", "b", more=others)
    held.look(full, day(0))
    held.look(others, day(1))
    held.look(others, day(2))
    held.look(full, day(3))
    held.look(full, day(4))
    assert held.rows() == []


def test_a_short_chart_is_skipped_until_it_has_stayed_a_week() -> None:
    held = DepthChanges()
    held.look(chart("a", "b", "c", "d"), day(0))
    short = chart("b")
    for n in range(1, depth_changes.SHORT_LOOKS):
        assert held.look(short, day(n)) == 0
    assert held.rows() == []
    held.look(short, day(depth_changes.SHORT_LOOKS))
    held.look(short, day(depth_changes.SHORT_LOOKS + 1))
    assert ("b", 2, 1) in [m[:3] for m in moves(held)]


def test_an_empty_chart_and_a_second_look_the_same_day_are_no_look() -> None:
    held = DepthChanges()
    held.look({}, day(0))
    assert not held.looked(day(0))
    held.look(chart("a", "b"), day(0))
    held.look(chart("b", "a"), day(0))
    held.look(chart("b", "a"), day(1))
    assert held.rows() == []


def test_the_oldest_rows_go_at_the_limit(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(depth_changes, "MAX_ROWS", 2)
    held = DepthChanges()
    held.look(chart("a", "b", "c"), day(0))
    for n in (1, 2):
        held.look(chart("c", "a", "b"), day(n))
    assert [r.player_id for r in held.rows()] == ["b", "c"]
    for n in (depth_changes.KEEP_DAYS + 10, depth_changes.KEEP_DAYS + 11):
        held.look(chart("a", "c", "b"), day(n))
    assert all(r.day > day(100).isoformat() for r in held.rows())


def test_it_lasts_over_a_restart_with_what_still_waits(tmp_path: Path) -> None:
    path = tmp_path / DEPTH_FILE
    held = DepthChanges(path)
    held.look(chart("a", "b"), day(0))
    held.look(chart("b", "a"), day(1))
    again = DepthChanges(path)
    assert again.looked(day(1))
    again.look(chart("b", "a"), day(2))
    assert len(DepthChanges(path).rows()) == 2
    assert DepthChanges(path).since() == day(0).isoformat()


@pytest.mark.parametrize("body", ["{", "[]", '{"since":"x"}'])
def test_a_damaged_file_is_set_aside(tmp_path: Path, body: str) -> None:
    path = tmp_path / DEPTH_FILE
    path.write_text(body, "utf-8")
    assert DepthChanges(path).since() is None
    assert path.with_suffix(".damaged").exists()


def test_a_file_too_big_is_not_read(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    path = tmp_path / DEPTH_FILE
    DepthChanges(path).look(chart("a"), day(0))
    monkeypatch.setattr(depth_changes, "MAX_FILE_BYTES", 10)
    assert DepthChanges(path).since() is None


def test_a_year_of_heavy_use_stays_under_two_megabytes(tmp_path: Path) -> None:
    path = tmp_path / DEPTH_FILE
    held = DepthChanges(path)
    row = depth_changes.Change("1234567", "A" * 24, "WR", "KC", "BUF", 4, 3, "2027-06-01")
    held._state.rows = [row] * depth_changes.MAX_ROWS
    held.look(chart("a"), day(0))
    assert path.stat().st_size < 2_000_000


def test_the_chart_is_the_team_pages_order_for_four_at_each_position() -> None:
    def man(pid: str, position: Position, club: str | None = "KC") -> SleeperPlayer:
        return SleeperPlayer(pid, f"Man {pid}", position, club)

    players = {str(n): man(str(n), Position.RB) for n in range(1, 7)}
    players["k"] = man("k", Position.K)
    players["fa"] = man("fa", Position.RB, None)
    depth = {str(n): ("RB", n) for n in range(1, 7)}
    depth |= {"k": ("K", 1), "fa": ("RB", 1), "gone": ("RB", 1)}
    conditions = {"1": Condition(practice_squad=True)}
    found = chart_of(players, depth, conditions)
    assert {pid: (s.place, s.position, s.club) for pid, s in found.items()} == {
        str(n): (n - 1, "RB", "KC") for n in range(2, 6)
    }


async def test_the_server_looks_once_a_day_and_only_at_a_fresh_list() -> None:
    reads = 0

    async def fetch() -> object:
        nonlocal reads
        reads += 1
        entry = {"position": "WR", "full_name": "A Player", "team": "KC"}
        return {"1": {**entry, "depth_chart_position": "LWR", "depth_chart_order": 1}}

    players = SleeperPlayerList(fetch, PlayerListLimits(min_players=0))
    held = DepthChanges()
    app = FastAPI()
    app.state.depth_changes, app.state.injury_changes = held, InjuryChanges()

    await _keep_depth_changes(app, SleeperPlayerList(None), day(0))
    assert not held.looked(day(0))
    await _keep_depth_changes(app, players, day(0))
    await _keep_depth_changes(app, players, day(0))
    assert held.looked(day(0))
    assert reads == 1
    app.state.depth_changes = None
    await _keep_depth_changes(app, players, day(1))
    await players.close()


async def test_the_hourly_loop_asks_for_the_look_and_outlives_its_failure() -> None:
    asked: list[date] = []
    twice = asyncio.Event()

    async def depth(today: date) -> None:
        asked.append(today)
        if len(asked) == 2:
            twice.set()
        raise RuntimeError("no")

    loop = AdpSnapshotLoop(
        cast(AdviceService, object()),
        lambda: None,
        today=lambda: DAY,
        interval_seconds=0.001,
        first_delay_seconds=0,
        depth=depth,
    )
    async with running(loop), asyncio.timeout(5):
        await twice.wait()
    assert asked[:2] == [DAY, DAY]
