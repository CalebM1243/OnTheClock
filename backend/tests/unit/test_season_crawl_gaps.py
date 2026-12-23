"""Pins found by mutation testing the in-season crawl: its stop conditions, the settings
it refuses, what a stored season keeps and what it leaves out."""

from __future__ import annotations

import argparse
import gzip
import json
from pathlib import Path
from typing import Any

import pytest

from ontheclock import cli
from ontheclock.adapters.sleeper import SleeperClient
from ontheclock.adapters.sleeper.season_crawl import SeasonCrawlFilter, SeasonCrawlLimits
from ontheclock.adapters.sleeper.seasons import (
    SeasonProblems,
    draft_from,
    last_week,
    team_week_from,
    transaction_from,
    week_from,
)
from ontheclock.inseason import seasons_cli
from ontheclock.inseason.seasons import (
    SEASON_VERSION,
    DraftRecord,
    LeagueKindCode,
    LeagueSeason,
    SeasonTooNewError,
    SeasonWriter,
    TransactionType,
    read_league_hashes,
    read_seasons,
    to_minute,
)
from tests.conftest import FakeSleeperAPI
from tests.season_graph import add_league, list_leagues, transactions_json
from tests.unit import test_season_crawl as crawl_tests
from tests.unit.test_season_crawl import L1001, L1002, L1003, U

client = crawl_tests.client


def _two_leagues(fake: FakeSleeperAPI) -> None:
    leagues = [add_league(fake, i, U[0:4]) for i in (L1001, L1002, L1003)]
    list_leagues(fake, U[0], "2025", leagues)


# ----------------------------------------------------------------------------- stops


async def test_the_season_target_is_not_passed(
    client: SleeperClient, fake_sleeper: FakeSleeperAPI
) -> None:
    _two_leagues(fake_sleeper)
    kept: list[LeagueSeason] = []
    stats = await crawl_tests._crawler(client, limits=SeasonCrawlLimits(max_seasons=1)).run(
        [U[0]], kept.append
    )
    assert (stats.seasons_written, len(kept), stats.stop_reason) == (1, 1, "reached 1 seasons")


async def test_the_request_budget_is_spent_to_the_call(
    client: SleeperClient, fake_sleeper: FakeSleeperAPI
) -> None:
    _two_leagues(fake_sleeper)
    stats = await crawl_tests._crawler(client, limits=SeasonCrawlLimits(max_requests=5)).run(
        [U[0]], lambda _: None
    )
    assert (stats.calls, len(fake_sleeper.calls)) == (5, 5)


@pytest.mark.parametrize("success", [{"sport": "nfl"}, None, "not a list"])
async def test_only_failures_in_a_row_stop_the_crawl(
    client: SleeperClient, fake_sleeper: FakeSleeperAPI, success: Any
) -> None:
    """Any answer between two failures (found, missing or unreadable) starts over."""
    if success is not None:
        fake_sleeper.responses[f"/user/{U[1]}/leagues/nfl/2025"] = success
    fake_sleeper.broken[f"/user/{U[0]}/leagues/nfl/2025"] = 503
    fake_sleeper.broken[f"/user/{U[2]}/leagues/nfl/2025"] = 503
    stats = await crawl_tests._crawler(
        client, limits=SeasonCrawlLimits(max_consecutive_failures=2)
    ).run([U[0], U[1], U[2]], lambda _: None)
    assert (stats.failures, stats.stop_reason) == (2, "no more users to visit")


async def test_the_summary_counts_what_was_seen_and_skipped(
    client: SleeperClient, fake_sleeper: FakeSleeperAPI
) -> None:
    league = add_league(fake_sleeper, L1001, U[0:4])
    list_leagues(fake_sleeper, U[0], "2025", ["junk", league])  # type: ignore[list-item]
    stats = await crawl_tests._crawler(client).run([U[0]], lambda _: None)
    assert stats.leagues_listed == 1
    assert stats.skipped["bad list entry"] == 1
    assert stats.skipped["not found"] == 3  # the other managers list no leagues
    assert "Skipped: not found 3, bad list entry 1." in stats.summary()


# -------------------------------------------------------------------------- settings


@pytest.mark.parametrize(
    "bad",
    [
        {"seasons": ()},
        {"seasons": ("25",)},
        {"kinds": frozenset()},
        {"min_teams": 1},
        {"max_teams": 33},
        {"min_teams": 12, "max_teams": 10},
        {"max_week": 0},
        {"max_week": 19},
    ],
)
def test_filter_bounds(bad: dict[str, Any]) -> None:
    with pytest.raises(ValueError, match=r"season|kind|teams|max_week"):
        SeasonCrawlFilter(**({"seasons": ("2025",)} | bad))


def test_the_widest_filter_is_allowed() -> None:
    SeasonCrawlFilter(seasons=("2025",), min_teams=2, max_teams=32, max_week=1)
    SeasonCrawlFilter(seasons=("2025",), min_teams=12, max_teams=12, max_week=18)


@pytest.mark.parametrize(
    "name",
    [
        "max_seasons",
        "max_requests",
        "max_seconds",
        "max_consecutive_failures",
        "max_queued_users",
        "log_every",
    ],
)
def test_a_limit_of_nothing_is_refused(name: str) -> None:
    with pytest.raises(ValueError, match=name):
        SeasonCrawlLimits(**{name: 0})
    SeasonCrawlLimits(**{name: 1})


@pytest.mark.parametrize("rate", ["0", "-1", "901"])
def test_the_command_keeps_to_the_request_rate(tmp_path: Path, rate: str) -> None:
    args = ["sleeper", "seasons", "--seed", "a", "--season", "2025", "--out",
            str(tmp_path), "--per-minute", rate]  # fmt: skip
    with pytest.raises(SystemExit, match="per-minute must be"):
        cli.main(args)


def test_the_command_refuses_a_file_as_its_folder(tmp_path: Path) -> None:
    out = tmp_path / "file"
    out.write_text("x", encoding="utf-8")
    args = ["sleeper", "seasons", "--seed", "a", "--season", "2025", "--out", str(out)]
    with pytest.raises(SystemExit, match="must be a directory"):
        cli.main(args)


# ------------------------------------------------------------------- what is stored


def test_a_season_with_repeated_or_disordered_rows_is_refused() -> None:
    good = crawl_tests._one_season().model_dump()
    with pytest.raises(ValueError, match="roster ids repeat"):
        LeagueSeason.model_validate(good | {"rosters": [good["rosters"][0]] * 2})
    with pytest.raises(ValueError, match="in order"):
        LeagueSeason.model_validate(good | {"weeks": list(reversed(good["weeks"]))})


def test_a_budget_is_a_faab_thing_and_weeks_are_found_by_number() -> None:
    season = crawl_tests._one_season()
    assert season.week(2) is season.weeks[1]
    assert season.week(9) is None
    priority = crawl_tests._one_season(waiver_type=0)
    assert priority.faab_budget is None


def test_times_at_the_epoch_and_before() -> None:
    assert to_minute(0) == 0
    assert to_minute(-1) is None


def test_a_writer_counts_and_refuses_after_close(tmp_path: Path) -> None:
    season = crawl_tests._one_season()
    with SeasonWriter.new_shard(tmp_path / "new" / "folder") as writer:
        writer.write(season)
        # Flushed per line: a killed run keeps it.
        with gzip.open(writer.path, "rb") as fh:
            assert fh.readline().endswith(b"\n")
        assert writer.count == 1
    with pytest.raises(ValueError, match="closed"):
        writer.write(season)


def test_strict_reading_fails_on_a_damaged_line(tmp_path: Path) -> None:
    newer = json.dumps({"version": SEASON_VERSION + 1})
    with gzip.open(tmp_path / "seasons-a.jsonl.gz", "wt", encoding="utf-8") as fh:
        fh.write("not json\n[1]\n" + json.dumps({"season": "2025"}) + "\n")
    assert read_league_hashes(tmp_path) == set()
    assert list(read_seasons(tmp_path)) == []
    with pytest.raises(ValueError, match="validation error"):
        list(read_seasons(tmp_path, skip_invalid=False))
    with gzip.open(tmp_path / "seasons-b.jsonl.gz", "wt", encoding="utf-8") as fh:
        fh.write(newer + "\n")
    with pytest.raises(SeasonTooNewError):
        list(read_seasons(tmp_path))


# ------------------------------------------------------------------ odd payloads


def test_the_last_week_is_the_last_scored_one_in_range() -> None:
    for scored, expected in [(1, 1), (18, 18), (0, 18), (19, 18)]:
        assert last_week({"settings": {"last_scored_leg": scored}}, max_week=18) == expected


def test_waiver_bids_and_budget_moves_out_of_range_are_dropped() -> None:
    claim, _, _, trade, _ = transactions_json(2, U[0])
    for bid, kept in [(0, 0), (-1, None)]:
        move = transaction_from(claim | {"settings": {"waiver_bid": bid}}, SeasonProblems())
        assert move is not None
        assert move.bid == kept
    budget = [
        {"sender": 1, "receiver": 2, "amount": 0},
        {"sender": 0, "receiver": 2, "amount": 5},
        {"sender": 1, "receiver": 2, "amount": -1},
        {"sender": 1, "receiver": 2},
    ]
    move = transaction_from(trade | {"waiver_budget": budget}, SeasonProblems())
    assert move is not None
    assert [(m.amount) for m in move.budget_moves] == [0]
    assert (move.week, move.traded_draft_picks, move.type) == (2, 1, TransactionType.TRADE)
    bare = transaction_from(
        trade | {"leg": None, "draft_picks": None, "roster_ids": [None, 1]}, SeasonProblems()
    )
    assert bare is not None
    assert (bare.week, bare.traded_draft_picks, bare.roster_ids) == (0, 0, (1,))


def test_unused_transactions_are_counted_by_why() -> None:
    claim = transactions_json(1, U[0])[0]
    problems = SeasonProblems()
    assert transaction_from(claim | {"type": "new_kind"}, problems) is None
    assert transaction_from(claim | {"status": "pending"}, problems) is None
    assert problems == {"transaction type not used": 1, "transaction status not used": 1}


def test_a_week_lists_moves_in_the_order_they_happened() -> None:
    claim = transactions_json(1, U[0])[0]
    late = claim | {"status_updated": 1_757_500_000_000, "roster_ids": [1]}
    early = claim | {"status_updated": 1_757_000_000_000, "roster_ids": [2]}
    week = week_from(1, [], [late, early], SeasonProblems())
    assert [m.roster_ids for m in week.transactions] == [(2,), (1,)]


def test_unreadable_entries_are_left_out_and_counted() -> None:
    problems = SeasonProblems()
    assert team_week_from({"roster_id": 0}, problems) is None
    assert problems["matchup entry unreadable"] == 1
    draft = {"type": "snake", "status": "complete", "settings": {"rounds": 2}}
    picks = [
        "junk",
        {"pick_no": 2, "round": 1, "player_id": "b", "metadata": {"amount": "7"}},
        {"pick_no": 1, "round": 1, "player_id": "a"},
        {"pick_no": 0, "round": 1, "player_id": "c"},
        {"pick_no": 3, "round": -1, "player_id": "c"},
    ]
    record = draft_from(draft, picks, problems)
    assert record is not None
    assert [(p.pick_no, p.player_id, p.amount) for p in record.picks] == [
        (1, "a", None),
        (2, "b", None),  # a snake draft has no prices
    ]
    assert problems["draft pick unreadable"] == 2
    for broken in (draft | {"status": "drafting"}, draft | {"settings": {}}, draft | {"type": 1}):
        assert draft_from(broken, picks, problems) is None
    assert problems["draft not complete"] == 3
    auction = draft_from(draft | {"type": "auction"}, picks, problems)
    assert auction is not None
    assert [p.amount for p in auction.picks] == [None, 7]


def test_dynasty_leagues_are_crawled_only_when_the_command_asks() -> None:
    args = argparse.Namespace(
        season=["2025"], min_teams=8, max_teams=16, include_best_ball=False, max_week=18,
        seed_draft_season=[], include_dynasty=False,
    )  # fmt: skip
    assert LeagueKindCode.DYNASTY not in seasons_cli._filter(args).kinds
    args.include_dynasty = True
    assert LeagueKindCode.DYNASTY in seasons_cli._filter(args).kinds


async def test_other_sports_are_skipped_and_dropped_rows_are_reported(
    client: SleeperClient, fake_sleeper: FakeSleeperAPI
) -> None:
    league = add_league(fake_sleeper, L1001, U[0:4], last_scored_leg=1)
    fake_sleeper.responses[f"/league/{L1001}/matchups/1"].append({"roster_id": None})
    basketball = add_league(fake_sleeper, L1002, U[0:4]) | {"sport": "nba"}
    list_leagues(fake_sleeper, U[0], "2025", [basketball, league])
    stats = await crawl_tests._crawler(client).run([U[0]], lambda _: None)
    assert (stats.seasons_written, stats.skipped["not nfl"]) == (1, 1)
    assert "Most common problems: 1 x matchup entry unreadable;" in stats.summary()


def test_a_draft_keeps_the_minute_it_started() -> None:
    problems = SeasonProblems()
    base = {"type": "snake", "status": "complete", "settings": {"rounds": 1}}
    picks = [{"pick_no": 1, "round": 1, "player_id": "a"}]
    ms = 1_660_000_000_000
    start = draft_from(base | {"start_time": ms, "created": ms - 9_000_000}, picks, problems)
    assert start is not None
    assert start.start_min == ms // 60_000
    # no start time: the creation time stands in; a null start time too
    for extra in (
        {"created": ms},
        {"start_time": None, "created": ms},
        {"start_time": "x", "created": ms},
    ):
        got = draft_from(base | extra, picks, problems)
        assert got is not None
        assert got.start_min == ms // 60_000
    # neither: None
    for nothing in ({}, {"start_time": None, "created": None}, {"start_time": -5}):
        none_got = draft_from(base | nothing, picks, problems)
        assert none_got is not None
        assert none_got.start_min is None
    # seconds instead of milliseconds are believed as given, like the other times
    sec = draft_from(base | {"start_time": ms // 1000}, picks, problems)
    assert sec is not None
    assert sec.start_min == ms // 1000 // 60_000


def test_a_draft_written_before_the_start_minute_still_reads() -> None:
    old = {"type": "snake", "rounds": 2, "picks": []}
    assert DraftRecord.model_validate(old).start_min is None
    new = DraftRecord(type="snake", rounds=2, start_min=27_000_000)
    assert DraftRecord.model_validate_json(new.model_dump_json()) == new
