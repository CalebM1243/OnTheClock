from __future__ import annotations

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
from ontheclock.adapters.sleeper.client import DEFAULT_BASE_URL, SleeperClient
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
    from ontheclock.adapters.sleeper.client import redact_ids

    assert redact_ids("/user/123456789012/drafts/nfl/2026") == "/user/<id>/drafts/nfl/2026"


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
