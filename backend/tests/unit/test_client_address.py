"""Which address the limits that count by address count: the host proxy's own header,
never the client-written first entry of ``X-Forwarded-For`` (security review M1)."""

from __future__ import annotations

from collections.abc import Callable

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from ontheclock.api.security import WRONG_KEYS_PER_MINUTE
from ontheclock.config import Settings
from ontheclock.main import create_app
from tests.conftest import FakeSleeperAPI

TOKEN = "made-up-test-token-0123456789-abcdefghij"
CONTEXT = "/api/v1/sleeper/drafts/1180000000000000101/context"
ADMIN = "/api/v1/admin/accounts"


def make_api(**settings: object) -> TestClient:
    values = {"environment": "test", "api_token": TOKEN, **settings}
    return TestClient(create_app(Settings(**values)))  # type: ignore[arg-type]


def wrong(api: TestClient, path: str = CONTEXT, **headers: str) -> int:
    return api.get(path, headers={"Authorization": "Bearer wrong", **headers}).status_code


def test_a_forged_forwarded_for_does_not_buy_more_wrong_keys(
    fake_sleeper: FakeSleeperAPI,
) -> None:
    with make_api(client_ip_header="X-Real-IP") as api:
        answers = [
            wrong(api, **{"X-Real-IP": "203.0.113.7", "X-Forwarded-For": f"10.0.0.{n}"})
            for n in range(WRONG_KEYS_PER_MINUTE + 1)
        ]
        assert answers[:-1] == [401] * WRONG_KEYS_PER_MINUTE
        assert answers[-1] == 429
        # Another real client has its own allowance.
        assert wrong(api, **{"X-Real-IP": "203.0.113.8"}) == 401


def test_the_admin_routes_count_the_same_address(fake_sleeper: FakeSleeperAPI) -> None:
    with make_api(client_ip_header="X-Real-IP", admin_token="a" * 40) as api:
        answers = [
            wrong(api, ADMIN, **{"X-Real-IP": "203.0.113.7", "X-Forwarded-For": f"10.0.0.{n}"})
            for n in range(WRONG_KEYS_PER_MINUTE + 1)
        ]
        assert answers[-1] == 429
        assert wrong(api, ADMIN, **{"X-Real-IP": "203.0.113.9"}) == 401


@pytest.mark.parametrize(
    "odd", [lambda n: f"1.2.3.4, 5.6.7.{n}", lambda n: f"{n}" + "x" * 70, lambda n: ""]
)
def test_a_missing_or_odd_header_falls_back_to_the_connection(
    fake_sleeper: FakeSleeperAPI, odd: Callable[[int], str]
) -> None:
    """A list, an overlong value or none at all is not taken as an address: such
    requests count as the connection's own, so varying them escapes nothing."""
    with make_api(client_ip_header="X-Real-IP") as api:
        answers = [wrong(api, **{"X-Real-IP": odd(n)}) for n in range(WRONG_KEYS_PER_MINUTE + 1)]
        assert answers[-1] == 429


def test_without_the_setting_the_header_is_ignored(fake_sleeper: FakeSleeperAPI) -> None:
    """A local server has no host proxy: a client-sent X-Real-IP means nothing."""
    with make_api() as api:
        answers = [
            wrong(api, **{"X-Real-IP": f"203.0.113.{n}"}) for n in range(WRONG_KEYS_PER_MINUTE + 1)
        ]
        assert answers[-1] == 429


@pytest.mark.parametrize("name", ["X Real IP", "a" * 65, "X-Real-IP\n"])
def test_the_header_name_is_checked(name: str) -> None:
    with pytest.raises(ValidationError):
        Settings(environment="test", client_ip_header=name)


def test_the_image_names_railways_header() -> None:
    from pathlib import Path

    dockerfile = (Path(__file__).parents[2] / "Dockerfile").read_text()
    assert "ONTHECLOCK_CLIENT_IP_HEADER=X-Real-IP" in dockerfile
    assert "--no-access-log" in dockerfile
