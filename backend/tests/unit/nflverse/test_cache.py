from __future__ import annotations

import gzip
import json
from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path

import httpx
import pytest
import respx

from ontheclock.nflverse import cache as cache_module
from ontheclock.nflverse.cache import Cache, NflverseError, NotPublishedError
from ontheclock.nflverse.tables import BASE_URL, TABLES

INJURY_CSV = (
    "season,week,team,gsis_id,report_status\n"
    "2024,1,ARI,00-0039521,Out\n"
    "2024,1,ARI,00-0037141,Questionable\n"
)
INJURY_URL = f"{BASE_URL}/injuries/injuries_2024.csv"
NOW = datetime(2026, 12, 21, 12, 0, tzinfo=UTC)


def make_cache(tmp_path: Path) -> Cache:
    sleeps: list[float] = []
    cache = Cache(tmp_path, sleep=sleeps.append, now=lambda: NOW)
    cache.sleeps = sleeps  # type: ignore[attr-defined]
    return cache


@pytest.fixture
def mock() -> Iterator[respx.MockRouter]:
    with respx.mock(assert_all_called=False) as router:
        yield router


def test_fetch_writes_file_and_manifest(tmp_path: Path, mock: respx.MockRouter) -> None:
    mock.get(INJURY_URL).respond(200, text=INJURY_CSV)
    entry = make_cache(tmp_path).fetch("injuries", 2024)
    assert entry.rows == 2
    assert entry.bytes == len(INJURY_CSV)
    assert entry.fetched_at == "2026-12-21T12:00:00+00:00"
    assert len(entry.sha256) == 64
    assert (tmp_path / "injuries" / "injuries_2024.csv").read_text() == INJURY_CSV
    saved = json.loads((tmp_path / "manifest.json").read_text())
    assert saved["injuries/2024"]["url"] == INJURY_URL
    assert not [p for p in (tmp_path / "injuries").iterdir() if p.name.startswith(".")]


def test_second_fetch_uses_the_cache(tmp_path: Path, mock: respx.MockRouter) -> None:
    route = mock.get(INJURY_URL).respond(200, text=INJURY_CSV)
    cache = make_cache(tmp_path)
    first = cache.fetch("injuries", 2024)
    assert cache.fetch("injuries", 2024) == first
    assert route.call_count == 1
    cache.fetch("injuries", 2024, force=True)
    assert route.call_count == 2


def test_rows_stream_and_detect_tampering(tmp_path: Path, mock: respx.MockRouter) -> None:
    mock.get(INJURY_URL).respond(200, text=INJURY_CSV)
    cache = make_cache(tmp_path)
    cache.fetch("injuries", 2024)
    rows = list(cache.rows("injuries", 2024))
    assert rows[1]["report_status"] == "Questionable"
    (tmp_path / "injuries" / "injuries_2024.csv").write_text(INJURY_CSV.replace("Out", "Out!"))
    with pytest.raises(NflverseError, match="does not match its manifest"):
        list(cache.rows("injuries", 2024))


def test_rows_of_an_unfetched_table_fail(tmp_path: Path) -> None:
    with pytest.raises(NflverseError, match="not in the cache"):
        list(make_cache(tmp_path).rows("injuries", 2024))


def test_missing_file_listed_in_manifest(tmp_path: Path, mock: respx.MockRouter) -> None:
    mock.get(INJURY_URL).respond(200, text=INJURY_CSV)
    cache = make_cache(tmp_path)
    cache.fetch("injuries", 2024)
    (tmp_path / "injuries" / "injuries_2024.csv").unlink()
    with pytest.raises(NflverseError, match="missing"):
        cache.path("injuries", 2024)


def test_falls_back_to_the_next_candidate_name(tmp_path: Path, mock: respx.MockRouter) -> None:
    new = f"{BASE_URL}/stats_player/stats_player_week_2025.csv"
    old = f"{BASE_URL}/player_stats/player_stats_2025.csv"
    header = "player_id,season,week,season_type,position\n"
    mock.get(new).respond(404)
    mock.get(old).respond(200, text=header + "00-1,2025,1,REG,QB\n")
    entry = make_cache(tmp_path).fetch("player_stats", 2025)
    assert entry.url == old


def test_every_candidate_missing_means_not_published(
    tmp_path: Path, mock: respx.MockRouter
) -> None:
    mock.get(url__regex=r".*(stats_player|player_stats).*").respond(404)
    with pytest.raises(NotPublishedError, match="not published"):
        make_cache(tmp_path).fetch("player_stats", 2031)


def test_transient_errors_are_retried_with_backoff(tmp_path: Path, mock: respx.MockRouter) -> None:
    mock.get(INJURY_URL).mock(
        side_effect=[
            httpx.Response(503),
            httpx.ConnectError("boom"),
            httpx.Response(200, text=INJURY_CSV),
        ]
    )
    cache = make_cache(tmp_path)
    assert cache.fetch("injuries", 2024).rows == 2
    assert cache.sleeps == [2.0, 4.0]  # type: ignore[attr-defined]


def test_gives_up_after_three_attempts(tmp_path: Path, mock: respx.MockRouter) -> None:
    route = mock.get(INJURY_URL).respond(502)
    with pytest.raises(NflverseError, match="failed 3 times"):
        make_cache(tmp_path).fetch("injuries", 2024)
    assert route.call_count == 3
    assert not (tmp_path / "manifest.json").exists()


def test_other_status_fails_at_once(tmp_path: Path, mock: respx.MockRouter) -> None:
    route = mock.get(INJURY_URL).respond(403)
    with pytest.raises(NflverseError, match="403"):
        make_cache(tmp_path).fetch("injuries", 2024)
    assert route.call_count == 1


def test_changed_layout_is_refused_and_leaves_nothing(
    tmp_path: Path, mock: respx.MockRouter
) -> None:
    mock.get(INJURY_URL).respond(200, text="season,week\n2024,1\n")
    with pytest.raises(NflverseError, match="lacks columns"):
        make_cache(tmp_path).fetch("injuries", 2024)
    assert list((tmp_path / "injuries").iterdir()) == []
    assert not (tmp_path / "manifest.json").exists()


def test_size_cap(tmp_path: Path, mock: respx.MockRouter, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(cache_module, "MAX_BYTES", 10)
    mock.get(INJURY_URL).respond(200, text=INJURY_CSV)
    with pytest.raises(NflverseError, match="larger than"):
        make_cache(tmp_path).fetch("injuries", 2024)
    assert list((tmp_path / "injuries").iterdir()) == []


def test_gzip_files_are_read(tmp_path: Path, mock: respx.MockRouter) -> None:
    text = "game_id,play_id,posteam,play_type\n2024_01_A_B,1,A,pass\n2024_01_A_B,2,A,run\n"
    url = f"{BASE_URL}/pbp/play_by_play_2024.csv.gz"
    mock.get(url).respond(200, content=gzip.compress(text.encode()))
    cache = make_cache(tmp_path)
    entry = cache.fetch("pbp", 2024)
    assert entry.rows == 2
    assert [r["play_type"] for r in cache.rows("pbp", 2024)] == ["pass", "run"]


def test_plain_file_with_gz_name_is_refused(tmp_path: Path, mock: respx.MockRouter) -> None:
    url = f"{BASE_URL}/pbp/play_by_play_2024.csv.gz"
    mock.get(url).respond(200, text="game_id,play_id,posteam,play_type\n")
    with pytest.raises(NflverseError, match="file type"):
        make_cache(tmp_path).fetch("pbp", 2024)


def test_depth_chart_layouts_both_accepted(tmp_path: Path, mock: respx.MockRouter) -> None:
    old = "season,club_code,week,gsis_id\n2024,ATL,1,00-0035630\n"
    new = "dt,team,gsis_id\n2026-03-14T07:32:09Z,ARI,00-0034381\n"
    mock.get(f"{BASE_URL}/depth_charts/depth_charts_2024.csv").respond(200, text=old)
    mock.get(f"{BASE_URL}/depth_charts/depth_charts_2025.csv").respond(200, text=new)
    cache = make_cache(tmp_path)
    assert cache.fetch("depth_charts", 2024).rows == 1
    assert cache.fetch("depth_charts", 2025).rows == 1


def test_all_seasons_table(tmp_path: Path, mock: respx.MockRouter) -> None:
    text = "season,round,pick,team,gsis_id,position\n2024,1,1,CHI,00-1,QB\n"
    mock.get(f"{BASE_URL}/draft_picks/draft_picks.csv").respond(200, text=text)
    cache = make_cache(tmp_path)
    assert cache.fetch("draft_picks").rows == 1
    assert next(cache.rows("draft_picks"))["team"] == "CHI"


@pytest.mark.parametrize(
    ("table", "season", "message"),
    [
        ("nope", 2024, "unknown table"),
        ("injuries", None, "needs a season"),
        ("injuries", 2008, "starts in 2009"),
        ("draft_picks", 2024, "one file for every season"),
    ],
)
def test_bad_requests(tmp_path: Path, table: str, season: int | None, message: str) -> None:
    with pytest.raises(NflverseError, match=message):
        make_cache(tmp_path).fetch(table, season)


def test_corrupt_manifest(tmp_path: Path) -> None:
    (tmp_path / "manifest.json").write_text("{not json")
    with pytest.raises(NflverseError, match="unreadable manifest"):
        make_cache(tmp_path).manifest()
    (tmp_path / "manifest.json").write_text('{"injuries/2024": {"table": "injuries"}}')
    with pytest.raises(NflverseError, match="wrong shape"):
        make_cache(tmp_path).manifest()


def test_manifest_keeps_other_entries(tmp_path: Path, mock: respx.MockRouter) -> None:
    mock.get(INJURY_URL).respond(200, text=INJURY_CSV)
    mock.get(f"{BASE_URL}/injuries/injuries_2023.csv").respond(
        200, text=INJURY_CSV.replace("2024", "2023")
    )
    cache = make_cache(tmp_path)
    cache.fetch("injuries", 2024)
    cache.fetch("injuries", 2023)
    assert sorted(cache.manifest()) == ["injuries/2023", "injuries/2024"]


def test_every_table_has_urls_and_columns() -> None:
    for spec in TABLES.values():
        assert spec.required
        assert all(spec.required)
        season = 2024 if spec.per_season else None
        assert all(u.startswith(BASE_URL) for u in spec.urls(season))
    with pytest.raises(ValueError, match="per-season"):
        TABLES["injuries"].urls(None)
