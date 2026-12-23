"""The league-season crawler (waiver backtest data), its converter and its storage."""

from __future__ import annotations

import gzip
import itertools
import json
import logging
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

import pytest

from ontheclock import cli
from ontheclock.adapters.sleeper import SleeperClient
from ontheclock.adapters.sleeper.season_crawl import (
    MAX_SEED_DRAFTS,
    SeasonCrawlFilter,
    SeasonCrawlLimits,
    SleeperSeasonCrawler,
)
from ontheclock.adapters.sleeper.seasons import (
    SeasonProblems,
    last_week,
    to_league_season,
    transaction_from,
)
from ontheclock.inseason.seasons import (
    SEASON_VERSION,
    LeagueKindCode,
    LeagueSeason,
    SeasonTooNewError,
    TransactionStatus,
    TransactionType,
    read_league_hashes,
    read_seasons,
    to_minute,
    write_seasons,
)
from ontheclock.prediction.corpus import UserHasher, shard_files
from ontheclock.prediction.forget import ForgottenList, forget_corpus
from tests.conftest import FakeSleeperAPI
from tests.season_graph import (
    SECRET_NOTE,
    add_league,
    league_json,
    list_leagues,
    matchups_json,
    picks_json,
    rosters_json,
    transactions_json,
    user_id,
)

HASH = UserHasher(b"0123456789abcdef-test-salt")
U = [user_id(n) for n in range(1, 30)]
# Real Sleeper league ids are 18 or 19 digits (what log redaction looks for).
L1001, L1002, L1003, L1004, L1005, L1006, L1007, L5001 = (
    f"118000000000{n:07d}" for n in (1001, 1002, 1003, 1004, 1005, 1006, 1007, 5001)
)


async def _no_sleep(_: float) -> None:
    return None


@pytest.fixture
async def client(fake_sleeper: FakeSleeperAPI) -> AsyncIterator[SleeperClient]:
    async with SleeperClient(sleep=_no_sleep, backoff_seconds=0, max_attempts=1) as c:
        yield c


def _filter(**kwargs: object) -> SeasonCrawlFilter:
    base: dict[str, object] = {"seasons": ("2025",), "min_teams": 4, "max_teams": 16}
    return SeasonCrawlFilter(**(base | kwargs))  # type: ignore[arg-type]


def _crawler(
    client: SleeperClient,
    *,
    crawl_filter: SeasonCrawlFilter | None = None,
    limits: SeasonCrawlLimits | None = None,
    **kwargs: Any,
) -> SleeperSeasonCrawler:
    return SleeperSeasonCrawler(
        client, HASH, crawl_filter=crawl_filter or _filter(), limits=limits, **kwargs
    )


def _one_season(**kwargs: object) -> LeagueSeason:
    owners = U[:4]
    league = league_json(L5001, owners, **kwargs)  # type: ignore[arg-type]
    weeks = {
        w: (matchups_json(4, w), transactions_json(w, owners[0]))
        for w in range(1, last_week(league, max_week=18) + 1)
    }
    return to_league_season(
        league,
        rosters_json(owners),
        weeks,
        hasher=HASH,
        draft={"type": "snake", "status": "complete", "settings": {"rounds": 2}},
        picks=picks_json("D", owners),
    )


# -------------------------------------------------------------------- converter


def test_a_season_reads_whole() -> None:
    season = _one_season()
    assert season.kind is LeagueKindCode.REDRAFT
    assert season.teams == 4
    assert season.is_faab
    assert season.faab_budget == 100
    assert [w.week for w in season.weeks] == [1, 2, 3]  # stops at the last scored week
    assert season.previous_league_hash is None  # "0" means no earlier season
    assert season.draft is not None
    assert len(season.draft.picks) == 8
    assert season.draft.picks[0].roster_id == 1
    team = season.rosters[2]
    assert (team.wins, team.losses, team.points_for) == (2, 1, 302.25)
    assert team.owner_hash == HASH(U[2])
    week = season.weeks[0]
    assert len(week.teams) == 4
    assert week.teams[1].player_points["110"] == 10.0
    assert week.teams[0].matchup_id == week.teams[1].matchup_id == 1


def test_claims_bids_and_trades_keep_what_the_backtest_needs() -> None:
    moves = _one_season().weeks[0].transactions
    assert len(moves) == 4  # the pending claim is not something that happened
    won, lost = (m for m in moves if m.type is TransactionType.WAIVER)
    assert (won.status, won.bid, won.adds, won.drops) == (
        TransactionStatus.COMPLETE, 18, {"500": 1}, {"100": 1},
    )  # fmt: skip
    assert (lost.status, lost.bid, lost.adds) == (TransactionStatus.FAILED, 12, {"500": 2})
    trade = next(m for m in moves if m.type is TransactionType.TRADE)
    assert trade.roster_ids == (1, 2)
    assert trade.budget_moves[0].amount == 5
    assert trade.traded_draft_picks == 1
    free = next(m for m in moves if m.type is TransactionType.FREE_AGENT)
    assert free.bid is None
    assert free.processed_min == 1_757_200_000_000 // 60_000
    # In the order they took effect: the waiver run before the later free agent add.
    assert [m.processed_min for m in moves] == sorted(m.processed_min or 0 for m in moves)


def test_nothing_that_names_a_person_or_league_is_stored() -> None:
    text = _one_season().model_dump_json()
    for raw in [*U[:4], L5001, SECRET_NOTE, "Secret League Name", "creator", "consenter"]:
        assert raw not in text


@pytest.mark.parametrize(
    "raw",
    [
        None,
        "text",
        {"type": "waiver", "status": "complete", "leg": 99},
        {"type": "mystery", "status": "complete", "leg": 1},
        {"type": "waiver", "status": "pending", "leg": 1},
    ],
)
def test_an_odd_transaction_is_left_out_and_counted(raw: object) -> None:
    problems = SeasonProblems()
    assert transaction_from(raw, problems) is None
    assert sum(problems.values()) == 1


@pytest.mark.parametrize("field", ["roster_ids", "waiver_budget"])
@pytest.mark.parametrize("value", [7, 2.5, True])
def test_a_number_where_a_list_belongs_is_read_as_none(field: str, value: object) -> None:
    """``raw.get(field) or []`` once iterated a number: a TypeError that gave the
    league's report card a 500."""
    raw = {"type": "trade", "status": "complete", "leg": 1, "roster_ids": [1, 2], field: value}
    move = transaction_from(raw, SeasonProblems())
    assert move is not None
    assert move.budget_moves == ()
    assert move.roster_ids == (() if field == "roster_ids" else (1, 2))


def test_odd_entries_do_not_stop_a_season() -> None:
    owners = U[:4]
    league = league_json(L5001, owners)
    rosters: list[object] = [*rosters_json(owners), "junk", {"roster_id": 0}]
    matchups: list[object] = [*matchups_json(4, 1), {"roster_id": "x"}, matchups_json(4, 1)[0]]
    moves: list[object] = [{"type": "waiver", "status": "complete", "leg": 1, "adds": "bad",
                            "settings": {"waiver_bid": -3}, "created": "soon"}]  # fmt: skip
    problems = SeasonProblems()
    season = to_league_season(
        league, rosters, {1: (matchups, moves)}, hasher=HASH, problems=problems
    )
    assert len(season.rosters) == 4
    assert len(season.weeks[0].teams) == 4
    claim = season.weeks[0].transactions[0]
    assert (claim.adds, claim.bid, claim.created_min) == ({}, None, None)
    assert problems["roster unreadable"] == 2
    assert problems["matchup entry repeated"] == 1
    assert season.draft is None


def test_a_league_without_an_id_or_known_kind_is_refused() -> None:
    with pytest.raises(ValueError, match="no id"):
        to_league_season(league_json("0", U[:4]), [], {}, hasher=HASH)
    with pytest.raises(ValueError, match="known kind"):
        to_league_season(league_json("5", U[:4], kind=7), [], {}, hasher=HASH)


def test_last_week() -> None:
    assert last_week(league_json("1", U[:4], last_scored_leg=17), max_week=18) == 17
    assert last_week(league_json("1", U[:4], last_scored_leg=None), max_week=18) == 18
    assert last_week(league_json("1", U[:4], last_scored_leg=40), max_week=14) == 14
    assert last_week({"settings": None}, max_week=9) == 9


def test_to_minute() -> None:
    assert to_minute(120_000) == 2
    for odd in (None, True, -5, float("nan"), "123"):
        assert to_minute(odd) is None


# ---------------------------------------------------------------------- storage


def test_seasons_round_trip_and_resume(tmp_path: Path) -> None:
    season = _one_season()
    write_seasons(tmp_path, [season])
    assert list(read_seasons(tmp_path)) == [season]
    assert read_league_hashes(tmp_path) == {(season.league_hash, "2025")}


def test_a_cut_off_shard_keeps_what_was_written(tmp_path: Path) -> None:
    season = _one_season()
    path = write_seasons(tmp_path, [season, season])
    data = path.read_bytes()
    path.write_bytes(data[: len(data) - 20])
    assert len(list(read_seasons(tmp_path))) <= 2  # never raises


def test_a_damaged_line_is_skipped_but_a_newer_one_fails(tmp_path: Path) -> None:
    good = _one_season().model_dump_json()
    newer = json.loads(good) | {"version": SEASON_VERSION + 1}
    path = tmp_path / "seasons-x.jsonl.gz"
    with gzip.open(path, "wt") as fh:
        fh.write("{broken\n" + good + "\n")
    assert len(list(read_seasons(path))) == 1
    with gzip.open(path, "wt") as fh:
        fh.write(json.dumps(newer) + "\n")
    with pytest.raises(SeasonTooNewError):
        list(read_seasons(path))


def _seasons_of(season: str, count: int = 12) -> list[LeagueSeason]:
    made = _one_season()
    return [
        made.model_copy(update={"season": season, "league_hash": f"d{n}"}) for n in range(count)
    ]


def test_sealed_2026_leagues_are_read_only_when_asked(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    write_seasons(tmp_path, [*_seasons_of("2025"), *_seasons_of("2026")])
    with caplog.at_level("WARNING"):
        found = [(s.season, s.league_hash) for s in read_seasons(tmp_path)]
    assert [h for season, h in found if season == "2025"] == [f"d{n}" for n in range(12)]
    assert [h for season, h in found if season == "2026"] == ["d2", "d4", "d6", "d10"]
    assert [r.getMessage() for r in caplog.records] == [
        "8 sealed league seasons left out (docs/IN_SEASON_TEST_2026.md)"
    ]
    assert len(list(read_seasons(tmp_path, open_seal=True))) == 24
    # A resumed crawl still knows every league it has.
    assert len(read_league_hashes(tmp_path)) == 24


def test_forgetting_someone_keeps_the_sealed_leagues(tmp_path: Path) -> None:
    write_seasons(tmp_path / "in", _seasons_of("2026"))
    forgotten = ForgottenList(HASH)
    result = forget_corpus(tmp_path / "in", tmp_path / "out", forgotten)
    assert (result.kept, result.dropped) == (12, 0)
    assert len(list(read_seasons(tmp_path / "out", open_seal=True))) == 12


# ---------------------------------------------------------------------- crawler


def build_graph(fake: FakeSleeperAPI) -> None:
    """U0 is in league A (U0-U3) and in leagues that must be skipped; U3 is also in
    league B (U3-U6)."""
    a = add_league(fake, L1001, U[0:4])
    b = add_league(fake, L1002, U[3:7])
    skip = [
        league_json(L1003, U[0:4], status="in_season"),
        league_json(L1004, U[0:4], kind=2),
        league_json(L1005, U[0:4], best_ball=1),
        league_json(L1006, U[0:2]),
        league_json(L1007, U[0:4], season="2024"),
    ]
    list_leagues(fake, U[0], "2025", [a, *skip])
    list_leagues(fake, U[3], "2025", [a, b])


async def test_the_crawl_walks_people_and_skips_what_is_not_wanted(
    client: SleeperClient, fake_sleeper: FakeSleeperAPI
) -> None:
    build_graph(fake_sleeper)
    kept: list[LeagueSeason] = []
    stats = await _crawler(client).run([U[0]], kept.append)
    assert stats.seasons_written == 2
    assert {s.league_hash for s in kept} == {HASH(L1001), HASH(L1002)}
    assert stats.skipped["not complete"] == 1
    assert stats.skipped["kind dynasty"] == 1
    assert stats.skipped["best ball"] == 1
    assert stats.skipped["team count"] == 1
    assert stats.skipped["other season"] == 1
    assert stats.stop_reason == "no more users to visit"
    assert stats.users_visited == 7  # everyone in the kept leagues
    assert stats.transactions_written == 2 * 3 * 4
    # Skipped leagues cost no call; each kept one costs rosters, draft, picks, 2 a week.
    league_calls = [c for c in fake_sleeper.calls if c.startswith(("/league/", "/draft/"))]
    assert len(league_calls) == 2 * (3 + 2 * 3)


MOCKER = user_id(99)  # ran mocks only: no league in any season


def _mock_rooms(fake: FakeSleeperAPI, season: str, rooms: list[list[str]]) -> None:
    drafts = []
    for n, drafters in enumerate(rooms):
        draft_id = f"77{season}{n:04d}"
        drafts.append({"draft_id": draft_id, "type": "snake", "league_id": None})
        fake.responses[f"/draft/{draft_id}/picks"] = picks_json(draft_id, drafters)
    fake.responses[f"/user/{MOCKER}/drafts/nfl/{season}"] = drafts


async def test_a_seed_with_no_league_starts_from_the_people_in_its_mock_rooms(
    client: SleeperClient, fake_sleeper: FakeSleeperAPI
) -> None:
    build_graph(fake_sleeper)
    list_leagues(fake_sleeper, MOCKER, "2025", [])
    _mock_rooms(fake_sleeper, "2026", [[MOCKER, U[0], "not-an-id"]])
    # Without the seed's drafts the crawl ends at once, as the first PC run did.
    stats = await _crawler(client).run([MOCKER], lambda _: None)
    assert stats.seasons_written == 0
    assert stats.users_visited == 1
    kept: list[LeagueSeason] = []
    found = _filter(seed_draft_seasons=("2026",))
    stats = await _crawler(client, crawl_filter=found).run([MOCKER], kept.append)
    assert {s.league_hash for s in kept} == {HASH(L1001), HASH(L1002)}
    assert all("not-an-id" not in c for c in fake_sleeper.calls)


async def test_only_the_seeds_drafts_are_read_and_at_most_fifty_a_season(
    client: SleeperClient, fake_sleeper: FakeSleeperAPI
) -> None:
    build_graph(fake_sleeper)
    list_leagues(fake_sleeper, MOCKER, "2025", [])
    _mock_rooms(fake_sleeper, "2026", [[MOCKER, U[0]]] * (MAX_SEED_DRAFTS + 5))
    found = _filter(seed_draft_seasons=("2026", "2027"))  # 2027: no drafts listed (404)
    await _crawler(client, crawl_filter=found).run([MOCKER], lambda _: None)
    picks_read = [c for c in fake_sleeper.calls if c.startswith("/draft/772026")]
    assert len(picks_read) == MAX_SEED_DRAFTS
    drafts_listed = [c for c in fake_sleeper.calls if "/drafts/nfl/" in c]
    assert drafts_listed == [f"/user/{MOCKER}/drafts/nfl/2026", f"/user/{MOCKER}/drafts/nfl/2027"]


async def test_odd_seed_or_draft_ids_never_reach_a_url(
    client: SleeperClient, fake_sleeper: FakeSleeperAPI
) -> None:
    build_graph(fake_sleeper)
    list_leagues(fake_sleeper, MOCKER, "2025", [])
    _mock_rooms(fake_sleeper, "2026", [[MOCKER, U[0]]])
    drafts = fake_sleeper.responses[f"/user/{MOCKER}/drafts/nfl/2026"]
    drafts.insert(0, {"draft_id": "../../user/x"})
    found = _filter(seed_draft_seasons=("2026",))
    stats = await _crawler(client, crawl_filter=found).run(["../x", MOCKER], lambda _: None)
    assert stats.seasons_written == 2  # the good draft still leads on
    assert all(".." not in c for c in fake_sleeper.calls)
    assert [c for c in fake_sleeper.calls if "/drafts/nfl/" in c] == [
        f"/user/{MOCKER}/drafts/nfl/2026"
    ]


def test_seed_draft_seasons_must_look_like_years() -> None:
    with pytest.raises(ValueError, match="seed draft seasons"):
        _filter(seed_draft_seasons=("next",))


async def test_dynasty_and_best_ball_only_when_asked(
    client: SleeperClient, fake_sleeper: FakeSleeperAPI
) -> None:
    build_graph(fake_sleeper)
    add_league(fake_sleeper, L1004, U[0:4], kind=2)
    add_league(fake_sleeper, L1005, U[0:4], best_ball=1)
    wide = _filter(kinds=frozenset(LeagueKindCode), include_best_ball=True)
    stats = await _crawler(client, crawl_filter=wide).run([U[0]], lambda _: None)
    assert stats.seasons_written == 4


async def test_resume_skips_what_is_stored(
    client: SleeperClient, fake_sleeper: FakeSleeperAPI
) -> None:
    build_graph(fake_sleeper)
    stats = await _crawler(client).run([U[0]], lambda _: None, skip=[(HASH(L1001) or "", "2025")])
    assert stats.seasons_written == 1  # B, reached through A's managers
    assert stats.skipped["already collected"] == 1


async def test_forgotten_people_and_leagues_are_never_kept(
    client: SleeperClient, fake_sleeper: FakeSleeperAPI
) -> None:
    build_graph(fake_sleeper)
    forgotten = frozenset({HASH(U[5]) or ""})  # a manager in league B
    stats = await _crawler(client, forgotten=forgotten).run([U[0]], lambda _: None)
    assert stats.seasons_written == 1
    assert stats.skipped["forgotten"] == 1


@pytest.mark.parametrize(
    ("limits", "reason"),
    [
        (SeasonCrawlLimits(max_seasons=1), "reached 1 seasons"),
        (SeasonCrawlLimits(max_requests=5), "request budget"),
    ],
)
async def test_budgets_stop_the_crawl(
    client: SleeperClient, fake_sleeper: FakeSleeperAPI, limits: SeasonCrawlLimits, reason: str
) -> None:
    build_graph(fake_sleeper)
    stats = await _crawler(client, limits=limits).run([U[0]], lambda _: None)
    assert reason in stats.stop_reason
    assert stats.calls <= limits.max_requests


async def test_the_time_budget_and_a_cancel_stop_the_crawl(
    client: SleeperClient, fake_sleeper: FakeSleeperAPI
) -> None:
    build_graph(fake_sleeper)
    clock = itertools.count(0.0, 10.0)
    stats = await _crawler(
        client, limits=SeasonCrawlLimits(max_seconds=35), monotonic=lambda: next(clock)
    ).run([U[0]], lambda _: None)
    assert "time budget" in stats.stop_reason
    stats = await _crawler(client, should_stop=lambda: True).run([U[0]], lambda _: None)
    assert stats.stop_reason == "cancelled"
    assert stats.calls == 0


async def test_a_dead_platform_stops_the_crawl(
    client: SleeperClient, fake_sleeper: FakeSleeperAPI
) -> None:
    build_graph(fake_sleeper)
    fake_sleeper.failures.extend([503] * 50)
    stats = await _crawler(client, limits=SeasonCrawlLimits(max_consecutive_failures=3)).run(
        [U[0], U[3], U[4]], lambda _: None
    )
    assert "3 failures in a row" in stats.stop_reason
    assert stats.seasons_written == 0


async def test_odd_ids_never_reach_a_url(
    client: SleeperClient, fake_sleeper: FakeSleeperAPI
) -> None:
    league = add_league(fake_sleeper, L1001, U[0:4])
    sneaky = league | {"league_id": "../../user/x"}
    odd_draft = add_league(fake_sleeper, L1002, U[4:8], draft_id="../draft/x")
    list_leagues(fake_sleeper, U[0], "2025", [sneaky, league, odd_draft])
    kept: list[LeagueSeason] = []
    stats = await _crawler(client).run([U[0], "not-an-id"], kept.append)
    assert stats.seasons_written == 2
    assert all(".." not in c and "not-an-id" not in c for c in fake_sleeper.calls)
    no_draft = next(s for s in kept if s.league_hash == HASH(L1002))
    assert no_draft.draft is None  # the season is kept, without a draft


@pytest.mark.parametrize(
    "broken",
    ["transactions/2", "matchups/1", "rosters", "draft", "picks"],
)
async def test_a_failed_call_leaves_the_whole_season_out(
    client: SleeperClient, fake_sleeper: FakeSleeperAPI, broken: str
) -> None:
    """A season with a failed week would read as a week without claims: never stored,
    so a later run reads it again."""
    league = add_league(fake_sleeper, L1001, U[0:4])
    list_leagues(fake_sleeper, U[0], "2025", [league])
    draft_id = league["draft_id"]
    path = {
        "draft": f"/draft/{draft_id}",
        "picks": f"/draft/{draft_id}/picks",
    }.get(broken, f"/league/{L1001}/{broken}")
    fake_sleeper.broken[path] = 500
    stats = await _crawler(client).run([U[0]], lambda _: None)
    assert stats.seasons_written == 0
    if broken != "rosters":  # without rosters nothing more is read at all
        assert stats.skipped["incomplete"] == 1


async def test_an_unfinished_draft_is_kept_without_reading_its_picks(
    client: SleeperClient, fake_sleeper: FakeSleeperAPI
) -> None:
    league = add_league(fake_sleeper, L1001, U[0:4])
    draft_id = league["draft_id"]
    fake_sleeper.responses[f"/draft/{draft_id}"]["status"] = "drafting"
    list_leagues(fake_sleeper, U[0], "2025", [league])
    kept: list[LeagueSeason] = []
    await _crawler(client).run([U[0]], kept.append)
    assert [s.draft for s in kept] == [None]
    assert f"/draft/{draft_id}/picks" not in fake_sleeper.calls


async def test_a_season_with_no_games_is_skipped(
    client: SleeperClient, fake_sleeper: FakeSleeperAPI
) -> None:
    league = add_league(fake_sleeper, L1001, U[0:4])
    for week in range(1, 4):
        fake_sleeper.responses[f"/league/{L1001}/matchups/{week}"] = []
    list_leagues(fake_sleeper, U[0], "2025", [league])
    stats = await _crawler(client).run([U[0]], lambda _: None)
    assert stats.skipped["no weeks played"] == 1
    assert stats.seasons_written == 0


async def test_a_forgotten_league_or_manager_costs_no_draft_or_week_call(
    client: SleeperClient, fake_sleeper: FakeSleeperAPI
) -> None:
    build_graph(fake_sleeper)
    forgotten = frozenset({HASH(L1001) or "", HASH(U[5]) or ""})
    stats = await _crawler(client, forgotten=forgotten).run([U[0], U[3]], lambda _: None)
    assert stats.skipped["forgotten"] == 2
    assert not [c for c in fake_sleeper.calls if c.startswith("/draft/") or "/matchups/" in c]


async def test_a_forgotten_earlier_season_or_co_owner_leaves_a_season_out(
    client: SleeperClient, fake_sleeper: FakeSleeperAPI
) -> None:
    earlier = "1180000000000000077"
    co_owner = user_id(99)
    a = add_league(fake_sleeper, L1001, U[0:4], previous=earlier)
    b = add_league(fake_sleeper, L1002, U[4:8], co_owners={2: co_owner})
    list_leagues(fake_sleeper, U[0], "2025", [a, b])
    forgotten = frozenset({HASH(earlier) or "", HASH(co_owner) or ""})
    stats = await _crawler(client, forgotten=forgotten).run([U[0]], lambda _: None)
    assert stats.seasons_written == 0
    assert stats.skipped["forgotten"] == 2
    kept: list[LeagueSeason] = []
    await _crawler(client).run([U[0]], kept.append)
    co = next(s for s in kept if s.league_hash == HASH(L1002))
    assert co.rosters[1].co_owner_hashes == (HASH(co_owner),)


async def test_the_queue_of_people_is_capped(
    client: SleeperClient, fake_sleeper: FakeSleeperAPI
) -> None:
    build_graph(fake_sleeper)
    stats = await _crawler(client, limits=SeasonCrawlLimits(max_queued_users=2)).run(
        [U[0]], lambda _: None
    )
    assert stats.users_queued == 2
    assert stats.users_visited == 2


async def test_no_id_reaches_the_log(
    client: SleeperClient, fake_sleeper: FakeSleeperAPI, caplog: pytest.LogCaptureFixture
) -> None:
    build_graph(fake_sleeper)
    fake_sleeper.broken[f"/league/{L1002}/rosters"] = 500
    with caplog.at_level(logging.DEBUG):
        stats = await _crawler(client, limits=SeasonCrawlLimits(log_every=1)).run(
            [U[0]], lambda _: None
        )
    assert stats.failures == 1
    for raw in [*U[:7], L1001, L1002]:
        assert raw not in caplog.text
        assert raw not in stats.summary()


# -------------------------------------------------------------------------- CLI


def test_the_command_writes_a_shard_and_resumes(
    fake_sleeper: FakeSleeperAPI,
    capsys: pytest.CaptureFixture[str],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("ONTHECLOCK_CORPUS_SALT", raising=False)
    league = add_league(fake_sleeper, L1001, U[0:4], last_scored_leg=2)
    list_leagues(fake_sleeper, U[0], "2025", [league])
    fake_sleeper.responses["/user/seeduser"] = {"user_id": U[0], "username": "seeduser"}
    out = tmp_path / "seasons"
    args = [
        "sleeper", "seasons", "--seed", "seeduser", "--season", "2025", "--out", str(out),
        "--salt-file", str(tmp_path / "salt"), "--forgotten", str(tmp_path / "forgotten"),
        "--per-minute", "900", "--max-hours", "0.02", "--min-teams", "4",
    ]  # fmt: skip
    assert cli.main(args) == 0
    assert "1 seasons written (2 weeks, 8 transactions)" in capsys.readouterr().out
    assert cli.main(args) == 0
    captured = capsys.readouterr()
    assert "resuming: 1 seasons" in captured.err
    assert "0 seasons written" in captured.out
    assert len(list(read_seasons(out))) == 1
    for shard in shard_files(out):
        text = gzip.decompress(shard.read_bytes()).decode()
        assert L1001 not in text
        assert U[0] not in text


def _salt_args(tmp_path: Path, salt: str, *more: str) -> list[str]:
    return [
        "sleeper", "seasons", "--seed", "seeduser", "--season", "2025",
        "--out", str(tmp_path / "seasons"), "--salt-file", str(tmp_path / salt),
        "--forgotten", str(tmp_path / "forgotten"), "--per-minute", "900",
        "--max-hours", "0.02", "--min-teams", "4", *more,
    ]  # fmt: skip


def _one_league(fake_sleeper: FakeSleeperAPI) -> None:
    league = add_league(fake_sleeper, L1001, U[0:4], last_scored_leg=2)
    list_leagues(fake_sleeper, U[0], "2025", [league])
    fake_sleeper.responses["/user/seeduser"] = {"user_id": U[0], "username": "seeduser"}


def test_the_same_salt_resumes_and_the_folder_keeps_a_salt_check(
    fake_sleeper: FakeSleeperAPI, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("ONTHECLOCK_CORPUS_SALT", raising=False)
    _one_league(fake_sleeper)
    assert cli.main(_salt_args(tmp_path, "salt")) == 0
    check = (tmp_path / "seasons" / "salt-check.txt").read_text()
    assert len(check.strip()) == 16
    assert (tmp_path / "salt").read_text().strip() not in check
    assert cli.main(_salt_args(tmp_path, "salt", "--need-salt")) == 0
    assert len(list(read_seasons(tmp_path / "seasons"))) == 1  # reader ignores the file


def test_another_salt_is_refused_before_any_request(
    fake_sleeper: FakeSleeperAPI, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("ONTHECLOCK_CORPUS_SALT", raising=False)
    _one_league(fake_sleeper)
    assert cli.main(_salt_args(tmp_path, "salt")) == 0
    shards = shard_files(tmp_path / "seasons")
    calls = len(fake_sleeper.calls)
    (tmp_path / "other-salt").write_text("cd" * 32 + "\n")  # a salt file that exists
    with pytest.raises(SystemExit, match="another salt file"):
        cli.main(_salt_args(tmp_path, "other-salt"))
    assert shard_files(tmp_path / "seasons") == shards  # no new shard
    assert len(fake_sleeper.calls) == calls  # nothing was asked


def test_a_folder_with_a_mark_and_a_missing_salt_file_refuses_without_making_one(
    fake_sleeper: FakeSleeperAPI, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("ONTHECLOCK_CORPUS_SALT", raising=False)
    _one_league(fake_sleeper)
    assert cli.main(_salt_args(tmp_path, "salt")) == 0
    calls = len(fake_sleeper.calls)
    with pytest.raises(SystemExit, match="doesn't exist"):
        cli.main(_salt_args(tmp_path, "wrong-path"))
    assert not (tmp_path / "wrong-path").exists()
    assert len(fake_sleeper.calls) == calls


def test_a_first_crawl_into_a_new_folder_does_not_warn(
    fake_sleeper: FakeSleeperAPI,
    capsys: pytest.CaptureFixture[str],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("ONTHECLOCK_CORPUS_SALT", raising=False)
    _one_league(fake_sleeper)
    assert cli.main(_salt_args(tmp_path, "salt")) == 0
    assert "warning" not in capsys.readouterr().err.lower()


def test_need_salt_accepts_the_salt_in_the_environment(
    fake_sleeper: FakeSleeperAPI, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("ONTHECLOCK_CORPUS_SALT", "ab" * 32)
    _one_league(fake_sleeper)
    assert cli.main(_salt_args(tmp_path, "no-such-file", "--need-salt")) == 0
    assert not (tmp_path / "no-such-file").exists()
    assert len(list(read_seasons(tmp_path / "seasons"))) == 1


def test_an_old_folder_without_the_check_warns_and_goes_on(
    fake_sleeper: FakeSleeperAPI,
    capsys: pytest.CaptureFixture[str],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("ONTHECLOCK_CORPUS_SALT", raising=False)
    _one_league(fake_sleeper)
    assert cli.main(_salt_args(tmp_path, "salt")) == 0
    (tmp_path / "seasons" / "salt-check.txt").unlink()
    capsys.readouterr()
    assert cli.main(_salt_args(tmp_path, "salt")) == 0
    assert "warning" in capsys.readouterr().err
    assert (tmp_path / "seasons" / "salt-check.txt").is_file()


def test_need_salt_without_a_salt_refuses_and_creates_nothing(
    fake_sleeper: FakeSleeperAPI, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("ONTHECLOCK_CORPUS_SALT", raising=False)
    with pytest.raises(SystemExit, match="need-salt"):
        cli.main(_salt_args(tmp_path, "salt", "--need-salt"))
    assert not (tmp_path / "salt").exists()
    assert not (tmp_path / "seasons").exists()


@pytest.mark.parametrize(
    ("extra", "message"),
    [
        (["--per-minute", "950"], "per-minute must be"),
        (["--max-week", "19"], "max_week"),
        (["--min-teams", "20"], "min_teams"),
    ],
)
def test_the_command_refuses_bad_settings(
    fake_sleeper: FakeSleeperAPI, tmp_path: Path, extra: list[str], message: str
) -> None:
    args = ["sleeper", "seasons", "--seed", "a", "--season", "2025", "--out",
            str(tmp_path / "s"), "--salt-file", str(tmp_path / "salt"), *extra]  # fmt: skip
    with pytest.raises(SystemExit, match=message):
        cli.main(args)


def test_forget_takes_a_manager_out_of_stored_seasons(
    fake_sleeper: FakeSleeperAPI,
    capsys: pytest.CaptureFixture[str],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("ONTHECLOCK_CORPUS_SALT", "ab" * 16)
    hasher = UserHasher(bytes.fromhex("ab" * 16))
    owners = U[:4]
    league = league_json(L5001, owners)
    other = league_json(L1001, U[10:14])
    seasons = [
        to_league_season(lg, rosters_json(o), {1: (matchups_json(4, 1), [])}, hasher=hasher)
        for lg, o in ((league, owners), (other, U[10:14]))
    ]
    source = tmp_path / "seasons"
    write_seasons(source, seasons)
    args = ["sleeper", "forget", U[2], "--is-id", "--corpus", str(source),
            "--out", str(tmp_path / "v2"), "--forgotten", str(tmp_path / "f")]  # fmt: skip
    assert cli.main(args) == 0
    assert "1 season kept, 1 season left out" in capsys.readouterr().out
    assert [s.league_hash for s in read_seasons(tmp_path / "v2")] == [hasher(L1001)]
    # A co-owner counts like the manager.
    co = to_league_season(
        other, rosters_json(U[10:14], {3: U[20]}), {1: (matchups_json(4, 1), [])}, hasher=hasher
    )
    write_seasons(tmp_path / "co", [co])
    args = ["sleeper", "forget", U[20], "--is-id", "--corpus", str(tmp_path / "co"),
            "--out", str(tmp_path / "co-v2"), "--forgotten", str(tmp_path / "f")]  # fmt: skip
    assert cli.main(args) == 0
    assert "0 seasons kept, 1 season left out" in capsys.readouterr().out


def test_season_and_draft_shards_are_never_mixed(
    fake_sleeper: FakeSleeperAPI, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from ontheclock.prediction.corpus import CorpusWriter

    monkeypatch.setenv("ONTHECLOCK_CORPUS_SALT", "ab" * 16)
    mixed = tmp_path / "mixed"
    write_seasons(mixed, [_one_season()])
    CorpusWriter.new_shard(mixed, prefix="sleeper").close()
    fake_sleeper.responses["/user/seeduser"] = {"user_id": U[0], "username": "seeduser"}
    args = ["sleeper", "seasons", "--seed", "seeduser", "--season", "2025", "--out", str(mixed),
            "--forgotten", str(tmp_path / "f")]  # fmt: skip
    with pytest.raises(SystemExit, match="draft corpus shards"):
        cli.main(args)
    args = ["sleeper", "forget", U[1], "--is-id", "--corpus", str(mixed),
            "--out", str(tmp_path / "v2"), "--forgotten", str(tmp_path / "f")]  # fmt: skip
    with pytest.raises(SystemExit, match="mixes draft and season shards"):
        cli.main(args)
