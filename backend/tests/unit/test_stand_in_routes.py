"""Every route that hands a service ``owner=`` asks the stand-in switch for it (#1156).

The stand-in's numbers are for the operator only, so a route that passed ``owner=True``
(or ``False``) in place of ``feature_on(request, STAND_IN)`` would show them to everyone,
or hide them from the owner, with no other test going red."""

from __future__ import annotations

import ast
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import SecretStr

from ontheclock.adapters.errors import NotFoundError
from ontheclock.config import Settings
from ontheclock.main import create_app
from ontheclock.signin import SESSION_COOKIE

ORIGIN = "https://testserver"
TOKEN = "t" * 40
ADMIN_EMAIL = "boss@example.com"
FRIEND = "friend@example.com"
LEAGUE = "1180000000000000001"
BASE = f"/api/v1/sleeper/leagues/{LEAGUE}"
SRC = Path(__file__).resolve().parents[2] / "src" / "ontheclock"


class Recorder:
    """Stands in for a service: records ``owner`` and answers "not found"."""

    def __init__(self) -> None:
        self.owner: list[bool] = []

    async def week(self, league_id: str, user: str, *, owner: bool, **_: Any) -> Any:
        self.owner.append(owner)
        raise NotFoundError("recorded")

    async def advice(self, league_id: str, user: str, *, owner: bool, **_: Any) -> Any:
        self.owner.append(owner)
        raise NotFoundError("recorded")

    team_advice = advice

    async def league(self, league_id: str, user: str | None, *, owner: bool) -> Any:
        self.owner.append(owner)
        raise NotFoundError("recorded")


# (name, method, path, query, body, the app.state attribute the route reads its service from)
ROUTES = [
    ("lineup", "GET", f"{BASE}/lineup", {"user": "me_user"}, None, "lineups"),
    ("waivers", "GET", f"{BASE}/waivers", {"user": "me_user"}, None, "waivers"),
    ("trade-league", "GET", f"{BASE}/trade-league", {"user": "me_user"}, None, "trades"),
    (
        "trade-analysis",
        "POST",
        f"{BASE}/trade-analysis",
        {},
        {"teamA": "1", "teamB": "2", "aGives": ["x"], "bGives": ["y"]},
        "trades",
    ),
    ("trade-ideas", "POST", f"{BASE}/trade-ideas", {}, {"team": "1"}, "trades"),
]


def _settings(tmp_path: Path, **values: Any) -> Settings:
    return Settings(
        environment="test",
        accounts_db=tmp_path / "accounts.sqlite3",
        admin_emails=ADMIN_EMAIL,
        api_token=SecretStr(TOKEN),
        public_url=ORIGIN,
        api_requests_per_minute=100_000,
        sleeper_retry_backoff_seconds=0,
        **values,
    )


@pytest.fixture(params=["default", "off"])
def setup(
    request: pytest.FixtureRequest, tmp_path: Path
) -> Iterator[tuple[TestClient, FastAPI, str]]:
    """A running server; the mode says whether ``stand_in`` is left alone or turned off."""
    extra = {"features": "stand_in=off"} if request.param == "off" else {}
    app = create_app(_settings(tmp_path, **extra))
    with TestClient(app, base_url=ORIGIN, follow_redirects=False) as client:
        yield client, app, str(request.param)


def _friend_cookie(app: FastAPI) -> str:
    store = app.state.accounts
    store.allow_email(FRIEND)
    account = store.account_for_google("friend-sub", FRIEND)
    token: str = store.start_session(account.id, "web")[1]
    return token


@pytest.mark.rule
@pytest.mark.parametrize(
    ("name", "method", "path", "query", "body", "holder"), ROUTES, ids=[r[0] for r in ROUTES]
)
def test_each_route_gives_owner_only_to_the_operator_and_never_with_the_switch_off(
    setup: tuple[TestClient, FastAPI, str],
    name: str,
    method: str,
    path: str,
    query: dict[str, str],
    body: dict[str, Any] | None,
    holder: str,
) -> None:
    api, app, mode = setup
    del name
    recorder = Recorder()
    setattr(app.state, holder, recorder)
    friend = _friend_cookie(app)

    def ask(*, as_friend: bool) -> None:
        api.cookies.clear()
        headers = {"Origin": ORIGIN}
        if as_friend:
            api.cookies.set(SESSION_COOKIE, friend)
        else:
            headers["Authorization"] = f"Bearer {TOKEN}"
        answer = api.request(method, path, params=query, json=body, headers=headers)
        assert answer.status_code == 404, answer.text  # the recorder's "not found"

    ask(as_friend=True)
    ask(as_friend=False)
    expected = [False, mode == "default"]
    assert recorder.owner == expected


@pytest.mark.rule
def test_no_route_hands_a_service_a_fixed_owner() -> None:
    """In these routes ``owner=`` is a feature switch's answer (the stand-in's or the
    expert mix's), so a route added later that writes ``owner=True`` fails here too."""
    problems: list[str] = []
    # (practice.py's ``owner=`` is whose draft it is: another meaning.)
    for name in ("lineup", "trades", "waivers", "sleeper", "sheet"):
        path = SRC / "api" / f"{name}.py"
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if not isinstance(node, ast.Call):
                continue
            if isinstance(node.func, ast.Attribute) and node.func.attr == "open":
                continue  # hub.open(owner=...): whose draft it is, another meaning
            for keyword in node.keywords:
                if keyword.arg != "owner":
                    continue
                value = keyword.value
                asks = (
                    isinstance(value, ast.Call)
                    and isinstance(value.func, ast.Name)
                    and value.func.id == "feature_on"
                    and len(value.args) == 2
                    and isinstance(value.args[1], ast.Name)
                    and value.args[1].id in ("STAND_IN", "EXPERT_MIX")
                )
                passes_on = isinstance(value, ast.Name) and value.id == "owner"  # a helper's own
                if not (asks or passes_on):
                    problems.append(f"{path.name}:{node.lineno}")
    assert not problems, f"owner= must be feature_on(request, STAND_IN or EXPERT_MIX): {problems}"
