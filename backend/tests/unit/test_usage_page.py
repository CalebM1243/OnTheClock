"""``/admin/usage`` (#1158): who may open it, every number on it from made-up rows, and
that it names nobody."""

from __future__ import annotations

import re
import sqlite3
import sys
import time
from collections.abc import Iterator
from contextlib import closing
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from ontheclock.api.admin_usage import PART_WORDS, render
from ontheclock.main import create_app
from ontheclock.signin import SESSION_COOKIE
from ontheclock.usage.features import Feature
from ontheclock.usage.report import SHOWN, build
from ontheclock.usage.store import CENTRAL, Kept, UsageStore
from tests.unit.test_signin import ADMIN_EMAIL, FRIEND, ORIGIN, settings, signed_in

TODAY = date(2027, 9, 30)


def ago(days: int) -> str:
    return (TODAY - timedelta(days=days)).isoformat()


def kept(**rows: Any) -> Kept:
    return Kept(
        marks=rows.get("marks", []),
        totals=rows.get("totals", []),
        signups=rows.get("signups", []),
        refused=rows.get("refused", []),
    )


def made_up() -> Kept:
    lineup, waivers = int(Feature.LINEUP | Feature.SLEEPER), int(Feature.WAIVERS | Feature.ESPN)
    return kept(
        marks=[
            (ago(0), 1, lineup),
            (ago(1), 1, waivers),  # the same person again: counted once
            (ago(2), 2, lineup),
            (ago(20), 3, waivers),
            (ago(34), 4, lineup),  # past the 30 days
        ],
        totals=[
            (ago(70), "active", 1),  # counting began long ago
            (ago(30), "active_30", 9),
            (ago(7), "active_7", 6),
            (ago(0), "lineup", 1),
            (ago(2), "lineup", 1),
            (ago(31), "lineup", 3),
        ],
        signups=[
            (ago(0), "direct", 2),
            (ago(3), "extension", 1),
            (ago(8), "direct", 4),
            (ago(29), "<b>", 1),
            (ago(40), "direct", 5),
        ],
        refused=[(ago(1), "full", 3), (ago(5), "not_invited", 2), (ago(45), "full", 9)],
    )


def test_every_number_on_the_page() -> None:
    created = {
        1: TODAY - timedelta(days=10),  # newcomer, still here
        2: TODAY - timedelta(days=35),  # newcomer, still here
        3: TODAY - timedelta(days=8),  # newcomer, gone quiet
        5: TODAY - timedelta(days=7),  # too new to count as one
        6: TODAY - timedelta(days=36),  # too old
    }
    numbers = build(made_up(), created, TODAY, 30)
    assert (numbers.new_7.now, numbers.new_7.before) == (3, 4)
    assert (numbers.active_7.now, numbers.active_7.before) == (2, 6)
    assert (numbers.active_30.now, numbers.active_30.before) == (3, 9)
    assert (numbers.newcomers_still, numbers.newcomers) == (2, 3)
    parts = {part.feature: part for part in numbers.parts}
    assert set(parts) == set(SHOWN)
    assert (parts[Feature.LINEUP].people, parts[Feature.WAIVERS].people) == (2, 2)
    assert parts[Feature.KEEPERS].people == 0
    assert parts[Feature.LINEUP].average == pytest.approx(2 / 30)
    assert parts[Feature.LINEUP].average_before == pytest.approx(3 / 30)
    assert numbers.platforms == {"sleeper": 2, "espn": 2, "yahoo": 0}
    assert dict(numbers.sources) == {"direct": 6, "extension": 1, "<b>": 1}
    assert numbers.refused == {"full": 3, "full_today": 0, "not_invited": 2}
    assert [bar.value for bar in numbers.new_bars][-1] == 2
    assert numbers.new_bars[-1].so_far
    assert not numbers.new_bars[0].so_far
    assert len(numbers.active_bars) == 30
    assert numbers.active_bars[-1].value == 1  # today, from the marks

    text = render(numbers, places="p", phones="q")
    assert "&lt;b&gt;" in text
    assert "<b>" not in text
    for words in ("(4 before)", "(6 before)", "(9 before)", "2 of 3", "Sleeper 2 · ESPN 2"):
        assert words in text
    assert text.count("<i") == 60
    assert all(PART_WORDS[feature] in text for feature in SHOWN)


def test_nothing_is_shown_as_before_until_there_is_a_before() -> None:
    young = kept(
        marks=[(ago(3), 1, int(Feature.LINEUP))],
        totals=[(ago(3), "active", 1)],
        signups=[(ago(3), "direct", 1)],
    )
    numbers = build(young, {}, TODAY, 30)
    assert numbers.new_7.before is None
    assert numbers.active_7.before is None
    assert numbers.active_30.before is None
    assert all(part.average_before is None for part in numbers.parts)
    assert len(numbers.new_bars) == 4  # only since counting began
    assert "before)" not in render(numbers, places="", phones="")


def test_long_periods_have_one_bar_a_week() -> None:
    history = kept(totals=[(ago(n), "active_7", n) for n in range(0, 500)])
    year = build(history, {}, TODAY, 365)
    assert year.weekly
    assert len(year.active_bars) == 53
    assert year.active_bars[-2].value == 7  # the week that ended a week ago
    assert build(history, {}, TODAY, 90).active_bars[-1].last == TODAY
    assert len(build(history, {}, TODAY, 7).active_bars) == 7


def test_an_empty_file_and_one_person_give_a_page() -> None:
    for rows in (kept(), kept(marks=[(ago(0), 1, int(Feature.LINEUP))])):
        for days in (7, 30, 90, 365):
            assert "<h1>Usage</h1>" in render(build(rows, {}, TODAY, days), places="", phones="")


# ------------------------------------------------------------------- the route


@pytest.fixture
def server(tmp_path: Path) -> Iterator[tuple[FastAPI, TestClient]]:
    app = create_app(settings(tmp_path))
    with TestClient(app, base_url=ORIGIN, follow_redirects=False) as client:
        yield app, client


def sign_in(client: TestClient, app: FastAPI, email: str, subject: str) -> None:
    client.cookies.set(SESSION_COOKIE, signed_in(app.state.accounts, email, subject))


def test_only_the_operator_opens_it(server: tuple[FastAPI, TestClient]) -> None:
    app, client = server
    out = client.get("/admin/usage")
    assert out.status_code == 303
    assert out.headers["location"].startswith("/auth/google/start")
    sign_in(client, app, FRIEND, "sub-friend")
    assert client.get("/admin/usage").status_code == 403
    sign_in(client, app, ADMIN_EMAIL, "sub-boss")
    page = client.get("/admin/usage")
    assert page.status_code == 200
    assert page.headers["content-security-policy"].startswith("default-src 'none'")
    assert "<script" not in page.text
    assert "/admin/usage" in client.get("/admin").text


@pytest.mark.parametrize(
    ("asked", "chosen"),
    [("7", "7 days"), ("365", "A year"), ("8", "30 days"), ("x", "30 days"), (None, "30 days")],
)
def test_the_period_picked(
    server: tuple[FastAPI, TestClient], asked: str | None, chosen: str
) -> None:
    app, client = server
    sign_in(client, app, ADMIN_EMAIL, "sub-boss")
    page = client.get("/admin/usage", params={} if asked is None else {"days": asked})
    assert re.search(r'aria-current="page">([^<]+)<', page.text).group(1) == chosen  # type: ignore[union-attr]


def test_the_page_names_nobody_and_counts_what_is_still_in_memory(
    server: tuple[FastAPI, TestClient],
) -> None:
    app, client = server
    sign_in(client, app, FRIEND, "sub-friend")
    assert client.get("/api/v1/board/notes").status_code == 200  # not yet written
    friend = next(a for a in app.state.accounts.accounts() if a.email == FRIEND)
    sign_in(client, app, ADMIN_EMAIL, "sub-boss")
    text = client.get("/admin/usage").text
    assert re.search(r"<strong>1</strong><span>active, last 7 days", text)
    for secret in (FRIEND, friend.name, ADMIN_EMAIL, "boss"):
        assert secret not in text
    assert "2 accounts" in text


def test_without_accounts_it_says_so(tmp_path: Path) -> None:
    app = create_app(settings(tmp_path, accounts_db=None))
    with TestClient(app, base_url=ORIGIN, follow_redirects=False) as client:
        answer = client.get("/admin/usage")
    assert answer.status_code == 404
    assert "Accounts are not set up" in answer.text


def test_the_largest_page_is_quick(tmp_path: Path) -> None:
    """5,000 accounts with 35 full days and 800 days of totals. The budget on CI is
    300 ms; three times that here, counting this test's own work only (not the tests
    beside it) and the best of three tries, allows for a slow shared runner. Coverage is
    paused meanwhile: it watches every line, which is no part of the page's cost."""
    path = tmp_path / "usage.sqlite3"
    now = datetime(2027, 9, 30, 12, tzinfo=CENTRAL)
    store = UsageStore(path, now=lambda: now)
    bits = int(Feature.LINEUP | Feature.WAIVERS | Feature.SLEEPER)
    with closing(sqlite3.connect(path)) as db, db:
        db.executemany(
            "INSERT INTO marks VALUES (?, ?, ?)",
            ((ago(d), who, bits) for d in range(35) for who in range(5000)),
        )
        db.executemany(
            "INSERT INTO totals VALUES (?, ?, ?)",
            ((ago(d), feature.name, 5) for d in range(800) for feature in Feature),
        )
    created = {who: TODAY - timedelta(days=who % 60) for who in range(5000)}
    tries: list[float] = []
    watcher = sys.gettrace()
    sys.settrace(None)
    try:
        for _ in range(3):
            started = time.process_time()
            text = render(build(store.read(), created, TODAY, 365), places="", phones="")
            tries.append(time.process_time() - started)
            assert "Lineup" in text
    finally:
        sys.settrace(watcher)
        store.close()
    taken = min(tries)
    assert taken < 0.9, f"{taken:.2f} s"
