"""The format check: does a group of drafts pick like the ordinary ones?"""

from __future__ import annotations

import math
from pathlib import Path

import numpy as np
import pytest

from ontheclock import cli
from ontheclock.domain.enums import LeagueKind, Position, RosterSlot
from ontheclock.prediction.adp import compute_adp
from ontheclock.prediction.corpus import CorpusDraft, write_drafts
from ontheclock.prediction.formats import (
    DEEP,
    HALVES,
    MEDIUM,
    REFERENCE,
    SHALLOW,
    FormatCheckConfig,
    compare,
    group_label,
    rounds_bucket,
    run_format_check,
)
from ontheclock.prediction.synthetic import LINEUP
from tests.prediction_helpers import make_draft

TEAMS = 8
POOL = 8 * 23
"""Enough players for the deepest board used here."""
YOUNG = range(60, 80)
"""The players a "startup" group takes far earlier than everyone else."""
SMALL = FormatCheckConfig(top_players=100, min_reference_drafts=40, min_group_drafts=20)


def name(index: int) -> str:
    return f"player-{index:03d}"


def drafts(
    count: int,
    *,
    rounds: int = 15,
    seed: int,
    startup: bool = False,
    season: str = "2026",
    kind: LeagueKind = LeagueKind.REDRAFT,
    superflex: bool = False,
    prefix: str = "d",
) -> list[CorpusDraft]:
    """``count`` drafts that take the pool roughly in order (each player a few picks
    early or late). A ``startup`` group values the ``YOUNG`` players 40 picks higher."""
    rng = np.random.default_rng(seed)
    out = []
    for n in range(count):
        value = np.arange(POOL, dtype=float)
        if startup:
            value[list(YOUNG)] -= 40
        order = np.argsort(value + rng.normal(0, 4, POOL), kind="stable")
        players = [(name(int(i)), Position.RB) for i in order[: TEAMS * rounds]]
        draft = make_draft(
            players,
            teams=TEAMS,
            rounds=rounds,
            draft_hash=f"{prefix}-{seed}-{n}",
            season=season,
            league_kind=kind,
        )
        out.append(draft.model_copy(update={"superflex": superflex}))
    return out


def test_board_depth_buckets_and_group_names() -> None:
    assert [rounds_bucket(r) for r in (1, 15, 16, 17, 22, 23, 40)] == [
        SHALLOW, SHALLOW, SHALLOW, MEDIUM, MEDIUM, DEEP, DEEP,
    ]  # fmt: skip
    assert REFERENCE == "redraft, up to 16 rounds"
    (deep,) = drafts(1, rounds=23, seed=1, kind=LeagueKind.KEEPER)
    assert group_label(deep) == "keeper, 23+ rounds"


def test_a_group_that_drafts_the_same_way_shows_a_gap_no_larger_than_chance() -> None:
    corpus = [
        *drafts(120, seed=1),
        *drafts(90, rounds=23, seed=2, prefix="deep"),
        *drafts(60, rounds=20, seed=3, prefix="mid"),
    ]
    (cell,) = run_format_check(corpus, SMALL).cells
    assert cell.key == "2026/ppr"
    assert cell.reference_drafts == 120
    assert [g.label for g in cell.groups] == ["redraft, 17-22 rounds", "redraft, 23+ rounds"]
    for group in (cell.halves, *cell.groups):
        assert group.players == 100
        assert group.gap < 1.5  # picks
        assert 0.5 < group.times_chance < 1.8
        assert group.rank_correlation > 0.99
    assert cell.halves.label == HALVES
    assert cell.halves.movers == ()
    assert [g.drafts for g in cell.groups] == [60, 90]


def test_a_startup_group_stands_out_and_names_who_moved() -> None:
    corpus = [
        *drafts(120, seed=1),
        *drafts(90, rounds=23, seed=2, prefix="same"),
        *drafts(90, rounds=23, seed=4, startup=True, kind=LeagueKind.KEEPER, prefix="startup"),
    ]
    (cell,) = run_format_check(corpus, SMALL).cells
    startup, same = cell.groups  # in name order: keeper before redraft
    assert startup.label == "keeper, 23+ rounds"
    assert same.times_chance < 1.8
    # 20 players moved 40 picks, and the 40 between them and their new place moved 20.
    assert startup.gap > 10
    assert startup.times_chance > 10
    assert startup.rank_correlation < 0.9
    assert len(startup.movers) == 6
    young = {name(i) for i in YOUNG}
    assert {m.name for m in startup.movers} <= young
    assert all(m.change < -30 for m in startup.movers)  # earlier, by about 40
    assert all(m.position is Position.RB for m in startup.movers)


def test_each_season_and_scoring_format_is_judged_on_its_own() -> None:
    corpus = [
        *drafts(60, seed=1),
        *drafts(40, rounds=23, seed=2, startup=True, prefix="a"),
        *drafts(60, seed=3, superflex=True, prefix="sf"),
        *drafts(40, rounds=23, seed=4, superflex=True, prefix="sf-deep"),
        *drafts(60, seed=5, season="2025", prefix="old"),
    ]
    check = run_format_check(corpus, SMALL)
    by_key = {cell.key: cell for cell in check.cells}
    assert list(by_key) == ["2025/ppr", "2026/ppr", "2026/ppr-sf"]
    assert by_key["2025/ppr"].groups == ()
    assert by_key["2026/ppr"].groups[0].times_chance > 10
    assert by_key["2026/ppr-sf"].groups[0].times_chance < 1.8


def test_groups_too_small_to_judge_are_named_not_judged() -> None:
    corpus = [
        *drafts(60, seed=1),
        *drafts(5, rounds=23, seed=2, prefix="few"),
        *drafts(30, seed=3, season="2025", prefix="old"),
        *drafts(25, rounds=23, seed=4, season="2025", prefix="old-deep"),
        *drafts(10, rounds=20, seed=5, season="2024", prefix="older"),
    ]
    check = run_format_check(corpus, SMALL)
    assert [cell.key for cell in check.cells] == ["2026/ppr"]
    assert check.cells[0].groups == ()
    assert check.skipped == (
        "2024/ppr: the reference group has 0 drafts (needs 40); 10 drafts of other groups",
        "2025/ppr: the reference group has 30 drafts (needs 40); 25 drafts of other groups",
        "2026/ppr: redraft, 23+ rounds has 5 drafts (needs 20)",
    )


def test_drafts_the_training_would_not_use_are_not_compared_either() -> None:
    dynasty = [
        d.model_copy(update={"scoring_type": "dynasty_ppr"})
        for d in drafts(40, rounds=23, seed=2, startup=True, prefix="dyn")
    ]
    idp = [
        d.model_copy(update={"roster_slots": {**LINEUP, RosterSlot.LB: 2}})
        for d in drafts(40, rounds=20, seed=3, prefix="idp")
    ]
    mocks = drafts(40, rounds=20, seed=5, kind=LeagueKind.MOCK, prefix="mock")
    check = run_format_check([*drafts(60, seed=1), *dynasty, *idp, *mocks], SMALL)
    (cell,) = check.cells
    assert cell.groups == ()
    assert check.skipped == ()


def test_the_report_reads_as_a_table_with_the_reference_first() -> None:
    corpus = [
        *drafts(60, seed=1),
        *drafts(40, rounds=23, seed=2, startup=True, prefix="startup"),
        *drafts(3, rounds=20, seed=3, prefix="few"),
    ]
    text = run_format_check(corpus, SMALL).report()
    lines = text.splitlines()
    assert lines[0] == "Do other kinds of draft pick like the usual one?"
    assert "top 100 players" in lines[1]
    start = lines.index("2026/ppr: reference has 60 drafts")
    assert lines[start + 1].split() == [
        "group",
        "drafts",
        "gap",
        "by",
        "chance",
        "x",
        "chance",
        "rank",
    ]
    assert lines[start + 2].strip().startswith(HALVES)
    row = lines[start + 3]
    assert row.strip().startswith("redraft, 23+ rounds")
    assert row.split()[3] == "40"
    assert "differs most: player-0" in lines[start + 4]
    assert "(RB)" in lines[start + 4]
    assert " to " in lines[start + 4]
    assert lines[-2:] == [
        "Not compared:",
        "  2026/ppr: redraft, 17-22 rounds has 3 drafts (needs 20)",
    ]
    # Every line fits a terminal without wrapping the numbers out of their columns.
    assert max(len(line) for line in lines[: start + 4]) <= 100

    empty = run_format_check(drafts(5, seed=1), SMALL).report()
    assert "No season and scoring format has a large enough reference group." in empty


def test_players_a_group_never_drafted_are_left_out_of_its_averages() -> None:
    reference = compute_adp(drafts(40, seed=1), min_share=0.0)
    shallow = compute_adp(drafts(40, rounds=5, seed=2), min_share=0.0)  # 40 picks a draft
    partial = compare(reference, shallow, "shallow", top=100, movers=3)
    assert 40 <= partial.players < 100
    assert math.isfinite(partial.gap)
    nothing = compute_adp([], min_share=0.0)
    unknown = compare(reference, nothing, "nobody", top=100, movers=3)
    assert unknown.players == 0
    assert math.isnan(unknown.gap)
    assert unknown.movers == ()
    assert math.isinf(partial.__class__("x", 1, 1, 1.0, 0.0, 1.0).times_chance)


@pytest.mark.parametrize(
    "changes",
    [
        {"top_players": 5},
        {"min_reference_drafts": 1},
        {"min_group_drafts": 0},
        {"movers": -1},
    ],
)
def test_settings_that_make_no_sense_are_refused(changes: dict[str, int]) -> None:
    with pytest.raises(ValueError, match=r"must be|need"):
        FormatCheckConfig(**changes)  # type: ignore[arg-type]


def test_formats_command(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    path = tmp_path / "corpus"
    write_drafts(
        path,
        [*drafts(70, seed=1), *drafts(40, rounds=23, seed=2, startup=True, prefix="startup")],
    )
    assert cli.main(["predict", "formats", "--corpus", str(path), "--min-drafts", "25"]) == 0
    out = capsys.readouterr().out
    assert "2026/ppr: reference has 70 drafts" in out
    assert "redraft, 23+ rounds" in out
    assert "differs most:" in out
    with pytest.raises(SystemExit, match="cannot compare formats: top_players"):
        cli.main(["predict", "formats", "--corpus", str(path), "--top", "3"])
    with pytest.raises(SystemExit, match="no corpus shards"):
        cli.main(["predict", "formats", "--corpus", str(tmp_path / "nothing")])
