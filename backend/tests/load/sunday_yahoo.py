"""The stand-in Yahoo of the Sunday load test: the made-up Yahoo of the season tests
(``tests/yahoo_season``) behind a real address, week 16 of a league in its playoffs. It
answers after a realistic time and counts every call. Everybody who connects has the same
league, but the server keeps what it reads with a connection apart, so each one costs all
its calls."""

from __future__ import annotations

import random
import re
import threading
import time
from collections import Counter
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

import httpx

from tests.sleeper_live import fake_leagues as twin
from tests.unit import test_yahoo_playoffs as playoffs
from tests.yahoo_season import fake_yahoo

LEAGUE = fake_yahoo.LEAGUE_IDS[0]


class SundayYahoo:
    def __init__(self, week: int, *, latency: float = 0.15) -> None:
        self.case = playoffs.Case(6, week)
        self.yahoo = playoffs.PlayoffYahoo(self.case)
        self.latency = latency
        self.by_kind: Counter[str] = Counter()
        self._rng = random.Random(12)  # noqa: S311
        self._lock = threading.Lock()
        stand_in = self

        class Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def _answer(self) -> None:
                body = self.rfile.read(int(self.headers.get("Content-Length") or 0))
                headers = {k: v for k, v in self.headers.items() if k.lower() != "host"}
                asked = httpx.Request(
                    self.command, f"http://yahoo.test{self.path}", headers=headers, content=body
                )
                status, content = stand_in.answer(asked)
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(content)))
                self.end_headers()
                self.wfile.write(content)

            do_GET = do_POST = _answer  # noqa: N815

            def log_message(self, *_: object) -> None:
                pass

        self._http = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self._http.daemon_threads = True
        self._was: list[tuple[Any, str, Any]] = []

    @property
    def address(self) -> str:
        return f"http://127.0.0.1:{self._http.server_address[1]}"

    def env(self) -> dict[str, str]:
        """What the server needs to use this Yahoo."""
        return {
            "ONTHECLOCK_YAHOO_CLIENT_ID": fake_yahoo.CLIENT_ID,
            "ONTHECLOCK_YAHOO_CLIENT_SECRET": fake_yahoo.CLIENT_SECRET,
            "ONTHECLOCK_YAHOO_API_URL": f"{self.address}/fantasy/v2",
            "ONTHECLOCK_YAHOO_LOGIN_URL": self.address,
            "ONTHECLOCK_PUBLIC_URL": "https://sunday.test",
        }

    def answer(self, asked: httpx.Request) -> tuple[int, bytes]:
        with self._lock:
            delay = max(0.02, self._rng.lognormvariate(0, 0.5) * self.latency)
        time.sleep(delay)
        with self._lock:
            before = len(self.yahoo.calls)
            answer = self.yahoo.route(asked)
            for path in self.yahoo.calls[before:]:
                what = path.split("/", 3)[-1]
                kind = re.split(r"[;/]", what)[0]
                self.by_kind["points" if "stats" in what else kind] += 1
        return answer.status_code, answer.content

    def __enter__(self) -> SundayYahoo:
        def scoreboard(key: str, week: int, *, until: int = 15) -> dict[str, Any]:
            return playoffs.scoreboard(self.yahoo, key, week)

        changes: dict[Any, dict[str, Any]] = {twin: {"WEEK": self.case.week}}
        changes[fake_yahoo] = {"WEEK": self.case.week, "scoreboard": scoreboard}
        self._was = [(m, k, getattr(m, k)) for m, new in changes.items() for k in new]
        for module, new in changes.items():
            for name, value in new.items():
                setattr(module, name, value)
        threading.Thread(target=self._http.serve_forever, daemon=True).start()
        return self

    def __exit__(self, *_: object) -> None:
        self._http.shutdown()
        self._http.server_close()
        for module, name, value in self._was:
            setattr(module, name, value)


async def connect(http: httpx.AsyncClient, headers: dict[str, str]) -> None:
    """The account says yes at Yahoo, as its browser would."""
    asked = await http.post("/api/v1/yahoo/account/connect", headers=headers)
    asked.raise_for_status()
    state = httpx.URL(asked.json()["url"]).params["state"]
    binding = asked.headers["set-cookie"].split(";")[0]  # "secure": not sent over http
    back = await http.get(
        "/auth/yahoo/callback",
        params={"state": state, "code": "made-up-code"},
        headers={"Cookie": binding, "X-Real-IP": headers["X-Real-IP"]},
    )
    if not back.headers.get("location", "").endswith("yahoo=connected"):
        raise RuntimeError(f"not connected to Yahoo: {back.status_code}")
