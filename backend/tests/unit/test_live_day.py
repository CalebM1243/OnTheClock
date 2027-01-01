"""A Sunday of live scores kept for tests (issue #2171, docs/CAPTURES.md)."""

from __future__ import annotations

import asyncio
import os
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr

from ontheclock.config import Settings
from ontheclock.inseason.capture import EASTERN
from ontheclock.inseason.live_day import (
    FOLDER,
    LiveDay,
    days_from,
    games_on,
    read_day,
)
from ontheclock.inseason.pull import LIVE_DAY_NAME, STORES
from ontheclock.main import create_app
from tests.live_day import Replay, drops, reopened

DAY = date(2027, 1, 3)


def at(clock: str, day: str = "2027-01-03") -> datetime:
    return datetime.fromisoformat(f"{day}T{clock}").replace(tzinfo=EASTERN)


def game(away: str, home: str, when: datetime, *, over: bool = False) -> dict[str, Any]:
    return {
        "status": "complete" if over else "in_game",
        "metadata": {
            "away_team": away,
            "home_team": home,
            "date_time": when.isoformat(),
            "is_over": over,
        },
    }


class Sleeper:
    def __init__(self) -> None:
        self.games = [
            game("GB", "CHI", at("13:00")),
            game("KC", "DEN", at("20:20")),
            game("DAL", "NYG", at("20:15", "2027-01-04")),
        ]
        self.points = {"1": 0.0, "2": 0.0}
        self.asked: list[str] = []

    def end(self, away: str) -> None:
        for one in self.games:
            if one["metadata"]["away_team"] == away:
                one["status"] = "complete"
                one["metadata"]["is_over"] = True

    async def get_raw_nfl_state(self) -> dict[str, Any]:
        return {"season": "2026", "week": 17, "season_type": "regular"}

    async def get_raw_scores(self, season: int, week: int) -> Any:
        self.asked.append("scores")
        return [dict(g, metadata=dict(g["metadata"])) for g in self.games]

    async def get_raw_week_stats(self, season: str, week: int, *, fresh: bool = False) -> Any:
        self.asked.append("stats")
        return [{"player_id": p, "stats": {"pts_ppr": v}} for p, v in self.points.items()]


class Made:
    def __init__(self, tmp_path: Path, start: datetime, **more: Any) -> None:
        self.sleeper = Sleeper()
        self.now = start
        self.folder = tmp_path / FOLDER
        self.more = more
        self.loop = self.restart()

    def restart(self) -> LiveDay:
        self.loop = LiveDay(
            self.sleeper,
            self.folder,
            days_from("2027-01-03, 2027-01-10"),
            clock=lambda: self.now,
            **{"min_free_bytes": 0, **self.more},
        )
        return self.loop

    def tick(self, when: datetime | None = None) -> str:
        self.now = when or self.now + timedelta(minutes=6)
        return asyncio.run(self.loop.tick())

    @property
    def lines(self) -> list[dict[str, Any]]:
        return read_day(self.loop.path(DAY))[0]


@pytest.fixture(autouse=True)
def room(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(LiveDay, "free", lambda self: 500_000_000)


def test_the_setting_reads_dates_and_leaves_out_the_rest() -> None:
    assert days_from("2027-01-03,nonsense, 2027-01-10,") == {DAY, date(2027, 1, 10)}
    assert days_from("") == frozenset()


def test_the_days_games_are_the_ones_on_that_eastern_date() -> None:
    games = games_on(Sleeper().games, DAY)
    assert games is not None
    assert (games.first, games.last, games.over) == (at("13:00"), at("20:20"), False)
    assert games_on(Sleeper().games, date(2027, 1, 5)) is None


def test_it_starts_15_minutes_before_and_stops_after_the_night_game(tmp_path: Path) -> None:
    made = Made(tmp_path, at("09:00"))
    assert made.tick(at("12:30")) == "waiting"
    assert "stats" not in made.sleeper.asked
    assert made.tick(at("12:45")) == "kept"
    made.sleeper.end("GB")
    assert made.tick(at("16:30")) == "kept"
    made.sleeper.end("KC")
    assert made.tick(at("23:40")) == "last"
    assert made.tick(at("23:46")) == "off"
    made.restart()
    assert made.tick(at("23:52")) == "off"
    assert [line["last"] for line in made.lines] == [False, False, True]


def test_a_game_that_runs_past_midnight_is_still_followed(tmp_path: Path) -> None:
    made = Made(tmp_path, at("23:50"))
    assert made.tick(at("23:50")) == "kept"
    made.sleeper.end("GB")
    made.sleeper.end("KC")
    assert made.tick(at("00:20", "2027-01-04")) == "last"


def test_a_game_that_never_ends_does_not_keep_it_going(tmp_path: Path) -> None:
    made = Made(tmp_path, at("13:00"))
    assert made.tick(at("02:21", "2027-01-04")) == "last"


def test_other_days_and_days_without_games_read_nothing_more(tmp_path: Path) -> None:
    made = Made(tmp_path, at("13:00", "2027-01-02"))
    assert made.tick(at("13:00", "2027-01-02")) == "off"
    assert made.sleeper.asked == []
    assert made.tick(at("13:00", "2027-01-10")) == "no games"
    assert not made.folder.exists()


def test_only_the_players_that_changed_are_written_again(tmp_path: Path) -> None:
    made = Made(tmp_path, at("13:00"))
    made.tick(at("13:00"))
    made.sleeper.points["1"] = 6.0
    made.tick()
    made.tick()
    assert [[r["player_id"] for r in line["stats"]] for line in made.lines] == [
        ["1", "2"],
        ["1"],
        [],
    ]


def test_a_restart_goes_on_notes_the_gap_and_drops_a_cut_off_line(tmp_path: Path) -> None:
    made = Made(tmp_path, at("13:00"))
    made.tick(at("13:00"))
    path = made.loop.path(DAY)
    with path.open("ab") as handle:
        handle.write(path.read_bytes()[:20])  # a stop in the middle of a line
    made.restart()
    assert made.tick() == "kept"
    assert [(line["whole"], line["gap"]) for line in made.lines] == [(True, False), (True, True)]
    assert read_day(path)[1] == path.stat().st_size


def test_it_stops_at_its_size_and_never_under_the_floor(tmp_path: Path) -> None:
    made = Made(tmp_path, at("13:00"), max_day_bytes=10)
    assert made.tick(at("13:00")) == "full"
    assert not made.folder.exists()
    floor = Made(tmp_path, at("13:00"), min_free_bytes=600_000_000)
    assert floor.tick(at("13:00")) == "no room"
    assert not floor.folder.exists()


def test_it_does_not_start_with_little_room(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(LiveDay, "free", lambda self: 179_000_000)
    made = Made(tmp_path, at("13:00"))
    assert made.tick(at("13:00")) == "no room"
    assert made.sleeper.asked == []


def look(made: Made, when: datetime) -> str:
    made.now = when
    return asyncio.run(made.loop.look())


def test_three_looks_in_a_row_that_keep_nothing_are_told(tmp_path: Path) -> None:
    made = Made(tmp_path, at("13:00"))
    working = made.sleeper.get_raw_scores

    async def broken(season: int, week: int) -> Any:
        raise OSError("down")

    made.sleeper.get_raw_scores = broken  # type: ignore[method-assign]
    assert look(made, at("13:00")) == "failed"
    assert look(made, at("13:06")) == "failed"
    assert made.loop.failing() is None
    look(made, at("13:12"))
    assert made.loop.failing() == (DAY, "Sleeper's answer could not be read")
    made.sleeper.get_raw_scores = working  # type: ignore[method-assign]
    assert look(made, at("13:18")) == "kept"
    assert made.loop.failing() is None


def test_a_day_with_no_games_listed_is_told_and_forgotten_the_next_day(tmp_path: Path) -> None:
    made = Made(tmp_path, at("13:00", "2027-01-10"))
    for minute in ("13:00", "13:06", "13:12"):
        assert look(made, at(minute, "2027-01-10")) == "no games"
    assert made.loop.failing() == (date(2027, 1, 10), "Sleeper lists no games for the day")
    made.now = at("13:00", "2027-01-11")
    assert made.loop.failing() is None


def test_waiting_and_other_days_are_not_failures(tmp_path: Path) -> None:
    made = Made(tmp_path, at("09:00"))
    for day in ("2027-01-02", "2027-01-03"):
        for minute in ("09:00", "09:06", "09:12"):
            look(made, at(minute, day))
        assert made.loop.failing() is None


def test_a_full_day_file_is_told_for_the_rest_of_the_day(tmp_path: Path) -> None:
    made = Made(tmp_path, at("13:00"), max_day_bytes=10)
    assert look(made, at("13:00")) == "full"
    assert look(made, at("13:06")) == "off"
    assert made.loop.failing() == (DAY, "its file reached its size limit")


@pytest.mark.parametrize(
    ("when", "free", "found"),
    [
        (datetime(2027, 1, 1, 12, tzinfo=EASTERN), 150, None),  # two days ahead
        (datetime(2027, 1, 2, 0, 5, tzinfo=EASTERN), 150, (DAY, 150)),
        (datetime(2027, 1, 2, 12, tzinfo=EASTERN), 180, None),
        (datetime(2027, 1, 3, 9, tzinfo=EASTERN), 179, (DAY, 179)),
        (datetime(2027, 1, 4, 9, tzinfo=EASTERN), 10, None),  # nothing left to save
    ],
)
def test_too_little_room_is_said_from_the_day_before(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    when: datetime,
    free: int,
    found: tuple[date, int] | None,
) -> None:
    monkeypatch.setattr(LiveDay, "free", lambda self: free * 1_000_000)
    assert Made(tmp_path, when).loop.short_of_room() == found


def test_a_day_under_way_needs_only_its_floor(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    made = Made(tmp_path, at("13:00"), min_free_bytes=100_000_000)
    made.tick(at("13:00"))
    monkeypatch.setattr(LiveDay, "free", lambda self: 150_000_000)
    assert made.loop.short_of_room() is None
    monkeypatch.setattr(LiveDay, "free", lambda self: 100_500_000)
    assert made.loop.short_of_room() == (DAY, 100)


def test_healthz_says_a_day_has_no_room(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(LiveDay, "free", lambda self: 150_000_000)
    today = datetime.now(EASTERN).date()
    settings = Settings(environment="test", captures_dir=tmp_path, live_day_dates=today.isoformat())
    with TestClient(create_app(settings)) as api:
        assert api.get("/healthz").json()["liveDayShort"] == {
            "day": today.isoformat(),
            "freeMb": 150,
        }
    with TestClient(create_app(settings.model_copy(update={"live_day_dates": ""}))) as api:
        assert "liveDayShort" not in api.get("/healthz").json()


def test_it_says_how_the_day_is_going(tmp_path: Path) -> None:
    made = Made(tmp_path, at("09:00", "2027-01-01"))
    assert made.loop.status() == {
        "day": "2027-01-03",
        "did": "not looked yet",
        "reads": 0,
        "lastReadAt": "",
    }
    made.tick(at("13:00"))
    made.tick()
    status = made.loop.status()
    assert status is not None
    assert (status["reads"], status["lastReadAt"]) == (2, made.now.isoformat())
    made.now = at("09:00", "2027-01-11")
    assert made.loop.status() is None  # no named day is left


def test_healthz_names_the_next_day_and_what_the_loop_last_did(tmp_path: Path) -> None:
    today = datetime.now(EASTERN).date()
    settings = Settings(environment="test", captures_dir=tmp_path, live_day_dates=today.isoformat())
    with TestClient(create_app(settings)) as api:
        said = api.get("/healthz").json()["liveDay"]
        assert said["day"] == today.isoformat()
        assert (said["reads"], said["lastReadAt"]) == (0, "")
    with TestClient(create_app(settings.model_copy(update={"live_day_dates": ""}))) as api:
        assert "liveDay" not in api.get("/healthz").json()


def test_a_kept_day_plays_back_with_a_moved_clock(tmp_path: Path) -> None:
    made = Made(tmp_path, at("13:00"))
    made.tick(at("13:00"))
    made.sleeper.points = {"1": 12.0, "2": 3.0}
    made.tick()
    made.sleeper.end("GB")
    made.sleeper.points = {"1": 11.0}  # a correction, and one gone
    made.tick()
    replay = Replay(made.loop.path(DAY))

    async def stats() -> Any:
        return await replay.get_raw_week_stats("2026", 17)

    assert [r["stats"]["pts_ppr"] for r in asyncio.run(stats())] == [0.0, 0.0]
    replay.now = replay.times[1]
    assert [r["stats"]["pts_ppr"] for r in asyncio.run(stats())] == [12.0, 3.0]
    replay.now = replay.times[2]
    assert [r["player_id"] for r in asyncio.run(stats())] == ["1"]
    assert reopened(replay) == []
    assert [(p, a, b) for _, p, a, b in asyncio.run(drops(replay))] == [("1", 12.0, 11.0)]


def test_the_copy_to_the_pc_takes_the_days() -> None:
    assert any(s.folder == FOLDER and s.name is LIVE_DAY_NAME for s in STORES)
    assert LIVE_DAY_NAME.fullmatch("2027-01-03.jsonl.gz")
    assert not LIVE_DAY_NAME.fullmatch("../2027-01-03.jsonl.gz")


def test_the_server_lists_and_sends_a_day_to_the_operator(tmp_path: Path) -> None:
    made = Made(tmp_path, at("13:00"))
    made.tick(at("13:00"))
    settings = Settings(
        environment="test",
        captures_dir=tmp_path,
        models_token=SecretStr("m" * 43),
        live_day_dates="",
    )
    route = "/api/v1/admin/live-day"
    key = {"Authorization": f"Bearer {'m' * 43}"}
    with TestClient(create_app(settings)) as api:
        assert api.get(route).status_code == 401
        listed = api.get(route, headers=key).json()["files"]
        assert [x["file"] for x in listed] == ["2027-01-03.jsonl.gz"]
        sent = api.get(f"{route}/file", params={"path": listed[0]["file"]}, headers=key)
        assert sent.content == made.loop.path(DAY).read_bytes()
        outside = api.get(f"{route}/file", params={"path": "../manifest.jsonl"}, headers=key)
        assert outside.status_code == 404


@pytest.mark.skipif("OTC_LIVE_DAY" not in os.environ, reason="no kept day here")
def test_no_real_game_goes_from_over_to_on() -> None:
    days = sorted(Path(os.environ["OTC_LIVE_DAY"]).glob("*.jsonl.gz"))
    assert days
    for path in days:
        replay = Replay(path)
        assert reopened(replay) == []
        for when, player, was, now in asyncio.run(drops(replay)):
            print(f"{path.name} {when:%H:%M} {player}: {was} to {now}")
