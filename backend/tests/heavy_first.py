"""Start the slowest test files first, and split the files between CI's two test runners.

CI runs ``pytest -n auto --dist loadfile``: a file stays on one worker. Left to itself,
xdist hands files out by how many tests they hold, so a file with few but slow tests
starts last and the other workers sit idle while it runs (about 50 s of 500 s, 12-22).
With ``--no-loadscope-reorder`` (pyproject) it hands them out in collection order, and
this puts the slow files at the front.

``OTC_TEST_SHARD=1/2`` keeps only the files of the first of two shards (backend.yml).
Every file is in exactly one shard, listed here or not.
"""

import zlib

# Seconds per file (summed over its tests, four workers, 12-22), slowest first. Only the
# order and the balance of the shards depend on this: a file left off it still runs, in
# one shard. Add a new one that takes 20 s or more.
HEAVY_FILES = {
    "unit/test_prediction_seats.py": 148,
    "unit/test_prediction_pipeline.py": 117,
    "unit/test_prediction_pipeline_commands.py": 104,
    "unit/test_prediction_switching_use.py": 103,
    "unit/test_prediction_pipeline_splits.py": 97,
    "unit/test_prediction_history_recovery.py": 90,
    "unit/test_prediction_history_check.py": 89,
    "unit/test_api.py": 76,
    "unit/test_espn_league_real.py": 59,
    "unit/test_rewind_api.py": 53,
    "unit/test_recommend_whole_draft.py": 52,
    "unit/test_api_waivers.py": 49,
    "unit/test_sanity.py": 44,
    "unit/test_prediction_training.py": 34,
    "unit/test_backtest.py": 32,
    "unit/test_sleeper_week_reads.py": 28,
    "unit/test_prediction_memo.py": 26,
    "fuzz/test_fuzz_espn.py": 23,
    "unit/test_playoff_odds.py": 23,
    "unit/projection/test_harness.py": 21,
    "unit/test_sanity_auction.py": 21,
    "unit/test_prediction_evaluate.py": 21,
    "unit/test_cli.py": 19,
    "fuzz/test_fuzz_advice.py": 18,
    "unit/test_waiver_season_end.py": 18,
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
