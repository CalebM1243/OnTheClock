"""The held-out check of history-based starting points, on synthetic drafts where we
know the answer: managers keep one style for life, so their earlier drafts must help,
and must stop helping once the accounts are shuffled."""

from __future__ import annotations

import json
import math
from collections.abc import Iterable, Iterator
from dataclasses import replace
from typing import Any

import numpy as np
import pytest

from ontheclock.domain.enums import LeagueKind
from ontheclock.prediction import history_check
from ontheclock.prediction.corpus import CorpusDraft
from ontheclock.prediction.dataset import DatasetConfig
from ontheclock.prediction.history_check import (
    LEAGUE_ONLY,
    NO_HISTORY,
    HistoryCheckConfig,
    HistoryCheckResult,
    _Meta,
    kind_of,
    run_history_check,
)
from ontheclock.prediction.models import LogitMixture
from ontheclock.prediction.pipeline import Split
from ontheclock.prediction.priors import EvidenceKind, PriorConfig, draft_evidence
from ontheclock.prediction.synthetic import generate_drafts, make_world
from ontheclock.sealed import is_sealed
from tests.prediction_helpers import (
    ROUNDS,
    SMALL_DATASET,
    TEAMS,
    follower,
    picks_scored_once,
    rough_pipeline,
    small_drafts,
)

# Every test here runs whole (small) pipeline fits or history checks: 8 to 19 s each
# with coverage on 4 busy workers (12-16), and CI machines run up to 1.5 times slower,
# which put several past the default 30 s limit (issue 287). Still a hang guard.
pytestmark = pytest.mark.timeout(120)

CONFIG = HistoryCheckConfig(dataset=SMALL_DATASET)
ALL_X1 = "all history x1"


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
def check(model: LogitMixture, drafts: tuple[CorpusDraft, ...]) -> HistoryCheckResult:
    return run_history_check(lambda: drafts, model, CONFIG)


def shuffled_accounts(drafts: Iterable[CorpusDraft], seed: int = 0) -> list[CorpusDraft]:
    """The same drafts with every seat's account swapped at random across the corpus:
    the same people appear as often, but their styles no longer follow them."""
    drafts = list(drafts)
    accounts = [m for d in drafts for _, m in sorted(d.team_managers.items())]
    order = iter(np.random.default_rng(seed).permutation(len(accounts)))
    return [
        d.model_copy(
            update={
                "team_managers": {slot: accounts[next(order)] for slot in sorted(d.team_managers)}
            }
        )
        for d in drafts
    ]


def leagues(count: int = 10, seasons: tuple[int, ...] = (2024, 2025, 2026)) -> list[CorpusDraft]:
    """``count`` leagues whose eight managers draft together every season."""
    world = make_world(managers=count * TEAMS, seed=3)
    out = []
    for league in range(count):
        members = {slot: world.managers[league * TEAMS + slot - 1] for slot in range(1, TEAMS + 1)}
        styles = [world.styles[league * TEAMS + slot] for slot in range(TEAMS)]
        room = replace(world, managers=tuple(members.values()), styles=tuple(styles))
        for season in seasons:
            (draft,) = generate_drafts(
                room,
                drafts=1,
                seasons=(season,),
                teams=TEAMS,
                rounds=ROUNDS,
                seed=league * 50 + season,
            )
            # generate_drafts seats the room's managers in a random order each time.
            out.append(draft)
    return out


# ------------------------------------------------------------------ the main result


def test_history_helps_when_managers_keep_their_style(check: HistoryCheckResult) -> None:
    rows = check.variants
    assert list(rows) == [NO_HISTORY, LEAGUE_ONLY, "all history x0.5", ALL_X1, "all history x2"]
    for name in ("all history x0.5", ALL_X1, "all history x2"):
        row = rows[name]
        assert row["delta"] < 0
        assert row["delta_ci95"][1] < 0  # the whole interval is a gain
        assert row["helps"] is True
        assert row["log_loss"] == pytest.approx(rows[NO_HISTORY]["log_loss"] + row["delta"])
    # The start matters most before the draft's own picks have said much.
    assert rows[ALL_X1]["early_delta"] < rows[ALL_X1]["delta"] < 0
    assert check.verdict.startswith("History helps: 'all history x")


def test_shuffled_accounts_are_the_control(
    model: LogitMixture, drafts: tuple[CorpusDraft, ...], check: HistoryCheckResult
) -> None:
    """Same drafts, same picks, but the accounts no longer belong to the styles: the
    gain must disappear, or the check would be measuring something else."""
    control = run_history_check(lambda: shuffled_accounts(drafts), model, CONFIG)
    assert control.verdict.startswith("No reliable gain from history")
    assert not any(row.get("helps") for row in control.variants.values())
    assert control.variants[ALL_X1]["delta"] > check.variants[ALL_X1]["delta"]
    assert control.variants[ALL_X1]["delta_ci95"][1] > 0


def test_what_was_scored_is_reported(check: HistoryCheckResult) -> None:
    info = check.info
    assert info["model"] == "archetypes"
    assert info["test_season"] == "2026"
    assert info["usable_drafts"] == 60
    assert 0 < info["drafts_scored"] <= info["held_out_drafts_with_history"]
    assert 0 < info["managers_with_history"] <= info["managers_in_scored_drafts"]
    assert info["managers_in_scored_drafts"] == info["drafts_scored"] * TEAMS
    # Only picks by managers with history are scored, at most a draft's worth each.
    assert 0 < info["picks_scored"] <= info["managers_with_history"] * ROUNDS
    assert 0 < info["early_picks_scored"] <= info["managers_with_history"] * 3
    assert sum(info["evidence"].values()) > 0
    assert set(info["evidence"]) == {"league", "same_format", "other_format"}
    assert info["weights"]["league"] == 0.3
    json.dumps(check.to_dict())  # everything is plain data


def test_the_report_reads_as_a_table(check: HistoryCheckResult) -> None:
    text = check.report()
    lines = text.splitlines()
    assert lines[0].startswith("History check: ")
    assert "held-out drafts of season 2026, model archetypes" in lines[0]
    assert lines[1] == "held-out split: earlier seasons (planned from this corpus)"
    assert lines[2].startswith("managers with earlier drafts: ")
    assert lines[3].startswith("earlier drafts used: ")
    assert "same format" in lines[3]
    assert lines[4] == (
        "weights checked ('all history x1'): league 0.3, same format 0.15, "
        "other format 0.06, cap 0.6"
    )
    assert "rounds 1-3" in lines[6]
    assert lines[7].startswith(NO_HISTORY)
    assert lines[8].startswith(LEAGUE_ONLY)
    assert "[" in lines[9]
    assert "]" in lines[9]
    assert lines[-1] == check.verdict


# ----------------------------------------------------------- only earlier drafts count


def meta(
    draft_hash: str = "d",
    *,
    season: str = "2026",
    week: str | None = None,
    managers: tuple[str | None, ...] = ("a", "b", "c", "d"),
    bucket: str = "ppr",
    kind: LeagueKind = LeagueKind.REDRAFT,
) -> _Meta:
    return _Meta(draft_hash, season, week, bucket, kind, managers, True, 0.0, 0.0, False)


def test_only_strictly_earlier_drafts_are_history() -> None:
    target = meta(season="2026", week="2026-W34")
    assert meta(season="2025", week="2025-W36").earlier_than(target)
    assert meta(season="2025").earlier_than(target)  # an earlier season needs no date
    assert meta(season="2026", week="2026-W33").earlier_than(target)
    assert not meta(season="2026", week="2026-W34").earlier_than(target)  # the same week
    assert not meta(season="2026", week="2026-W35").earlier_than(target)
    assert not meta(season="2026").earlier_than(target)  # undated: can't tell
    assert not meta(season="2026", week="2026-W33").earlier_than(meta(season="2026"))
    assert not meta(season="2027", week="2027-W01").earlier_than(target)


def test_one_season_without_dates_has_no_usable_history(model: LogitMixture) -> None:
    one_season = [d for d in small_drafts(60) if d.season == "2026"]
    with pytest.raises(ValueError, match="has a manager with an earlier draft"):
        run_history_check(lambda: one_season, model, CONFIG)


def test_within_a_season_earlier_weeks_are_history(model: LogitMixture) -> None:
    world = make_world(managers=40, seed=3)
    dated = generate_drafts(
        world,
        drafts=60,
        seasons=(2026,),
        teams=TEAMS,
        rounds=ROUNDS,
        seed=9,
        weeks=(30, 31, 32, 33),
    )
    result = run_history_check(lambda: dated, model, CONFIG)
    assert result.info["split"] == "same season, by draft id hash"
    assert result.info["drafts_scored"] > 0
    # Drafts of the first week have nothing before them, and those scored in week 31
    # only see ADP built from week 30.
    assert result.info["picks_scored"] > 0


def test_closeness_of_an_earlier_draft() -> None:
    target = meta(managers=("a", "b", "c", "d", "e", "f", None, None))
    same_room = meta(managers=("f", "e", "x", "a", "y", "z", None, None))  # 3 of 6 known
    assert kind_of(target, same_room) is EvidenceKind.LEAGUE
    two_shared = meta(managers=("a", "b", "x", "y", "z", "w", "v", "u"))
    assert kind_of(target, two_shared) is EvidenceKind.SAME_FORMAT
    assert kind_of(target, meta(managers=("a", "x", "y", "z"))) is EvidenceKind.SAME_FORMAT
    other_scoring = meta(managers=("a", "x", "y", "z"), bucket="half-sf")
    assert kind_of(target, other_scoring) is EvidenceKind.OTHER_FORMAT
    keeper = meta(managers=("a", "x", "y", "z"), kind=LeagueKind.KEEPER)
    assert kind_of(target, keeper) is EvidenceKind.OTHER_FORMAT
    # Two people who share two leagues are not "the same league" on their own...
    pair = meta(managers=("a", "b"))
    assert kind_of(meta(managers=("a", "b", "c", "d", "e", "f")), pair) is EvidenceKind.SAME_FORMAT
    # ...and a draft with no known accounts never is.
    assert (
        kind_of(meta(managers=(None, None)), meta(managers=(None, None)))
        is EvidenceKind.SAME_FORMAT
    )


def test_leagues_that_stay_together_count_as_league_history(model: LogitMixture) -> None:
    # Thirty leagues: with ten (237 scored picks) the gain was within 0.002 of zero,
    # and a refit of the small model moved it across.
    result = run_history_check(lambda: leagues(30), model, CONFIG)
    used = result.info["evidence"]
    assert used["league"] > 0
    assert (used["same_format"], used["other_format"]) == (0, 0)
    assert result.info["managers_with_history"] == result.info["managers_in_scored_drafts"]
    # With only league history the two rows are the same rule.
    assert result.variants[LEAGUE_ONLY]["log_loss"] == pytest.approx(
        result.variants[ALL_X1]["log_loss"]
    )
    assert result.variants[LEAGUE_ONLY]["delta"] < 0


# ------------------------------------------------------------------------ mechanics


def test_corpus_is_streamed_twice_and_its_order_does_not_matter(
    model: LogitMixture, drafts: tuple[CorpusDraft, ...], check: HistoryCheckResult
) -> None:
    calls = 0

    def source() -> Iterable[CorpusDraft]:
        nonlocal calls
        calls += 1
        return iter(reversed(drafts))

    again = run_history_check(source, model, CONFIG)
    assert calls == 2
    assert again.info["picks_scored"] == check.info["picks_scored"]
    for name, row in check.variants.items():
        assert again.variants[name]["log_loss"] == pytest.approx(row["log_loss"])


def test_a_draft_listed_twice_is_counted_once(
    model: LogitMixture, drafts: tuple[CorpusDraft, ...], check: HistoryCheckResult
) -> None:
    doubled = run_history_check(lambda: [*drafts, *drafts], model, CONFIG)
    assert doubled.info["usable_drafts"] == 60
    assert doubled.info["picks_scored"] == check.info["picks_scored"]


def test_the_sample_of_held_out_drafts_is_capped(
    model: LogitMixture, drafts: tuple[CorpusDraft, ...]
) -> None:
    small = run_history_check(lambda: drafts, model, replace(CONFIG, max_targets=3))
    assert small.info["drafts_scored"] == 3
    assert small.info["held_out_drafts_with_history"] > 3
    one = run_history_check(lambda: drafts, model, replace(CONFIG, max_targets=1))
    # One draft gives no interval, so nothing can be called a reliable gain.
    assert all(math.isnan(x) for x in one.variants[ALL_X1]["delta_ci95"])
    assert "n/a" in one.report()


def test_fewer_earlier_drafts_per_manager_can_be_used(
    model: LogitMixture, drafts: tuple[CorpusDraft, ...], check: HistoryCheckResult
) -> None:
    one_each = run_history_check(lambda: drafts, model, replace(CONFIG, max_evidence_per_manager=1))
    assert sum(one_each.info["evidence"].values()) == one_each.info["managers_with_history"]
    assert sum(one_each.info["evidence"].values()) < sum(check.info["evidence"].values())


def test_earlier_drafts_without_adp_give_no_evidence(model: LogitMixture) -> None:
    """Dated drafts with a high minimum for an ADP table: the first weeks have no
    table, so drafts held then can't be replayed as evidence."""
    world = make_world(managers=40, seed=3)
    dated = generate_drafts(
        world,
        drafts=80,
        seasons=(2026,),
        teams=TEAMS,
        rounds=ROUNDS,
        seed=9,
        weeks=(30, 31, 32, 33),
    )
    config = replace(CONFIG, dataset=DatasetConfig(min_adp_drafts=12))
    result = run_history_check(lambda: dated, model, config)
    assert result.info["earlier_drafts_without_adp"] > 0
    assert result.info["picks_scored"] > 0

    with pytest.raises(ValueError, match=r"no usable drafts|no held-out draft|no picks to score"):
        run_history_check(
            lambda: dated, model, replace(CONFIG, dataset=DatasetConfig(min_adp_drafts=500))
        )


def test_teams_without_an_account_are_not_scored(
    model: LogitMixture, drafts: tuple[CorpusDraft, ...], check: HistoryCheckResult
) -> None:
    anonymous = [
        d.model_copy(update={"team_managers": d.team_managers | {1: None, 2: None}}) for d in drafts
    ]
    result = run_history_check(lambda: anonymous, model, CONFIG)
    scored = result.info["drafts_scored"]
    assert result.info["managers_in_scored_drafts"] == scored * (TEAMS - 2)
    assert result.info["picks_scored"] < check.info["picks_scored"]


def test_other_weights_can_be_checked(model: LogitMixture, drafts: tuple[CorpusDraft, ...]) -> None:
    config = replace(CONFIG, prior=PriorConfig(same_format_weight=0.3), scales=(1.0, 3.0))
    result = run_history_check(lambda: drafts, model, config)
    assert list(result.variants) == [NO_HISTORY, LEAGUE_ONLY, ALL_X1, "all history x3"]
    assert result.info["weights"]["same_format"] == 0.3


def test_other_caps_are_tried_with_every_scale(
    model: LogitMixture, drafts: tuple[CorpusDraft, ...]
) -> None:
    # The configured cap listed again adds nothing; a cap listed twice counts once.
    config = replace(CONFIG, scales=(1.0, 4.0), caps=(0.9, 0.6, 0.9))
    result = run_history_check(lambda: drafts, model, config)
    assert list(result.variants) == [
        NO_HISTORY,
        LEAGUE_ONLY,
        ALL_X1,
        "all history x4",
        "all history x1, cap 0.9",
        "all history x4, cap 0.9",
    ]
    variants = config.variants()
    high = variants["all history x4, cap 0.9"]
    assert high is not None
    assert (high.max_weight, high.league_weight) == (0.9, 1.0)
    # At four times the weights one league draft is past the configured cap, so only
    # the higher cap lets it count for more.
    rows = result.variants
    assert rows["all history x4, cap 0.9"]["log_loss"] != rows["all history x4"]["log_loss"]


def _held(
    sums: dict[str, list[float]], confirming: list[bool], scales: tuple[float, ...] = (1.0, 2.0)
) -> tuple[str, dict[str, dict[str, Any]]]:
    """The sentence and rows for made-up per-draft sums (10 picks a draft)."""
    tallies = {
        name: history_check._Tally(per_draft=[(value, 0.0) for value in values])
        for name, values in sums.items()
    }
    rows: dict[str, dict[str, Any]] = {name: {} for name in sums}
    picks = np.full(len(confirming), 10.0)
    config = replace(CONFIG, scales=scales)
    sentence = history_check._against_current(
        tallies, rows, picks, np.asarray(confirming, dtype=bool), config
    )
    return sentence, rows


HALVES = [False] * 6 + [True] * 6
X2 = "all history x2"


def test_the_best_is_chosen_on_one_half_and_confirmed_on_the_other() -> None:
    # x2 is far better on the choosing half and a little worse on the confirming half:
    # over all drafts it would look like a gain, on fresh drafts it is not one.
    sums = {
        NO_HISTORY: [0.0] * 12,
        ALL_X1: [30.0] * 12,
        X2: [20.0] * 6 + [31.0, 30.5, 31.5, 31.0, 30.5, 31.5],
    }
    assert sum(sums[X2]) < sum(sums[ALL_X1])
    sentence, rows = _held(sums, HALVES)
    assert sentence.startswith(
        f" On 6 of the drafts, the best of the 2 ways to use history is '{X2}'. "
        f"On the other 6 drafts it is +0.1000 against the weights as they are ('{ALL_X1}')"
    )
    assert sentence.endswith("not a reliable gain, keep the weights.")
    assert rows[X2]["vs_current"] == pytest.approx(0.1)
    assert rows[X2]["vs_current_drafts"] == 6
    low, high = rows[X2]["vs_current_ci95"]
    assert 0 < low <= 0.1 <= high
    assert "vs_current" not in rows[ALL_X1]
    assert "vs_current" not in rows[NO_HISTORY]  # (never chosen, however low its sums)


def test_a_gain_that_holds_on_the_confirming_half_is_reliable() -> None:
    sums = {
        NO_HISTORY: [40.0] * 12,
        ALL_X1: [30.0] * 12,
        X2: [29.0, 28.0, 29.5, 28.5, 29.0, 28.0] * 2,
    }
    sentence, rows = _held(sums, HALVES)
    assert sentence.endswith("a reliable gain.")
    assert not sentence.endswith("not a reliable gain.")
    assert rows[X2]["vs_current"] == pytest.approx(-0.13333, abs=1e-4)
    assert rows[X2]["vs_current_ci95"][1] < 0


def test_the_weights_as_they_are_can_be_the_best() -> None:
    # Better on the confirming half only, which is not where the best is chosen.
    sums = {NO_HISTORY: [40.0] * 12, ALL_X1: [30.0] * 12, X2: [31.0] * 6 + [10.0] * 6}
    sentence, rows = _held(sums, HALVES)
    assert sentence == (
        f" On 6 of the drafts, the best of the 2 ways to use history is '{ALL_X1}', "
        "the weights as they are: keep them."
    )
    assert all("vs_current" not in row for row in rows.values())


def test_nothing_is_held_against_weights_that_were_not_tried_or_on_too_few_drafts() -> None:
    sums = {NO_HISTORY: [40.0] * 12, ALL_X1: [30.0] * 12, X2: [29.0] * 12}
    assert _held(sums, HALVES, scales=(0.5, 2.0))[0] == ""
    for halves in ([False] * 11 + [True], [False] + [True] * 11):
        sentence, rows = _held(sums, halves)
        assert sentence == (
            " Too few drafts to hold other weights against the weights as they are."
        )
        assert all("vs_current" not in row for row in rows.values())


def test_the_check_holds_the_best_against_the_weights_as_they_are(
    model: LogitMixture, drafts: tuple[CorpusDraft, ...]
) -> None:
    config = replace(CONFIG, scales=(0.5, 1.0, 4.0), caps=(0.9,))
    result = run_history_check(lambda: drafts, model, config)
    assert result.verdict.startswith("History helps: ")
    assert " of the drafts, the best of the 7 ways to use history is '" in result.verdict
    compared = [name for name, row in result.variants.items() if "vs_current" in row]
    assert len(compared) <= 1
    for name in compared:
        row = result.variants[name]
        assert name not in (NO_HISTORY, ALL_X1)
        assert 2 <= row["vs_current_drafts"] <= result.info["drafts_scored"] - 2
        assert f"it is {row['vs_current']:+.4f} against the weights as they are" in (result.verdict)
    if not compared:
        assert result.verdict.endswith("the weights as they are: keep them.")
    # The halves are fixed by draft id: the same answer in any corpus order.
    again = run_history_check(lambda: drafts[::-1], model, config)
    assert again.verdict == result.verdict
    without = run_history_check(lambda: drafts, model, replace(config, scales=(0.5, 4.0)))
    assert "weights as they are" not in without.verdict


def test_sealed_drafts_are_neither_scored_nor_read_as_history(
    model: LogitMixture, drafts: tuple[CorpusDraft, ...], monkeypatch: pytest.MonkeyPatch
) -> None:
    sealed = {d.draft_hash for d in drafts if is_sealed(d)}
    assert {d.season for d in drafts if d.draft_hash in sealed} == {"2025", "2026"}
    scored: list[str] = []
    read: list[str] = []
    real_score, real_evidence = history_check._score_draft, draft_evidence

    def score(model: Any, draft: CorpusDraft, *rest: Any) -> Any:
        scored.append(draft.draft_hash)
        return real_score(model, draft, *rest)

    def evidence(model: Any, draft: CorpusDraft, *rest: Any, **named: Any) -> Any:
        read.append(draft.draft_hash)
        return real_evidence(model, draft, *rest, **named)

    monkeypatch.setattr(history_check, "_score_draft", score)
    monkeypatch.setattr(history_check, "draft_evidence", evidence)
    result = run_history_check(lambda: drafts, model, replace(CONFIG, max_targets=10_000))
    assert scored
    assert read
    assert not sealed & set(scored)
    assert not sealed & set(read)
    assert result.info["sealed_drafts_left_out"] == len(sealed)
    # With nothing sealed, more drafts are scored: the seal is what left them out.
    monkeypatch.setattr(history_check, "is_sealed", lambda _draft: False)
    scored.clear()
    open_run = run_history_check(lambda: drafts, model, replace(CONFIG, max_targets=10_000))
    assert sealed & set(scored)
    assert open_run.info["sealed_drafts_left_out"] == 0
    assert open_run.info["drafts_scored"] > result.info["drafts_scored"]


def test_a_model_with_one_style_has_nothing_to_check(drafts: tuple[CorpusDraft, ...]) -> None:
    with pytest.raises(ValueError, match="one draft style"):
        run_history_check(lambda: drafts, follower(4.0), CONFIG)


def _scored_drafts(
    monkeypatch: pytest.MonkeyPatch,
    drafts: tuple[CorpusDraft, ...],
    model: LogitMixture,
    config: HistoryCheckConfig,
) -> tuple[HistoryCheckResult, list[CorpusDraft]]:
    """Run the check and also return the drafts it scored as held out."""
    scored: list[CorpusDraft] = []
    real = history_check._score_draft

    def recording(model: LogitMixture, draft: CorpusDraft, *rest: Any) -> Any:
        scored.append(draft)
        return real(model, draft, *rest)

    monkeypatch.setattr(history_check, "_score_draft", recording)
    return run_history_check(lambda: drafts, model, config), scored


def test_the_held_out_drafts_are_the_ones_training_held_out(
    model: LogitMixture, drafts: tuple[CorpusDraft, ...], monkeypatch: pytest.MonkeyPatch
) -> None:
    """A model trained while the corpus had only 2026 held out a hash-chosen share of
    that season and trained on the rest. Now the corpus also has 2025. The check must
    score only that share, never the 2026 drafts the model was trained on."""
    at_training = Split("2026", by_hash=True, test_share=0.5)
    result, scored = _scored_drafts(monkeypatch, drafts, model, replace(CONFIG, split=at_training))
    assert scored
    assert {at_training.role(draft) for draft in scored} == {"test"}
    assert result.info["split"] == "same season, by draft id hash"
    assert result.info["split_source"] == "the training run"
    assert "held-out split: same season, by draft id hash (the training run)" in result.report()

    # Planned afresh from today's corpus, the split holds out the whole season, and
    # drafts that training used come up as "held out": the mistake the config prevents.
    replanned, scored_afresh = _scored_drafts(monkeypatch, drafts, model, CONFIG)
    assert replanned.info["split"] == "earlier seasons"
    assert replanned.info["split_source"] == "planned from this corpus"
    assert "train" in {at_training.role(draft) for draft in scored_afresh}


def test_a_training_split_by_season_leaves_later_seasons_out(
    model: LogitMixture, drafts: tuple[CorpusDraft, ...], monkeypatch: pytest.MonkeyPatch
) -> None:
    """Trained with 2025 held out (by draft id, nothing was earlier). 2026 drafts were
    never part of that run, and they are not what it held out either."""
    earlier = tuple(
        d.model_copy(update={"season": "2024", "draft_hash": f"old-{d.draft_hash}"})
        for d in drafts
        if d.season == "2025"
    )
    at_training = Split("2025", by_hash=False, test_share=0.2)
    result, scored = _scored_drafts(
        monkeypatch, (*drafts, *earlier), model, replace(CONFIG, split=at_training)
    )
    assert scored
    assert {draft.season for draft in scored} == {"2025"}
    assert result.info["test_season"] == "2025"


def test_a_split_for_a_season_the_corpus_lacks_is_refused(
    model: LogitMixture, drafts: tuple[CorpusDraft, ...]
) -> None:
    config = replace(CONFIG, split=Split("2031", by_hash=False, test_share=0.2))
    with pytest.raises(ValueError, match="no held-out drafts in season 2031"):
        run_history_check(lambda: drafts, model, config)


def test_an_empty_corpus_is_reported(model: LogitMixture) -> None:
    with pytest.raises(ValueError, match="no usable drafts"):
        run_history_check(list, model, CONFIG)


@pytest.mark.parametrize(
    "changes",
    [
        {"max_targets": 0},
        {"max_evidence_per_manager": 0},
        {"early_rounds": 0},
        {"scales": ()},
        {"scales": (1.0, 0.0)},
        {"caps": (1.0,)},
        {"caps": (0.5, -0.1)},
    ],
)
def test_check_config_is_validated(changes: dict[str, object]) -> None:
    with pytest.raises(ValueError, match="must be"):
        replace(CONFIG, **changes)  # type: ignore[arg-type]
