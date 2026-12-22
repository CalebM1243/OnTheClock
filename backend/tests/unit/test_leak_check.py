"""``ontheclock sleeper leak-check`` (``inseason/leak.py``). All numbers are made up."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

from ontheclock import cli, sleeper_cli
from ontheclock.inseason.leak import LeakCheckError, Report, compare
from ontheclock.inseason.store import CaptureStore

THURSDAY, SUNDAY = "2026-12-17", "2026-12-20"
MONDAY_CAPTURE = datetime(2026, 12, 14, 12, tzinfo=UTC)
FRIDAY = datetime(2026, 12, 18, 12, tzinfo=UTC)
AFTER_SUNDAY = datetime(2026, 12, 20, 22, tzinfo=UTC)
NOW = datetime(2026, 12, 22, 12, tzinfo=UTC)


def row(player: int, points: float, day: str = SUNDAY, **stats: float) -> dict[str, Any]:
    return {
        "player_id": str(player),
        "date": day,
        "stats": {"pts_ppr": points, "rec": 3.0, **stats},
    }


def week(n: int = 150, change: dict[int, float] | None = None) -> list[dict[str, Any]]:
    """``n`` players with 10 points unless ``change``d; the first ten play on Thursday."""
    change = change or {}
    return [row(i, change.get(i, 10.0), THURSDAY if i < 10 else SUNDAY) for i in range(n)]


def stats(n: int = 150, sat: tuple[int, ...] = ()) -> list[dict[str, Any]]:
    return [{"player_id": str(i), "stats": {"gp": 0 if i in sat else 1}} for i in range(n)]


def store_with(tmp_path: Path, *captures: tuple[datetime, list[dict[str, Any]]]) -> CaptureStore:
    store = CaptureStore(tmp_path / "captures")
    for when, payload in captures:
        store.record("week-projections", "2026/w15", payload, when, rows=len(payload))
    return store


def check(store: CaptureStore, after: Any, played: Any, now: datetime = NOW) -> Report:
    return compare(store, "2026", 15, after, played, now)


def test_unchanged_values_are_time_safe(tmp_path: Path) -> None:
    store = store_with(tmp_path, (MONDAY_CAPTURE, week(change={20: 8.0})), (FRIDAY, week()))
    report = check(store, week(), stats())
    assert report.verdict == "time-safe"
    assert (report.played.players, report.played.same) == (150, 150)
    # Player 20 moved between the two pre-game captures. Friday's is after the Thursday
    # game, so only the 140 Sunday players have two.
    assert (report.ordinary_of, report.ordinary_moved) == (140, 1)


def test_values_rewritten_after_the_games_are_not(tmp_path: Path) -> None:
    store = store_with(tmp_path, (MONDAY_CAPTURE, week()))
    after = week(change={i: 25.0 for i in range(20, 25)})
    report = check(store, after, stats())
    assert report.verdict == "not time-safe"
    assert report.played.changed == 5
    assert report.played.points_moved == pytest.approx(75.0)


def test_a_capture_taken_after_the_game_is_not_its_before(tmp_path: Path) -> None:
    # Thursday's players already show their result in Friday's capture, and Sunday's
    # in Sunday night's: neither may count as "before".
    final = week(change={i: 30.0 for i in range(150)})
    thursday_done = week(change={i: 30.0 for i in range(10)})
    store = store_with(
        tmp_path, (MONDAY_CAPTURE, week()), (FRIDAY, thursday_done), (AFTER_SUNDAY, final)
    )
    report = check(store, final, stats())
    assert report.played.changed == 150


def test_games_before_the_first_capture_are_left_out(tmp_path: Path) -> None:
    report = check(store_with(tmp_path, (FRIDAY, week())), week(), stats())
    assert (report.played.players, report.played.same, report.played.added) == (140, 140, 0)


def test_players_who_sat_are_counted_apart(tmp_path: Path) -> None:
    store = store_with(tmp_path, (MONDAY_CAPTURE, week(151)))
    after = [r for r in week(150) if r["player_id"] not in ("20", "21")]
    after.append(row(900, 12.0))
    after.append(row(901, 0.0))  # no projection either side: not counted
    report = check(store, after, [*stats(151, sat=(20, 21, 150)), *stats(901)[900:]])
    assert (report.sat.players, report.sat.gone) == (3, 3)
    assert (report.played.players, report.played.added) == (149, 1)


def test_projections_erased_from_those_who_sat_are_not_overlooked(tmp_path: Path) -> None:
    sat = tuple(range(100, 140))
    after = [r for r in week() if int(r["player_id"]) not in sat]
    report = check(store_with(tmp_path, (MONDAY_CAPTURE, week())), after, stats(sat=sat))
    assert (report.sat.players, report.sat.gone) == (40, 40)
    assert report.verdict == "time-safe for players who played only"


def test_a_few_late_scratches_do_not_change_the_verdict(tmp_path: Path) -> None:
    after = [r for r in week() if int(r["player_id"]) not in (100, 101)]
    report = check(store_with(tmp_path, (MONDAY_CAPTURE, week())), after, stats(sat=(100, 101)))
    assert report.verdict == "time-safe"


def test_a_game_moved_up_does_not_let_a_capture_after_it_count(tmp_path: Path) -> None:
    # Captured rows say Sunday; the games were in fact on Saturday, and Sunday morning's
    # capture already holds the results.
    final = [row(i, 30.0) for i in range(150)]
    moved = [row(i, 30.0, "2026-12-19") for i in range(150)]
    sunday_morning = datetime(2026, 12, 20, 9, tzinfo=UTC)
    store = store_with(tmp_path, (MONDAY_CAPTURE, week()), (sunday_morning, final))
    report = check(store, moved, stats())
    assert report.verdict == "not time-safe"
    assert report.played.changed == 150


def test_a_player_dropped_before_kickoff_had_no_projection(tmp_path: Path) -> None:
    dropped = [r for r in week() if int(r["player_id"]) not in range(20, 30)]
    store = store_with(tmp_path, (MONDAY_CAPTURE, week()), (FRIDAY, dropped))
    report = check(store, dropped, stats())
    assert (report.played.players, report.played.gone) == (140, 0)
    assert report.verdict == "time-safe"
    # The ten are ordinary movement. Friday's capture is after the Thursday games.
    assert (report.ordinary_of, report.ordinary_moved) == (140, 10)


def test_the_report_says_what_it_covers(tmp_path: Path) -> None:
    lines = "\n".join(check(store_with(tmp_path, (FRIDAY, week())), week(), stats()).lines())
    assert "left out, no capture from before their game: 10" in lines
    assert "days from the last game to this check: 1;" in lines


def test_draft_positions_moving_is_not_a_change(tmp_path: Path) -> None:
    before = [row(i, 10.0, adp_ppr=50.0) for i in range(120)]
    after = [row(i, 10.0, adp_ppr=70.0) for i in range(120)]
    report = check(store_with(tmp_path, (MONDAY_CAPTURE, before)), after, stats(120))
    assert report.verdict == "time-safe"


def test_too_few_players_gives_no_verdict(tmp_path: Path) -> None:
    report = check(store_with(tmp_path, (FRIDAY, week(50))), week(50), stats(50))
    assert report.verdict == "cannot tell"


@pytest.mark.parametrize(
    ("after", "played", "now", "message"),
    [
        (week(), stats(), datetime(2026, 12, 20, 23, tzinfo=UTC), "not all over"),
        ([], stats(), NOW, "no projections or no stats"),
        (week(), [], NOW, "no projections or no stats"),
        ({"oops": 1}, stats(), NOW, "not a list"),
    ],
)
def test_what_cannot_be_checked(
    tmp_path: Path, after: Any, played: Any, now: datetime, message: str
) -> None:
    with pytest.raises(LeakCheckError, match=message):
        check(store_with(tmp_path, (FRIDAY, week())), after, played, now)


def test_no_captures_or_none_before_the_games(tmp_path: Path) -> None:
    with pytest.raises(LeakCheckError, match="no captures of 2026 week 15"):
        check(CaptureStore(tmp_path / "empty"), week(), stats())
    with pytest.raises(LeakCheckError, match="before the week's games"):
        check(store_with(tmp_path, (AFTER_SUNDAY, week())), week(), stats())


def test_the_command_prints_and_writes_the_report(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    store = store_with(tmp_path, (MONDAY_CAPTURE, week()))

    async def fetch(season: str, number: int) -> tuple[object, object]:
        assert (season, number) == ("2026", 15)
        return week(), stats()

    monkeypatch.setattr(sleeper_cli, "_fetch_week", fetch)
    monkeypatch.setattr(sleeper_cli, "_snapshot_now", lambda: NOW)
    out = tmp_path / "report.txt"
    args = ["sleeper", "leak-check", "--captures", str(store.root), "--season", "2026"]
    args += ["--week", "15", "--out", str(out)]
    assert cli.main(args) == 0
    assert "verdict: time-safe" in capsys.readouterr().out
    assert "verdict: time-safe" in out.read_text(encoding="utf-8")
    with pytest.raises(SystemExit, match="already exists"):
        cli.main(args)
