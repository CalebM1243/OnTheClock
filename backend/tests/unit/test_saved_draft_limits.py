"""Size limits for the saved drafts (issue #1109): per draft, per account, in all, the
free disk, a reserve for deleting, and what /healthz and the alert say."""

from __future__ import annotations

import sqlite3
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from ontheclock import imports as imports_module
from ontheclock.config import Settings
from ontheclock.imports import IMPORTS_FILE, ImportLimitError, ImportStore
from ontheclock.prediction.corpus import CorpusDraft, CorpusPick
from tests.espn_helpers import espn_past_season
from tests.unit.test_league_imports import (
    SHARE,
    draft,
    imports_api,
    new_account,
    share,
)

LEAGUE = "424242"


@pytest.fixture
def store(tmp_path: Path) -> Iterator[ImportStore]:
    with ImportStore(tmp_path / IMPORTS_FILE, min_free_bytes=0) as opened:
        yield opened


def sized(season: str, extra: int = 0) -> CorpusDraft:
    """The ordinary draft with a longer scoring table, so it stores bigger."""
    base = draft(season)
    table = {f"stat_{n}": float(n) for n in range(extra)}
    return base.model_copy(update={"scoring_table": table})


def stored(store: ImportStore) -> int:
    return store.used_bytes()


# ----------------------------------------------------------------- one draft


@pytest.mark.parametrize(
    "change",
    [{"teams": 33}, {"rounds": 61}],
    ids=["teams", "rounds"],
)
def test_a_draft_over_a_size_limit_is_refused_and_changes_nothing(
    store: ImportStore, change: dict[str, int]
) -> None:
    store.add("1", "espn", LEAGUE, [draft("2025")])
    before = stored(store)
    with pytest.raises(ImportLimitError, match="at most"):
        store.add("1", "espn", LEAGUE, [draft("2024"), draft("2026").model_copy(update=change)])
    assert (len(store), stored(store)) == (1, before)


def test_a_draft_of_too_many_picks_is_refused(
    store: ImportStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(imports_module, "MAX_PICKS", 5)
    assert len(draft().picks) > 5
    with pytest.raises(ImportLimitError, match="picks"):
        store.add("1", "espn", LEAGUE, [draft()])
    assert len(store) == 0
    picks: tuple[CorpusPick, ...] = draft().picks
    assert picks


def test_an_ordinary_league_of_ten_seasons_still_saves(store: ImportStore) -> None:
    seasons = [str(2016 + n) for n in range(10)]
    assert store.add("1", "espn", LEAGUE, [draft(s) for s in seasons]) == 10
    assert len(store) == 10


# --------------------------------------------------- an account and the total


def test_an_account_over_its_share_is_refused_but_may_replace_a_season_with_a_smaller_one(
    tmp_path: Path,
) -> None:
    with ImportStore(tmp_path / IMPORTS_FILE, min_free_bytes=0) as probe:
        probe.add("9", "espn", LEAGUE, [sized("2025", 40)])
        one = probe.used_bytes()
    with ImportStore(
        tmp_path / "b" / IMPORTS_FILE, min_free_bytes=0, max_account_bytes=int(one * 2.5)
    ) as store:
        store.add("1", "espn", LEAGUE, [sized("2025", 40), sized("2024", 40)])
        with pytest.raises(ImportLimitError, match="at most"):
            store.add("1", "espn", LEAGUE, [sized("2023", 40), sized("2022", 40)])
        assert len(store) == 2
        full = store.used_bytes()
        store.add("1", "espn", LEAGUE, [sized("2025", 3)])  # smaller: allowed
        assert store.used_bytes() < full
        assert store.add("2", "espn", LEAGUE, [sized("2025", 40)]) == 1  # others unaffected


def test_a_full_store_refuses_more_but_may_replace_smaller_and_delete(tmp_path: Path) -> None:
    with ImportStore(tmp_path / IMPORTS_FILE, min_free_bytes=0) as probe:
        probe.add("9", "espn", LEAGUE, [sized("2025", 40)])
        one = probe.used_bytes()
    with ImportStore(
        tmp_path / "b" / IMPORTS_FILE, min_free_bytes=0, max_total_bytes=int(one * 2.5)
    ) as store:
        store.add("1", "espn", LEAGUE, [sized("2025", 40)])
        store.add("2", "espn", LEAGUE, [sized("2025", 40)])
        with pytest.raises(ImportLimitError, match="no room"):
            store.add("3", "espn", LEAGUE, [sized("2025", 40)])
        store.add("2", "espn", LEAGUE, [sized("2025", 3)])
        assert store.delete_account("1") == 1
        assert store.add("3", "espn", LEAGUE, [sized("2025", 40)]) == 1


def test_nothing_is_saved_with_little_free_disk_but_deleting_still_works(tmp_path: Path) -> None:
    with ImportStore(tmp_path / IMPORTS_FILE, min_free_bytes=0) as store:
        store.add("1", "espn", LEAGUE, [draft("2025")])
        store.min_free_bytes = 10**15
        with pytest.raises(ImportLimitError, match="disk space"):
            store.add("2", "espn", LEAGUE, [draft("2025")])
        store.add("1", "espn", LEAGUE, [draft("2025")])  # same size again: not growth
        assert store.delete_account("1") == 1


# ----------------------------------------------------------------- the reserve


def test_a_delete_on_a_full_disk_gives_the_reserve_back_and_goes_through(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    with ImportStore(tmp_path / IMPORTS_FILE, min_free_bytes=0) as store:
        store.add("1", "espn", LEAGUE, [draft("2025")])
        assert store.reserve_path.stat().st_size == store.reserve_bytes
        real = store._writing
        calls = {"n": 0}

        def failing_once():  # type: ignore[no-untyped-def]
            calls["n"] += 1
            if calls["n"] == 1 and store.reserve_path.exists():
                raise sqlite3.OperationalError("database or disk is full")
            return real()

        monkeypatch.setattr(store, "_writing", failing_once)
        assert store.delete_account("1") == 1
        assert not store.reserve_path.exists()
        monkeypatch.undo()
        store.add("2", "espn", LEAGUE, [draft("2025")])
        assert store.reserve_path.exists(), "kept again once there is room"


def test_another_error_is_not_swallowed(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    with ImportStore(tmp_path / IMPORTS_FILE, min_free_bytes=0) as store:

        def broken():  # type: ignore[no-untyped-def]
            raise sqlite3.OperationalError("database is locked")

        monkeypatch.setattr(store, "_writing", broken)
        with pytest.raises(sqlite3.OperationalError, match="locked"):
            store.delete_account("1")
        assert store.reserve_path.exists()


def test_the_reserve_is_not_taken_when_the_disk_has_no_room_for_it(tmp_path: Path) -> None:
    with ImportStore(tmp_path / IMPORTS_FILE, min_free_bytes=10**15) as store:
        assert not store.reserve_path.exists()


# ----------------------------------------------------------------- the routes


def test_a_share_over_a_limit_gets_a_plain_409_and_saves_nothing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, fake_sleeper: object
) -> None:
    monkeypatch.setattr(imports_module, "MAX_TEAMS", 4)
    with imports_api(tmp_path) as api:
        caleb = new_account(api)
        answer = share(api, caleb, seasons=[espn_past_season("2025")])
        assert answer.status_code == 409
        assert "at most" in answer.json()["detail"]
        assert api.get(SHARE, headers=caleb).json()["shared"] is False


def test_an_ordinary_share_still_saves(tmp_path: Path, fake_sleeper: object) -> None:
    with imports_api(tmp_path) as api:
        caleb = new_account(api)
        assert share(api, caleb, seasons=[espn_past_season("2025")]).status_code == 200


def test_healthz_shows_the_shared_drafts_share_and_the_free_disk(
    tmp_path: Path, fake_sleeper: object
) -> None:
    with imports_api(tmp_path, imports_total_mb=1) as api:
        caleb = new_account(api)
        share(api, caleb, seasons=[espn_past_season("2025")])
        body = api.get("/healthz").json()
        assert body["storeUse"]["sharedDrafts"]["share"] > 0
        assert body["diskFreeMb"] > 0


def test_the_limits_are_settings_with_the_defaults_above() -> None:
    settings = Settings(environment="test")
    assert settings.imports_account_limit_mb * 1_000_000 == imports_module.ACCOUNT_BYTES
    assert settings.imports_total_limit_mb * 1_000_000 == imports_module.TOTAL_BYTES
    assert settings.imports_min_free_mb * 1_000_000 == imports_module.MIN_FREE_BYTES


def test_the_app_passes_the_settings_to_the_store(tmp_path: Path, fake_sleeper: object) -> None:
    with imports_api(
        tmp_path, imports_account_mb=3, imports_total_mb=7, imports_min_free_mb=0
    ) as api:
        store = api.app.state.imports  # type: ignore[attr-defined]
        assert (store.max_account_bytes, store.max_total_bytes, store.min_free_bytes) == (
            3_000_000,
            7_000_000,
            0,
        )


# ------------------------------------------------------------- review of 9c5a1e21


def test_expiring_old_drafts_also_uses_the_reserve_on_a_full_disk(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    with ImportStore(tmp_path / IMPORTS_FILE, min_free_bytes=0) as store:
        store.add("1", "espn", LEAGUE, [draft("2025")])
        real = store._writing
        calls = {"n": 0}

        def failing_once():  # type: ignore[no-untyped-def]
            calls["n"] += 1
            if calls["n"] == 1:
                raise sqlite3.OperationalError("database or disk is full")
            return real()

        monkeypatch.setattr(store, "_writing", failing_once)
        assert store.expire() == 0
        assert not store.reserve_path.exists()
        assert calls["n"] == 2


def test_healthz_free_disk_is_in_megabytes(tmp_path: Path, fake_sleeper: object) -> None:
    import shutil

    with imports_api(tmp_path) as api:
        said = api.get("/healthz").json()["diskFreeMb"]
    real = shutil.disk_usage(tmp_path).free // 1_000_000
    assert abs(said - real) <= max(200, real // 10)


def test_the_reserve_is_kept_only_while_the_floor_stays_free(tmp_path: Path) -> None:
    with ImportStore(tmp_path / IMPORTS_FILE, min_free_bytes=1_000_000) as store:
        store.reserve_path.unlink(missing_ok=True)
        free = {"now": 1_000_000 + store.reserve_bytes - 1}
        store.free_bytes = lambda: free["now"]  # type: ignore[method-assign]
        store._hold_reserve()
        assert not store.reserve_path.exists()
        free["now"] += 1
        store._hold_reserve()
        assert store.reserve_path.exists()


def test_a_half_written_reserve_is_removed(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    with ImportStore(tmp_path / IMPORTS_FILE, min_free_bytes=0) as store:
        store.reserve_path.unlink()

        def full(*_: object) -> None:
            raise OSError(28, "No space left on device")

        monkeypatch.setattr(Path, "replace", full)
        store._hold_reserve()
        monkeypatch.undo()
        assert not store.reserve_path.exists()
        assert list(tmp_path.glob("*.part")) == []


def test_a_store_open_only_to_delete_has_the_settings_too(tmp_path: Path) -> None:
    from ontheclock.main import _imports_for_deletion

    path = tmp_path / IMPORTS_FILE
    with ImportStore(path, min_free_bytes=0):
        pass
    settings = Settings(
        environment="test", imports_account_mb=3, imports_total_mb=7, imports_min_free_mb=0
    )
    closed = _imports_for_deletion(path, None, settings)
    with closed as found:
        assert isinstance(found, ImportStore)
        store = found
        assert not store.readable
        assert (store.max_account_bytes, store.max_total_bytes, store.min_free_bytes) == (
            3_000_000,
            7_000_000,
            0,
        )
        assert store.reserve_bytes == 5_000_000


# ----------------------------------------------- limits chosen from the volume


class _Usage:
    def __init__(self, total: int) -> None:
        self.total = total
        self.free = 10**12


def _settings(tmp_path: Path, **values: Any) -> Settings:
    return Settings(environment="test", accounts_db=tmp_path / "data" / "accounts.db", **values)


def test_a_small_volume_gets_the_smaller_totals_and_a_large_one_the_defaults(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("ontheclock.config.shutil.disk_usage", lambda _: _Usage(500_000_000))
    small = _settings(tmp_path)
    assert small.small_volume
    assert (small.imports_account_limit_mb, small.imports_total_limit_mb) == (3, 20)
    assert small.league_copies_limit_mb == 20
    monkeypatch.setattr("ontheclock.config.shutil.disk_usage", lambda _: _Usage(5_000_000_000))
    large = _settings(tmp_path)
    assert not large.small_volume
    assert (large.imports_account_limit_mb, large.imports_total_limit_mb) == (10, 100)
    assert large.league_copies_limit_mb == 50
    monkeypatch.setattr("ontheclock.config.shutil.disk_usage", lambda _: _Usage(1_000_000_000))
    assert _settings(tmp_path).small_volume, "1 GB or less counts as small"


def test_a_setting_overrides_the_volume(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("ontheclock.config.shutil.disk_usage", lambda _: _Usage(500_000_000))
    chosen = _settings(
        tmp_path, imports_account_mb=8, imports_total_mb=60, league_copies_total_mb=45
    )
    assert (chosen.imports_account_limit_mb, chosen.imports_total_limit_mb) == (8, 60)
    assert chosen.league_copies_limit_mb == 45


def test_a_volume_that_cannot_be_read_counts_as_small_and_no_file_means_not(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def broken(_: object) -> None:
        raise OSError("no such device")

    monkeypatch.setattr("ontheclock.config.shutil.disk_usage", broken)
    assert _settings(tmp_path).small_volume
    assert not Settings(environment="test").small_volume


def test_the_app_uses_the_volume_size_for_its_stores(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, fake_sleeper: object
) -> None:
    monkeypatch.setattr("ontheclock.config.shutil.disk_usage", lambda _: _Usage(500_000_000))
    with imports_api(tmp_path, imports_min_free_mb=0) as api:
        store = api.app.state.imports  # type: ignore[attr-defined]
        assert (store.max_account_bytes, store.max_total_bytes) == (3_000_000, 20_000_000)


def test_the_reserve_is_written_again_when_an_accounts_share_grows(tmp_path: Path) -> None:
    path = tmp_path / IMPORTS_FILE
    with ImportStore(path, min_free_bytes=0, max_account_bytes=3_000_000) as small:
        assert small.reserve_path.stat().st_size == 5_000_000
    with ImportStore(path, min_free_bytes=0, max_account_bytes=10_000_000) as larger:
        assert larger.reserve_path.stat().st_size == 12_000_000
    with ImportStore(path, min_free_bytes=0, max_account_bytes=3_000_000) as smaller:
        assert smaller.reserve_path.stat().st_size == 12_000_000, "a larger one is left"
