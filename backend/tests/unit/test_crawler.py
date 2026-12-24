"""The Sleeper snowball crawler, against a fake Sleeper API."""

from __future__ import annotations

import itertools
from collections.abc import AsyncIterator

import pytest

from ontheclock.adapters.errors import UnexpectedPayloadError
from ontheclock.adapters.sleeper import SleeperClient
from ontheclock.adapters.sleeper.crawler import (
    MAX_PROBLEM_KINDS,
    RESUME_QUEUE_FLOOR,
    CrawlFilter,
    CrawlLimits,
    CrawlStats,
    SleeperCrawler,
    problem_kind,
)
from ontheclock.domain.enums import LeagueKind
from ontheclock.prediction.corpus import CorpusDraft, UserHasher
from ontheclock.prediction.dataset import DatasetConfig, format_problem, left_out_reason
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


async def test_resume_does_not_collect_known_drafts_again(
    fake_sleeper: FakeSleeperAPI, client: SleeperClient
) -> None:
    build_graph(fake_sleeper)
    out: list[CorpusDraft] = []
    stats = await crawler(client).run([U[0]], out.append, skip_draft_hashes={str(HASH("D1"))})
    # D1 is read once, to learn who was in it: never its league or picks, never written.
    assert fake_sleeper.calls.count("/draft/D1") == 1
    assert "/draft/D1/picks" not in fake_sleeper.calls
    assert "/league/L-secret-1" not in fake_sleeper.calls
    assert sorted(d.draft_hash for d in out) == sorted(str(HASH(x)) for x in ["D2", "D3"])
    assert stats.skipped["already collected"] == 1


async def test_a_resumed_crawl_walks_on_to_drafts_the_first_never_reached(
    fake_sleeper: FakeSleeperAPI, client: SleeperClient
) -> None:
    """Crawl A stops at its limit; crawl B starts from the same seed with A's drafts
    and gets the rest. Between them no draft is collected twice."""
    build_graph(fake_sleeper)
    first: list[CorpusDraft] = []
    stats = await crawler(client, limits=CrawlLimits(max_drafts=1)).run([U[0]], first.append)
    assert stats.stop_reason == "reached 1 drafts"
    assert [d.draft_hash for d in first] == [str(HASH("D1"))]

    second: list[CorpusDraft] = []
    stats = await crawler(client).run(
        [U[0]], second.append, skip_draft_hashes={d.draft_hash for d in first}
    )
    assert stats.stop_reason == "no more users to visit"
    assert sorted(d.draft_hash for d in second) == sorted(str(HASH(x)) for x in ["D2", "D3"])
    hashes = [d.draft_hash for d in first + second]
    assert len(hashes) == len(set(hashes)) == 3

    # A third run has everything: it walks the whole graph and writes nothing.
    third: list[CorpusDraft] = []
    stats = await crawler(client).run([U[0]], third.append, skip_draft_hashes=set(hashes))
    assert third == []
    assert stats.skipped["already collected"] == 3
    assert stats.users_visited == 10


async def test_a_resumed_crawl_still_stops_at_its_request_budget(
    fake_sleeper: FakeSleeperAPI, client: SleeperClient
) -> None:
    build_graph(fake_sleeper)
    known = {str(HASH(x)) for x in ["D1", "D2", "D3"]}
    stats = await crawler(client, limits=CrawlLimits(max_requests=4)).run(
        [U[0]], lambda d: None, skip_draft_hashes=known
    )
    # The calls that read who was in a known draft are counted like any other.
    assert stats.calls == 4
    assert stats.stop_reason == "used the request budget (4)"
    assert len(fake_sleeper.calls) == 4


async def test_a_resumed_crawl_still_stops_at_its_time_budget(
    fake_sleeper: FakeSleeperAPI, client: SleeperClient
) -> None:
    build_graph(fake_sleeper)
    known = {str(HASH(x)) for x in ["D1", "D2", "D3"]}
    ticks = itertools.count(0, 10.0)  # each check advances fake time by 10 s
    stats = await crawler(
        client, limits=CrawlLimits(max_seconds=55), monotonic=lambda: next(ticks)
    ).run([U[0]], lambda d: None, skip_draft_hashes=known)
    assert stats.stop_reason == "ran for the time budget (55s)"


async def test_a_known_draft_costs_no_call_while_the_queue_is_long(
    fake_sleeper: FakeSleeperAPI, client: SleeperClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """With enough users waiting, the walk is not about to run dry, so the call is
    saved; once the queue is short again, the next known draft is read."""
    monkeypatch.setattr("ontheclock.adapters.sleeper.crawler.RESUME_QUEUE_FLOOR", 1)
    build_graph(fake_sleeper)
    out: list[CorpusDraft] = []
    known = {str(HASH("D1")), str(HASH("D2"))}
    # Two seeds: when U1 lists D1, U4 is still waiting, so D1 is not read. U4 then
    # lists D1 (seen) and D2 with nobody waiting: D2 is read and the walk reaches D3.
    stats = await crawler(client).run([U[0], U[3]], out.append, skip_draft_hashes=known)
    assert "/draft/D1" not in fake_sleeper.calls
    assert fake_sleeper.calls.count("/draft/D2") == 1
    assert [d.draft_hash for d in out] == [str(HASH("D3"))]
    assert stats.skipped["already collected"] == 2


@pytest.mark.parametrize(
    ("waiting", "read"),
    [(49, True), (50, False), (51, False)],
)
async def test_a_known_draft_is_read_only_below_the_queue_floor(
    fake_sleeper: FakeSleeperAPI, client: SleeperClient, waiting: int, read: bool
) -> None:
    """The floor itself, in plain numbers so a changed constant fails here: a known
    draft is read with 49 users waiting, and not with 50 or 51."""
    assert RESUME_QUEUE_FLOOR == 50
    build_graph(fake_sleeper)
    others = [user_id(n) for n in range(100, 100 + waiting)]
    for u in others:  # seeds with nothing to find, so only U1 ever lists D1
        list_drafts(fake_sleeper, u, "2026", [])
    stats = await crawler(client).run(
        [U[0], *others], lambda d: None, skip_draft_hashes={str(HASH("D1"))}
    )
    assert ("/draft/D1" in fake_sleeper.calls) is read
    # Read: U2-U4 are queued and the walk goes on to D2 and D3. Not read: it ends.
    assert stats.drafts_written == (2 if read else 0)


async def test_a_known_draft_that_cannot_be_read_is_just_skipped(
    fake_sleeper: FakeSleeperAPI, client: SleeperClient
) -> None:
    build_graph(fake_sleeper)
    del fake_sleeper.responses["/draft/D1"]
    out: list[CorpusDraft] = []
    stats = await crawler(client).run([U[0]], out.append, skip_draft_hashes={str(HASH("D1"))})
    assert out == []
    assert stats.stop_reason == "no more users to visit"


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
    # Draft "a" and the picks of "b", and then the lists of the three managers found in
    # "b": a draft whose picks can't be read still says who was in it.
    assert stats.skipped["not found"] == 5
    assert stats.users_queued == 4
    assert stats.drafts_written == 0


# ------------------------------------------------- skipping as early as possible


def calls_about(fake: FakeSleeperAPI, draft_id: str, league_id: str | None = None) -> list[str]:
    wanted = (f"/draft/{draft_id}", f"/league/{league_id}")
    return [c for c in fake.calls if c.startswith(wanted)]


async def test_a_dynasty_label_in_the_users_list_costs_no_call(
    fake_sleeper: FakeSleeperAPI, client: SleeperClient
) -> None:
    """A league set up as redraft whose draft room ran on dynasty rankings: a startup
    draft. The first real crawl spent three calls on each before dropping it."""
    startup = add_draft(fake_sleeper, "startup", U[0:4], league_id="L-a")
    normal = add_draft(fake_sleeper, "normal", U[0:4], league_id="L-b")
    list_drafts(fake_sleeper, U[0], "2026", [startup, normal])
    listed = fake_sleeper.responses[f"/user/{U[0]}/drafts/nfl/2026"]
    listed[0]["metadata"] = {"scoring_type": "dynasty_2qb", "name": "Startup"}
    listed[1]["metadata"] = {"scoring_type": "2qb"}
    out: list[CorpusDraft] = []
    stats = await crawler(client).run([U[0]], out.append)
    assert stats.skipped["dynasty rankings"] == 1
    assert calls_about(fake_sleeper, "startup", "L-a") == []
    assert [d.draft_hash for d in out] == [HASH("normal")]


async def test_a_dynasty_label_only_on_the_draft_costs_one_call(
    fake_sleeper: FakeSleeperAPI, client: SleeperClient
) -> None:
    startup = add_draft(fake_sleeper, "startup", U[0:4], league_id="L-a")
    fake_sleeper.responses["/draft/startup"]["metadata"] = {"scoring_type": "dynasty_ppr"}
    list_drafts(fake_sleeper, U[0], "2026", [startup])  # the list carries no labels
    stats = await crawler(client).run([U[0]], lambda d: None)
    assert stats.skipped["dynasty rankings"] == 1
    assert calls_about(fake_sleeper, "startup", "L-a") == ["/draft/startup"]
    assert stats.users_queued == 4  # its managers are still people to visit


async def test_a_dynasty_league_is_dropped_before_its_picks_are_read(
    fake_sleeper: FakeSleeperAPI, client: SleeperClient
) -> None:
    dyn = add_draft(fake_sleeper, "dyn", U[0:4], league_id="L-c", league_kind=2)
    list_drafts(fake_sleeper, U[0], "2026", [dyn])
    stats = await crawler(client).run([U[0]], lambda d: None)
    assert stats.skipped["kind dynasty"] == 1
    assert calls_about(fake_sleeper, "dyn", "L-c") == ["/draft/dyn", "/league/L-c"]


async def test_what_the_draft_itself_rules_out_costs_one_call(
    fake_sleeper: FakeSleeperAPI, client: SleeperClient
) -> None:
    live = add_draft(fake_sleeper, "live", U[0:4], league_id="L-a", status="drafting")
    small = add_draft(fake_sleeper, "small", U[4:6], league_id="L-b")
    list_drafts(fake_sleeper, U[0], "2026", [live, small])
    # The list is behind: it still shows the first as complete.
    fake_sleeper.responses[f"/user/{U[0]}/drafts/nfl/2026"][0]["status"] = "complete"
    stats = await crawler(client).run([U[0]], lambda d: None)
    assert stats.skipped["not complete"] == 1
    assert stats.skipped["team count"] == 1
    assert calls_about(fake_sleeper, "live", "L-a") == ["/draft/live"]
    assert calls_about(fake_sleeper, "small", "L-b") == ["/draft/small"]
    assert stats.users_queued == 6


async def test_dynasty_is_kept_when_the_filter_asks_for_it(
    fake_sleeper: FakeSleeperAPI, client: SleeperClient
) -> None:
    startup = add_draft(fake_sleeper, "startup", U[0:4], league_id="L-a")
    fake_sleeper.responses["/draft/startup"]["metadata"] = {"scoring_type": "dynasty_2qb"}
    dyn = add_draft(fake_sleeper, "dyn", U[0:4], league_id="L-c", league_kind=2)
    list_drafts(fake_sleeper, U[0], "2026", [startup, dyn])
    kinds = frozenset({LeagueKind.REDRAFT, LeagueKind.DYNASTY})
    out: list[CorpusDraft] = []
    await crawler(client, crawl_filter=CrawlFilter(seasons=("2026",), league_kinds=kinds)).run(
        [U[0]], out.append
    )
    kept = {d.draft_hash: d for d in out}
    assert set(kept) == {HASH("startup"), HASH("dyn")}
    # The corpus says what each one is, and the dataset still keeps both out of training.
    assert kept[str(HASH("startup"))].league_kind is LeagueKind.REDRAFT
    assert kept[str(HASH("startup"))].scoring_type == "dynasty_2qb"
    assert format_problem(kept[str(HASH("startup"))]) == "dynasty rankings"
    assert left_out_reason(kept[str(HASH("dyn"))], DatasetConfig(min_teams=2)) == "dynasty league"


async def test_the_corpus_records_what_the_platform_said_about_the_league(
    fake_sleeper: FakeSleeperAPI, client: SleeperClient
) -> None:
    """Sleeper documents league types 0, 1 and 2. The first real crawl met a 3 in 327
    leagues; ``league_kind`` can only call that "redraft", so the number is kept and
    the dataset decides."""
    plain = add_draft(fake_sleeper, "plain", U[0:4], league_id="L-a")
    keeper = add_draft(fake_sleeper, "keeper", U[0:4], league_id="L-b", league_kind=1)
    odd = add_draft(fake_sleeper, "odd", U[0:4], league_id="L-c", league_kind=3)
    best = add_draft(fake_sleeper, "best", U[0:4], league_id="L-d")
    fake_sleeper.responses["/league/L-d"]["settings"]["best_ball"] = 1
    fake_sleeper.responses["/league/L-a"]["settings"]["best_ball"] = 0
    mock = add_draft(fake_sleeper, "mock", U[0:4], league_id=None)
    list_drafts(fake_sleeper, U[0], "2026", [plain, keeper, odd, best, mock])
    out: list[CorpusDraft] = []
    flt = CrawlFilter(seasons=("2026",), include_mocks=True)
    stats = await crawler(client, crawl_filter=flt).run([U[0]], out.append)
    kept = {d.draft_hash: d for d in out}
    assert stats.drafts_written == 5

    def of(name: str) -> CorpusDraft:
        return kept[str(HASH(name))]

    assert [of(n).platform_league_type for n in ("plain", "keeper", "odd", "mock")] == [
        0,
        1,
        3,
        None,
    ]
    assert [of(n).best_ball for n in ("plain", "keeper", "best", "mock")] == [
        False,
        None,
        True,
        None,
    ]
    assert of("odd").league_kind is LeagueKind.GUILLOTINE  # type 3: kept, not trained on
    any_size = DatasetConfig(min_teams=2)
    assert left_out_reason(of("odd"), any_size) == "guillotine league"
    assert left_out_reason(of("plain"), any_size) is None
    assert left_out_reason(of("best"), any_size) is None


async def test_without_the_league_nothing_is_claimed_about_it(
    fake_sleeper: FakeSleeperAPI, client: SleeperClient
) -> None:
    add = add_draft(fake_sleeper, "d", U[0:4], league_id="L-a", league_kind=3)
    list_drafts(fake_sleeper, U[0], "2026", [add])
    out: list[CorpusDraft] = []
    await crawler(client, fetch_league=False).run([U[0]], out.append)
    assert out[0].platform_league_type is None
    assert out[0].best_ball is None


# ------------------------------------------------------- saying what was wrong


async def test_one_unreadable_entry_does_not_lose_the_rest_of_a_users_list(
    fake_sleeper: FakeSleeperAPI, client: SleeperClient
) -> None:
    good = add_draft(fake_sleeper, "good", U[0:4], league_id="L-a")
    list_drafts(fake_sleeper, U[0], "2026", [good])
    listed = fake_sleeper.responses[f"/user/{U[0]}/drafts/nfl/2026"]
    listed.insert(0, {"draft_id": {"oops": U[5]}, "status": "complete"})
    listed.append("not even an object")
    # Labels are only a hint: junk there is "not given", not an unreadable entry.
    listed[1]["metadata"] = ["junk"]
    out: list[CorpusDraft] = []
    stats = await crawler(client).run([U[0]], out.append)
    assert [d.draft_hash for d in out] == [HASH("good")]
    assert stats.skipped["bad list entry"] == 2
    assert stats.skipped["bad payload"] == 0
    assert sum(stats.problems.values()) == 2
    assert U[5] not in stats.summary()


async def test_the_summary_says_what_was_wrong_with_rejected_answers(
    fake_sleeper: FakeSleeperAPI, client: SleeperClient
) -> None:
    drafts = [add_draft(fake_sleeper, f"d{n}", U[0:4], league_id=f"L-{n}") for n in range(4)]
    for n in range(3):  # the same thing wrong in three drafts, at different picks
        picks = fake_sleeper.responses[f"/draft/d{n}/picks"]
        del picks[n]["pick_no"]
        picks[n]["round"] = {"secret": f"value-{n}"}
    fake_sleeper.responses["/league/L-3"]["roster_positions"] = []
    fake_sleeper.responses["/draft/d3"]["settings"] = {"teams": 4, "rounds": 2}
    list_drafts(fake_sleeper, U[0], "2026", drafts)
    stats = await crawler(client).run([U[0]], lambda d: None)
    assert stats.skipped["bad payload"] == 3
    assert stats.skipped["unusable"] == 1
    picks_problem = (
        "UnexpectedPayloadError: could not parse Sleeper picks "
        "(N problems: N.pick_no missing; N.round int_type)"
    )
    assert stats.problems == {
        picks_problem: 3,
        "UnexpectedPayloadError: draft has no roster positions": 1,
    }
    summary = stats.summary()
    assert f"Most common problems: 3 x {picks_problem}; 1 x UnexpectedPayloadError" in summary
    assert "secret" not in summary
    assert "value-" not in summary


def test_a_problem_is_described_without_anything_from_the_payload() -> None:
    text = problem_kind(ValueError("pick 137 has team 13 > 12"))
    assert text == "ValueError: pick N has team N > N"
    quoted = problem_kind(UnexpectedPayloadError("unknown Sleeper draft type 'Bob's league'"))
    assert "Bob" not in quoted
    assert problem_kind(KeyError("900000000000042")) == "KeyError: '...'"
    long = problem_kind(ValueError("x" * 500 + "\nsecond line with 'a name'"))
    assert len(long) < 200
    assert "second line" not in long
    assert user_id(7) not in problem_kind(ValueError(f"no slot for {user_id(7)}"))


def test_the_kinds_of_problem_kept_are_bounded() -> None:
    stats = CrawlStats()
    for n in range(MAX_PROBLEM_KINDS + 25):
        stats.note_problem(ValueError(f"problem {'x' * n}"))
    stats.note_problem(ValueError("problem x"))
    assert len(stats.problems) == MAX_PROBLEM_KINDS + 1
    assert stats.problems["other"] == 25
    assert stats.problems["ValueError: problem x"] == 2
    assert CrawlStats(stop_reason="done").summary().endswith("Skipped: none.")


@pytest.mark.parametrize(
    ("kwargs", "message"),
    [
        ({"seasons": ()}, "season"),
        ({"seasons": ("2026",), "min_teams": 1}, "min_teams"),
        ({"seasons": ("2026",), "min_teams": 10, "max_teams": 8}, "min_teams"),
        ({"seasons": ("2026",), "dynasty_only": True}, "dynasty"),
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


# ------------------------------------------------- board size, order, scoring table


async def test_a_wrong_size_in_the_users_list_costs_no_call(
    fake_sleeper: FakeSleeperAPI, client: SleeperClient
) -> None:
    """When the list carries a draft's settings, a board of the wrong size or depth is
    dropped from the list alone."""
    deep = add_draft(fake_sleeper, "deep", U[0:4], league_id="L-a", rounds=25)
    big = add_draft(fake_sleeper, "big", U[0:4], league_id="L-b")
    normal = add_draft(fake_sleeper, "normal", U[0:4], league_id="L-c")
    list_drafts(fake_sleeper, U[0], "2026", [deep, big, normal])
    listed = fake_sleeper.responses[f"/user/{U[0]}/drafts/nfl/2026"]
    listed[0]["settings"] = {"teams": 4, "rounds": 25}
    listed[1]["settings"] = {"teams": "40", "rounds": 2}  # numbers may come as text
    listed[2]["settings"] = {"teams": 4, "rounds": 2, "slots_qb": 1}
    flt = CrawlFilter(seasons=("2026",), max_rounds=22)
    out: list[CorpusDraft] = []
    stats = await crawler(client, crawl_filter=flt).run([U[0]], out.append)
    assert stats.skipped["deep board"] == 1
    assert stats.skipped["team count"] == 1
    assert calls_about(fake_sleeper, "deep", "L-a") == []
    assert calls_about(fake_sleeper, "big", "L-b") == []
    assert [d.draft_hash for d in out] == [HASH("normal")]
    assert (stats.listed_drafts, stats.listed_with_size) == (3, 3)
    assert "Board size in the list for 3 of 3 listed drafts" in stats.summary()


async def test_odd_settings_in_the_list_read_as_not_given(
    fake_sleeper: FakeSleeperAPI, client: SleeperClient
) -> None:
    draft = add_draft(fake_sleeper, "d", U[0:4], league_id="L-a")
    list_drafts(fake_sleeper, U[0], "2026", [draft])
    listed = fake_sleeper.responses[f"/user/{U[0]}/drafts/nfl/2026"]
    listed[0]["settings"] = {"teams": "many", "rounds": None}
    out: list[CorpusDraft] = []
    stats = await crawler(client).run([U[0]], out.append)
    assert len(out) == 1
    assert (stats.listed_drafts, stats.listed_with_size) == (1, 0)
    assert stats.skipped["bad list entry"] == 0


async def test_a_deep_board_not_in_the_list_costs_one_call(
    fake_sleeper: FakeSleeperAPI, client: SleeperClient
) -> None:
    deep = add_draft(fake_sleeper, "deep", U[0:4], league_id="L-a", rounds=25)
    list_drafts(fake_sleeper, U[0], "2026", [deep])  # the list carries no settings
    flt = CrawlFilter(seasons=("2026",), max_rounds=22)
    stats = await crawler(client, crawl_filter=flt).run([U[0]], lambda d: None)
    assert stats.skipped["deep board"] == 1
    assert calls_about(fake_sleeper, "deep", "L-a") == ["/draft/deep"]


async def test_deep_boards_are_kept_without_a_round_limit(
    fake_sleeper: FakeSleeperAPI, client: SleeperClient
) -> None:
    deep = add_draft(fake_sleeper, "deep", U[0:4], league_id="L-a", rounds=25)
    list_drafts(fake_sleeper, U[0], "2026", [deep])
    out: list[CorpusDraft] = []
    await crawler(client).run([U[0]], out.append)  # CrawlFilter's default: no limit
    assert [d.rounds for d in out] == [25]


async def test_a_rookie_draft_is_dropped_before_its_league_is_read(
    fake_sleeper: FakeSleeperAPI, client: SleeperClient
) -> None:
    """Fewer rounds than starting slots: a dynasty league's rookie draft. The first real
    crawl spent two calls on each of about 5,000 dynasty drafts."""
    rookie = add_draft(fake_sleeper, "rookie", U[0:4], league_id="L-a", rounds=3)
    fake_sleeper.responses["/draft/rookie"]["settings"].update(
        {"slots_qb": 1, "slots_rb": 2, "slots_wr": 2, "slots_te": 1, "slots_bn": 5}
    )
    list_drafts(fake_sleeper, U[0], "2026", [rookie])
    stats = await crawler(client).run([U[0]], lambda d: None)
    assert stats.skipped["fewer rounds than starters"] == 1
    assert calls_about(fake_sleeper, "rookie", "L-a") == ["/draft/rookie"]
    assert stats.users_queued == 4


async def test_managers_of_kept_drafts_are_visited_first(
    fake_sleeper: FakeSleeperAPI, client: SleeperClient
) -> None:
    """U1 is in a dynasty draft with U5 to U7, listed first, and in a redraft with U2 to
    U4. U2 to U4 are visited before U5 to U7; nobody is left out."""
    dyn_users = [U[0], U[4], U[5], U[6]]
    red_users = [U[0], U[1], U[2], U[3]]
    dyn = add_draft(fake_sleeper, "dyn", dyn_users, league_id="L-d", league_kind=2)
    red = add_draft(fake_sleeper, "red", red_users, league_id="L-r")
    list_drafts(fake_sleeper, U[0], "2026", [dyn, red])
    for u in red_users[1:]:
        list_drafts(fake_sleeper, u, "2026", [red])
    for u in dyn_users[1:]:
        list_drafts(fake_sleeper, u, "2026", [dyn])
    stats = await crawler(client).run([U[0]], lambda d: None)
    visited = [c.split("/")[2] for c in fake_sleeper.calls if c.startswith("/user/")]
    assert visited == [U[0], *red_users[1:], *dyn_users[1:]]
    assert stats.users_set_back == 3
    assert stats.stop_reason == "no more users to visit"


async def test_the_leagues_scoring_table_is_kept(
    fake_sleeper: FakeSleeperAPI, client: SleeperClient
) -> None:
    build_graph(fake_sleeper)
    fake_sleeper.responses["/league/L-secret-1"]["scoring_settings"] = {
        "rec": 0.5,
        "pass_td": 6.0,
    }
    out: dict[str, CorpusDraft] = {}
    flt = CrawlFilter(seasons=("2026",), include_mocks=True)
    await crawler(client, crawl_filter=flt).run([U[0]], lambda d: out.__setitem__(d.draft_hash, d))
    d1 = out[str(HASH("D1"))]
    assert d1.scoring_table == {"rec": 0.5, "pass_td": 6.0}
    assert d1.ppr == 0.5
    assert out[str(HASH("M1"))].scoring_table is None  # a mock has only its label
    assert CorpusDraft.model_validate_json(d1.model_dump_json()) == d1


async def test_summary_gives_the_yield_per_thousand_calls(
    fake_sleeper: FakeSleeperAPI, client: SleeperClient
) -> None:
    build_graph(fake_sleeper)
    stats = await crawler(client).run([U[0]], lambda d: None)
    expected = round(1000 * stats.drafts_written / stats.calls)
    assert f"({expected} drafts per 1,000)" in stats.summary()
    assert CrawlStats().summary().count("(0 drafts per 1,000)") == 1


def test_round_limit_must_be_positive() -> None:
    with pytest.raises(ValueError, match="max_rounds"):
        CrawlFilter(seasons=("2026",), max_rounds=0)


# ------------------------------------------------------------------ dynasty crawls

DYNASTY_ONLY = CrawlFilter(
    seasons=("2026",),
    league_kinds=frozenset({LeagueKind.REDRAFT, LeagueKind.KEEPER, LeagueKind.DYNASTY}),
    dynasty_only=True,
)


def _rookie_board(fake: FakeSleeperAPI, draft_id: str, **kwargs: object) -> dict[str, object]:
    """A three-round board in a league that starts six: a rookie draft's shape."""
    draft = add_draft(fake, draft_id, U[0:4], rounds=3, **kwargs)  # type: ignore[arg-type]
    fake.responses[f"/draft/{draft_id}"]["settings"].update(
        {"slots_qb": 1, "slots_rb": 2, "slots_wr": 2, "slots_te": 1, "slots_bn": 5}
    )
    return draft


async def test_a_dynasty_crawl_keeps_rookie_drafts_and_what_the_room_offered(
    fake_sleeper: FakeSleeperAPI, client: SleeperClient
) -> None:
    rookie = _rookie_board(fake_sleeper, "rookie", league_id="L-d", league_kind=2)
    fake_sleeper.responses["/draft/rookie"]["settings"]["player_type"] = 1
    list_drafts(fake_sleeper, U[0], "2026", [rookie])
    out: list[CorpusDraft] = []
    stats = await crawler(client, crawl_filter=DYNASTY_ONLY).run([U[0]], out.append)
    (kept,) = out
    assert (kept.league_kind, kept.rounds, kept.platform_player_type) == (
        LeagueKind.DYNASTY,
        3,
        1,
    )
    assert kept.is_complete
    assert stats.kept_dynasty == {"short dynasty unlabelled pool 1": 1}
    assert "Dynasty drafts kept: short dynasty unlabelled pool 1 1." in stats.summary()
    # Redraft training still never sees it.
    assert left_out_reason(kept, DatasetConfig(min_teams=2)) == "dynasty league"


async def test_a_short_board_outside_a_dynasty_league_is_still_dropped(
    fake_sleeper: FakeSleeperAPI, client: SleeperClient
) -> None:
    """A supplemental draft in a keeper league: short, but no rookie draft. It costs
    the league call, which is what tells the two apart."""
    supp = _rookie_board(fake_sleeper, "supp", league_id="L-k", league_kind=1)
    list_drafts(fake_sleeper, U[0], "2026", [supp])
    out: list[CorpusDraft] = []
    stats = await crawler(client, crawl_filter=DYNASTY_ONLY).run([U[0]], out.append)
    assert out == []
    assert stats.skipped["fewer rounds than starters"] == 1
    assert calls_about(fake_sleeper, "supp", "L-k") == ["/draft/supp", "/league/L-k"]


async def test_a_dynasty_crawl_drops_redraft_but_keeps_startups_on_dynasty_rankings(
    fake_sleeper: FakeSleeperAPI, client: SleeperClient
) -> None:
    redraft = add_draft(fake_sleeper, "redraft", U[0:4], league_id="L-r")
    keeper = add_draft(fake_sleeper, "keeper", U[0:4], league_id="L-k", league_kind=1)
    startup = add_draft(fake_sleeper, "startup", U[0:4], league_id="L-s")
    fake_sleeper.responses["/draft/startup"]["metadata"] = {"scoring_type": "dynasty_2qb"}
    dyn = add_draft(fake_sleeper, "dyn", U[0:4], league_id="L-d", league_kind=2)
    list_drafts(fake_sleeper, U[0], "2026", [redraft, keeper, startup, dyn])
    out: list[CorpusDraft] = []
    stats = await crawler(client, crawl_filter=DYNASTY_ONLY).run([U[0]], out.append)
    assert {d.draft_hash for d in out} == {HASH("startup"), HASH("dyn")}
    assert stats.skipped["not dynasty"] == 2
    assert stats.kept_dynasty == {
        "full redraft labelled pool ?": 1,
        "full dynasty unlabelled pool ?": 1,
    }
    # Their picks were never read.
    assert "/draft/redraft/picks" not in fake_sleeper.calls
    assert "/draft/keeper/picks" not in fake_sleeper.calls


async def test_a_dynasty_crawl_visits_dynasty_managers_first(
    fake_sleeper: FakeSleeperAPI, client: SleeperClient
) -> None:
    """The mirror of the redraft order: managers met in a kept (dynasty) draft come
    before those met only in redraft leagues."""
    dyn_users = [U[0], U[4], U[5], U[6]]
    red_users = [U[0], U[1], U[2], U[3]]
    red = add_draft(fake_sleeper, "red", red_users, league_id="L-r")
    dyn = add_draft(fake_sleeper, "dyn", dyn_users, league_id="L-d", league_kind=2)
    list_drafts(fake_sleeper, U[0], "2026", [red, dyn])
    for u in red_users[1:]:
        list_drafts(fake_sleeper, u, "2026", [red])
    for u in dyn_users[1:]:
        list_drafts(fake_sleeper, u, "2026", [dyn])
    await crawler(client, crawl_filter=DYNASTY_ONLY).run([U[0]], lambda d: None)
    visited = [c.split("/")[2] for c in fake_sleeper.calls if c.startswith("/user/")]
    assert visited == [U[0], *dyn_users[1:], *red_users[1:]]
