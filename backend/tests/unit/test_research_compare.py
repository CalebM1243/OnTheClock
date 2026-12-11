"""Two sets of findings side by side: what differs, and by how much."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from ontheclock import cli
from ontheclock.research.compare import (
    MAX_LISTED,
    Difference,
    Spread,
    compare_findings,
    describe_comparison,
)
from ontheclock.research.store import ResearchStore
from tests.research_helpers import SEASON, keep_findings, pack_for, player
from tests.research_helpers import made_up_finding as finding


def test_findings_are_matched_by_player_and_question() -> None:
    first = [finding(1, 0.03), finding(1, None, criterion="age_arc"), finding(2, 0.05)]
    second = [finding(1, -0.03), finding(1, None, criterion="age_arc"), finding(3, 0.05)]
    found = compare_findings(first, second)
    assert (found.in_both, found.identical) == (2, 1)
    assert found.only_first == (("sleeper:2", "usage_role"),)
    assert found.only_second == (("sleeper:3", "usage_role"),)
    assert found.differences == (Difference("sleeper:1", "usage_role", "points_pct", 0.03, -0.03),)
    points = found.spreads["points_pct"]
    # 0.06 apart in one of the two findings both have.
    assert points.differed == 1
    assert points.largest == pytest.approx(0.06)
    assert points.mean == pytest.approx(0.03)
    assert found.spreads["confidence"] == Spread(differed=0, mean=0.0, largest=0.0)


def test_an_effect_left_out_counts_as_no_change() -> None:
    # "Nothing" against "3% more" is 0.03 apart; no games against 15 is two games.
    first = [
        finding(1, None),
        finding(1, None, criterion="injury_risk"),
        finding(1, None, criterion="upside_contingency", upside_pct=0.1),
    ]
    second = [
        finding(1, 0.03),
        finding(1, None, criterion="injury_risk", games_expected=15.0, confidence=0.5),
        finding(1, None, criterion="upside_contingency"),
    ]
    found = compare_findings(first, second)
    sizes = {(one.criterion, one.measure): one.size for one in found.differences}
    assert sizes == {
        ("usage_role", "points_pct"): pytest.approx(0.03),
        ("injury_risk", "games_expected"): pytest.approx(2.0),
        ("upside_contingency", "upside_pct"): pytest.approx(0.1),
        ("injury_risk", "confidence"): pytest.approx(0.5),
    }
    assert found.identical == 0


def test_the_largest_differences_of_a_measure_come_first() -> None:
    first = [finding(n, 0.0) for n in range(1, 5)]
    second = [finding(n, 0.01 * n) for n in range(1, 5)]
    found = compare_findings(first, second)
    assert [one.player_id for one in found.differences] == [f"sleeper:{n}" for n in (4, 3, 2, 1)]


def test_the_same_findings_twice_are_alike() -> None:
    both = [finding(n, 0.02) for n in range(1, 4)]
    found = compare_findings(both, both)
    assert (found.in_both, found.identical, found.differences) == (3, 3, ())
    text = describe_comparison(found)
    assert text.splitlines()[0] == "findings in both folders: 3 (3 alike in every number)"
    assert "the differences" not in text


def test_folders_with_nothing_in_common_say_so() -> None:
    found = compare_findings([finding(1, 0.02)], [finding(2, 0.02)])
    assert describe_comparison(found).splitlines()[-1] == (
        "nothing to compare: the folders share no finding"
    )
    assert compare_findings([], []).spreads["points_pct"].mean == 0.0


def test_the_printed_comparison_names_players_and_stops_at_a_length() -> None:
    first = [finding(1, -0.03), finding(1, None, criterion="injury_risk", games_expected=15.5)]
    second = [finding(1, 0.06), finding(1, None, criterion="injury_risk")]
    text = describe_comparison(compare_findings(first, second), {"sleeper:1": "Player One"})
    assert "  Player One, usage_role, points_pct: -3% / +6%" in text
    assert "  Player One, injury_risk, games_expected: 15.5 games / none" in text
    many = compare_findings(
        [finding(n, 0.0) for n in range(1, MAX_LISTED + 6)],
        [finding(n, 0.05) for n in range(1, MAX_LISTED + 6)],
    )
    lines = describe_comparison(many).splitlines()
    assert lines[-1] == "  and 5 more (--json has them all)"
    assert sum(line.startswith("  sleeper:") for line in lines) == MAX_LISTED


def command(first: Path, second: Path, *more: str) -> list[str]:
    return [
        "research",
        "compare",
        "--season",
        SEASON,
        "--dir",
        str(first),
        "--other",
        str(second),
        *more,
    ]


def test_the_command_compares_two_folders_and_calls_nothing(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    first, second = ResearchStore(tmp_path / "a"), ResearchStore(tmp_path / "b")
    keep_findings(first, finding(1, -0.03), finding(2, 0.02))
    keep_findings(second, finding(1, 0.06), finding(2, 0.02))
    # The name comes from the notes kept beside the findings.
    assert first.pack(SEASON, "sleeper:1") is not None
    assert cli.main(command(tmp_path / "a", tmp_path / "b")) == 0
    out = capsys.readouterr().out
    assert "findings in both folders: 2 (1 alike in every number)" in out
    name = pack_for(player(1)).name
    assert f"  {name}, usage_role, points_pct: -3% / +6%" in out
    assert cli.main(command(tmp_path / "a", tmp_path / "b", "--json")) == 0
    whole = json.loads(capsys.readouterr().out)
    assert whole["in_both"] == 2
    assert whole["differences"][0]["measure"] == "points_pct"


def test_the_command_counts_the_files_it_could_not_read(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    first, second = ResearchStore(tmp_path / "a"), ResearchStore(tmp_path / "b")
    keep_findings(first, finding(1, -0.03), finding(2, 0.02))
    keep_findings(second, finding(1, 0.06), finding(2, 0.02))
    assert cli.main(command(tmp_path / "a", tmp_path / "b")) == 0
    assert "could not be read" not in capsys.readouterr().out
    files = sorted((tmp_path / "a" / SEASON / "findings").rglob("*.json"))
    assert len(files) == 2
    files[0].write_text("{not json", encoding="utf-8")
    files[1].write_text(json.dumps({"finding": "of another shape"}), encoding="utf-8")
    assert first.unreadable_findings(SEASON) == 2
    assert second.unreadable_findings(SEASON) == 0
    assert cli.main(command(tmp_path / "a", tmp_path / "b")) == 0
    out = capsys.readouterr().out
    assert "only in the first: 0; only in the second: 2" in out
    assert (
        "files that could not be read and were left out: 2 in the first folder, 0 in the second"
    ) in out
    assert cli.main(command(tmp_path / "a", tmp_path / "b", "--json")) == 0
    assert json.loads(capsys.readouterr().out)["unreadable"] == [2, 0]


@pytest.mark.parametrize("missing", ["a", "b"])
def test_a_folder_that_is_not_there_is_said_plainly(tmp_path: Path, missing: str) -> None:
    for name in {"a", "b"} - {missing}:
        (tmp_path / name).mkdir()
    with pytest.raises(SystemExit, match="is not a folder"):
        cli.main(command(tmp_path / "a", tmp_path / "b"))


def test_a_season_that_is_not_one_is_refused(tmp_path: Path) -> None:
    with pytest.raises(SystemExit, match="cannot compare research"):
        cli.main(
            [
                "research",
                "compare",
                "--season",
                "27",
                "--dir",
                str(tmp_path),
                "--other",
                str(tmp_path),
            ]
        )
