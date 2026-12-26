"""Start the slowest test files first, and split the files between CI's four test runners.

CI runs ``pytest -n auto --dist loadfile``: a file stays on one worker. Left to itself,
xdist hands files out by how many tests they hold, so a file with few but slow tests
starts last and the other workers sit idle while it runs (about 50 s of 500 s, 12-22).
With ``--no-loadscope-reorder`` (pyproject) it hands them out in collection order, and
this puts the slow files at the front.

``OTC_TEST_SHARD=1/4`` keeps only the files of the first of four shards (backend.yml).
Every file is in exactly one shard, listed here or not.
"""

import zlib

# Seconds per file (summed over its tests, full suite with coverage on four workers,
# 23 December), slowest first. Only the order and the balance of the shards depend on
# this: a file left off it still runs, in one shard picked by its name. List every file of
# 4 s or more: the many small ones left to their names even out on their own. The old
# list (34 files) left the four parts at 304, 461, 471 and 395 s of tests, the slowest
# part ending after 138 s of four workers: now about 105 s for each.
HEAVY_FILES = {
    "unit/test_try_draft.py": 140,
    "unit/test_prediction_seats.py": 81,
    "unit/test_prediction_pipeline.py": 68,
    "unit/test_prediction_pipeline_commands.py": 63,
    "unit/test_prediction_switching_use.py": 62,
    "unit/test_prediction_history_check.py": 55,
    "unit/test_prediction_pipeline_splits.py": 53,
    "unit/test_prediction_history_recovery.py": 51,
    "unit/test_in_season.py": 42,
    "unit/test_in_season_version.py": 40,
    "unit/test_recommend_whole_draft.py": 40,
    "unit/test_sanity_auction.py": 38,
    "unit/test_trade_finder.py": 38,
    "unit/test_in_season_espn.py": 37,
    "unit/test_rewind_api.py": 36,
    "unit/test_espn_league_real.py": 36,
    "unit/test_backtest_whole.py": 32,
    "unit/test_sanity.py": 31,
    "unit/test_api.py": 27,
    "unit/test_league_copies.py": 26,
    "unit/test_sleeper_live_leagues.py": 23,
    "unit/test_espn_names_across_tabs.py": 23,
    "unit/test_prediction_training.py": 22,
    "unit/test_backtest.py": 19,
    "unit/test_planner.py": 17,
    "unit/test_espn_season_over.py": 17,
    "unit/test_prediction_evaluate.py": 16,
    "unit/test_prediction_memo.py": 16,
    "fuzz/test_fuzz_espn.py": 14,
    "unit/test_backtest_auction.py": 14,
    "unit/test_trade_espn_finder.py": 14,
    "unit/test_waiver_small_moves.py": 14,
    "unit/projection/test_harness.py": 13,
    "fuzz/test_fuzz_advice.py": 13,
    "unit/test_cli.py": 12,
    "unit/test_wednesday_forecast.py": 12,
    "fuzz/test_fuzz_engine.py": 11,
    "unit/test_finished_league_after_the_waivers_read.py": 11,
    "unit/test_inseason_captures.py": 11,
    "unit/test_prediction_room.py": 10,
    "unit/test_recommend_auction_plan.py": 10,
    "unit/test_sessions_planning.py": 10,
    "unit/test_dynasty_trades.py": 9,
    "unit/news/test_extract.py": 9,
    "unit/news/test_gdelt.py": 9,
    "unit/test_league_imports.py": 9,
    "unit/test_rewind.py": 9,
    "unit/test_season_over_pins.py": 8,
    "unit/test_trade_offers.py": 8,
    "unit/projection/test_usage.py": 7,
    "unit/test_api_espn.py": 7,
    "unit/test_espn_rematch.py": 7,
    "unit/test_lineups.py": 7,
    "unit/test_season_crawl.py": 7,
    "unit/test_api_waivers.py": 6,
    "unit/nflverse/test_check_cli.py": 6,
    "unit/test_api_practice.py": 6,
    "unit/test_channel_advice.py": 6,
    "unit/test_espn_injury_news.py": 6,
    "unit/test_prediction_formats.py": 6,
    "unit/test_sleeper_team_names.py": 6,
    "unit/test_trades_api.py": 6,
    "unit/news/test_score2026.py": 5,
    "unit/projection/test_games.py": 5,
    "unit/test_lineup_api.py": 5,
    "unit/test_prediction_archetypes.py": 5,
    "unit/test_prediction_switching.py": 5,
    "unit/test_report_simulate.py": 5,
    "unit/test_waiver_guillotine_backtest.py": 5,
    "fuzz/test_fuzz_sleeper.py": 4,
    "unit/news/test_leakcheck.py": 4,
    "unit/test_alerts_all_leagues.py": 4,
    "unit/test_api_draft_report.py": 4,
    "unit/test_jobs.py": 4,
    "unit/test_waiver_resting.py": 4,
}

# The first shard's job also formats, lints and type-checks, in seconds of its four
# workers' time: about 5 s with main's type-check cache, 30 s without (12-23).
FIRST_SHARD_EXTRA = 40


def shard_of(name: str, shards: int) -> int:
    """Which shard (from 1) runs the test file ``name`` (relative to tests/)."""
    load = [FIRST_SHARD_EXTRA] + [0] * (shards - 1)
    for listed, seconds in HEAVY_FILES.items():
        lightest = load.index(min(load))
        if listed == name:
            return lightest + 1
        load[lightest] += seconds
    return zlib.crc32(name.encode()) % shards + 1
