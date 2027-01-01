"""In-season captures of Sleeper for waiver backtests (``inseason/``, docs/CAPTURES.md).

Everything here is made up: the cloud can't reach Sleeper, and its numbers are not
ours to commit. The shapes follow what Sleeper sends (weekly projection rows, the
player list, trending lists, ``/state/nfl``)."""

from __future__ import annotations

import asyncio
import gzip
import json
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any, cast

import httpx
import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr

from ontheclock import cli, sleeper_cli
from ontheclock.adapters.sleeper.client import (
    DEFAULT_BASE_URL,
    DEFAULT_WEEKLY_PROJECTIONS_URL,
    SleeperClient,
)
from ontheclock.adapters.sleeper.snapshots import SnapshotError
from ontheclock.config import Settings
from ontheclock.inseason import capture as capture_module
from ontheclock.inseason import store as store_module
from ontheclock.inseason.capture import (
    EASTERN,
    LATER_WEEKS_PER_RUN,
    LATER_WEEKS_THIN_SHARE,
    MIN_PLAYERS,
    MIN_PROJECTED_ROWS,
    PLAYER_FIELDS,
    Gaps,
    NflState,
    capture_once,
    check_lines,
    check_players,
    check_projections,
    check_state,
    check_trending,
    claims_eve,
    game_day,
    later_weeks,
)
from ontheclock.inseason.health import Health, health, judge
from ontheclock.inseason.schedule import kickoffs_from
from ontheclock.inseason.service import CaptureLoop, running
from ontheclock.inseason.store import Capture, CaptureError, CaptureStore, line_hash
from ontheclock.main import create_app
from ontheclock.waivers.matchup import Game, GameLines, WeekLines
from tests.conftest import FakeSleeperAPI

# Thursday of week 3 of a made-up 2027 season.
WEEK3 = datetime(2027, 9, 23, 14, 0, tzinfo=UTC)
HOUR = timedelta(hours=1)
ADMIN_TOKEN = "admin-token-0123456789-abcdefghijklmnopqrstuvw"


def week_rows(
    week: int | None, *, n: int = 150, season: str = "2027", bump: float = 0.0
) -> list[dict[str, Any]]:
    """``n`` rows with points and as many without (which are not kept)."""
    rows = []
    for i in range(2 * n):
        stats: dict[str, Any] = {"gp": 1.0}
        if i < n:
            stats |= {"pts_ppr": 10.0 + i / 10 + bump, "rec": 3.0}
        rows.append(
            {
                "player_id": str(1000 + i),
                "stats": stats,
                "season": season,
                "week": week,
                "category": "proj",
                "company": "rotowire",
                "updated_at": 1_790_000_000_000 + i,
                "player": {"injury_status": "Questionable" if i == 0 else None, "team": "SEA"},
            }
        )
    return rows


def players(n: int = 600, *, hurt: str | None = None) -> dict[str, Any]:
    found: dict[str, Any] = {
        str(2000 + i): {
            "first_name": "Made",
            "last_name": f"Up{i}",
            "position": "WR",
            "fantasy_positions": ["WR"],
            "team": "KC",
            "active": True,
            "injury_status": hurt if i == 0 else None,
            "news_updated": 1_790_000_000_000 + i,
            "college": "Somewhere",  # not kept
            "height": "72",
        }
        for i in range(n)
    }
    found["9001"] = {"position": "LB", "fantasy_positions": ["LB"], "team": "KC"}  # not fantasy
    found["9002"] = {"position": "QB", "fantasy_positions": ["QB"], "team": None}  # retired
    return found


def state(season_type: str = "regular", week: int = 3, season: str = "2027") -> dict[str, Any]:
    return {
        "season": season,
        "season_type": season_type,
        "week": week,
        "display_week": week,
        "leg": week,
        "previous_season": str(int(season) - 1),
        "season_start_date": f"{season}-09-09",
    }


def line(player: str, *, sport: str = "nfl", value: float = 55.5, **extra: Any) -> dict[str, Any]:
    """A line in the shape of Sleeper's ``/lines/available``, made up."""
    option = {
        "sport": sport,
        "subject_id": player,
        "outcome_value": value,
        "payout_multiplier": "1.78",
        "status": "active",
        "subject_team": "SEA",
    }
    return {
        "subject_id": player,
        "game_id": "202710309",
        "wager_type": "receiving_yards",
        "line_type": "normal",
        "game_status": "pre_game",
        "status": "active",
        "sport": sport,
        "updated_at": 1_790_000_000_000,
        "options": [option | {"outcome": "under"}, option | {"outcome": "over"}],
        "recent_performance": {"values": [{"value": 40.0}]},
        "pick_stats": {"popularity": 0.5},
    } | extra


class Clock:
    def __init__(self, start: datetime = WEEK3) -> None:
        self.now = start

    def __call__(self) -> datetime:
        return self.now


class Reader:
    """A stand-in for :class:`SleeperClient`: answers from ``answers`` and records calls."""

    def __init__(self, **answers: Any) -> None:
        self.answers: dict[str, Any] = {
            "state": state(),
            "season": week_rows(None),
            "players": players(),
            "add": [{"player_id": "2001", "count": 900}],
            "drop": [{"player_id": "2002", "count": 400}],
            "lines": [line("2001")],
        } | answers
        self.calls: list[str] = []

    def _answer(self, name: str) -> Any:
        self.calls.append(name)
        answer = self.answers.get(name)
        if isinstance(answer, BaseException):
            raise answer
        if answer == "hang":
            return asyncio.sleep(3600)
        return answer

    async def get_raw_nfl_state(self) -> Any:
        return await _maybe(self._answer("state"))

    async def get_raw_week_projections(self, season: str, week: int) -> Any:
        name = f"week{week}"
        if name not in self.answers:
            self.answers[name] = week_rows(week, season=season)
        return await _maybe(self._answer(name))

    async def get_raw_season_projections(self, season: str) -> Any:
        return await _maybe(self._answer("season"))

    async def get_raw_players(self) -> Any:
        return await _maybe(self._answer("players"))

    async def get_raw_trending(
        self, kind: str, *, lookback_hours: int = 24, limit: int = 100
    ) -> Any:
        assert (lookback_hours, limit) == (24, 100)
        return await _maybe(self._answer(kind))

    async def get_raw_lines(self) -> Any:
        return await _maybe(self._answer("lines"))


async def _maybe(answer: Any) -> Any:
    if asyncio.iscoroutine(answer):
        return await answer
    return answer


def run(reader: Reader, store: CaptureStore, clock: Clock, **kwargs: Any) -> list[str]:
    outcomes = asyncio.run(capture_once(reader, store, clock=clock, **kwargs))
    return [outcome.line() for outcome in outcomes]


# -------------------------------------------------------------------------- checks


def test_projections_keep_only_rows_with_points_as_sleeper_sent_them() -> None:
    checked = check_projections(week_rows(3), "2027", 3)
    assert checked.rows == 150
    assert checked.payload[0]["player"]["injury_status"] == "Questionable"
    assert checked.latest_update == datetime.fromtimestamp(1_790_000_000_149 / 1000, tz=UTC)


@pytest.mark.parametrize(
    ("raw", "problem"),
    [
        ({"rows": []}, "expected a list"),
        ([{"stats": {}}], "not projection rows"),
        (week_rows(3, n=MIN_PROJECTED_ROWS - 1), "only 99 rows"),
        (week_rows(4), "another week"),
        (week_rows(3, season="2026"), "another season"),
    ],
)
def test_projections_that_are_not_this_week_are_refused(raw: Any, problem: str) -> None:
    with pytest.raises(CaptureError, match=problem):
        check_projections(raw, "2027", 3)


def test_players_keep_fantasy_players_status_fields_only() -> None:
    checked = check_players(players(hurt="Out"))
    assert checked.rows == 600
    assert set(checked.payload) == {str(2000 + i) for i in range(600)}
    first = checked.payload["2000"]
    assert tuple(first) == PLAYER_FIELDS
    assert first["injury_status"] == "Out"
    with pytest.raises(CaptureError, match="fantasy players"):
        check_players(players(MIN_PLAYERS - 1))
    with pytest.raises(CaptureError, match="player list"):
        check_players([])


def test_trending_and_state_are_checked() -> None:
    assert check_trending([{"player_id": "1", "count": 3}]).rows == 1
    bad: Any
    for bad in ({}, [{"player_id": 1, "count": 3}], [{"player_id": "1", "count": True}]):
        with pytest.raises(CaptureError):
            check_trending(bad)
    found, checked = check_state(state())
    assert found == NflState("2027", "regular", 3)
    assert checked.info == "2027 regular 3"
    assert NflState.from_info(checked.info) == found
    for bad in (
        [],
        state() | {"season": 2027},
        state(season_type="playoffs"),
        state(week=40),
        state() | {"week": True},
        state() | {"extra": {"nested": 1}},
    ):
        with pytest.raises(CaptureError):
            check_state(bad)


# --------------------------------------------------------------------------- store


def record(
    store: CaptureStore, when: datetime, payload: Any = None, key: str = "2027/w03"
) -> Capture:
    payload = payload if payload is not None else [{"a": 1}]
    return store.record("week-projections", key, payload, when, rows=1)


def test_a_payload_is_saved_once_and_repeats_are_recorded(tmp_path: Path) -> None:
    store = CaptureStore(tmp_path)
    first = record(store, WEEK3)
    again = record(store, WEEK3 + HOUR)
    changed = record(store, WEEK3 + 2 * HOUR, [{"a": 2}])
    assert (first.status, again.status, changed.status) == ("saved", "unchanged", "saved")
    assert again.file == first.file == "week-projections/2027/w03/20270923T140000Z.json.gz"
    assert len(list(tmp_path.rglob("*.gz"))) == 2
    assert store.load(again) == [{"a": 1}]
    assert store.entries() == [first, again, changed]
    assert store.verify() == []


def test_the_record_is_a_hash_chain_that_shows_any_change(tmp_path: Path) -> None:
    store = CaptureStore(tmp_path)
    for hours in range(3):
        record(store, WEEK3 + hours * HOUR, [{"a": hours}])
    lines = store.manifest.read_text().splitlines()
    assert json.loads(lines[0])["prev"] == ""
    assert json.loads(lines[2])["prev"] == line_hash(lines[1])

    # Backdating a capture breaks the chain at the next line, and the order.
    forged = lines[1].replace("15:00:00", "13:30:00")
    store.manifest.write_text("\n".join([lines[0], forged, lines[2]]) + "\n")
    problems = store.verify()
    assert "line 3: the chain is broken" in problems
    assert "line 2: taken before the line above it" in problems
    # Dropping a line breaks it too.
    store.manifest.write_text("\n".join([lines[0], lines[2]]) + "\n")
    assert store.verify() == ["line 2: the chain is broken"]


def test_as_of_never_gives_a_later_capture(tmp_path: Path) -> None:
    store = CaptureStore(tmp_path)
    early = record(store, WEEK3, [{"a": 1}])
    record(store, WEEK3 + 5 * HOUR, [{"a": 2}])
    assert store.as_of("week-projections", "2027/w03", WEEK3 + 4 * HOUR) == early
    assert store.as_of("week-projections", "2027/w03", WEEK3 - HOUR) is None
    assert store.as_of("week-projections", "2027/w04", WEEK3 + 9 * HOUR) is None
    with pytest.raises(ValueError, match="time zone"):
        store.as_of("week-projections", "2027/w03", datetime(2027, 9, 23))  # noqa: DTZ001


def test_a_clock_behind_the_record_is_refused(tmp_path: Path) -> None:
    store = CaptureStore(tmp_path)
    record(store, WEEK3)
    with pytest.raises(CaptureError, match="clock is behind"):
        record(store, WEEK3 - HOUR, [{"b": 1}])


def test_files_outside_the_store_or_changed_are_refused(tmp_path: Path) -> None:
    store = CaptureStore(tmp_path / "captures")
    capture = record(store, WEEK3)
    for bad in ("../secret.gz", "/etc/passwd", "manifest.jsonl", "week-projections/../../x.gz"):
        with pytest.raises(CaptureError):
            store.path_of(bad)
    path = store.path_of(capture.file)
    path.write_bytes(gzip.compress(b'[{"a": 9}]'))
    with pytest.raises(CaptureError, match="does not match"):
        store.load(capture)


def test_the_store_stops_at_its_size_limit_and_keeps_free_disk(tmp_path: Path) -> None:
    store = CaptureStore(tmp_path, max_bytes=1)
    record(store, WEEK3)  # the first file is written: the store was empty
    with pytest.raises(CaptureError, match="limit"):
        record(store, WEEK3 + HOUR, [{"b": 1}])
    # A repeat needs no room, so it is still recorded.
    assert record(store, WEEK3 + 2 * HOUR).status == "unchanged"
    hungry = CaptureStore(tmp_path / "other", min_free_bytes=10**18)
    with pytest.raises(CaptureError, match="nearly full"):
        record(hungry, WEEK3)


def test_a_line_cut_off_by_a_crash_is_ignored_and_cut(tmp_path: Path) -> None:
    store = CaptureStore(tmp_path)
    first = record(store, WEEK3)
    with store.manifest.open("a") as handle:
        handle.write('{"takenAt": "2027-09-23T15:0')
    assert store.entries() == [first]
    assert store.cut_off_line is not None
    second = record(store, WEEK3 + HOUR, [{"b": 1}])
    assert store.entries() == [first, second]
    assert store.verify() == []


def test_a_whole_line_that_only_lost_its_newline_is_kept(tmp_path: Path) -> None:
    store = CaptureStore(tmp_path)
    first = record(store, WEEK3)
    store.manifest.write_text(store.manifest.read_text().rstrip("\n"))
    second = record(store, WEEK3 + HOUR, [{"b": 1}])
    assert store.entries() == [first, second]
    assert store.verify() == []


def test_a_bad_line_before_the_end_is_an_error(tmp_path: Path) -> None:
    store = CaptureStore(tmp_path)
    record(store, WEEK3)
    text = store.manifest.read_text()
    store.manifest.write_text("not json\n" + text)
    with pytest.raises(CaptureError, match="bad manifest line"):
        store.entries()


def test_one_run_at_a_time(tmp_path: Path) -> None:
    store = CaptureStore(tmp_path)
    with store.locked():
        with pytest.raises(SnapshotError, match="capture run is in progress"):
            asyncio.run(capture_once(Reader(), store, clock=Clock()))
        loop = CaptureLoop(Reader(), store, clock=Clock())
        outcomes = asyncio.run(loop.tick())
        assert outcomes is not None
        assert outcomes[0].line() == "all: failed (another capture run is in progress)"


# ----------------------------------------------------------------------------- run


def test_a_regular_season_run_takes_this_week_next_week_and_the_rest(tmp_path: Path) -> None:
    store, reader, clock = CaptureStore(tmp_path), Reader(), Clock()
    stamp = "20270923T140000Z.json.gz"
    assert run(reader, store, clock) == [
        "state nfl: saved (2027 regular 3)",
        f"week-projections 2027/w03: saved (150 rows, week-projections/2027/w03/{stamp})",
        f"week-projections 2027/w04: saved (150 rows, week-projections/2027/w04/{stamp})",
        f"season-projections 2027: saved (150 rows, season-projections/2027/{stamp})",
        f"players nfl: saved (600 rows, players/nfl/{stamp})",
        f"trending-add 24h: saved (1 rows, trending-add/24h/{stamp})",
        f"trending-drop 24h: saved (1 rows, trending-drop/24h/{stamp})",
        f"player-lines 2027/w03: saved (1 rows, player-lines/2027/w03/{stamp})",
    ] + [
        f"week-projections 2027/w{week:02d}: saved "
        f"(150 rows, week-projections/2027/w{week:02d}/{stamp})"
        for week in range(5, 11)
    ]
    assert store.verify() == []
    saved = store.last("players", "nfl")
    assert saved is not None
    assert "college" not in store.load(saved)["2000"]

    # An hour later only the calendar, the lines (a Thursday) and the next six later weeks.
    clock.now += HOUR
    reader.calls.clear()
    lines = run(reader, store, clock)
    assert reader.calls == ["state", "lines", *(f"week{week}" for week in range(11, 17))]
    assert lines[0] == "state nfl: too soon (2027 regular 3)"
    assert all("too soon" in line for line in lines[:7])
    assert lines[7] == "player-lines 2027/w03: unchanged (1 rows, " + (
        f"player-lines/2027/w03/{stamp})"
    )

    # Nine hours on: this week and trending again (unchanged: no new files); next week,
    # the season and the players wait for their day.
    clock.now += 8 * HOUR
    reader.calls.clear()
    lines = run(reader, store, clock)
    assert reader.calls == ["state", "week3", "add", "drop", "lines", "week17", "week18"]
    assert "week-projections 2027/w03: unchanged" in lines[1]
    assert len(list(tmp_path.rglob("*.gz"))) == 8 + 14


def test_the_calendar_decides_what_is_fetched(tmp_path: Path) -> None:
    reader = Reader(state=state("pre", 0))
    run(reader, CaptureStore(tmp_path / "pre"), Clock(datetime(2027, 8, 20, tzinfo=UTC)))
    assert reader.calls == [
        "state",
        "week1",
        "season",
        "players",
        "add",
        "drop",
        *(f"week{week}" for week in range(2, 8)),
    ]

    reader = Reader(state=state("regular", 18))
    run(reader, CaptureStore(tmp_path / "last"), Clock(datetime(2028, 1, 6, tzinfo=UTC)))
    assert reader.calls == ["state", "week18", "season", "players", "add", "drop", "lines"]

    reader = Reader(state=state("post", 1))
    lines = run(reader, CaptureStore(tmp_path / "post"), Clock(datetime(2028, 1, 20, tzinfo=UTC)))
    assert reader.calls == ["state"]
    assert lines == ["state nfl: saved (2027 post 1)"]


def test_outside_the_window_nothing_is_fetched(tmp_path: Path) -> None:
    reader = Reader()
    lines = run(reader, CaptureStore(tmp_path), Clock(datetime(2027, 3, 1, tzinfo=UTC)))
    assert lines == ["all: outside window (08-01 to 02-15)"]
    assert reader.calls == []
    run(reader, CaptureStore(tmp_path), Clock(datetime(2027, 3, 1, tzinfo=UTC)), window=None)
    assert reader.calls[0] == "state"


def dynasty_rows(season: str = "2027", n: int = 150) -> list[dict[str, Any]]:
    """Next season as Sleeper has it in spring: places on lists, no points; as many
    players on no list."""
    return [
        {
            "player_id": str(1000 + i),
            "stats": {"gp": 18.0, "adp_dynasty_ppr": float(i + 1) if i < n else 999.0},
            "season": season,
            "week": None,
        }
        for i in range(2 * n)
    ]


APRIL = datetime(2027, 4, 1, 12, 0, tzinfo=UTC)


@pytest.mark.parametrize("calendar", ["2026", "2027"])
def test_spring_saves_the_coming_season_whatever_the_calendar_says(
    tmp_path: Path, calendar: str
) -> None:
    store = CaptureStore(tmp_path)
    reader = Reader(state=state("off", 0, calendar), season=dynasty_rows())
    lines = run(reader, store, Clock(APRIL))
    assert lines[0].startswith("season-projections 2027: saved (150 rows")
    assert reader.calls == ["season"]
    assert [(e.kind, e.key) for e in store.entries()] == [("season-projections", "2027")]


@pytest.mark.parametrize(
    ("day", "fetched"),
    [
        (datetime(2027, 3, 31, 23, 0, tzinfo=UTC), False),
        (datetime(2027, 4, 1, tzinfo=UTC), True),
        (datetime(2027, 7, 31, 23, 0, tzinfo=UTC), True),
    ],
)
def test_the_spring_window(tmp_path: Path, day: datetime, fetched: bool) -> None:
    reader = Reader(season=dynasty_rows())
    run(reader, CaptureStore(tmp_path), Clock(day))
    assert reader.calls == (["season"] if fetched else [])


def test_spring_captures_are_a_week_apart_and_a_failure_is_retried(tmp_path: Path) -> None:
    store, clock = CaptureStore(tmp_path), Clock(APRIL)
    reader = Reader(season=ConnectionError("down"))
    assert "failed" in run(reader, store, clock)[0]
    assert store.entries() == []
    reader.answers["season"] = dynasty_rows()
    clock.now += HOUR
    assert "saved" in run(reader, store, clock)[0]
    clock.now += timedelta(days=7) - HOUR
    assert "too soon" in run(reader, store, clock)[0]
    clock.now += HOUR
    assert "unchanged" in run(reader, store, clock)[0]


def test_spring_captures_respect_the_size_limit(tmp_path: Path) -> None:
    store, clock = CaptureStore(tmp_path, max_bytes=1), Clock(APRIL)
    run(Reader(season=dynasty_rows()), store, clock)  # the first file: the store was empty
    clock.now += timedelta(days=7)
    lines = run(Reader(season=dynasty_rows(n=160)), store, clock)
    assert "failed" in lines[0]
    assert "limit" in lines[0]
    assert len(store.entries()) == 1


def test_rows_on_a_dynasty_list_are_kept_only_in_spring() -> None:
    raw = dynasty_rows()
    assert check_projections(raw, "2027", None, keep_listed=True).rows == 150
    with pytest.raises(CaptureError, match="only 0 rows with projected points"):
        check_projections(raw, "2027", None)


def test_the_spring_capture_is_what_health_owes_from_april_to_july(tmp_path: Path) -> None:
    store = CaptureStore(tmp_path)
    assert health(store, APRIL).status == "off"  # nothing owed on the first day
    assert judge([], APRIL + timedelta(days=8)).status == "off"
    late = judge([], APRIL + timedelta(days=9))
    assert late.status == "late"
    assert "2027 season projections not saved" in late.note
    run(Reader(season=dynasty_rows()), store, Clock(APRIL + timedelta(days=30)))
    assert health(store, APRIL + timedelta(days=39)).status == "ok"
    assert judge(store.entries(), APRIL + timedelta(days=39, hours=13)).status == "late"


def test_another_seasons_or_kinds_capture_does_not_count_in_spring() -> None:
    may = datetime(2027, 5, 10, tzinfo=UTC)
    others = [
        capture("season-projections", "2026", may - HOUR),
        capture("state", "nfl", may - HOUR, "2027 off 0"),
    ]
    assert judge(others, may).status == "late"


def test_a_player_only_on_the_superflex_list_is_kept() -> None:
    rows = dynasty_rows()
    rows[200]["stats"] = {"adp_dynasty_ppr": 999.0, "adp_dynasty_2qb": 12.0}
    assert check_projections(rows, "2027", None, keep_listed=True).rows == 151


def test_one_failure_does_not_stop_the_rest_and_is_retried_next_run(tmp_path: Path) -> None:
    store, clock = CaptureStore(tmp_path), Clock()
    reader = Reader(week3=week_rows(3, n=5), players=RuntimeError("Sleeper said 503"), add="hang")
    lines = run(reader, store, clock, timeout_seconds=0.05)
    assert lines[1].startswith("week-projections 2027/w03: failed (only 5 rows")
    assert lines[2].startswith("week-projections 2027/w04: saved")
    assert lines[4] == "players nfl: failed (RuntimeError: Sleeper said 503)"
    assert lines[5] == "trending-add 24h: failed (no answer within 0.05 s)"
    assert lines[6].startswith("trending-drop 24h: saved")
    assert store.last("players", "nfl") is None  # a failure keeps nothing

    reader.answers |= {"week3": week_rows(3), "players": players(), "add": []}
    clock.now += HOUR
    lines = run(reader, store, clock)
    assert [line.split(":")[0] for line in lines[:7] if ": saved" in line] == [
        "week-projections 2027/w03",
        "players nfl",
        "trending-add 24h",
    ]


def test_a_calendar_that_cannot_be_read_stops_the_run(tmp_path: Path) -> None:
    for answer in (RuntimeError("down"), {"season": "x"}):
        reader = Reader(state=answer)
        lines = run(reader, CaptureStore(tmp_path), Clock())
        assert len(lines) == 1
        assert lines[0].startswith("state nfl: failed")
        assert reader.calls == ["state"]


def test_a_new_week_is_kept_at_once(tmp_path: Path) -> None:
    store, reader, clock = CaptureStore(tmp_path), Reader(), Clock()
    run(reader, store, clock)
    clock.now += HOUR
    reader.answers["state"] = state(week=4)
    lines = run(reader, store, clock, gaps=Gaps())
    assert lines[0] == "state nfl: saved (2027 regular 4)"
    # Week 4 was fetched as next week an hour ago, week 5 as a later week.
    assert lines[1].startswith("week-projections 2027/w04: too soon")
    assert lines[2].startswith("week-projections 2027/w05: too soon")


# --------------------------------------------------------------------- later weeks


@pytest.mark.parametrize(
    ("season_type", "week", "due"),
    [
        ("pre", 0, range(2, 19)),
        ("pre", 3, range(2, 19)),
        ("regular", 1, range(3, 19)),
        ("regular", 16, range(18, 19)),
        ("regular", 17, range(0)),
        ("regular", 18, range(0)),
        ("post", 1, range(0)),
        ("off", 0, range(0)),
    ],
)
def test_which_later_weeks_are_read(season_type: str, week: int, due: range) -> None:
    assert list(later_weeks(NflState("2027", season_type, week))) == list(due)


def week_calls(reader: Reader, now: int = 1) -> list[int]:
    """The later weeks read since the last clear."""
    found = [int(c[4:]) for c in reader.calls if c.startswith("week")]
    return [week for week in found if week > now + 1]


def test_sixteen_later_weeks_are_read_six_a_run_oldest_first(tmp_path: Path) -> None:
    store, reader, clock = CaptureStore(tmp_path), Reader(state=state(week=1)), Clock()
    seen = []
    for _ in range(4):
        reader.calls.clear()
        run(reader, store, clock)
        seen.append(week_calls(reader))
        clock.now += HOUR
    assert seen == [list(range(3, 9)), list(range(9, 15)), list(range(15, 19)), []]
    assert LATER_WEEKS_PER_RUN == 6

    # 47 hours after the first run its six are due again, and no others yet.
    clock.now = WEEK3 + timedelta(hours=46)
    reader.calls.clear()
    run(reader, store, clock)
    assert week_calls(reader) == []
    clock.now = WEEK3 + timedelta(hours=47)
    reader.calls.clear()
    run(reader, store, clock)
    assert week_calls(reader) == list(range(3, 9))


def test_a_later_weeks_newest_copy_says_when_it_is_due(tmp_path: Path) -> None:
    store, reader, clock = CaptureStore(tmp_path), Reader(state=state(week=1)), Clock()
    record(store, WEEK3 - timedelta(hours=100), key="2027/w03")
    for week in range(4, 19):
        record(store, WEEK3 - timedelta(hours=60), [{"w": week}], key=f"2027/w{week:02d}")
    record(store, WEEK3 - timedelta(hours=10), [{"a": 2}], key="2027/w03")
    run(reader, store, clock)
    # Week 3 was saved 10 hours ago, so it takes none of the six places.
    assert week_calls(reader) == list(range(4, 10))


def test_the_oldest_later_copies_are_read_first(tmp_path: Path) -> None:
    store, reader, clock = CaptureStore(tmp_path), Reader(state=state(week=1)), Clock()
    # The higher the week, the older its copy: the reverse of week order.
    for age, week in zip(range(65, 49, -1), range(18, 2, -1), strict=True):
        record(store, WEEK3 - timedelta(hours=age), [{"w": week}], key=f"2027/w{week:02d}")
    run(reader, store, clock)
    assert week_calls(reader) == [18, 17, 16, 15, 14, 13]


@pytest.mark.parametrize(
    ("now", "eve"),
    [
        (datetime(2027, 9, 28, 23, 59, tzinfo=UTC), datetime(2027, 9, 22, tzinfo=UTC)),
        (datetime(2027, 9, 29, 0, 0, tzinfo=UTC), datetime(2027, 9, 29, tzinfo=UTC)),
        (datetime(2027, 10, 5, 12, 0, tzinfo=UTC), datetime(2027, 9, 29, tzinfo=UTC)),
    ],
)
def test_the_claims_eve_is_the_last_wednesday(now: datetime, eve: datetime) -> None:
    assert claims_eve(now) == eve


def test_every_later_week_is_read_again_before_wednesdays_claims(tmp_path: Path) -> None:
    store, reader = CaptureStore(tmp_path), Reader(state=state(week=1))
    wednesday = datetime(2027, 9, 29, tzinfo=UTC)
    # Copies an hour old when Wednesday starts: far from their 47 hours.
    for week in range(3, 19):
        record(store, wednesday - HOUR, [{"w": week}], key=f"2027/w{week:02d}")
    clock = Clock()
    seen = []
    for hours in (-0.5, 0, 1, 2, 3):
        clock.now = wednesday + hours * HOUR
        reader.calls.clear()
        run(reader, store, clock)
        seen.append(week_calls(reader))
    assert seen == [[], list(range(3, 9)), list(range(9, 15)), list(range(15, 19)), []]


def test_a_failed_later_week_does_not_block_the_others(tmp_path: Path) -> None:
    store, clock = CaptureStore(tmp_path), Clock()
    reader = Reader(state=state(week=1), week4=ConnectionError("down"))
    lines = run(reader, store, clock)
    assert any(line.startswith("week-projections 2027/w04: failed") for line in lines)
    assert store.last("week-projections", "2027/w08") is not None
    for _ in range(2):
        clock.now += HOUR
        run(reader, store, clock)
    assert store.last("week-projections", "2027/w18") is not None
    assert store.last("week-projections", "2027/w04") is None
    del reader.answers["week4"]
    clock.now += HOUR
    reader.calls.clear()
    run(reader, store, clock)
    assert week_calls(reader) == [4]


def test_a_filling_store_keeps_later_weeks_once_a_week(tmp_path: Path) -> None:
    store, reader, clock = CaptureStore(tmp_path), Reader(state=state(week=13)), Clock()
    run(reader, store, clock)  # weeks 15 to 18
    store.max_bytes = int(store.stored_bytes() / LATER_WEEKS_THIN_SHARE)
    clock.now += timedelta(hours=50)
    reader.calls.clear()
    lines = run(reader, store, clock)
    assert week_calls(reader, 13) == []
    assert any("one copy of each later week per NFL week" in line for line in lines)

    reader.answers["state"] = state(week=14)
    store.max_bytes = int(store.stored_bytes() / LATER_WEEKS_THIN_SHARE)
    clock.now += timedelta(days=5)
    reader.calls.clear()
    run(reader, store, clock)
    assert week_calls(reader, 14) == [16, 17, 18]


def test_a_filling_store_does_not_read_again_on_wednesday(tmp_path: Path) -> None:
    store, reader, clock = CaptureStore(tmp_path), Reader(state=state(week=13)), Clock()
    run(reader, store, clock)  # Thursday: weeks 15 to 18
    store.max_bytes = int(store.stored_bytes() / LATER_WEEKS_THIN_SHARE)
    clock.now = datetime(2027, 9, 29, 1, 0, tzinfo=UTC)  # the next Wednesday
    reader.calls.clear()
    run(reader, store, clock)
    assert week_calls(reader, 13) == []


def test_as_of_on_a_later_week_never_gives_a_later_capture(tmp_path: Path) -> None:
    store, clock = CaptureStore(tmp_path), Clock()
    reader = Reader(state=state(week=13), week17=week_rows(17))
    run(reader, store, clock)
    first = store.last("week-projections", "2027/w17")
    clock.now += timedelta(hours=47)
    reader.answers["week17"] = week_rows(17, bump=1.0)
    run(reader, store, clock)
    second = store.last("week-projections", "2027/w17")
    assert first is not None
    assert second is not None
    assert first != second
    key = "2027/w17"
    assert store.as_of("week-projections", key, WEEK3 - HOUR) is None
    assert store.as_of("week-projections", key, second.taken_at - HOUR) == first
    assert store.as_of("week-projections", key, second.taken_at) == second


GZIPPED_BYTES = {
    "player-lines": 18_000,
    "state": 300,
    "week-projections": 77_000,
    "season-projections": 92_000,
    "players": 86_000,
    "trending-add": 2_000,
    "trending-drop": 2_000,
}
"""Trimmed and gzipped, measured on Sleeper's 2026 answers (December 2026)."""


class SimulatedStore(CaptureStore):
    """Keeps the manifest in memory and only counts bytes. Every read is taken to differ
    from the last, the most the schedule could ever store."""

    def __init__(self, root: Path) -> None:
        super().__init__(root)
        self.held: dict[tuple[str, str], list[Capture]] = {}
        self.all: list[Capture] = []
        self.total = 0

    def entries(self, kind: Any = None, key: str | None = None) -> list[Capture]:
        if kind is None:
            return self.all
        return self.held.get((kind, str(key)), [])

    def stored_bytes(self) -> int:
        return self.total

    def record(self, kind: Any, key: str, payload: Any, taken_at: datetime, **kw: Any) -> Capture:
        assert self.total < self.max_bytes, "the store filled up"
        self.total += GZIPPED_BYTES[kind]
        found = capture(kind, key, taken_at, kw.get("info", ""))
        self.held.setdefault((kind, key), []).append(found)
        self.all.append(found)
        return found


@pytest.mark.timeout(120)  # thousands of runs: too slow for the usual limit on a busy runner
def test_a_full_season_fits_under_the_size_limit(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    async def inline(work: Any, /, *args: Any, **kwargs: Any) -> Any:
        return work(*args, **kwargs)

    # Nothing here blocks, and handing each step to a thread is most of the time taken.
    monkeypatch.setattr(asyncio, "to_thread", inline)
    # From the day the real store started (14 December 2026): its 2026 files count too.
    store, clock = SimulatedStore(tmp_path), Clock(datetime(2026, 12, 14, 23, tzinfo=UTC))
    assert store.max_bytes == Settings().captures_max_mb * 1_000_000 == 300_000_000
    reader = Reader(season=week_rows(None, season="2026"))

    def kickoff_week(year: int) -> datetime:
        return datetime(year, 9, 8 if year == 2026 else 7, tzinfo=UTC)

    async def kickoffs(season: int, week: int) -> list[datetime]:
        tuesday = kickoff_week(season) + timedelta(weeks=week - 1)
        days = (2, 5, 6) if week < 15 else (2, 4, 5, 6)  # December Saturdays
        return [tuesday + timedelta(days=d, hours=17) for d in days]

    most = 0

    async def season() -> None:
        nonlocal most
        while clock.now < datetime(2028, 2, 16, tzinfo=UTC):
            year = 2026 if clock.now < datetime(2027, 3, 1, tzinfo=UTC) else 2027
            if reader.answers["season"][0]["season"] != str(year):
                # The new year's rows, for this year's weeks too.
                for name in [n for n in reader.answers if n.startswith("week")]:
                    del reader.answers[name]
                reader.answers["season"] = week_rows(None, season=str(year))
            if clock.now < kickoff_week(year):
                reader.answers["state"] = state("pre", 1, str(year))
            else:
                week = (clock.now - kickoff_week(year)).days // 7 + 1
                reader.answers["state"] = state(
                    "regular" if week <= 18 else "post", min(week, 18), str(year)
                )
            reader.calls.clear()
            out = await capture_once(reader, store, clock=clock, kickoffs=kickoffs)
            assert not [o.line() for o in out if o.status == "failed"]
            most = max(most, sum(c.startswith("week") for c in reader.calls))
            clock.now += HOUR

    asyncio.run(season())
    later = sum(c.kind == "week-projections" for c in store.all)
    size = sum(c.kind == "player-lines" for c in store.all) * GZIPPED_BYTES["player-lines"]
    with capsys.disabled():
        print(
            f"\n2027 season: {store.total / 1e6:.0f} MB, {later} weekly copies, "
            f"{size / 1e6:.0f} MB of player lines"
        )
    assert most <= LATER_WEEKS_PER_RUN + 2
    # Never at the 75% mark, where later weeks and player lines start to thin out
    # (simulated worst case: every read differs).
    assert store.total < LATER_WEEKS_THIN_SHARE * store.max_bytes
    # Every week has a copy from the preseason on.
    assert all(store.entries("week-projections", f"2027/w{w:02d}") for w in range(1, 19))


# -------------------------------------------------------------------------- health


def capture(kind: str, key: str, when: datetime, info: str = "") -> Capture:
    return Capture(
        taken_at=when,
        kind=kind,  # type: ignore[arg-type]
        key=key,
        status="saved",
        sha256="0" * 64,
        file="x.json.gz",
        rows=1,
        latest_update=None,
        info=info,
    )


def season_record(weeks: range, *, skip: tuple[int, ...] = ()) -> list[Capture]:
    """A capture per day of each week (projections every day; players every day)."""
    found = []
    for week in weeks:
        for day in range(7):
            when = WEEK3 + timedelta(days=7 * (week - 3) + day)
            found.append(capture("state", "nfl", when, f"2027 regular {week}"))
            if week not in skip:
                found.append(capture("week-projections", f"2027/w{week:02d}", when))
            found.append(capture("players", "nfl", when))
    return found


def test_health_is_ok_while_every_week_is_kept() -> None:
    entries = season_record(range(3, 8))
    now = entries[-1].taken_at + HOUR
    assert judge(entries, now).status == "ok"
    assert judge(entries, now).note == "2027 week 7"


def test_a_missed_week_or_a_stale_capture_is_late() -> None:
    entries = season_record(range(3, 8), skip=(5,))
    found = judge(entries, entries[-1].taken_at + HOUR)
    assert found == judge(entries, entries[-1].taken_at + HOUR)
    assert found.status == "late"
    assert found.note == "missed week 5"

    entries = season_record(range(3, 5))
    later = entries[-1].taken_at + timedelta(hours=31)
    state_now = capture("state", "nfl", later, "2027 regular 4")
    found = judge([*entries, state_now], later)
    assert found.status == "late"
    assert found.note == "week 4 projections not saved in 30 h"
    found = judge([*entries, state_now], entries[-1].taken_at + timedelta(hours=51))
    assert "player status not saved in 50 h" in found.note


def test_copies_taken_far_ahead_do_not_hide_a_missed_week() -> None:
    entries = season_record(range(3, 8), skip=(5,))
    ahead = capture("week-projections", "2027/w05", WEEK3)  # read during week 3
    found = judge([ahead, *entries], entries[-1].taken_at + HOUR)
    assert found.note == "missed week 5"
    # Saved while it was next week: not missed.
    near = capture("week-projections", "2027/w05", WEEK3 + timedelta(days=8))
    assert judge([near, *entries], entries[-1].taken_at + HOUR).status == "ok"


def test_a_preseason_copy_counts_for_week_one() -> None:
    august = datetime(2027, 8, 20, tzinfo=UTC)
    opening = datetime(2027, 9, 9, tzinfo=UTC)
    second = opening + timedelta(days=7)
    entries = [
        capture("state", "nfl", august, "2027 pre 1"),
        capture("week-projections", "2027/w01", august),
        capture("state", "nfl", opening, "2027 regular 1"),
        capture("state", "nfl", second, "2027 regular 2"),
        capture("week-projections", "2027/w02", second),
        capture("players", "nfl", second),
    ]
    assert judge(entries, second + HOUR) == Health("ok", "2027 week 2")


def test_no_calendar_read_in_season_is_late_and_out_of_season_is_off() -> None:
    assert judge([], datetime(2027, 10, 1, tzinfo=UTC)).status == "late"
    assert (
        judge([], datetime(2027, 10, 1, tzinfo=UTC)).note == "Sleeper's NFL calendar not read ever"
    )
    assert judge([], datetime(2027, 1, 10, 20, tzinfo=UTC)).status == "late"  # week 18's Sunday
    assert judge([], datetime(2027, 3, 1, tzinfo=UTC)).status == "off"
    old = [capture("state", "nfl", WEEK3, "2027 regular 3")]
    assert judge(old, WEEK3 + timedelta(hours=37)).status == "late"
    offseason = [capture("state", "nfl", datetime(2028, 3, 1, tzinfo=UTC), "2027 off 0")]
    assert judge(offseason, datetime(2028, 3, 1, 5, tzinfo=UTC)).status == "off"
    preseason = [capture("state", "nfl", datetime(2027, 8, 20, tzinfo=UTC), "2027 pre 0")]
    # In August this year's season projections are owed, whatever the calendar says.
    assert judge(preseason, datetime(2027, 8, 20, 5, tzinfo=UTC)).status == "late"


def test_a_store_near_its_limit_is_full(tmp_path: Path) -> None:
    store = CaptureStore(tmp_path, max_bytes=10)
    record(store, WEEK3)
    assert health(store, WEEK3).status == "full"


def test_health_from_a_real_run(tmp_path: Path) -> None:
    store, reader, clock = CaptureStore(tmp_path), Reader(), Clock()
    run(reader, store, clock)
    assert health(store, clock.now).status == "ok"


# ---------------------------------------------------------------------- the loop


def test_the_loop_waits_for_a_draft_but_not_forever(tmp_path: Path) -> None:
    drafts = [1]
    clock = Clock()
    loop = CaptureLoop(Reader(), CaptureStore(tmp_path), busy=lambda: drafts[0], clock=clock)
    assert asyncio.run(loop.tick()) is None
    clock.now += 3 * HOUR
    assert asyncio.run(loop.tick()) is None
    clock.now += 2 * HOUR  # past max_defer: runs anyway
    outcomes = asyncio.run(loop.tick())
    assert outcomes is not None
    assert outcomes[0].status == "saved"
    assert loop.last_run_at == clock.now
    drafts[0] = 0
    clock.now += HOUR
    assert asyncio.run(loop.tick()) is not None


def test_a_run_that_hangs_is_cut_off(tmp_path: Path) -> None:
    loop = CaptureLoop(
        Reader(state="hang"), CaptureStore(tmp_path), clock=Clock(), run_timeout_seconds=0.05
    )
    outcomes = asyncio.run(loop.tick())
    assert outcomes is not None
    assert [outcome.line() for outcome in outcomes] == ["all: failed (run over 0.05 s)"]


def test_the_loop_keeps_going_after_a_bug_and_stops_when_closed(tmp_path: Path) -> None:
    calls = []

    class Broken(CaptureLoop):
        async def tick(self) -> None:
            calls.append(1)
            raise ZeroDivisionError

    async def main() -> None:
        loop = Broken(
            Reader(), CaptureStore(tmp_path), interval_seconds=0.01, first_delay_seconds=0
        )
        async with running(loop):
            await asyncio.sleep(0.1)
        async with running(None) as nothing:
            assert nothing is None

    asyncio.run(main())
    assert len(calls) >= 3


def test_health_is_cached_and_survives_a_broken_manifest(tmp_path: Path) -> None:
    store = CaptureStore(tmp_path)
    loop = CaptureLoop(Reader(), store, clock=Clock(datetime(2027, 3, 1, tzinfo=UTC)))
    store.record("player-lines", "2027/w03", [], WEEK3, rows=0)
    assert loop.health().status == "off"
    assert loop.lines_at != ""
    store.manifest.write_text("junk\nmore junk\n")
    assert loop.health().status == "off"  # cached
    loop._health = None
    assert loop.health() == Health("late", "cannot read the captures; see the admin route")
    assert loop.lines_at == ""  # not the time from before


@pytest.mark.parametrize(
    "damage",
    [
        pytest.param(b"\xff\xfe not utf-8\n", id="not-utf-8"),
        pytest.param(b"x" * 64, id="too-large"),
    ],
)
def test_a_damaged_manifest_never_breaks_or_leaks_through_health(
    tmp_path: Path, damage: bytes, monkeypatch: pytest.MonkeyPatch
) -> None:
    store = CaptureStore(tmp_path / "secret-folder")
    record(store, WEEK3)
    with store.manifest.open("ab") as handle:
        handle.write(damage)
    monkeypatch.setattr(
        store_module, "MAX_MANIFEST_BYTES", 100 if damage.startswith(b"x") else 10**6
    )
    with pytest.raises(CaptureError):
        store.entries()
    loop = CaptureLoop(Reader(), store, clock=Clock())
    found = loop.health()
    assert found.status == "late"
    assert "secret-folder" not in found.note
    assert loop.head == ""


def test_the_head_is_the_last_line_hash(tmp_path: Path) -> None:
    store = CaptureStore(tmp_path)
    assert store.head() == ""
    record(store, WEEK3)
    record(store, WEEK3 + HOUR, [{"b": 1}])
    assert store.head() == line_hash(store.manifest.read_text().splitlines()[-1])
    # A rebuilt record with the same chain but other content ends elsewhere.
    before = store.head()
    rebuilt = CaptureStore(tmp_path / "rebuilt")
    record(rebuilt, WEEK3)
    record(rebuilt, WEEK3 + HOUR, [{"b": 2}])
    assert rebuilt.verify() == []
    assert rebuilt.head() != before


def test_an_oversized_file_is_refused_on_read(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    store = CaptureStore(tmp_path)
    capture = record(store, WEEK3, [{"a": "x" * 100}])
    monkeypatch.setattr(store_module, "MAX_FILE_BYTES", 50)
    with pytest.raises(CaptureError, match="too large"):
        store.load(capture)


def test_an_existing_file_is_never_overwritten(tmp_path: Path) -> None:
    store = CaptureStore(tmp_path)
    target = tmp_path / "week-projections/2027/w03/20270923T140000Z.json.gz"
    target.parent.mkdir(parents=True)
    target.write_bytes(b"someone else's")
    with pytest.raises(CaptureError, match="already exists"):
        record(store, WEEK3)
    assert target.read_bytes() == b"someone else's"
    assert store.entries() == []


def test_the_info_note_is_capped(tmp_path: Path) -> None:
    store = CaptureStore(tmp_path)
    capture = store.record("state", "nfl", {"a": 1}, WEEK3, rows=1, info="x" * 500)
    assert capture.info == "x" * 80
    assert store.entries()[0].info == "x" * 80
    assert len(store.manifest.read_text()) < 600


# ------------------------------------------------------------------- the client


def test_the_client_asks_the_right_places(fake_sleeper: FakeSleeperAPI) -> None:
    seen: list[httpx.URL] = []

    def answer(request: httpx.Request) -> httpx.Response:
        seen.append(request.url)
        return httpx.Response(200, json=[])

    fake_sleeper.router.get(url__startswith=f"{DEFAULT_WEEKLY_PROJECTIONS_URL}/projections/").mock(
        side_effect=answer
    )
    fake_sleeper.responses["/state/nfl"] = state()
    fake_sleeper.responses["/players/nfl/trending/add"] = [{"player_id": "1", "count": 2}]
    fake_sleeper.router.get(url__startswith="https://api.sleeper.com/lines/").mock(
        side_effect=answer
    )

    async def main() -> None:
        async with SleeperClient() as client:
            assert await client.get_raw_lines() == []
            assert await client.get_raw_week_projections("2027", 3) == []
            assert (await client.get_raw_nfl_state())["week"] == 3
            assert await client.get_raw_trending("add", lookback_hours=24, limit=100) == [
                {"player_id": "1", "count": 2}
            ]
            with pytest.raises(ValueError, match="week"):
                await client.get_raw_week_projections("2027", 19)
            with pytest.raises(ValueError, match="kind"):
                await client.get_raw_trending("hot")
            with pytest.raises(ValueError, match="limit"):
                await client.get_raw_trending("add", limit=500)

    asyncio.run(main())
    assert [url.path for url in seen] == ["/lines/available", "/projections/nfl/2027/3"]
    assert "_" in seen[0].params
    seen.pop(0)
    query = dict(seen[0].params.multi_items())
    assert query["season_type"] == "regular"
    assert "_" in query  # never answered from a shared cache
    assert seen[0].params.get_list("position[]") == ["QB", "RB", "WR", "TE", "K", "DEF"]
    assert fake_sleeper.calls == ["/state/nfl", "/players/nfl/trending/add"]


# --------------------------------------------------------------------- the server


@pytest.fixture
def server(fake_sleeper: FakeSleeperAPI, tmp_path: Path) -> Iterator[TestClient]:
    settings = Settings(
        environment="test",
        captures_dir=tmp_path / "captures",
        admin_token=SecretStr(ADMIN_TOKEN),
        api_requests_per_minute=100_000,
    )
    with TestClient(create_app(settings)) as client:
        yield client


def admin(token: str = ADMIN_TOKEN) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def test_the_server_runs_the_loop_and_reports_its_health(
    server: TestClient, tmp_path: Path
) -> None:
    loop = server.app.state.captures  # type: ignore[attr-defined]
    assert isinstance(loop, CaptureLoop)
    assert loop.store.root == tmp_path / "captures"
    assert server.get("/healthz").json()["captures"] in ("off", "late")

    loop.clock = Clock()
    loop.reader = Reader()
    asyncio.run(loop.tick())
    health_now = server.get("/healthz").json()
    assert (health_now["captures"], health_now["capturesNote"]) == ("ok", "2027 week 3")
    assert health_now["capturesHead"] == loop.store.head() != ""
    assert health_now["capturesLinesAt"] == "2027-09-23T14:00+00:00"

    assert server.get("/api/v1/admin/captures").status_code == 401
    body = server.get("/api/v1/admin/captures", headers=admin()).json()
    assert body["health"] == {"status": "ok", "note": "2027 week 3"}
    assert body["chainProblems"] == []
    assert body["head"] == loop.store.head()
    assert body["total"] == 14  # six later weeks after the rest
    assert body["lastRun"][0] == "state nfl: saved (2027 regular 3)"
    assert body["entries"][1]["kind"] == "week-projections"
    assert (
        server.get("/api/v1/admin/captures?since=6", headers=admin()).json()["entries"][0]["kind"]
        == "trending-drop"
    )

    path = body["entries"][1]["file"]
    got = server.get("/api/v1/admin/captures/file", params={"path": path}, headers=admin())
    assert got.status_code == 200
    assert len(json.loads(gzip.decompress(got.content))) == 150
    for bad in ("../../etc/passwd", "manifest.jsonl", "nothing/here.json.gz"):
        missing = server.get("/api/v1/admin/captures/file", params={"path": bad}, headers=admin())
        assert missing.status_code == 404
        assert str(tmp_path) not in missing.text


def test_without_a_folder_the_server_captures_nothing(fake_sleeper: FakeSleeperAPI) -> None:
    settings = Settings(environment="test", admin_token=SecretStr(ADMIN_TOKEN))
    with TestClient(create_app(settings)) as client:
        assert client.get("/healthz").json()["captures"] == "disabled"
        assert client.get("/healthz").json()["capturesNote"] == ""
        assert client.get("/healthz").json()["capturesHead"] == ""
        assert client.get("/healthz").json()["capturesLinesAt"] == ""
        assert client.get("/api/v1/admin/captures", headers=admin()).status_code == 404


# ------------------------------------------------------------------------ the command


def test_the_command_captures_and_lists(
    fake_sleeper: FakeSleeperAPI,
    capsys: pytest.CaptureFixture[str],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(sleeper_cli, "_snapshot_now", Clock())
    fake_sleeper.responses |= {
        "/state/nfl": state(),
        "/players/nfl": players(),
        "/players/nfl/trending/add": [],
        "/players/nfl/trending/drop": [],
    }
    fake_sleeper.router.get(url__startswith=f"{DEFAULT_WEEKLY_PROJECTIONS_URL}/projections/").mock(
        side_effect=lambda request: httpx.Response(
            200, json=week_rows(int(request.url.path.rsplit("/", 1)[1]))
        )
    )
    fake_sleeper.router.get(url__startswith="https://api.sleeper.com/projections/").mock(
        return_value=httpx.Response(200, json=week_rows(None))
    )
    fake_sleeper.router.get(url__startswith="https://api.sleeper.com/lines/").mock(
        return_value=httpx.Response(200, json=[line("2001")])
    )
    out = tmp_path / "captures"
    assert cli.main(["sleeper", "captures", "--out", str(out)]) == 0
    lines = capsys.readouterr().out.splitlines()
    assert len(lines) == 14
    assert all(": saved" in line for line in lines)

    assert cli.main(["sleeper", "captures", "--out", str(out), "--list"]) == 0
    listed = capsys.readouterr().out.splitlines()
    assert listed[0].startswith("2027-09-23 14:00 UTC  state")
    assert listed[-2] == "14 captures; health: ok (2027 week 3)"
    assert listed[-1] == "record: whole"
    assert DEFAULT_BASE_URL.startswith("https://api.sleeper.app")


# -------------------------------------------------------------------- player lines


def test_lines_keep_only_nfl_and_only_what_is_priced() -> None:
    missing = line("3")
    del missing["game_id"]
    no_price = line("4")
    del no_price["options"][0]["payout_multiplier"]
    raw = [line("2"), line("9", sport="nba"), line("1"), missing, no_price, "junk"]
    checked = check_lines(raw)
    assert checked.rows == 2
    assert checked.info == "2 skipped"
    assert checked.latest_update == datetime.fromtimestamp(1_790_000_000, tz=UTC)
    side = {"outcome_value": 55.5, "payout_multiplier": "1.78"}
    assert checked.payload[0] == {
        "player_id": "1",
        "game_id": "202710309",
        "wager_type": "receiving_yards",
        "line_type": "normal",
        "game_status": "pre_game",
        "status": "active",
        "updated_at": 1_790_000_000_000,
        "options": [{"outcome": "over", **side}, {"outcome": "under", **side}],
    }
    # The order Sleeper sends them in doesn't make a new copy.
    assert check_lines(raw[::-1]).payload == checked.payload


@pytest.mark.parametrize(
    ("raw", "problem"),
    [
        ({"message": "gone"}, "expected a list"),
        ("<html></html>", "expected a list"),
        ([], "no usable NFL lines"),
        ([line("1", sport="nba")], "no usable NFL lines"),
        ([line("1", updated_at="today"), line("2", options=[])], r"\(2 skipped\)"),
    ],
)
def test_an_answer_without_usable_lines_is_refused(raw: Any, problem: str) -> None:
    with pytest.raises(CaptureError, match=problem):
        check_lines(raw)


def et(month: int, day: int, hour: int, year: int = 2027) -> datetime:
    return datetime(year, month, day, hour, tzinfo=EASTERN).astimezone(UTC)


# Week 15 of the made-up season: Thursday, two Saturday games, Sunday and Monday.
WEEK15 = [et(12, 16, 20), et(12, 18, 13), et(12, 18, 17), et(12, 19, 13), et(12, 20, 20)]


@pytest.mark.parametrize(
    ("now", "hourly"),
    [
        (et(12, 14, 12), False),  # Tuesday
        (et(12, 16, 9), True),  # Thursday game day
        (et(12, 16, 21), True),
        (et(12, 16, 22), False),
        (et(12, 17, 12), False),  # Friday
        (et(12, 18, 12), True),  # Saturday games in December
        (et(12, 19, 8), False),  # Sunday 8 AM
        (et(12, 19, 10), True),  # Sunday 10 AM
    ],
)
def test_lines_are_read_hourly_on_game_days(now: datetime, hourly: bool) -> None:
    assert game_day(WEEK15, now) is hourly


def test_without_a_schedule_the_usual_game_days_are_assumed() -> None:
    assert [game_day([], et(12, day, 12)) for day in range(14, 21)] == [
        False, False, True, False, False, True, True,
    ]  # fmt: skip


async def week15(season: int, week: int) -> list[datetime]:
    assert (season, week) == (2027, 15)
    return WEEK15


@pytest.mark.parametrize(
    ("now", "ago", "read"),
    [
        (et(12, 14, 12), timedelta(hours=1), False),  # Tuesday: every 4 hours
        (et(12, 14, 12), timedelta(hours=4), True),
        (et(12, 19, 8), timedelta(hours=1), False),
        (et(12, 19, 10), timedelta(minutes=59), True),  # a run that drifted
        (et(12, 19, 10), timedelta(minutes=30), False),
    ],
)
def test_when_a_read_of_lines_is_due(
    tmp_path: Path, now: datetime, ago: timedelta, read: bool
) -> None:
    store, reader = CaptureStore(tmp_path), Reader(state=state(week=15))
    store.record("player-lines", "2027/w15", [], now - ago, rows=0)
    run(reader, store, Clock(now), kickoffs=week15)
    assert ("lines" in reader.calls) is read


def test_lines_are_read_only_in_the_regular_season(tmp_path: Path) -> None:
    for season_type in ("pre", "post", "off"):
        reader = Reader(state=state(season_type, 1))
        run(reader, CaptureStore(tmp_path / season_type), Clock())
        assert "lines" not in reader.calls


def test_a_schedule_that_fails_still_reads_lines(tmp_path: Path) -> None:
    async def broken(season: int, week: int) -> list[datetime]:
        raise RuntimeError("no schedule")

    reader = Reader()
    lines = run(reader, CaptureStore(tmp_path), Clock(), kickoffs=broken)
    assert any(x.startswith("player-lines 2027/w03: saved (1 rows") for x in lines)


@pytest.mark.parametrize(
    "answer", [RuntimeError("down"), [], "<html>error</html>", "hang"]
)  # fmt: skip
def test_a_bad_answer_for_lines_leaves_the_other_captures_running(
    tmp_path: Path, answer: Any
) -> None:
    store, reader = CaptureStore(tmp_path), Reader(lines=answer)
    outcomes = run(reader, store, Clock(), timeout_seconds=0.5)
    assert [x for x in outcomes if "failed" in x] == [
        x for x in outcomes if x.startswith("player-lines")
    ]
    assert len([x for x in outcomes if "failed" in x]) == 1
    assert {"week4", "week5", "drop"} <= set(reader.calls)
    assert store.entries("player-lines") == []
    assert health(store, WEEK3 + HOUR).status == "ok"


@pytest.mark.parametrize(("share", "read"), [(0.5, True), (0.8, False), (0.91, False)])
def test_a_filling_store_reads_lines_less_often(tmp_path: Path, share: float, read: bool) -> None:
    class Filled(CaptureStore):
        def stored_bytes(self) -> int:
            return int(share * self.max_bytes)

    store, reader = Filled(tmp_path), Reader()
    store.record("player-lines", "2027/w03", [], WEEK3 - HOUR, rows=0)
    outcomes = run(reader, store, Clock())  # a Thursday: hourly while there is room
    assert ("lines" in reader.calls) is read
    assert any("over 90%" in x for x in outcomes) is (share > 0.9)


def test_lines_as_of_a_moment_are_never_a_later_copy(tmp_path: Path) -> None:
    store, reader, clock = CaptureStore(tmp_path), Reader(), Clock()
    run(reader, store, clock)
    clock.now += HOUR
    reader.answers["lines"] = [line("2001", value=60.5)]
    run(reader, store, clock)
    earlier = store.as_of("player-lines", "2027/w03", WEEK3 + HOUR / 2)
    assert earlier is not None
    assert store.load(earlier)[0]["options"][0]["outcome_value"] == 55.5
    assert store.as_of("player-lines", "2027/w03", WEEK3 - HOUR) is None


def test_the_kickoffs_come_from_the_schedule_file() -> None:
    class Lines:
        async def week(self, season: int, week: int) -> Any:
            if week == 1:
                return None
            return WeekLines({"SEA": Game(None, None, True, WEEK15[0])}, WEEK3)

    kickoffs = kickoffs_from(cast(GameLines, Lines()))

    async def both() -> None:
        assert await kickoffs(2027, 1) == []
        assert await kickoffs(2027, 2) == [WEEK15[0]]

    asyncio.run(both())


# A December Saturday with games: not one of the usual days, so only the schedule makes
# the read of lines hourly.
SATURDAY = et(12, 18, 12)


def saturday_schedule(monkeypatch: pytest.MonkeyPatch) -> None:
    async def week(self: GameLines, season: int, number: int) -> WeekLines:
        return WeekLines({"SEA": Game(None, None, True, et(12, 18, 17))}, SATURDAY)

    monkeypatch.setattr(GameLines, "week", week)


def test_the_servers_loop_reads_lines_by_the_schedule(
    server: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    saturday_schedule(monkeypatch)
    loop = server.app.state.captures  # type: ignore[attr-defined]
    loop.clock = Clock(SATURDAY)
    loop.reader = reader = Reader(state=state(week=15))
    loop.store.record("player-lines", "2027/w15", [], SATURDAY - HOUR, rows=0)
    asyncio.run(loop.tick())
    assert "lines" in reader.calls
    # The copy of the schedule the rest of the server reads, not a second one.
    assert isinstance(server.app.state.game_lines, GameLines)  # type: ignore[attr-defined]


def test_the_command_reads_lines_by_the_schedule(
    fake_sleeper: FakeSleeperAPI,
    capsys: pytest.CaptureFixture[str],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    saturday_schedule(monkeypatch)
    monkeypatch.setattr(sleeper_cli, "_snapshot_now", Clock(SATURDAY))
    fake_sleeper.responses["/state/nfl"] = state(week=15)
    fake_sleeper.router.get(url__startswith="https://api.sleeper.com/lines/").mock(
        return_value=httpx.Response(200, json=[line("2001")])
    )
    CaptureStore(tmp_path).record("player-lines", "2027/w15", [], SATURDAY - HOUR, rows=0)
    cli.main(["sleeper", "captures", "--out", str(tmp_path)])  # the rest isn't mocked
    assert "player-lines 2027/w15: saved" in capsys.readouterr().out


def test_a_schedule_that_hangs_does_not_hold_up_the_run(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def hang(season: int, week: int) -> list[datetime]:
        await asyncio.sleep(3600)
        return []

    monkeypatch.setattr(capture_module, "SCHEDULE_TIMEOUT_SECONDS", 0.05)
    reader = Reader()
    run_once = capture_once(reader, CaptureStore(tmp_path), clock=Clock(), kickoffs=hang)
    asyncio.run(asyncio.wait_for(run_once, 20))
    assert "lines" in reader.calls


def test_a_disk_error_before_the_lines_does_not_end_the_run(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def broken(*args: Any) -> None:
        raise OSError("disk")

    monkeypatch.setattr(capture_module, "lines_job", broken)
    reader = Reader()
    outcomes = run(reader, CaptureStore(tmp_path), Clock())
    assert "player-lines: failed (disk)" in outcomes
    assert "week5" in reader.calls  # the later weeks still come


@pytest.mark.parametrize("value", [float("nan"), float("inf")])
def test_a_price_that_is_not_a_number_is_skipped(value: float) -> None:
    checked = check_lines([line("1"), line("2", options=line("2", value=value)["options"])])
    assert (checked.rows, checked.info) == (1, "1 skipped")


@pytest.mark.parametrize(("week", "key"), [(0, "2027/w01"), (19, "2027/w18")])
def test_lines_are_filed_under_a_regular_season_week(tmp_path: Path, week: int, key: str) -> None:
    store = CaptureStore(tmp_path)
    run(Reader(state=state(week=week)), store, Clock())
    assert [c.key for c in store.entries("player-lines")] == [key]


def test_the_lines_time_is_the_newest_read_of_lines_alone(tmp_path: Path) -> None:
    store = CaptureStore(tmp_path)
    for kind, key, hours in (
        ("player-lines", "2027/w03", 0),
        ("player-lines", "2027/w03", 1),  # the same payload again still counts as a read
        ("trending-add", "24h", 2),
    ):
        store.record(kind, key, [], WEEK3 + hours * HOUR, rows=0)  # type: ignore[arg-type]
    assert CaptureLoop(Reader(), store).lines_at == "2027-09-23T15:00+00:00"


# ------------------------------------------------------------------ August (issue #760)

AUGUST = datetime(2027, 8, 10, 12, 0, tzinfo=UTC)


@pytest.mark.parametrize(
    "calendar",
    [
        state("off", 0, "2026"),
        state("post", 18, "2026"),
        state("pre", 1, "2026"),
        ConnectionError("down"),
    ],
    ids=["off for 2026", "post", "pre of last year", "unreadable"],
)
def test_august_saves_this_years_season_projections_once_a_day_whatever_the_calendar_says(
    tmp_path: Path, calendar: Any
) -> None:
    store, clock = CaptureStore(tmp_path), Clock(AUGUST)
    reader = Reader(state=calendar, season=dynasty_rows())
    lines = run(reader, store, clock)
    assert any(line.startswith("season-projections 2027: saved (150 rows") for line in lines)
    assert "week" not in " ".join(reader.calls)  # nothing else is fetched
    assert [(e.kind, e.key) for e in store.entries() if e.kind == "season-projections"] == [
        ("season-projections", "2027")
    ]
    clock.now += timedelta(hours=22)
    assert any(
        line.startswith("season-projections 2027: too soon") for line in run(reader, store, clock)
    )
    clock.now += timedelta(hours=2)
    assert any(
        line.startswith("season-projections 2027: unchanged") for line in run(reader, store, clock)
    )


def test_august_with_the_calendar_on_this_year_is_the_ordinary_preseason_run(
    tmp_path: Path,
) -> None:
    store = CaptureStore(tmp_path)
    reader = Reader(state=state("pre", 1, "2027"), season=week_rows(None))
    lines = run(reader, store, Clock(AUGUST))
    assert any(line.startswith("week-projections 2027/w01: saved") for line in lines)
    assert any(line.startswith("players nfl: saved") for line in lines)


def test_the_calendar_still_gets_kept_in_august_when_it_is_not_this_year(tmp_path: Path) -> None:
    store = CaptureStore(tmp_path)
    run(Reader(state=state("off", 0, "2026"), season=dynasty_rows()), store, Clock(AUGUST))
    assert [e.info for e in store.entries() if e.kind == "state"] == ["2026 off 0"]


def test_january_and_february_are_unchanged_by_august_rules(tmp_path: Path) -> None:
    reader = Reader(state=state("post", 18, "2027"))
    lines = run(reader, CaptureStore(tmp_path), Clock(datetime(2028, 1, 20, tzinfo=UTC)))
    assert lines == ["state nfl: saved (2027 post 18)"]


def test_health_in_august_owes_this_years_season_projections_daily() -> None:
    def sp(when: datetime) -> Capture:
        return capture("season-projections", "2027", when)

    # 2 August with the last spring copy of 29 July: still fine (9 days).
    spring = [sp(datetime(2027, 7, 29, 12, tzinfo=UTC))]
    assert judge(spring, datetime(2027, 8, 2, 8, tzinfo=UTC)).status == "ok"
    assert judge(spring, datetime(2027, 8, 4, 8, tzinfo=UTC)).status == "late"
    # 27 August, last copy 3 days old: late; a copy from yesterday: ok.
    cutoff = datetime(2027, 8, 27, 14, tzinfo=UTC)
    read0 = capture("state", "nfl", cutoff - HOUR, "2026 off 0")
    old = judge([sp(cutoff - timedelta(days=3)), read0], cutoff)
    assert old.status == "late"
    assert "2027 season projections not saved in 50 h" in old.note
    read = capture("state", "nfl", cutoff - HOUR, "2026 off 0")
    assert judge([sp(cutoff - timedelta(hours=26)), read], cutoff).status == "ok"
    # Nothing ever saved, 6 September: late. Last year's copy doesn't count.
    assert judge([], datetime(2027, 9, 6, tzinfo=UTC)).status == "late"
    last_year = [capture("season-projections", "2026", datetime(2027, 9, 5, tzinfo=UTC))]
    assert judge(last_year, datetime(2027, 9, 6, tzinfo=UTC)).status == "late"


def test_health_in_august_says_late_whatever_the_calendar_says() -> None:
    now = datetime(2027, 8, 27, 14, tzinfo=UTC)
    for info in ("2026 off 0", "2026 post 18", "2027 pre 1"):
        entries = [capture("state", "nfl", now - HOUR, info)]
        assert judge(entries, now).status == "late", info


def test_health_in_august_wants_player_status_once_the_calendar_says_pre() -> None:
    now = datetime(2027, 8, 27, 14, tzinfo=UTC)
    base = [
        capture("season-projections", "2027", now - HOUR),
        capture("state", "nfl", now - HOUR, "2027 pre 1"),
    ]
    late = judge(base, now)
    assert (late.status, late.note) == ("late", "player status not saved in 50 h")
    assert judge([*base, capture("players", "nfl", now - HOUR)], now).status == "ok"
    # While the calendar still says off, players aren't owed.
    off = [base[0], capture("state", "nfl", now - HOUR, "2026 off 0")]
    assert judge(off, now).status == "ok"


def test_health_from_regular_season_on_keeps_its_rules() -> None:
    now = datetime(2027, 9, 5, 14, tzinfo=UTC)
    regular = [capture("state", "nfl", now - HOUR, "2027 regular 1")]
    found = judge(regular, now)
    assert found.status == "late"
    assert "week 1 projections not saved" in found.note


@pytest.mark.parametrize(
    "day", [datetime(2028, 2, 15, tzinfo=UTC), datetime(2028, 3, 31, tzinfo=UTC)]
)
def test_health_is_off_from_mid_february_to_the_end_of_march(day: datetime) -> None:
    assert judge([], day).status == "off"


def test_the_workflow_runs_in_every_month_health_can_ask_for_copies() -> None:
    import re

    root = Path(__file__).resolve().parents[3]
    text = (root / ".github/workflows/captures-health.yml").read_text()
    found = re.search(r'^\s*- cron: "(?:\S+\s+){3}(\S+)\s+\S+"', text, re.MULTILINE)
    assert found, "no cron line in the workflow"
    spec = found.group(1)
    months: set[int] = set()
    for part in spec.split(","):
        low, _, high = part.partition("-")
        months |= set(range(int(low), int(high or low) + 1))
    owed = set()
    day = datetime(2027, 1, 1, 12, tzinfo=UTC)
    while day.year == 2027:
        if judge([], day).status != "off":
            owed.add(day.month)
        day += timedelta(days=1)
    assert owed, "health asks for nothing all year?"
    assert owed <= months, f"months with copies owed but no check: {sorted(owed - months)}"


def test_health_in_august_wants_the_calendar_read_after_the_first_days() -> None:
    projections = capture("season-projections", "2027", datetime(2027, 8, 26, 20, tzinfo=UTC))
    now = datetime(2027, 8, 27, 14, tzinfo=UTC)
    # No calendar ever, or one read 37 hours ago: late, with the calendar named.
    for entries in (
        [projections],
        [projections, capture("state", "nfl", now - timedelta(hours=37), "2027 off 0")],
    ):
        found = judge(entries, now)
        assert found.status == "late"
        assert "Sleeper's NFL calendar not read" in found.note
    stale = capture("state", "nfl", now - timedelta(hours=35), "2027 off 0")
    assert judge([projections, stale], now).status == "ok"
    # Not in the first three days (the spring copy and the old calendar still count).
    copy = capture("season-projections", "2027", datetime(2027, 7, 29, 12, tzinfo=UTC))
    assert judge([copy], datetime(2027, 8, 3, 23, tzinfo=UTC)).status == "ok"
    assert "calendar" in judge([copy], datetime(2027, 8, 4, 1, tzinfo=UTC)).note


def test_health_keeps_owing_player_status_after_a_pre_even_if_the_calendar_goes_stale() -> None:
    now = datetime(2027, 8, 27, 14, tzinfo=UTC)
    projections = capture("season-projections", "2027", now - HOUR)
    pre = capture("state", "nfl", now - timedelta(days=3), "2027 pre 1")
    found = judge([projections, pre], now)
    assert found.status == "late"
    assert "calendar not read" in found.note
    assert "player status not saved" in found.note
    # Old (not missing) player status is late too; last year's pre does not count.
    old_players = capture("players", "nfl", now - timedelta(hours=51))
    assert "player status" in judge([projections, pre, old_players], now).note
    fresh_players = capture("players", "nfl", now - timedelta(hours=49))
    assert "player status" not in judge([projections, pre, fresh_players], now).note
    last_year = capture("state", "nfl", now - HOUR, "2026 pre 1")
    assert judge([projections, last_year], now) == Health(
        "ok", "2027 season projections saved 2027-08-27"
    )


def test_health_with_last_years_regular_calendar_in_august_is_still_the_preseason_check() -> None:
    now = datetime(2027, 8, 27, 14, tzinfo=UTC)
    entries = [
        capture("season-projections", "2027", now - HOUR),
        capture("state", "nfl", now - HOUR, "2026 regular 17"),
    ]
    assert judge(entries, now).status == "ok"


def test_a_stale_regular_calendar_in_early_september_is_late_by_name() -> None:
    now = datetime(2027, 9, 5, 14, tzinfo=UTC)
    entries = [
        capture("season-projections", "2027", now - HOUR),
        capture("state", "nfl", now - timedelta(hours=40), "2027 regular 1"),
    ]
    found = judge(entries, now)
    assert found.status == "late"
    assert "calendar not read" in found.note
    assert "player status not saved" in found.note


@pytest.mark.parametrize(
    ("day", "expected"),
    [
        (datetime(2027, 7, 31, 23, tzinfo=UTC), "ok"),  # spring: players not owed
        (datetime(2027, 8, 1, 0, 30, tzinfo=UTC), "late"),  # preseason: players owed
        (datetime(2027, 9, 7, 23, tzinfo=UTC), "late"),  # 3-day-old copy
        (datetime(2027, 9, 8, 0, 30, tzinfo=UTC), "ok"),  # the ordinary rules: Sleeper says pre
    ],
)
def test_the_august_health_window_runs_from_1_august_to_7_september(
    day: datetime, expected: str
) -> None:
    entries = [
        capture("season-projections", "2027", day - timedelta(days=3)),
        capture("state", "nfl", day - HOUR, "2027 pre 1"),
    ]
    if day.month == 9:
        entries.append(capture("players", "nfl", day - HOUR))
    assert judge(entries, day).status == expected


def test_the_spring_copy_counts_only_in_the_first_three_days_of_august() -> None:
    copy = capture("season-projections", "2027", datetime(2027, 8, 27, 12, tzinfo=UTC))
    read = capture("state", "nfl", datetime(2027, 9, 2, 11, tzinfo=UTC), "2027 pre 1")
    players = capture("players", "nfl", datetime(2027, 9, 2, 11, tzinfo=UTC))
    # 6 days old on 2 September: late (the 9-day grace is for 1 to 3 August only).
    assert judge([copy, read, players], datetime(2027, 9, 2, 12, tzinfo=UTC)).status == "late"


def test_the_store_says_full_before_the_disks_floor_stops_saving(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import shutil
    from collections import namedtuple

    usage = namedtuple("usage", "total used free")
    store = CaptureStore(tmp_path, min_free_bytes=100_000_000)
    now = datetime(2027, 10, 1, tzinfo=UTC)
    monkeypatch.setattr(shutil, "disk_usage", lambda _p: usage(500_000_000, 0, 119_000_000))
    found = health(store, now)
    assert found.status == "full"
    assert "disk has 119 MB free" in found.note
    assert "100 MB" in found.note
    monkeypatch.setattr(shutil, "disk_usage", lambda _p: usage(500_000_000, 0, 121_000_000))
    assert health(store, now).status != "full"


# Edges of the August capture window.


@pytest.mark.parametrize(
    ("day", "calls"),
    [
        (datetime(2027, 7, 31, 23, tzinfo=UTC), ["season"]),
        (datetime(2027, 8, 1, tzinfo=UTC), ["state", "season"]),
        (datetime(2027, 9, 7, 23, tzinfo=UTC), ["state", "season"]),
        (datetime(2027, 9, 8, tzinfo=UTC), ["state"]),
    ],
)
def test_the_august_capture_window_edges(tmp_path: Path, day: datetime, calls: list[str]) -> None:
    reader = Reader(state=state("off", 0, "2026"), season=dynasty_rows())
    run(reader, CaptureStore(tmp_path), Clock(day))
    assert reader.calls == calls


def test_a_regular_calendar_for_this_year_in_early_september_is_the_ordinary_run(
    tmp_path: Path,
) -> None:
    reader = Reader(state=state("regular", 1, "2027"), season=week_rows(None))
    lines = run(reader, CaptureStore(tmp_path), Clock(datetime(2027, 9, 5, 14, tzinfo=UTC)))
    assert any(line.startswith("week-projections 2027/w01: saved") for line in lines)
    assert any(line.startswith("players nfl: saved") for line in lines)
