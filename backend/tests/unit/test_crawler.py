"""The Sleeper snowball crawler, against a fake Sleeper API."""

from __future__ import annotations

import itertools
from collections.abc import AsyncIterator

import pytest

from ontheclock.adapters.sleeper import SleeperClient
from ontheclock.adapters.sleeper.crawler import CrawlFilter, CrawlLimits, SleeperCrawler
from ontheclock.domain.enums import LeagueKind
from ontheclock.prediction.corpus import CorpusDraft, UserHasher
from tests.conftest import FakeSleeperAPI
from tests.sleeper_graph import add_draft, list_drafts, user_id

U = [user_id(n) for n in range(1, 12)]
HASH = UserHasher(b"0123456789abcdef-test-salt")


async def _no_sleep(_: float) -> None:
    return None


@pytest.fixture
async def client(fake_sleeper: FakeSleeperAPI) -> AsyncIterator[SleeperClient]:
    async with SleeperClient(sleep=_no_sleep, backoff_seconds=0, max_attempts=1) as c:
        yield c


def build_graph(fake: FakeSleeperAPI) -> None:
    """U1 is in D1 (league, U1-U4) and a mock; U4 is also in D2 (league, U4-U7);
    U7 is in an unfinished draft and in D3 (U7-U10)."""
    d1 = add_draft(fake, "D1", U[0:4], league_id="L-secret-1")
    mock = add_draft(fake, "M1", U[0:4], league_id=None)
    d2 = add_draft(fake, "D2", U[3:7], league_id="L-secret-2")
    live = add_draft(fake, "D-live", U[6:10], status="drafting")
    d3 = add_draft(fake, "D3", U[6:10], league_id="L-secret-3")
    list_drafts(fake, U[0], "2026", [d1, mock])
    for u in U[1:4]:
        list_drafts(fake, u, "2026", [d1])
    list_drafts(fake, U[3], "2026", [d1, d2])
    for u in U[4:6]:
        list_drafts(fake, u, "2026", [d2])
    list_drafts(fake, U[6], "2026", [d2, live, d3])
    for u in U[7:10]:
        list_drafts(fake, u, "2026", [d3])


def crawler(client: SleeperClient, **kwargs: object) -> SleeperCrawler:
    limits = kwargs.pop("limits", CrawlLimits())
    flt = kwargs.pop("crawl_filter", CrawlFilter(seasons=("2026",)))
    return SleeperCrawler(client, HASH, crawl_filter=flt, limits=limits, **kwargs)  # type: ignore[arg-type]


async def test_full_crawl(fake_sleeper: FakeSleeperAPI, client: SleeperClient) -> None:
    build_graph(fake_sleeper)
    out: list[CorpusDraft] = []
    stats = await crawler(client).run([U[0]], out.append)
    assert sorted(d.draft_hash for d in out) == sorted(str(HASH(x)) for x in ["D1", "D2", "D3"])
    assert stats.stop_reason == "no more users to visit"
    assert stats.skipped["mock"] == 1
    assert stats.skipped["not complete"] == 1
    assert stats.users_visited == 10
    assert stats.drafts_written == 3
    assert "3 drafts written" in stats.summary()


async def test_output_holds_no_raw_ids(fake_sleeper: FakeSleeperAPI, client: SleeperClient) -> None:
    build_graph(fake_sleeper)
    out: list[CorpusDraft] = []
    await crawler(client).run([U[0]], out.append)
    blob = "".join(d.model_dump_json() for d in out)
    for raw in [*U, "L-secret-1", "L-secret-2", "L-secret-3", '"D1"', '"D2"', '"D3"']:
        assert raw not in blob


async def test_same_manager_hashes_the_same_across_drafts(
    fake_sleeper: FakeSleeperAPI, client: SleeperClient
) -> None:
    build_graph(fake_sleeper)
    out: dict[str, CorpusDraft] = {}
    await crawler(client).run([U[0]], lambda d: out.__setitem__(d.draft_hash, d))
    u4 = HASH(U[3])
    assert out[str(HASH("D1"))].team_managers[4] == u4
    assert out[str(HASH("D2"))].team_managers[1] == u4
    assert out[str(HASH("D1"))].league_hash != out[str(HASH("D2"))].league_hash


async def test_stops_at_max_drafts(fake_sleeper: FakeSleeperAPI, client: SleeperClient) -> None:
    build_graph(fake_sleeper)
    out: list[CorpusDraft] = []
    stats = await crawler(client, limits=CrawlLimits(max_drafts=2)).run([U[0]], out.append)
    assert len(out) == 2
    assert stats.stop_reason == "reached 2 drafts"


async def test_stops_at_request_budget(fake_sleeper: FakeSleeperAPI, client: SleeperClient) -> None:
    build_graph(fake_sleeper)
    stats = await crawler(client, limits=CrawlLimits(max_requests=5)).run([U[0]], lambda d: None)
    assert stats.calls == 5
    assert stats.stop_reason == "used the request budget (5)"
    assert len(fake_sleeper.calls) == 5


async def test_stops_at_time_budget(fake_sleeper: FakeSleeperAPI, client: SleeperClient) -> None:
    build_graph(fake_sleeper)
    ticks = itertools.count(0, 10.0)  # each check advances fake time by 10 s
    stats = await crawler(
        client, limits=CrawlLimits(max_seconds=55), monotonic=lambda: next(ticks)
    ).run([U[0]], lambda d: None)
    assert stats.stop_reason == "ran for the time budget (55s)"


async def test_stops_after_consecutive_failures(
    fake_sleeper: FakeSleeperAPI, client: SleeperClient
) -> None:
    build_graph(fake_sleeper)
    fake_sleeper.failures.extend([503] * 1000)
    stats = await crawler(client, limits=CrawlLimits(max_consecutive_failures=3)).run(
        U, lambda d: None
    )
    assert stats.failures == 3
    assert stats.stop_reason.startswith("3 failures in a row")


async def test_failures_reset_after_success(
    fake_sleeper: FakeSleeperAPI, client: SleeperClient
) -> None:
    build_graph(fake_sleeper)
    fake_sleeper.failures.extend([503, 503])
    out: list[CorpusDraft] = []
    stats = await crawler(client, limits=CrawlLimits(max_consecutive_failures=3)).run(
        [U[0], U[3], U[4]], out.append
    )
    assert stats.failures == 2
    assert stats.stop_reason == "no more users to visit"
    assert out


async def test_cancel(fake_sleeper: FakeSleeperAPI, client: SleeperClient) -> None:
    build_graph(fake_sleeper)
    out: list[CorpusDraft] = []
    stats = await crawler(client, should_stop=lambda: len(out) >= 1).run([U[0]], out.append)
    assert stats.stop_reason == "cancelled"
    assert len(out) == 1


async def test_resume_skips_known_drafts(
    fake_sleeper: FakeSleeperAPI, client: SleeperClient
) -> None:
    build_graph(fake_sleeper)
    out: list[CorpusDraft] = []
    stats = await crawler(client).run([U[0]], out.append, skip_draft_hashes={str(HASH("D1"))})
    assert "/draft/D1" not in fake_sleeper.calls
    assert out == []  # D1 was the only way into the rest of the graph
    assert stats.skipped["already collected"] == 1


async def test_unknown_seed_and_bad_payload(
    fake_sleeper: FakeSleeperAPI, client: SleeperClient
) -> None:
    build_graph(fake_sleeper)
    fake_sleeper.responses["/draft/D1/picks"] = [{"nonsense": True}]
    stats = await crawler(client).run(["nobody", U[0]], lambda d: None)
    assert stats.skipped["not found"] >= 1
    assert stats.skipped["bad payload"] == 1


async def test_queue_cap(fake_sleeper: FakeSleeperAPI, client: SleeperClient) -> None:
    build_graph(fake_sleeper)
    stats = await crawler(client, limits=CrawlLimits(max_queued_users=2)).run(
        [U[0]], lambda d: None
    )
    assert stats.users_queued == 2
    assert stats.users_visited == 2


async def test_filters(fake_sleeper: FakeSleeperAPI, client: SleeperClient) -> None:
    small = add_draft(fake_sleeper, "small", U[0:2], league_id="L-a")
    short = add_draft(fake_sleeper, "short", U[0:4], league_id="L-b", missing_picks=1)
    dyn = add_draft(fake_sleeper, "dyn", U[0:4], league_id="L-c", league_kind=2)
    auction = add_draft(fake_sleeper, "auc", U[0:4], league_id="L-d", draft_type="auction")
    wrong_type = add_draft(fake_sleeper, "lin", U[0:4], league_id="L-e", draft_type="linear")
    list_drafts(fake_sleeper, U[0], "2026", [small, short, dyn, auction, wrong_type])
    # The draft list says "snake" but the full draft says "linear": caught after fetching.
    fake_sleeper.responses[f"/user/{U[0]}/drafts/nfl/2026"][4]["type"] = "snake"
    flt = CrawlFilter(
        seasons=("2026",),
        draft_types=frozenset({"snake", "auction"}),
        league_kinds=frozenset({LeagueKind.REDRAFT}),
    )
    out: list[CorpusDraft] = []
    stats = await crawler(client, crawl_filter=flt).run([U[0]], out.append)
    assert [d.draft_hash for d in out] == [HASH("auc")]
    assert stats.skipped["team count"] == 1
    assert stats.skipped["incomplete board"] == 1
    assert stats.skipped["kind dynasty"] == 1
    assert stats.skipped["type linear"] == 1


async def test_prefilter_skips_without_fetching(
    fake_sleeper: FakeSleeperAPI, client: SleeperClient
) -> None:
    list_drafts(
        fake_sleeper,
        U[0],
        "2026",
        [
            {"draft_id": "x1", "league_id": "L", "type": "snake", "status": "drafting",
             "season": "2026", "sport": "nfl"},
            {"draft_id": "x2", "league_id": "L", "type": "snake", "status": "complete",
             "season": "2026", "sport": "nba"},
            {"draft_id": "x3", "league_id": "L", "type": "weird", "status": "complete",
             "season": "2026", "sport": "nfl"},
        ],
    )  # fmt: skip
    stats = await crawler(client).run([U[0]], lambda d: None)
    assert fake_sleeper.calls == [f"/user/{U[0]}/drafts/nfl/2026"]
    assert stats.skipped == {"not complete": 1, "not nfl": 1, "type weird": 1}


async def test_dynasty_excluded_by_default(
    fake_sleeper: FakeSleeperAPI, client: SleeperClient
) -> None:
    dyn = add_draft(fake_sleeper, "dyn", U[0:4], league_id="L-c", league_kind=2)
    list_drafts(fake_sleeper, U[0], "2026", [dyn])
    stats = await crawler(client).run([U[0]], lambda d: None)
    assert stats.skipped["kind dynasty"] == 1


async def test_without_league_calls(fake_sleeper: FakeSleeperAPI, client: SleeperClient) -> None:
    build_graph(fake_sleeper)
    out: list[CorpusDraft] = []
    await crawler(client, fetch_league=False).run([U[0]], out.append)
    assert not any(c.startswith("/league/") for c in fake_sleeper.calls)
    assert {d.league_kind for d in out} == {LeagueKind.REDRAFT}


async def test_mocks_included_when_asked(
    fake_sleeper: FakeSleeperAPI, client: SleeperClient
) -> None:
    build_graph(fake_sleeper)
    out: list[CorpusDraft] = []
    flt = CrawlFilter(seasons=("2026",), include_mocks=True)
    await crawler(client, crawl_filter=flt).run([U[0]], out.append)
    mock = next(d for d in out if d.draft_hash == HASH("M1"))
    assert mock.is_mock
    assert mock.league_hash is None


async def test_unusable_draft(fake_sleeper: FakeSleeperAPI, client: SleeperClient) -> None:
    draft = add_draft(fake_sleeper, "bad", U[0:4], league_id="L-x")
    fake_sleeper.responses["/league/L-x"]["roster_positions"] = []
    fake_sleeper.responses["/draft/bad"]["settings"] = {"teams": 4, "rounds": 2}
    list_drafts(fake_sleeper, U[0], "2026", [draft])
    stats = await crawler(client).run([U[0]], lambda d: None)
    assert stats.skipped["unusable"] == 1


async def test_draft_or_picks_missing(fake_sleeper: FakeSleeperAPI, client: SleeperClient) -> None:
    a = add_draft(fake_sleeper, "a", U[0:4])
    b = add_draft(fake_sleeper, "b", U[0:4])
    del fake_sleeper.responses["/draft/a"]
    del fake_sleeper.responses["/draft/b/picks"]
    list_drafts(fake_sleeper, U[0], "2026", [a, b])
    stats = await crawler(client).run([U[0]], lambda d: None)
    assert stats.skipped["not found"] == 2
    assert stats.drafts_written == 0


@pytest.mark.parametrize(
    ("kwargs", "message"),
    [
        ({"seasons": ()}, "season"),
        ({"seasons": ("2026",), "min_teams": 1}, "min_teams"),
        ({"seasons": ("2026",), "min_teams": 10, "max_teams": 8}, "min_teams"),
    ],
)
def test_filter_validation(kwargs: dict[str, object], message: str) -> None:
    with pytest.raises(ValueError, match=message):
        CrawlFilter(**kwargs)  # type: ignore[arg-type]


@pytest.mark.parametrize(
    "kwargs",
    [{"max_drafts": 0}, {"max_requests": 0}, {"max_seconds": 0}, {"max_consecutive_failures": 0}],
)
def test_limits_validation(kwargs: dict[str, float]) -> None:
    with pytest.raises(ValueError, match="must be"):
        CrawlLimits(**kwargs)  # type: ignore[arg-type]


async def test_logs_and_stop_reason_have_no_raw_ids(
    fake_sleeper: FakeSleeperAPI, caplog: pytest.LogCaptureFixture
) -> None:
    build_graph(fake_sleeper)
    fake_sleeper.failures.extend([503] * 10)
    caplog.set_level("DEBUG")
    async with SleeperClient(
        sleep=_no_sleep, backoff_seconds=0, max_attempts=2, redact_logs=True
    ) as client:
        stats = await crawler(client, limits=CrawlLimits(max_consecutive_failures=2)).run(
            U, lambda d: None
        )
    ours = [r.getMessage() for r in caplog.records if r.name.startswith("ontheclock")]
    text = "\n".join(ours) + stats.stop_reason
    assert "<id>" in text
    for raw in U:
        assert raw not in text
