"""``ontheclock sleeper weekly`` (``inseason/weekly.py``). All numbers are made up."""

from __future__ import annotations

import hashlib
import json
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from ontheclock import cli, sleeper_cli
from ontheclock.adapters.errors import PlatformUnavailableError
from ontheclock.adapters.sleeper.projections import STAT_ROWS
from ontheclock.domain.models import ScoringSettings
from ontheclock.inseason.leak import compare
from ontheclock.inseason.store import CaptureStore
from ontheclock.waivers.stats import SeasonStats

NOW = datetime(2027, 1, 12, 12, tzinfo=UTC)
STATE = {"season": "2026", "season_type": "post", "week": 1}


def week_rows(
    season: str = "2026", week: int = 15, n: int = 150, day: str | None = "2026-12-21"
) -> list[dict[str, Any]]:
    return [
        {
            "player_id": str(i),
            "season": season,
            "week": week,
            "season_type": "regular",
            "date": day,
            "team": f"T{i % 30}",
            "stats": {"gp": 1.0, "pts_ppr": 10.0, "rec": 3.0},
        }
        for i in range(n)
    ]


class Sleeper:
    """Stands in for the client: answers each week with ``answer(season, week)``."""

    def __init__(self) -> None:
        self.state: Any = STATE
        self.answer: Any = lambda season, week: week_rows(season, week)
        self.asked: list[tuple[str, str, int]] = []

    async def __aenter__(self) -> Sleeper:
        return self

    async def __aexit__(self, *exc: object) -> None:
        return None

    def _give(self, kind: str, season: str, week: int) -> Any:
        self.asked.append((kind, season, week))
        found = self.answer(season, week)
        if isinstance(found, Exception):
            raise found
        return found

    async def get_raw_nfl_state(self) -> Any:
        return self.state

    async def get_raw_week_stats(self, season: str, week: int, *, fresh: bool = False) -> Any:
        assert fresh, "stat corrections must not come from an old edge copy"
        return self._give("stats", season, week)

    async def get_raw_week_projections(self, season: str, week: int) -> Any:
        return self._give("projections", season, week)


@pytest.fixture
def sleeper(monkeypatch: pytest.MonkeyPatch) -> Sleeper:
    fake = Sleeper()
    monkeypatch.setattr(sleeper_cli, "SleeperClient", lambda *args, **kwargs: fake)
    monkeypatch.setattr(sleeper_cli, "_snapshot_now", lambda: NOW)
    return fake


def run(out: Path, *extra: str, kind: str = "stats", season: str = "2026") -> int:
    weeks = () if "--week" in extra else ("--week", "15")
    argv = ["sleeper", "weekly", "--kind", kind, "--season", season, "--out", str(out)]
    return cli.main([*argv, *weeks, *extra])


def saved(folder: Path) -> list[str]:
    return sorted(p.name for p in folder.iterdir()) if folder.exists() else []


def log_lines(folder: Path) -> list[dict[str, Any]]:
    return [json.loads(line) for line in (folder / "read-log.jsonl").read_text().splitlines()]


def test_results_are_saved_as_sent_and_listed(tmp_path: Path, sleeper: Sleeper) -> None:
    assert run(tmp_path, "--week", "14", "--week", "15") == 0
    assert saved(tmp_path) == ["2026-w14.json", "2026-w15.json", "read-log.jsonl"]
    body = (tmp_path / "2026-w15.json").read_bytes()
    assert json.loads(body) == week_rows(week=15)
    assert log_lines(tmp_path)[1] == {
        "file": "2026-w15.json",
        "kind": "stats",
        "season": "2026",
        "week": 15,
        "readAt": "2027-01-12T12:00:00+00:00",
        "bytes": len(body),
        "sha256": hashlib.sha256(body).hexdigest(),
        "rows": 150,
    }


def test_the_files_load_in_season_stats_and_the_leak_check(
    tmp_path: Path, sleeper: Sleeper
) -> None:
    assert run(tmp_path) == 0
    assert run(tmp_path, kind="projections") == 0
    stats = json.loads((tmp_path / "2026-w15.json").read_text())
    projections = json.loads((tmp_path / "projections" / "2026-w15.json").read_text())
    season = SeasonStats.build([STAT_ROWS.validate_python(stats)], [], ScoringSettings())
    assert len(season.week_points(1)) == 150
    store = CaptureStore(tmp_path / "captures")
    before = datetime(2026, 12, 18, tzinfo=UTC)
    store.record("week-projections", "2026/w15", projections, before, rows=len(projections))
    report = compare(store, "2026", 15, projections, stats, NOW)
    assert report.verdict == "time-safe"


def test_a_week_already_there_is_never_replaced(
    tmp_path: Path, sleeper: Sleeper, capsys: pytest.CaptureFixture[str]
) -> None:
    (tmp_path / "2026-w15.json").write_text("kept")
    assert run(tmp_path) == 0
    assert sleeper.asked == []
    assert "already saved" in capsys.readouterr().err
    for _ in range(2):
        assert run(tmp_path, "--again") == 0
    assert (tmp_path / "2026-w15.json").read_text() == "kept"
    assert saved(tmp_path) == [
        "2026-w15-20270112.json",
        "2026-w15-20270112T120000Z.json",
        "2026-w15.json",
        "read-log.jsonl",
    ]
    assert run(tmp_path, "--again") == 1  # both dated names taken: still nothing replaced


@pytest.mark.parametrize(
    "answer",
    [
        [],
        None,
        {"error": "no"},
        ["text"],
        week_rows(n=99),
        [dict(row, team="T1") for row in week_rows()],
        week_rows(week=14),
        week_rows(season="2025"),
        week_rows() + week_rows(week=14, n=1),
        [dict(row, season_type="post") for row in week_rows()],
        [dict(row, stats={}) for row in week_rows()],
        week_rows(day="2027-01-12"),
        PlatformUnavailableError("cut off"),
    ],
)
@pytest.mark.parametrize("kind", ["stats", "projections"])
def test_a_bad_answer_leaves_no_file(
    tmp_path: Path, sleeper: Sleeper, answer: Any, kind: str
) -> None:
    sleeper.answer = lambda season, week: answer
    assert run(tmp_path, kind=kind) == 1
    assert saved(tmp_path) in ([], ["projections"])
    assert saved(tmp_path / "projections") == []


@pytest.mark.parametrize(
    ("state", "season", "over"),
    [
        ({"season": "2026", "season_type": "regular", "week": 15}, "2026", False),
        ({"season": "2026", "season_type": "regular", "week": 16}, "2026", True),
        ({"season": "2026", "season_type": "pre", "week": 1}, "2026", False),
        ({"season": "2026", "season_type": "off", "week": 0}, "2026", True),
        ({"season": "2027", "season_type": "pre", "week": 1}, "2026", True),
        ({"season": "2025", "season_type": "post", "week": 1}, "2026", False),
    ],
)
@pytest.mark.parametrize("kind", ["stats", "projections"])
def test_only_finished_weeks_are_read(
    tmp_path: Path, sleeper: Sleeper, state: Any, season: str, over: bool, kind: str
) -> None:
    sleeper.state = state
    assert run(tmp_path, kind=kind, season=season) == (0 if over else 1)
    assert bool(sleeper.asked) is over


def test_off_season_needs_game_days(tmp_path: Path, sleeper: Sleeper) -> None:
    sleeper.state = {"season": "2026", "season_type": "off", "week": 0}
    sleeper.answer = lambda season, week: week_rows(season, week, day=None)
    assert run(tmp_path) == 1
    assert saved(tmp_path) == []


def test_week_18_is_skipped_before_2021(tmp_path: Path, sleeper: Sleeper) -> None:
    assert run(tmp_path, "--week", "18", season="2020") == 0
    assert sleeper.asked == []


def test_one_bad_week_does_not_stop_the_rest(tmp_path: Path, sleeper: Sleeper) -> None:
    sleeper.answer = lambda s, w: [] if w <= 4 else week_rows(s, w)
    weeks = [a for w in range(1, 6) for a in ("--week", str(w))]
    assert run(tmp_path, *weeks) == 1
    assert saved(tmp_path) == ["2026-w05.json", "read-log.jsonl"]


def test_it_stops_when_sleeper_keeps_failing(tmp_path: Path, sleeper: Sleeper) -> None:
    sleeper.answer = lambda s, w: PlatformUnavailableError("down")
    weeks = [a for w in range(1, 11) for a in ("--week", str(w))]
    assert run(tmp_path, *weeks) == 1
    assert len(sleeper.asked) == 3


def test_a_cut_off_log_line_does_not_swallow_the_next(tmp_path: Path, sleeper: Sleeper) -> None:
    (tmp_path / "read-log.jsonl").write_text('{"file": "cu')
    assert run(tmp_path) == 0
    last = (tmp_path / "read-log.jsonl").read_text().splitlines()[-1]
    assert json.loads(last)["file"] == "2026-w15.json"


@pytest.mark.parametrize(
    ("season", "extra"), [("26", ()), ("2028", ()), ("2026", ("--week", "19"))]
)
def test_bad_arguments(
    tmp_path: Path, sleeper: Sleeper, season: str, extra: tuple[str, ...]
) -> None:
    with pytest.raises(SystemExit):
        run(tmp_path, *extra, season=season)
    assert sleeper.asked == []


def test_an_unreadable_calendar_is_an_error(tmp_path: Path, sleeper: Sleeper) -> None:
    sleeper.state = {"season": None}
    with pytest.raises(SystemExit, match="weekly:"):
        run(tmp_path)


@pytest.mark.parametrize(("minute", "over"), [(-1, False), (0, True)])
def test_the_last_games_must_be_a_day_past(
    tmp_path: Path, sleeper: Sleeper, monkeypatch: pytest.MonkeyPatch, minute: int, over: bool
) -> None:
    # The rows' last game day is 21 December: over from 13:00 UTC the day after.
    now = datetime(2026, 12, 22, 13, tzinfo=UTC) + timedelta(minutes=minute)
    monkeypatch.setattr(sleeper_cli, "_snapshot_now", lambda: now)
    assert run(tmp_path) == (0 if over else 1)
    assert bool(saved(tmp_path)) is over


def test_a_week_that_appears_while_reading_is_not_replaced(
    tmp_path: Path, sleeper: Sleeper
) -> None:
    def answer(season: str, week: int) -> list[dict[str, Any]]:
        (tmp_path / "2026-w15.json").write_text("another run's")
        return week_rows(season, week)

    sleeper.answer = answer
    assert run(tmp_path) == 1
    assert (tmp_path / "2026-w15.json").read_text() == "another run's"
    assert saved(tmp_path) == ["2026-w15.json"]
