"""#1166: a browser that asks for an unknown address gets a page that looks like the
app; everything else keeps the JSON answer. The server-made pages share one frame."""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

from ontheclock.api.pages import DARK, LIGHT, PAGE_CSP, PRODUCT_NAME, page
from ontheclock.api.web import API_CSP, dashboard_csp
from ontheclock.config import Settings
from ontheclock.main import create_app

HTML = {"Accept": "text/html,application/xhtml+xml,*/*;q=0.8"}
JSON = {"Accept": "application/json"}


@pytest.fixture
def dashboard(tmp_path: Path) -> Path:
    folder = tmp_path / "dashboard"
    (folder / "assets").mkdir(parents=True)
    (folder / "icons").mkdir()
    (folder / "index.html").write_text("<!doctype html><title>the app</title>")
    (folder / "assets" / "index-abc123.js").write_text("console.log('hi')")
    (folder / "icons" / "icon-180.png").write_bytes(b"\x89PNG-not-really")
    return folder


@pytest.fixture
def client(dashboard: Path):  # type: ignore[no-untyped-def]
    app = create_app(Settings(environment="test", dashboard_dir=dashboard))
    with TestClient(app) as test_client:
        yield test_client


def is_missing_page(answer) -> bool:  # type: ignore[no-untyped-def]
    return answer.status_code == 404 and "This page doesn't exist" in answer.text


# (method, path, headers, gets the page)
CASES = [
    ("GET", "/nope", HTML, True),
    ("GET", "/nope", {}, False),
    ("GET", "/nope", JSON, False),
    ("GET", "/", HTML, False),  # the home address redirects to the app
    ("GET", "/app/nope", HTML, True),
    ("GET", "/app/nope", JSON, False),
    ("GET", "/app/assets/missing.js", HTML, False),
    ("GET", "/api/v1/nope", HTML, False),
    ("GET", "/auth/nope", HTML, False),
    ("GET", "/admin/nope", HTML, False),
    ("GET", "/healthz/nope", HTML, False),
    ("HEAD", "/nope", HTML, True),
    ("POST", "/nope", HTML, False),
]


@pytest.mark.parametrize(("method", "path", "headers", "gets_page"), CASES)
def test_who_gets_the_missing_page(client, method, path, headers, gets_page) -> None:  # type: ignore[no-untyped-def]
    answer = client.request(method, path, headers=headers, follow_redirects=False)
    if method == "HEAD":
        assert (answer.status_code == 404) is True
        assert ("text/html" in answer.headers["content-type"]) is gets_page
        return
    assert is_missing_page(answer) is gets_page
    if not gets_page and path != "/":
        assert answer.status_code == 404
        assert answer.json() == {"detail": "Not Found"}


def test_the_page_looks_like_the_app_and_is_locked_down(client) -> None:  # type: ignore[no-untyped-def]
    for path in ("/nope", "/app/nope"):
        answer = client.get(path, headers=HTML)
        assert answer.status_code == 404
        assert answer.headers["Content-Type"].startswith("text/html")
        assert answer.headers["Cache-Control"] == "no-store"
        assert answer.headers["Content-Security-Policy"] == PAGE_CSP
        assert answer.headers["X-Content-Type-Options"] == "nosniff"
        assert answer.headers["X-Frame-Options"] == "DENY"
        assert "<script" not in answer.text.lower()
        assert PRODUCT_NAME in answer.text
        assert "<svg" in answer.text  # the logo
        assert "The address may be old or have a typo." in answer.text
        for link in ('href="/app/league/"', 'href="/app/"', 'href="/app/guide/"'):
            assert link in answer.text


def test_none_of_the_asked_address_is_shown(client) -> None:  # type: ignore[no-untyped-def]
    for path in (
        "/<script>alert(1)</script>",
        "/app/%3Cscript%3Ealert(1)%3C/script%3E",
        "/xyzzy-plugh",
    ):
        answer = client.get(path, headers=HTML)
        assert answer.status_code == 404
        assert "alert(1)" not in answer.text
        assert "xyzzy" not in answer.text
        assert "&lt;script" not in answer.text


def test_a_route_that_says_not_found_keeps_its_json(dashboard: Path) -> None:
    app = create_app(Settings(environment="test", dashboard_dir=dashboard))

    async def gone() -> None:
        raise HTTPException(404, "That league is not known.")

    app.add_api_route("/gone", gone)
    with TestClient(app) as test_client:
        answer = test_client.get("/gone", headers=HTML)
    assert answer.status_code == 404
    assert answer.json() == {"detail": "That league is not known."}
    assert answer.headers["Content-Security-Policy"] == API_CSP


def test_other_pages_keep_their_own_policies(client) -> None:  # type: ignore[no-untyped-def]
    assert client.get("/healthz").headers["Content-Security-Policy"] == API_CSP
    app_page = client.get("/app/")
    assert app_page.status_code == 200
    assert app_page.headers["Content-Security-Policy"] == dashboard_csp(draft_page=True)
    assert client.get("/app/assets/missing.js", headers=HTML).headers["Cache-Control"] == "no-cache"


def test_favicon_answers_with_the_app_icon(client) -> None:  # type: ignore[no-untyped-def]
    answer = client.get("/favicon.ico", headers=HTML)
    assert answer.status_code == 200
    assert answer.headers["content-type"] == "image/png"
    assert answer.content.startswith(b"\x89PNG")


def test_without_a_dashboard_there_is_no_favicon_and_json_stays() -> None:
    with TestClient(create_app(Settings(environment="test"))) as bare:
        answer = bare.get("/favicon.ico", headers=JSON)
        assert answer.status_code == 404
        assert answer.json() == {"detail": "Not Found"}


def test_the_shared_frame_names_the_site_and_links_back() -> None:
    response = page("Sign-in refused", "<h1>Sign-in refused</h1><p>No.</p>", status=400)
    text = bytes(response.body).decode()
    assert response.status_code == 400
    assert f"<title>Sign-in refused · {PRODUCT_NAME}</title>" in text
    assert f"<span>{PRODUCT_NAME}</span>" in text
    assert "<svg" in text
    assert f"Back to {PRODUCT_NAME}" in text
    assert 'href="/app/"' in text
    assert response.headers["Content-Security-Policy"] == PAGE_CSP
    assert response.headers["Cache-Control"] == "no-store"
    assert b"Back to" not in bytes(page("Admin", "<h1>x</h1>", back=False).body)


def test_the_colors_are_the_sites_own_in_both_modes() -> None:
    """The server's copy of the colors matches ``clients/src/site/tokens.ts``."""
    tokens = (Path(__file__).parents[3] / "clients/src/site/tokens.ts").read_text("utf-8")
    dark, light = tokens.split("export const LIGHT", 1)
    names = {"bg": "bg", "card": "surface", "text": "text", "text-2": "text2", "muted": "muted"}
    names |= {"line": "line", "edge": "lineStrong", "field": "field", "link": "link"}
    names |= {"good": "good", "bad": "bad", "one": "markStarter", "two": "markBackup"}
    for name, token in names.items():
        assert f'  {token}: "{DARK[name]}"' in dark, name
        assert f'  {token}: "{LIGHT[name]}"' in light, name
    assert f'raised: "{DARK["button"]}"' in dark
    assert LIGHT["button"] == LIGHT["card"]
    text = bytes(page("Signed out", "<p>Bye</p>").body).decode()
    assert "@media (prefers-color-scheme:light)" in text
    assert "#0f1318" not in text


def test_the_frame_has_the_apps_title_font_from_this_site_only(client) -> None:  # type: ignore[no-untyped-def]
    answer = client.get("/nope", headers=HTML)
    assert '"Barlow Condensed"' in answer.text
    assert "url(/app/fonts/barlow-condensed-700-v1.woff2)" in answer.text
    assert "h1{font-size:32px" in answer.text
    assert "font-src 'self';" in answer.headers["Content-Security-Policy"]


def test_a_page_that_went_wrong_is_a_block_with_one_amber_button(client) -> None:  # type: ignore[no-untyped-def]
    for answer in (
        client.get("/nope", headers=HTML),
        client.get("/auth/google/start", follow_redirects=False),
    ):
        assert 'class="block"' in answer.text
        assert 'class="mark"' in answer.text
        assert answer.text.count('class="button primary"') <= 1
    assert client.get("/nope", headers=HTML).text.count('class="button primary"') == 1
    assert "button primary" not in bytes(page("Admin", "<p>x</p>").body).decode()
