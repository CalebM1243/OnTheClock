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
    GroupCheck,
    compare,
    compare_same_weeks,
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
HURT = range(5, 25)
"""The players who go 40 picks later in drafts held after their injuries (``hurt``)."""
EARLY, LATE = "2026-W20", "2026-W35"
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
    week: str | None = None,
    hurt: bool = False,
    kept: frozenset[int] = frozenset(),
) -> list[CorpusDraft]:
    """``count`` drafts that take the pool roughly in order (each player a few picks
    early or late). A ``startup`` group values the ``YOUNG`` players 40 picks higher.
    ``hurt`` drafts are held after the ``HURT`` players' injuries. ``kept`` are the pick
    numbers that are kept players."""
    rng = np.random.default_rng(seed)
    out = []
    for n in range(count):
        value = np.arange(POOL, dtype=float)
        if startup:
            value[list(YOUNG)] -= 40
        if hurt:
            value[list(HURT)] += 40
        order = np.argsort(value + rng.normal(0, 4, POOL), kind="stable")
        players = [(name(int(i)), Position.RB) for i in order[: TEAMS * rounds]]
        draft = make_draft(
            players,
            teams=TEAMS,
            rounds=rounds,
            draft_hash=f"{prefix}-{seed}-{n}",
            season=season,
            league_kind=kind,
            start_week=week,
            keepers=kept,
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
    # None of these drafts has a date: they are compared as one week, all of them.
    assert [(g.compared, g.weeks, g.span) for g in cell.groups] == [(60, 1, None), (90, 1, None)]
    assert cell.halves.compared == cell.halves.drafts
    assert 45 <= cell.halves.drafts <= 75  # one half of the 120, split by draft id
    for group in (cell.halves, *cell.groups):
        assert group.season_gap == pytest.approx(group.gap, abs=0.05)


def timed(count: int, late_share: float, *, seed: int, **kwargs: object) -> list[CorpusDraft]:
    """Drafts of two weeks; the ``LATE`` ones are held after the injuries."""
    late = round(count * late_share)
    return [
        *drafts(count - late, seed=seed, week=EARLY, **kwargs),  # type: ignore[arg-type]
        *drafts(late, seed=seed + 100, week=LATE, hurt=True, **kwargs),  # type: ignore[arg-type]
    ]


def test_drafting_at_another_time_of_year_is_not_a_different_kind_of_draft() -> None:
    # The reference drafts mostly after the injuries, the deep group mostly before.
    # Over the whole season their ADPs are far apart; week by week they are the same.
    corpus = [
        *timed(200, 0.8, seed=1),
        *timed(150, 0.2, seed=2, rounds=23, prefix="deep"),
    ]
    (cell,) = run_format_check(corpus, SMALL).cells
    (deep,) = cell.groups
    assert deep.season_gap > 5
    assert deep.gap < 1.5
    assert 0.5 < deep.times_chance < 1.8
    assert (deep.drafts, deep.compared, deep.weeks) == (150, 150, 2)
    assert deep.span == (EARLY, EARLY, LATE)
    # The halves of the reference have the same mix of weeks, so nothing changes there.
    assert 0.5 < cell.halves.times_chance < 1.8
    assert cell.halves.season_gap < 2.5
    assert cell.halves.weeks == 2


def test_a_different_kind_of_draft_still_stands_out_week_by_week() -> None:
    corpus = [
        *timed(200, 0.8, seed=1),
        *timed(150, 0.2, seed=2, rounds=23, startup=True, prefix="startup"),
    ]
    (cell,) = run_format_check(corpus, SMALL).cells
    (startup,) = cell.groups
    assert startup.times_chance > 10
    assert {m.name for m in startup.movers} <= {name(i) for i in YOUNG}
    # The hurt players moved with the calendar, not with the group.
    assert not {m.name for m in startup.movers} & {name(i) for i in HURT}


def test_weeks_the_reference_does_not_cover_are_left_out_and_counted() -> None:
    reference = [*drafts(80, seed=1, week=LATE), *drafts(3, seed=5, week="2026-W30", prefix="thin")]
    spring = [
        *drafts(40, rounds=23, seed=2, week="2026-W10", prefix="spring"),  # no reference at all
        *drafts(20, rounds=23, seed=3, week="2026-W30", prefix="thin-week"),  # 3 drafts: too few
        *drafts(30, rounds=23, seed=4, week=LATE, prefix="late"),
    ]
    (cell,) = run_format_check([*reference, *spring], SMALL).cells
    (deep,) = cell.groups
    assert (deep.drafts, deep.compared, deep.weeks) == (90, 30, 1)
    assert deep.span == ("2026-W10", "2026-W30", LATE)
    assert 0.5 < deep.times_chance < 1.8

    # With too few drafts left to compare, the group is named and not judged.
    check = run_format_check([*reference, *spring[:-15]], SMALL)
    assert check.cells[0].groups == ()
    assert check.skipped == (
        "2026/ppr: redraft, 23+ rounds has 15 of its 75 drafts in weeks the reference "
        "covers (needs 20)",
    )
    # A lower bar for a week lets the thin week in.
    loose = FormatCheckConfig(min_reference_drafts=40, min_group_drafts=20, min_week_drafts=3)
    (deep,) = run_format_check([*reference, *spring], loose).cells[0].groups
    assert (deep.compared, deep.weeks) == (50, 2)


def test_one_draft_a_week_borrows_the_whole_season_spread() -> None:
    weeks = [f"2026-W{w:02d}" for w in range(10, 40)]
    reference = [d for w in weeks for d in drafts(6, seed=int(w[-2:]), week=w, prefix=f"r{w}")]
    lone = [d for w in weeks for d in drafts(1, rounds=23, seed=500 + int(w[-2:]), week=w)]
    (cell,) = run_format_check([*reference, *lone], SMALL).cells
    (deep,) = cell.groups
    assert (deep.drafts, deep.compared, deep.weeks) == (30, 30, 30)
    assert math.isfinite(deep.chance_gap)
    assert 0.5 < deep.times_chance < 1.8


def test_drafts_with_kept_players_are_left_out_as_they_are_from_training_adp() -> None:
    # A keeper league that drafts exactly like redraft, with one kept player per team
    # from the middle rounds: everyone else goes earlier, which is not a format.
    with_kept = drafts(
        60, seed=2, kind=LeagueKind.KEEPER, prefix="kept", kept=frozenset(range(41, 49))
    )
    without = drafts(50, seed=3, kind=LeagueKind.KEEPER, prefix="plain")
    check = run_format_check([*drafts(120, seed=1), *with_kept, *without], SMALL)
    assert check.kept_player_drafts == 60
    (cell,) = check.cells
    (keeper,) = cell.groups
    assert (keeper.label, keeper.drafts) == ("keeper, up to 16 rounds", 50)
    assert 0.5 < keeper.times_chance < 1.8
    assert check.report().splitlines()[-2:] == [
        "Not compared:",
        "  60 drafts with kept players (training takes no ADP from them either)",
    ]
    # Counted, never compared, even when they are all a group has.
    alone = run_format_check([*drafts(120, seed=1), *with_kept], SMALL)
    assert alone.cells[0].groups == ()
    assert alone.kept_player_drafts == 60
    assert alone.skipped == ()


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
        "season",
    ]
    assert lines[start + 2].strip().startswith(HALVES)
    row = lines[start + 3]
    assert row.strip().startswith("redraft, 23+ rounds")
    assert row.split()[3] == "40/40"
    assert "differs most: player-0" in lines[start + 4]
    assert "(RB)" in lines[start + 4]
    assert " to " in lines[start + 4]
    assert lines[-2:] == [
        "Not compared:",
        "  2026/ppr: redraft, 17-22 rounds has 3 drafts (needs 20)",
    ]
    # Every line fits a terminal without wrapping the numbers out of their columns.
    assert max(len(line) for line in lines[: start + 4]) <= 100

    dated = run_format_check(
        [*timed(100, 0.5, seed=1), *timed(60, 0.5, seed=2, rounds=23, prefix="deep")], SMALL
    ).report()
    assert f"      drafted {EARLY} to {LATE}, half of them by {EARLY}; 2 weeks compared" in dated
    assert dated.count("weeks compared") == 1  # not under the halves row
    assert (
        f"2026/ppr: reference has 100 drafts, drafted {EARLY} to {LATE}, half of them by {EARLY}"
        in dated
    )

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
    assert math.isinf(GroupCheck("x", 1, 1, 1.0, 0.0, 1.0).times_chance)
    assert math.isnan(unknown.times_chance)  # not "infinitely far from chance"

    # The same when it is the week-by-week comparison that has nothing to go on.
    empty = compare_same_weeks({}, {}, reference.entries, "nobody", min_week_drafts=1, movers=3)
    assert (empty.drafts, empty.compared, empty.players, empty.span) == (0, 0, 0, None)
    assert math.isnan(empty.gap)
    assert math.isnan(empty.times_chance)


@pytest.mark.parametrize(
    "changes",
    [
        {"top_players": 5},
        {"min_reference_drafts": 1},
        {"min_group_drafts": 0},
        {"min_week_drafts": 0},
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
    dated = tmp_path / "dated"
    write_drafts(
        dated,
        [
            *drafts(70, seed=1, week=LATE),
            *drafts(4, seed=3, week=EARLY, prefix="thin"),
            *drafts(40, rounds=23, seed=2, week=EARLY, prefix="deep"),
        ],
    )
    assert cli.main(["predict", "formats", "--corpus", str(dated), "--min-drafts", "25"]) == 0
    assert "has 0 of its 40 drafts in weeks the reference covers" in capsys.readouterr().out
    args = ["predict", "formats", "--corpus", str(dated), "--min-drafts", "25"]
    assert cli.main([*args, "--min-week-drafts", "4"]) == 0
    assert "40/40" in capsys.readouterr().out
    with pytest.raises(SystemExit, match="cannot compare formats: top_players"):
        cli.main(["predict", "formats", "--corpus", str(path), "--top", "3"])
    with pytest.raises(SystemExit, match="no corpus shards"):
        cli.main(["predict", "formats", "--corpus", str(tmp_path / "nothing")])
