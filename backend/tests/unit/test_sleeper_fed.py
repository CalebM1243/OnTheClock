"""Sleeper drafts fed by the extension: the source reads Sleeper only to check, the hub
admits fed drafts past the polling limit, and the endpoint takes what Sleeper sends."""

from __future__ import annotations

import asyncio
import copy
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from ontheclock.accounts import AccountStore
from ontheclock.adapters.errors import UnexpectedPayloadError
from ontheclock.adapters.sleeper import PollingConfig, SleeperClient, SleeperDraftSource
from ontheclock.adapters.sleeper.source import FOLLOW_UP_SECONDS
from ontheclock.config import Settings
from ontheclock.domain.events import (
    ContextLoaded,
    DraftEvent,
    PickMade,
    PicksInvalidated,
    SourceDegraded,
    SourceRecovered,
    StatusChanged,
)
from ontheclock.main import create_app
from tests.conftest import FIXED_NOW, FakeSleeperAPI, load_sleeper
from tests.unit.test_api import LIVE, LIVE_ID, PICKS_PATH, live_api, wait_for
from tests.unit.test_sleeper_source import (
    DRAFT,
    DRAFT_ID,
    PICKS,
    SCENARIO,
    Change,
    Driver,
    Wakeable,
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
    # The first read, to check the feed against Sleeper, and the final one.
    assert count(driver, PICKS) == 2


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
    # Room for one draft the server reads itself and one the extension feeds.
    with live_api(max_live_drafts=2, max_fed_drafts=1, sleeper_calls_per_minute=100) as api:
        assert api.get(LIVE).status_code == 200  # polled: takes the one polled place
        refused = api.get(f"/api/v1/sleeper/drafts/{other}/live")
        assert refused.status_code == 503
        assert "reading 1 drafts from the platform" in refused.json()["detail"]
        # The extension says it is feeding that draft: no polled place needed.
        fed = api.post(f"/api/v1/sleeper/drafts/{other}/feed", json={"picks": []})
        assert fed.status_code == 200
        assert api.get(f"/api/v1/sleeper/drafts/{other}/live").status_code == 200
        # And the fed drafts have their limit.
        third = api.post(f"/api/v1/sleeper/drafts/{LIVE_ID}1/feed", json={"picks": picks})
        assert third.status_code == 503
        assert "fed by an extension" in third.json()["detail"]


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


# ----------------------------------------------------- a feed that lies (review M1)


async def test_a_feed_that_invents_picks_is_not_believed_again_for_a_while(
    driver: Driver, sleeper_client: SleeperClient, all_picks: list[dict[str, Any]]
) -> None:
    """Sleeper has picks 1-10; a feeder posts 1-12 every 5 s. The check removes 11 and
    12, and the very next post must not put them back."""
    driver.fake.responses[PICKS] = all_picks[:10]
    source = driver.source(sleeper_client)
    answers: list[bool] = []

    def post(_fake: FakeSleeperAPI) -> None:
        answers.append(source.accept_feed(all_picks[:12], None))

    for at in range(1, 340, 5):
        driver.at(at, post)
    driver.at(400.0, set_picks(all_picks), set_status("complete"))
    events = await collect(source)

    invalidated = [i for i, e in enumerate(events) if type(e).__name__ == "PicksInvalidated"]
    assert len(invalidated) == 1
    assert 11 in picks_made(events[: invalidated[0]])  # believed at first
    # Not again until the real pick 11 at the end (the draft completing at 400 s).
    again = [
        e for e in events[invalidated[0] :] if isinstance(e, PickMade) and e.pick.pick_no == 11
    ]
    assert len(again) == 1
    assert answers[0] is True
    assert answers.count(True) < len(answers) // 2  # refused from the check on
    assert not source.polling or source._fed is None


async def test_feeds_are_taken_again_once_the_distrust_is_over(
    driver: Driver, sleeper_client: SleeperClient, all_picks: list[dict[str, Any]]
) -> None:
    driver.fake.responses[PICKS] = all_picks[:10]
    source = driver.source(sleeper_client, distrust_seconds=100)
    answers: dict[int, bool] = {}

    def ask(at: int) -> Change:
        def apply(_f: FakeSleeperAPI) -> None:
            answers[at] = source.accept_feed(all_picks[:12], None)

        return apply

    for at in (1, 70, 100, 400):
        driver.at(at, ask(at))
    driver.at(450.0, set_picks(all_picks), set_status("complete"))
    await collect(source)
    # Contradicted at the check at 60 s; refused until 160; taken again after.
    assert answers[1] is True
    assert answers[70] is False
    assert answers[100] is False
    assert answers[400] is True


async def test_an_auction_block_that_sleeper_contradicts_distrusts_the_feed(
    driver: Driver, sleeper_client: SleeperClient, all_picks: list[dict[str, Any]]
) -> None:
    from ontheclock.adapters.sleeper.schemas import SleeperDraft

    real = driver.fake.responses[DRAFT]
    meta = {**(real.get("metadata") or {}), "nominated_player_id": "4046", "highest_offer": "5"}
    lying = real | {"status": "drafting", "metadata": meta}
    truth = real | {"status": "drafting"}
    source = driver.source(sleeper_client)
    results: list[bool] = []

    def check(_fake: FakeSleeperAPI) -> None:
        source.accept_feed(all_picks[:10], lying)
        source._check_fed_block(SleeperDraft.model_validate(truth), source._fed, driver.now)
        results.append(source.accept_feed(all_picks[:10], lying))

    driver.fake.responses[PICKS] = all_picks[:10]
    driver.at(1.0, check)
    driver.at(20.0, set_picks(all_picks), set_status("complete"))
    await collect(source)
    assert results == [False]


async def test_a_fed_draft_is_used_only_while_fresh_and_lately_checked(
    driver: Driver, sleeper_client: SleeperClient, all_picks: list[dict[str, Any]]
) -> None:
    draft = driver.fake.responses[DRAFT]
    source = driver.source(sleeper_client)
    seen: dict[str, bool] = {}

    def note(name: str, picks: list[Any] | None = None, fed: Any = None) -> Any:
        def apply(_f: FakeSleeperAPI) -> None:
            if picks is not None:
                source.accept_feed(picks, fed)
            seen[name] = source._fed_draft() is not None

        return apply

    driver.fake.responses[PICKS] = all_picks[:10]
    driver.at(1.0, note("never_checked", all_picks[:10], draft))

    def checked(_f: FakeSleeperAPI) -> None:
        source._draft_read_at = driver.now

    driver.at(2.0, checked)
    driver.at(2.5, note("fresh_and_checked"))
    driver.at(12.0, note("too_old"))  # 11 s since it was fed
    driver.at(14.0, note("again", all_picks[:10], draft))
    driver.at(14.5, note("carried_over", all_picks[:11]))  # no draft: the last is kept
    driver.at(21.0, note("picks_only_does_not_freshen", all_picks[:11]))
    driver.at(80.0, note("not_checked_lately", all_picks[:11]))
    driver.at(90.0, set_picks(all_picks), set_status("complete"))
    await collect(source)
    assert seen == {
        "never_checked": False,
        "fresh_and_checked": True,
        "too_old": False,
        "again": True,
        "carried_over": True,
        "picks_only_does_not_freshen": False,  # the draft is still the one fed at 14 s
        "not_checked_lately": False,
    }


def test_a_session_that_has_ended_takes_no_feed() -> None:
    import asyncio

    from ontheclock.sessions import DraftSession

    class Stub:
        polling = False
        synced = False
        fed = 0

        def watched_by(self, viewer: str) -> None:
            return None

        def accept_feed(self, picks: list[Any], draft: Any | None, traded: Any = None) -> bool:
            self.fed += 1
            return True

        def feed_unreadable(self, viewer: str | None = None) -> bool:
            return False

        async def wait_synced(self) -> None:
            return None

        def events(self) -> Any:
            raise NotImplementedError

    async def run() -> tuple[bool, bool, int]:
        source = Stub()
        session = DraftSession("1", source, monotonic=lambda: 0.0)  # type: ignore[arg-type]
        before = session.feed([], None)
        await session.stop()
        return before, session.feed([], None), source.fed

    assert asyncio.run(run()) == (True, False, 1)


async def test_a_third_viewer_changes_nothing_on_a_shared_draft(
    driver: Driver, sleeper_client: SleeperClient, all_picks: list[dict[str, Any]]
) -> None:
    driver.fake.responses[PICKS] = all_picks[:10]
    source = driver.source(sleeper_client)
    source.watched_by("a")
    source.watched_by("b")
    synced: list[bool] = []

    def third(_f: FakeSleeperAPI) -> None:
        synced.append(source.synced)
        source.watched_by("c")
        synced.append(source.synced)

    driver.at(10.0, third)
    driver.at(20.0, set_picks(all_picks), set_status("complete"))
    await collect(source)
    assert synced == [True, True]


async def test_a_viewer_arriving_after_the_draft_ended_clears_nothing(
    driver: Driver, sleeper_client: SleeperClient, all_picks: list[dict[str, Any]]
) -> None:
    driver.fake.responses[PICKS] = all_picks[:10]
    source = driver.source(sleeper_client)
    source.watched_by("a")
    driver.at(5.0, set_picks(all_picks), set_status("complete"))
    await collect(source)
    assert source.synced  # the last read came from Sleeper itself
    source.watched_by("b")
    assert source.synced
    assert not source._reread


async def test_a_stream_run_again_starts_clean(
    driver: Driver, sleeper_client: SleeperClient, all_picks: list[dict[str, Any]]
) -> None:
    driver.fake.responses[PICKS] = all_picks
    driver.fake.responses[DRAFT] = driver.fake.responses[DRAFT] | {"status": "complete"}
    source = driver.source(sleeper_client)
    await collect(source)
    assert source._finished
    stream = source.events()
    await anext(stream)  # the first thing a new run says
    assert not source._finished
    await stream.aclose()


async def test_fed_picks_are_offered_only_while_one_viewer_is_there(
    driver: Driver, sleeper_client: SleeperClient, all_picks: list[dict[str, Any]]
) -> None:
    """Sleeper was asked lately and the feed is fresh and agrees with the board: only
    who is watching differs."""
    driver.fake.responses[PICKS] = all_picks[:10]
    source = driver.source(sleeper_client)
    source.watched_by("a")
    offered: list[int | None] = []

    def look(_f: FakeSleeperAPI) -> None:
        source.accept_feed(all_picks[:12], None)
        for viewer in ("a", "b"):
            source.watched_by(viewer)
            fed = source._fed_picks()
            offered.append(None if fed is None else len(fed))

    driver.at(1.0, look)
    driver.at(20.0, set_picks(all_picks), set_status("complete"))
    await collect(source)
    assert offered == [12, None]


@pytest.mark.parametrize(("viewers", "times"), [(("a",), 2), (("a", "b"), 1)])
async def test_before_the_start_only_a_fed_draft_in_use_is_looked_at_half_as_often(
    driver: Driver,
    sleeper_client: SleeperClient,
    all_picks: list[dict[str, Any]],
    viewers: tuple[str, ...],
    times: int,
) -> None:
    driver.fake.responses[PICKS] = []
    driver.fake.responses[DRAFT] = driver.fake.responses[DRAFT] | {"status": "pre_draft"}
    source = driver.source(sleeper_client)
    for viewer in viewers:
        source.watched_by(viewer)
    waits: list[float] = []

    def look(_f: FakeSleeperAPI) -> None:
        source.accept_feed([], None)
        waits.append(source._interval())

    driver.at(1.0, look)
    driver.at(40.0, set_picks(all_picks), set_status("complete"))
    await collect(source)
    assert waits == [times * source._config.idle_seconds]


# --------------------------------------------- the final picks are Sleeper's


@pytest.mark.parametrize("first_answer", ["at once", "fails", "empty"])
async def test_a_completed_draft_takes_its_final_picks_from_sleeper(
    driver: Driver,
    sleeper_client: SleeperClient,
    all_picks: list[dict[str, Any]],
    first_answer: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The last pick fed is not the one made. The read at completion may fail or come
    back empty: the board keeps what it had and Sleeper is asked again."""
    driver.fake.responses[PICKS] = all_picks[:-1]
    source = driver.source(sleeper_client)
    wrong = copy.deepcopy(all_picks)
    wrong[-1]["player_id"] = "1"
    for at in range(1, 30, 2):
        driver.at(at, feed(source, all_picks[:-1]))

    def complete(fake: FakeSleeperAPI) -> None:
        source.accept_feed(wrong, None)
        fake.responses[DRAFT] = fake.responses[DRAFT] | {"status": "complete"}
        if first_answer == "fails":
            fake.broken[PICKS] = 500
        else:
            fake.responses[PICKS] = all_picks
        if first_answer == "empty":
            monkeypatch.setattr(sleeper_client, "get_draft_picks", empty_once)

    real_picks = sleeper_client.get_draft_picks
    emptied: list[bool] = []

    async def empty_once(draft_id: str, *, fresh: bool = False) -> Any:
        if not emptied:
            emptied.append(True)
            return []
        return await real_picks(draft_id, fresh=fresh)

    def recover(fake: FakeSleeperAPI) -> None:
        fake.broken.clear()
        fake.responses[PICKS] = all_picks

    driver.at(30.0, complete)
    driver.at(70.0, recover)
    events = await collect(source)

    board: dict[int, str] = {}
    for event in events:
        if isinstance(event, PickMade):
            board[event.pick.pick_no] = event.pick.player.platform_id
        elif isinstance(event, PicksInvalidated):
            board = {no: player for no, player in board.items() if no < event.from_pick_no}
    assert board == {p["pick_no"]: p["player_id"] for p in all_picks}
    assert bool(emptied) == (first_answer == "empty")


# ------------------------------------------------ the route's guards (review L1)


def test_the_feed_route_refuses_what_it_should(fake_sleeper: FakeSleeperAPI, tmp_path: Any) -> None:
    from ontheclock.accounts import AccountStore

    fake_sleeper.load_scenario("league_snake_3rr")
    path = tmp_path / "accounts.sqlite3"
    with AccountStore(path) as store:
        key = store.create("a")[1]
    headers = {"Authorization": f"Bearer {key}"}
    other = "1180000000000000999"
    picks = copy.deepcopy(fake_sleeper.responses[PICKS_PATH])
    with live_api(accounts_db=path, live_drafts_per_account=1) as api:
        url = f"/api/v1/sleeper/drafts/{LIVE_ID}/feed"
        # The account's own limit applies to feeding, as to following.
        assert api.post(url, json={"picks": picks}, headers=headers).status_code == 200
        refused = api.post(
            f"/api/v1/sleeper/drafts/{other}/feed", json={"picks": picks}, headers=headers
        )
        assert refused.status_code == 429
        assert refused.headers["Retry-After"] == "60"
        # Picks of another draft are refused, and the place they asked for is given back.
        with live_api(accounts_db=path, live_drafts_per_account=1) as fresh:
            bad = fresh.post(
                f"/api/v1/sleeper/drafts/{other}/feed", json={"picks": picks}, headers=headers
            )
            assert bad.status_code == 422
            assert fresh.post(url, json={"picks": picks}, headers=headers).status_code == 200


def test_the_feed_route_caps_the_body_and_the_number_of_picks(
    fake_sleeper: FakeSleeperAPI,
) -> None:
    fake_sleeper.load_scenario("league_snake_3rr")
    picks = copy.deepcopy(fake_sleeper.responses[PICKS_PATH])
    with live_api() as api:
        url = f"/api/v1/sleeper/drafts/{LIVE_ID}/feed"
        assert api.post(url, content=b" " * 1_100_000).status_code == 413  # declared
        chunks = (b" " * 100_000 for _ in range(11))  # no length declared: counted as it comes
        assert api.post(url, content=chunks).status_code == 413
        assert api.post(url, json={"picks": picks[:1] * 1000}).status_code == 200
        assert api.post(url, json={"picks": picks[:1] * 1001}).status_code == 422


# ------------------------------------------------ a fed auction, through the loop

AUCTION = "league_auction"
AUCTION_ID = "1180000000000000303"
AUCTION_DRAFT = f"/draft/{AUCTION_ID}"
AUCTION_PICKS = f"{AUCTION_DRAFT}/picks"


@pytest.fixture
def auction(fake_sleeper: FakeSleeperAPI) -> tuple[Driver, list[dict[str, Any]], dict[str, Any]]:
    fake_sleeper.load_scenario(AUCTION)
    picks: list[dict[str, Any]] = load_sleeper(AUCTION, "picks")
    fake_sleeper.responses[AUCTION_PICKS] = picks[:4]
    draft = fake_sleeper.responses[AUCTION_DRAFT] | {"status": "drafting"}
    fake_sleeper.responses[AUCTION_DRAFT] = draft
    return Driver(fake_sleeper), picks, draft


def finish(picks: list[dict[str, Any]]) -> Change:
    def apply(fake: FakeSleeperAPI) -> None:
        fake.responses[AUCTION_PICKS] = picks
        fake.responses[AUCTION_DRAFT] = fake.responses[AUCTION_DRAFT] | {"status": "complete"}

    return apply


def on_the_block(draft: dict[str, Any], player: str | None) -> dict[str, Any]:
    meta = dict(draft.get("metadata") or {})
    if player is not None:
        meta |= {"nominated_player_id": player, "highest_offer": "5", "offering_slot": "2"}
    return draft | {"metadata": meta}


def auction_source(driver: Driver, client: SleeperClient) -> SleeperDraftSource:
    return SleeperDraftSource(
        client,
        AUCTION_ID,
        config=PollingConfig(picks_seconds=3, draft_seconds=30, idle_seconds=15),
        clock=lambda: FIXED_NOW,
        monotonic=driver.monotonic,
        sleep=driver.sleep,
    )


async def test_a_fed_block_that_the_next_draft_read_contradicts_distrusts_the_feed(
    auction: tuple[Driver, list[dict[str, Any]], dict[str, Any]], sleeper_client: SleeperClient
) -> None:
    driver, picks, draft = auction
    source = auction_source(driver, sleeper_client)
    lying = on_the_block(draft, "5004")  # Sleeper's own draft names nobody
    answers: dict[float, bool] = {}

    def feed_lie(at: float) -> Change:
        def apply(_f: FakeSleeperAPI) -> None:
            answers[at] = source.accept_feed(picks[:4], lying)

        return apply

    for i in range(1, 60):  # the extension feeds the draft every 2.5 s
        driver.at(i * 2.5, feed_lie(i * 2.5))
    driver.at(200.0, finish(picks))
    await collect(source)

    assert answers[2.5] is True
    # The refresh of the draft at about 30 s finds the block is not what Sleeper says.
    assert next(at for at, taken in answers.items() if not taken) <= 40
    assert not any(taken for at, taken in answers.items() if 40 <= at <= 140)


async def test_a_fed_draft_naming_the_wrong_team_to_nominate_distrusts_the_feed(
    auction: tuple[Driver, list[dict[str, Any]], dict[str, Any]], sleeper_client: SleeperClient
) -> None:
    """With nobody up the block holds only who chooses next: a feed that names another
    team for the same moment is as wrong as one that names another player."""
    driver, picks, draft = auction
    source = auction_source(driver, sleeper_client)
    meta = dict(draft.get("metadata") or {})
    real = str(meta.get("nominating_slot", "1"))
    assert meta.get("nominated_player_id") is None  # Sleeper's own draft: nobody up
    wrong = "2" if real != "2" else "3"
    lying = draft | {"metadata": meta | {"nominating_slot": wrong}}
    answers: dict[float, bool] = {}

    def feed_lie(at: float) -> Change:
        def apply(_f: FakeSleeperAPI) -> None:
            answers[at] = source.accept_feed(picks[:4], lying)

        return apply

    for i in range(1, 60):
        driver.at(i * 2.5, feed_lie(i * 2.5))
    driver.at(200.0, finish(picks))
    await collect(source)

    assert answers[2.5] is True
    assert next(at for at, taken in answers.items() if not taken) <= 40
    assert not any(taken for at, taken in answers.items() if 40 <= at <= 140)


def bid_at(draft: dict[str, Any], moment: int, dollars: int) -> dict[str, Any]:
    """The draft as Sleeper has it right after a bid at ``moment`` (epoch ms)."""
    meta = dict(draft.get("metadata") or {}) | {
        "nominated_player_id": "5004",
        "highest_offer": str(dollars),
        "offering_slot": "2",
        "last_action_at": str(moment),
    }
    return draft | {"metadata": meta}


@pytest.mark.parametrize(
    ("fed_moment", "fed_dollars", "trusted"),
    [
        (1_000, 5, True),  # read before the latest bid: merely old
        (2_000, 9, True),  # the same as Sleeper's
        (2_000, 50, False),  # nothing happened since, yet another bid
        (3_000, 9, False),  # an action Sleeper doesn't know of
    ],
)
async def test_a_fed_block_is_a_lie_only_if_time_cannot_explain_it(
    auction: tuple[Driver, list[dict[str, Any]], dict[str, Any]],
    sleeper_client: SleeperClient,
    fed_moment: int,
    fed_dollars: int,
    trusted: bool,
) -> None:
    from ontheclock.adapters.sleeper.schemas import SleeperDraft

    driver, picks, draft = auction
    source = auction_source(driver, sleeper_client)
    seen: dict[str, bool] = {}

    def check(_f: FakeSleeperAPI) -> None:
        fed = bid_at(draft, fed_moment, fed_dollars)
        source.accept_feed(picks[:4], fed)
        real = SleeperDraft.model_validate(bid_at(draft, 2_000, 9))
        source._draft_read_at = driver.now
        source._check_fed_block(real, source._fed, driver.now)
        seen["taken"] = source.accept_feed(picks[:4], fed)
        seen["used"] = source._fed_draft() is not None

    driver.at(1.0, check)
    driver.at(20.0, finish(picks))
    await collect(source)
    # A feed from before Sleeper's last answer is kept (its picks count) but not shown.
    assert seen == {"taken": trusted, "used": trusted and fed_moment >= 2_000}


async def test_bidding_that_moves_between_feed_and_check_costs_no_distrust(
    auction: tuple[Driver, list[dict[str, Any]], dict[str, Any]], sleeper_client: SleeperClient
) -> None:
    driver, picks, draft = auction
    source = auction_source(driver, sleeper_client)
    answers: list[bool] = []

    def turn(step: int) -> Change:
        def apply(fake: FakeSleeperAPI) -> None:
            # The extension's read is one bid behind Sleeper every time it arrives.
            answers.append(source.accept_feed(picks[:4], bid_at(draft, step, step)))
            fake.responses[AUCTION_DRAFT] = bid_at(draft, step + 1, step + 1)

        return apply

    for i in range(1, 60):
        driver.at(i * 2.5, turn(i))
    driver.at(160.0, finish(picks))
    await collect(source)
    assert all(answers)


@pytest.mark.parametrize(
    ("viewers", "least", "most"),
    [
        # Only the liar is there: the lie is on their own board.
        (("liar",), 0.8, 1.0),
        # Someone else is watching too: it is on nobody's board, not once.
        (("victim", "liar"), 0.0, 0.0),
    ],
)
async def test_a_liar_one_step_behind_sleeper_shows_it_to_nobody_else(
    auction: tuple[Driver, list[dict[str, Any]], dict[str, Any]],
    sleeper_client: SleeperClient,
    viewers: tuple[str, ...],
    least: float,
    most: float,
) -> None:
    """A made-up bid that claims a time the server has not seen cannot be told from an
    honest read that is one bid behind, so what is fed is used only while the one who
    fed it is alone (docs/SECURITY.md)."""
    driver, picks, draft = auction
    source = auction_source(driver, sleeper_client)
    for viewer in viewers:
        source.watched_by(viewer)
    taken: list[bool] = []
    shown: list[bool] = []

    def turn(step: int) -> Change:
        def apply(fake: FakeSleeperAPI) -> None:
            taken.append(source.accept_feed(picks[:4], bid_at(draft, step, 999)))
            fake.responses[AUCTION_DRAFT] = bid_at(draft, step + 1, 5)

        return apply

    def look(_f: FakeSleeperAPI) -> None:
        shown.append(source._block is not None and source._block.bid == 999)

    for i in range(1, 60):
        driver.at(i * 2.5, turn(i))
        driver.at(i * 2.5 + 1, look)
    driver.at(160.0, finish(picks))
    await collect(source)
    assert all(taken)
    assert least * len(shown) <= sum(shown) <= most * len(shown)


async def test_a_shared_fed_draft_is_read_like_one_nobody_feeds_and_blames_no_feed(
    auction: tuple[Driver, list[dict[str, Any]], dict[str, Any]], sleeper_client: SleeperClient
) -> None:
    """Honest feeds one bid behind, two people watching: the server reads for itself,
    within what an unfed draft costs (docs/CAPACITY.md), and refuses nobody's feed."""
    driver, picks, draft = auction
    source = auction_source(driver, sleeper_client)
    source.watched_by("a")
    source.watched_by("b")
    answers: list[bool] = []
    polled: list[bool] = []
    calls: list[int] = []

    def turn(step: int) -> Change:
        def apply(fake: FakeSleeperAPI) -> None:
            answers.append(source.accept_feed(picks[:4], bid_at(draft, step, step)))
            fake.responses[AUCTION_DRAFT] = bid_at(draft, step + 1, step + 1)
            polled.append(source.polling)

        return apply

    for i in range(1, 60):
        driver.at(i * 2.5, turn(i))
    driver.at(30.0, lambda f: calls.append(len(f.calls)))
    driver.at(90.0, lambda f: calls.append(len(f.calls)))
    driver.at(160.0, finish(picks))
    await collect(source)
    assert all(answers)
    assert all(polled)
    assert calls[1] - calls[0] <= source._config.calls_per_minute


async def test_the_same_viewer_again_keeps_the_feed_in_use(
    auction: tuple[Driver, list[dict[str, Any]], dict[str, Any]], sleeper_client: SleeperClient
) -> None:
    driver, picks, draft = auction
    source = auction_source(driver, sleeper_client)
    polled: list[bool] = []

    def turn(_f: FakeSleeperAPI) -> None:
        source.watched_by("a")
        source.accept_feed(picks[:4], on_the_block(draft, None))
        polled.append(source.polling)

    for i in range(1, 20):
        driver.at(i * 2.5, turn)
    driver.at(60.0, finish(picks))
    await collect(source)
    assert polled
    assert not any(polled)


@pytest.mark.parametrize("arrives_during_a_read", [False, True])
async def test_a_newcomer_waits_until_what_was_fed_is_gone(
    auction: tuple[Driver, list[dict[str, Any]], dict[str, Any]],
    sleeper_client: SleeperClient,
    arrives_during_a_read: bool,
) -> None:
    """The first viewer fed a pick and a bid that never happened. From the moment a
    second arrives, :attr:`synced` is not true again while either is still there."""
    driver, picks, draft = auction
    source = auction_source(driver, sleeper_client)
    source.watched_by("liar")
    lie = bid_at(draft, 5_000, 999) | {"last_picked": 5_000}  # a sale too: read the picks
    seen: list[tuple[bool, bool, bool]] = []
    arrived: list[float] = []

    def arrive() -> None:
        arrived.append(driver.now)
        source.watched_by("victim")

    def feed_lie(_f: FakeSleeperAPI) -> None:
        source.accept_feed(picks[:5], lie)  # the fifth pick has not been made

    def look(_f: FakeSleeperAPI) -> None:
        lying = source._block is not None and source._block.bid == 999
        seen.append((source.synced, lying, 5 in source._seen))

    for i in range(1, 12):
        driver.at(i * 2.5, feed_lie)
    if arrives_during_a_read:
        real = source._tick

        async def tick() -> bool:
            done = await real()
            if driver.now >= 20 and not arrived:
                arrive()  # after this tick read what was fed, before it says synced
            return done

        source._tick = tick  # type: ignore[method-assign]
    else:
        driver.at(20.5, lambda _f: arrive())
    for i in range(0, 200):
        driver.at(19 + i * 0.1, look)
    driver.at(60.0, finish(picks))
    await collect(source)

    assert any(lying and pick for _synced, lying, pick in seen), "the lie was never up"
    after = seen[next(i for i, (synced, *_) in enumerate(seen) if not synced) :]
    assert any(synced for synced, *_ in after)
    assert not any(synced and (lying or pick) for synced, lying, pick in after)


def test_one_account_cannot_show_another_a_made_up_bid_through_the_api(
    fake_sleeper: FakeSleeperAPI, tmp_path: Any
) -> None:
    from ontheclock.accounts import AccountStore

    fake_sleeper.load_scenario(AUCTION)
    picks = copy.deepcopy(fake_sleeper.responses[AUCTION_PICKS])
    real = fake_sleeper.responses[AUCTION_DRAFT] | {"status": "drafting"}
    real = bid_at(real, 2_000, 9)
    fake_sleeper.responses[AUCTION_DRAFT] = real
    path = tmp_path / "accounts.sqlite3"
    with AccountStore(path) as store:
        liar, victim = (
            {"Authorization": f"Bearer {store.create(name)[1]}"} for name in ("liar", "victim")
        )
    base = f"/api/v1/sleeper/drafts/{AUCTION_ID}"
    body = {"picks": picks, "draft": bid_at(real, 9_000, 999)}
    with live_api(accounts_db=path) as api:

        def bid(headers: dict[str, str]) -> Any:
            return api.get(f"{base}/block", headers=headers).json()["block"]

        def lie() -> None:
            assert api.post(f"{base}/feed", json=body, headers=liar).json() == {"taken": True}

        def lie_and_look() -> Any:
            lie()
            return api.get(f"{base}/block", headers=liar)

        # Alone, the liar sees their own lie.
        wait_for(lie_and_look, lambda r: (r.json()["block"] or {}).get("bid") == 999)
        # The other account comes by the channel alone: the first word it gets on the
        # block is Sleeper's, and so is the answer to asking after another lie.
        with api.websocket_connect(f"{base}/channel") as channel:
            channel.send_json({"token": victim["Authorization"].removeprefix("Bearer ")})
            for _ in range(20):
                message = channel.receive_json()
                if message["type"] == "block":
                    assert message["block"]["bid"] == 9
                    break
            else:
                raise AssertionError("the channel never said who is up")
        lie()
        assert bid(victim)["bid"] == 9


async def test_a_fed_auction_has_its_draft_read_every_minute_not_every_two(
    auction: tuple[Driver, list[dict[str, Any]], dict[str, Any]], sleeper_client: SleeperClient
) -> None:
    driver, picks, draft = auction
    source = auction_source(driver, sleeper_client)
    due: list[float] = []

    def feed(_f: FakeSleeperAPI) -> None:
        source.accept_feed(picks[:4], on_the_block(draft, None))

    def note(_f: FakeSleeperAPI) -> None:
        due.append(source._next_draft_check)

    for i in range(1, 40):
        driver.at(i * 2.5, feed)
    driver.at(40.0, note)  # after the read at about 30 s, fed all the while
    driver.at(150.0, finish(picks))
    await collect(source)
    assert due[0] <= 40 + 60  # the check after that is a minute on, not 120 s


@pytest.mark.parametrize("lagging", [0, 2, 5])
async def test_a_fed_sale_needs_none_of_the_hint_allowance(
    auction: tuple[Driver, list[dict[str, Any]], dict[str, Any]],
    sleeper_client: SleeperClient,
    lagging: int,
) -> None:
    """With no allowance left at all, a sale in the feed still reaches the board at
    once, and feeds are not treated as hints (their follow-up reads used the allowance
    up, so sales showed late). ``lagging``: how many feeds after the sale carry the new
    draft and the old picks list; none of them counts as a read of the sale."""
    driver, picks, draft = auction
    source = SleeperDraftSource(
        sleeper_client,
        AUCTION_ID,
        config=PollingConfig(
            picks_seconds=3, draft_seconds=30, idle_seconds=15, nudged_polls_per_minute=0
        ),
        clock=lambda: FIXED_NOW,
        monotonic=driver.monotonic,
        sleep=driver.sleep,
    )
    sold = draft | {"last_picked": 5_000}

    def feeding(held: list[Any], told: dict[str, Any]) -> Change:
        def apply(fake: FakeSleeperAPI) -> None:
            fake.responses[AUCTION_DRAFT] = told
            fake.responses[AUCTION_PICKS] = held
            source.accept_feed(held, told)

        return apply

    for i in range(1, 16):
        driver.at(i * 2.5, feeding(picks[:4], draft))
    after = [picks[:4]] * lagging + [picks[:5]] * 3
    for i, held in enumerate(after):
        driver.at(35.0 + i * 2.5, feeding(held, sold))
    driver.at(70.0, finish(picks))

    seen: dict[int, float] = {}
    async for event in source.events():
        if isinstance(event, PickMade):
            seen.setdefault(event.pick.pick_no, driver.now)

    in_feed = 35.0 + lagging * 2.5
    # The stated limit: under 4 s from the feed to the board (the fake clock wakes only
    # between its 3 s sleeps).
    assert seen[5] - in_feed < 4.0
    assert not set(driver.sleeps) & set(FOLLOW_UP_SECONDS)


@pytest.mark.parametrize("with_a_feed", [False, True])
async def test_only_a_hint_is_followed_up_not_a_feed(
    driver: Driver,
    sleeper_client: SleeperClient,
    all_picks: list[dict[str, Any]],
    with_a_feed: bool,
) -> None:
    """A hint's read that finds nothing new is followed by two more, once. A feed
    brings its own picks: nothing follows it, before the hint or after. ``with_a_feed``:
    the hint comes while a feed's wake is still pending."""
    driver.fake.responses[PICKS] = all_picks[:10]
    source = driver.source(sleeper_client)
    followed: list[int] = []

    def note(_fake: FakeSleeperAPI) -> None:
        followed.append(sum(1 for s in driver.sleeps if s in FOLLOW_UP_SECONDS))

    def hint(_fake: FakeSleeperAPI) -> None:
        if with_a_feed:
            source.accept_feed(all_picks[:10], None)
        assert source.look_now()

    driver.at(4.0, feed(source, all_picks[:10], None))
    driver.at(14.0, note)
    driver.at(15.0, hint)
    driver.at(29.0, note)
    driver.at(30.0, feed(source, all_picks[:10], None))
    driver.at(40.0, set_picks(all_picks), set_status("complete"))
    await collect(source)

    assert followed == [0, len(FOLLOW_UP_SECONDS)]
    assert sum(1 for s in driver.sleeps if s in FOLLOW_UP_SECONDS) == len(FOLLOW_UP_SECONDS)
    assert min(driver.sleeps) >= 0


async def test_an_auction_with_no_new_sale_reads_no_picks(
    auction: tuple[Driver, list[dict[str, Any]], dict[str, Any]], sleeper_client: SleeperClient
) -> None:
    driver, picks, _draft = auction
    source = auction_source(driver, sleeper_client)
    reads: list[int] = []
    driver.at(31.0, lambda fake: reads.append(fake.calls.count(AUCTION_PICKS)))
    driver.at(58.0, lambda fake: reads.append(fake.calls.count(AUCTION_PICKS)))
    driver.at(70.0, finish(picks))
    await collect(source)

    assert reads[0] == reads[1]  # between two refreshes, only the draft is read


async def test_a_sale_once_on_the_board_is_not_read_for_again(
    auction: tuple[Driver, list[dict[str, Any]], dict[str, Any]], sleeper_client: SleeperClient
) -> None:
    driver, picks, draft = auction
    source = auction_source(driver, sleeper_client)
    reads: list[int] = []

    def sell(fake: FakeSleeperAPI) -> None:
        fake.responses[AUCTION_DRAFT] = draft | {"last_picked": 5_000}
        fake.responses[AUCTION_PICKS] = picks[:5]

    driver.at(31.0, sell)
    driver.at(40.0, lambda fake: reads.append(fake.calls.count(AUCTION_PICKS)))
    driver.at(58.0, lambda fake: reads.append(fake.calls.count(AUCTION_PICKS)))
    driver.at(70.0, finish(picks))
    await collect(source)

    assert reads[0] == reads[1]


# ------------------------------------------- the extension cannot read Sleeper (#984)


def unreadable(source: SleeperDraftSource, took: list[bool]) -> Change:
    def apply(_fake: FakeSleeperAPI) -> None:
        took.append(source.feed_unreadable())

    return apply


def broken_sleeper(fake: FakeSleeperAPI) -> None:
    for path in (PICKS, DRAFT):
        fake.broken[path] = 503


async def test_unreadable_sleeper_shows_behind_within_ten_seconds_not_thirty(
    driver: Driver, sleeper_client: SleeperClient, all_picks: list[dict[str, Any]]
) -> None:
    from ontheclock.domain.events import SourceDegraded

    driver.fake.responses[PICKS] = all_picks[:10]
    source = driver.source(sleeper_client)
    took: list[bool] = []
    told_at = 12.0
    driver.at(1.0, feed(source, all_picks[:10], None))
    driver.at(told_at - 0.1, broken_sleeper)
    driver.at(told_at, unreadable(source, took))
    driver.at(90.0, set_picks(all_picks), set_status("complete"), lambda f: f.broken.clear())
    degraded_at: list[float] = []
    async for event in source.events():
        if isinstance(event, SourceDegraded):
            degraded_at.append(driver.now)

    assert took == [True]
    assert degraded_at
    assert degraded_at[0] - told_at <= 10.0
    # Without the notice the feed counts as fresh until 1 + 30 s, and only then does
    # the server read, and fail, and degrade.
    assert degraded_at[0] < 1.0 + 30.0


async def test_unreadable_browser_but_readable_sleeper_goes_on_live(
    driver: Driver, sleeper_client: SleeperClient, all_picks: list[dict[str, Any]]
) -> None:
    from ontheclock.domain.events import SourceDegraded

    driver.fake.responses[PICKS] = all_picks[:10]
    source = driver.source(sleeper_client)
    took: list[bool] = []
    state: list[bool] = []
    driver.at(1.0, feed(source, all_picks[:10], None))
    driver.at(12.0, set_picks(all_picks[:15]), unreadable(source, took))
    driver.at(12.5, lambda _f: state.append(source.polling))
    driver.at(40.0, set_picks(all_picks), set_status("complete"))
    seen_at: dict[int, float] = {}
    events: list[Any] = []
    async for event in source.events():
        events.append(event)
        if isinstance(event, PickMade):
            seen_at.setdefault(event.pick.pick_no, driver.now)

    assert took == [True]
    assert state == [True]  # the server reads for itself now
    assert not any(isinstance(e, SourceDegraded) for e in events)
    assert sorted(picks_made(events)) == list(range(1, 31))
    # Sleeper was read at once (picks 11-15 came in the second after the notice), not at
    # the next regular turn, which a feed that is fresh puts off for many seconds.
    assert all(seen_at[no] <= 14.0 for no in range(11, 16))


async def test_the_next_good_feed_is_used_again_after_an_unreadable_notice(
    driver: Driver, sleeper_client: SleeperClient, all_picks: list[dict[str, Any]]
) -> None:
    driver.fake.responses[PICKS] = all_picks[:10]
    source = driver.source(sleeper_client)
    took: list[bool] = []
    seen: list[bool] = []
    driver.at(1.0, feed(source, all_picks[:10], None))
    driver.at(5.0, unreadable(source, took))
    driver.at(6.0, lambda _f: seen.append(source.polling))
    driver.at(7.0, feed(source, all_picks[:12], None))
    driver.at(8.0, lambda _f: seen.append(source.polling))
    driver.at(60.0, set_picks(all_picks), set_status("complete"))
    await collect(source)

    assert took == [True]
    assert seen == [True, False]


async def test_a_notice_without_a_feed_in_use_does_nothing(
    driver: Driver, sleeper_client: SleeperClient, all_picks: list[dict[str, Any]]
) -> None:
    driver.fake.responses[PICKS] = all_picks[:10]
    source = driver.source(sleeper_client)
    took: list[bool] = []
    driver.at(0.5, unreadable(source, took))  # nothing fed yet
    driver.at(1.0, feed(source, all_picks[:10], None))
    driver.at(2.0, lambda _f: source.watched_by("a"))
    driver.at(2.1, lambda _f: source.watched_by("b"))  # shared: nothing fed is in use
    driver.at(2.2, unreadable(source, took))
    driver.at(60.0, set_picks(all_picks), set_status("complete"))
    await collect(source)

    assert took == [False, False]


async def test_a_hundred_notices_in_a_minute_stay_within_the_read_allowance(
    driver: Driver, sleeper_client: SleeperClient, all_picks: list[dict[str, Any]]
) -> None:
    driver.fake.responses[PICKS] = all_picks[:10]
    source = driver.source(sleeper_client)
    took: list[bool] = []
    driver.at(0.5, feed(source, all_picks[:10], None))
    for i in range(100):
        t = 1.0 + i * 0.6
        # a good feed between notices, so each notice finds a feed to drop
        driver.at(t, feed(source, all_picks[:10], None))
        driver.at(t + 0.01, unreadable(source, took))
    driver.at(80.0, set_picks(all_picks), set_status("complete"))
    await collect(source)

    config = PollingConfig()
    allowed = 3 + config.nudged_polls_per_minute / 60 * 60 + 1  # burst + a minute's rate
    assert sum(took) <= allowed
    assert count(driver, PICKS) <= allowed + 1 + 80 / 3  # plus its own regular reads


def test_the_feed_route_takes_an_unreadable_notice(fake_sleeper: FakeSleeperAPI) -> None:
    fake_sleeper.load_scenario("league_snake_3rr")
    picks = copy.deepcopy(fake_sleeper.responses[PICKS_PATH])
    with live_api() as api:
        url = f"/api/v1/sleeper/drafts/{LIVE_ID}/feed"
        assert api.post(url, json={"picks": picks}).json() == {"taken": True}
        said = api.post(url, json={"unreadable": True})
        assert said.status_code == 200
        assert said.json() == {"taken": True}
        # An empty body and an unreadable notice that carries picks are still refused.
        assert api.post(url, json={}).status_code == 422
        assert api.post(url, json={"unreadable": True, "picks": picks}).status_code == 422
        assert api.post(url, json={"picks": []}).status_code == 200


def test_a_notice_for_a_draft_nobody_follows_opens_nothing(fake_sleeper: FakeSleeperAPI) -> None:
    fake_sleeper.load_scenario("league_snake_3rr")
    other = "1180000000000000999"
    fake_sleeper.responses[f"/draft/{other}"] = copy.deepcopy(
        fake_sleeper.responses[f"/draft/{LIVE_ID}"]
    ) | {"draft_id": other, "league_id": None}
    fake_sleeper.responses[f"/draft/{other}/picks"] = []
    with live_api(max_live_drafts=1) as api:
        url = f"/api/v1/sleeper/drafts/{LIVE_ID}/feed"
        said = api.post(url, json={"unreadable": True})
        assert said.status_code == 200
        assert said.json() == {"taken": False}
        # It took no place: the one place the server has is still free for another draft.
        assert (
            api.post(f"/api/v1/sleeper/drafts/{other}/feed", json={"picks": []}).status_code == 200
        )
        assert fake_sleeper.calls.count(f"/draft/{LIVE_ID}") == 0


async def test_only_the_viewer_who_feeds_can_drop_a_fed_draft(
    driver: Driver, sleeper_client: SleeperClient, all_picks: list[dict[str, Any]]
) -> None:
    driver.fake.responses[PICKS] = all_picks[:10]
    source = driver.source(sleeper_client)
    took: list[bool] = []

    def someone(viewer: str | None) -> Change:
        def apply(_fake: FakeSleeperAPI) -> None:
            took.append(source.feed_unreadable(viewer))

        return apply

    driver.at(0.5, lambda _f: source.watched_by("alice"))
    driver.at(1.0, feed(source, all_picks[:10], None))
    driver.at(2.0, someone("mallory"))  # a stranger: refused, and the feed stays in use
    driver.at(2.5, lambda _f: took.append(source.polling))
    driver.at(3.0, someone("alice"))
    driver.at(60.0, set_picks(all_picks), set_status("complete"))
    await collect(source)

    assert took == [False, False, True]


def test_a_session_that_has_ended_or_takes_no_feed_drops_nothing() -> None:
    import asyncio

    from ontheclock.sessions import DraftSession

    class Plain:
        polling = True
        synced = False

        async def wait_synced(self) -> None:
            return None

        def events(self) -> Any:
            raise NotImplementedError

    class Feeds:
        polling = False
        synced = False
        asked = 0

        def watched_by(self, viewer: str) -> None:
            return None

        def accept_feed(self, picks: list[Any], draft: Any | None, traded: Any = None) -> bool:
            return True

        def feed_unreadable(self, viewer: str | None = None) -> bool:
            self.asked += 1
            return True

        async def wait_synced(self) -> None:
            return None

        def events(self) -> Any:
            raise NotImplementedError

    async def run() -> tuple[bool, bool, bool, int]:
        plain = DraftSession("1", Plain(), monotonic=lambda: 0.0)  # type: ignore[arg-type]
        source = Feeds()
        session = DraftSession("2", source, monotonic=lambda: 0.0)  # type: ignore[arg-type]
        alive = session.feed_unreadable()
        await session.stop()
        return plain.feed_unreadable(), alive, session.feed_unreadable(), source.asked

    assert asyncio.run(run()) == (False, True, False, 1)


async def test_the_notice_wakes_the_read_loop_at_once(
    fake_sleeper: FakeSleeperAPI, sleeper_client: SleeperClient, all_picks: list[dict[str, Any]]
) -> None:
    """On a real clock where long naps never end by themselves: only the wake can bring
    the read, so a notice that did not wake the loop would leave Sleeper unread."""
    import asyncio
    import time

    fake_sleeper.load_scenario(SCENARIO)
    fake_sleeper.responses[PICKS] = all_picks[:10]

    async def sleep(seconds: float) -> None:
        await asyncio.sleep(seconds if seconds < 1 else 3600)

    source = SleeperDraftSource(
        sleeper_client,
        DRAFT_ID,
        config=PollingConfig(picks_seconds=3, draft_seconds=30, idle_seconds=15),
        clock=lambda: FIXED_NOW,
        monotonic=time.monotonic,
        sleep=sleep,
    )
    stream = source.events()
    seen: set[int] = set()

    async def pump() -> None:
        async for event in stream:
            if isinstance(event, PickMade):
                seen.add(event.pick.pick_no)

    task = asyncio.ensure_future(pump())
    try:
        for _ in range(100):
            if len(seen) >= 10:
                break
            await asyncio.sleep(0.05)
        assert len(seen) >= 10
        assert source.accept_feed(all_picks[:10], None)  # fresh for 30 s: no reads of its own
        await asyncio.sleep(0.6)
        fake_sleeper.responses[PICKS] = all_picks[:15]
        assert source.feed_unreadable()
        for _ in range(100):
            if len(seen) >= 15:
                break
            await asyncio.sleep(0.05)
        assert seen >= set(range(1, 16))
    finally:
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)


def test_another_account_cannot_drop_the_feed_of_a_draft_it_does_not_feed(
    fake_sleeper: FakeSleeperAPI, tmp_path: Any
) -> None:
    from ontheclock.accounts import AccountStore

    fake_sleeper.load_scenario("league_snake_3rr")
    path = tmp_path / "accounts.sqlite3"
    with AccountStore(path) as store:
        feeder_key = store.create("a")[1]
        other_key = store.create("b")[1]
    mine = {"Authorization": f"Bearer {feeder_key}"}
    theirs = {"Authorization": f"Bearer {other_key}"}
    picks = copy.deepcopy(fake_sleeper.responses[PICKS_PATH])
    with live_api(accounts_db=path) as api:
        url = f"/api/v1/sleeper/drafts/{LIVE_ID}/feed"
        assert api.post(url, json={"picks": picks}, headers=mine).json() == {"taken": True}
        stranger = api.post(url, json={"unreadable": True}, headers=theirs)
        assert stranger.status_code == 200
        assert stranger.json() == {"taken": False}
        assert api.post(url, json={"unreadable": True}, headers=mine).json() == {"taken": True}


# ------------------------------------- what the fed draft says has changed (#1213)

TRADED = f"/draft/{DRAFT_ID}/traded_picks"
A_TRADE = {"season": "2027", "round": 6, "roster_id": 3, "previous_owner_id": 3, "owner_id": 8}


async def timed(source: SleeperDraftSource, driver: Driver) -> list[tuple[float, DraftEvent]]:
    return [(driver.now, event) async for event in source.events()]


def keep_feeding(
    driver: Driver,
    source: SleeperDraftSource,
    picks: list[Any],
    until: int,
    **fed: Callable[[FakeSleeperAPI], Any],
) -> None:
    """What the extension does: the picks every 10 s, and the draft (and its traded
    picks) every 30 s from t=5, each as ``fed`` makes it from what Sleeper holds."""

    def post(at: int) -> Change:
        def apply(fake: FakeSleeperAPI) -> None:
            with_draft = (at - 5) % 30 == 0
            made = {name: make(fake) for name, make in fed.items()} if with_draft else {}
            source.accept_feed(picks, made.get("draft"), made.get("traded"))

        return apply

    for at in range(5, until, 10):
        driver.at(at, post(at))


def current_draft(fake: FakeSleeperAPI) -> Any:
    return copy.deepcopy(fake.responses[DRAFT])


def current_trades(fake: FakeSleeperAPI) -> Any:
    return copy.deepcopy(fake.responses[TRADED])


def trade(fake: FakeSleeperAPI) -> None:
    fake.responses[TRADED] = [*fake.responses[TRADED], A_TRADE]


async def test_a_trade_the_feed_tells_of_is_read_from_sleeper_at_once(
    driver: Driver, sleeper_client: SleeperClient, all_picks: list[dict[str, Any]]
) -> None:
    driver.fake.responses[PICKS] = all_picks[:10]
    source = driver.source(sleeper_client)
    driver.at(4.0, trade)
    keep_feeding(driver, source, all_picks[:10], 40, draft=current_draft, traded=current_trades)
    driver.at(50.0, set_status("complete"))
    events = await timed(source, driver)

    contexts = [(at, e.context) for at, e in events if isinstance(e, ContextLoaded)]
    assert len(contexts) == 2
    at, context = contexts[1]
    assert at <= 10  # fed at 5 s; the regular read is at 120 s
    assert len(context.traded_picks) == len(contexts[0][1].traded_picks) + 1


async def test_a_pause_the_feed_tells_of_is_read_from_sleeper_at_once(
    driver: Driver, sleeper_client: SleeperClient, all_picks: list[dict[str, Any]]
) -> None:
    driver.fake.responses[PICKS] = all_picks[:10]
    source = driver.source(sleeper_client)
    driver.at(4.0, set_status("paused"))
    keep_feeding(driver, source, all_picks[:10], 40, draft=current_draft)  # an older extension
    driver.at(50.0, set_status("complete"))
    events = await timed(source, driver)

    paused = [at for at, e in events if isinstance(e, StatusChanged)]
    assert paused[0] <= 10


async def test_a_claim_sleeper_does_not_bear_out_changes_nothing_and_costs_little(
    driver: Driver, sleeper_client: SleeperClient, all_picks: list[dict[str, Any]]
) -> None:
    driver.fake.responses[PICKS] = all_picks[:10]
    source = driver.source(sleeper_client)
    keep_feeding(
        driver,
        source,
        all_picks[:10],
        300,
        draft=current_draft,
        traded=lambda fake: [*current_trades(fake), A_TRADE],
    )
    driver.at(300.0, set_status("complete"))
    events = await collect(source)

    assert len([e for e in events if isinstance(e, ContextLoaded)]) == 1
    # A read for each claim 30 s after the last, on top of the three regular ones.
    assert count(driver, DRAFT) <= 16


async def test_claims_that_keep_changing_are_held_to_the_hint_allowance(
    driver: Driver, sleeper_client: SleeperClient, all_picks: list[dict[str, Any]]
) -> None:
    driver.fake.responses[PICKS] = all_picks[:10]
    source = driver.source(sleeper_client)

    def lie(n: int) -> Change:
        def apply(_f: FakeSleeperAPI) -> None:
            source.accept_feed(all_picks[:10], None, [{**A_TRADE, "round": 1 + n % 15}])

        return apply

    for n in range(1, 120):
        driver.at(n, lie(n))
    driver.at(120.0, set_status("complete"))
    await collect(source)

    # 20 calls a minute, in bursts of 3, two calls a claim: about 21 claims in 2 minutes.
    assert count(driver, TRADED) <= 26


async def test_picks_undone_during_a_pause_leave_the_board(
    driver: Driver, sleeper_client: SleeperClient, all_picks: list[dict[str, Any]]
) -> None:
    driver.fake.responses[PICKS] = all_picks[:10]
    source = driver.source(sleeper_client)
    driver.at(20.0, set_status("paused"))
    driver.at(60.0, set_picks(all_picks[:7]))
    keep_feeding(driver, source, all_picks[:10], 60, draft=current_draft)

    def undone(_f: FakeSleeperAPI) -> None:
        source.accept_feed(all_picks[:7], None)

    for at in range(65, 100, 10):
        driver.at(at, undone)
    driver.at(100.0, set_status("complete"))
    events = await timed(source, driver)

    removed = [(at, e) for at, e in events if isinstance(e, PicksInvalidated)]
    assert [e.from_pick_no for _, e in removed] == [8]
    assert removed[0][0] <= 60 + 30  # one idle interval (a fed draft's is twice 15 s)


@pytest.mark.parametrize("traded", [[{"round": "x"}], [{}], ["a pick"]])
async def test_traded_picks_that_are_not_sleepers_are_refused(
    driver: Driver, sleeper_client: SleeperClient, traded: list[Any]
) -> None:
    source = driver.source(sleeper_client)
    with pytest.raises(UnexpectedPayloadError):
        source.accept_feed([], None, traded)


def test_the_feed_endpoint_takes_traded_picks_and_bounds_them(
    fake_sleeper: FakeSleeperAPI,
) -> None:
    fake_sleeper.load_scenario("league_snake_3rr")
    with live_api() as api:
        url = f"/api/v1/sleeper/drafts/{LIVE_ID}/feed"
        assert api.post(url, json={"picks": [], "tradedPicks": [A_TRADE]}).status_code == 200
        assert api.post(url, json={"picks": [], "tradedPicks": [{}]}).status_code == 422
        many = [A_TRADE] * 1001
        assert api.post(url, json={"picks": [], "tradedPicks": many}).status_code == 422
        notice = {"unreadable": True, "tradedPicks": []}
        assert api.post(url, json=notice).status_code == 422


async def test_the_same_claim_is_looked_into_once_in_a_while(
    driver: Driver, sleeper_client: SleeperClient, all_picks: list[dict[str, Any]]
) -> None:
    driver.fake.responses[PICKS] = all_picks[:10]
    source = driver.source(sleeper_client)

    def claim(_f: FakeSleeperAPI) -> None:
        source.accept_feed(all_picks[:10], None, [A_TRADE])

    for at in range(1, 26):
        driver.at(at, claim)
    reads: list[int] = []
    driver.at(28.0, lambda _f: reads.append(count(driver, TRADED)))
    driver.at(40.0, set_status("complete"))
    await collect(source)
    assert reads == [2]  # the load, and the one look into the claim


async def test_trades_that_move_nothing_this_season_are_no_news(
    driver: Driver, sleeper_client: SleeperClient, all_picks: list[dict[str, Any]]
) -> None:
    driver.fake.responses[PICKS] = all_picks[:10]
    source = driver.source(sleeper_client)
    idle = [{**A_TRADE, "season": "2028"}, {**A_TRADE, "owner_id": A_TRADE["roster_id"]}]

    def claim(fake: FakeSleeperAPI) -> None:
        source.accept_feed(all_picks[:10], None, [*current_trades(fake), *idle])

    driver.at(5.0, claim)
    reads: list[int] = []
    driver.at(20.0, lambda _f: reads.append(count(driver, TRADED)))
    driver.at(40.0, set_status("complete"))
    await collect(source)
    assert reads == [1]


async def test_a_claim_needs_the_allowance_for_both_its_calls(
    driver: Driver, sleeper_client: SleeperClient, all_picks: list[dict[str, Any]]
) -> None:
    driver.fake.responses[PICKS] = all_picks[:10]
    source = driver.source(sleeper_client)
    asked: list[bool] = []

    def claim(tokens: float) -> Change:
        def apply(_f: FakeSleeperAPI) -> None:
            source._tokens, source._tokens_at = tokens, driver.now
            source.accept_feed(all_picks[:10], None, [A_TRADE])
            asked.append(source._doubted)

        return apply

    driver.at(5.0, claim(1.0))
    driver.at(10.0, claim(2.0))
    driver.at(40.0, set_status("complete"))
    await collect(source)
    assert asked == [False, True]


async def test_a_pause_told_with_the_allowance_spent_is_read_with_the_next_feed(
    driver: Driver, sleeper_client: SleeperClient, all_picks: list[dict[str, Any]]
) -> None:
    """The extension sends the draft only every 30 s; a run of quick picks just before
    the pause has spent the allowance, and the picks go on being fed."""
    driver.fake.responses[PICKS] = all_picks[:10]
    source = driver.source(sleeper_client)

    def pause(fake: FakeSleeperAPI) -> None:
        set_status("paused")(fake)
        source._tokens, source._tokens_at = 0.0, driver.now
        source.accept_feed(all_picks[:10], current_draft(fake), current_trades(fake))

    driver.at(1.0, pause)
    driver.at(11.0, feed(source, all_picks[:10]))
    driver.at(40.0, set_status("complete"))
    events = await timed(source, driver)

    paused = [at for at, e in events if isinstance(e, StatusChanged)]
    assert paused[0] <= 12


async def test_a_claim_whose_read_failed_is_tried_again(
    driver: Driver, sleeper_client: SleeperClient, all_picks: list[dict[str, Any]]
) -> None:
    driver.fake.responses[PICKS] = all_picks[:10]
    source = driver.source(sleeper_client)

    def claim(fake: FakeSleeperAPI) -> None:
        trade(fake)
        source.accept_feed(all_picks[:10], None, current_trades(fake))
        fake.failures.extend([503] * 3)  # every attempt of the next read

    driver.at(5.0, claim)
    driver.at(40.0, set_status("complete"))
    events = await timed(source, driver)

    contexts = [at for at, e in events if isinstance(e, ContextLoaded)]
    assert len(contexts) >= 2
    assert contexts[1] < 25  # not left to the regular read


@pytest.mark.parametrize(
    ("status", "kind", "shown", "said"),
    [
        ("pre_draft", "snake", 0, 0),
        ("paused", "snake", 0, 0),
        ("drafting", "auction", 10, 10),
        ("pre_draft", "snake", 0, 3),  # names picks Sleeper doesn't have
        ("paused", "snake", 0, 3),
    ],
)
async def test_reads_that_follow_a_feed_are_paced(
    fake_sleeper: FakeSleeperAPI,
    sleeper_client: SleeperClient,
    all_picks: list[dict[str, Any]],
    status: str,
    kind: str,
    shown: int,
    said: int,
) -> None:
    fake_sleeper.load_scenario(SCENARIO)
    fake_sleeper.responses[PICKS] = all_picks[:shown]
    fake_sleeper.responses[DRAFT] |= {"status": status, "type": kind}
    driver = Wakeable(fake_sleeper)
    source = driver.source(sleeper_client)
    for at in range(1, 300):
        driver.at(at, feed(source, all_picks[:said]))
    spent: list[int] = []
    driver.at(300, lambda f: spent.append(len(f.calls)))
    driver.at(300, set_status("complete"), set_picks(all_picks))
    await collect(source)
    assert spent[0] / 5 <= source._config.calls_per_minute


@pytest.mark.parametrize("status", ["pre_draft", "paused"])
async def test_a_new_pick_fed_while_the_draft_is_not_running_is_looked_at_at_once(
    fake_sleeper: FakeSleeperAPI,
    sleeper_client: SleeperClient,
    all_picks: list[dict[str, Any]],
    status: str,
) -> None:
    fake_sleeper.load_scenario(SCENARIO)
    fake_sleeper.responses[PICKS] = []
    fake_sleeper.responses[DRAFT] |= {"status": status}
    driver = Wakeable(fake_sleeper)
    source = driver.source(sleeper_client)
    driver.at(41, set_picks(all_picks[:1]), set_status("drafting"), feed(source, all_picks[:1]))
    reads: list[int] = []
    driver.at(40, lambda f: reads.append(f.calls.count(DRAFT)))
    driver.at(43, lambda f: reads.append(f.calls.count(DRAFT)))
    driver.at(60, set_status("complete"))
    await collect(source)
    assert reads[1] > reads[0]


def test_only_fed_picks_count_as_a_read_draft_room(
    fake_sleeper: FakeSleeperAPI, tmp_path: Path
) -> None:
    fake_sleeper.load_scenario("league_snake_3rr")
    picks = copy.deepcopy(fake_sleeper.responses[PICKS_PATH])
    path = tmp_path / "accounts.sqlite3"
    with AccountStore(path) as store:
        key = store.create("jake")[1]
    headers = {"Authorization": f"Bearer {key}"}
    url = f"/api/v1/sleeper/drafts/{LIVE_ID}/feed"
    with TestClient(create_app(Settings(environment="test", accounts_db=path))) as api:

        def read() -> Any:
            return api.get("/api/v1/account/draft-reading", headers=headers).json()["sleeper"]

        assert api.get(LIVE, headers=headers).status_code == 200  # the server's own reads
        assert api.post(url, json={"picks": []}, headers=headers).status_code == 200
        assert read() is None
        assert api.post(url, json={"picks": picks}, headers=headers).json() == {"taken": True}
        assert read()["picks"] == len(picks)


def refuse_server(fake: FakeSleeperAPI) -> None:
    """Sleeper stops answering the server (it may still answer the person's browser)."""
    for path in (PICKS, DRAFT, f"{DRAFT}/traded_picks"):
        fake.broken[path] = 429


async def while_refused(
    driver: Driver, source: SleeperDraftSource, picks: list[dict[str, Any]], seconds: float
) -> list[DraftEvent]:
    """The events of a draft up to the moment Sleeper answers the server again."""
    seen: list[DraftEvent] = []
    then: list[int] = []

    def heal(fake: FakeSleeperAPI) -> None:
        then.append(len(seen))
        fake.broken.clear()
        fake.responses[PICKS] = picks
        fake.responses[DRAFT] = fake.responses[DRAFT] | {"status": "complete"}

    driver.at(seconds, heal)
    async for event in source.events():
        seen.append(event)
    assert sorted(set(picks_made(seen))) == list(range(1, 31))  # it went on to the end
    return seen[: then[0]]


async def test_fed_picks_reach_the_board_while_sleeper_refuses_the_server(
    driver: Driver, sleeper_client: SleeperClient, all_picks: list[dict[str, Any]]
) -> None:
    driver.fake.responses[PICKS] = all_picks[:10]
    source = driver.source(sleeper_client, give_up_after_failures=4)
    driver.at(5.0, refuse_server)
    for at in range(6, 300, 3):
        driver.at(at, feed(source, all_picks[: min(30, 10 + at // 12)], None))
    events = await while_refused(driver, source, all_picks, 280)

    assert picks_made(events) == list(range(1, 31))
    assert [e for e in events if isinstance(e, SourceDegraded)]
    assert not [e for e in events if isinstance(e, SourceRecovered)]


@pytest.mark.parametrize("case", ["shared", "contradicts", "shorter"])
async def test_an_unchecked_feed_only_adds_for_its_one_viewer(
    driver: Driver, sleeper_client: SleeperClient, all_picks: list[dict[str, Any]], case: str
) -> None:
    driver.fake.responses[PICKS] = all_picks[:10]
    source = driver.source(sleeper_client)
    source.watched_by("one")
    fed = copy.deepcopy(all_picks[:20])
    if case == "shared":
        source.watched_by("two")
    elif case == "contradicts":
        fed[2]["player_id"] = "1"
    else:
        fed = fed[:5]
    driver.at(5.0, refuse_server)
    for at in range(6, 100, 3):
        driver.at(at, feed(source, fed, None))
    events = await while_refused(driver, source, all_picks, 90)

    assert picks_made(events) == list(range(1, 11))
    assert not [e for e in events if isinstance(e, PicksInvalidated)]


async def test_a_poll_that_hangs_marks_the_board_degraded(
    driver: Driver,
    sleeper_client: SleeperClient,
    all_picks: list[dict[str, Any]],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    driver.fake.responses[PICKS] = all_picks[:10]
    real = sleeper_client.get_draft_picks
    answer = asyncio.Event()
    calls = 0

    async def hangs_once(draft_id: str, *, fresh: bool = False) -> Any:
        nonlocal calls
        calls += 1
        if calls == 2:
            await answer.wait()
        return await real(draft_id, fresh=fresh)

    monkeypatch.setattr(sleeper_client, "get_draft_picks", hangs_once)
    driver.at(20.0, set_picks(all_picks), set_status("complete"))
    source = SleeperDraftSource(
        sleeper_client,
        DRAFT_ID,
        config=PollingConfig(picks_seconds=3),
        clock=lambda: FIXED_NOW,
        monotonic=driver.monotonic,
        sleep=driver.sleep,
        slow_seconds=0.01,
    )
    seen: list[DraftEvent] = []
    async with asyncio.timeout(5):
        async for event in source.events():
            seen.append(event)
            if isinstance(event, SourceDegraded):
                assert calls == 2  # said while the read still hangs
                answer.set()

    kinds = [type(e) for e in seen]
    assert kinds.index(SourceDegraded) < kinds.index(SourceRecovered)
    assert picks_made(seen) == list(range(1, 31))
