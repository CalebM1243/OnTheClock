from __future__ import annotations

import gzip
import json
import os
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


# --------------------------------------------------------------- review round 1


def _bad_gzip_text() -> bytes:
    return gzip.compress(b"game_id,play_id,posteam,play_type\n" + b"a,1,A,pass\n" * 50)


PBP_URL = f"{BASE_URL}/pbp/play_by_play_2024.csv.gz"


def test_truncated_gzip_is_retried_then_reported(tmp_path: Path, mock: respx.MockRouter) -> None:
    route = mock.get(PBP_URL).respond(200, content=_bad_gzip_text()[:-15])
    cache = make_cache(tmp_path)
    with pytest.raises(NflverseError, match="failed 3 times"):
        cache.fetch("pbp", 2024)
    assert route.call_count == 3
    assert cache.sleeps == [2.0, 4.0]  # type: ignore[attr-defined]
    assert list((tmp_path / "pbp").iterdir()) == []


def test_truncated_download_heals_on_retry(tmp_path: Path, mock: respx.MockRouter) -> None:
    good = _bad_gzip_text()
    mock.get(PBP_URL).mock(
        side_effect=[httpx.Response(200, content=good[:-15]), httpx.Response(200, content=good)]
    )
    assert make_cache(tmp_path).fetch("pbp", 2024).rows == 50


def test_gzip_magic_with_junk(tmp_path: Path, mock: respx.MockRouter) -> None:
    mock.get(PBP_URL).respond(200, content=b"\x1f\x8b" + b"junk" * 20)
    with pytest.raises(NflverseError, match="failed 3 times"):
        make_cache(tmp_path).fetch("pbp", 2024)


def test_non_utf8_csv(tmp_path: Path, mock: respx.MockRouter) -> None:
    mock.get(INJURY_URL).respond(200, content=b"season,week\n\xff\xfe,1\n")
    with pytest.raises(NflverseError, match="damaged"):
        make_cache(tmp_path).fetch("injuries", 2024)


def test_undecodable_content_encoding_is_retried(tmp_path: Path, mock: respx.MockRouter) -> None:
    route = mock.get(INJURY_URL).mock(
        side_effect=lambda request: httpx.Response(
            200,
            headers={"Content-Encoding": "gzip"},
            stream=httpx.ByteStream(b"not gzip"),
        )
    )
    with pytest.raises(NflverseError, match="failed 3 times"):
        make_cache(tmp_path).fetch("injuries", 2024)
    assert route.call_count == 3


def test_oversized_field_is_an_nflverse_error(tmp_path: Path, mock: respx.MockRouter) -> None:
    big = "x" * 200_000
    mock.get(INJURY_URL).respond(
        200, text=f"season,week,team,gsis_id,report_status\n2024,1,{big},00-1,Out\n"
    )
    with pytest.raises(NflverseError):
        make_cache(tmp_path).fetch("injuries", 2024)


def test_disk_errors_become_nflverse_errors(
    tmp_path: Path, mock: respx.MockRouter, monkeypatch: pytest.MonkeyPatch
) -> None:
    mock.get(INJURY_URL).respond(200, text=INJURY_CSV)

    def boom(*args: object, **kwargs: object) -> tuple[int, str]:
        raise OSError(28, "No space left on device")

    monkeypatch.setattr("ontheclock.nflverse.cache.tempfile.mkstemp", boom)
    with pytest.raises(NflverseError, match="cannot write"):
        make_cache(tmp_path).fetch("injuries", 2024)


def test_replace_failure_is_reported_and_cleaned(
    tmp_path: Path, mock: respx.MockRouter, monkeypatch: pytest.MonkeyPatch
) -> None:
    mock.get(INJURY_URL).respond(200, text=INJURY_CSV)
    monkeypatch.setattr(
        "ontheclock.nflverse.cache.os.replace", lambda *a, **k: (_ for _ in ()).throw(OSError("x"))
    )
    with pytest.raises(NflverseError, match="cannot write"):
        make_cache(tmp_path).fetch("injuries", 2024)
    assert list((tmp_path / "injuries").iterdir()) == []


def test_manifest_write_failure_leaves_no_temp_file(
    tmp_path: Path, mock: respx.MockRouter, monkeypatch: pytest.MonkeyPatch
) -> None:
    mock.get(INJURY_URL).respond(200, text=INJURY_CSV)
    real = os.replace

    def replace(src: str, dst: str) -> None:
        if str(dst).endswith("manifest.json"):
            raise OSError("read-only")
        real(src, dst)

    monkeypatch.setattr("ontheclock.nflverse.cache.os.replace", replace)
    with pytest.raises(NflverseError, match="cannot write"):
        make_cache(tmp_path).fetch("injuries", 2024)
    assert not [p for p in tmp_path.iterdir() if p.name.startswith(".tmp-")]


def test_total_deadline_stops_a_slow_download(tmp_path: Path, mock: respx.MockRouter) -> None:
    mock.get(INJURY_URL).respond(200, text=INJURY_CSV)
    ticks = iter([0.0, cache_module.DEADLINE_S + 1.0])
    cache = Cache(tmp_path, sleep=lambda _s: None, clock=lambda: next(ticks))
    with pytest.raises(NflverseError, match="took longer"):
        cache.fetch("injuries", 2024)
    assert list((tmp_path / "injuries").iterdir()) == []


def test_decompressed_size_cap(
    tmp_path: Path, mock: respx.MockRouter, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(cache_module, "MAX_DECOMPRESSED", 200)
    mock.get(PBP_URL).respond(200, content=_bad_gzip_text())
    with pytest.raises(NflverseError, match="size limit"):
        make_cache(tmp_path).fetch("pbp", 2024)


def test_exact_size_limits(
    tmp_path: Path, mock: respx.MockRouter, monkeypatch: pytest.MonkeyPatch
) -> None:
    size = len(INJURY_CSV)
    monkeypatch.setattr(cache_module, "MAX_BYTES", size)
    mock.get(INJURY_URL).respond(200, text=INJURY_CSV)
    assert make_cache(tmp_path / "a").fetch("injuries", 2024).bytes == size
    monkeypatch.setattr(cache_module, "MAX_BYTES", size - 1)
    with pytest.raises(NflverseError, match="larger than"):
        make_cache(tmp_path / "b").fetch("injuries", 2024)


def test_deleted_or_short_cached_file_is_downloaded_again(
    tmp_path: Path, mock: respx.MockRouter
) -> None:
    route = mock.get(INJURY_URL).respond(200, text=INJURY_CSV)
    cache = make_cache(tmp_path)
    cache.fetch("injuries", 2024)
    path = tmp_path / "injuries" / "injuries_2024.csv"
    path.unlink()
    cache.fetch("injuries", 2024)
    assert route.call_count == 2
    path.write_text(INJURY_CSV[:20])
    cache.fetch("injuries", 2024)
    assert route.call_count == 3
    assert path.read_text() == INJURY_CSV


def test_default_client_follows_redirects_and_has_timeouts(
    tmp_path: Path, mock: respx.MockRouter, monkeypatch: pytest.MonkeyPatch
) -> None:
    cdn = "https://objects.githubusercontent.com/abc/injuries_2024.csv"
    mock.get(INJURY_URL).respond(302, headers={"Location": cdn})
    mock.get(cdn).respond(200, text=INJURY_CSV)
    seen: dict[str, object] = {}
    real_client = httpx.Client

    class Spy(real_client):  # type: ignore[misc, valid-type]
        def __init__(self, **kwargs: object) -> None:
            seen.update(kwargs)
            self.closed = False
            super().__init__(**kwargs)

        def close(self) -> None:
            seen["closed"] = True
            super().close()

    monkeypatch.setattr("ontheclock.nflverse.cache.httpx.Client", Spy)
    assert Cache(tmp_path).fetch("injuries", 2024).rows == 2
    assert seen["timeout"] is cache_module.TIMEOUT
    assert seen["follow_redirects"] is True
    assert seen["closed"] is True


def test_injected_client_is_not_closed(tmp_path: Path, mock: respx.MockRouter) -> None:
    mock.get(INJURY_URL).respond(200, text=INJURY_CSV)
    with httpx.Client() as client:
        Cache(tmp_path, client=client).fetch("injuries", 2024)
        assert not client.is_closed


@pytest.mark.parametrize("status", [429, 500, 503])
def test_retried_statuses_leave_no_temp_files(
    tmp_path: Path, mock: respx.MockRouter, status: int
) -> None:
    mock.get(INJURY_URL).mock(
        side_effect=[httpx.Response(status), httpx.Response(200, text=INJURY_CSV)]
    )
    assert make_cache(tmp_path).fetch("injuries", 2024).rows == 2
    assert [p.name for p in (tmp_path / "injuries").iterdir()] == ["injuries_2024.csv"]


def test_410_means_not_published(tmp_path: Path, mock: respx.MockRouter) -> None:
    mock.get(INJURY_URL).respond(410)
    with pytest.raises(NotPublishedError):
        make_cache(tmp_path).fetch("injuries", 2024)


def test_refused_download_leaves_no_temp_file(tmp_path: Path, mock: respx.MockRouter) -> None:
    mock.get(INJURY_URL).respond(403)
    with pytest.raises(NflverseError):
        make_cache(tmp_path).fetch("injuries", 2024)
    assert list((tmp_path / "injuries").iterdir()) == []


def test_first_season_is_accepted_and_nested_out_dir_is_created(
    tmp_path: Path, mock: respx.MockRouter
) -> None:
    mock.get(f"{BASE_URL}/injuries/injuries_2009.csv").respond(200, text=INJURY_CSV)
    nested = tmp_path / "a" / "b" / "nflverse"
    assert Cache(nested).fetch("injuries", 2009).season == 2009
    assert (nested / "manifest.json").is_file()


def test_leftover_partial_files_are_swept(tmp_path: Path, mock: respx.MockRouter) -> None:
    (tmp_path / "injuries").mkdir()
    (tmp_path / "injuries" / ".part-dead").write_text("half")
    mock.get(INJURY_URL).respond(200, text=INJURY_CSV)
    make_cache(tmp_path).fetch("injuries", 2024)
    assert [p.name for p in (tmp_path / "injuries").iterdir()] == ["injuries_2024.csv"]


def test_import_leaves_the_csv_field_limit_alone() -> None:
    import csv

    assert csv.field_size_limit() == 131072


# --------------------------------------------------------------- review round 2


class _Dribble(httpx.SyncByteStream):
    """A slow server: tiny pieces, each one 'taking' a second on the fake clock."""

    def __init__(self, clock: list[float], pieces: int) -> None:
        self._clock = clock
        self._pieces = pieces
        self.sent = 0

    def __iter__(self) -> Iterator[bytes]:
        for _ in range(self._pieces):
            self._clock[0] += 1.0
            self.sent += 1
            yield b"x"


def test_deadline_fires_on_a_server_sending_one_byte_at_a_time(
    tmp_path: Path, mock: respx.MockRouter, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(cache_module, "DEADLINE_S", 5)
    now = [0.0]
    stream = _Dribble(now, pieces=1000)
    mock.get(INJURY_URL).mock(side_effect=lambda request: httpx.Response(200, stream=stream))
    cache = Cache(tmp_path, sleep=lambda _s: None, clock=lambda: now[0])
    with pytest.raises(NflverseError, match="took longer than 5 seconds"):
        cache.fetch("injuries", 2024)
    assert stream.sent < 20  # stopped at the deadline, not after a thousand pieces
    assert list((tmp_path / "injuries").iterdir()) == []


def test_write_failure_during_download_is_an_nflverse_error(
    tmp_path: Path, mock: respx.MockRouter, monkeypatch: pytest.MonkeyPatch
) -> None:
    mock.get(INJURY_URL).respond(200, text=INJURY_CSV)
    real = os.fdopen

    class Full:
        def __init__(self, handle: object) -> None:
            self._handle = handle

        def __enter__(self) -> Full:
            return self

        def __exit__(self, *exc: object) -> None:
            self._handle.close()  # type: ignore[attr-defined]

        def write(self, data: bytes) -> int:
            raise OSError(28, "No space left on device")

    monkeypatch.setattr(
        "ontheclock.nflverse.cache.os.fdopen", lambda fd, mode: Full(real(fd, mode))
    )
    with pytest.raises(NflverseError, match="cannot write"):
        make_cache(tmp_path).fetch("injuries", 2024)
    assert list((tmp_path / "injuries").iterdir()) == []


def test_unwritable_cache_directory(tmp_path: Path, mock: respx.MockRouter) -> None:
    mock.get(INJURY_URL).respond(200, text=INJURY_CSV)
    (tmp_path / "injuries").write_text("a file where the directory should be")
    with pytest.raises(NflverseError, match="cannot write under"):
        make_cache(tmp_path).fetch("injuries", 2024)


def test_decompressed_limit_is_inclusive(
    tmp_path: Path, mock: respx.MockRouter, monkeypatch: pytest.MonkeyPatch
) -> None:
    text = "game_id,play_id,posteam,play_type\n2024_01_A_B,1,A,pass\n"
    mock.get(PBP_URL).respond(200, content=gzip.compress(text.encode()))
    monkeypatch.setattr(cache_module, "MAX_DECOMPRESSED", len(text))
    assert make_cache(tmp_path / "a").fetch("pbp", 2024).rows == 1
    monkeypatch.setattr(cache_module, "MAX_DECOMPRESSED", len(text) - 1)
    with pytest.raises(NflverseError, match="size limit"):
        make_cache(tmp_path / "b").fetch("pbp", 2024)
