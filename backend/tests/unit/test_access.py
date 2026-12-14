"""``GET /api/v1/access``: the settings page's check that a key works."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from ontheclock import __version__
from ontheclock.accounts import AccountStore
from ontheclock.config import Settings
from ontheclock.main import create_app

TOKEN = "t" * 40
ACCESS = "/api/v1/access"


def _bearer(key: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {key}"}


def test_no_key_and_a_wrong_key_are_refused() -> None:
    with TestClient(create_app(Settings(environment="test", api_token=TOKEN))) as api:  # type: ignore[arg-type]
        assert api.get(ACCESS).status_code == 401
        refused = api.get(ACCESS, headers=_bearer("otc_" + "x" * 43))
    assert refused.status_code == 401
    assert refused.headers["WWW-Authenticate"] == "Bearer"


def test_the_shared_token_is_let_in_without_an_account() -> None:
    with TestClient(create_app(Settings(environment="test", api_token=TOKEN))) as api:  # type: ignore[arg-type]
        answer = api.get(ACCESS, headers=_bearer(TOKEN))
    assert answer.status_code == 200
    assert answer.json() == {"account": None, "version": __version__}
    assert answer.headers["Cache-Control"] == "no-store"


def test_an_account_key_names_its_account(tmp_path: Path) -> None:
    path = tmp_path / "accounts.sqlite3"
    with AccountStore(path) as made:
        _, key = made.create("jake")
    with TestClient(create_app(Settings(environment="production", accounts_db=path))) as api:
        answer = api.get(ACCESS, headers=_bearer(key))
        with AccountStore(path) as admin:
            admin.set_disabled("jake", True)
        after = api.get(ACCESS, headers=_bearer(key))
    assert answer.status_code == 200
    assert answer.json()["account"] == "jake"
    assert after.status_code == 401


def test_a_closed_production_server_says_so() -> None:
    with TestClient(create_app(Settings(environment="production"))) as api:
        answer = api.get(ACCESS, headers=_bearer(TOKEN))
    assert answer.status_code == 503


def test_counts_against_the_request_limit() -> None:
    settings = Settings(environment="test", api_token=TOKEN, api_requests_per_minute=2)  # type: ignore[arg-type]
    with TestClient(create_app(settings)) as api:
        codes = [api.get(ACCESS, headers=_bearer(TOKEN)).status_code for _ in range(3)]
    assert codes == [200, 200, 429]
