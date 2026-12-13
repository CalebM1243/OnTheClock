"""How fast the history start recovers for managers whose first picks go against their
history: a breakdown of the held-out history check."""

from __future__ import annotations

import json
import math

import pytest

from ontheclock.prediction.corpus import CorpusDraft
from ontheclock.prediction.history_check import HistoryCheckConfig, run_history_check
from ontheclock.prediction.history_recovery import (
    BANDS,
    GROUPS,
    DraftRecovery,
    _Cell,
    band_of,
    report_lines,
    summarise,
)
from ontheclock.prediction.models import LogitMixture
from tests.prediction_helpers import SMALL_DATASET, fast_pipeline, small_drafts
from tests.unit.test_prediction_history_check import CONFIG, shuffled_accounts

AGAINST, WITH = GROUPS


@pytest.fixture(scope="module")
def model() -> LogitMixture:
    archetypes = fast_pipeline().models["archetypes"]
    assert isinstance(archetypes, LogitMixture)
    return archetypes


@pytest.fixture(scope="module")
def drafts() -> tuple[CorpusDraft, ...]:
    return small_drafts(60)


def picks_in(recovery: dict[str, object], group: str) -> int:
    data = recovery[group]
    assert isinstance(data, dict)
    return sum(row["picks"] for row in data["bands"].values())


def test_every_later_pick_of_every_manager_is_in_one_group(
    model: LogitMixture, drafts: tuple[CorpusDraft, ...]
) -> None:
    result = run_history_check(lambda: drafts, model, CONFIG)
    recovery = result.recovery
    assert set(recovery) == set(GROUPS)
    managers = sum(recovery[g]["managers"] for g in GROUPS)
    assert managers == result.info["managers_with_history"]
    # The first two picks choose the group; every pick after them is scored once.
    later = sum(picks_in(recovery, g) for g in GROUPS)
    assert later + 2 * managers == result.info["picks_scored"]
    for group in GROUPS:
        for band, row in recovery[group]["bands"].items():
            assert band in {name for name, _, _ in BANDS}
            assert row["gap"] == pytest.approx(row["log_loss_history"] - row["log_loss_none"])
            assert 0 < row["drafts"] <= result.info["drafts_scored"]
    json.dumps(result.to_dict())


def test_managers_who_keep_their_style_are_helped_from_round_three(
    model: LogitMixture, drafts: tuple[CorpusDraft, ...]
) -> None:
    # In the synthetic corpus everyone keeps one style for life: most managers draft
    # with their history, and for them the history start keeps helping.
    recovery = run_history_check(lambda: drafts, model, CONFIG).recovery
    assert recovery[WITH]["managers"] > recovery[AGAINST]["managers"]
    first = recovery[WITH]["bands"]["rounds 3-4"]
    assert first["gap"] < 0
    assert first["gap_ci95"][1] < 0


def test_with_shuffled_accounts_more_managers_go_against_their_history(
    model: LogitMixture, drafts: tuple[CorpusDraft, ...]
) -> None:
    real = run_history_check(lambda: drafts, model, CONFIG).recovery
    control = run_history_check(lambda: shuffled_accounts(drafts), model, CONFIG).recovery

    def share(recovery: dict[str, dict[str, int]]) -> float:
        return recovery[AGAINST]["managers"] / sum(recovery[g]["managers"] for g in GROUPS)

    assert share(control) > share(real)


def test_the_report_shows_the_breakdown_before_the_verdict(
    model: LogitMixture, drafts: tuple[CorpusDraft, ...]
) -> None:
    result = run_history_check(lambda: drafts, model, CONFIG)
    lines = result.report().splitlines()
    start = lines.index(report_lines(result.recovery)[1])
    assert any(line.startswith(f"{AGAINST} (") for line in lines[start:])
    assert any(line.startswith(f"{WITH} (") for line in lines[start:])
    assert lines[-1] == result.verdict


def test_without_the_weights_as_they_are_there_is_no_breakdown(
    model: LogitMixture, drafts: tuple[CorpusDraft, ...]
) -> None:
    config = HistoryCheckConfig(dataset=SMALL_DATASET, scales=(2.0,))
    result = run_history_check(lambda: drafts, model, config)
    assert result.recovery == {}
    assert "went against" not in result.report()


def test_bands() -> None:
    assert [band_of(r) for r in (1, 2, 3, 4, 5, 8, 9, 30)] == [
        None, None, "rounds 3-4", "rounds 3-4", "rounds 5-8", "rounds 5-8",
        "rounds 9+", "rounds 9+",
    ]  # fmt: skip


def test_summary_sums_drafts_and_says_when_there_is_no_interval() -> None:
    one = DraftRecovery(
        cells={(AGAINST, "rounds 3-4"): _Cell(history=6.0, none=4.0, picks=2)},
        managers={AGAINST: 1, WITH: 3},
    )
    two = DraftRecovery(
        cells={(AGAINST, "rounds 3-4"): _Cell(history=3.0, none=3.0, picks=2)},
        managers={AGAINST: 2},
    )
    alone = summarise([one, None])
    row = alone[AGAINST]["bands"]["rounds 3-4"]
    assert (row["picks"], row["gap"]) == (2, 1.0)
    assert all(math.isnan(x) for x in row["gap_ci95"])  # one draft: no interval
    assert alone[WITH] == {"managers": 3, "bands": {}}
    assert "n/a" in "\n".join(report_lines(alone))
    both = summarise([one, two])[AGAINST]
    assert both["managers"] == 3
    assert both["bands"]["rounds 3-4"]["gap"] == pytest.approx(0.5)
    assert summarise([None, None]) == {}
    assert report_lines({}) == []
