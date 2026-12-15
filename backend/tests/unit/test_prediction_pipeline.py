from __future__ import annotations

import contextlib
import io
import json
from collections import Counter
from collections.abc import Iterable, Iterator
from pathlib import Path
from typing import Any

import numpy as np
import pytest

from ontheclock import cli
from ontheclock.domain.enums import LeagueKind
from ontheclock.domain.events import PickMade
from ontheclock.domain.models import ScoringSettings
from ontheclock.engine import DraftEngine
from ontheclock.prediction import history_check as history_check_module
from ontheclock.prediction import pipeline as pipeline_module
from ontheclock.prediction.calibration import (
    LATE_FROM,
    MIN_LATE_POINTS,
    AvailabilityCalibration,
)
from ontheclock.prediction.cli import SYNTHETIC_NOTICE
from ontheclock.prediction.corpus import CorpusDraft, CorpusPick, write_drafts
from ontheclock.prediction.dataset import AdpBook, DatasetConfig, is_adp_draft
from ontheclock.prediction.evaluate import EvalConfig
from ontheclock.prediction.live import load_predictor
from ontheclock.prediction.models import AdpNoiseModel, LogitMixture, load_model, save_model
from ontheclock.prediction.pipeline import (
    BASELINE_SIM_SCALES,
    PipelineConfig,
    PipelineResult,
    Split,
    run_pipeline,
    trained_max_rounds,
    trained_team_range,
)
from ontheclock.prediction.synthetic import LINEUP, generate_drafts
from ontheclock.sealed import is_sealed
from tests.factories import make_context, make_pick, make_player
from tests.prediction_helpers import (
    FAST_PIPELINE,
    ROUNDS,
    TEAMS,
    fast_pipeline,
    follower,
    nothing_sealed,
    small_drafts,
    small_world,
)

FAST = FAST_PIPELINE


def _config(**changes: object) -> PipelineConfig:
    return PipelineConfig(**({f: getattr(FAST, f) for f in FAST.__dataclass_fields__} | changes))


@pytest.fixture(scope="module", autouse=True)
def no_seal() -> Iterator[None]:
    """These tests count their made-up drafts one by one, so here the seal takes none of
    them; what it does take is tested on its own (the tests that ask for ``seal``)."""
    with nothing_sealed():
        yield


@pytest.fixture
def seal(monkeypatch: pytest.MonkeyPatch) -> None:
    """The seal as it is."""
    monkeypatch.setattr(pipeline_module, "is_sealed", is_sealed)
    monkeypatch.setattr(history_check_module, "is_sealed", is_sealed)


@pytest.fixture(scope="module")
def result() -> PipelineResult:
    return fast_pipeline()


def test_pipeline_builds_the_three_models_in_order(result: PipelineResult) -> None:
    assert list(result.models) == ["baseline", "choice", "archetypes"]
    assert isinstance(result.models["baseline"], AdpNoiseModel)
    choice, archetypes = result.models["choice"], result.models["archetypes"]
    assert isinstance(choice, LogitMixture)
    assert isinstance(archetypes, LogitMixture)
    assert choice.n_components == 1
    assert archetypes.n_components == 3  # K=2 plus autopick
    assert [c["challenger"] for c in result.comparisons] == ["choice", "archetypes"]
    assert [c["incumbent"] for c in result.comparisons] == ["baseline", "choice"]
    assert set(result.scores) == set(result.models)


def test_pipeline_holds_out_the_latest_season_and_the_adp_drafts(result: PipelineResult) -> None:
    info = result.info
    drafts = small_drafts()
    model_half = [d for d in drafts if not is_adp_draft(d, 0.5)]
    assert info["test_season"] == "2026"
    assert info["split"] == "earlier seasons"
    assert info["split_plan"] == {
        "test_season": "2026",
        "by_hash": False,
        "test_share": 0.2,
        "sealed_out": True,
        "earlier_train": False,
    }
    assert info["sealed_drafts_left_out"] == {"train": 0, "test": 0}  # (none sealed here)
    assert info["max_rounds"] == 22
    assert (info["min_teams"], info["max_teams"]) == (8, 16)
    assert Split.from_info(info) == Split("2026", by_hash=False, test_share=0.2, sealed_out=True)
    # One training-side draft in five (here: one draft) is set aside for the
    # availability correction and never fitted on.
    before_test = sum(d.season == "2025" for d in model_half)
    assert info["calibration_drafts"] == before_test // 5 == 1
    assert info["train_drafts"] == before_test - 1
    assert info["test_drafts"] == sum(d.season == "2026" for d in model_half)
    assert before_test + info["test_drafts"] == len(model_half) < len(drafts)
    assert sum(info["adp_tables"][s] for s in ("2025", "2026")) == len(drafts) - len(model_half)
    assert info["archetype_k"] == 2
    baseline = result.models["baseline"]
    assert isinstance(baseline, AdpNoiseModel)
    assert info["baseline_sim_scale"] == baseline.sim_scale
    assert baseline.sim_scale in BASELINE_SIM_SCALES
    assert info["choice_set"] == 40
    assert 0 <= info["autopick_share"] <= 1
    assert sum(info["archetype_shares"]) == pytest.approx(1.0, abs=1e-3)
    assert result.scores["choice"].picks > 0


def test_choice_model_beats_the_baseline_on_synthetic_drafts(result: PipelineResult) -> None:
    """The synthetic managers have roster needs the baseline can't see. This checks the
    machinery end to end; it says nothing about real drafts."""
    assert result.comparisons[0]["beats"]
    assert result.scores["choice"].log_loss < result.scores["baseline"].log_loss
    assert "choice BEATS baseline" in result.report()


def test_results_are_saved_and_load_back(result: PipelineResult, tmp_path: Path) -> None:
    out = tmp_path / "models"
    result.save(out)
    assert sorted(p.name for p in out.iterdir()) == [
        "adp.json",
        "archetypes.json",
        "baseline.json",
        "choice.json",
        "report.json",
        "report.txt",
    ]
    loaded = load_model(out / "archetypes.json")
    assert isinstance(loaded, LogitMixture)
    assert loaded.n_components == 3
    assert isinstance(load_model(out / "baseline.json"), AdpNoiseModel)
    book = AdpBook.from_dict(json.loads((out / "adp.json").read_text()))
    assert book.tables == {k: t for k, t in result.adp.tables.items() if "@" not in k}
    assert book.tables
    report = json.loads((out / "report.json").read_text())
    assert report["info"]["test_season"] == "2026"
    assert trained_max_rounds(out) == 22
    assert trained_team_range(out) == (8, 16)
    assert report["comparisons"][0]["challenger"] == "choice"
    assert report["scores"]["choice"]["picks"] == result.scores["choice"].picks
    assert (out / "report.txt").read_text().startswith("model")


def test_corpus_is_streamed_twice_and_order_does_not_matter(result: PipelineResult) -> None:
    calls = 0
    drafts = small_drafts()
    shuffled = [drafts[i] for i in np.random.default_rng(0).permutation(len(drafts))]

    def source() -> Iterable[CorpusDraft]:
        nonlocal calls
        calls += 1
        return iter(shuffled)

    # Scored in two worker processes too: the scores must not depend on that either.
    again = run_pipeline(source, _config(workers=2))
    assert calls == 2
    assert again.info["train_drafts"] == result.info["train_drafts"]
    assert again.scores["choice"].picks == result.scores["choice"].picks
    assert again.scores["baseline"].log_loss == pytest.approx(
        result.scores["baseline"].log_loss, abs=0.05
    )
    alone = run_pipeline(lambda: iter(shuffled), FAST)
    assert again.scores == alone.scores
    assert again.report() == alone.report()


def test_one_season_is_split_by_draft_hash() -> None:
    drafts = [d for d in small_drafts(60) if d.season == "2026"]
    result = run_pipeline(lambda: drafts, _config(test_share=0.4))
    assert result.info["split"] == "same season, by draft id hash"
    assert result.info["train_drafts"] > 0
    assert result.info["test_drafts"] > 0
    model_half = sum(not is_adp_draft(d, 0.5) for d in drafts)
    used = sum(result.info[key] for key in ("train_drafts", "calibration_drafts", "test_drafts"))
    assert used == model_half


def test_sample_sizes_are_capped() -> None:
    result = run_pipeline(lambda: small_drafts(60), _config(max_train_drafts=3, max_eval_drafts=2))
    assert result.info["train_drafts"] == 3
    assert result.info["test_drafts"] == 2
    assert result.info["train_drafts_available"] > 3
    assert len(result.scores["choice"].per_draft) == 2


def test_the_split_can_be_read_back_from_a_report() -> None:
    by_hash = Split("2026", by_hash=True, test_share=0.3)
    assert Split.from_info({"split_plan": by_hash.to_dict()}) == by_hash
    assert json.loads(json.dumps(by_hash.to_dict())) == by_hash.to_dict()
    # Reports from before ``split_plan`` say the same thing in words.
    old_hash = {"test_season": "2026", "split": "same season, by draft id hash"}
    assert Split.from_info(old_hash) == Split("2026", by_hash=True, test_share=0.2)
    old_season = {"test_season": "2025", "split": "earlier seasons"}
    assert Split.from_info(old_season) == Split("2025", by_hash=False, test_share=0.2)


@pytest.mark.parametrize(
    "info",
    [
        {},
        {"test_season": "2026"},
        {"test_season": "2026", "split": "something else"},
        {"test_season": 2026, "split": "earlier seasons"},
        {"split_plan": {"test_season": "2026", "by_hash": "yes", "test_share": 0.2}},
        {"split_plan": {"test_season": "", "by_hash": True, "test_share": 0.2}},
        {"split_plan": {"test_season": "2026", "by_hash": True, "test_share": 1.0}},
        {"split_plan": {"test_season": "2026", "by_hash": True, "test_share": True}},
        {"split_plan": {"test_season": "2026", "by_hash": True}},
    ],
)
def test_a_report_that_does_not_name_its_split_is_refused(info: dict[str, object]) -> None:
    with pytest.raises(ValueError, match="does not say which drafts were held out"):
        Split.from_info(info)


# ------------------------------------------------- fitting the latest season too


@pytest.mark.timeout(120)  # whole pipeline fits (~20 s alone); slower on shared CI machines
def test_fit_latest_fits_every_earlier_season_and_most_of_the_latest() -> None:
    """The model for next season's drafts: the latest season is split by draft id and
    every earlier one is fitted whole, where the usual run never fits the latest."""
    drafts = small_drafts(80)
    usual = run_pipeline(lambda: drafts, _config())
    result = run_pipeline(lambda: drafts, _config(fit_latest=True, test_share=0.4))
    info = result.info
    assert info["test_season"] == "2026"
    assert info["split"] == "every season; part of the latest held out by draft id hash"
    split = Split.from_info(info)
    assert split == Split("2026", by_hash=True, test_share=0.4, sealed_out=True, earlier_train=True)
    model_half = [d for d in drafts if not is_adp_draft(d, 0.5)]
    roles = Counter((d.season, split.role(d)) for d in model_half)
    assert set(roles) == {("2025", "train"), ("2026", "train"), ("2026", "test")}
    # Every draft of the model half has a role, and the fitted side is the 2025 drafts
    # plus the 2026 ones the hash did not hold out.
    assert info["test_drafts"] == roles["2026", "test"]
    fitted = info["train_drafts"] + info["calibration_drafts"]
    assert fitted == roles["2025", "train"] + roles["2026", "train"]
    assert fitted > usual.info["train_drafts"] + usual.info["calibration_drafts"]
    assert info["test_drafts"] < usual.info["test_drafts"]


def test_the_fit_latest_split_gives_each_season_its_role() -> None:
    split = Split("2026", by_hash=True, test_share=0.2, sealed_out=True, earlier_train=True)
    assert split.role_of("2024", 0.01) == "train"  # an earlier season: fitted whole
    assert split.role_of("2025", 0.99) == "train"
    assert split.role_of("2026", 0.19) == "test"
    assert split.role_of("2026", 0.2) == "train"
    assert split.role_of("2027", 0.5) is None  # a later season has no role
    assert split.role_of("2025", 0.5, sealed=True) is None
    assert split.role_of("2026", 0.5, sealed=True) is None
    # A plain by-hash split uses the test season alone, as it always did.
    alone = Split("2026", by_hash=True, test_share=0.2)
    assert alone.role_of("2025", 0.5) is None
    assert alone.description == "same season, by draft id hash"
    assert split.description != alone.description
    with pytest.raises(ValueError, match="by-hash"):
        Split("2026", by_hash=False, test_share=0.2, earlier_train=True)


def test_the_fit_latest_split_is_planned_only_when_asked_and_read_back() -> None:
    seasons = Counter({"2025": 3, "2026": 3})
    plan = pipeline_module.plan_split
    assert plan(seasons, PipelineConfig()) == Split(
        "2026", by_hash=False, test_share=0.2, sealed_out=True
    )
    asked = plan(seasons, PipelineConfig(fit_latest=True))
    assert asked == Split("2026", by_hash=True, test_share=0.2, sealed_out=True, earlier_train=True)
    # With one season there is nothing earlier: the plain by-hash split.
    one = plan(Counter({"2026": 3}), PipelineConfig(fit_latest=True))
    assert one == Split("2026", by_hash=True, test_share=0.2, sealed_out=True)
    # An earlier test season named by hand: later seasons stay out.
    named = plan(
        Counter({"2024": 3, **seasons}), PipelineConfig(fit_latest=True, test_season="2025")
    )
    assert (named.test_season, named.earlier_train) == ("2025", True)
    assert named.role_of("2026", 0.5) is None
    # The report carries it, and a report from before says it was not done.
    assert Split.from_info({"split_plan": asked.to_dict()}) == asked
    assert json.loads(json.dumps(asked.to_dict()))["earlier_train"] is True
    before = {"split_plan": {"test_season": "2026", "by_hash": True, "test_share": 0.2}}
    assert Split.from_info(before).earlier_train is False
    for bad in ({"earlier_train": "yes"}, {"earlier_train": True, "by_hash": False}):
        with pytest.raises(ValueError, match="does not say which drafts were held out"):
            Split.from_info({"split_plan": {**asked.to_dict(), **bad}})


@pytest.mark.timeout(120)
def test_the_train_command_fits_the_latest_season_when_asked(tmp_path: Path) -> None:
    corpus = tmp_path / "corpus"
    write_drafts(corpus, small_drafts(60))
    for flags, earlier in (([], False), (["--fit-latest-season"], True)):
        out = tmp_path / f"models-{earlier}"
        train = ["predict", "train", "--corpus", str(corpus), "--out", str(out),
                 "--min-adp-drafts", "5", *FAST_FLAGS, *flags]  # fmt: skip
        assert cli.main(train) == 0
        split = Split.from_info(json.loads((out / "report.json").read_text())["info"])
        assert (split.by_hash, split.earlier_train) == (earlier, earlier)


def test_an_explicit_test_season_ignores_later_seasons() -> None:
    result = run_pipeline(lambda: small_drafts(60), _config(test_season="2025"))
    assert result.info["test_season"] == "2025"
    assert result.info["split"] == "same season, by draft id hash"  # nothing before 2025


def test_unusable_corpora_are_reported() -> None:
    with pytest.raises(ValueError, match="no usable drafts"):
        run_pipeline(lambda: [], FAST)
    with pytest.raises(ValueError, match="no held-out drafts in season 2031"):
        run_pipeline(lambda: small_drafts(), _config(test_season="2031"))


@pytest.mark.parametrize(
    "changes",
    [
        {"test_share": 0.0},
        {"validation_share": 1.0},
        {"archetype_ks": ()},
        {"archetype_ks": (0, 2)},
        {"max_train_drafts": 0},
        {"max_eval_drafts": 0},
        {"workers": -1},
        {"workers": 65},
    ],
)
def test_config_is_validated(changes: dict[str, object]) -> None:
    with pytest.raises(ValueError, match="must"):
        _config(**changes)


# ------------------------------------------------------------------------ commands

FAST_FLAGS = ["--archetypes", "2", "--em-rounds", "2", "--sim-runs", "40", "--max-eval-drafts", "4"]


@pytest.fixture(scope="module")
def corpus(tmp_path_factory: pytest.TempPathFactory) -> Path:
    path = tmp_path_factory.mktemp("corpus")
    write_drafts(path, small_drafts(60))
    return path


def test_stats_command_summarizes_a_corpus(
    corpus: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert cli.main(["predict", "stats", "--corpus", str(corpus)]) == 0
    out = capsys.readouterr().out
    assert "60 drafts in 1 shard(s)" in out
    assert "by season: 2025: 30, 2026: 30" in out
    assert "by draft type: snake: 60" in out
    assert "60 usable for training" in out
    assert "usable by season: 2025: 30, 2026: 30" in out
    assert "usable with a start week: 0 of 60" in out
    assert "left out: none" in out
    assert "by scoring label: ppr: 60" in out
    assert "by league type number: not recorded: 60" in out
    assert "by rounds: up to 16 rounds: 60" in out


def test_stats_show_what_kind_of_drafts_the_corpus_holds_and_why_some_are_left_out(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """The first real crawl came back half superflex and a third 23 rounds or deeper.
    The stats have to show a mix like that, and what the filters do about it."""
    base = small_drafts(60)

    def variant(index: int, **changes: object) -> CorpusDraft:
        return base[index].model_copy(update={"platform_league_type": 0, **changes})

    deep = {"rounds": 25, "superflex": True}
    drafts = [
        *(variant(n, scoring_type="ppr", best_ball=False) for n in range(6)),
        *(variant(n, scoring_type="2qb", superflex=True, best_ball=True) for n in range(6, 9)),
        variant(9, scoring_type="half_ppr", league_kind=LeagueKind.KEEPER, platform_league_type=1),
        # A 25-round superflex startup in a "redraft" league: dynasty rankings give it away.
        *(variant(n, scoring_type="dynasty_2qb", **deep) for n in range(10, 14)),
        variant(14, scoring_type="idp"),
        variant(15, platform_league_type=3),
        variant(16, league_kind=LeagueKind.MOCK, platform_league_type=None),
    ]
    # Deep drafts need their extra picks to still be complete boards.
    drafts = [d if d.rounds == base[0].rounds else _deepen(d) for d in drafts]
    path = tmp_path / "corpus"
    write_drafts(path, drafts)
    assert cli.main(["predict", "stats", "--corpus", str(path)]) == 0
    out = capsys.readouterr().out
    assert "17 drafts in 1 shard(s)" in out
    assert "by scoring label: 2qb: 3, dynasty_2qb: 4, half_ppr: 1, idp: 1, ppr: 8" in out
    assert "by league type number: 0: 14, 1: 1, 3: 1, not recorded: 1" in out
    assert "by rounds: 23+ rounds: 4, up to 16 rounds: 13" in out
    assert "by best ball: no: 6, not recorded: 8, yes: 3" in out
    assert "left out: dynasty rankings: 4, idp: 1, mock: 1, unknown league type: 1" in out
    assert "10 usable for training" in out
    assert "no dynasty rankings or IDP" in out
    table = out[out.index("usable by format:") :].splitlines()[1:]
    assert [" ".join(line.split()) for line in table] == [
        "keeper 1 QB up to 16 rounds 1 (10%)",
        "redraft 1 QB up to 16 rounds 6 (60%)",
        "redraft superflex up to 16 rounds 3 (30%, 3 best ball)",
    ]


@pytest.mark.parametrize(
    ("report", "expected"),
    [
        (None, 22),  # no report at all
        ("not json", 22),
        ("[]", 22),
        ('{"info": {}}', 22),  # a report from before the limit existed
        ('{"info": {"max_rounds": 18}}', 18),
        ('{"info": {"max_rounds": null}}', None),  # trained with no limit
        ('{"info": {"max_rounds": 0}}', 22),
        ('{"info": {"max_rounds": true}}', 22),
        ('{"info": {"max_rounds": "30"}}', 22),
        ('{"info": null}', 22),
    ],
)
def test_the_deepest_board_trained_on_is_read_from_the_report_or_assumed_careful(
    tmp_path: Path, report: str | None, expected: int | None
) -> None:
    if report is not None:
        (tmp_path / "report.json").write_text(report)
    assert trained_max_rounds(tmp_path) == expected


@pytest.mark.parametrize(
    ("report", "expected"),
    [
        (None, (8, 16)),  # no report at all
        ("not json", (8, 16)),
        ('{"info": {}}', (8, 16)),  # a report from before the sizes were recorded
        ('{"info": {"min_teams": 10, "max_teams": 14}}', (10, 14)),
        ('{"info": {"min_teams": 4, "max_teams": 32}}', (4, 32)),
        ('{"info": {"min_teams": 12}}', (8, 16)),  # half a range is no range
        ('{"info": {"min_teams": 14, "max_teams": 10}}', (8, 16)),
        ('{"info": {"min_teams": 0, "max_teams": 10}}', (8, 16)),
        ('{"info": {"min_teams": true, "max_teams": 10}}', (8, 16)),
        ('{"info": {"min_teams": "8", "max_teams": "16"}}', (8, 16)),
        ('{"info": null}', (8, 16)),
    ],
)
def test_the_league_sizes_trained_on_are_read_from_the_report_or_assumed(
    tmp_path: Path, report: str | None, expected: tuple[int, int]
) -> None:
    if report is not None:
        (tmp_path / "report.json").write_text(report)
    assert trained_team_range(tmp_path) == expected


def _half_deep(tmp_path: Path) -> tuple[int, Path, list[str]]:
    """A corpus with every other draft made 25 rounds deep: how many drafts it holds,
    where it is, and the command that trains on it."""
    base = small_drafts()
    drafts = [
        _deepen(d.model_copy(update={"rounds": 25})) if n % 2 else d for n, d in enumerate(base)
    ]
    path = tmp_path / "corpus"
    write_drafts(path, drafts)
    args = ["predict", "train", "--corpus", str(path), *FAST_FLAGS, "--min-adp-drafts", "3"]
    return len(base), path, args


def _drafts_used(info: dict[str, Any]) -> int:
    used = info["train_drafts_available"] + info["test_drafts_available"]
    return int(used + sum(n for key, n in info["adp_tables"].items() if "/" not in key))


# (One training run per test: two in one test passed the 30 s limit on a busy machine.)
def test_training_leaves_deep_boards_out_unless_told_otherwise(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Half the corpus is made 25 rounds deep. By default none of it is trained on."""
    count, path, args = _half_deep(tmp_path)
    out = tmp_path / "default"
    assert cli.main([*args, "--out", str(out)]) == 0
    info = json.loads((out / "report.json").read_text())["info"]
    assert info["max_rounds"] == 22
    assert _drafts_used(info) == count - count // 2
    capsys.readouterr()
    with pytest.raises(SystemExit, match="cannot train: max_rounds"):
        cli.main([*args, "--max-rounds", "-3"])
    # `stats` names them, so nobody wonders where a third of the crawl went.
    assert cli.main(["predict", "stats", "--corpus", str(path)]) == 0
    printed = capsys.readouterr().out
    assert f"left out: deep board: {count // 2}" in printed
    assert "up to 22 rounds" in printed


def test_training_takes_deep_boards_when_told_to(tmp_path: Path) -> None:
    count, _, args = _half_deep(tmp_path)
    everything = tmp_path / "everything"
    assert cli.main([*args, "--max-rounds", "0", "--out", str(everything)]) == 0
    info = json.loads((everything / "report.json").read_text())["info"]
    assert info["max_rounds"] is None
    assert _drafts_used(info) == count
    assert trained_max_rounds(everything) is None


def _deepen(draft: CorpusDraft) -> CorpusDraft:
    """The same draft with enough made-up late picks to fill its (larger) board."""
    picks = list(draft.picks)
    for n in range(len(picks) + 1, draft.teams * draft.rounds + 1):
        rnd, team = (n - 1) // draft.teams + 1, (n - 1) % draft.teams + 1
        picks.append(CorpusPick(pick_no=n, round=rnd, team=team, player_id=f"late{n}"))
    return draft.model_copy(update={"picks": tuple(picks)})


@pytest.fixture(scope="module")
def trained(corpus: Path, tmp_path_factory: pytest.TempPathFactory) -> tuple[Path, str]:
    """One `predict train` run on the corpus, shared by the tests that need a trained
    models folder (a run takes about ten seconds). Returns the folder and what the
    command printed."""
    out_dir = tmp_path_factory.mktemp("trained") / "models"
    args = ["predict", "train", "--corpus", str(corpus), "--out", str(out_dir), *FAST_FLAGS]
    args += ["--min-adp-drafts", "5"]  # the corpus has about 15 ADP drafts a season
    printed = io.StringIO()
    with contextlib.redirect_stdout(printed):
        assert cli.main(args) == 0
    return out_dir, printed.getvalue()


@pytest.mark.timeout(120)  # a whole (small) training run; slower on shared CI machines
def test_train_command_fits_scores_and_saves(trained: tuple[Path, str]) -> None:
    out_dir, out = trained
    assert "baseline" in out
    assert '"test_season": "2026"' in out
    assert f"wrote models, adp.json and report to {out_dir}" in out
    assert SYNTHETIC_NOTICE not in out
    assert isinstance(load_model(out_dir / "choice.json"), LogitMixture)


def test_train_command_explains_what_is_missing(corpus: Path, tmp_path: Path) -> None:
    with pytest.raises(SystemExit, match="no corpus shards"):
        cli.main(["predict", "train", "--corpus", str(tmp_path / "nothing")])
    with pytest.raises(SystemExit, match="no corpus shards"):
        cli.main(["predict", "stats", "--corpus", str(tmp_path / "nothing")])
    with pytest.raises(SystemExit, match="cannot train: no held-out drafts in season 1999"):
        cli.main(["predict", "train", "--corpus", str(corpus), "--test-season", "1999"])


@pytest.mark.parametrize(
    "flags",
    [
        ["--archetypes", "0"],
        ["--archetypes", "a,b"],
        ["--sim-runs", "0"],
        ["--workers", "-1"],
        ["--workers", "65"],
    ],
)
def test_bad_flags_are_rejected(corpus: Path, flags: list[str]) -> None:
    with pytest.raises(SystemExit) as exit_info:
        cli.main(["predict", "train", "--corpus", str(corpus), *flags])
    assert exit_info.value.code == 2


@pytest.mark.timeout(120)
def test_history_command_checks_a_trained_model_on_the_corpus(
    corpus: Path, trained: tuple[Path, str], tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    out, _ = trained
    numbers = tmp_path / "checks" / "history.json"
    check = ["predict", "history", "--corpus", str(corpus), "--models", str(out),
             "--min-adp-drafts", "5", "--max-drafts", "6", "--out", str(numbers)]  # fmt: skip
    assert cli.main(check) == 0
    text = capsys.readouterr().out
    assert text.startswith("History check: 6 held-out drafts of season 2026, model archetypes")
    assert "held-out split: earlier seasons (the training run)" in text
    assert "no history" in text
    assert "all history x1" in text
    assert f"wrote {numbers}" in text
    saved = json.loads(numbers.read_text())
    assert saved["info"]["drafts_scored"] == 6
    assert saved["info"]["split_source"] == "the training run"
    assert set(saved["variants"]) >= {"no history", "same league only", "all history x1"}
    assert saved["verdict"] in text


@pytest.mark.timeout(120)
def test_history_command_tries_the_scales_and_caps_it_is_given(
    corpus: Path, trained: tuple[Path, str], tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    out, _ = trained
    numbers = tmp_path / "history.json"
    check = ["predict", "history", "--corpus", str(corpus), "--models", str(out),
             "--min-adp-drafts", "5", "--max-drafts", "6", "--out", str(numbers),
             "--scales", "1,3", "--caps", "0.8"]  # fmt: skip
    assert cli.main(check) == 0
    capsys.readouterr()
    assert list(json.loads(numbers.read_text())["variants"]) == [
        "no history",
        "same league only",
        "all history x1",
        "all history x3",
        "all history x1, cap 0.8",
        "all history x3, cap 0.8",
    ]


@pytest.mark.timeout(120)
def test_history_command_holds_the_weights_against_a_baseline_on_later_drafts(
    corpus: Path, trained: tuple[Path, str], tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    out, _ = trained
    numbers = tmp_path / "history.json"
    check = ["predict", "history", "--corpus", str(corpus), "--models", str(out),
             "--min-adp-drafts", "5", "--max-drafts", "3", "--skip-drafts", "3",
             "--out", str(numbers), "--weights", "3,0.75",
             "--baseline", "0.333,0.6"]  # fmt: skip
    assert cli.main(check) == 0
    text = capsys.readouterr().out
    saved = json.loads(numbers.read_text())
    assert "baseline x0.333, cap 0.6" in saved["variants"]
    assert "vs_baseline_ci95" in saved["variants"]["all history x1"]
    assert "Against 'baseline x0.333, cap 0.6'" in text
    weights = saved["info"]["weights"]
    assert (weights["league"], weights["max_weight"]) == (pytest.approx(0.9), 0.75)


@pytest.mark.parametrize(
    "flags",
    [
        ["--scales", "1,x"],
        ["--scales", "1,-2"],
        ["--scales", "nan"],
        ["--caps", "inf"],
        ["--caps", "1"],
        ["--caps", "0.5,1.5"],
        ["--caps", "-0.1"],
        ["--scales", "0"],
        ["--scales", "inf"],
        ["--scales", "1,2,3,4,5,6,7,8,9"],
        ["--baseline", "1"],
        ["--baseline", "0,0.6"],
        ["--baseline", "1,1"],
        ["--baseline", "1,0.5,2"],
        ["--skip-drafts", "-1"],
        ["--weights", "3"],
        ["--weights", "3,1"],
    ],
)
def test_history_command_refuses_numbers_it_cannot_try(tmp_path: Path, flags: list[str]) -> None:
    with pytest.raises(SystemExit) as exit_info:
        cli.main(
            ["predict", "history", "--corpus", str(tmp_path), "--models", str(tmp_path), *flags]
        )
    assert exit_info.value.code == 2


def test_history_command_explains_what_is_missing(corpus: Path, tmp_path: Path) -> None:
    with pytest.raises(SystemExit, match="no corpus shards"):
        cli.main(["predict", "history", "--corpus", str(tmp_path), "--models", str(tmp_path)])
    with pytest.raises(
        SystemExit, match=r"missing .*archetypes\.json \(run `ontheclock predict train"
    ):
        cli.main(["predict", "history", "--corpus", str(corpus), "--models", str(tmp_path)])
    # A saved model without styles (the single choice model under the archetypes name).
    single = tmp_path / "single"
    single.mkdir()
    save_model(follower(4.0), single / "archetypes.json")
    _write_report(single, Split("2026", by_hash=False, test_share=0.2))
    with pytest.raises(SystemExit, match="cannot check history: this model has one draft style"):
        cli.main(["predict", "history", "--corpus", str(corpus), "--models", str(single)])
    baseline = tmp_path / "baseline"
    baseline.mkdir()
    save_model(AdpNoiseModel(), baseline / "archetypes.json")
    with pytest.raises(
        SystemExit, match="cannot check history: the saved model has no draft styles"
    ):
        cli.main(["predict", "history", "--corpus", str(corpus), "--models", str(baseline)])


def _write_report(models_dir: Path, held_out: Split | None, **info: object) -> None:
    plan = {} if held_out is None else {"split_plan": held_out.to_dict()}
    (models_dir / "report.json").write_text(json.dumps({"info": {**plan, **info}}))


def _saved_archetypes(tmp_path: Path) -> Path:
    out = tmp_path / "models"
    out.mkdir()
    save_model(fast_pipeline().models["archetypes"], out / "archetypes.json")
    return out


def test_history_command_reports_a_season_it_cannot_score(corpus: Path, tmp_path: Path) -> None:
    """The season comes from the training run; a corpus without it can't be scored."""
    out = _saved_archetypes(tmp_path)
    _write_report(out, Split("1999", by_hash=False, test_share=0.2))
    args = ["predict", "history", "--corpus", str(corpus), "--models", str(out),
            "--min-adp-drafts", "5"]  # fmt: skip
    with pytest.raises(SystemExit, match="cannot check history: no held-out drafts in season 1999"):
        cli.main(args)
    with pytest.raises(SystemExit) as exit_info:  # the season is no longer a flag
        cli.main([*args, "--test-season", "2026"])
    assert exit_info.value.code == 2


@pytest.mark.parametrize(
    ("report", "problem"),
    [
        (None, "is missing"),
        ("not json", "can't be used"),
        ("[1, 2]", "can't be used"),
        ('{"scores": {}}', "can't be used"),
        ('{"info": {"test_season": "2026"}}', "can't be used"),
    ],
)
def test_history_command_needs_the_split_training_used(
    corpus: Path, tmp_path: Path, report: str | None, problem: str
) -> None:
    """Without the training run's report the check can't tell held-out drafts from
    training drafts, so it refuses instead of planning a split of its own."""
    out = _saved_archetypes(tmp_path)
    if report is not None:
        (out / "report.json").write_text(report)
    args = ["predict", "history", "--corpus", str(corpus), "--models", str(out),
            "--min-adp-drafts", "5"]  # fmt: skip
    with pytest.raises(SystemExit) as exit_info:
        cli.main(args)
    message = str(exit_info.value)
    assert message.startswith("cannot check history: ")
    assert f"report.json {problem}, so the drafts this model was trained on are not known" in (
        message
    )


def test_history_command_reads_reports_from_before_the_split_was_recorded(
    corpus: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    out = _saved_archetypes(tmp_path)
    _write_report(out, None, test_season="2026", split="earlier seasons")
    args = ["predict", "history", "--corpus", str(corpus), "--models", str(out),
            "--min-adp-drafts", "5", "--max-drafts", "3"]  # fmt: skip
    assert cli.main(args) == 0
    assert "held-out split: earlier seasons (the training run)" in capsys.readouterr().out


@pytest.mark.timeout(120)
def test_history_command_keeps_the_training_split_when_the_corpus_grows(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Train while the corpus has one season (split by draft id), then the crawl adds an
    earlier season. Planned afresh, the split would hold out the whole 2026 season,
    training drafts included; the check must keep to the drafts training held out."""
    by_season: dict[str, list[CorpusDraft]] = {"2025": [], "2026": []}
    for draft in small_drafts(60):
        by_season[draft.season].append(draft)
    corpus = tmp_path / "corpus"
    write_drafts(corpus, by_season["2026"])
    out = tmp_path / "models"
    train = ["predict", "train", "--corpus", str(corpus), "--out", str(out),
             "--min-adp-drafts", "5", *FAST_FLAGS]  # fmt: skip
    assert cli.main(train) == 0
    trained_with = Split.from_info(json.loads((out / "report.json").read_text())["info"])
    assert trained_with == Split("2026", by_hash=True, test_share=0.2, sealed_out=True)

    write_drafts(corpus, by_season["2025"])
    capsys.readouterr()
    numbers = tmp_path / "history.json"
    check = ["predict", "history", "--corpus", str(corpus), "--models", str(out),
             "--min-adp-drafts", "5", "--out", str(numbers)]  # fmt: skip
    assert cli.main(check) == 0
    text = capsys.readouterr().out
    assert "held-out split: same season, by draft id hash (the training run)" in text
    held_out = [d for d in by_season["2026"] if trained_with.role(d) == "test"]
    trained_on = [d for d in by_season["2026"] if trained_with.role(d) == "train"]
    assert held_out
    assert trained_on
    info = json.loads(numbers.read_text())["info"]
    assert 1 <= info["drafts_scored"] <= info["held_out_drafts_with_history"] <= len(held_out)


def test_demo_command_is_labelled_synthetic(capsys: pytest.CaptureFixture[str]) -> None:
    args = ["predict", "demo", "--drafts", "24", "--no-autopick", *FAST_FLAGS]
    assert cli.main([*args, "--calibration-drafts", "0"]) == 0
    out = capsys.readouterr().out
    assert '"calibration_drafts": 0' in out
    assert out.startswith(SYNTHETIC_NOTICE)
    assert out.rstrip().endswith(SYNTHETIC_NOTICE)
    assert '"data": "synthetic"' in out
    assert '"autopick_share": null' in out
    # The history check runs on the same made-up drafts (or says why it can't).
    assert "History check: " in out or "history check skipped: " in out


def test_demo_command_explains_when_it_has_too_few_drafts() -> None:
    with pytest.raises(SystemExit, match="cannot run the demo"):
        cli.main(["predict", "demo", "--drafts", "3", *FAST_FLAGS])


def test_drafts_are_scored_with_the_adp_known_before_their_week() -> None:
    """Drafts spread over weeks 31 to 33 with a minimum of 5 ADP drafts per table: the
    first week has nothing before it, so its drafts are left out and counted; the rest
    get the table through the week before theirs."""
    drafts = generate_drafts(
        small_world(),
        drafts=72,
        seasons=(2025, 2026),
        teams=TEAMS,
        rounds=ROUNDS,
        seed=5,
        weeks=(31, 32, 33),
    )
    dataset = DatasetConfig(min_adp_drafts=5)
    config = _config(dataset=dataset, eval=EvalConfig(sim_runs=20))
    result = run_pipeline(lambda: drafts, config)
    info = result.info
    model_half = [d for d in drafts if not is_adp_draft(d, 0.5)]
    without = [d for d in model_half if result.adp.table_for(d) is None]
    assert without
    assert all(d.start_week is not None and d.start_week.endswith("-W31") for d in without)
    left_out = info["drafts_without_adp"]
    assert left_out["train"] + left_out["test"] == len(without)
    used = info["train_drafts"] + info["calibration_drafts"] + info["test_drafts"]
    assert used == len(model_half) - len(without)
    assert info["train_drafts_available"] + info["test_drafts_available"] == len(model_half)
    assert info["undated_drafts_using_whole_season_adp"] == {"train": 0, "test": 0}
    assert set(info["adp_tables"]) == {"2025", "2025/ppr", "2026", "2026/ppr"}
    assert info["adp_weekly_tables"] == 12  # 2 seasons x (ppr, pooled) x 3 weeks
    for draft in model_half:
        table = result.adp.table_for(draft)
        if table is not None:
            assert draft.start_week is not None
            week_before = f"W{int(draft.start_week[-2:]) - 1}"
            assert table.key.endswith(f"@{draft.season}-{week_before}")
            adp_before = sum(
                is_adp_draft(d, 0.5)
                and d.season == draft.season
                and (d.start_week or "") < draft.start_week
                for d in drafts
            )
            assert table.drafts == adp_before


def test_undated_drafts_are_counted_in_the_report(result: PipelineResult) -> None:
    info = result.info
    assert info["undated_drafts_using_whole_season_adp"] == {
        "train": info["train_drafts"],
        "test": info["test_drafts"],
    }
    assert info["adp_weekly_tables"] == 0


def test_pipeline_says_when_adp_is_what_is_missing() -> None:
    drafts = small_drafts()
    config = _config(dataset=DatasetConfig(min_adp_drafts=1000))
    with pytest.raises(ValueError, match="left out because fewer than 1000 ADP drafts"):
        run_pipeline(lambda: drafts, config)


def test_keeper_drafts_are_modelled_but_stay_out_of_adp() -> None:
    """Every fourth draft has a kept player (its first pick). Those drafts give no ADP,
    and are still fitted and tested on."""

    def with_keeper(draft: CorpusDraft) -> CorpusDraft:
        first = draft.picks[0].model_copy(update={"is_keeper": True})
        return draft.model_copy(update={"picks": (first, *draft.picks[1:])})

    drafts = [with_keeper(d) if i % 4 == 0 else d for i, d in enumerate(small_drafts(48))]
    keeper_drafts = [d for d in drafts if d.picks[0].is_keeper]
    result = run_pipeline(lambda: drafts, _config(eval=EvalConfig(sim_runs=20)))
    info = result.info
    in_adp_half = sum(is_adp_draft(d, 0.5) for d in keeper_drafts)
    assert 0 < in_adp_half < len(keeper_drafts)
    assert info["adp_drafts_skipped_for_keepers"] == in_adp_half
    assert sum(info["adp_tables"][s] for s in ("2025", "2026")) == (
        sum(is_adp_draft(d, 0.5) for d in drafts) - in_adp_half
    )
    model_half = [d for d in drafts if not is_adp_draft(d, 0.5)]
    used = info["train_drafts"] + info["calibration_drafts"] + info["test_drafts"]
    assert used == len(model_half)
    assert info["drafts_without_adp"] == {"train": 0, "test": 0}
    # One pick fewer is scored in each held-out keeper draft.
    held_out = [d for d in model_half if d.season == "2026"]
    keepers_held_out = sum(d.picks[0].is_keeper for d in held_out)
    assert result.scores["choice"].picks <= sum(len(d.picks) for d in held_out) - keepers_held_out


def test_a_trained_model_predicts_a_live_draft(result: PipelineResult, tmp_path: Path) -> None:
    """End to end: what training saves is what the live predictor loads, and it gives
    sensible odds for a draft of the same season in progress."""
    result.save(tmp_path)
    table = result.adp.lookup("2026", "ppr")
    assert table is not None
    context = make_context(
        teams=TEAMS,
        rounds=ROUNDS,
        lineup=[slot for slot, count in LINEUP.items() for _ in range(count)],
        season="2026",
        scoring=ScoringSettings(points_per_reception=1.0),
    )
    engine = DraftEngine(context)
    for n, entry in enumerate(table.entries[:10], start=1):  # ten picks, in ADP order
        player = make_player(entry.player_id, entry.position)
        engine.apply(PickMade(pick=make_pick(context, n, player)))
    for model in ("archetypes", "choice", "baseline"):
        live = load_predictor(tmp_path, context, model=model, runs=300)
        assert live.adp == table
        report = live.predict(engine, "m3", rng=np.random.default_rng(0))
        assert (report.next_pick_no, report.following_pick_no) == (14, 19)
        assert report.runs == 300
        assert len(report.players) == live.rebuild(engine).state.available[0].sum()
        p_next = [p.p_next for p in report.players]
        # Three picks away: the best player left is probably gone, a late one is safe.
        assert p_next[0] < 0.7  # (300 runs: give or take 0.06)
        assert p_next[40] > 0.95
        assert sum(1 - p for p in p_next) == pytest.approx(3.0, abs=0.05)  # 3 players go
        following = [p.p_following for p in report.players]
        assert sum(1 - p for p in following if p is not None) == pytest.approx(7.0, abs=0.05)


# ------------------------------------------------------- the availability correction


def test_one_set_aside_draft_is_too_few_to_fit_a_correction(result: PipelineResult) -> None:
    assert result.info["availability_calibration"] == {"choice": None, "archetypes": None}
    assert result.corrections == []
    for name in ("choice", "archetypes"):
        model = result.models[name]
        assert isinstance(model, LogitMixture)
        assert model.availability_calibration is None
        assert result.scores[name].corrected_brier is None
    assert "availability correction" not in result.report()
    assert "availability archetypes, said -> real: " in result.report()


@pytest.fixture(scope="module")
def corrected() -> PipelineResult:
    """More drafts, and thresholds low enough for a correction to be fitted on the
    few set aside. Made-up drafts: this checks the machinery only."""
    config = _config(calibration_drafts=3, calibration_min_points=300, calibration_min_bin=40)
    return run_pipeline(lambda: small_drafts(count=80), config)


def test_the_correction_is_fitted_on_drafts_set_aside_from_training(
    corrected: PipelineResult,
) -> None:
    info = corrected.info
    model_half = [d for d in small_drafts(count=80) if not is_adp_draft(d, 0.5)]
    before_test = sum(d.season == "2025" for d in model_half)
    assert info["calibration_drafts"] == 3
    assert info["train_drafts"] == before_test - 3 >= 15
    for name in ("choice", "archetypes"):
        model = corrected.models[name]
        assert isinstance(model, LogitMixture)
        fitted = model.availability_calibration
        assert fitted is not None
        assert fitted.drafts == 3
        assert fitted.points >= 300
        assert info["availability_calibration"][name] == fitted.to_dict()
        score = corrected.scores[name]
        assert score.corrected_brier is not None
        assert 0 < score.corrected_brier < 0.25
    assert not isinstance(corrected.models["baseline"], LogitMixture)
    assert corrected.scores["baseline"].corrected_brier is None


def test_the_report_says_what_the_correction_did_on_the_held_out_drafts(
    corrected: PipelineResult, tmp_path: Path
) -> None:
    assert [c["model"] for c in corrected.corrections] == ["choice", "archetypes"]
    for effect in corrected.corrections:
        score = corrected.scores[effect["model"]]
        assert effect["brier"] == score.brier
        assert effect["corrected_brier"] == score.corrected_brier
        assert effect["brier_delta"] == pytest.approx(effect["corrected_brier"] - effect["brier"])
        lo, hi = effect["brier_delta_ci95"]
        assert lo <= hi
        assert isinstance(effect["helps"], bool)
    # Models are still compared as simulated.
    assert corrected.comparisons[1]["brier_delta"] == pytest.approx(
        corrected.scores["archetypes"].brier - corrected.scores["choice"].brier
    )
    text = corrected.report()
    assert text.count("availability correction HELPS") + text.count("does NOT reliably") == 2
    # Each band of late players is named with its points and whether it got a map:
    # a band without one is where a miss can stay unseen.
    for name in ("choice", "archetypes"):
        model = corrected.models[name]
        assert isinstance(model, LogitMixture)
        fitted = model.availability_calibration
        assert fitted is not None
        bands = corrected.info["availability_late_bands"][name]
        assert [band["from"] for band in bands] == list(LATE_FROM)
        assert [band["from"] for band in bands if band["fitted"]] == [
            start for start, _ in fitted.late
        ]
        assert all(isinstance(band["points"], int) for band in bands)
        line = next(
            one
            for one in text.splitlines()
            if one.startswith(f"availability correction for late players, {name}: ")
        )
        for band in bands:
            how = "own map" if band["fitted"] else "NO map of its own"
            assert f"{band['from']:g}+ picks late: {how} ({band['points']} points)" in line
    assert corrected.info["calibration_min_late_points"] == MIN_LATE_POINTS
    with pytest.raises(ValueError, match="calibration_min_late_points"):
        _config(calibration_min_late_points=0)
    assert "availability archetypes corrected, said -> real: " in text
    out = tmp_path / "models"
    corrected.save(out)
    saved = json.loads((out / "report.json").read_text())
    assert saved["corrections"] == corrected.corrections
    assert "corrected_brier" in saved["scores"]["archetypes"]
    assert "corrected_brier" not in saved["scores"]["baseline"]
    loaded = load_model(out / "archetypes.json")
    archetypes = corrected.models["archetypes"]
    assert isinstance(loaded, LogitMixture)
    assert isinstance(archetypes, LogitMixture)
    assert loaded.availability_calibration == archetypes.availability_calibration
    assert isinstance(loaded.availability_calibration, AvailabilityCalibration)


def test_setting_no_drafts_aside_fits_no_correction_and_trains_on_them_all() -> None:
    without = run_pipeline(lambda: small_drafts(), _config(calibration_drafts=0))
    model_half = [d for d in small_drafts() if not is_adp_draft(d, 0.5)]
    assert without.info["calibration_drafts"] == 0
    assert without.info["train_drafts"] == sum(d.season == "2025" for d in model_half)
    assert without.info["availability_calibration"] == {"choice": None, "archetypes": None}
    assert without.corrections == []


def test_never_more_than_a_fifth_of_the_training_drafts_is_set_aside() -> None:
    greedy = run_pipeline(lambda: small_drafts(), _config(calibration_drafts=10_000))
    assert greedy.info["calibration_drafts"] == 1
    assert greedy.info["train_drafts"] == 7


@pytest.mark.parametrize(
    "changes",
    [
        {"calibration_drafts": -1},
        {"calibration_min_points": 0},
        {"calibration_min_bin": 0},
    ],
)
def test_calibration_settings_are_checked(changes: dict[str, int]) -> None:
    with pytest.raises(ValueError, match="calibration"):
        _config(**changes)


def test_the_train_command_refuses_a_negative_number_of_drafts_to_set_aside(
    capsys: pytest.CaptureFixture[str],
) -> None:
    with pytest.raises(SystemExit):
        cli.main(["predict", "demo", "--calibration-drafts", "-1", *FAST_FLAGS])
    assert "must be 0 or more" in capsys.readouterr().err


# ------------------------------------------------------------------------ the seal


def test_the_seal_keeps_its_drafts_out_of_fitting_and_scoring(seal: None) -> None:
    drafts = small_drafts(80)
    model_half = [d for d in drafts if not is_adp_draft(d, 0.5)]
    sealed = [d for d in model_half if is_sealed(d)]
    assert {d.season for d in sealed} == {"2025", "2026"}  # (or this checks nothing)
    seen: list[str] = []
    real = pipeline_module._prepare

    def watched(chosen: Iterable[CorpusDraft], book: AdpBook) -> Any:
        chosen = list(chosen)
        seen.extend(d.draft_hash for d in chosen)
        return real(chosen, book)

    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(pipeline_module, "_prepare", watched)
        result = run_pipeline(lambda: drafts, _config(calibration_drafts=2))
    # Every draft that was fitted, set aside or scored went through there.
    assert seen
    assert not set(seen) & {d.draft_hash for d in sealed}
    info = result.info
    assert info["sealed_drafts_left_out"] == {
        "train": sum(d.season == "2025" for d in sealed),
        "test": sum(d.season == "2026" for d in sealed),
    }
    open_drafts = [d for d in model_half if not is_sealed(d)]
    assert info["train_drafts_available"] == sum(d.season == "2025" for d in open_drafts)
    assert info["test_drafts_available"] == sum(d.season == "2026" for d in open_drafts)
    assert info["split_plan"]["sealed_out"] is True
    assert result.report().splitlines()[-1] == (
        "sealed final-test drafts left out, neither fitted nor scored: "
        f"{info['sealed_drafts_left_out']['train']} on the training side, "
        f"{info['sealed_drafts_left_out']['test']} held-out"
    )


def test_a_sealed_draft_has_no_role_in_a_run_that_left_it_out(seal: None) -> None:
    drafts = small_drafts(80)
    sealed = next(d for d in drafts if is_sealed(d) and d.season == "2025")
    plain = next(d for d in drafts if not is_sealed(d) and d.season == "2025")
    new = Split("2026", by_hash=False, test_share=0.2, sealed_out=True)
    old = Split("2026", by_hash=False, test_share=0.2)
    assert new.role(sealed) is None
    assert new.role(plain) == "train"
    # A model from before the seal reached training may have been fitted on it.
    assert old.role(sealed) == "train"
    assert new.role_of("2025", 0.5, sealed=True) is None
    assert new.role_of("2025", 0.5) == "train"
    by_hash = Split("2026", by_hash=True, test_share=0.2, sealed_out=True)
    sealed_2026 = next(d for d in drafts if is_sealed(d) and d.season == "2026")
    assert by_hash.role(sealed_2026) is None


def test_reports_say_whether_the_seal_was_kept() -> None:
    new = Split("2026", by_hash=False, test_share=0.2, sealed_out=True)
    assert Split.from_info({"split_plan": new.to_dict()}) == new
    # A report from before says nothing: its run did not leave the sealed drafts out.
    before = {"split_plan": {"test_season": "2026", "by_hash": False, "test_share": 0.2}}
    assert Split.from_info(before).sealed_out is False
    with pytest.raises(ValueError, match="does not say which drafts were held out"):
        Split.from_info({"split_plan": {**new.to_dict(), "sealed_out": "yes"}})
    assert pipeline_module.plan_split(Counter({"2025": 3, "2026": 3}), PipelineConfig()).sealed_out
