"""Security headers on every response, and the dashboard's static files."""

from __future__ import annotations

import base64
import hashlib
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from ontheclock.api.web import (
    API_CSP,
    BAR_PAGES,
    DASHBOARD_CSP,
    PAGE_CACHE,
    PAGE_KEPT_SECONDS,
    PAGE_STALE_SECONDS,
    THEME_INIT_HASH,
    dashboard_csp,
    page_cache,
)
from ontheclock.config import Settings
from ontheclock.main import create_app

REPO_ROOT = Path(__file__).resolve().parents[3]


@pytest.fixture
def dashboard(tmp_path: Path) -> Path:
    folder = tmp_path / "dashboard"
    (folder / "assets").mkdir(parents=True)
    (folder / "index.html").write_text("<!doctype html><title>OnTheClock</title>")
    (folder / "assets" / "index-abc123.js").write_text("console.log('hi')")
    (tmp_path / "secret.txt").write_text("not for the web")
    return folder


def api(**settings: object) -> TestClient:
    return TestClient(create_app(Settings(**{"environment": "test", **settings})))  # type: ignore[arg-type]


def test_api_responses_are_locked_down() -> None:
    with api() as client:
        answer = client.get("/healthz")
    headers = answer.headers
    assert headers["X-Content-Type-Options"] == "nosniff"
    assert headers["Referrer-Policy"] == "no-referrer"
    assert headers["X-Frame-Options"] == "DENY"
    assert headers["Content-Security-Policy"] == API_CSP
    assert headers["Cache-Control"] == "no-store"
    assert "Strict-Transport-Security" not in headers  # only in production


def test_errors_carry_the_headers_too() -> None:
    with api(api_token="s3cret-token") as client:
        answer = client.get("/api/v1/sleeper/drafts/1/context")
    assert answer.status_code == 401
    assert answer.headers["Cache-Control"] == "no-store"
    assert answer.headers["X-Content-Type-Options"] == "nosniff"


def test_production_asks_for_https_and_hides_the_docs() -> None:
    with TestClient(create_app(Settings(environment="production"))) as client:
        answer = client.get("/healthz")
        assert answer.headers["Strict-Transport-Security"] == "max-age=31536000"
        for path in ("/docs", "/redoc", "/openapi.json"):
            assert client.get(path).status_code == 404
        # The clients' contract script reads the schema without the route.
        assert "/healthz" in client.app.openapi()["paths"]  # type: ignore[attr-defined]


def test_the_docs_stay_for_development() -> None:
    with api() as client:
        assert client.get("/openapi.json").status_code == 200


def test_the_dashboard_is_served_with_its_own_policy(dashboard: Path) -> None:
    with api(dashboard_dir=dashboard) as client:
        home = client.get("/", follow_redirects=False)
        assert home.status_code == 307
        assert home.headers["location"] == "/app/"
        page = client.get("/app/")
        assert page.status_code == 200
        assert "OnTheClock" in page.text
        assert page.headers["Content-Security-Policy"] == dashboard_csp(draft_page=True)
        assert page.headers["Cache-Control"] == PAGE_CACHE
        assert page.headers["Referrer-Policy"] == "no-referrer"
        script = client.get("/app/assets/index-abc123.js")
        assert script.status_code == 200
        assert "immutable" in script.headers["Cache-Control"]
        assert script.headers["Content-Security-Policy"] == DASHBOARD_CSP
        missing = client.get("/app/assets/nope.js")
        assert missing.status_code == 404
        assert missing.headers["Cache-Control"] == "no-cache"
        with_query = client.get("/app/?draft=1180000000000000101")
        assert with_query.status_code == 200


def test_only_the_bar_pages_are_kept_and_only_for_a_short_while(dashboard: Path) -> None:
    pages = ("league", "board", "today", "account", "strategies", "guide", "practice")
    for name in pages:
        (dashboard / name).mkdir()
        (dashboard / name / "index.html").write_text(f"<!doctype html><title>{name}</title>")
    (dashboard / "sw.js").write_text("// worker")
    (dashboard / "next.json").write_text("{}")
    with api(dashboard_dir=dashboard) as client:
        kept = {path: client.get(path) for path in sorted(BAR_PAGES)}
        asked_each_time = {
            path: client.get(path)
            for path in (
                # Drawn from settings, or not a place of the bar.
                "/app/strategies/",
                "/app/guide/",
                "/app/practice/",
                # Other spellings of a bar page: the bar never links to them.
                "/app/index.html",
                "/app/league/index.html",
                # What tells a browser of a new version must never be old.
                "/app/sw.js",
                "/app/next.json",
            )
        }
        gone = client.get("/app/league/nothing/")
        unchanged = client.get(
            "/app/league/", headers={"If-None-Match": kept["/app/league/"].headers["etag"]}
        )
        with_query = client.get("/app/?draft=123")
    assert set(kept) == {"/app/", "/app/league/", "/app/board/", "/app/today/", "/app/account/"}
    for path, answer in kept.items():
        assert answer.status_code == 200, path
        assert answer.headers["Cache-Control"] == PAGE_CACHE, path
    for path, answer in asked_each_time.items():
        assert answer.status_code == 200, path
        assert answer.headers["Cache-Control"] == "no-cache", path
    assert gone.status_code == 404
    assert gone.headers["Cache-Control"] == "no-cache"
    assert unchanged.status_code == 304
    assert unchanged.headers["Cache-Control"] == PAGE_CACHE
    assert with_query.headers["Cache-Control"] == PAGE_CACHE


def test_a_kept_page_is_private_and_older_scripts_outlive_it() -> None:
    from ontheclock.api.earlier_assets import KEEP_SECONDS

    assert PAGE_CACHE == "private, max-age=300, stale-while-revalidate=86400"
    assert "public" not in PAGE_CACHE
    assert "immutable" not in PAGE_CACHE
    # A page drawn from a copy made before a deploy must still find its scripts.
    assert PAGE_KEPT_SECONDS + PAGE_STALE_SECONDS < KEEP_SECONDS


@pytest.mark.parametrize("status", [301, 307, 403, 404, 500, 503])
def test_an_answer_that_is_not_the_page_is_never_kept(status: int) -> None:
    for path in BAR_PAGES:
        assert page_cache(path, status) == "no-cache"
        assert page_cache(path, 200) == page_cache(path, 304) == PAGE_CACHE
    assert page_cache("/app/assets/missing.js", 200) == "no-cache"
    assert page_cache("/app/account", 200) == "no-cache"


@pytest.mark.parametrize(
    "path", ["/app/../secret.txt", "/app/%2e%2e/secret.txt", "/app/..%2fsecret.txt"]
)
def test_nothing_outside_the_dashboard_folder_is_served(dashboard: Path, path: str) -> None:
    with api(dashboard_dir=dashboard) as client:
        answer = client.get(path)
    assert "not for the web" not in answer.text


def test_the_dashboard_policy_is_what_the_clients_expect() -> None:
    for rule in (
        "default-src 'none'",
        "script-src 'self'",
        "connect-src 'self'",
        "img-src 'self' data: https://a.espncdn.com https://g.espncdn.com https://sleepercdn.com",
        "style-src 'unsafe-inline'",
        "font-src 'self'",
        "media-src 'self'",  # the front page's clip
        "frame-ancestors 'none'",
        "base-uri 'none'",
    ):
        assert rule in DASHBOARD_CSP


def test_the_script_policy_is_self_plus_the_one_colour_script_by_its_hash() -> None:
    rule = next(r for r in DASHBOARD_CSP.split("; ") if r.startswith("script-src"))
    sources = rule.split()[1:]
    assert sources == ["'self'", f"'{THEME_INIT_HASH}'"]
    assert "unsafe-inline" not in DASHBOARD_CSP.split("style-src")[0]


def test_the_colour_script_hash_is_that_of_the_file_the_build_puts_inline() -> None:
    # One shared file: scripts/theme-init-plugin.mjs inlines it, and clients/tests/
    # theme-init.test.ts makes the same comparison from the other side.
    script = (REPO_ROOT / "clients/src/site/theme-init.js").read_text(encoding="utf-8").strip()
    digest = base64.b64encode(hashlib.sha256(script.encode("utf-8")).digest()).decode("ascii")
    assert f"sha256-{digest}" == THEME_INIT_HASH


def test_the_fonts_are_kept_for_a_year(dashboard: Path) -> None:
    (dashboard / "fonts").mkdir()
    (dashboard / "fonts" / "barlow-v1.woff2").write_bytes(b"wOF2")
    with api(dashboard_dir=dashboard) as client:
        font = client.get("/app/fonts/barlow-v1.woff2")
    assert font.headers["Cache-Control"] == "public, max-age=31536000, immutable"


def test_a_dashboard_folder_without_its_page_is_refused_at_start(tmp_path: Path) -> None:
    with pytest.raises(RuntimeError, match=r"index\.html"):
        create_app(Settings(environment="test", dashboard_dir=tmp_path))


def test_without_a_dashboard_there_is_no_home_page() -> None:
    with api() as client:
        assert client.get("/").status_code == 404
        assert client.get("/app/").status_code == 404


def test_pictures_off_leaves_both_image_servers_out_of_the_policy() -> None:
    off = dashboard_csp(pictures=False)
    assert "img-src 'self' data:;" in off
    assert "espncdn" not in off
    assert "sleepercdn" not in off
    assert dashboard_csp(pictures=True) == DASHBOARD_CSP


@pytest.mark.parametrize("pictures", [True, False])
def test_only_the_draft_page_may_ask_sleeper_and_only_for_that(
    dashboard: Path, pictures: bool
) -> None:
    (dashboard / "league").mkdir()
    (dashboard / "league" / "index.html").write_text("<p>league</p>")
    switch = "on" if pictures else "off"
    with api(dashboard_dir=dashboard, player_pictures=switch) as client:
        for path in ("/app/", "/app/?draft=1180000000000000101", "/app/index.html"):
            policy = client.get(path).headers["Content-Security-Policy"]
            assert "connect-src 'self' https://api.sleeper.app;" in policy
            # Nothing else differs from every other page's policy.
            assert policy.replace(" https://api.sleeper.app", "") == dashboard_csp(
                pictures=pictures
            )
        for path in ("/app/league/", "/app/assets/index-abc123.js", "/app/nothing"):
            policy = client.get(path).headers.get("Content-Security-Policy", "")
            assert "api.sleeper.app" not in policy


def test_the_page_that_hosts_a_draft_may_ask_sleeper_for_its_players(dashboard: Path) -> None:
    (dashboard / "host").mkdir()
    (dashboard / "host" / "index.html").write_text("<p>host</p>")
    with api(dashboard_dir=dashboard) as client:
        for path in ("/app/host/", "/app/host/?tv", "/app/host/index.html"):
            policy = client.get(path).headers["Content-Security-Policy"]
            assert policy == dashboard_csp(draft_page=True)


def test_the_pictures_switch_reaches_the_served_policy(tmp_path: Path) -> None:
    (tmp_path / "index.html").write_text("<p>hi</p>")
    for value, expected in (("off", False), ("on", True)):
        settings = Settings.model_validate(
            {"environment": "test", "dashboard_dir": tmp_path, "player_pictures": value}
        )
        with TestClient(create_app(settings)) as client:
            policy = client.get("/app/").headers["Content-Security-Policy"]
        assert ("espncdn" in policy) is expected


def test_without_a_dashboard_there_is_no_robots_txt() -> None:
    with api() as client:
        assert client.get("/robots.txt").status_code == 404
