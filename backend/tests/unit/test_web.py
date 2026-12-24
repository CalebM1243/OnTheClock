"""Security headers on every response, and the dashboard's static files."""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from ontheclock.api.web import API_CSP, DASHBOARD_CSP, dashboard_csp
from ontheclock.config import Settings
from ontheclock.main import create_app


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
        assert page.headers["Content-Security-Policy"] == DASHBOARD_CSP
        assert page.headers["Cache-Control"] == "no-cache"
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
        "img-src 'self' data: https://a.espncdn.com https://sleepercdn.com",
        "style-src 'unsafe-inline'",
        "frame-ancestors 'none'",
        "base-uri 'none'",
    ):
        assert rule in DASHBOARD_CSP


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


def test_the_pictures_switch_reaches_the_served_policy(tmp_path: Path) -> None:
    (tmp_path / "index.html").write_text("<p>hi</p>")
    for value, expected in (("off", False), ("on", True)):
        settings = Settings(environment="test", dashboard_dir=tmp_path, player_pictures=value)
        with TestClient(create_app(settings)) as client:
            policy = client.get("/app/").headers["Content-Security-Policy"]
        assert ("espncdn" in policy) is expected
