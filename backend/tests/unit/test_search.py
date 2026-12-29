"""What search engines may list: nothing until the switch is on, then the public pages only."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from ontheclock.api.search import (
    NOINDEX,
    PAGES,
    PREVIEWED,
    SearchListing,
    with_address,
    with_picture,
)
from ontheclock.api.web import PAGE_CACHE
from ontheclock.config import Settings
from ontheclock.main import create_app

REPO_ROOT = Path(__file__).resolve().parents[3]
SITE = "https://site.example"
HEAD = (
    "<!doctype html><html><head><title>Handcuff</title>\n"
    '<meta property="og:image" content="/app/share.png" />\n</head><body>{0}</body></html>'
)
ALWAYS = [
    "/app/",
    "/app/guide/",
    "/app/privacy/",
    "/app/terms/",
    "/app/new/",
    "/app/guillotine/",
    "/app/team-names/",
    "/app/draft-order/",
]
PRIVATE = [
    "/app/league/",
    "/app/account/",
    "/app/board/",
    "/app/index.html",
    "/app/guide/index.html",
    "/app/assets/index-abc123.js",
    "/app/nope/",
    "/healthz",
    "/admin",
    "/auth/me",
    "/api/v1/stats",
    "/api/v1/sleeper/drafts/1/context",
]


@pytest.fixture
def dashboard(tmp_path: Path) -> Path:
    folder = tmp_path / "dashboard"
    names = [page.file for page in PAGES]
    names += [f"{name}/index.html" for name in ("league", "account", "board")]
    for name in names:
        (folder / name).parent.mkdir(parents=True, exist_ok=True)
        (folder / name).write_text(HEAD.format(name))
    (folder / "assets").mkdir()
    (folder / "assets" / "index-abc123.js").write_text("console.log('hi')")
    (folder / "share.png").write_bytes(b"\x89PNG")
    return folder


def client(dashboard: Path, *, host: str = SITE, **settings: Any) -> TestClient:
    values = {"environment": "test", "dashboard_dir": dashboard, **settings}
    return TestClient(create_app(Settings.model_validate(values)), base_url=host)


def listed(dashboard: Path, *, host: str = SITE, **settings: Any) -> TestClient:
    return client(dashboard, host=host, search_listing=True, public_url=SITE, **settings)


OPEN: dict[str, Any] = {"stats_public": True}


@pytest.mark.parametrize("settings", [{}, {"public_url": SITE}, {"public_url": SITE, **OPEN}])
def test_nothing_is_listed_until_the_switch_is_on(
    dashboard: Path, settings: dict[str, Any]
) -> None:
    with client(dashboard, **settings) as web:
        for path in ["/", "/robots.txt", "/app/share.png", *(p.path for p in PAGES), *PRIVATE]:
            answer = web.get(path, follow_redirects=False)
            assert answer.headers["X-Robots-Tag"] == NOINDEX, path
        assert web.get("/sitemap.xml").status_code == 404
        robots = web.get("/robots.txt").text
    assert "Sitemap" not in robots
    # A crawler kept from a page never reads its "noindex" and may list the bare address.
    assert "Disallow: /\n" not in robots
    assert "Disallow: /app" not in robots


def test_the_switch_lists_the_public_pages_and_nothing_else(dashboard: Path) -> None:
    with listed(dashboard) as web:
        for path in ALWAYS:
            answer = web.get(path)
            assert answer.status_code == 200
            assert "X-Robots-Tag" not in answer.headers, path
        for path in PRIVATE:
            assert web.get(path, follow_redirects=False).headers["X-Robots-Tag"] == NOINDEX, path
        assert "X-Robots-Tag" not in web.get("/app/share.png").headers


def test_a_page_behind_a_sign_in_box_waits_for_its_own_setting(dashboard: Path) -> None:
    waiting = ["/app/stats/", "/app/strategies/"]
    with listed(dashboard) as web:
        for path in waiting:
            assert web.get(path).headers["X-Robots-Tag"] == NOINDEX
    with listed(dashboard, **OPEN) as web:
        for path in waiting:
            assert "X-Robots-Tag" not in web.get(path).headers
        robots = web.get("/robots.txt").text.splitlines()
    # The page is drawn from these answers, so a crawler must be able to read them.
    assert robots.index("Allow: /api/v1/strategies") < robots.index("Disallow: /api/")


@pytest.mark.parametrize(
    ("query", "open_"),
    [
        ("from=reddit", True),
        ("utm_source=x&ref=y", True),
        ("draft=1180000000000000101", False),
        ("from=x&league=5", False),
        ("paste=1", False),
    ],
)
def test_an_address_that_names_a_draft_or_league_is_never_listed(
    dashboard: Path, query: str, open_: bool
) -> None:
    with listed(dashboard) as web:
        answer = web.get(f"/app/?{query}")
    assert ("X-Robots-Tag" not in answer.headers) is open_


def test_another_host_name_of_the_same_server_is_not_listed(dashboard: Path) -> None:
    with listed(dashboard, host="https://old.up.railway.app") as web:
        for path in ALWAYS:
            answer = web.get(path)
            assert answer.headers["X-Robots-Tag"] == NOINDEX
            assert f'href="{SITE}{path}"' in answer.text


def test_the_sitemap_holds_exactly_the_listed_pages(dashboard: Path) -> None:
    with listed(dashboard, stats_public=True) as web:
        answer = web.get("/sitemap.xml")
        assert answer.headers["content-type"].startswith("application/xml")
        found = re.findall(r"<url><loc>([^<]*)</loc></url>", answer.text)
        assert found == [
            f"{SITE}{path}"
            for path in [
                *ALWAYS,
                "/app/stats/",
                "/app/strategies/",
                "/app/handcuffs/",
                "/app/milestones/",
            ]
        ]
        for address in found:
            assert "X-Robots-Tag" not in web.get(address).headers
        assert f"Sitemap: {SITE}/sitemap.xml" in web.get("/robots.txt").text


def test_each_page_names_its_one_address_and_a_full_picture_address(dashboard: Path) -> None:
    # Without the switch too: chat apps need the full picture address as soon as it's shared.
    with client(dashboard, public_url=SITE) as web:
        for page in PAGES:
            text = web.get(f"{page.path}?from=reddit").text
            assert text.count('rel="canonical"') == 1
            assert f'<link rel="canonical" href="{SITE}{page.path}">' in text
            assert f'content="{SITE}/app/share.png"' in text
            assert text.count("application/ld+json") == (1 if page.path == "/app/" else 0)
        assert "canonical" not in web.get("/app/league/").text


def test_a_link_to_any_other_page_still_shows_the_picture_and_stays_unlisted(
    dashboard: Path,
) -> None:
    with listed(dashboard) as web:
        for path in ("/app/league/", "/app/account/", "/app/board/"):
            answer = web.get(f"{path}?draft=123")
            assert f'content="{SITE}/app/share.png"' in answer.text
            assert "canonical" not in answer.text
            assert answer.headers["X-Robots-Tag"] == NOINDEX
    assert {f"{name}/index.html" for name in ("league", "account", "board")} <= set(PREVIEWED)


def test_with_no_address_known_the_pages_are_served_as_built(
    dashboard: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("RAILWAY_PUBLIC_DOMAIN", raising=False)
    with client(dashboard) as web:
        assert web.get("/app/").text == HEAD.format("index.html")


def test_a_pages_own_picture_gets_the_full_address_and_nothing_else_does() -> None:
    page = (
        '<meta property="og:image" content="/app/share-host.png" />\n'
        '<link href="/app/icon.png"><p content="/app/share-host.png">'
    )
    assert with_picture(page, SITE) == page.replace(
        '<meta property="og:image" content="/app/share-host.png"',
        f'<meta property="og:image" content="{SITE}/app/share-host.png"',
    )


def test_the_structured_data_claims_nothing_we_do_not_have() -> None:
    page = with_address("<head></head>", "/app/", SITE)
    found = re.search(r'<script type="application/ld\+json">(.*?)</script>', page)
    assert found is not None
    site, app = json.loads(found.group(1))["@graph"]
    assert site["name"] == app["name"] == "Handcuff"
    assert app["offers"]["price"] == "0"
    for name in ("aggregateRating", "review", "author", "interactionStatistic", "award"):
        assert name not in app
        assert name not in site


def test_an_unchanged_page_is_not_sent_twice(dashboard: Path) -> None:
    with listed(dashboard) as web:
        first = web.get("/app/")
        again = web.get("/app/", headers={"If-None-Match": f"W/{first.headers['etag']}"})
        head = web.head("/app/guide/")
    assert again.status_code == 304
    assert again.content == b""
    assert "X-Robots-Tag" not in again.headers
    assert head.status_code == 200
    assert head.content == b""
    # A browser told "unchanged" keeps its copy for the same time again.
    assert first.headers["Cache-Control"] == again.headers["Cache-Control"] == PAGE_CACHE


def test_the_bare_address_moves_for_good_only_once_listed(dashboard: Path) -> None:
    with client(dashboard, public_url=SITE) as web:
        assert web.get("/", follow_redirects=False).status_code == 307
    with listed(dashboard) as web:
        moved = web.get("/", follow_redirects=False)
    assert moved.status_code == 308
    assert moved.headers["location"] == "/app/"
    assert "X-Robots-Tag" not in moved.headers


@pytest.mark.parametrize(
    "address", [None, "", "http://site.example", "https://x.up.railway.app", "nonsense"]
)
def test_the_switch_refuses_to_start_without_the_sites_own_address(
    address: str | None, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Railway's own name for the server is not enough.
    monkeypatch.setenv("RAILWAY_PUBLIC_DOMAIN", "x.up.railway.app")
    settings = Settings.model_validate(
        {"environment": "test", "search_listing": True, "public_url": address}
    )
    with pytest.raises(RuntimeError, match="ONTHECLOCK_PUBLIC_URL"):
        create_app(settings)


def test_every_listed_page_is_a_page_of_the_build() -> None:
    source = REPO_ROOT / "clients/src/dashboard"
    for page in PAGES:
        assert (source / page.file).is_file(), page.file
        assert page.path == "/app/" + page.file.removesuffix("index.html")
    assert SearchListing(Settings(environment="test")).on is False
