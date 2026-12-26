"""What each kind of answer from Yahoo means for the League pages: ask again, wait, say the
league isn't there, or end the connection. A wrong turn here disconnects someone whose
sign-in is fine, or keeps knocking while Yahoo asks for a pause."""

from __future__ import annotations

import httpx
import pytest

from ontheclock.adapters.yahoo.season_api import (
    ATTEMPTS,
    MAX_BYTES,
    PAUSE_SECONDS,
    YahooApi,
    YahooError,
    YahooNotFoundError,
    YahooPayloadError,
    YahooRefusedError,
    YahooSignedOutError,
    YahooUnavailableError,
)

GOOD = b'{"fantasy_content": {"league": [{"name": "Alpha"}]}}'
NOT_YOURS = b'{"error": {"description": "You are not in this league."}}'


class Yahoo:
    """Gives the answers it is told, in turn (the last one again and again)."""

    def __init__(self, *answers: tuple[int, bytes] | Exception) -> None:
        self.answers = list(answers)
        self.bearers: list[str] = []
        self.renewed = 0
        self.now = 100.0
        self.api = YahooApi(
            transport=httpx.MockTransport(self.handle),
            monotonic=lambda: self.now,
            backoff_seconds=0,
        )

    def handle(self, request: httpx.Request) -> httpx.Response:
        assert request.method == "GET"
        self.bearers.append(request.headers["authorization"])
        answer = self.answers.pop(0) if len(self.answers) > 1 else self.answers[0]
        if isinstance(answer, Exception):
            raise answer
        return httpx.Response(answer[0], content=answer[1], headers={"location": "/elsewhere"})

    async def token(self, new: bool) -> str:
        self.renewed += new
        return "new" if self.renewed else "old"

    async def get(self) -> object:
        return await self.api.get("/league/471.l.1/settings", self.token)


async def test_an_expired_token_is_renewed_and_the_read_goes_on() -> None:
    yahoo = Yahoo((401, b"{}"), (200, GOOD))
    assert await yahoo.get() == {"league": {"name": "Alpha"}}
    assert yahoo.bearers == ["Bearer old", "Bearer new"]


@pytest.mark.parametrize("fault", [(500, b""), (503, b""), httpx.ConnectError("down")])
async def test_a_passing_failure_is_tried_again(fault: tuple[int, bytes] | Exception) -> None:
    yahoo = Yahoo(fault, (200, GOOD))
    assert await yahoo.get() == {"league": {"name": "Alpha"}}
    assert (len(yahoo.bearers), yahoo.renewed) == (2, 0)


@pytest.mark.parametrize(
    ("answer", "error", "calls", "renewed"),
    [
        ((401, b"{}"), YahooSignedOutError, 2, 1),  # a new token is refused too
        ((401, NOT_YOURS), YahooNotFoundError, 1, 0),  # the sign-in itself is fine
        ((403, NOT_YOURS), YahooNotFoundError, 1, 0),
        ((403, b"{}"), YahooRefusedError, 1, 0),
        ((400, b"{}"), YahooNotFoundError, 1, 0),
        ((404, b"{}"), YahooNotFoundError, 1, 0),
        ((302, b""), YahooUnavailableError, 1, 0),  # never followed with the token
        ((418, b""), YahooUnavailableError, 1, 0),
        ((500, b""), YahooUnavailableError, ATTEMPTS, 0),
        (httpx.ReadTimeout("slow"), YahooUnavailableError, ATTEMPTS, 0),
        ((200, b"<html>"), YahooPayloadError, 1, 0),
        ((200, b"x" * (MAX_BYTES + 1)), YahooPayloadError, 1, 0),
    ],
)
async def test_an_answer_that_is_no_use(
    answer: tuple[int, bytes] | Exception, error: type[YahooError], calls: int, renewed: int
) -> None:
    yahoo = Yahoo(answer)
    with pytest.raises(YahooError) as caught:
        await yahoo.get()
    assert type(caught.value) is error
    assert (len(yahoo.bearers), yahoo.renewed) == (calls, renewed)


@pytest.mark.parametrize("status", [429, 999])
async def test_yahoo_is_left_alone_for_the_whole_pause_it_asks_for(status: int) -> None:
    yahoo = Yahoo((status, b""), (200, GOOD))
    for later in (0.0, PAUSE_SECONDS - 1):
        yahoo.now = 100.0 + later
        with pytest.raises(YahooUnavailableError):
            await yahoo.get()
    assert (len(yahoo.bearers), yahoo.api.paused) == (1, True)
    yahoo.now = 100.0 + PAUSE_SECONDS
    assert await yahoo.get() == {"league": {"name": "Alpha"}}
