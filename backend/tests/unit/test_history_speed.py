"""League history must not slow a draft down (Caleb, 12-14: "make sure it doesn't slow
down the picks").

Where history could cost time, and what holds each one:

* **Each pick's prediction.** Past drafts only change each manager's starting styles
  (one vector per manager); the simulation after every pick does the same work with or
  without them. Timed here with the worst case the extension sends, three seasons.
* **Reading the past drafts.** Done once per draft, in the background; predictions
  answer without waiting for it ("past drafts are still being read",
  ``test_predictions_service``).
* **Starting a feed.** The server turns three seasons into drafts when the feed starts:
  timed here. (The extension's own reads before that are bounded by
  ``HISTORY_BUDGET_MS`` in ``espn-capture.ts`` and happen once, when the draft room
  opens, never per pick.)

The bounds are loose on purpose (CI machines are slow and noisy); they catch history
becoming a real cost, not a few milliseconds.
"""

from __future__ import annotations

import statistics
import time
from collections.abc import Callable
from pathlib import Path

import numpy as np
import pytest

from ontheclock.adapters.espn.history import EspnPastSeason, past_drafts
from ontheclock.adapters.espn.players import SleeperIndex
from ontheclock.engine import DraftEngine
from ontheclock.sessions.predictions import ModelStore
from tests.conftest import FakeSleeperAPI
from tests.espn_helpers import espn_past_season, whole_list
from tests.unit.test_api_espn import FEEDS, espn_api, start_body
from tests.unit.test_espn_history import Feeds, context, read, sleeper_index_payload

SEASONS = ("2026", "2025", "2024")
"""The most the extension sends (MAX_PAST_SEASONS in clients/src/core/espn.ts)."""
REPEATS = 7


def median_seconds(work: Callable[[], object], repeats: int = REPEATS) -> float:
    times = []
    for _ in range(repeats):
        started = time.perf_counter()
        work()
        times.append(time.perf_counter() - started)
    return statistics.median(times)


@pytest.fixture
def models_dir(tmp_path: Path) -> Path:
    from tests.prediction_helpers import add_adp_season, write_sleeper_models

    folder = write_sleeper_models(tmp_path / "models")
    add_adp_season(folder, "2026/ppr")
    add_adp_season(folder, "2027/ppr")
    return folder


def three_seasons() -> list[EspnPastSeason]:
    return [EspnPastSeason.model_validate(espn_past_season(s)) for s in SEASONS]


def test_a_pick_takes_no_longer_with_three_past_seasons(models_dir: Path, tmp_path: Path) -> None:
    index = SleeperIndex.from_payload(sleeper_index_payload())
    drafts, _ = past_drafts(three_seasons(), index, league_id="424242", current_season="2027")
    priors, report = read(models_dir, tmp_path, Feeds(drafts))
    assert len(priors) == 10, report  # every manager starts from their past drafts
    ctx = context()
    predictor = ModelStore(models_dir, runs=200).predictor_for(ctx)
    engine = DraftEngine(ctx)
    manager = ctx.managers[0].platform_id

    def predict(with_history: bool) -> Callable[[], object]:
        return lambda: predictor.predict(
            engine,
            manager,
            rng=np.random.default_rng(1),
            priors=priors if with_history else {},
            history=report if with_history else None,
        )

    predict(True)()  # warm up both paths
    predict(False)()
    without = median_seconds(predict(False))
    with_history = median_seconds(predict(True))
    # The same work: within a quarter plus 50 ms of noise.
    assert with_history <= without * 1.25 + 0.05, (with_history, without)


def test_starting_a_feed_with_three_past_seasons_stays_quick(
    fake_sleeper: FakeSleeperAPI,
) -> None:
    fake_sleeper.responses["/players/nfl"] = whole_list(sleeper_index_payload())
    plain = start_body(owner_keys=True)
    with_history = {**plain, "history": [espn_past_season(s) for s in SEASONS]}
    with espn_api() as api:
        api.post(FEEDS, json=plain)  # warm up (the player list is read once)

        def start(body: dict[str, object]) -> Callable[[], object]:
            def go() -> None:
                assert api.post(FEEDS, json=body).status_code == 201

            return go

        without = median_seconds(start(plain), repeats=3)
        took = median_seconds(start(with_history), repeats=3)
    # Turning three seasons into drafts: well under a second on any machine.
    assert took - without < 0.5, (took, without)
