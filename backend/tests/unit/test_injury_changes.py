"""Whose injury word changed, as kept day by day (issue #2708)."""

from __future__ import annotations

from datetime import date, timedelta
from pathlib import Path

import pytest
from fastapi import FastAPI

from ontheclock import injury_changes
from ontheclock.adapters.espn.players import SleeperPlayer
from ontheclock.depth_changes import DepthChanges
from ontheclock.domain.enums import Position
from ontheclock.injury_changes import INJURY_FILE, InjuryChanges
from ontheclock.main import _keep_depth_changes
from ontheclock.sessions.depth_chart import Condition
from ontheclock.sessions.espn_players import PlayerListLimits, SleeperPlayerList

DAY = date(2027, 6, 1)


def day(n: int) -> date:
    return DAY + timedelta(days=n)


def man(pid: str, position: Position = Position.WR) -> SleeperPlayer:
    return SleeperPlayer(pid, f"Man {pid}", position, "KC")


PLAYERS = {pid: man(pid) for pid in "abc"} | {"dt": man("dt", Position.DEF)}


def words(**by_id: str) -> dict[str, Condition]:
    return {pid: Condition(word) for pid, word in by_id.items()}


def changes(held: InjuryChanges) -> list[tuple[str, str | None, str | None, str]]:
    return [(r.player_id, r.before, r.after, r.day) for r in held.rows()]


def test_the_first_look_only_remembers_and_later_ones_write_each_change() -> None:
    held = InjuryChanges()
    assert held.look(PLAYERS, words(a="Questionable", b="Out"), day(0)) == 0
    assert held.since() == day(0).isoformat()
    assert held.look(PLAYERS, words(a="Out", c="IR"), day(1)) == 3
    assert changes(held) == [
        ("a", "Questionable", "Out", day(1).isoformat()),
        ("b", "Out", None, day(1).isoformat()),
        ("c", None, "IR", day(1).isoformat()),
    ]
    assert held.look(PLAYERS, words(a="Out", c="IR"), day(2)) == 0


def test_other_positions_missing_men_and_a_practice_squad_say_nothing() -> None:
    held = InjuryChanges()
    held.look(PLAYERS, words(a="Out", b="Out"), day(0))
    today = words(a="Out", dt="Out", gone="Out") | {"c": Condition(practice_squad=True)}
    without_b = {pid: p for pid, p in PLAYERS.items() if pid != "b"}
    held.look(without_b, today, day(1))
    assert held.rows() == []


def test_an_empty_read_and_a_second_look_the_same_day_are_no_look() -> None:
    held = InjuryChanges()
    held.look(PLAYERS, {}, day(0))
    assert not held.looked(day(0))
    held.look(PLAYERS, words(a="Out"), day(0))
    held.look(PLAYERS, words(a="IR"), day(0))
    assert held.rows() == []
    held.look(PLAYERS, {}, day(1))
    assert not held.looked(day(1))


def test_a_read_with_far_fewer_hurt_is_skipped_until_it_has_stayed_a_week() -> None:
    players = {str(n): man(str(n)) for n in range(30)}
    held = InjuryChanges()
    held.look(players, {pid: Condition("Out") for pid in players}, day(0))
    few = {"0": Condition("Out")}
    for n in range(1, injury_changes.SHORT_LOOKS):
        assert held.look(players, few, day(n)) == 0
    assert held.look(players, few, day(injury_changes.SHORT_LOOKS)) == 29


def test_it_lasts_over_a_restart_and_the_oldest_rows_go(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(injury_changes, "MAX_ROWS", 2)
    path = tmp_path / INJURY_FILE
    held = InjuryChanges(path)
    held.look(PLAYERS, words(a="Out"), day(0))
    held.look(PLAYERS, words(a="IR", b="Out", c="Out"), day(1))
    again = InjuryChanges(path)
    assert again.looked(day(1))
    assert [r.player_id for r in again.rows()] == ["b", "c"]
    again.look(PLAYERS, words(a="IR"), day(injury_changes.KEEP_DAYS + 5))
    assert [r.day for r in again.rows()] == [day(injury_changes.KEEP_DAYS + 5).isoformat()] * 2


@pytest.mark.parametrize("body", ["{", "[]", '{"since":"x"}'])
def test_a_damaged_file_is_set_aside(tmp_path: Path, body: str) -> None:
    path = tmp_path / INJURY_FILE
    path.write_text(body, "utf-8")
    assert InjuryChanges(path).since() is None
    assert path.with_suffix(".damaged").exists()


def test_a_file_too_big_is_not_read(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    path = tmp_path / INJURY_FILE
    InjuryChanges(path).look(PLAYERS, words(a="Out"), day(0))
    monkeypatch.setattr(injury_changes, "MAX_FILE_BYTES", 10)
    assert InjuryChanges(path).since() is None


def test_a_year_of_heavy_use_stays_under_two_megabytes(tmp_path: Path) -> None:
    path = tmp_path / INJURY_FILE
    held = InjuryChanges(path)
    row = injury_changes.Change("1234567", "A" * 24, "WR", "Questionable", "Out", "2027-06-01")
    held._state.rows = [row] * injury_changes.MAX_ROWS
    held.look(PLAYERS, words(a="Out"), day(0))
    assert path.stat().st_size < 2_000_000


async def test_the_server_keeps_it_on_the_same_look_as_the_depth_charts() -> None:
    async def fetch() -> object:
        entry = {"position": "WR", "full_name": "A Player", "team": "KC"}
        return {"1": {**entry, "injury_status": "Out"}}

    players = SleeperPlayerList(fetch, PlayerListLimits(min_players=0))
    held = InjuryChanges()
    app = FastAPI()
    app.state.injury_changes, app.state.depth_changes = held, DepthChanges()

    await _keep_depth_changes(app, players, day(0))
    assert held.since() == day(0).isoformat()
    await players.close()
