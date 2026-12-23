"""The NFL schedule file survives a restart while its source is down (issue #925): a copy
on disk, Sleeper's kickoffs when there is none, and a healthz line when there is nothing."""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Mapping
from datetime import UTC, datetime, timedelta
from email.utils import format_datetime
from pathlib import Path

import httpx
import pytest

from ontheclock.sessions.kept import MIN_SCHEDULE_ROWS, KeptCopies
from ontheclock.waivers import matchup
from ontheclock.waivers.matchup import GameLines, Slate
from tests.unit.test_waiver_matchup import NFLVERSE_TEAMS, NOW, SUNDAY, _csv, _row

SATURDAY_NOON = datetime(2026, 12, 26, 18, 0, tzinfo=UTC)


def many_rows() -> list[dict[str, str]]:
    """A season: this week's 16 games and enough others to look like a whole file."""
    week = [_row(NFLVERSE_TEAMS[i], NFLVERSE_TEAMS[i + 1]) for i in range(0, 32, 2)]
    others = [{**week[0], "week": str(w)} for w in range(1, 18) if w != 16 for _ in range(16)]
    return [*week, *others]


class Feed:
    """The file's source, and Sleeper's kickoffs, each able to fail."""

    def __init__(self, folder: Path | None, now: datetime = NOW) -> None:
        self.now = now
        self.seconds = 0.0
        self.file_up = True
        self.sleeper: dict[tuple[int, int], Mapping[tuple[str, str], datetime]] = {}
        self.sleeper_up = True
        self.big = False
        self.modified: datetime | None = None
        self.keep = KeptCopies(folder)
        self.lines = self.start()

    def start(self) -> GameLines:
        async def times(season: int, week: int) -> Mapping[tuple[str, str], datetime]:
            if not self.sleeper_up:
                raise OSError("down")
            return self.sleeper[(season, week)]

        async def current() -> tuple[int, int] | None:
            if not self.sleeper_up:
                raise OSError("down")
            return (2026, 16)

        async def handle(request: httpx.Request) -> httpx.Response:
            if not self.file_up:
                return httpx.Response(503)
            headers = {}
            if self.modified is not None:
                headers["last-modified"] = format_datetime(self.modified, usegmt=True)
            return httpx.Response(200, text=big_csv() if self.big else _csv(), headers=headers)

        return GameLines(
            client=httpx.AsyncClient(transport=httpx.MockTransport(handle)),
            monotonic=lambda: self.seconds,
            clock=lambda: self.now,
            times=times,
            keep=self.keep,
            current=current,
        )

    def restart(self) -> None:
        self.seconds = 0.0
        self.lines = self.start()

    def slate(self) -> Slate | None:
        return asyncio.run(self.lines.upcoming())


def sleeper_week() -> dict[tuple[str, str], datetime]:
    return {(NFLVERSE_TEAMS[i], NFLVERSE_TEAMS[i + 1]): SUNDAY for i in range(0, 32, 2)}


def big_csv() -> str:
    """A season's file: enough rows to be worth keeping."""
    header = "season,week,gameday,gametime,away_team,home_team,spread_line,total_line"
    keys = header.split(",")
    return header + "\n" + "\n".join(",".join(r[k] for k in keys) for r in many_rows()) + "\n"


def kept_file(folder: Path, age: timedelta) -> None:
    """What an earlier run saved ``age`` ago."""
    KeptCopies(folder).save_schedule(many_rows(), NOW - age)


def test_a_restart_with_the_file_down_uses_the_copy_on_disk(tmp_path: Path) -> None:
    kept_file(tmp_path, timedelta(hours=5))
    feed = Feed(tmp_path)
    feed.file_up = False
    found = feed.slate()
    assert found is not None
    assert (found.season, found.week) == (2026, 16)
    assert len(found.kickoffs) == 32
    assert feed.lines.status.state == "failed"


def test_a_good_read_is_saved_for_the_next_start(tmp_path: Path) -> None:
    feed = Feed(tmp_path)
    assert feed.slate() is not None
    assert feed.lines.status.state == "ok"
    assert feed.keep.load_schedule() is None  # a one-week test file is under the size floor
    feed.keep.save_schedule(many_rows(), NOW)
    again = Feed(tmp_path)
    again.file_up = False
    assert again.slate() is not None


def test_a_copy_13_hours_old_gives_kickoffs_and_no_lines(tmp_path: Path) -> None:
    kept_file(tmp_path, timedelta(hours=13))
    feed = Feed(tmp_path)
    feed.file_up = False
    week = asyncio.run(feed.lines.week(2026, 16))
    assert week is not None
    assert len(week.games) == 32
    assert week.points("ATL") is None  # old lines are never used
    assert week.started("ATL", SUNDAY + timedelta(minutes=1))  # started players lock


def test_a_copy_a_few_hours_old_still_has_its_lines(tmp_path: Path) -> None:
    kept_file(tmp_path, timedelta(hours=2))
    feed = Feed(tmp_path)
    feed.file_up = False
    week = asyncio.run(feed.lines.week(2026, 16))
    assert week is not None
    assert week.points("ATL") is not None


def test_with_no_copy_the_kickoffs_come_from_sleeper_without_venues(tmp_path: Path) -> None:
    feed = Feed(tmp_path)
    feed.file_up = False
    feed.sleeper[(2026, 16)] = sleeper_week()
    found = feed.slate()
    assert found is not None
    assert (found.season, found.week) == (2026, 16)
    assert found.kickoffs["ATL"] == SUNDAY
    assert found.venues == {}
    week = asyncio.run(feed.lines.week(2026, 16))
    assert week is not None
    assert week.started("ATL", SUNDAY + timedelta(minutes=1))
    assert week.points("ATL") is None


def test_a_sleeper_list_of_under_13_games_is_not_used(tmp_path: Path) -> None:
    feed = Feed(tmp_path)
    feed.file_up = False
    feed.sleeper[(2026, 16)] = dict(list(sleeper_week().items())[:12])
    assert feed.slate() is None


def test_a_week_that_is_over_moves_on_to_the_next(tmp_path: Path) -> None:
    feed = Feed(tmp_path, now=SUNDAY + timedelta(days=2))
    feed.file_up = False
    feed.sleeper[(2026, 16)] = sleeper_week()
    feed.sleeper[(2026, 17)] = {k: SUNDAY + timedelta(days=7) for k in sleeper_week()}
    found = feed.slate()
    assert found is not None
    assert found.week == 17


def test_a_copy_8_days_old_with_sleeper_down_gives_nothing_and_says_so(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    kept_file(tmp_path, timedelta(days=8))
    feed = Feed(tmp_path)
    feed.file_up = False
    feed.sleeper_up = False
    with caplog.at_level(logging.WARNING, logger="ontheclock.waivers.matchup"):
        assert feed.slate() is None
        assert feed.slate() is None
    assert feed.lines.status.state == "failed"
    assert feed.lines.status.last_ok == ""
    assert sum("no schedule" in r.message for r in caplog.records) == 1  # one a day
    feed.seconds += matchup.WARN_SECONDS
    with caplog.at_level(logging.WARNING, logger="ontheclock.waivers.matchup"):
        assert feed.slate() is None
    assert sum("no schedule" in r.message for r in caplog.records) == 2


@pytest.mark.parametrize("damage", [b"", b"not gzip", None])
def test_a_cut_off_or_damaged_copy_is_ignored(tmp_path: Path, damage: bytes | None) -> None:
    kept_file(tmp_path, timedelta(hours=2))
    path = tmp_path / "schedule.json.gz"
    path.write_bytes(path.read_bytes()[:50] if damage is None else damage)
    feed = Feed(tmp_path)
    feed.file_up = False
    feed.sleeper[(2026, 16)] = sleeper_week()
    assert feed.keep.load_schedule() is None
    found = feed.slate()  # the server goes on, from Sleeper's kickoffs
    assert found is not None
    assert found.venues == {}


def test_a_copy_of_the_wrong_shape_or_too_short_is_ignored(tmp_path: Path) -> None:
    keep = KeptCopies(tmp_path)
    keep.save_schedule(many_rows()[: MIN_SCHEDULE_ROWS - 1], NOW)
    assert keep.load_schedule() is None  # not written at all
    keep._write("schedule.json.gz", NOW, [["a"]] * MIN_SCHEDULE_ROWS)
    assert keep.load_schedule() is None
    keep._write("schedule.json.gz", NOW, [{"a": 1}] * MIN_SCHEDULE_ROWS)
    assert keep.load_schedule() is None


def test_no_folder_means_no_copy() -> None:
    keep = KeptCopies(None)
    keep.save_schedule(many_rows(), NOW)
    assert keep.load_schedule() is None


def test_a_copy_6_days_old_is_used_and_8_days_old_is_not(tmp_path: Path) -> None:
    kept_file(tmp_path, timedelta(days=6))
    feed = Feed(tmp_path)
    feed.file_up = False
    assert asyncio.run(feed.lines._from_disk()) is not None
    assert feed.slate() is not None  # kickoffs from the 6-day copy
    kept_file(tmp_path, timedelta(days=8))
    assert asyncio.run(Feed(tmp_path).lines._from_disk()) is None


def test_a_good_read_is_saved_and_the_next_start_has_the_week_with_the_file_down(
    tmp_path: Path,
) -> None:
    first = Feed(tmp_path)
    first.big = True
    assert first.slate() is not None
    assert (tmp_path / "schedule.json.gz").exists()
    second = Feed(tmp_path)  # the restart
    second.file_up = False
    found = second.slate()
    assert found is not None
    assert (found.season, found.week) == (2026, 16)
    assert second.lines.status.last_ok == ""  # nothing good was read by this run


def test_nothing_at_all_says_failed_even_after_a_good_read(tmp_path: Path) -> None:
    feed = Feed(tmp_path)
    feed.modified = NOW - matchup.MAX_FILE_AGE - timedelta(days=1)  # the source stopped
    feed.sleeper_up = False
    assert feed.slate() is None
    assert feed.lines.status.state == "failed"
    assert feed.lines.status.last_ok != ""  # the read itself had worked


def test_a_feed_that_failed_is_tried_again_within_a_minute(tmp_path: Path) -> None:
    feed = Feed(tmp_path)
    feed.file_up = False
    feed.sleeper_up = False
    assert feed.slate() is None
    feed.sleeper_up = True
    feed.sleeper[(2026, 16)] = sleeper_week()
    feed.seconds += matchup.FEED_RETRY_SECONDS
    assert feed.slate() is not None
    assert matchup.FEED_RETRY_SECONDS <= 60.0


def test_199_rows_are_neither_saved_nor_loaded(tmp_path: Path) -> None:
    keep = KeptCopies(tmp_path)
    keep.save_schedule(many_rows()[:199], NOW)
    assert not (tmp_path / "schedule.json.gz").exists()
    keep._write("schedule.json.gz", NOW, many_rows()[:199])
    assert keep.load_schedule() is None
    keep.save_schedule(many_rows()[:MIN_SCHEDULE_ROWS], NOW)
    assert keep.load_schedule() is not None


def test_the_fallback_can_be_switched_off(tmp_path: Path) -> None:
    feed = Feed(tmp_path)
    feed.file_up = False
    feed.sleeper[(2026, 16)] = sleeper_week()
    assert feed.slate() is not None
    off = Feed(tmp_path)
    off.file_up = False
    off.sleeper[(2026, 16)] = sleeper_week()
    off.lines = GameLines(
        client=off.lines._client,
        monotonic=lambda: off.seconds,
        clock=lambda: off.now,
        times=off.lines._times,
        current=off.lines._current,
        fallback=False,
    )
    assert off.slate() is None
