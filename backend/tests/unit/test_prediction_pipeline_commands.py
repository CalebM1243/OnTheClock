"""The ``predict`` commands (stats, train, history, demo) on a small made-up corpus.
In a file of their own so the test run spreads over the workers."""

from __future__ import annotations

import contextlib
import io
import json
import shutil
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from ontheclock import cli
from ontheclock.domain.enums import LeagueKind
from ontheclock.prediction.cli import SYNTHETIC_NOTICE
from ontheclock.prediction.corpus import CorpusDraft, CorpusPick, write_drafts
from ontheclock.prediction.models import AdpNoiseModel, LogitMixture, load_model, save_model
from ontheclock.prediction.pipeline import (
    Split,
    trained_max_rounds,
    trained_team_range,
)
from tests.prediction_helpers import (
    follower,
    nothing_sealed,
    quick_command_fits,
    small_drafts,
)

# Every test here runs whole (small) pipeline fits or history checks: 8 to 19 s each
# with coverage on 4 busy workers (12-16), and CI machines run up to 1.5 times slower,
# which put several past the default 30 s limit (issue 287). Still a hang guard.
pytestmark = pytest.mark.timeout(120)

FAST_FLAGS = ["--archetypes", "2", "--em-rounds", "2", "--sim-runs", "10", "--max-eval-drafts", "2"]


@pytest.fixture(scope="module", autouse=True)
def quick_fits() -> Iterator[None]:
    with quick_command_fits():
        yield


@pytest.fixture(scope="module", autouse=True)
def no_seal() -> Iterator[None]:
    """These tests count their made-up drafts one by one, so here the seal takes none of
    them; what it does take is tested on its own (the tests that ask for ``seal``)."""
    with nothing_sealed():
        yield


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


@pytest.mark.timeout(120)
def test_history_command_holds_the_form_before_against_the_one_now(
    corpus: Path, trained: tuple[Path, str], tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    out, _ = trained
    numbers = tmp_path / "history.json"
    check = ["predict", "history", "--corpus", str(corpus), "--models", str(out),
             "--min-adp-drafts", "5", "--max-drafts", "3", "--scales", "1",
             "--out", str(numbers), "--baseline", "1,0.6", "--baseline-start-only"]  # fmt: skip
    assert cli.main(check) == 0
    text = capsys.readouterr().out
    saved = json.loads(numbers.read_text())
    assert saved["info"]["baseline"]["name"] == "baseline x1, cap 0.6, start only"
    assert "vs_baseline_ci95" in saved["variants"]["all history x1"]
    assert "Against 'baseline x1, cap 0.6, start only'" in text
    with pytest.raises(SystemExit, match="needs a baseline"):
        cli.main([*check[:-3], "--baseline-start-only"])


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


def _saved_archetypes(trained: tuple[Path, str], tmp_path: Path) -> Path:
    """The model of the shared training run alone, without that run's report."""
    out = tmp_path / "models"
    out.mkdir()
    shutil.copy(trained[0] / "archetypes.json", out)
    return out


def test_history_command_reports_a_season_it_cannot_score(
    corpus: Path, trained: tuple[Path, str], tmp_path: Path
) -> None:
    """The season comes from the training run; a corpus without it can't be scored."""
    out = _saved_archetypes(trained, tmp_path)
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
    corpus: Path, trained: tuple[Path, str], tmp_path: Path, report: str | None, problem: str
) -> None:
    """Without the training run's report the check can't tell held-out drafts from
    training drafts, so it refuses instead of planning a split of its own."""
    out = _saved_archetypes(trained, tmp_path)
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
    corpus: Path, trained: tuple[Path, str], tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    out = _saved_archetypes(trained, tmp_path)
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
