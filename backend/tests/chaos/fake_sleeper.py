"""A fake Sleeper over real HTTP, for a server running in its own process.

Serves ``/v1/...`` (the draft API) and ``/projections/nfl/...`` from a dict the test
changes as the draft goes on, and can misbehave on demand: answer every request with a
500, or hold every request without answering (a hung upstream), until told to stop.
Every wait is bounded, so a stuck test still ends.
"""

from __future__ import annotations

import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any, Literal

Mode = Literal["ok", "fail", "hang"]

HANG_SECONDS = 30.0
"""How long a hung request is held at most (longer than the server's own timeout)."""


class FakeSleeper:
    def __init__(self) -> None:
        self.responses: dict[str, Any] = {}
        self.projections: dict[str, list[Any]] = {}
        self.mode: Mode = "ok"
        self.calls = 0
        self._lock = threading.Lock()
        self._released = threading.Event()
        self._server = ThreadingHTTPServer(("127.0.0.1", 0), self._handler())
        self._server.daemon_threads = True
        self._thread = threading.Thread(target=self._server.serve_forever, daemon=True)

    @property
    def port(self) -> int:
        return int(self._server.server_address[1])

    def __enter__(self) -> FakeSleeper:
        self._thread.start()
        return self

    def __exit__(self, *_: object) -> None:
        self._released.set()
        self._server.shutdown()
        self._server.server_close()

    def set(self, path: str, payload: Any) -> None:
        with self._lock:
            self.responses[path] = payload

    def misbehave(self, mode: Mode) -> None:
        """``fail``: every request gets a 500. ``hang``: every request is held (until
        ``HANG_SECONDS`` or ``ok``). ``ok``: back to normal; held requests are let go."""
        with self._lock:
            self.mode = mode
            if mode == "hang":
                self._released.clear()
            else:
                self._released.set()

    def _answer(self, path: str) -> tuple[int, bytes]:
        with self._lock:
            self.calls += 1
            mode = self.mode
        if mode == "hang":
            self._released.wait(HANG_SECONDS)
            return 503, b""
        if mode == "fail":
            return 500, b"{}"
        if path.startswith("/projections/nfl/"):
            season = path.split("?")[0].rstrip("/").rsplit("/", 1)[-1]
            return 200, json.dumps(self.projections.get(season, [])).encode()
        key = path.split("?")[0].removeprefix("/v1")
        with self._lock:
            found = key in self.responses
            body = json.dumps(self.responses[key]).encode() if found else b"null"
        return 200, body

    def _handler(self) -> type[BaseHTTPRequestHandler]:
        fake = self

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self) -> None:
                status, body = fake._answer(self.path)
                try:
                    self.send_response(status)
                    self.send_header("Content-Type", "application/json")
                    self.send_header("Content-Length", str(len(body)))
                    self.end_headers()
                    self.wfile.write(body)
                except OSError:
                    pass  # the server gave up on this request first

            def log_message(self, *_: object) -> None:
                pass

        return Handler


def wait_until(check: Any, seconds: float, what: str, every: float = 0.05) -> Any:
    """Poll ``check`` until it returns something truthy; fail after ``seconds``."""
    deadline = time.monotonic() + seconds
    while True:
        value = check()
        if value:
            return value
        if time.monotonic() >= deadline:
            raise AssertionError(f"{what}: not within {seconds:.0f} s")
        time.sleep(every)
