"""Start the slowest test files first.

CI runs ``pytest -n auto --dist loadfile``: a file stays on one worker. Left to itself,
xdist hands files out by how many tests they hold, so a file with few but slow tests
starts last and the other workers sit idle while it runs (about 50 s of 500 s, 12-22).
With ``--no-loadscope-reorder`` (pyproject) it hands them out in collection order, and
this puts the slow files at the front.
"""

# Slowest first, from ``--junitxml`` times summed by file (12-22). Only the order of the
# run depends on this list: a file left off it still runs. Add a new one that takes 25 s or more.
HEAVY_FILES = (
    "unit/test_prediction_seats.py",
    "unit/test_recommend_whole_draft.py",
    "unit/test_prediction_pipeline.py",
    "unit/test_sanity.py",
    "unit/test_prediction_switching_use.py",
    "unit/test_prediction_pipeline_commands.py",
    "unit/test_prediction_history_recovery.py",
    "unit/test_prediction_history_check.py",
    "unit/test_prediction_pipeline_splits.py",
    "unit/test_api.py",
    "unit/test_espn_league_real.py",
    "unit/test_rewind_api.py",
    "unit/test_sanity_auction.py",
    "unit/test_prediction_training.py",
    "unit/test_backtest.py",
    "unit/test_api_waivers.py",
    "unit/test_prediction_evaluate.py",
    "unit/projection/test_harness.py",
)
