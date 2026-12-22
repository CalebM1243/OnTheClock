from __future__ import annotations

import asyncio
import logging

import httpx
import pytest
import respx

from ontheclock.adapters.errors import (
    NotFoundError,
    PlatformUnavailableError,
    RequestBudgetExceededError,
    UnexpectedPayloadError,
)
from ontheclock.adapters.ratelimit import RateLimiter
from ontheclock.adapters.sleeper.client import (
    DEFAULT_BASE_URL,
    FRESH_PARAM,
    SleeperClient,
    redact_ids,
    redacting_logs,
)
from tests.conftest import FakeSleeperAPI

DRAFT_ID = "1180000000000000101"
LEAGUE_ID = "1180000000000000001"


async def test_reads_every_endpoint(
    fake_sleeper: FakeSleeperAPI, sleeper_client: SleeperClient
) -> None:
    fake_sleeper.load_scenario("league_snake_3rr")
    draft = await sleeper_client.get_draft(DRAFT_ID)
    assert draft.type == "snake"
    assert len(await sleeper_client.get_draft_picks(DRAFT_ID)) == 30
    assert len(await sleeper_client.get_traded_picks(DRAFT_ID)) == 4
    assert (await sleeper_client.get_league(LEAGUE_ID)).total_rosters == 12
    assert len(await sleeper_client.get_league_users(LEAGUE_ID)) == 11
    assert len(await sleeper_client.get_league_rosters(LEAGUE_ID)) == 12
    assert [d.draft_id for d in await sleeper_client.get_league_drafts(LEAGUE_ID)] == [DRAFT_ID]


def _fresh_tokens(fake: FakeSleeperAPI) -> list[str | None]:
    return [call.request.url.params.get(FRESH_PARAM) for call in fake.router.calls]


async def test_a_fresh_read_asks_for_a_url_no_cache_has_seen(
    fake_sleeper: FakeSleeperAPI, sleeper_client: SleeperClient
) -> None:
    """Sleeper serves draft reads with ``s-maxage`` and ``stale-while-revalidate``, so
    a plain read in a live draft can be seconds behind. A fresh read carries a token
    that differs on every request, retries included."""
    fake_sleeper.load_scenario("league_snake_3rr")
    fake_sleeper.failures.append(503)  # the first fresh read is retried
    assert (await sleeper_client.get_draft(DRAFT_ID, fresh=True)).type == "snake"
    assert len(await sleeper_client.get_draft_picks(DRAFT_ID, fresh=True)) == 30
    assert len(await sleeper_client.get_traded_picks(DRAFT_ID, fresh=True)) == 4
    tokens = _fresh_tokens(fake_sleeper)
    assert len(tokens) == 4
    assert all(token is not None for token in tokens)
    assert len(set(tokens)) == 4
    # The token is the only thing added: the path is unchanged.
    assert fake_sleeper.calls == [
        f"/draft/{DRAFT_ID}",
        f"/draft/{DRAFT_ID}",
        f"/draft/{DRAFT_ID}/picks",
        f"/draft/{DRAFT_ID}/traded_picks",
    ]


async def test_a_plain_read_adds_nothing_to_the_url(
    fake_sleeper: FakeSleeperAPI, sleeper_client: SleeperClient
) -> None:
    fake_sleeper.load_scenario("league_snake_3rr")
    await sleeper_client.get_draft(DRAFT_ID)
    await sleeper_client.get_draft_picks(DRAFT_ID)
    await sleeper_client.get_traded_picks(DRAFT_ID)
    assert [call.request.url.query for call in fake_sleeper.router.calls] == [b""] * 3


async def test_null_body_means_not_found(
    fake_sleeper: FakeSleeperAPI, sleeper_client: SleeperClient
) -> None:
    with pytest.raises(NotFoundError):
        await sleeper_client.get_draft("does-not-exist")


async def test_404_means_not_found(
    fake_sleeper: FakeSleeperAPI, sleeper_client: SleeperClient
) -> None:
    fake_sleeper.failures.append(404)
    with pytest.raises(NotFoundError):
        await sleeper_client.get_draft(DRAFT_ID)
    assert len(fake_sleeper.calls) == 1  # not retried


@pytest.mark.parametrize("status", [429, 500, 502, 503, 504])
async def test_retries_transient_errors(
    fake_sleeper: FakeSleeperAPI, sleeper_client: SleeperClient, status: int
) -> None:
    fake_sleeper.load_scenario("mock_linear")
    fake_sleeper.failures.extend([status, status])
    draft = await sleeper_client.get_draft("1180000000000000202")
    assert draft.status == "complete"
    assert len(fake_sleeper.calls) == 3


async def test_gives_up_after_max_attempts(
    fake_sleeper: FakeSleeperAPI, sleeper_client: SleeperClient
) -> None:
    fake_sleeper.failures.extend([503, 503, 503, 503])
    with pytest.raises(PlatformUnavailableError, match="after 3 attempts: HTTP 503"):
        await sleeper_client.get_draft(DRAFT_ID)
    assert len(fake_sleeper.calls) == 3


async def test_client_error_is_not_retried(
    fake_sleeper: FakeSleeperAPI, sleeper_client: SleeperClient
) -> None:
    fake_sleeper.failures.append(400)
    with pytest.raises(PlatformUnavailableError, match="HTTP 400"):
        await sleeper_client.get_draft(DRAFT_ID)
    assert len(fake_sleeper.calls) == 1


async def test_bad_payload(fake_sleeper: FakeSleeperAPI, sleeper_client: SleeperClient) -> None:
    fake_sleeper.responses[f"/draft/{DRAFT_ID}"] = {"draft_id": DRAFT_ID, "type": "snake"}
    with pytest.raises(UnexpectedPayloadError, match="could not parse Sleeper draft"):
        await sleeper_client.get_draft(DRAFT_ID)


async def test_bad_list_payload(
    fake_sleeper: FakeSleeperAPI, sleeper_client: SleeperClient
) -> None:
    fake_sleeper.responses[f"/draft/{DRAFT_ID}/picks"] = [{"pick_no": "first"}]
    with pytest.raises(UnexpectedPayloadError, match="could not parse Sleeper picks"):
        await sleeper_client.get_draft_picks(DRAFT_ID)


async def test_retries_transport_errors_then_backs_off() -> None:
    delays: list[float] = []

    async def record_sleep(seconds: float) -> None:
        delays.append(seconds)

    with respx.mock() as router:
        route = router.get(f"{DEFAULT_BASE_URL}/draft/x").mock(
            side_effect=[
                httpx.ConnectTimeout("slow"),
                httpx.ConnectError("down"),
                httpx.Response(200, json={}),
            ]
        )
        async with SleeperClient(sleep=record_sleep, backoff_seconds=0.5) as client:
            assert await client.get_raw("/draft/x") == {}
    assert route.call_count == 3
    assert delays == [0.5, 1.0]


async def test_non_json_response() -> None:
    with respx.mock() as router:
        router.get(f"{DEFAULT_BASE_URL}/draft/x").mock(
            return_value=httpx.Response(200, text="<html>")
        )
        async with SleeperClient() as client:
            with pytest.raises(UnexpectedPayloadError, match="non-JSON"):
                await client.get_raw("/draft/x")


async def test_shared_http_client_is_not_closed() -> None:
    http = httpx.AsyncClient()
    async with SleeperClient(http=http):
        pass
    assert not http.is_closed
    await http.aclose()


def test_rejects_zero_attempts() -> None:
    with pytest.raises(ValueError, match="max_attempts"):
        SleeperClient(max_attempts=0)


def test_redact_ids() -> None:
    assert redact_ids("/user/123456789012/drafts/nfl/2026") == "/user/<id>/drafts/nfl/2026"
    assert redact_ids("/draft/1180000000000000101/picks") == "/draft/<id>/picks"
    # A username names an account just as well as an id does.
    assert redact_ids("GET https://x/v1/user/some_name") == "GET https://x/v1/user/<id>"
    assert redact_ids('/user/some_name "HTTP/1.1 200 OK"') == '/user/<id> "HTTP/1.1 200 OK"'
    assert redact_ids("round 12, 2026") == "round 12, 2026"


# ------------------------------------------------------------- ids stay out of logs

ACCOUNT = "800000000000000001"


async def _failing_calls(client: SleeperClient, fake: FakeSleeperAPI) -> list[str]:
    """One of everything that can put a path or a payload in a message: a retry, a
    failure after retries, nothing there, a 404, an HTTP error, a body of the wrong
    shape."""
    fake.failures.extend([500, 500, 500])
    with pytest.raises(PlatformUnavailableError) as gave_up:
        await client.get_user_drafts(ACCOUNT, "2026")
    with pytest.raises(NotFoundError) as no_user:
        await client.get_user("some_name")
    with pytest.raises(NotFoundError) as no_draft:
        await client.get_draft(DRAFT_ID)
    fake.failures.append(404)
    with pytest.raises(NotFoundError) as missing:
        await client.get_user_leagues(ACCOUNT, "2026")
    fake.failures.append(403)
    with pytest.raises(PlatformUnavailableError) as refused:
        await client.get_league(LEAGUE_ID)
    fake.responses[f"/draft/{DRAFT_ID}/picks"] = [{"draft_id": DRAFT_ID, "picked_by": ACCOUNT}]
    with pytest.raises(UnexpectedPayloadError) as unparsable:
        await client.get_draft_picks(DRAFT_ID)
    fake.responses[f"/user/{ACCOUNT}"] = {"user_id": [ACCOUNT]}
    with pytest.raises(UnexpectedPayloadError) as bad_user:
        await client.get_user(ACCOUNT)
    failed = (gave_up, no_user, no_draft, missing, refused, unparsable, bad_user)
    return [str(e.value) for e in failed]


async def test_account_lookups_are_redacted_whatever_the_client(
    fake_sleeper: FakeSleeperAPI, caplog: pytest.LogCaptureFixture
) -> None:
    """A client built without ``redact_logs`` (the server's, the CLI's) still never
    writes an account id or a username: not in our lines, not in httpx's."""
    caplog.set_level(logging.DEBUG, logger="httpx")  # the app quiets it; undo that here
    with caplog.at_level(logging.DEBUG):
        async with SleeperClient(sleep=_no_wait, backoff_seconds=0) as client:
            fake_sleeper.failures.extend([500, 500, 500])
            with pytest.raises(PlatformUnavailableError) as gave_up:
                await client.get_user_drafts(ACCOUNT, "2026")
            fake_sleeper.failures.append(404)
            with pytest.raises(NotFoundError) as missing:
                await client.get_user("some_name")
            with pytest.raises(NotFoundError) as nothing:
                await client.get_user_leagues(ACCOUNT, "2026")
            # A draft is not an account: outside redacting_logs its id may be shown.
            with pytest.raises(NotFoundError) as draft:
                await client.get_draft(DRAFT_ID)
    assert "/user/<id>/drafts/nfl/2026" in str(gave_up.value)
    assert "retry 1/2" in " ".join(caplog.messages)
    assert "HTTP Request: GET" in " ".join(caplog.messages)  # httpx's own line was captured too
    text = " ".join(caplog.messages) + " ".join(str(e.value) for e in (gave_up, missing, nothing))
    assert ACCOUNT not in text
    assert "some_name" not in text
    assert DRAFT_ID in str(draft.value)


async def test_inside_redacting_logs_no_id_is_written_at_all(
    fake_sleeper: FakeSleeperAPI, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG, logger="httpx")  # the app quiets it; undo that here
    with caplog.at_level(logging.DEBUG):
        async with SleeperClient(sleep=_no_wait, backoff_seconds=0) as client:
            with redacting_logs():
                messages = await _failing_calls(client, fake_sleeper)
    text = " ".join(caplog.messages) + " ".join(messages)
    assert "HTTP Request: GET" in " ".join(caplog.messages)
    assert "retry 1/2" in " ".join(caplog.messages)
    assert "could not parse Sleeper picks (" in text
    for secret in (ACCOUNT, DRAFT_ID, LEAGUE_ID, "some_name", "8000000", "1180000"):
        assert secret not in text


async def test_redacting_logs_ends_with_its_block_and_covers_tasks_started_in_it(
    fake_sleeper: FakeSleeperAPI, caplog: pytest.LogCaptureFixture
) -> None:
    async def look(client: SleeperClient) -> str:
        with pytest.raises(NotFoundError) as nothing:
            await client.get_draft(DRAFT_ID)
        return str(nothing.value)

    with caplog.at_level(logging.INFO, logger="httpx"):
        async with SleeperClient(sleep=_no_wait, backoff_seconds=0) as client:
            with redacting_logs():
                inside = await asyncio.gather(look(client), asyncio.create_task(look(client)))
            hidden = " ".join(caplog.messages)
            caplog.clear()
            after = await look(client)
    assert all(DRAFT_ID not in message for message in inside)
    assert DRAFT_ID not in hidden
    assert "<id>" in hidden
    # Outside the block nothing changed for anybody else: operators still see which
    # draft a failing poll was for.
    assert DRAFT_ID in after
    assert DRAFT_ID in " ".join(caplog.messages)


async def test_a_connection_error_that_quotes_the_url_is_redacted_too(
    caplog: pytest.LogCaptureFixture,
) -> None:
    url = f"{DEFAULT_BASE_URL}/user/{ACCOUNT}"
    with respx.mock() as router, caplog.at_level(logging.WARNING):
        router.get(url).mock(side_effect=httpx.ConnectError(f"cannot reach {url}"))
        async with SleeperClient(sleep=_no_wait, backoff_seconds=0, max_attempts=2) as client:
            with pytest.raises(PlatformUnavailableError) as down:
                await client.get_user(ACCOUNT)
    assert "ConnectError: cannot reach" in str(down.value)
    assert "retry 1/1" in " ".join(caplog.messages)
    assert ACCOUNT not in str(down.value) + " ".join(caplog.messages)


def test_a_log_line_that_cannot_be_formatted_is_left_to_logging() -> None:
    """The filter on httpx's logger must never be the thing that breaks a request."""
    record = logging.LogRecord("httpx", logging.INFO, __file__, 1, "%d requests", ("many",), None)
    assert logging.getLogger("httpx").filters
    assert logging.getLogger("httpx").filter(record)
    assert record.args == ("many",)


async def test_a_parse_error_says_where_but_only_shows_values_for_drafts_and_leagues(
    fake_sleeper: FakeSleeperAPI, sleeper_client: SleeperClient
) -> None:
    fake_sleeper.responses[f"/draft/{DRAFT_ID}/picks"] = [{"player_id": ACCOUNT}, 7]
    with pytest.raises(UnexpectedPayloadError, match="Field required") as plain:
        await sleeper_client.get_draft_picks(DRAFT_ID)
    assert ACCOUNT in str(plain.value)  # pydantic quotes the input

    with redacting_logs(), pytest.raises(UnexpectedPayloadError) as hidden:
        await sleeper_client.get_draft_picks(DRAFT_ID)
    message = str(hidden.value)
    assert message.startswith("could not parse Sleeper picks (5 problems: 0.draft_id missing; ")
    assert "; 0.pick_no missing; " in message
    assert ACCOUNT not in message

    # An account's own data is never quoted, inside the block or not.
    fake_sleeper.responses[f"/user/{ACCOUNT}"] = {"user_id": [ACCOUNT], "display_name": 7}
    fake_sleeper.responses[f"/user/{ACCOUNT}/drafts/nfl/2026"] = {ACCOUNT: 1}
    fake_sleeper.responses[f"/user/{ACCOUNT}/leagues/nfl/2026"] = [{"league_id": [ACCOUNT]}]
    for call, what in (
        (sleeper_client.get_user(ACCOUNT), "user (2 problems: user_id string_type; "),
        (sleeper_client.get_user_drafts(ACCOUNT, "2026"), "user drafts (1 problem: list_type)"),
        (sleeper_client.get_user_leagues(ACCOUNT, "2026"), "user leagues ("),
    ):
        with pytest.raises(UnexpectedPayloadError) as private:
            await call
        assert what in str(private.value)
        assert ACCOUNT not in str(private.value)
        # Not chained either: the cause would print the payload in a traceback.
        assert private.value.__cause__ is None
        assert private.value.__context__ is None


async def test_one_bad_entry_in_a_users_list_can_be_left_out(
    fake_sleeper: FakeSleeperAPI, sleeper_client: SleeperClient
) -> None:
    path = f"/user/{ACCOUNT}/drafts/nfl/2026"
    fake_sleeper.responses[path] = [
        {"draft_id": "11", "status": "complete", "metadata": {"scoring_type": "dynasty_2qb"}},
        {"draft_id": {"not": ACCOUNT}},
        {"draft_id": 12, "metadata": "junk"},
        {"draft_id": "13", "metadata": {"scoring_type": 7, "name": ["x"]}},
        None,
    ]
    # Strict by default: the caller did not say what to do with a bad entry.
    with pytest.raises(UnexpectedPayloadError, match="user drafts"):
        await sleeper_client.get_user_drafts(ACCOUNT, "2026")

    bad: list[UnexpectedPayloadError] = []
    drafts = await sleeper_client.get_user_drafts(ACCOUNT, "2026", on_bad_entry=bad.append)
    assert [d.draft_id for d in drafts] == ["11", "12", "13"]
    labels = [d.metadata.scoring_type if d.metadata else None for d in drafts]
    assert labels == ["dynasty_2qb", None, None]  # junk labels read as "not given"
    assert len(bad) == 2
    assert all("user draft (" in str(error) and ACCOUNT not in str(error) for error in bad)

    # An answer that is not a list at all is still an error.
    fake_sleeper.responses[path] = {"draft_id": "11"}
    with pytest.raises(UnexpectedPayloadError, match="user drafts"):
        await sleeper_client.get_user_drafts(ACCOUNT, "2026", on_bad_entry=bad.append)
    assert len(bad) == 2


# ------------------------------------------------------------------ shared budget


async def _no_wait(_: float) -> None:
    return None


async def test_every_attempt_goes_through_the_limiter(fake_sleeper: FakeSleeperAPI) -> None:
    fake_sleeper.load_scenario("mock_linear")
    fake_sleeper.failures.extend([503, 503])
    limiter = RateLimiter(600, sleep=_no_wait)
    async with SleeperClient(sleep=_no_wait, backoff_seconds=0, limiter=limiter) as client:
        await client.get_draft("1180000000000000202")
        await client.get_draft_picks("1180000000000000202")
    assert limiter.requests == len(fake_sleeper.calls) == 4  # two retries count too


async def test_a_used_up_budget_fails_without_calling_sleeper(
    fake_sleeper: FakeSleeperAPI,
) -> None:
    fake_sleeper.load_scenario("mock_linear")
    limiter = RateLimiter(60, max_wait_seconds=0, monotonic=lambda: 0.0, sleep=_no_wait)
    async with SleeperClient(sleep=_no_wait, backoff_seconds=0, limiter=limiter) as client:
        await client.get_draft("1180000000000000202")
        with pytest.raises(RequestBudgetExceededError, match="too many requests queued"):
            await client.get_draft_picks("1180000000000000202")
    assert len(fake_sleeper.calls) == 1  # refused before anything was sent, and not retried
    assert limiter.refused == 1


async def test_two_clients_can_share_one_budget(fake_sleeper: FakeSleeperAPI) -> None:
    fake_sleeper.load_scenario("mock_linear")
    limiter = RateLimiter(60, max_wait_seconds=0, monotonic=lambda: 0.0, sleep=_no_wait)
    async with (
        SleeperClient(sleep=_no_wait, limiter=limiter) as first,
        SleeperClient(sleep=_no_wait, limiter=limiter) as second,
    ):
        await first.get_draft("1180000000000000202")
        with pytest.raises(PlatformUnavailableError):
            await second.get_draft("1180000000000000202")
    assert len(fake_sleeper.calls) == 1
