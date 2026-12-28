"""Every address of the server answers odd input with a plain refusal (issue #2348).

The addresses are taken from the app itself, so a new one is walked without a line here.
Each gets odd values, one at a time, in its path, its query and its body, signed in, with
a made-up league on Sleeper and on ESPN. No answer may be a server error.
"""

from __future__ import annotations

import json
from collections import Counter
from collections.abc import Iterator
from pathlib import Path
from typing import Any
from urllib.parse import quote

import httpx
import pytest
from fastapi import FastAPI
from fastapi.dependencies.models import Dependant
from fastapi.routing import APIRoute
from fastapi.testclient import TestClient

from ontheclock.accounts import AccountStore
from ontheclock.adapters.ratelimit import RateLimiter
from ontheclock.api.security import ClientRateLimit
from ontheclock.main import create_app
from tests.conftest import FakeSleeperAPI

from .test_lineup_api import _espn
from .test_route_auth import every_feature, every_route
from .test_trades_api import LEAGUE, league
from .test_waiver_espn import LEAGUE as ESPN_LEAGUE

__all__ = ["league"]  # the Sleeper fixture, used by name

ODD = (
    "",
    "x" * 5000,
    "-1",
    "0",
    "99999999999999999999",
    "nan",
    "inf",
    "1.5",
    "abc",
    "Ünïcødé ☃ 'quoted' <b>",
    "true",
    "%00",
)
"""For a value in the path or the query."""
ODD_JSON = (
    "null",
    '""',
    '"' + "x" * 5000 + '"',
    "-1",
    "99999999999999999999",
    "1e999",
    "Infinity",
    "NaN",
    '"abc"',
    "true",
    "[]",
    "{}",
)
"""For one field of a body."""
DEEP = 20_000
BODIES = (
    b"",
    b"[]",
    b"1",
    b'"text"',
    b"{}",
    b"not json",
    b"\xff\xfe",
    b"Infinity",
    b"[NaN]",
    b'{"unexpected": Infinity}',
    b"[" * DEEP + b"]" * DEEP,
    b'{"a":' * DEEP + b"1" + b"}" * DEEP,
)
LAST = ("delete", "signout", "disconnect", "revoke", "forget", "clear")
"""Addresses that take things away are walked after the others."""
USUAL = {
    "league_id": LEAGUE,
    "user": "me_user",
    "draft_id": "1",
    "player_id": "q1",
    "week": "9",
}


async def _at_once(limiter: RateLimiter) -> None:
    return None


def _taken(dependant: Dependant, kind: str) -> list[str]:
    """The names an address reads from its path or query, its dependencies' too."""
    names = [p.alias for p in getattr(dependant, kind)]
    for inner in dependant.dependencies:
        names += _taken(inner, kind)
    return list(dict.fromkeys(names))


def _plain(spec: dict[str, Any], schema: dict[str, Any], deep: int = 0) -> Any:
    """A value that fits a schema from the app's own description, as near as is easy."""
    while "$ref" in schema:
        name = schema["$ref"].rsplit("/", 1)[1]
        schema = spec["components"]["schemas"][name]
    if deep > 6:
        return None
    for word in ("const", "default"):
        if schema.get(word) is not None:
            return schema[word]
    if "enum" in schema:
        return schema["enum"][0]
    for word in ("anyOf", "oneOf", "allOf"):
        if word in schema:
            return _plain(spec, schema[word][0], deep + 1)
    kind = schema.get("type")
    if kind == "object":
        needed = schema.get("required", [])
        fields = schema.get("properties", {})
        return {k: _plain(spec, v, deep + 1) for k, v in fields.items() if k in needed}
    if kind == "array":
        count = max(schema.get("minItems", 0), 1)
        return [_plain(spec, schema.get("items", {}), deep + 1)] * min(count, 40)
    if kind in ("integer", "number"):
        return schema.get("minimum", schema.get("exclusiveMinimum", 0) + 1)
    if kind == "boolean":
        return True
    return "1" * max(schema.get("minLength", 1), 1)


def _body(spec: dict[str, Any], path: str, method: str) -> tuple[list[str], dict[str, Any]]:
    """The named fields of an address's JSON body, and a body that fits."""
    operation = spec["paths"].get(path, {}).get(method, {})
    schema = operation.get("requestBody", {}).get("content", {}).get("application/json", {})
    schema = schema.get("schema", {})
    while "$ref" in schema:
        schema = spec["components"]["schemas"][schema["$ref"].rsplit("/", 1)[1]]
    fits = _plain(spec, schema) if schema else {}
    return list(schema.get("properties", {})), fits if isinstance(fits, dict) else {}


def _bodies(fields: list[str], fits: dict[str, Any]) -> Iterator[bytes]:
    yield from BODIES
    for field in fields:
        rest = [f"{json.dumps(k)}: {json.dumps(v)}" for k, v in fits.items() if k != field]
        for value in ODD_JSON:
            yield ("{" + ", ".join([*rest, f"{json.dumps(field)}: {value}"]) + "}").encode()


def _address(path: str, names: list[str], odd: str | None = None, at: str = "") -> str:
    for name in names:
        value = odd if name == at and odd is not None else USUAL.get(name, "1")
        if name == "league_id" and "/espn/" in path and name != at:
            value = str(ESPN_LEAGUE)
        for mark in (f"{{{name}}}", f"{{{name}:path}}"):
            path = path.replace(mark, quote(value, safe="") or "%20")
    return path


def _requests(app: FastAPI) -> Iterator[tuple[str, str, dict[str, str], bytes | None]]:
    """``(method, path, query, body)``, each with one odd thing in it."""
    spec = app.openapi()
    routes = [(path, r) for path, r in every_route(app) if isinstance(r, APIRoute)]
    routes.sort(key=lambda item: any(word in item[0] or word in str(item[1].methods).lower()
                                     for word in LAST))  # fmt: skip
    for path, route in routes:
        in_path = _taken(route.dependant, "path_params")
        in_query = _taken(route.dependant, "query_params")
        usual = {name: USUAL[name] for name in in_query if name in USUAL}
        for method in sorted((route.methods or set()) - {"HEAD", "OPTIONS"}):
            takes_body = method in ("POST", "PUT", "PATCH")
            fields, fits = _body(spec, path, method.lower()) if takes_body else ([], {})
            body = json.dumps(fits).encode() if takes_body else None
            yield method, _address(path, in_path), usual, body
            for name in in_path:
                for odd in ODD:
                    yield method, _address(path, in_path, odd, name), usual, body
            for name in in_query:
                for odd in ODD:
                    yield method, _address(path, in_path), {**usual, name: odd}, body
            if takes_body:
                for odd_body in _bodies(fields, fits):
                    yield method, _address(path, in_path), usual, odd_body


PARTS = 3


class Walk:
    """Sends requests as whoever the address wants, and keeps the server errors."""

    def __init__(self, client: TestClient, key: str) -> None:
        self.client = client
        self.tokens = (key, "s3cret-token", "a" * 43, "m" * 43)
        self.statuses: Counter[int] = Counter()
        self.failed: dict[tuple[str, str, int], str] = {}

    def send(self, method: str, path: str, query: dict[str, str], body: bytes | None) -> int:
        status = 401
        for token in self.tokens:
            headers = {"Authorization": f"Bearer {token}", "Content-Type": "application/json"}
            status = self.client.request(
                method, path, params=query, content=body, headers=headers
            ).status_code
            if status not in (401, 403):
                break
        self.statuses[status] += 1
        if status >= 500 and status not in (502, 503, 504):
            sent = f"{path[:80]} {str(query)[:80]} {(body or b'')[:80]!r}"
            self.failed.setdefault((method, path[:40], status), sent)
        return status


@pytest.fixture
def signed_in(
    tmp_path: Path, league: FakeSleeperAPI, monkeypatch: pytest.MonkeyPatch
) -> Iterator[tuple[FastAPI, Walk]]:
    # Rate limits off: a "too many requests" answer would hide what the address does.
    monkeypatch.setattr(ClientRateLimit, "retry_after", lambda self, client: None)
    # Anything else outside has nothing: "not found" there, not a fault of the server.
    league.router.route(host__regex=r"api\.sleeper\.(com|app)").mock(
        return_value=httpx.Response(200, json=[])
    )
    league.router.route().mock(return_value=httpx.Response(404))
    # Nor any turn to wait for before asking the stand-in.
    monkeypatch.setattr(RateLimiter, "acquire", _at_once)
    settings = every_feature(tmp_path).model_copy(update={"api_requests_per_minute": 1_000_000})
    with AccountStore(settings.accounts_db) as store:  # type: ignore[arg-type]
        key = store.create("walker")[1]
    app = create_app(settings)
    with TestClient(app, raise_server_exceptions=False, base_url="https://example.test") as client:
        walk = Walk(client, key)
        walk.send("POST", f"/api/v1/espn/leagues/{ESPN_LEAGUE}/waivers", {},
                  json.dumps(_espn()).encode())  # fmt: skip
        yield app, walk


@pytest.mark.timeout(240)  # some thousands of requests
@pytest.mark.parametrize("part", range(PARTS))
def test_no_address_answers_odd_input_with_a_server_error(
    signed_in: tuple[FastAPI, Walk], part: int
) -> None:
    app, walk = signed_in
    for request in list(_requests(app))[part::PARTS]:
        assert walk.send(*request) != 429, request[:2]
    assert not walk.failed, "\n".join(f"{k}: {v}" for k, v in walk.failed.items())
    assert walk.statuses[200] > 20  # it did get in, and did reach the code


def test_the_walk_finds_a_fault(signed_in: tuple[FastAPI, Walk]) -> None:
    app, walk = signed_in

    @app.get("/api/v1/made-up/{number}")
    def made_up(number: str) -> float:
        return 1 / int(number)

    for request in _requests(app):
        if "made-up" in request[1]:
            walk.send(*request)
    assert {status for _, _, status in walk.failed} == {500}
