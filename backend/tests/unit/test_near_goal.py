"""Chances near the goal line (issue #2226). The sample is 200 real plays of 2026's first
two games (nflverse, CC BY 4.0), with only the columns read; the rest is made up."""

from __future__ import annotations

import csv
import gzip
import json
from datetime import UTC, date, datetime
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import httpx
import pytest
import respx
from fastapi.testclient import TestClient

from ontheclock.adapters.espn.players import SleeperPlayer
from ontheclock.config import Settings
from ontheclock.domain.enums import Position
from ontheclock.lineups import near_goal, play_reader
from ontheclock.lineups.play_reader import PlayKeeper, plays_of, sleeper_ids
from ontheclock.main import create_app

SAMPLE = (Path(__file__).parents[1] / "fixtures" / "nflverse" / "plays_200.csv").read_bytes()
PACKED = gzip.compress(SAMPLE, mtime=0)


def _pieces(data: bytes, size: int = 500) -> list[bytes]:
    return [data[at : at + size] for at in range(0, len(data), size)]


def _counted(ids: dict[str, str] | None = None) -> dict[str, Any]:
    return near_goal.count(plays_of(_pieces(PACKED), near_goal.COLUMNS), ids or {})


def test_the_clubs_totals_of_200_real_plays() -> None:
    # Read off the descriptions by hand: carries, targets, catches, touchdowns in 20/10/5.
    clubs = _counted()["weeks"]["1"]["clubs"]
    assert clubs["ARI"] == [6, 3, 2, 7, 2, 1, 3, 1, 1, 2, 2, 2]
    assert clubs["LAC"] == [7, 4, 0, 3, 2, 0, 2, 1, 0, 2, 2, 0]


def test_the_players_add_up_to_their_club() -> None:
    week = _counted()["weeks"]["1"]
    for club, total in week["clubs"].items():
        his = [row[1:] for row in week["players"].values() if row[0] == club]
        assert [sum(column) for column in zip(*his, strict=True)] == total


def test_the_season_and_the_last_weeks_with_a_man_who_moved() -> None:
    def week(club: str, carries: int, of: int) -> dict[str, Any]:
        row = [club, carries] + [0] * 11
        return {"players": {"9": row}, "clubs": {club: [of] + [0] * 11}}

    kept = {"through": 3, "weeks": {"1": week("SEA", 2, 4), "3": week("DAL", 1, 5)}}
    (season,) = near_goal.summed(kept, None)
    assert (season.team, season.zones[0].carries, season.zones[0].club) == ("DAL", 3, 9)
    (last,) = near_goal.summed(kept, 1)
    assert (last.zones[0].carries, last.zones[0].club) == (1, 5)


def test_ids_from_the_roster_file() -> None:
    rows = [
        {"gsis_id": "00-1", "sleeper_id": "44"},
        {"gsis_id": "00-2", "sleeper_id": "45.0"},
        {"gsis_id": "00-3", "sleeper_id": ""},
    ]
    assert sleeper_ids(rows) == {"00-1": "44", "00-2": "45"}


@pytest.mark.parametrize(
    "data",
    [
        PACKED[: len(PACKED) // 2],
        gzip.compress(SAMPLE[: len(SAMPLE) // 2 + 3], mtime=0),
        gzip.compress(b"nothing,useful\n1,2\n", mtime=0),
        b"not packed",
    ],
    ids=["cut off", "half the rows", "other columns", "not packed"],
)
def test_a_broken_or_half_file_raises(data: bytes) -> None:
    with pytest.raises(Exception):  # noqa: B017, PT011 - any failure keeps the old copy
        near_goal.count(plays_of(_pieces(data), near_goal.COLUMNS), {})


def _mock(tag: str, body: bytes = PACKED) -> None:
    respx.get(play_reader.PLAYS_URL.format(season=2026)).mock(
        return_value=httpx.Response(200, content=body, headers={"etag": tag})
    )
    respx.get(play_reader.ROSTER_URL.format(season=2026)).mock(
        return_value=httpx.Response(200, text="gsis_id,sleeper_id\n")
    )


def _keeper(folder: Path | None, season: date = date(2026, 12, 28)) -> PlayKeeper:
    return PlayKeeper(
        None if folder is None else folder / "near_goal.json",
        near_goal.fetch,
        today=lambda: season,
    )


@respx.mock
def test_read_once_kept_and_not_read_again_until_it_changes(tmp_path: Path) -> None:
    _mock('"a"')
    keeper = _keeper(tmp_path)
    assert keeper.refresh()
    assert keeper.held is not None
    assert keeper.held["through"] == 1
    again = _keeper(tmp_path)
    assert again.held == keeper.held
    before = again.held
    assert again.refresh()
    assert again.held is before


@respx.mock
def test_a_half_file_keeps_yesterdays(tmp_path: Path) -> None:
    _mock('"a"')
    keeper = _keeper(tmp_path)
    keeper.refresh()
    held = keeper.held
    _mock('"b"', PACKED[:200])
    assert not keeper.refresh()
    assert keeper.held == held


@respx.mock
def test_before_a_season_has_a_file_the_last_one_is_read(tmp_path: Path) -> None:
    _mock('"a"')
    respx.get(play_reader.PLAYS_URL.format(season=2027)).mock(return_value=httpx.Response(404))
    keeper = _keeper(tmp_path, date(2027, 3, 2))
    assert keeper.refresh()
    assert keeper.held is not None
    assert keeper.held["season"] == 2026


def test_the_next_read_is_at_night() -> None:
    assert play_reader.seconds_to_night(datetime(2026, 12, 28, 8, tzinfo=UTC)) == 3600
    assert play_reader.seconds_to_night(datetime(2026, 12, 28, 10, tzinfo=UTC)) == 23 * 3600


def _player(pid: str, name: str, position: Position) -> SleeperPlayer:
    return SleeperPlayer(pid, name, position, "ARI", espn_id=7)


def test_the_answer(tmp_path: Path) -> None:
    counted = _counted()
    runner = next(k for k, v in counted["weeks"]["1"]["players"].items() if v[1] == 3)
    ids = {runner: "1"}
    (tmp_path / "near_goal.json").write_text(
        json.dumps({**_counted(ids), "season": 2026, "etag": "a"}), "utf-8"
    )
    app = create_app(Settings(environment="test", kept_dir=tmp_path))
    listed = {"1": _player("1", "Made Up", Position.RB)}
    with TestClient(app) as api:
        app.state.sleeper_players = SimpleNamespace(positions=lambda: listed)
        body = api.get("/api/v1/near-goal").json()
        none = api.get("/api/v1/near-goal", params={"position": "WR"}).json()
        app.state.sleeper_players = SimpleNamespace(positions=dict)
        early = api.get("/api/v1/near-goal")
    (row,) = body["rows"]
    assert (body["season"], body["through"], row["name"], row["espnId"]) == (2026, 1, "Made Up", 7)
    assert row["inside20"]["carries"] == 3
    assert row["inside20"]["club"] in (13, 10)  # ARI 6+7, LAC 7+3
    assert none["rows"] == []
    assert early.status_code == 503  # the player list isn't in yet: say try again


def test_nothing_counted_yet() -> None:
    with TestClient(create_app(Settings(environment="test"))) as api:
        body = api.get("/api/v1/near-goal").json()
    assert body == {"season": None, "through": None, "rows": []}


def test_the_sample_has_the_columns_read() -> None:
    header = next(csv.reader(SAMPLE.decode().splitlines()))
    assert set(header) == set(near_goal.COLUMNS)
