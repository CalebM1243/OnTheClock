"""Who changed clubs (issue #2209): what is remembered and what is written."""

from __future__ import annotations

import asyncio
from collections.abc import Mapping
from datetime import date, timedelta
from pathlib import Path
from typing import cast

import pytest
from fastapi import FastAPI

from ontheclock import club_changes
from ontheclock.adapters.espn.players import SleeperPlayer
from ontheclock.board.snapshots import AdpSnapshotLoop, running
from ontheclock.club_changes import CLUBS_FILE, ClubChanges
from ontheclock.domain.enums import Position
from ontheclock.main import _keep_club_changes
from ontheclock.sessions.advice import AdviceService
from ontheclock.sessions.espn_players import PlayerListLimits, SleeperPlayerList

DAY = date(2027, 3, 1)


def day(n: int) -> date:
    return DAY + timedelta(days=n)


def listed(
    clubs: Mapping[str, str | None], position: Position = Position.WR
) -> dict[str, SleeperPlayer]:
    return {pid: SleeperPlayer(pid, f"Player {pid}", position, club) for pid, club in clubs.items()}


def moves(held: ClubChanges) -> list[tuple[str, str | None, str | None, str]]:
    return [(r.player_id, r.before, r.after, r.day) for r in held.rows()]


def test_the_first_look_starts_quietly_and_a_move_is_written_once() -> None:
    held = ClubChanges()
    assert held.look(listed({"1": "KC", "2": None}), day(0)) == 0
    assert held.look(listed({"1": "SF", "2": "DET"}), day(1)) == 2
    assert held.look(listed({"1": "NYJ", "2": "DET"}), day(1)) == 0  # one look a day
    assert held.look(listed({"1": "SF", "2": "DET"}), day(2)) == 0
    assert moves(held) == [("1", "KC", "SF", "2027-03-02"), ("2", None, "DET", "2027-03-02")]
    assert held.rows()[0].name == "Player 1"
    assert held.rows()[0].position == "WR"


def test_back_within_three_days_is_nothing_and_later_is_a_cut_and_a_signing() -> None:
    held = ClubChanges()
    held.look(listed({"1": "KC", "2": "KC"}), day(0))
    held.look(listed({"1": None, "2": None}), day(1))
    held.look(listed({"1": "KC", "2": None}), day(4))
    assert moves(held) == []
    held.look(listed({"1": "KC", "2": None}), day(5))
    assert moves(held) == [("2", "KC", None, "2027-03-02")]
    held.look(listed({"1": "KC", "2": "KC"}), day(6))
    assert moves(held)[-1] == ("2", None, "KC", "2027-03-07")


def test_signed_elsewhere_soon_after_a_cut_is_one_move_and_back_and_forth_is_two() -> None:
    held = ClubChanges()
    held.look(listed({"1": "KC"}), day(0))
    held.look(listed({"1": None}), day(1))
    held.look(listed({"1": "SF"}), day(2))
    held.look(listed({"1": "KC"}), day(3))
    assert moves(held) == [("1", "KC", "SF", "2027-03-03"), ("1", "SF", "KC", "2027-03-04")]


def test_missing_players_other_positions_and_renamed_clubs_write_nothing() -> None:
    held = ClubChanges()
    start = {str(n): "OLD" for n in range(5)}
    start["9"] = "KC"
    held.look({**listed(start), **listed({"d": "KC"}, Position.DEF)}, day(0))
    renamed = {str(n): "NEW" for n in range(5)}  # "9" is not in the list at all
    held.look({**listed(renamed), **listed({"d": "SF"}, Position.DEF)}, day(1))
    held.look(listed({**renamed, "9": "KC"}), day(2))
    assert moves(held) == []


def test_a_suspect_list_writes_nothing_and_a_real_rush_is_written_on_the_third_look() -> None:
    before = {str(n): "KC" for n in range(61)}
    after = {str(n): ("SF" if n % 2 else "DET") for n in range(61)}
    held = ClubChanges()
    held.look(listed(before), day(0))
    assert held.look(listed(after), day(1)) == 0
    assert held.look(listed(before), day(2)) == 0  # a bad list, gone the next day
    assert held.look(listed(after), day(3)) == 0
    assert held.look(listed(after), day(4)) == 0
    assert held.look(listed(after), day(5)) == 61
    assert {r.day for r in held.rows()} == {"2027-03-04"}


def test_a_restart_keeps_it_and_old_rows_go(tmp_path: Path) -> None:
    path = tmp_path / CLUBS_FILE
    held = ClubChanges(path)
    held.look(listed({"1": "KC"}), day(0))
    held.look(listed({"1": "SF"}), day(1))
    again = ClubChanges(path)
    assert moves(again) == [("1", "KC", "SF", "2027-03-02")]
    assert again.looked(day(1))
    again.look(listed({"1": "KC"}), day(402))
    assert moves(again) == [("1", "SF", "KC", day(402).isoformat())]


def test_the_rows_have_a_limit(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(club_changes, "MAX_ROWS", 2)
    held = ClubChanges()
    for n, club in enumerate(("KC", "SF", "DET", "NYJ")):
        held.look(listed({"1": club}), day(n))
    assert [r.after for r in held.rows()] == ["DET", "NYJ"]


@pytest.mark.parametrize("body", ["{", "[]", '{"day": 1}'])
def test_an_unreadable_file_is_set_aside_not_written_over(tmp_path: Path, body: str) -> None:
    path = tmp_path / CLUBS_FILE
    path.write_text(body, "utf-8")
    held = ClubChanges(path)
    held.look(listed({"1": "KC"}), day(0))
    assert path.with_suffix(".damaged").read_text("utf-8") == body


def test_a_file_too_big_is_not_read(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    path = tmp_path / CLUBS_FILE
    held = ClubChanges(path)
    held.look(listed({"1": "KC"}), day(0))
    monkeypatch.setattr(club_changes, "MAX_FILE_BYTES", 10)
    assert not ClubChanges(path).looked(day(0))


async def test_the_server_looks_once_a_day_and_only_at_a_fresh_list() -> None:
    reads = 0
    club = "KC"

    async def fetch() -> object:
        nonlocal reads
        reads += 1
        entry = {"position": "WR", "full_name": "A Player", "team": club}
        return {"1": entry}

    players = SleeperPlayerList(fetch, PlayerListLimits(min_players=0))
    held = ClubChanges()
    app = FastAPI()
    app.state.club_changes = held

    await _keep_club_changes(app, players, day(0))
    await _keep_club_changes(app, players, day(0))
    assert held.looked(day(0))
    assert reads == 1
    await _keep_club_changes(app, SleeperPlayerList(None), day(1))
    assert not held.looked(day(1))  # no list, nothing remembered as looked at
    app.state.club_changes = None
    await _keep_club_changes(app, players, day(2))
    await players.close()


async def test_the_hourly_loop_asks_for_the_look_and_outlives_its_failure() -> None:
    asked: list[date] = []
    twice = asyncio.Event()

    async def clubs(today: date) -> None:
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
        clubs=clubs,
    )
    async with running(loop), asyncio.timeout(5):
        await twice.wait()
    assert asked[:2] == [DAY, DAY]
