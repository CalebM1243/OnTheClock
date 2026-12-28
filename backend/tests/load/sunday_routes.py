"""What each page of a ``--visit`` Sunday costs Sleeper for one league (issue #2144).

    python -m tests.load.sunday_routes

For every route the visit's pages read, the server is started afresh over the stand-in
Sleeper of :mod:`tests.load.sunday_live` and the calls it makes are counted: asked alone,
asked again at once, and asked after This week has been opened (what a person does). The
table is printed as Markdown, the costliest route first.
"""

from __future__ import annotations

import os
import time
from collections import Counter
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient

from ontheclock.adapters.sleeper import client as sleeper_client
from ontheclock.adapters.sleeper.shared import SharedSleeperClient
from ontheclock.config import Settings
from ontheclock.main import create_app
from ontheclock.waivers.matchup import GameLines
from tests.conftest import FIXTURES
from tests.load import sunday_live

ESPN_ACCOUNT = sunday_live.ESPN_EVERY - 1
"""The first account that plays in an ESPN league."""


@contextmanager
def stand_in_app(monkeypatch: pytest.MonkeyPatch, accounts: int = 1) -> Iterator[Any]:
    """The server over a live Sunday's stand-ins, its short-lived keeps on a clock that
    the third value moves half a minute on."""
    start = datetime.now(UTC)
    later = [0.0]
    schedule = sunday_live.schedule_with(
        (FIXTURES / "schedule-2026-venues.csv").read_bytes(), start
    )
    monkeypatch.setenv("ONTHECLOCK_SLEEPER_SHARE_READS", "true")
    share_init, lines_init = SharedSleeperClient.__init__, GameLines.__init__
    client_init = sleeper_client.SleeperClient.__init__

    def shared(self: Any, *args: Any, **kwargs: Any) -> None:
        kwargs["clock"] = lambda: time.monotonic() + later[0]
        share_init(self, *args, **kwargs)

    def lines(self: Any, *args: Any, **kwargs: Any) -> None:
        kwargs["client"] = httpx.AsyncClient(
            transport=httpx.MockTransport(lambda _: httpx.Response(200, content=schedule))
        )
        lines_init(self, *args, **kwargs)

    monkeypatch.setattr(SharedSleeperClient, "__init__", shared)
    monkeypatch.setattr(GameLines, "__init__", lines)
    with sunday_live.LiveSleeper(accounts, start, latency=0.001) as fake:
        stand_in = f"http://127.0.0.1:{fake.port}"

        def projections_here(self: Any, *args: Any, **kwargs: Any) -> None:
            kwargs["weekly_projections_url"] = stand_in
            client_init(self, *args, **kwargs)

        monkeypatch.setattr(sleeper_client.SleeperClient, "__init__", projections_here)
        app = create_app(
            Settings(
                environment="test",
                api_requests_per_minute=100_000,
                sleeper_base_url=f"{stand_in}/v1",
                sleeper_projections_url=stand_in,
                advice_projections="off",
            )
        )

        def half_a_minute_passes() -> None:
            later[0] += 31
            ahead = lambda: datetime.now(UTC) + timedelta(seconds=later[0])  # noqa: E731
            for name in ("stat_lines", "game_clock"):
                # Made on the first page that needs them.
                if hasattr(app.state, name):
                    getattr(app.state, name)._now = ahead

        with TestClient(app) as api:
            yield api, fake, half_a_minute_passes


def routes() -> list[str]:
    """Every route a visit reads, This week's first, each once."""
    asked = list(sunday_live.THIS_WEEK)
    for page in sunday_live.VISIT_PAGES.values():
        asked += page.reads
    return list(dict.fromkeys(asked))


def _settled(fake: Any, quiet: float = 0.4) -> None:
    """Waits until the server has stopped calling Sleeper: what it reads at its start, and
    what an answer sets going behind it, is not the next route's."""
    seen, since = fake.calls, time.monotonic()
    while time.monotonic() - since < quiet:
        time.sleep(0.05)
        if fake.calls != seen:
            seen, since = fake.calls, time.monotonic()


def _get(api: Any, fake: Any, n: int, espn: bool, route: str) -> tuple[int, Counter[str]] | None:
    """The calls one GET of ``route`` made, by kind; ``None`` where the league has none."""
    path = sunday_live.route_path(n, espn, route)
    if path is None:
        return None
    _settled(fake)
    before, kinds = fake.calls, Counter(fake.by_kind)
    answer = api.get(path)
    if answer.status_code != 200:
        raise RuntimeError(f"{path}: {answer.status_code} {answer.text[:200]}")
    _settled(fake)
    return fake.calls - before, Counter(fake.by_kind) - kinds


def cost(route: str, espn: bool) -> dict[str, Any] | None:
    """One route on a server just started: first, again at once, and after This week."""
    n = ESPN_ACCOUNT if espn else 0
    out: dict[str, Any] = {}
    for when in ("alone", "after"):
        with pytest.MonkeyPatch.context() as patch, stand_in_app(patch, n + 1) as (api, fake, _):
            if espn:
                for what, upload in sunday_live.espn_reads(fake.template, True):
                    base = f"/api/v1/espn/leagues/{sunday_live.espn_league_id(n)}"
                    sent = api.post(f"{base}/{what}", json=upload)
                    if sent.status_code != 200:
                        raise RuntimeError(f"{what}: {sent.status_code} {sent.text[:200]}")
            if when == "after":
                for one in sunday_live.THIS_WEEK:
                    if one != route:
                        _get(api, fake, n, espn, one)
            first = _get(api, fake, n, espn, route)
            if first is None:
                return None
            if when == "alone":
                out["alone"], out["kinds"] = first
                second = _get(api, fake, n, espn, route)
                assert second is not None
                out["again"] = second[0]
            else:
                out["after"] = first[0]
            assert not fake.unknown, f"no stand-in answer for {dict(fake.unknown)}"
    return out


def table() -> str:
    rows = []
    for espn in (False, True):
        for route in routes():
            found = cost(route, espn)
            if found is not None:
                rows.append((route, "ESPN" if espn else "Sleeper", found))
    rows.sort(key=lambda row: (-row[2]["after"], -row[2]["alone"], row[1], row[0]))
    lines = [
        "| Route | League | Asked alone | Again at once | After This week | What it asks alone |",
        "| --- | --- | ---: | ---: | ---: | --- |",
    ]
    for route, league, found in rows:
        kinds = ", ".join(f"{k.strip()} {v}" for k, v in found["kinds"].most_common())
        lines.append(
            f"| `{route}` | {league} | {found['alone']} | {found['again']} "
            f"| {found['after']} | {kinds} |"
        )
    return "\n".join(lines)


if __name__ == "__main__":
    os.environ.setdefault("ONTHECLOCK_ESPN_INJURY_NEWS", "true")
    print(table())
