"""``news combined-prices`` (#871) on a made-up picks file: the window, round one, the pick-217
rule, the 2% cut, streaming, and that no result or user column is ever kept. No network."""

from __future__ import annotations

import csv
import hashlib
from pathlib import Path

import httpx
import pytest
import respx

from ontheclock.cli import main
from ontheclock.news import combined_prices as cp
from ontheclock.news.score2027 import ScoreError

HEADER = [
    "draft_id", "draft_time", "tournament_round_number", "overall_pick_number",
    "player_name", "position_name", "pick_points", "roster_points", "user_name", "playoff_team",
    "tournament_entry_id",
]  # fmt: skip


def write_picks(path: Path, rooms: int = 100, *, header: list[str] | None = None) -> Path:
    """``rooms`` round-one rooms of 2027 (and a few outside the rules). Star Back is taken first
    in every room; Rare Back in 1 room of ``rooms`` (1%); Half Back in half; Late Qb in all rooms
    at pick 200."""
    with path.open("w", newline="", encoding="utf-8") as handle:
        out = csv.writer(handle)
        out.writerow(header or HEADER)

        def pick(room: str, when: str, rnd: int, number: int, name: str, position: str) -> None:
            out.writerow(
                [room, when, rnd, number, name, position, "SECRET-POINTS", "SECRET-ROSTER",
                 "SECRET-USER", "SECRET-PLACE", "SECRET-ENTRY"]
            )  # fmt: skip

        for r in range(rooms):
            room = f"room{r}"
            when = f"2027-08-{21 + r % 7:02d} 12:00:00.000"
            pick(room, when, 1, 1, "Star Back", "RB")
            pick(room, when, 1, 200, "Late Qb", "QB")
            if r < rooms // 2:
                pick(room, when, 1, 10, "Half Back", "WR")
            if r == 0:
                pick(room, when, 1, 20, "Rare Back", "RB")
            pick(room, when, 1, 30, "A Kicker", "K")  # not one of the four
        # outside the rules: wrong round, wrong dates, the day before and after, other seasons
        for r in range(50):
            pick(f"later{r}", "2027-08-21 09:00:00", 2, 5, "Star Back", "RB")
            pick(f"early{r}", "2027-08-20 23:59:59", 1, 5, "Star Back", "RB")
            pick(f"after{r}", "2027-08-28 00:00:01", 1, 5, "Star Back", "RB")
            pick(f"old{r}", "2025-08-23 10:00:00", 1, 5, "Star Back", "RB")
    return path


def test_prices_follow_the_rules_of_the_amendment(tmp_path: Path) -> None:
    read = cp.read_picks(str(write_picks(tmp_path / "picks.csv")), [2027])
    by_name = {p.name: p for p in read.prices[2027]}
    assert set(by_name) == {"Star Back", "Late Qb", "Half Back"}  # Rare Back is under 2%
    assert by_name["Star Back"].adp == 1.0
    assert (by_name["Star Back"].share, by_name["Star Back"].rooms) == (1.0, 100)
    # a room that left him out counts as pick 217: half the rooms at 10, half at 217
    assert by_name["Half Back"].adp == pytest.approx((10 * 50 + 217 * 50) / 100)
    assert by_name["Half Back"].share == 0.5
    assert by_name["Late Qb"].adp == 200.0
    # sorted by adp, then name
    assert [p.name for p in read.prices[2027]] == ["Star Back", "Half Back", "Late Qb"]
    # lines read: every line of the file; picks kept: round one, the window, the four positions
    assert read.kept == 100 * 2 + 50 + 1


def test_a_player_just_at_two_percent_is_kept(tmp_path: Path) -> None:
    path = tmp_path / "picks.csv"
    with path.open("w", newline="", encoding="utf-8") as handle:
        out = csv.writer(handle)
        out.writerow(HEADER)
        for r in range(100):
            out.writerow([f"r{r}", "2027-08-22 01:00:00", 1, 1, "Star", "WR", "", "", "", "", ""])
            if r < 2:
                out.writerow(
                    [f"r{r}", "2027-08-22 01:00:00", 1, 2, "Two Pct", "TE", "", "", "", "", ""]
                )
            if r < 1:
                out.writerow(
                    [f"r{r}", "2027-08-22 01:00:00", 1, 3, "One Pct", "TE", "", "", "", "", ""]
                )
    names = {p.name for p in cp.read_picks(str(path), [2027]).prices[2027]}
    assert names == {"Star", "Two Pct"}


def test_the_output_has_no_result_or_user_column(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    picks = write_picks(tmp_path / "picks.csv")
    out = tmp_path / "data" / "combined"
    code = main(
        ["news", "combined-prices", "--picks", str(picks), "--seasons", "2027", "--out", str(out)]
    )
    printed = capsys.readouterr()
    assert (code, printed.err) == (0, "")
    written = (out / "prices-2027.csv").read_text(encoding="utf-8")
    assert written.splitlines()[0] == "season,name,position,adp,share,rooms"
    for text in (written, printed.out):
        assert "SECRET" not in text
    assert "Star Back,RB,1.000,1.0000,100" in written
    assert f"picks file sha256:{hashlib.sha256(picks.read_bytes()).hexdigest()}" in printed.out
    assert [path.name for path in out.iterdir()] == ["prices-2027.csv"]


def test_only_pick_columns_are_ever_named() -> None:
    named = {name for options in cp.COLUMNS.values() for name in options} | {cp.ROUND_COLUMN}
    for banned in ("points", "place", "advance", "user", "entry", "playoff", "roster"):
        assert not any(banned in name for name in named)


def test_two_seasons_each_get_their_own_file(tmp_path: Path) -> None:
    path = tmp_path / "picks.csv"
    with path.open("w", newline="", encoding="utf-8") as handle:
        out = csv.writer(handle)
        out.writerow(HEADER)
        for year in (2027, 2028):
            for r in range(10):
                out.writerow(
                    [
                        f"{year}-{r}",
                        f"{year}-08-25 10:00:00",
                        1,
                        5 + year - 2027,
                        "Star",
                        "QB",
                        "",
                        "",
                        "",
                        "",
                        "",
                    ]
                )
    read = cp.read_picks(str(path), [2027, 2028])
    assert [p.adp for p in read.prices[2027]] == [5.0]
    assert [p.adp for p in read.prices[2028]] == [6.0]
    written = cp.write_prices(read, tmp_path / "out")
    assert [p.name for p in written] == ["prices-2027.csv", "prices-2028.csv"]


def test_a_season_with_no_drafts_in_the_window_is_refused(tmp_path: Path) -> None:
    with pytest.raises(ScoreError, match="no round-one drafts that started 21 to 27 August 2028"):
        cp.read_picks(str(write_picks(tmp_path / "picks.csv")), [2027, 2028])


@pytest.mark.parametrize("missing", ["draft_time", "tournament_round_number", "player_name"])
def test_a_file_without_a_pick_column_is_refused(tmp_path: Path, missing: str) -> None:
    header = [h for h in HEADER if h != missing]
    path = tmp_path / "picks.csv"
    path.write_text(",".join(header) + "\n", encoding="utf-8")
    with pytest.raises(ScoreError, match="lacks a column"):
        cp.read_picks(str(path), [2027])


def test_an_empty_file_and_a_giant_line_are_refused(tmp_path: Path) -> None:
    empty = tmp_path / "empty.csv"
    empty.write_text("")
    with pytest.raises(ScoreError, match="empty"):
        cp.read_picks(str(empty), [2027])
    giant = tmp_path / "giant.csv"
    giant.write_text("a" * (cp.MAX_LINE + 10))
    with pytest.raises(ScoreError, match="far too long"):
        cp.read_picks(str(giant), [2027])


def test_a_file_is_streamed_with_odd_chunking_and_unicode(tmp_path: Path) -> None:
    path = write_picks(tmp_path / "picks.csv", 20)
    text = path.read_text(encoding="utf-8").replace("Late Qb", "Late Qb é")
    path.write_text(text, encoding="utf-8")
    read = cp.read_picks(str(path), [2027])
    assert "Late Qb é" in {p.name for p in read.prices[2027]}
    assert read.sha256 == hashlib.sha256(path.read_bytes()).hexdigest()


@respx.mock
def test_an_https_address_is_streamed(tmp_path: Path) -> None:
    body = write_picks(tmp_path / "picks.csv", 20).read_bytes()
    respx.get("https://example.test/bbm/round1.csv").mock(
        return_value=httpx.Response(200, content=body)
    )
    read = cp.read_picks("https://example.test/bbm/round1.csv", [2027])
    assert read.sha256 == hashlib.sha256(body).hexdigest()
    assert {p.name for p in read.prices[2027]} >= {"Star Back"}


@respx.mock
def test_a_failed_download_stops_the_run(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    respx.get("https://example.test/bbm/gone.csv").mock(return_value=httpx.Response(404))
    code = main(["news", "combined-prices", "--picks", "https://example.test/bbm/gone.csv",
                 "--seasons", "2027", "--out", str(tmp_path / "o")])  # fmt: skip
    assert code == 1
    assert "answered 404" in capsys.readouterr().err
    assert not (tmp_path / "o").exists()


def test_the_size_cap_stops_a_runaway_file(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(cp, "MAX_BYTES", 100)
    with pytest.raises(ScoreError, match="larger than any real one"):
        cp.read_picks(str(write_picks(tmp_path / "picks.csv", 20)), [2027])


def test_the_window_is_21_to_27_august_inclusive() -> None:
    wanted = frozenset({2027})
    for day, expected in [(20, None), (21, 2027), (27, 2027), (28, None)]:
        assert cp.in_window(f"2027-08-{day:02d} 23:59:59", wanted) == expected
    assert cp.in_window("2027-09-23 10:00:00", wanted) is None
    assert cp.in_window("2026-08-23 10:00:00", wanted) is None
    assert cp.in_window("not a date", wanted) is None


def test_a_first_column_that_is_not_called_draft_id_is_the_draft(tmp_path: Path) -> None:
    path = write_picks(tmp_path / "picks.csv", 10)
    path.write_text(path.read_text().replace("draft_id,", "id,", 1), encoding="utf-8")
    read = cp.read_picks(str(path), [2027])
    assert {p.name: p.rooms for p in read.prices[2027]}["Star Back"] == 10
