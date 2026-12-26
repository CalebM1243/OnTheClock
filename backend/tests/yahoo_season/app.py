"""The whole server with the made-up Yahoo and its Sleeper twin behind it."""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlsplit

import httpx
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import SecretStr

from ontheclock import main as server
from ontheclock import yahoo_wiring
from ontheclock.accounts import AccountStore
from ontheclock.adapters.ratelimit import Limiter
from ontheclock.adapters.sleeper.client import SleeperClient
from ontheclock.config import Settings
from ontheclock.waivers.matchup import GameLines, LinesError
from tests.yahoo_season import fake_yahoo
from tests.yahoo_season.fake_yahoo import FakeYahoo

ORIGIN = "https://example.test"
YAHOO = "/api/v1/yahoo"


def settings(folder: Path, **changes: Any) -> Settings:
    values: dict[str, Any] = {
        "environment": "production",
        "accounts_db": folder / "accounts.sqlite3",
        "data_key": SecretStr("made-up data key, long enough to be taken"),
        "public_url": ORIGIN,
        "yahoo_client_id": fake_yahoo.CLIENT_ID,
        "yahoo_client_secret": SecretStr(fake_yahoo.CLIENT_SECRET),
        "yahoo_api_url": fake_yahoo.API_URL,
        "yahoo_login_url": fake_yahoo.LOGIN_URL,
        "yahoo_calls_per_minute": 600,
        "features": "yahoo_leagues=all",
        "api_requests_per_minute": 100_000,
        "advice_projections": "sleeper",
        "prediction_workers": 1,
        "planner_seconds": 0,
        "league_warm_up": False,
        "espn_projection_average": False,
        "sleeper_projection_average": False,
        "rain": False,
        "schedule_fallback": False,
    }
    return Settings(**{**values, **changes})


def make_account(folder: Path, name: str) -> tuple[int, str]:
    """``(account id, its key)``."""
    with AccountStore(folder / "accounts.sqlite3") as store:
        account, key = store.create(name)
        return account.id, key


@contextmanager
def made_up_world(yahoo: FakeYahoo, using: Settings) -> Iterator[tuple[FastAPI, TestClient]]:
    """The app, running, with nothing it reads coming from the network."""

    def sleeper(
        settings: Settings, limit: Limiter, kind: type[SleeperClient] = SleeperClient
    ) -> SleeperClient:
        del limit  # nothing to spare: it is made up
        return kind(
            base_url=settings.sleeper_base_url,
            projections_url=settings.sleeper_projections_url,
            backoff_seconds=0,
            http=httpx.AsyncClient(transport=httpx.MockTransport(fake_yahoo.sleeper_answer)),
        )

    async def no_schedule(_self: GameLines) -> Any:
        raise LinesError("no downloads here")

    before = server._sleeper_client, yahoo_wiring._transport, GameLines._fetch
    server._sleeper_client = sleeper
    yahoo_wiring._transport = yahoo.transport
    burst, yahoo_wiring.BURST = yahoo_wiring.BURST, 10_000  # no waiting for a made-up Yahoo
    GameLines._fetch = no_schedule  # type: ignore[assignment, method-assign]
    try:
        app = server.create_app(using)
        with TestClient(app, base_url=ORIGIN, follow_redirects=False) as api:
            yield app, api
    finally:
        server._sleeper_client, yahoo_wiring._transport = before[:2]
        yahoo_wiring.BURST = burst
        GameLines._fetch = before[2]  # type: ignore[method-assign]


def bearer(key: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {key}"}


def start(api: TestClient, key: str) -> dict[str, str]:
    """Press Connect: what Yahoo's page is asked with."""
    answer = api.post(f"{YAHOO}/account/connect", headers=bearer(key))
    assert answer.status_code == 200, answer.text
    return {k: v[0] for k, v in parse_qs(urlsplit(answer.json()["url"]).query).items()}


def come_back(api: TestClient, **query: str) -> str:
    """Yahoo sends the browser back: the word the account page is given."""
    answer = api.get("/auth/yahoo/callback", params=query)
    assert answer.status_code == 303, answer.text
    page, _, word = answer.headers["location"].partition("?yahoo=")
    assert page == "/app/account/"
    return word


def connect(api: TestClient, key: str) -> None:
    asked = start(api, key)
    assert come_back(api, state=asked["state"], code="made-up-code") == "connected"
