"""How fast the history start recovers for managers whose first picks go against their
history: a breakdown of the held-out history check."""

from __future__ import annotations

import json
import math
from collections.abc import Iterator
from dataclasses import replace

import numpy as np
import pytest

from ontheclock.prediction.corpus import CorpusDraft
from ontheclock.prediction.history_check import (
    HistoryCheckConfig,
    HistoryCheckResult,
    run_history_check,
)
from ontheclock.prediction.history_recovery import (
    BANDS,
    GROUPS,
    JUDGED_PICKS,
    DraftRecovery,
    _Cell,
    _count,
    _Team,
    band_of,
    report_lines,
    summarise,
)
from ontheclock.prediction.models import LogitMixture
from ontheclock.prediction.priors import PriorConfig
from tests.prediction_helpers import SMALL_DATASET, picks_scored_once, rough_pipeline, small_drafts
from tests.unit.test_prediction_history_check import CONFIG, shuffled_accounts

AGAINST, WITH = GROUPS


# Every test here runs whole (small) pipeline fits or history checks: 8 to 19 s each
# with coverage on 4 busy workers (12-16), and CI machines run up to 1.5 times slower,
# which put several past the default 30 s limit (issue 287). Still a hang guard.
pytestmark = pytest.mark.timeout(120)


@pytest.fixture(scope="module", autouse=True)
def scored_once() -> Iterator[None]:
    with picks_scored_once():
        yield


@pytest.fixture(scope="module")
def model() -> LogitMixture:
    archetypes = rough_pipeline().models["archetypes"]
    assert isinstance(archetypes, LogitMixture)
    return archetypes


@pytest.fixture(scope="module")
def drafts() -> tuple[CorpusDraft, ...]:
    return small_drafts(60)


@pytest.fixture(scope="module")
def plain(model: LogitMixture, drafts: tuple[CorpusDraft, ...]) -> HistoryCheckResult:
    """The check with the settings as they are, run once for every test that reads it."""
    return run_history_check(lambda: drafts, model, CONFIG)


QUARTER = replace(CONFIG, baseline=(0.25, 0.6))


@pytest.fixture(scope="module")
def quarter(model: LogitMixture, drafts: tuple[CorpusDraft, ...]) -> HistoryCheckResult:
    """The same, held against a quarter of the weights."""
    return run_history_check(lambda: drafts, model, QUARTER)


def picks_in(recovery: dict[str, object], group: str) -> int:
    data = recovery[group]
    assert isinstance(data, dict)
    return sum(row["picks"] for row in data["bands"].values())


def test_every_later_pick_of_every_manager_is_in_one_group(plain: HistoryCheckResult) -> None:
    result = plain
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
    # with their history, and for them the history start keeps helping. (Twice the
    # module's drafts: on 60 the interval's upper end sat within 0.002 of zero, and a
    # refit of the small model moved it across.)
    more = small_drafts(2 * len(drafts))
    recovery = run_history_check(lambda: more, model, CONFIG).recovery
    assert recovery[WITH]["managers"] > recovery[AGAINST]["managers"]
    first = recovery[WITH]["bands"]["rounds 3-4"]
    assert first["gap"] < 0
    assert first["gap_ci95"][1] < 0


def test_with_shuffled_accounts_more_managers_go_against_their_history(
    model: LogitMixture, drafts: tuple[CorpusDraft, ...], plain: HistoryCheckResult
) -> None:
    real = plain.recovery
    control = run_history_check(lambda: shuffled_accounts(drafts), model, CONFIG).recovery

    def share(recovery: dict[str, dict[str, int]]) -> float:
        return recovery[AGAINST]["managers"] / sum(recovery[g]["managers"] for g in GROUPS)

    assert share(control) > share(real)


def test_the_report_shows_the_breakdown_before_the_verdict(plain: HistoryCheckResult) -> None:
    lines = plain.report().splitlines()
    start = lines.index(report_lines(plain.recovery)[1])
    assert any(line.startswith(f"{AGAINST} (") for line in lines[start:])
    assert any(line.startswith(f"{WITH} (") for line in lines[start:])
    assert lines[-1] == plain.verdict


def test_without_the_weights_as_they_are_there_is_no_breakdown(
    model: LogitMixture, drafts: tuple[CorpusDraft, ...]
) -> None:
    config = replace(CONFIG, scales=(2.0,))
    result = run_history_check(lambda: drafts, model, config)
    assert result.recovery == {}
    assert "went against" not in result.report()


def test_exactly_the_first_two_picks_decide_the_group_and_are_never_scored() -> None:
    assert JUDGED_PICKS == 2
    out = DraftRecovery()
    team = _Team(history=np.zeros(1), none=np.zeros(1))
    # (round, log p from history, log p from none): history is worse on picks 1 and 2
    # together (-3 vs -2), better on pick 3 alone.
    picks = [(1, -1.0, -1.0), (2, -2.0, -1.0), (3, -0.5, -4.0), (5, -1.0, -2.0)]
    for round_no, log_h, log_n in picks[:1]:
        _count(out, team, round_no, (log_h, log_n, 0.0))
    assert team.group is None  # one pick decides nothing
    assert out.managers == {}
    for round_no, log_h, log_n in picks[1:]:
        _count(out, team, round_no, (log_h, log_n, 0.0))
    assert team.group == AGAINST
    assert out.managers == {AGAINST: 1}
    # Only picks three and four are scored, each in its band; picks one and two never.
    assert out.cells[(AGAINST, "rounds 3-4")] == _Cell(history=0.5, none=4.0, picks=1)
    assert out.cells[(AGAINST, "rounds 5-8")] == _Cell(history=1.0, none=2.0, picks=1)
    assert sum(cell.picks for cell in out.cells.values()) == len(picks) - JUDGED_PICKS


def test_a_tie_on_the_first_two_picks_is_with_history() -> None:
    out = DraftRecovery()
    team = _Team(history=np.zeros(1), none=np.zeros(1))
    for round_no in (1, 2):
        _count(out, team, round_no, (-1.0, -1.0, 0.0))
    assert team.group == WITH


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


# ------------------------------------------------------------ against a baseline


def test_a_baseline_equal_to_the_weights_as_they_are_gives_no_gap(
    model: LogitMixture, drafts: tuple[CorpusDraft, ...]
) -> None:
    config = replace(CONFIG, baseline=(1.0, CONFIG.prior.max_weight))
    result = run_history_check(lambda: drafts, model, config)
    for group in GROUPS:
        for row in result.recovery[group]["bands"].values():
            assert row["gap_vs_baseline"] == pytest.approx(0.0, abs=1e-12)
    current = result.variants["all history x1"]
    assert current["vs_baseline"] == pytest.approx(0.0, abs=1e-12)
    assert "Against 'baseline x1, cap 0.6'" in result.verdict
    assert result.verdict.endswith("not a reliable gain.")


def test_a_baseline_is_scored_beside_the_weights_as_they_are(
    model: LogitMixture, drafts: tuple[CorpusDraft, ...], plain: HistoryCheckResult
) -> None:
    config = HistoryCheckConfig(dataset=SMALL_DATASET, baseline=(0.5, 0.6))
    result = run_history_check(lambda: drafts, model, config)
    # The same groups and gaps against no history: the baseline only adds columns.
    for group in GROUPS:
        assert result.recovery[group]["managers"] == plain.recovery[group]["managers"]
        for band, row in result.recovery[group]["bands"].items():
            mine = plain.recovery[group]["bands"][band]
            assert row["gap"] == pytest.approx(mine["gap"])
            assert row["gap_vs_baseline"] == pytest.approx(
                row["log_loss_history"] - row["log_loss_baseline"]
            )
    # The baseline's own row equals the x0.5 weights' row.
    assert result.variants["baseline x0.5, cap 0.6"]["log_loss"] == pytest.approx(
        result.variants["all history x0.5"]["log_loss"]
    )
    assert "vs base" in result.report()
    json.dumps(result.to_dict())


def test_skipped_drafts_are_not_scored(
    model: LogitMixture, drafts: tuple[CorpusDraft, ...]
) -> None:
    first = run_history_check(
        lambda: drafts, model, HistoryCheckConfig(dataset=SMALL_DATASET, max_targets=4)
    )
    later = run_history_check(
        lambda: drafts,
        model,
        HistoryCheckConfig(dataset=SMALL_DATASET, max_targets=4, skip_targets=4),
    )
    both = run_history_check(
        lambda: drafts, model, HistoryCheckConfig(dataset=SMALL_DATASET, max_targets=8)
    )
    assert first.info["picks_scored"] + later.info["picks_scored"] == both.info["picks_scored"]


@pytest.mark.parametrize(
    "bad", [{"skip_targets": -1}, {"baseline": (0.0, 0.6)}, {"baseline": (1.0, 1.0)}]
)
def test_bad_settings_are_refused(bad: dict[str, object]) -> None:
    with pytest.raises(ValueError, match=r"skip_targets|baseline"):
        HistoryCheckConfig(dataset=SMALL_DATASET, **bad)  # type: ignore[arg-type]


def test_the_weights_against_the_baseline_is_the_difference_of_their_rows(
    quarter: HistoryCheckResult,
) -> None:
    rows = quarter.variants
    current, base = rows["all history x1"], rows["baseline x0.25, cap 0.6"]
    # Negative when the weights as they are predict better than the baseline.
    assert current["vs_baseline"] == pytest.approx(current["log_loss"] - base["log_loss"])
    low, high = current["vs_baseline_ci95"]
    assert low <= current["vs_baseline"] <= high


@pytest.mark.parametrize(("interval", "says"), [((-0.2, -0.1), "a reliable gain."),
                                                ((-0.2, 0.1), "not a reliable gain.")])  # fmt: skip
def test_the_baseline_verdict_needs_the_whole_interval_below_zero(
    model: LogitMixture,
    drafts: tuple[CorpusDraft, ...],
    monkeypatch: pytest.MonkeyPatch,
    quarter: HistoryCheckResult,
    interval: tuple[float, float],
    says: str,
) -> None:
    # In the synthetic world history helps, so more of it beats a quarter of it.
    assert quarter.variants["all history x1"]["vs_baseline"] < 0
    monkeypatch.setattr(
        "ontheclock.prediction.history_check.bootstrap_interval", lambda *_a, **_k: interval
    )
    result = run_history_check(lambda: drafts, model, QUARTER)
    assert result.verdict.endswith(says), result.verdict


def test_the_report_says_which_weights_it_checked(
    model: LogitMixture, drafts: tuple[CorpusDraft, ...], plain: HistoryCheckResult
) -> None:
    strong = replace(PriorConfig().scaled(3), max_weight=0.75)
    config = HistoryCheckConfig(
        dataset=SMALL_DATASET, prior=strong, baseline=(0.5, 0.6), max_targets=4, skip_targets=2
    )
    result = run_history_check(lambda: drafts, model, config)
    info = result.info
    assert info["weights"]["league"] == pytest.approx(0.9)
    assert info["weights"]["max_weight"] == 0.75
    assert info["baseline"]["name"] == "baseline x0.5, cap 0.6"
    assert info["baseline"]["league"] == pytest.approx(0.45)
    assert info["baseline"]["max_weight"] == 0.6
    assert info["skip_targets"] == 2
    text = result.report()
    assert "weights checked ('all history x1'): league 0.9, same format 0.45" in text
    assert "baseline ('baseline x0.5, cap 0.6'): league 0.45" in text
    assert "first 2 held-out drafts passed over" in text
    assert plain.info["baseline"] is None
    assert "baseline (" not in plain.report()
    assert "passed over" not in plain.report()
