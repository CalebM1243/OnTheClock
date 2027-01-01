"""The client that sends research calls to Claude through Anthropic's API.

**Using this costs money.** Nothing in the test suite does: tests hand the SDK a fake
transport, and no API key is read here (the caller builds the SDK client).

What it does for the cost cap (see :mod:`ontheclock.research.client` for the bargain):

* **Input.** The prompt is counted with the provider's free token counter before it
  is sent, and a prompt over the call's input limit (less a margin, because the count
  is an estimate) is refused without sending.
* **Output.** ``max_tokens`` is the call's output limit. The model's thinking counts
  as output and is inside that limit.
* **Searches.** A searching call gets the web search tool with ``max_uses`` set to the
  call's search limit, and the tool is called directly: with the tool's default
  ("dynamic filtering", searches made from code the model writes) searches would not
  count against ``max_uses`` once a paused call is resumed.
* **No hidden retries.** The SDK's own retries are off. A retried request can be
  billed twice without anyone seeing the first reply, so a failed call goes back to
  the run, which charges it and decides.
* **Unknown cost is said to be unknown.** A timeout, a dropped connection or a server
  error may have been billed, so the error carries no usage and the run charges the
  whole reservation. A request the API refused outright (a bad request, no access,
  too many requests) was not billed.

What it cannot do: a searching call's input includes what the searches return, and no
request parameter caps that. See "How firm the limits are" in ``docs/ARCHITECTURE.md``.
"""

from __future__ import annotations

import asyncio
import logging
import re
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass, field
from types import MappingProxyType
from typing import TYPE_CHECKING, Literal

from ontheclock.research.client import ModelCallError, ModelReply, ModelRequest
from ontheclock.research.costs import Usage
from ontheclock.research.plan import StepKind

# The SDK is some 50 MB of memory: it is imported only by the code that calls it.
if TYPE_CHECKING:
    import anthropic
    from anthropic.types import (
        JSONOutputFormatParam,
        Message,
        MessageParam,
        OutputConfigParam,
        WebSearchTool20260318Param,
    )

log = logging.getLogger(__name__)

Effort = Literal["low", "medium", "high", "xhigh", "max"]
NOTHING = Usage(0, 0, 0)
MIN_OUTPUT_TOKENS = 256
"""A resumed call with less output than this left could not finish anyway."""

DEFAULT_EFFORT: Mapping[StepKind, Effort] = MappingProxyType(
    {
        StepKind.GATHER: "low",
        StepKind.TEAM: "low",
        StepKind.JUDGE: "low",
        StepKind.ESCALATE: "medium",
        StepKind.REVIEW: "low",
        StepKind.REVISE: "low",
    }
)
"""How hard each kind of call thinks. Thinking is billed as output, and the plan's
expected output (1,500 tokens for a judge) assumes little of it. First guesses, to be
set from a pilot."""


@dataclass(frozen=True)
class ClientSettings:
    effort: Mapping[StepKind, Effort] = field(default_factory=lambda: DEFAULT_EFFORT)
    count_margin: float = 0.05
    """Share of the input limit kept free, because the token count is an estimate."""
    max_resumes: int = 3
    """Times a searching call the API paused is sent back to go on."""
    busy_retries: int = 3
    """Times a request turned away for rate (429, not billed) is sent again."""
    max_busy_wait_seconds: float = 30.0
    request_timeout_seconds: float = 480.0
    """For one request. Keep it under the run's own time limit for a whole call."""

    def __post_init__(self) -> None:
        if not 0 <= self.count_margin < 1:
            raise ValueError("count_margin is a share, 0 up to 1")
        if self.max_resumes < 0 or self.busy_retries < 0:
            raise ValueError("max_resumes and busy_retries must be >= 0")
        if self.max_busy_wait_seconds < 0 or not 0 < self.request_timeout_seconds <= 3600:
            raise ValueError("waits must be >= 0 and the request timeout 0 to 3600 seconds")
        missing = [kind.value for kind in StepKind if kind not in self.effort]
        if missing:
            raise ValueError(f"no effort set for {', '.join(missing)}")


def _count(value: object) -> int | None:
    """A token or search count as the API should give it, or ``None``."""
    if isinstance(value, int) and not isinstance(value, bool) and value >= 0:
        return value
    return None


def usage_of(message: object) -> Usage | None:
    """Everything the message was billed for, or ``None`` if it does not say. Cache
    reads and writes count as input at the full price (this client asks for no
    caching, so both should be 0).

    The SDK does not check a reply's shape: a body that is not a message comes back as
    whatever it parsed to. Nothing here trusts a field to be there."""
    used = getattr(message, "usage", None)
    tools = getattr(used, "server_tool_use", None)
    counts = [
        _count(getattr(used, "input_tokens", None)),
        _count(getattr(used, "output_tokens", None)),
        _count(getattr(used, "cache_creation_input_tokens", None) or 0),
        _count(getattr(used, "cache_read_input_tokens", None) or 0),
        _count(getattr(tools, "web_search_requests", None) or 0),
    ]
    if any(count is None for count in counts):
        return None
    uncached, output, written, read, searches = (count or 0 for count in counts)
    return Usage(uncached + written + read, output, searches)


class AnthropicResearchClient:
    """A :class:`~ontheclock.research.client.ModelClient` over the Anthropic SDK."""

    def __init__(
        self,
        sdk: anthropic.AsyncAnthropic,
        settings: ClientSettings | None = None,
        *,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
    ) -> None:
        self.settings = settings or ClientSettings()
        self._sdk = sdk.with_options(max_retries=0, timeout=self.settings.request_timeout_seconds)
        self._sleep = sleep

    async def complete(self, request: ModelRequest) -> ModelReply:
        limits = request.limits
        messages: list[MessageParam] = [{"role": "user", "content": request.prompt.text}]
        output = self._output_config(request)
        await self._check_input(request, messages, output)

        total = NOTHING
        text: list[str] = []
        cited: list[str] = []
        listed: list[str] = []
        resumes = 0
        while True:
            message = await self._send(
                request,
                messages,
                output,
                max_tokens=limits.output_tokens - total.output_tokens,
                max_searches=limits.searches - total.searches,
                spent=total,
            )
            round_used = usage_of(message)
            if round_used is None or not isinstance(message.content, list):
                # A reply came back, so the work was probably done and billed, but it
                # does not say what it used: its cost is not known.
                raise ModelCallError(
                    "the API's reply is not a message with usage; the call may have been billed"
                )
            # Searches are billed whether or not the usage block lists them: go by
            # whichever is larger, the count reported or the results in the reply.
            found = _read(message, text, cited, listed)
            if found > round_used.searches:
                round_used = Usage(round_used.input_tokens, round_used.output_tokens, found)
            total = total + round_used
            stopped = getattr(message, "stop_reason", None)
            # The API can pause a long searching turn. Going on means sending everything
            # back, which is read (and billed) as input again, and then more is added
            # to it: a resumed round is assumed to read twice what this one did. That
            # is a guess, not a bound (see "How firm the limits are").
            go_on = (
                stopped == "pause_turn"
                and resumes < self.settings.max_resumes
                and total.input_tokens + 2 * round_used.input_tokens <= limits.input_tokens
                and limits.output_tokens - total.output_tokens >= MIN_OUTPUT_TOKENS
                and total.searches < limits.searches
            )
            if not go_on:
                break
            resumes += 1
            messages.append({"role": "assistant", "content": message.content})
        if stopped == "refusal":
            category = getattr(getattr(message, "stop_details", None), "category", None)
            named = isinstance(category, str) and category.isidentifier() and len(category) <= 40
            raise ModelCallError(
                f"the model declined to answer ({category if named else 'no reason given'})",
                usage=total,
                retry=False,
            )
        return ModelReply(
            text="".join(text).strip(),
            usage=total,
            # The pages the notes were written from. A search also lists pages that
            # have nothing to do with the player (a search for a receiver named Chase
            # listed a bank's foundation), and a judge may cite any source as
            # evidence. Without a single citation there is no telling which pages
            # were used, and every page listed is kept.
            sources=tuple(dict.fromkeys(cited or listed)),
            complete=stopped in ("end_turn", "stop_sequence"),
        )

    # ------------------------------------------------------------------ pieces

    def _output_config(self, request: ModelRequest) -> OutputConfigParam:
        config: OutputConfigParam = {"effort": self.settings.effort[request.kind]}
        schema = request.prompt.reply_schema
        # Search results come with citations, which the API does not allow together
        # with a reply schema.
        if schema is not None and request.limits.searches == 0:
            form: JSONOutputFormatParam = {"type": "json_schema", "schema": dict(schema)}
            config["format"] = form
        return config

    async def _check_input(
        self, request: ModelRequest, messages: list[MessageParam], output: OutputConfigParam
    ) -> None:
        """Refuse a prompt over the input limit before it costs anything. Counting is
        free. The counter does not take the search tool, whose definition is a few
        hundred tokens; the margin covers it."""
        import anthropic

        try:
            counted = await self._sdk.messages.count_tokens(
                model=request.model,
                system=request.prompt.system or anthropic.omit,
                messages=messages,
                output_config=output,
            )
        except anthropic.APIStatusError as error:
            retry = error.status_code == 429 or error.status_code >= 500
            raise ModelCallError(
                f"the prompt could not be counted ({_describe(error)})",
                usage=NOTHING,
                retry=retry,
            ) from error
        except anthropic.APIError as error:
            raise ModelCallError(
                f"the prompt could not be counted ({_describe(error)})", usage=NOTHING
            ) from error
        tokens = _count(getattr(counted, "input_tokens", None))
        if tokens is None:
            raise ModelCallError(
                "the prompt could not be counted (the reply is not a count)", usage=NOTHING
            )
        allowed = int(request.limits.input_tokens * (1 - self.settings.count_margin))
        if tokens > allowed:
            raise ModelCallError(
                f"the prompt is {tokens} tokens, over the {allowed} this "
                "call may send; nothing was sent",
                usage=NOTHING,
                retry=False,
            )

    async def _send(
        self,
        request: ModelRequest,
        messages: list[MessageParam],
        output: OutputConfigParam,
        *,
        max_tokens: int,
        max_searches: int,
        spent: Usage,
    ) -> Message:
        """One request. ``spent`` is what earlier rounds of this call were billed; an
        error that was itself not billed reports that, and one of unknown cost
        reports nothing, so the run charges the whole reservation."""
        import anthropic

        search: WebSearchTool20260318Param = {
            "type": "web_search_20260318",
            "name": "web_search",
            "max_uses": max_searches,
            "allowed_callers": ["direct"],
        }
        turned_away = 0
        while True:
            try:
                return await self._sdk.messages.create(
                    model=request.model,
                    max_tokens=max_tokens,
                    system=request.prompt.system or anthropic.omit,
                    messages=messages,
                    output_config=output,
                    tools=[search] if max_searches > 0 else anthropic.omit,
                )
            except anthropic.RateLimitError as error:
                # Turned away before any work was done: not billed. Wait as asked.
                if turned_away >= self.settings.busy_retries:
                    raise ModelCallError(
                        "the API kept turning the request away for rate", usage=spent
                    ) from error
                turned_away += 1
                await self._sleep(self._wait(error, turned_away))
            except anthropic.APIStatusError as error:
                # 408: the server gave up waiting, perhaps after it began the work.
                if error.status_code >= 500 or error.status_code == 408:
                    raise ModelCallError(
                        f"the API failed ({_describe(error)}); the call may have been billed"
                    ) from error
                raise ModelCallError(
                    f"the API refused the request ({_describe(error)})",
                    usage=spent,
                    retry=False,
                ) from error
            except anthropic.APIError as error:
                # No reply (a timeout, a dropped connection) or one that could not be
                # read: the work may have been done and billed.
                raise ModelCallError(
                    f"no usable reply ({_describe(error)}); the call may have been billed"
                ) from error

    def _wait(self, error: anthropic.RateLimitError, attempt: int) -> float:
        asked = error.response.headers.get("retry-after")
        try:
            seconds = float(asked) if asked is not None else float(2**attempt)
        except ValueError:
            seconds = float(2**attempt)
        if seconds != seconds or seconds < 0:  # NaN or negative
            seconds = float(2**attempt)
        return min(seconds, self.settings.max_busy_wait_seconds)


MAX_PROVIDER_WORDS = 300
_SECRET = re.compile(r"sk-[A-Za-z0-9_\-]{8,}")


def provider_words(error: BaseException) -> str:
    """What the API itself said was wrong: its error type and message, as one short
    printable line, or ``""`` when the reply carried none. Without it a refusal cannot
    be told from another (a 400 is what the API answers for a bad request and for an
    account with no credit alike). The words are the API's own description of the
    request; anything in them shaped like a key is blanked all the same."""
    body = getattr(error, "body", None)
    inner = body.get("error") if isinstance(body, dict) else None
    if not isinstance(inner, dict):
        return ""
    kind, message = inner.get("type"), inner.get("message")
    # Cut long before it is cleaned: the reply is the provider's, of any length.
    parts = [
        part[: 10 * MAX_PROVIDER_WORDS]
        for part in (kind, message)
        if isinstance(part, str) and part.strip()
    ]
    said = ": ".join(parts)
    said = "".join(ch if ch.isprintable() else " " for ch in said)
    said = _SECRET.sub("[key removed]", " ".join(said.split()))
    return said[:MAX_PROVIDER_WORDS]


def _describe(error: anthropic.APIError) -> str:
    """Short and safe for a log or a report: the kind of error, its status and what
    the API said was wrong (:func:`provider_words`); never the request (which holds
    the prompt) or its headers (which hold the key)."""
    status = getattr(error, "status_code", None)
    name = type(error).__name__
    short = f"{name} {status}" if status is not None else name
    said = provider_words(error)
    return f"{short}, the API said: {said}" if said else short


def _read(message: Message, text: list[str], cited: list[str], listed: list[str]) -> int:
    """Add a message's text, the pages its text cites and the pages its searches
    listed, and return how many searches came back with results (failed searches are
    not billed). All the text is kept, also
    what was written between searches: a gatherer may write its notes as it goes, and
    a stray "let me look that up" in a pack costs less than lost notes. Blocks of a
    kind this code does not know are passed over."""
    searches = 0
    for block in message.content:
        kind = getattr(block, "type", None)
        if kind == "text":
            words = getattr(block, "text", None)
            if isinstance(words, str):
                text.append(words)
            for citation in getattr(block, "citations", None) or ():
                _add_link(getattr(citation, "url", None), cited)
        elif kind == "web_search_tool_result":
            found = getattr(block, "content", None)
            if isinstance(found, list):
                searches += 1
                for result in found:
                    _add_link(getattr(result, "url", None), listed)
    return searches


def _add_link(link: object, sources: list[str]) -> None:
    if isinstance(link, str):
        sources.append(link)


__all__ = [
    "DEFAULT_EFFORT",
    "MAX_PROVIDER_WORDS",
    "AnthropicResearchClient",
    "ClientSettings",
    "provider_words",
    "usage_of",
]
