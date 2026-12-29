"""The live mode of the Sunday load test (issue #1929): its pace is the page's own, its
stand-ins do what the pages need, and what a page read again costs Sleeper is held."""

from __future__ import annotations

import asyncio
import json
import random
import re
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

from tests.load import sunday, sunday_live, sunday_routes

REPO = Path(__file__).parents[3]
# Whole paths, so .github/scripts/affected.py's test sees which files are read here.
LIVE_PACE = "clients/src/league/live-pace.ts"
KEEP_CURRENT = "clients/src/league/keep-current.tsx"
DOCKERFILE = "backend/Dockerfile"


def _milliseconds(file: str, name: str) -> float:
    found = re.search(rf"export const {name} = ([0-9_ *]+);", (REPO / file).read_text())
    assert found is not None, f"{name} is not in {file}"
    product = 1
    for part in found[1].split("*"):
        product *= int(part.strip())
    return product


def test_the_tool_reads_at_the_pace_of_the_page() -> None:
    assert _milliseconds(LIVE_PACE, "LIVE_MS") == sunday_live.LIVE_SECONDS * 1000
    assert _milliseconds(KEEP_CURRENT, "POLL_MS") == sunday_live.USUAL_SECONDS * 1000


class _Answer:
    status_code = 200
    text = ""

    def json(self) -> dict[str, Any]:
        return {}


class _Http:
    def __init__(self) -> None:
        self.asked: list[str] = []

    async def get(self, path: str, **_: Any) -> _Answer:
        self.asked.append(path)
        return _Answer()


async def test_an_open_page_reads_again_at_the_pace_until_the_stay_is_over() -> None:
    http, out = _Http(), list[dict[str, Any]]()
    await sunday._person(
        http, 0, "key", 0.0, time.monotonic(), out, stay=0.5, pace=0.15, this_week=True
    )
    steps = [r["step"] for r in out]
    assert steps == ["leagues", "lineup", "thisWeek", "again", "again", "again"]
    assert sum("/lineup" in path for path in http.asked) == 5  # opened twice, read again 3 times


def test_the_stats_and_points_move_every_half_minute() -> None:
    start = datetime.now(UTC)
    clock = [start.timestamp() // 30 * 30]
    with sunday_live.LiveSleeper(1, start, now=lambda: clock[0]) as fake:

        def read() -> tuple[bytes, bytes]:
            stats = fake._route(f"/stats/nfl/{sunday.SEASON}/{sunday.WEEK}")
            points = fake._league_part(0, f"matchups/{sunday.WEEK}")
            assert stats is not None
            return stats, points

        first = read()
        clock[0] += 29
        assert read() == first
        clock[0] += 1
        later = read()
        assert later[0] != first[0]
        assert later[1] != first[1]
        assert 250_000 < len(first[0]) < 400_000  # about the real feed's 300 KB
        under_way = [g for g in fake.scores() if g["metadata"]["is_in_progress"]]
        assert len(under_way) == 14


@pytest.fixture
def live_server(monkeypatch: pytest.MonkeyPatch) -> Any:
    """The server over a live Sunday's stand-ins, its short-lived keeps on a clock the
    test can move."""
    with sunday_routes.stand_in_app(monkeypatch) as found:
        yield found


def test_what_a_page_read_again_asks_of_sleeper(live_server: Any) -> None:
    api, fake, half_a_minute_passes = live_server
    path = f"/api/v1/sleeper/leagues/{sunday.league_id(0)}/lineup?user={sunday.username(0)}"

    def read() -> dict[str, int]:
        fake.by_kind.clear()
        answer = api.get(path)
        assert answer.status_code == 200, answer.text
        body = json.loads(answer.text)
        assert body["live"]["minutesLeft"] > 0
        assert any(seat["player"].get("line") for seat in body["best"] if seat["player"])
        return dict(fake.by_kind)

    read()
    assert read() == {}  # asked again at once: everything is still kept
    half_a_minute_passes()
    # One league's page, half a minute on. The week's stats and the scores are one call
    # each for the whole server; the rest is this league's. A new call here is paid by
    # every open page twice a minute: count it before raising this.
    assert read() == {"rosters": 1, "matchups": 1, "stats week": 1, "scores": 1}


def test_a_visit_opens_this_week_then_other_pages_and_reads_the_live_one_again(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(sunday_live, "pick_pages", lambda rng: ["moves", "standings"])
    http, out = _Http(), list[dict[str, Any]]()
    asyncio.run(
        sunday_live.visit_person(http, 0, "key", 0.0, time.monotonic(), out, stay=0.4, pace=0.15)
    )
    steps = [r["step"] for r in out]
    assert steps == ["leagues", "thisWeek", "moves", "standings", "again", "again"]
    # Sleeper's standings reads its lineup again; its moves don't change during a game.
    assert sum("/transactions" in path for path in http.asked) == 2
    assert sum("/lineup?" in path for path in http.asked) == 4


def test_a_visit_picks_two_or_three_different_pages() -> None:
    seen: set[str] = set()
    for n in range(200):
        pages = sunday_live.pick_pages(random.Random(n))  # noqa: S311
        assert len(pages) in (2, 3), pages
        assert len(set(pages)) == len(pages), pages
        seen |= set(pages)
    assert seen == set(sunday_live.VISIT_PAGES)


def test_an_espn_visit_leaves_out_what_only_sleeper_has() -> None:
    assert sunday_live.route_path(2, True, "pictures") is None
    assert sunday_live.route_path(2, True, "/api/v1/nfl/games") == "/api/v1/nfl/games"
    assert sunday_live.route_path(2, True, "lineup") == "/api/v1/espn/leagues/2000002/lineup"
    free = sunday_live.route_path(0, False, "free?position=RB")
    assert free is not None
    assert free.endswith("/free?position=RB&user=sunday0")


def test_every_page_of_a_visit_has_an_answer_in_both_kinds_of_league(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A page that answered with an error, or asked Sleeper something the stand-in has no
    answer for, would make the load run count the wrong thing."""
    monkeypatch.setenv("ONTHECLOCK_ESPN_INJURY_NEWS", "true")
    accounts = sunday_routes.ESPN_ACCOUNT + 1
    with sunday_routes.stand_in_app(monkeypatch, accounts) as (api, fake, _):
        for what, upload in sunday_live.espn_reads(fake.template, True):
            path = f"/api/v1/espn/leagues/{sunday_live.espn_league_id(accounts - 1)}/{what}"
            assert api.post(path, json=upload).status_code == 200
        for n, espn in ((0, False), (accounts - 1, True)):
            for route in sunday_routes.routes():
                asked = sunday_live.route_path(n, espn, route)
                if asked is not None:
                    answer = api.get(asked)
                    assert answer.status_code == 200, f"{asked}: {answer.text[:200]}"
        assert not fake.unknown, dict(fake.unknown)


def test_the_server_under_load_has_the_images_memory_settings() -> None:
    image = (REPO / DOCKERFILE).read_text()
    for name, value in sunday.IMAGE_MEMORY.items():
        assert f"{name}={value}" in image, name
