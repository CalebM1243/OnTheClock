"""A fake Anthropic API for tests. Nothing here reaches a real model: the SDK is given
a transport that answers from a script, so the requests it would send are real and the
replies are made up."""

from __future__ import annotations

import json
from collections.abc import Callable
from typing import Any

import anthropic
import httpx2

from ontheclock.research.anthropic_client import AnthropicResearchClient, ClientSettings

KEY = "test-key-that-is-not-real"
Answer = dict[str, Any] | httpx2.Response | Exception | Callable[[dict[str, Any]], dict[str, Any]]


def message(
    text: str = "{}",
    *,
    stop: str = "end_turn",
    used: tuple[int, int, int] = (100, 50, 0),
    content: list[dict[str, Any]] | None = None,
    **more: Any,
) -> dict[str, Any]:
    usage: dict[str, Any] = {"input_tokens": used[0], "output_tokens": used[1]}
    if used[2]:
        usage["server_tool_use"] = {"web_search_requests": used[2], "web_fetch_requests": 0}
    return {
        "id": "msg_made_up",
        "type": "message",
        "role": "assistant",
        "model": "claude-test",
        "content": content if content is not None else [{"type": "text", "text": text}],
        "stop_reason": stop,
        "stop_sequence": None,
        "usage": usage,
        **more,
    }


def failure(status: int, kind: str = "api_error", **headers: str) -> httpx2.Response:
    body = {"type": "error", "error": {"type": kind, "message": "made up"}}
    return httpx2.Response(status, json=body, headers=headers)


def searched(number: int, *links: str) -> list[dict[str, Any]]:
    """The blocks of one web search: the query and what it found."""
    found = [
        {"type": "web_search_result", "url": link, "title": "A page", "encrypted_content": "x"}
        for link in links
    ]
    return [
        {
            "type": "server_tool_use",
            "id": f"srvtoolu_{number}",
            "name": "web_search",
            "input": {"query": "made up"},
        },
        {"type": "web_search_tool_result", "tool_use_id": f"srvtoolu_{number}", "content": found},
    ]


class FakeApi:
    """Answers ``/v1/messages`` from ``answers`` in order and counts tokens as
    ``counted`` says. Records every request it gets."""

    def __init__(self, *answers: Answer, counted: int | httpx2.Response | Exception = 100) -> None:
        self.answers = list(answers)
        self.counted = counted
        self.sent: list[dict[str, Any]] = []
        self.counts: list[dict[str, Any]] = []
        self.keys: set[str | None] = set()
        self.slept: list[float] = []

    def handle(self, request: httpx2.Request) -> httpx2.Response:
        body = json.loads(request.content)
        self.keys.add(request.headers.get("x-api-key"))
        if request.url.path == "/v1/messages/count_tokens":
            self.counts.append(body)
            if isinstance(self.counted, Exception):
                raise self.counted
            if isinstance(self.counted, httpx2.Response):
                return self.counted
            return httpx2.Response(200, json={"input_tokens": self.counted})
        assert request.url.path == "/v1/messages"
        self.sent.append(body)
        answer = self.answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        if isinstance(answer, httpx2.Response):
            return answer
        return httpx2.Response(200, json=answer(body) if callable(answer) else answer)

    async def sleep(self, seconds: float) -> None:
        self.slept.append(seconds)

    def sdk(self, api_key: str | None = KEY) -> anthropic.AsyncAnthropic:
        return anthropic.AsyncAnthropic(
            api_key=api_key,
            http_client=anthropic.DefaultAsyncHttpxClient(
                transport=httpx2.MockTransport(self.handle)
            ),
        )

    def client(self, **changes: Any) -> AnthropicResearchClient:
        return AnthropicResearchClient(self.sdk(), ClientSettings(**changes), sleep=self.sleep)


def answer_like_a_model(body: dict[str, Any]) -> dict[str, Any]:
    """A made-up model: notes with two pages for a search, and for a judge a finding
    that fills every field its schema has and cites the first source in its prompt."""
    text = body["messages"][0]["content"]
    if "tools" in body:
        who = text.split("\n")[0].removeprefix("Player: ").split(",")[0].replace(" ", "-")
        pages = (f"https://news.example/{who}/1", f"https://team.example/{who}/2")
        notes = "ROLE AND WORKLOAD\n" + "Made-up reporting about the player. " * 20
        content = [*searched(1, *pages), {"type": "text", "text": notes}]
        return message(content=content, used=(20_000, 900, 2))
    schema = body["output_config"]["format"]["schema"]
    if "unsupported" in schema["properties"]:
        # A checker with nothing to object to.
        return message(json.dumps({"unsupported": [], "minor": []}), used=(3200, 40, 0))
    source = text.split("<sources>\n")[1].split("\n")[0]
    finding: dict[str, Any] = {"summary": "Made up.", "evidence": [source], "confidence": 0.9}
    for name in schema["properties"]:
        finding.setdefault(name, {"games_expected": 16.0}.get(name, 0.05))
    return message(json.dumps(finding), used=(3000, 200, 0))
