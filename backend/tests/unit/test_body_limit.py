"""Every request body is capped before anything reads it (``api/body_limit.py``).

FastAPI reads a JSON body parameter before the route's token check runs, so without
the ceiling an unauthenticated client could make the server buffer any amount.
"""

from __future__ import annotations

import asyncio
import importlib
import pkgutil
from collections.abc import Iterator

import pytest
from fastapi import APIRouter
from fastapi.testclient import TestClient

import ontheclock.api as api_package
from ontheclock.api.body_limit import (
    DEFAULT_LIMIT,
    LARGER,
    BodyLimit,
    Message,
    Receive,
    Scope,
    Send,
    limit_for,
)
from ontheclock.config import Settings
from ontheclock.main import create_app


def api(**settings: object) -> TestClient:
    return TestClient(create_app(Settings(**{"environment": "test", **settings})))  # type: ignore[arg-type]


def chunks(total: int, size: int = 256 * 1024) -> Iterator[bytes]:
    """A body with no Content-Length (sent chunked)."""
    sent = 0
    while sent < total:
        part = min(size, total - sent)
        sent += part
        yield b" " * part


def test_a_declared_oversized_body_is_refused_before_the_token_check() -> None:
    # DELETE /api/v1/account takes a JSON body parameter: FastAPI would read it all
    # before require_token answers 401.
    with api(api_token="s3cret-token") as client:
        answer = client.request(
            "DELETE",
            "/api/v1/account",
            content=b"{" + b" " * (DEFAULT_LIMIT + 1) + b"}",
            headers={"content-type": "application/json"},
        )
    assert answer.status_code == 413
    assert answer.json()["detail"] == f"the body may be at most {DEFAULT_LIMIT} bytes"
    # The security headers still wrap the refusal.
    assert answer.headers["X-Content-Type-Options"] == "nosniff"
    assert answer.headers["Cache-Control"] == "no-store"


def test_a_streamed_oversized_body_is_cut_off() -> None:
    with api(api_token="s3cret-token") as client:
        answer = client.post(
            "/api/v1/espn/leagues/123/waivers",
            content=chunks(DEFAULT_LIMIT + 10),
            headers={"content-type": "application/json", "authorization": "Bearer s3cret-token"},
        )
    assert answer.status_code == 413


def test_a_streamed_oversized_body_parameter_is_cut_off_before_the_token_check() -> None:
    with api(api_token="s3cret-token") as client:
        answer = client.request(
            "DELETE",
            "/api/v1/account",
            content=chunks(DEFAULT_LIMIT * 2),
            headers={"content-type": "application/json"},
        )
    assert answer.status_code == 413


def test_a_content_length_that_is_not_a_number_is_refused() -> None:
    with api() as client:
        for bad in (b"12a", b"-1", b"1" * 30, "١٢".encode()):
            answer = client.post(
                "/api/v1/account/anything", headers={b"content-length": bad}, content=b""
            )
            assert answer.status_code == 413, bad


def test_ordinary_bodies_go_through() -> None:
    with api(api_token="s3cret-token") as client:
        answer = client.request(
            "DELETE",
            "/api/v1/account",
            json={"confirm": "x"},
        )
    assert answer.status_code == 401  # reached the token check


def test_a_body_just_at_the_limit_reaches_the_route() -> None:
    with api(api_token="s3cret-token") as client:
        answer = client.post(
            "/api/v1/espn/leagues/123/waivers",
            content=b" " * DEFAULT_LIMIT,
            headers={"content-type": "application/json", "authorization": "Bearer s3cret-token"},
        )
    # The waivers route's own cap (1 MB) answers, not the ceiling.
    assert answer.status_code == 413
    assert str(DEFAULT_LIMIT) not in answer.json()["detail"]


def test_the_model_upload_keeps_its_larger_allowance() -> None:
    assert limit_for("/api/v1/admin/models") > DEFAULT_LIMIT
    assert limit_for("/api/v1/admin/models/rollback") > DEFAULT_LIMIT
    assert limit_for("/api/v1/admin/modelsX") == DEFAULT_LIMIT
    assert limit_for("/api/v1/admin/rewind/2025") > DEFAULT_LIMIT
    assert limit_for("/api/v1/espn/leagues/1/transactions") == DEFAULT_LIMIT


def test_no_route_caps_its_body_above_the_ceiling() -> None:
    """A route that takes more than the ceiling must be listed in ``LARGER``, or its
    bigger bodies would be refused in front of it."""
    larger = {prefix for prefix, _ in LARGER}
    for info in pkgutil.iter_modules(api_package.__path__):
        module = importlib.import_module(f"ontheclock.api.{info.name}")
        for name, value in vars(module).items():
            if (
                name.startswith("MAX_")
                and name.endswith("BYTES")
                and isinstance(value, int)
                and value > DEFAULT_LIMIT
            ):
                prefixes = {
                    router.prefix
                    for router in vars(module).values()
                    if isinstance(router, APIRouter)
                }
                if not prefixes:
                    continue
                # Any of the module's routers (an admin upload router, say) may be the
                # one that takes the bigger body.
                assert prefixes & larger, f"{info.name}.{name} = {value} > {DEFAULT_LIMIT}"


def test_websockets_and_lifespan_pass_through() -> None:
    seen: list[str] = []

    async def inner(scope: Scope, receive: Receive, send: Send) -> None:
        seen.append(str(scope["type"]))

    async def nothing() -> Message:
        return {"type": "websocket.connect"}

    async def drop(message: Message) -> None:
        return None

    middleware = BodyLimit(inner)
    asyncio.run(middleware({"type": "websocket", "path": "/x", "headers": []}, nothing, drop))
    asyncio.run(middleware({"type": "lifespan"}, nothing, drop))
    assert seen == ["websocket", "lifespan"]


def test_the_app_answer_is_dropped_after_the_refusal(monkeypatch: pytest.MonkeyPatch) -> None:
    sent: list[Message] = []
    bodies = iter([b"x" * 6, b"x" * 6])

    async def receive() -> Message:
        return {"type": "http.request", "body": next(bodies), "more_body": True}

    async def send(message: Message) -> None:
        sent.append(message)

    async def app(scope: Scope, receive_: Receive, send_: Send) -> None:
        got = await receive_()
        assert got["type"] == "http.request"
        got = await receive_()
        assert got["type"] == "http.disconnect"
        assert (await receive_())["type"] == "http.disconnect"
        await send_({"type": "http.response.start", "status": 400, "headers": []})
        raise RuntimeError("the client went away")

    monkeypatch.setattr("ontheclock.api.body_limit.DEFAULT_LIMIT", 10)
    middleware = BodyLimit(app)
    asyncio.run(middleware({"type": "http", "path": "/x", "headers": []}, receive, send))
    assert [m.get("status") for m in sent if m["type"] == "http.response.start"] == [413]


def test_an_app_error_without_a_refusal_still_raises() -> None:
    async def app(scope: Scope, receive_: Receive, send_: Send) -> None:
        raise RuntimeError("a real bug")

    async def receive() -> Message:
        return {"type": "http.request", "body": b"", "more_body": False}

    async def send(message: Message) -> None:
        return None

    with pytest.raises(RuntimeError, match="a real bug"):
        asyncio.run(BodyLimit(app)({"type": "http", "path": "/x", "headers": []}, receive, send))
