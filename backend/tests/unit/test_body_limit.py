"""Every request body is capped before anything reads it (``api/body_limit.py``).

FastAPI reads a JSON body parameter before the route's token check runs, so without
the ceiling an unauthenticated client could make the server buffer any amount.
"""

from __future__ import annotations

import asyncio
import importlib
import pkgutil
from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi import APIRouter
from fastapi.testclient import TestClient

import ontheclock.api as api_package
from ontheclock.accounts import AccountStore
from ontheclock.api.body_limit import (
    DEFAULT_LIMIT,
    LARGER,
    UNKNOWN_LIMIT,
    ASGIApp,
    BodyLimit,
    Message,
    Receive,
    Scope,
    Send,
    limit_for,
)
from ontheclock.config import Settings
from ontheclock.main import create_app
from ontheclock.signin import SESSION_COOKIE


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


# ------------------------------------------------- without a right key, and slow bodies

LEAGUE = "/api/v1/espn/leagues/123/waivers"


@pytest.mark.parametrize("headers", [{}, {"authorization": "Bearer otc_wrong"}])
def test_a_big_body_without_a_right_key_is_read_past_not_held(headers: dict[str, str]) -> None:
    """The route never sees it (FastAPI would hold all of it first), and the answer is
    the same 401 as for a small one."""
    with api(api_token="s3cret-token") as client:
        for path, method in ((LEAGUE, "POST"), ("/api/v1/account", "DELETE")):
            answer = client.request(
                method,
                path,
                content=chunks(UNKNOWN_LIMIT * 8, size=4096),
                headers={"content-type": "application/json", **headers},
            )
            assert answer.status_code == 401
            assert answer.json() == {"detail": "Missing or wrong API key."}
            assert answer.headers["WWW-Authenticate"] == "Bearer"


def test_a_big_body_with_a_right_key_reaches_its_route(tmp_path: Path) -> None:
    path = tmp_path / "accounts.sqlite3"
    with AccountStore(path) as store:
        _on, key = store.create("jake")
        _off, off_key = store.create("sam")
        store.set_disabled("sam", True)
        google = store.account_for_google("sub-1", store.allow_email("a@example.com").email)
        _session, session = store.start_session(google.id, "web")
    body = b" " * (UNKNOWN_LIMIT * 2)
    settings = {"accounts_db": path, "public_url": "https://example.test"}
    with api(api_token="s3cret-token", **settings) as client:

        def status(headers: dict[str, str]) -> int:
            sent = {"content-type": "application/json", **headers}
            return client.post(LEAGUE, content=body, headers=sent).status_code

        assert status({"authorization": f"Bearer {key}"}) == 422
        assert status({"authorization": "Bearer s3cret-token"}) == 422
        cookie = f"{SESSION_COOKIE}={session}"
        assert status({"cookie": cookie, "origin": "https://example.test"}) == 422
        # A right cookie from another site gets past the size check, never past the route's.
        assert status({"cookie": cookie, "origin": "https://evil.example"}) == 403
        assert status({"authorization": f"Bearer {off_key}"}) == 401


def run(
    app: ASGIApp, incoming: list[Message], *, known: bool, path: str = "/x", pause: float = 0
) -> tuple[list[Message], list[Message]]:
    """What ``app`` was handed and what the client was sent. After ``incoming`` the
    client says nothing more, and stays. ``pause``: seconds before each message."""
    sent: list[Message] = []
    waiting = iter(incoming)

    async def receive() -> Message:
        for message in waiting:
            await asyncio.sleep(pause)
            return dict(message)  # a fresh one each time, as a server gives
        await asyncio.Event().wait()
        raise AssertionError("unreachable")

    async def send(message: Message) -> None:
        sent.append(message)

    got: list[Message] = []

    async def recording(scope: Scope, receive_: Receive, send_: Send) -> None:
        async def tapped() -> Message:
            message = await receive_()
            got.append(message)
            return message

        await app(scope, tapped, send_)

    async def main() -> None:
        limited = BodyLimit(recording, known=lambda scope: known)
        scope = {"type": "http", "path": path, "headers": []}
        await asyncio.wait_for(limited(scope, receive, send), 5)

    asyncio.run(main())
    return got, sent


async def read_all(scope: Scope, receive: Receive, send: Send) -> None:
    """An app that reads its whole body, then answers."""
    while True:
        message = await receive()
        if message["type"] == "http.disconnect":
            raise RuntimeError("the client went away")
        if not message.get("more_body", False):
            break
    await send({"type": "http.response.start", "status": 200, "headers": []})
    await send({"type": "http.response.body", "body": b"ok"})


def part(size: int, more: bool = True) -> Message:
    return {"type": "http.request", "body": b"x" * size, "more_body": more}


def statuses(sent: list[Message]) -> list[int]:
    return [m["status"] for m in sent if m["type"] == "http.response.start"]


def test_only_the_small_limit_is_handed_on_without_a_key() -> None:
    parts = [part(UNKNOWN_LIMIT), *[part(UNKNOWN_LIMIT)] * 5, part(1, more=False)]
    got, sent = run(read_all, parts, known=False)
    assert sum(len(m.get("body", b"")) for m in got) == UNKNOWN_LIMIT
    assert got[-1]["type"] == "http.disconnect"
    assert statuses(sent) == [401]
    got, sent = run(read_all, parts, known=True)
    assert sum(len(m["body"]) for m in got) == UNKNOWN_LIMIT * 6 + 1
    assert statuses(sent) == [200]


def test_a_keyless_body_over_the_ceiling_stops_being_read(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("ontheclock.api.body_limit.DEFAULT_LIMIT", UNKNOWN_LIMIT * 2)
    # Were it read on, the test would hang on the silent client until its deadline.
    _got, sent = run(read_all, [part(UNKNOWN_LIMIT + 1)] * 2, known=False)
    assert statuses(sent) == [413]


@pytest.mark.parametrize(
    "parts", [[], [part(1)], [part(UNKNOWN_LIMIT + 1)]], ids=["nothing", "stalled", "discarded"]
)
def test_a_body_that_never_arrives_ends_with_408(
    parts: list[Message], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("ontheclock.api.body_limit.BODY_SECONDS", 0.05)
    _got, sent = run(read_all, parts, known=False)
    assert statuses(sent) == [408]


def test_the_deadline_is_for_the_body_not_the_answer(monkeypatch: pytest.MonkeyPatch) -> None:
    """Once the body is in, a route may work as long as it likes, and may wait for the
    client to leave (streamed answers do)."""
    monkeypatch.setattr("ontheclock.api.body_limit.BODY_SECONDS", 0.05)

    async def slow(scope: Scope, receive: Receive, send: Send) -> None:
        assert not (await receive()).get("more_body", False)
        leaving = asyncio.ensure_future(receive())
        await asyncio.sleep(0.15)
        assert not leaving.done()
        leaving.cancel()
        await send({"type": "http.response.start", "status": 200, "headers": []})

    _got, sent = run(slow, [part(1, more=False)], known=True)
    assert statuses(sent) == [200]


def test_time_before_the_first_read_is_not_the_clients(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("ontheclock.api.body_limit.BODY_SECONDS", 0.05)

    async def late(scope: Scope, receive: Receive, send: Send) -> None:
        await asyncio.sleep(0.15)
        await read_all(scope, receive, send)

    _got, sent = run(late, [part(1), part(1, more=False)], known=True)
    assert statuses(sent) == [200]


def test_the_deadline_is_for_the_whole_body(monkeypatch: pytest.MonkeyPatch) -> None:
    """A body dripped in pieces, each soon after the last, doesn't get a new one each."""
    monkeypatch.setattr("ontheclock.api.body_limit.BODY_SECONDS", 0.2)

    _got, sent = run(read_all, [*[part(1)] * 8, part(1, more=False)], known=True, pause=0.08)
    assert statuses(sent) == [408]


def test_the_operators_uploads_keep_their_own_checks(monkeypatch: pytest.MonkeyPatch) -> None:
    """They check their token before reading and have a longer deadline of their own."""
    monkeypatch.setattr("ontheclock.api.body_limit.BODY_SECONDS", 0.0)
    parts = [part(UNKNOWN_LIMIT * 2), part(1, more=False)]
    _got, sent = run(read_all, parts, known=False, path="/api/v1/admin/models")
    assert statuses(sent) == [200]


def test_a_client_that_leaves_while_turned_away_gets_no_answer() -> None:
    async def app(scope: Scope, receive: Receive, send: Send) -> None:
        while (await receive())["type"] != "http.disconnect":
            pass

    parts = [part(UNKNOWN_LIMIT + 1), {"type": "http.disconnect"}]
    assert run(app, parts, known=False)[1] == []
