"""A page drawn at build time carries its numbers in the file: the settings that close its
API answer close the drawing, whichever way the file is asked for."""

from __future__ import annotations

import json
from importlib import resources
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from ontheclock.api.drawn import UNDRAWN
from ontheclock.config import Settings
from ontheclock.main import create_app
from ontheclock.showcase.strategies import load_strategies

SITE = "https://site.example"
BUILT = (
    '<!doctype html><html lang="en"><head><title>Strategies</title></head><body>'
    '<!--drawn--><main id="app"><h1>Which draft strategies work?</h1>'
    "<p>+18.7 points</p></main><!--/drawn-->\n"
    '<!--drawn--><script type="application/json" id="ot-drawn">{"n":18.7}</script><!--/drawn-->'
    "</body></html>"
)
ADDRESSES = [
    "/app/strategies/",
    "/app/strategies/index.html",
    "/app//strategies/index.html",
    "/app/strategies/./index.html",
    "/app/%73trategies/index.html",
    "/app/guide/../strategies/index.html",
]


@pytest.fixture
def dashboard(tmp_path: Path) -> Path:
    folder = tmp_path / "dashboard"
    for name in ("index.html", "guide/index.html"):
        (folder / name).parent.mkdir(parents=True, exist_ok=True)
        (folder / name).write_text("<html></html>")
    (folder / "strategies").mkdir()
    (folder / "strategies" / "index.html").write_text(BUILT)
    return folder


def client(dashboard: Path, **settings: Any) -> TestClient:
    values = {"environment": "test", "dashboard_dir": dashboard, **settings}
    return TestClient(create_app(Settings.model_validate(values)), base_url=SITE)


@pytest.mark.parametrize("extra", [{}, {"public_url": SITE, "search_listing": True}])
def test_closed_stats_take_the_drawing_out_at_every_address(
    dashboard: Path, extra: dict[str, Any]
) -> None:
    with client(dashboard, **extra) as web:
        for path in ADDRESSES:
            answer = web.get(path)
            if answer.status_code == 404:
                continue
            assert answer.status_code == 200, path
            assert "18.7" not in answer.text, path
            assert UNDRAWN in answer.text, path
        assert UNDRAWN in web.get("/app/strategies/").text


@pytest.mark.parametrize("extra", [{}, {"public_url": SITE}])
def test_public_stats_show_the_drawing(dashboard: Path, extra: dict[str, Any]) -> None:
    with client(dashboard, stats_public=True, **extra) as web:
        for path in ADDRESSES[:2]:
            page = web.get(path)
            assert "+18.7 points" in page.text
            again = web.get(path, headers={"if-none-match": page.headers["etag"]})
            assert again.status_code == 304


def test_the_api_answers_the_file_the_page_is_drawn_from() -> None:
    # The build draws from the file itself (clients/src/strategies/draw.tsx), filling in
    # what a strategy leaves out; the server must answer the same.
    source = json.loads(
        (resources.files("ontheclock.showcase") / "strategies.json").read_text("utf-8")
    )
    for strategy in source["strategies"]:
        strategy.setdefault("results", [])
        strategy.setdefault("withOdds", [])
        strategy.setdefault("evidence", None)
    assert load_strategies().model_dump(mode="json", by_alias=True) == source


def test_the_try_words_show_only_while_anyone_may_try(dashboard: Path) -> None:
    (dashboard / "try").mkdir()
    (dashboard / "try" / "index.html").write_text(BUILT.replace("+18.7 points", "Four picks"))
    with client(dashboard) as web:
        closed = web.get("/app/try/").text
    assert "Four picks" not in closed
    assert UNDRAWN in closed
    with client(dashboard, try_draft_pack=True, features="try_draft=all") as web:
        assert "Four picks" in web.get("/app/try/").text
