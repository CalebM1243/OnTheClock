"""The Anthropic client, against a fake API. Nothing here reaches a real model: the
SDK is given a transport that answers from a script, so the requests it would send are
real and the replies are made up."""

from __future__ import annotations

import json
from collections.abc import Callable
from decimal import Decimal
from pathlib import Path
from typing import Any

import anthropic
import httpx2
import pytest

from ontheclock.research.anthropic_client import (
    DEFAULT_EFFORT,
    MIN_OUTPUT_TOKENS,
    AnthropicResearchClient,
    ClientSettings,
)
from ontheclock.research.client import ModelCallError, ModelReply, ModelRequest, Prompt
from ontheclock.research.costs import Usage
from ontheclock.research.plan import DEFAULT_CRITERIA, StepKind, build_plan
from ontheclock.research.prompts import ResearchPrompts, finding_schema
from ontheclock.research.run import Outcome, StopReason, run_research
from ontheclock.research.store import ResearchStore
from tests.research_helpers import NOW, PRICES, SEASON, TODAY, player, settings

KEY = "test-key-that-is-not-real"
SCHEMA = finding_schema(DEFAULT_CRITERIA[0])
JUDGE = ModelRequest(
    StepKind.JUDGE,
    "claude-test-judge",
    Prompt("be careful", "judge this", SCHEMA),
    Usage(1000, 500),
)
GATHER = ModelRequest(
    StepKind.GATHER, "claude-test-gather", Prompt("find out", "gather this"), Usage(50_000, 4000, 5)
)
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

    def client(self, **changes: Any) -> AnthropicResearchClient:
        sdk = anthropic.AsyncAnthropic(
            api_key=KEY,
            http_client=anthropic.DefaultAsyncHttpxClient(
                transport=httpx2.MockTransport(self.handle)
            ),
        )
        return AnthropicResearchClient(sdk, ClientSettings(**changes), sleep=self.sleep)


async def failed(api: FakeApi, request: ModelRequest, **changes: Any) -> ModelCallError:
    with pytest.raises(ModelCallError) as caught:
        await api.client(**changes).complete(request)
    assert KEY not in str(caught.value)
    return caught.value


# ------------------------------------------------------------------- a judge's call


async def test_a_judges_call_is_counted_then_sent_with_its_limits() -> None:
    api = FakeApi(message('{"confidence": 0.7}', used=(321, 45, 0)))
    reply = await api.client().complete(JUDGE)
    assert reply == ModelReply('{"confidence": 0.7}', Usage(321, 45), (), complete=True)
    (count,) = api.counts
    (sent,) = api.sent
    assert count == {
        "model": "claude-test-judge",
        "system": "be careful",
        "messages": [{"role": "user", "content": "judge this"}],
        "output_config": {"effort": "low", "format": {"type": "json_schema", "schema": SCHEMA}},
    }
    # What is sent is what was counted, plus the output limit. No tools, no caching,
    # no fast mode, no fallback to another model: nothing the price list does not price.
    assert sent == {**count, "max_tokens": 500}
    assert api.keys == {KEY}


async def test_usage_counts_everything_billed_as_input() -> None:
    reply_usage = {
        "input_tokens": 100,
        "output_tokens": 50,
        "cache_creation_input_tokens": 30,
        "cache_read_input_tokens": 7,
        "server_tool_use": None,
    }
    api = FakeApi(message(usage=reply_usage))
    assert (await api.client().complete(JUDGE)).usage == Usage(137, 50, 0)


@pytest.mark.parametrize(
    ("kind", "effort"),
    [
        (StepKind.GATHER, "low"),
        (StepKind.TEAM, "low"),
        (StepKind.JUDGE, "low"),
        (StepKind.ESCALATE, "medium"),
    ],
)
async def test_each_kind_of_call_thinks_as_hard_as_the_settings_say(
    kind: StepKind, effort: str
) -> None:
    api = FakeApi(message(), message())
    request = ModelRequest(kind, "claude-test", Prompt("", "text"), Usage(1000, 500))
    await api.client().complete(request)
    assert api.sent[0]["output_config"] == {"effort": effort}
    assert "system" not in api.sent[0]  # an empty system prompt is left out, not sent empty
    harder = {**DEFAULT_EFFORT, kind: "high"}
    await api.client(effort=harder).complete(request)
    assert api.sent[1]["output_config"] == {"effort": "high"}


async def test_a_reply_cut_off_at_the_output_limit_says_so() -> None:
    for stop in ("max_tokens", "model_context_window_exceeded", "tool_use", "a_new_reason"):
        api = FakeApi(message('{"conf', stop=stop, used=(100, 500, 0)))
        reply = await api.client().complete(JUDGE)
        assert (reply.complete, reply.usage) == (False, Usage(100, 500))
    # A reply that does not say why it stopped is not taken for a finished one.
    unsaid = message('{"conf', used=(100, 500, 0))
    del unsaid["stop_reason"]
    for answer in (unsaid, {**unsaid, "stop_reason": None}):
        reply = await FakeApi(answer).client().complete(JUDGE)
        assert (reply.complete, reply.usage) == (False, Usage(100, 500))
    api = FakeApi(message("done", stop="stop_sequence"))
    assert (await api.client().complete(JUDGE)).complete


async def test_a_refusal_is_paid_and_not_asked_again() -> None:
    declined = message(
        "", stop="refusal", used=(100, 3, 0), stop_details={"type": "refusal", "category": "cyber"}
    )
    error = await failed(FakeApi(declined), JUDGE)
    assert (error.usage, error.retry) == (Usage(100, 3), False)
    assert "declined" in str(error)
    assert "cyber" in str(error)
    for details in (None, {"type": "refusal", "category": None}, {"category": "not a word!"}):
        error = await failed(FakeApi(message("", stop="refusal", stop_details=details)), JUDGE)
        assert "no reason given" in str(error)
        assert error.usage == Usage(100, 50)


# ------------------------------------------------------------ the input limit


@pytest.mark.parametrize(("counted", "sent"), [(950, True), (951, False), (5000, False)])
async def test_a_prompt_over_the_input_limit_is_never_sent(counted: int, sent: bool) -> None:
    # The limit is 1,000 tokens and 5% is kept free because the count is an estimate.
    api = FakeApi(message(), counted=counted)
    if sent:
        await api.client().complete(JUDGE)
        assert len(api.sent) == 1
        return
    error = await failed(api, JUDGE)
    assert (error.usage, error.retry) == (Usage(0, 0), False)
    assert f"{counted} tokens, over the 950" in str(error)
    assert not api.sent


async def test_the_margin_is_a_setting() -> None:
    api = FakeApi(message(), counted=1000)
    await api.client(count_margin=0.0).complete(JUDGE)
    assert len(api.sent) == 1


@pytest.mark.parametrize(
    ("counted", "retry"),
    [
        (failure(500), True),
        (failure(529, "overloaded_error"), True),
        (failure(429, "rate_limit_error"), True),
        (failure(400, "invalid_request_error"), False),
        (failure(401, "authentication_error"), False),
        (httpx2.ConnectError("no route"), True),
        (httpx2.ReadTimeout("too slow"), True),
        (httpx2.Response(200, text="this is not a count"), True),
        (httpx2.Response(200, json={"input_tokens": "many"}), True),
        (httpx2.Response(200, json={"input_tokens": -4}), True),
        (httpx2.Response(200, json=[950]), True),
    ],
)
async def test_a_count_that_fails_costs_nothing_and_sends_nothing(
    counted: httpx2.Response | Exception, retry: bool
) -> None:
    api = FakeApi(message(), counted=counted)
    error = await failed(api, JUDGE)
    assert (error.usage, error.retry) == (Usage(0, 0), retry)
    assert "could not be counted" in str(error)
    assert len(api.counts) == 1  # the SDK's own retries are off
    assert not api.sent


# ---------------------------------------------------------------- failed calls


@pytest.mark.parametrize(
    "answer",
    [
        failure(500),
        failure(503),
        failure(529, "overloaded_error"),
        failure(408, "timeout_error"),
        httpx2.ReadTimeout("too slow"),
        httpx2.ConnectError("gone"),
        httpx2.Response(200, text="this is not a message"),
        httpx2.Response(200, json={"something": "else"}),
        httpx2.Response(200, json=[1, 2, 3]),
        {**message(), "usage": None},
        {**message(), "usage": {"input_tokens": "many", "output_tokens": 5}},
        {**message(), "usage": {"input_tokens": 10, "output_tokens": -5}},
        {**message(), "usage": {"input_tokens": True, "output_tokens": 5}},
        {**message(), "usage": {"input_tokens": 10}},
        message(usage={"input_tokens": 1, "output_tokens": 1, "cache_read_input_tokens": "x"}),
        message(
            usage={
                "input_tokens": 1,
                "output_tokens": 1,
                "server_tool_use": {"web_search_requests": -1},
            }
        ),
        {**message(), "content": "just words"},
        {**message(), "content": None},
    ],
)
async def test_a_call_that_may_have_been_billed_reports_no_usage(answer: Answer) -> None:
    api = FakeApi(answer)
    error = await failed(api, JUDGE)
    assert (error.usage, error.retry) == (None, True)
    assert "may have been billed" in str(error)
    assert len(api.sent) == 1  # sent once: a hidden retry could be billed twice


@pytest.mark.parametrize(
    ("status", "kind"),
    [
        (400, "invalid_request_error"),
        (401, "authentication_error"),
        (403, "permission_error"),
        (404, "not_found_error"),
        (413, "request_too_large"),
    ],
)
async def test_a_request_the_api_refuses_costs_nothing_and_is_not_repeated(
    status: int, kind: str
) -> None:
    api = FakeApi(failure(status, kind))
    error = await failed(api, JUDGE)
    assert (error.usage, error.retry) == (Usage(0, 0), False)
    assert f"{status}" in str(error)
    assert "made up" not in str(error)  # the API's own words stay out of the report
    assert len(api.sent) == 1


async def test_a_request_turned_away_for_rate_waits_as_asked_and_goes_again() -> None:
    busy = "rate_limit_error"
    api = FakeApi(
        failure(429, busy, **{"retry-after": "7"}),
        failure(429, busy, **{"retry-after": "600"}),
        failure(429, busy),
        message("fine", used=(10, 5, 0)),
    )
    reply = await api.client().complete(JUDGE)
    assert reply.usage == Usage(10, 5)
    # As asked; never longer than the setting; doubling when the API does not say.
    assert api.slept == [7.0, 30.0, 8.0]
    assert len(api.sent) == 4
    assert len(api.counts) == 1


async def test_waiting_for_rate_gives_up_after_the_setting() -> None:
    api = FakeApi(*[failure(429, "rate_limit_error", **{"retry-after": "soon"})] * 3)
    error = await failed(api, JUDGE, busy_retries=2, max_busy_wait_seconds=3.0)
    assert (error.usage, error.retry) == (Usage(0, 0), True)
    assert api.slept == [2.0, 3.0]
    assert len(api.sent) == 3
    for odd in ("nan", "-5"):
        api = FakeApi(failure(429, "rate_limit_error", **{"retry-after": odd}), message())
        await api.client().complete(JUDGE)
        assert api.slept == [2.0]


# ------------------------------------------------------------- a searching call


async def test_a_searching_call_caps_its_searches_and_reports_what_it_read() -> None:
    first, second, third = "https://a.example/1", "https://b.example/2", "https://c.example/3"
    cited = {
        "type": "web_search_result_location",
        "url": third,
        "title": "A page",
        "encrypted_index": "x",
        "cited_text": "made up",
    }
    content = [
        {"type": "thinking", "thinking": "", "signature": "x"},
        {"type": "text", "text": "I will look that up."},
        *searched(1, first, second),
        {"type": "text", "text": "One more search."},
        *searched(2, second),
        {
            "type": "web_search_tool_result",
            "tool_use_id": "srvtoolu_3",
            "content": {"type": "web_search_tool_result_error", "error_code": "max_uses_exceeded"},
        },
        {"type": "text", "text": "ROLE AND WORKLOAD\n"},
        {"type": "text", "text": "He starts. ", "citations": [cited]},
        {"type": "text", "text": "That is all."},
    ]
    api = FakeApi(message(content=content, used=(30_000, 900, 2)))
    schema_too = ModelRequest(
        GATHER.kind, GATHER.model, Prompt("find out", "gather this", SCHEMA), GATHER.limits
    )
    reply = await api.client().complete(schema_too)
    # The answer is what follows the last search; the chatter before it is not notes.
    assert reply.text == "ROLE AND WORKLOAD\nHe starts. That is all."
    assert reply.sources == (first, second, third)
    assert (reply.usage, reply.complete) == (Usage(30_000, 900, 2), True)
    (sent,) = api.sent
    assert sent["tools"] == [
        {
            "type": "web_search_20260318",
            "name": "web_search",
            "max_uses": 5,
            "allowed_callers": ["direct"],
        }
    ]
    assert sent["max_tokens"] == 4000
    # Search results carry citations, which the API refuses together with a reply
    # schema. And the token counter refuses the search tool.
    assert sent["output_config"] == {"effort": "low"}
    assert "tools" not in api.counts[0]
    assert api.counts[0]["output_config"] == {"effort": "low"}


async def test_a_paused_search_is_sent_back_with_what_is_left_of_its_limits() -> None:
    first, second = "https://a.example/1", "https://b.example/2"
    paused = message(content=searched(1, first), stop="pause_turn", used=(10_000, 300, 2))
    done = message(
        content=[*searched(2, second), {"type": "text", "text": "The notes."}],
        used=(15_000, 700, 1),
    )
    api = FakeApi(paused, done)
    reply = await api.client().complete(GATHER)
    assert reply == ModelReply("The notes.", Usage(25_000, 1000, 3), (first, second), True)
    again = api.sent[1]
    # Everything goes back unchanged, and the limits are what the first round left.
    assert again["messages"][0] == {"role": "user", "content": "gather this"}
    assert again["messages"][1]["role"] == "assistant"
    assert [block["type"] for block in again["messages"][1]["content"]] == [
        "server_tool_use",
        "web_search_tool_result",
    ]
    assert again["messages"][1]["content"][1]["content"][0]["encrypted_content"] == "x"
    assert again["max_tokens"] == 4000 - 300
    assert again["tools"][0]["max_uses"] == 5 - 2
    assert len(api.counts) == 1


@pytest.mark.parametrize(
    ("used", "changes", "why"),
    [
        ((10_000, 300, 5), {}, "no searches left"),
        ((10_000, 4000 - MIN_OUTPUT_TOKENS + 1, 1), {}, "too little output left"),
        ((25_001, 300, 1), {}, "reading it all again would pass the input limit"),
        ((10_000, 300, 1), {"max_resumes": 0}, "resuming is switched off"),
    ],
)
async def test_a_paused_search_is_not_resumed_past_its_limits(
    used: tuple[int, int, int], changes: dict[str, Any], why: str
) -> None:
    paused = message(
        content=[*searched(1, "https://a.example/1"), {"type": "text", "text": "So far."}],
        stop="pause_turn",
        used=used,
    )
    api = FakeApi(paused)
    reply = await api.client(**changes).complete(GATHER)
    assert len(api.sent) == 1, why
    assert (reply.complete, reply.text, reply.usage) == (False, "So far.", Usage(*used))


async def test_a_search_that_keeps_pausing_stops_at_the_setting() -> None:
    paused = message(
        content=searched(1, "https://a.example/1"), stop="pause_turn", used=(100, 10, 0)
    )
    api = FakeApi(*[paused] * 5)
    reply = await api.client(max_resumes=2).complete(GATHER)
    assert len(api.sent) == 3
    assert (reply.complete, reply.usage) == (False, Usage(300, 30, 0))


async def test_a_failure_after_a_pause_still_reports_what_was_billed_before_it() -> None:
    paused = message(
        content=searched(1, "https://a.example/1"), stop="pause_turn", used=(100, 10, 1)
    )
    refused = await failed(FakeApi(paused, failure(400, "invalid_request_error")), GATHER)
    assert (refused.usage, refused.retry) == (Usage(100, 10, 1), False)
    busy = [failure(429, "rate_limit_error")] * 4
    turned_away = await failed(FakeApi(paused, *busy), GATHER)
    assert (turned_away.usage, turned_away.retry) == (Usage(100, 10, 1), True)
    # A second round that may have been billed makes the whole call's cost unknown.
    unknown = await failed(FakeApi(paused, failure(500)), GATHER)
    assert unknown.usage is None


# ------------------------------------------------------------------- settings


@pytest.mark.parametrize(
    ("changes", "message_"),
    [
        ({"count_margin": 1.0}, "count_margin"),
        ({"count_margin": -0.1}, "count_margin"),
        ({"max_resumes": -1}, "max_resumes"),
        ({"busy_retries": -1}, "busy_retries"),
        ({"max_busy_wait_seconds": -1.0}, "waits"),
        ({"request_timeout_seconds": 0.0}, "timeout"),
        ({"request_timeout_seconds": 7200.0}, "timeout"),
        ({"effort": {StepKind.JUDGE: "low"}}, "no effort set for gather, team, escalate"),
    ],
)
def test_settings_that_make_no_sense_are_refused(changes: dict[str, Any], message_: str) -> None:
    with pytest.raises(ValueError, match=message_):
        ClientSettings(**changes)


def test_the_sdk_is_told_not_to_retry_and_how_long_to_wait() -> None:
    sdk = anthropic.AsyncAnthropic(api_key=KEY)
    assert sdk.max_retries == 2
    client = AnthropicResearchClient(sdk, ClientSettings(request_timeout_seconds=99.0))
    assert (client._sdk.max_retries, client._sdk.timeout) == (0, 99.0)
    assert AnthropicResearchClient(sdk).settings == ClientSettings()


# ------------------------------------------------- a whole run through the client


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
    source = text.split("<sources>\n")[1].split("\n")[0]
    finding: dict[str, Any] = {"summary": "Made up.", "evidence": [source], "confidence": 0.9}
    for name in schema["properties"]:
        finding.setdefault(name, {"games_expected": 16.0}.get(name, 0.05))
    return message(json.dumps(finding), used=(3000, 200, 0))


async def test_a_run_through_the_client_and_the_real_prompts(tmp_path: Path) -> None:
    config = settings()
    players = [player(1, "KC"), player(2, "KC"), player(3, None)]
    plan = build_plan(players, ResearchStore(tmp_path), config, TODAY)
    api = FakeApi(*[answer_like_a_model] * len(plan.steps), counted=2000)
    store = ResearchStore(tmp_path)
    report = await run_research(
        plan,
        client=api.client(),
        prompts=ResearchPrompts(),
        store=store,
        settings=config,
        prices=PRICES,
        cap=Decimal(50),
        today=TODAY,
        clock=lambda: NOW,
    )
    assert report.stop_reason is StopReason.COMPLETED
    assert report.count(Outcome.DONE) == len(plan.steps) == len(api.sent)
    assert (report.evidence_dropped, report.effects_dropped, report.escalations) == (0, 0, 0)
    # What the run says it spent is the price of what the API said was used.
    gathers = PRICES.cost("gatherer", Usage(20_000, 900, 2)) * 3
    judges = sum(
        PRICES.cost(step.model, Usage(3000, 200)) for step in plan.steps if step.model != "gatherer"
    )
    assert report.spent == gathers + judges
    assert report.searches == 6
    # Every player has all seven findings (the team's for the two with a team), and
    # each holds only the effects its criterion may move.
    found = store.findings(SEASON)
    assert len(found) == 7 + 7 + 6
    allowed = {spec.criterion: spec.effects for spec in config.criteria}
    for finding in found:
        moved = {
            name
            for name in ("points_pct", "games_expected", "spread_pct", "upside_pct")
            if getattr(finding, name) is not None
        }
        assert moved == allowed[finding.criterion]
        assert finding.evidence
    # Judges were held to a schema; searching calls were not.
    with_schema = [body for body in api.sent if "format" in body["output_config"]]
    assert len(with_schema) == len(api.sent) - 3
    assert all("tools" not in body for body in with_schema)


async def test_blocks_this_code_does_not_know_are_passed_over() -> None:
    content: list[dict[str, Any]] = [
        {"type": "a_block_from_the_future", "data": 1},
        {"type": "text", "text": "The answer.", "citations": [{"type": "new_kind"}]},
        {"type": "text"},
        {"type": "web_search_tool_result", "tool_use_id": "x", "content": [{"type": "odd"}]},
        {"type": "text", "text": " After the search."},
    ]
    api = FakeApi(message(content=content, used=(10, 5, 1)))
    reply = await api.client().complete(GATHER)
    assert (reply.text, reply.sources, reply.usage) == ("After the search.", (), Usage(10, 5, 1))
