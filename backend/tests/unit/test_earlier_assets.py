"""Scripts of earlier versions are kept and served after an update (#1602)."""

from __future__ import annotations

import os
import time
from collections.abc import Callable
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr

from ontheclock.api import earlier_assets
from ontheclock.api.earlier_assets import KEEP_SECONDS, is_asset_name, keep, on_disk
from ontheclock.config import Settings
from ontheclock.disk_stores import STORES
from ontheclock.main import create_app

YEAR = "public, max-age=31536000, immutable"


def build(root: Path, name: str, files: dict[str, str]) -> Path:
    """A built dashboard: index.html and the given asset files."""
    folder = root / name
    (folder / "assets").mkdir(parents=True)
    (folder / "index.html").write_text("<!doctype html>", encoding="utf-8")
    for file, text in files.items():
        (folder / "assets" / file).write_text(text, encoding="utf-8")
    return folder


def client(dashboard: Path, earlier: Path | None) -> TestClient:
    settings = Settings(
        _env_file=None,
        api_token=SecretStr("t" * 32),
        dashboard_dir=dashboard,
        earlier_assets_dir=earlier,
    )
    return TestClient(create_app(settings))


def aged(path: Path, seconds: float) -> Path:
    then = time.time() - seconds
    os.utime(path, (then, then))
    return path


def wait_until(done: Callable[[], bool]) -> None:
    end = time.monotonic() + 10
    while not done():
        assert time.monotonic() < end, "timed out"
        time.sleep(0.01)


def test_a_page_from_the_version_before_still_gets_its_scripts(tmp_path: Path) -> None:
    kept = tmp_path / "kept"
    old = build(tmp_path, "a", {"share-AAA.js": "old share", "same-SSS.js": "a's"})
    new = build(tmp_path, "b", {"share-BBB.js": "new share", "same-SSS.js": "b's"})
    with client(old, kept):
        pass  # leaving waits for the background copy
    with client(new, kept) as page:
        gone = page.get("/app/assets/share-AAA.js")
        assert (gone.status_code, gone.text) == (200, "old share")
        assert gone.headers["cache-control"] == YEAR
        assert "javascript" in gone.headers["content-type"]
        assert page.get("/app/assets/share-BBB.js").text == "new share"
        assert page.get("/app/assets/same-SSS.js").text == "b's"  # this build's wins
        assert page.head("/app/assets/share-AAA.js").status_code == 200


def test_a_version_that_ran_for_ten_days_is_still_served_after_the_update(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(earlier_assets, "RENEW_SECONDS", 0.01)
    kept = tmp_path / "kept"
    old = build(tmp_path, "a", {"share-AAA.js": "old share"})
    copy = kept / "share-AAA.js"
    with client(old, kept):
        wait_until(copy.exists)
        aged(copy, 10 * 24 * 60 * 60)  # as if it was dated at the start, ten days ago
        wait_until(lambda: time.time() - copy.stat().st_mtime < 60)
    with client(build(tmp_path, "b", {"share-BBB.js": "new"}), kept):
        pass
    assert copy.read_text(encoding="utf-8") == "old share"


def test_only_scripts_that_are_plain_files_are_served_from_the_folder(tmp_path: Path) -> None:
    kept = tmp_path / "kept"
    kept.mkdir()
    (tmp_path / "secret.js").write_text("secret", encoding="utf-8")
    (kept / "old-page.html").write_text("<!doctype html>", encoding="utf-8")
    (kept / "link.js").symlink_to(tmp_path / "secret.js")
    (kept / "deep").mkdir()
    (kept / "deep" / "in.js").write_text("deep", encoding="utf-8")
    with client(build(tmp_path, "a", {}), kept) as page:
        for name in (
            "old-page.html",
            "link.js",
            "deep/in.js",
            "..%2Fsecret.js",
            "%2E%2E/secret.js",
            "missing.js",
        ):
            answer = page.get(f"/app/assets/{name}")
            assert answer.status_code == 404, name
            assert answer.headers["cache-control"] == "no-cache"


def test_without_the_setting_nothing_is_kept_or_added(tmp_path: Path) -> None:
    with client(build(tmp_path, "a", {"x-1.js": "x"}), None) as page:
        assert page.get("/app/assets/x-1.js").headers["cache-control"] == YEAR
        assert page.get("/app/assets/y-1.js").status_code == 404


@pytest.mark.parametrize(
    ("name", "ok"),
    [
        ("player-pic.styles-GfCZVpX3.js", True),
        ("app_1-a.css", True),
        ("..js", False),
        (".hidden.js", False),
        ("a..js", False),
        ("page.html", False),
        ("a.js.part", False),
        ("dir/a.js", False),
        ("a.js\n", False),
    ],
)
def test_asset_names(name: str, ok: bool) -> None:
    assert is_asset_name(name) is ok


def test_cleaning_by_age_never_removes_this_builds_files(tmp_path: Path) -> None:
    dashboard = build(tmp_path, "a", {"now-1.js": "now", "pic.png": "p"})
    kept = tmp_path / "kept"
    kept.mkdir()
    for name in ("now-1.js", "stale-1.js", "recent-1.js", "dead-1.js.7.part", "notes.txt"):
        (kept / name).write_text("now" if name == "now-1.js" else "x", encoding="utf-8")
        aged(kept / name, KEEP_SECONDS + 60)
    aged(kept / "recent-1.js", KEEP_SECONDS - 60)
    keep(dashboard / "assets", kept)
    assert sorted(p.name for p in kept.iterdir()) == ["notes.txt", "now-1.js", "recent-1.js"]
    assert time.time() - (kept / "now-1.js").stat().st_mtime < 60  # dated now


def test_cleaning_by_size_removes_the_oldest_first(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    dashboard = build(tmp_path, "a", {"now-1.js": "n" * 50})
    kept = tmp_path / "kept"
    kept.mkdir()

    def two_old_ones() -> None:
        for name, age in (("older-1.js", 300), ("newer-1.js", 100)):
            (kept / name).write_text("x" * 30, encoding="utf-8")
            aged(kept / name, age)

    two_old_ones()
    block = on_disk((kept / "older-1.js").stat())  # each of the three takes this much
    monkeypatch.setattr(earlier_assets, "MAX_BYTES", block - 1)  # less than this build
    keep(dashboard / "assets", kept)
    assert [p.name for p in kept.iterdir()] == ["now-1.js"]
    monkeypatch.setattr(earlier_assets, "MAX_BYTES", 2 * block)
    two_old_ones()
    keep(dashboard / "assets", kept)
    assert sorted(p.name for p in kept.iterdir()) == ["newer-1.js", "now-1.js"]


def test_many_small_files_are_counted_as_what_they_take_on_disk(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The cap once added file lengths, and ``/healthz`` showed the store over its limit."""
    dashboard = build(tmp_path, "a", {"now-1.js": "n"})
    kept = tmp_path / "kept"
    kept.mkdir()
    for i in range(20):
        (kept / f"old-{i}.js").write_text("x" * 10, encoding="utf-8")  # 200 bytes in all
        aged(kept / f"old-{i}.js", 100 + i)
    block = on_disk((kept / "old-0.js").stat())
    monkeypatch.setattr(earlier_assets, "MAX_BYTES", 5 * block)
    keep(dashboard / "assets", kept)
    assert sum(on_disk(p.stat()) for p in kept.iterdir()) <= 5 * block
    assert sorted(p.name for p in kept.iterdir()) == sorted(
        ["now-1.js", "old-0.js", "old-1.js", "old-2.js", "old-3.js"]
    )


def test_the_cap_stays_under_what_the_disk_count_expects() -> None:
    (store,) = [s for s in STORES if s.name == "earlierScripts"]
    assert store.limit_mb * 1_000_000 > earlier_assets.MAX_BYTES


def test_a_half_copy_is_replaced(tmp_path: Path) -> None:
    dashboard = build(tmp_path, "a", {"now-1.js": "whole file"})
    kept = tmp_path / "kept"
    kept.mkdir()
    (kept / "now-1.js").write_text("who", encoding="utf-8")
    keep(dashboard / "assets", kept)
    assert (kept / "now-1.js").read_text(encoding="utf-8") == "whole file"


def test_a_folder_that_cannot_be_written_is_logged_once_and_the_server_starts(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    blocked = tmp_path / "blocked"
    blocked.write_text("a file, so no folder can be made here", encoding="utf-8")
    dashboard = build(tmp_path, "a", {"x-1.js": "x", "y-1.js": "y"})
    keep(dashboard / "assets", blocked)
    assert sum("not kept" in r.message for r in caplog.records) == 1
    with client(dashboard, blocked) as page:
        assert page.get("/app/assets/x-1.js").text == "x"
        assert page.get("/app/assets/z-1.js").status_code == 404


def test_nothing_is_copied_to_a_nearly_full_volume(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(earlier_assets, "MIN_FREE_BYTES", 1 << 60)
    kept = tmp_path / "kept"
    keep(build(tmp_path, "a", {"x-1.js": "x"}) / "assets", kept)
    assert list(kept.iterdir()) == []
