"""Sleeper drafts fed by the extension: the source reads Sleeper only to check, the hub
admits fed drafts past the polling limit, and the endpoint takes what Sleeper sends."""

from __future__ import annotations

import copy
from typing import Any

import pytest

from ontheclock.adapters.errors import UnexpectedPayloadError
from ontheclock.adapters.sleeper import SleeperClient, SleeperDraftSource
from tests.conftest import FakeSleeperAPI, load_sleeper
from tests.unit.test_api import LIVE, LIVE_ID, PICKS_PATH, live_api, wait_for
from tests.unit.test_sleeper_source import (
    DRAFT,
    PICKS,
    SCENARIO,
    Change,
    Driver,
    collect,
    picks_made,
    set_picks,
    set_status,
)


@pytest.fixture
def all_picks() -> list[dict[str, Any]]:
    picks: list[dict[str, Any]] = load_sleeper(SCENARIO, "picks")
    return picks


@pytest.fixture
def driver(fake_sleeper: FakeSleeperAPI) -> Driver:
    fake_sleeper.load_scenario(SCENARIO)
    return Driver(fake_sleeper)


def feed(source: SleeperDraftSource, picks: list[Any], draft: Any = None) -> Change:
    def apply(_fake: FakeSleeperAPI) -> None:
        source.accept_feed(picks, draft)

    return apply


def count(driver: Driver, path: str) -> int:
    return driver.fake.calls.count(path)


async def test_a_fed_draft_makes_no_picks_reads_of_its_own(
    driver: Driver, sleeper_client: SleeperClient, all_picks: list[dict[str, Any]]
) -> None:
    driver.fake.responses[PICKS] = all_picks[:10]
    source = driver.source(sleeper_client)
    driver.at(1.0, feed(source, all_picks[:20], None))
    driver.at(10.0, feed(source, all_picks, None))
    driver.at(12.0, set_picks(all_picks), set_status("complete"))
    events = await collect(source)

    assert sorted(picks_made(events)) == list(range(1, 31))
    assert count(driver, PICKS) == 1  # the first read, to check the feed against Sleeper


async def test_without_a_feed_the_source_polls_as_before(
    driver: Driver, sleeper_client: SleeperClient, all_picks: list[dict[str, Any]]
) -> None:
    driver.fake.responses[PICKS] = all_picks[:10]
    driver.at(30, set_picks(all_picks), set_status("complete"))
    source = driver.source(sleeper_client)
    assert source.polling
    await collect(source)
    assert count(driver, PICKS) > 8


async def test_a_feed_that_goes_quiet_hands_back_to_polling(
    driver: Driver, sleeper_client: SleeperClient, all_picks: list[dict[str, Any]]
) -> None:
    driver.fake.responses[PICKS] = all_picks[:10]
    source = driver.source(sleeper_client)
    seen: list[bool] = []
    driver.at(1.0, feed(source, all_picks[:10], None))
    driver.at(2.0, lambda _f: seen.append(source.polling))
    driver.at(40.0, lambda _f: seen.append(source.polling))
    driver.at(60.0, set_picks(all_picks), set_status("complete"))
    events = await collect(source)

    assert seen == [False, True]  # fresh for 30 s, then the source reads for itself
    assert sorted(picks_made(events)) == list(range(1, 31))
    assert count(driver, PICKS) > 3


async def test_the_fed_list_is_checked_against_sleeper_every_so_often(
    driver: Driver, sleeper_client: SleeperClient, all_picks: list[dict[str, Any]]
) -> None:
    driver.fake.responses[PICKS] = all_picks[:10]
    source = driver.source(sleeper_client)
    for at in range(1, 200, 10):  # fed all the time
        driver.at(at, feed(source, all_picks[:10], None))
    reads: list[int] = []
    driver.at(195.0, lambda _f: reads.append(count(driver, PICKS)))
    driver.at(200.0, set_picks(all_picks), set_status("complete"))
    await collect(source)
    # Checks at 0, 60, 120 and 180 while fed, rather than a read every 3 s.
    assert 3 <= reads[0] <= 5


async def test_a_feed_can_add_picks_but_not_change_the_board(
    driver: Driver, sleeper_client: SleeperClient, all_picks: list[dict[str, Any]]
) -> None:
    driver.fake.responses[PICKS] = all_picks[:10]
    source = driver.source(sleeper_client)
    wrong = copy.deepcopy(all_picks[:12])
    wrong[2]["player_id"] = "1"  # contradicts a pick already on the board
    driver.at(1.0, feed(source, wrong, None))
    driver.at(20.0, set_picks(all_picks), set_status("complete"))
    events = await collect(source)

    assert not [e for e in events if type(e).__name__ == "PicksInvalidated"]
    assert picks_made(events).count(3) == 1
    assert count(driver, PICKS) > 1  # it went to Sleeper at once instead


async def test_what_sleeper_does_not_send_is_refused(
    driver: Driver, sleeper_client: SleeperClient, all_picks: list[dict[str, Any]]
) -> None:
    source = driver.source(sleeper_client)
    other = copy.deepcopy(all_picks[:2])
    other[0]["draft_id"] = "1"
    results: list[object] = []

    def feed(payload: list[Any], draft: Any = None) -> Any:
        def apply(_f: FakeSleeperAPI) -> None:
            try:
                results.append(source.accept_feed(payload, draft))
            except UnexpectedPayloadError:
                results.append("refused")

        return apply

    driver.fake.responses[PICKS] = all_picks[:10]
    driver.at(1.0, feed(other), feed([{"pick_no": "x"}]), feed([], {"draft_id": "9"}), feed([]))
    driver.at(5.0, set_picks(all_picks), set_status("complete"))
    await collect(source)
    assert results == ["refused", "refused", "refused", True]


async def test_a_finished_draft_takes_no_feed(
    driver: Driver, sleeper_client: SleeperClient, all_picks: list[dict[str, Any]]
) -> None:
    driver.fake.responses[PICKS] = all_picks
    driver.fake.responses[DRAFT] = driver.fake.responses[DRAFT] | {"status": "complete"}
    source = driver.source(sleeper_client)
    await collect(source)
    assert source.accept_feed(all_picks, None) is False


def test_feeding_through_the_api_lets_more_drafts_run_than_the_server_can_poll(
    fake_sleeper: FakeSleeperAPI,
) -> None:
    fake_sleeper.load_scenario("league_snake_3rr")
    other = "1180000000000000999"
    draft = copy.deepcopy(fake_sleeper.responses[f"/draft/{LIVE_ID}"])
    fake_sleeper.responses[f"/draft/{other}"] = draft | {"draft_id": other, "league_id": None}
    fake_sleeper.responses[f"/draft/{other}/picks"] = []
    picks = copy.deepcopy(fake_sleeper.responses[PICKS_PATH])
    # Room for two drafts in all, one of them read by the server itself.
    with live_api(max_live_drafts=2, sleeper_calls_per_minute=100) as api:
        assert api.get(LIVE).status_code == 200  # polled: takes the one polled place
        refused = api.get(f"/api/v1/sleeper/drafts/{other}/live")
        assert refused.status_code == 503
        assert "reading 1 drafts from the platform" in refused.json()["detail"]
        # The extension says it is feeding that draft: no polled place needed.
        fed = api.post(f"/api/v1/sleeper/drafts/{other}/feed", json={"picks": []})
        assert fed.status_code == 200
        assert api.get(f"/api/v1/sleeper/drafts/{other}/live").status_code == 200
        # And the total still has its limit.
        third = api.post(f"/api/v1/sleeper/drafts/{LIVE_ID}1/feed", json={"picks": picks})
        assert third.status_code in (404, 503)


def test_the_feed_endpoint_checks_what_it_is_given(fake_sleeper: FakeSleeperAPI) -> None:
    fake_sleeper.load_scenario("league_snake_3rr")
    with live_api() as api:
        url = f"/api/v1/sleeper/drafts/{LIVE_ID}/feed"
        assert api.post(url, content=b"nonsense").status_code == 422
        assert api.post(url, json={"picks": [{"pick_no": "x"}]}).status_code == 422
        assert api.post(url, content=b" " * 1_100_000).status_code == 413
        assert api.get("/api/v1/sleeper/drafts/abc/feed").status_code in (404, 405, 422)
        picks = copy.deepcopy(fake_sleeper.responses[PICKS_PATH])
        ok = api.post(url, json={"picks": picks})
        assert ok.status_code == 200
        wait_for(lambda: api.get(LIVE), lambda r: r.status_code == 200)
