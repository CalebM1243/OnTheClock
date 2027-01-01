"""Keeping each day's practice report (issue #2197)."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import UTC, date, datetime
from pathlib import Path

import httpx
import pytest
import respx

from ontheclock.waivers.practice_days import (
    FILE,
    URL,
    Kept,
    PracticeDays,
    Version,
    download,
    season_of,
    with_version,
)

COLUMNS = (
    "week,gsis_id,position,full_name,team,practice_status,practice_primary_injury,"
    "report_primary_injury,report_status"
)
NONE = "Did Not Participate In Practice"
SOME = "Limited Participation in Practice"


def _file(*rows: Sequence[str]) -> str:
    return "\n".join([COLUMNS, *(",".join(row) for row in rows)])


def _row(
    player: str, practice: str, status: str = "", week: str = "16", position: str = "RB"
) -> list[str]:
    return [week, player, position, "Sam Jones", "KC", practice, "Knee", "", status]


def _version(day: int, *rows: Sequence[str], tag: str = "") -> Version:
    return Version(_file(*rows), datetime(2026, 12, day, 21, tzinfo=UTC), tag or str(day))


def test_each_changed_value_is_kept_with_when_it_was_published() -> None:
    kept = with_version(Kept(), 2026, _version(23, _row("a", NONE)))
    kept = with_version(kept, 2026, _version(24, _row("a", NONE)))
    kept = with_version(kept, 2026, _version(25, _row("a", SOME, "Questionable")))
    week = kept.seasons[2026][16]
    assert [r.practice for r in week.players["a"].reports] == [NONE, SOME]
    assert [r.at[:10] for r in week.players["a"].reports] == ["2026-12-23", "2026-12-25"]
    assert [at[:10] for at in week.published] == ["2026-12-23", "2026-12-24", "2026-12-25"]
    assert week.players["a"].reports[-1].status == "Questionable"


def test_two_of_one_name_stay_apart_and_other_positions_are_left_out() -> None:
    rows = (_row("a", NONE), _row("b", SOME), _row("c", NONE, position="G"))
    players = with_version(Kept(), 2026, _version(23, *rows)).seasons[2026][16].players
    assert sorted(players) == ["a", "b"]


def test_only_the_newest_week_of_a_file_is_taken_and_every_week_stays() -> None:
    kept = Kept()
    for number in range(10, 16):
        both = (_row("a", NONE, week=str(number - 1)), _row("a", SOME, week=str(number)))
        kept = with_version(kept, 2026, _version(number + 1, *both))
    assert sorted(kept.seasons[2026]) == [10, 11, 12, 13, 14, 15]
    assert [r.practice for r in kept.seasons[2026][15].players["a"].reports] == [SOME]


def test_an_older_copy_changes_nothing() -> None:
    kept = with_version(Kept(), 2026, _version(25, _row("a", SOME)))
    assert with_version(kept, 2026, _version(24, _row("a", NONE))).seasons == kept.seasons


def test_last_season_is_kept_and_the_one_before_is_not() -> None:
    kept = with_version(Kept(), 2026, _version(25, _row("a", SOME)))
    kept = with_version(kept, 2027, _version(26, _row("b", NONE, week="1")))
    assert (kept.season, sorted(kept.seasons)) == (2027, [2026, 2027])
    kept = with_version(kept, 2028, _version(27, _row("c", NONE, week="1")))
    assert sorted(kept.seasons) == [2027, 2028]


@pytest.mark.parametrize("text", ["", "<html>no</html>", _file(_row("a", NONE, position="G"))])
def test_a_broken_file_leaves_what_is_kept(tmp_path: Path, text: str) -> None:
    good = _version(23, _row("a", NONE))
    bad = Version(text, datetime(2026, 12, 24, tzinfo=UTC), "x")
    served = iter([good, bad])
    days = PracticeDays(tmp_path, fetch=lambda *_: next(served), today=lambda: date(2026, 12, 24))
    assert days.refresh()
    before = days.kept
    assert not days.refresh()
    assert days.kept == before


def test_a_restart_keeps_the_days_and_asks_with_the_last_tag(tmp_path: Path) -> None:
    asked: list[tuple[int, str]] = []

    def fetch(season: int, etag: str) -> Version | None:
        asked.append((season, etag))
        return None if etag else _version(23, _row("a", NONE), tag="t1")

    today = lambda: date(2027, 1, 2)  # noqa: E731
    assert PracticeDays(tmp_path, fetch=fetch, today=today).refresh()
    again = PracticeDays(tmp_path, fetch=fetch, today=today)
    assert again.kept.seasons[2026][16].players["a"].name == "Sam Jones"
    assert again.refresh()
    assert asked == [(2026, ""), (2026, "t1")]


def test_a_damaged_file_is_set_aside_not_overwritten(tmp_path: Path) -> None:
    (tmp_path / FILE).write_text("{junk", "utf-8")
    assert PracticeDays(tmp_path).kept == Kept()
    assert (tmp_path / "practice_days.damaged").read_text("utf-8") == "{junk"


def test_the_season_turns_in_march() -> None:
    assert (season_of(date(2027, 2, 1)), season_of(date(2027, 3, 1))) == (2026, 2027)


@respx.mock
def test_the_download_says_when_the_file_was_published() -> None:
    route = respx.get(URL.format(season=2026)).mock(
        return_value=httpx.Response(
            200,
            text="x",
            headers={"Last-Modified": "Sun, 27 Dec 2026 17:01:15 GMT", "ETag": "e"},
        )
    )
    found = download(2026, "old")
    assert found == Version("x", datetime(2026, 12, 27, 17, 1, 15, tzinfo=UTC), "e")
    assert route.calls[0].request.headers["If-None-Match"] == "old"
    for status in (304, 404):
        route.mock(return_value=httpx.Response(status))
        assert download(2026, "old") is None
