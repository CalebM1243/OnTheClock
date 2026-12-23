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

# Seconds per file (summed over its tests, with coverage, 23 December), slowest first.
# Only the order and the balance of the shards depend on this: a file left off it still runs, in
# one shard. Add a new one that takes 20 s or more.
HEAVY_FILES = {
    "unit/test_prediction_history_check.py": 121,
    "unit/test_prediction_seats.py": 114,
    "unit/test_prediction_switching_use.py": 114,
    "unit/test_prediction_pipeline_commands.py": 107,
    "unit/test_prediction_pipeline.py": 106,
    "unit/test_api.py": 84,
    "unit/test_prediction_history_recovery.py": 82,
    "unit/test_prediction_pipeline_splits.py": 82,
    "unit/test_sanity.py": 76,
    "unit/test_api_waivers.py": 75,
    "unit/test_recommend_whole_draft.py": 61,
    "unit/test_league_copies.py": 60,
    "unit/test_rewind_api.py": 57,
    "unit/test_in_season_version.py": 57,
    "unit/test_sanity_auction.py": 55,
    "unit/test_espn_league_real.py": 50,
    "unit/test_backtest_whole.py": 43,
    "unit/test_in_season.py": 40,
    "unit/test_prediction_evaluate.py": 37,
    "unit/test_planner.py": 37,
    "unit/test_sleeper_live_leagues.py": 36,
    "unit/test_prediction_memo.py": 35,
    "unit/projection/test_harness.py": 32,
    "fuzz/test_fuzz_espn.py": 32,
    "fuzz/test_fuzz_advice.py": 31,
    "unit/test_backtest.py": 31,
    "unit/test_sleeper_week_reads.py": 30,
    "unit/test_prediction_training.py": 29,
    "unit/test_waiver_season_end.py": 26,
    "unit/test_playoff_odds.py": 24,
    "unit/test_backtest_auction.py": 24,
    "unit/test_prediction_room.py": 22,
    "unit/test_dynasty_trades.py": 22,
    "unit/test_waiver_elimination_sleeper.py": 21,
}

# The first shard's job also formats, lints and type-checks: about a minute on four
# workers, so it takes less of the tests.
FIRST_SHARD_EXTRA = 200


def shard_of(name: str, shards: int) -> int:
    """Which shard (from 1) runs the test file ``name`` (relative to tests/)."""
    load = [FIRST_SHARD_EXTRA] + [0] * (shards - 1)
    for listed, seconds in HEAVY_FILES.items():
        lightest = load.index(min(load))
        if listed == name:
            return lightest + 1
        load[lightest] += seconds
    return zlib.crc32(name.encode()) % shards + 1
