"""The check of a researched board: what the findings changed, and whether they may
be used. Every row and finding here is made up."""

from __future__ import annotations

import json
import re
from collections.abc import Mapping
from pathlib import Path
from typing import Any

import pytest

from ontheclock import cli
from ontheclock.adapters.sleeper.projections import STAT_ROWS, SleeperStatRow
from ontheclock.domain.enums import Position, RosterSlot
from ontheclock.research import cli as research_cli
from ontheclock.research.check import (
    FORMATS,
    MAX_LISTED,
    MAX_TEAMS,
    BoardCheck,
    check_board,
    describe_check,
    standard_lineup,
)
from ontheclock.research.players import ADP_KEYS, players_from_rows
from ontheclock.research.store import ResearchStore, StoredFinding
from ontheclock.valuation.checks import CheckSettings
from ontheclock.valuation.findings import Finding
from tests.research_helpers import NOW, SEASON, TODAY


def board(
    count: int,
    *,
    positions: tuple[str, ...] = ("RB",),
    points: Mapping[int, float | None] | None = None,
) -> list[SleeperStatRow]:
    """``count`` made-up players. Player ``n`` is drafted ``n``-th and is projected
    ``300 - n`` points, so the projections and the market agree unless ``points`` says
    otherwise for a player (``None``: no projection at all)."""
    rows: list[dict[str, Any]] = []
    for n in range(1, count + 1):
        projected = (points or {}).get(n, 300.0 - n)
        stats: dict[str, float] = {key: float(n) for key in ADP_KEYS}
        if projected is not None:
            stats["pts_std"] = projected
        rows.append(
            {
                "player_id": str(n),
                "stats": stats,
                "player": {
                    "first_name": "Player",
                    "last_name": str(n),
                    "position": positions[n % len(positions)],
                    "team": "KC",
                },
            }
        )
    return STAT_ROWS.validate_python(rows)


def finding(n: int, points_pct: float, *, criterion: str = "usage_role", **fields: Any) -> Finding:
    """A finding about player ``n``. With usage's weight of 1 and full confidence the
    player's points change by ``points_pct``, up to a quarter either way."""
    return Finding(
        player_id=f"sleeper:{n}",
        criterion=criterion,
        points_pct=points_pct,
        confidence=fields.pop("confidence", 1.0),
        summary=fields.pop("summary", f"Made-up reason {n}."),
        as_of=TODAY,
        **fields,
    )


def checked(
    rows: list[SleeperStatRow], findings: list[Finding], top: int = 150, **options: Any
) -> BoardCheck:
    return check_board(rows, players_from_rows(rows, top=top), findings, **options)


# ------------------------------------------------------------------ the verdict


def test_projections_that_agree_with_the_market_pass_with_nothing_to_refuse() -> None:
    check = checked(board(60), [])
    assert check.passed
    assert (check.players, check.findings, check.players_with_findings) == (60, 0, 0)
    assert check.researched.correlation == pytest.approx(1.0)
    assert check.projections_alone.correlation == pytest.approx(1.0)
    assert check.moved == ()
    assert check.researched.movers == ()
    assert (check.failures, check.notes) == ((), ())
    text = describe_check(check)
    assert "the top 60 players by adp_ppr, in a 12-team PPR league" in text
    assert "there are no findings in the cache about these players" in text
    assert "rank agreement with the market: 1.00 (projections alone: 1.00; the floor is 0.80)" in (
        text
    )
    assert "moved more than 24 spots by the findings: 0 of 60 (0%; at most 15% may be)" in text
    assert text.endswith("PASSED: there is nothing here to refuse")


def test_findings_that_nudge_players_pass_and_are_counted() -> None:
    findings = [
        finding(10, 0.02),
        finding(10, -0.01, criterion="age_arc"),
        finding(30, -0.02),
        finding(999, 0.2),  # about a player who is not on the list
    ]
    check = checked(board(60), findings)
    assert check.passed
    assert (check.findings, check.players_with_findings, check.findings_about_others) == (3, 2, 1)
    assert check.moved == ()
    correlation = check.researched.correlation
    assert correlation is not None
    assert 0.99 < correlation < 1.0  # a few players changed places
    text = describe_check(check)
    assert "findings in the cache: 3 about 2 of these players (58 have none)" in text
    assert "(1 more are about other players)" in text
    assert text.endswith("PASSED: the findings may be used")


def test_one_player_moved_far_is_shown_with_the_reason_and_passes() -> None:
    reason = "Lost the starting job in camp."
    check = checked(board(60), [finding(1, -0.10, summary=reason)])
    assert check.passed  # one in sixty is insight, not a broken prompt
    (moved,) = check.moved
    assert (moved.player_id, moved.rank_before, moved.rank_after) == ("sleeper:1", 1, 30)
    assert (moved.spots, moved.reasons) == (-29, (reason,))
    (mover,) = check.researched.movers
    assert mover.player_id == "sleeper:1"
    assert check.spots_before == {"sleeper:1": 0}  # he was where the market has him
    text = describe_check(check)
    assert "moved more than 24 spots by the findings: 1 of 60 (2%; at most 15% may be)" in text
    assert "   -29  RB  Player 1: 1 to 30" in text
    assert f"          {reason}" in text
    assert "more than 24 spots from the market: 1 of 60 (2%; projections alone: 0)" in text
    assert "Player 1: ours 30, market 1 (+0 before the findings)" in text


def test_one_player_moved_from_top_to_bottom_is_too_much_for_a_small_board() -> None:
    # The same player, sent from first to last of sixty: one mover, but the board's
    # agreement with the market falls by a tenth.
    check = checked(board(60), [finding(1, -0.25)])
    assert [moved.spots for moved in check.moved] == [-59]
    assert check.failures == (
        "agreement with the market fell from 1.00 to 0.90 with the findings; a fall of "
        "more than 0.05 is refused",
    )


def test_findings_that_move_too_many_players_far_are_refused() -> None:
    # The eight last players of forty jump to the top: a fifth of the board.
    findings = [finding(n, 0.25) for n in range(33, 41)]
    check = checked(board(40), findings)
    assert not check.passed
    assert {moved.player_id for moved in check.moved} == {f"sleeper:{n}" for n in range(33, 41)}
    assert check.moved_share == pytest.approx(0.2)
    assert check.failures[0] == (
        "the findings moved 8 of 40 players (20%) more than 24 spots on our board; "
        "at most 15% may be"
    )
    # The projections alone pass the market check, so its failures are the findings'.
    assert check.projections_alone.passed
    assert any(
        failure.startswith("with the findings, 8 of 40 players") for failure in check.failures
    )
    text = describe_check(check)
    assert "FAILED: the findings moved 8 of 40 players (20%)" in text
    assert text.endswith("do not use these findings until the players above are understood")


def test_findings_that_lower_the_agreement_with_the_market_too_far_are_refused() -> None:
    # One player falls ten places: no "mover", but the board agrees a little less.
    findings = [finding(1, -0.034)]
    rows = board(60)
    mild = checked(rows, findings)
    assert mild.passed
    assert mild.moved == ()
    before, after = mild.projections_alone.correlation, mild.researched.correlation
    assert before is not None
    assert after is not None
    assert after < before
    strict = checked(rows, findings, max_agreement_drop=0.0)
    assert strict.failures == (
        f"agreement with the market fell from {before:.2f} to {after:.2f} with the "
        "findings; a fall of more than 0.00 is refused",
    )


def test_projections_that_disagree_with_the_market_are_noted_not_blamed_on_research() -> None:
    # The market drafts these players in the reverse of their projected order.
    upside_down = {n: 200.0 + n for n in range(1, 41)}
    rows = board(40, points=upside_down)
    for findings in ([], [finding(5, 0.01)]):
        check = checked(rows, findings)
        assert check.projections_alone.correlation == pytest.approx(-1.0)
        assert not check.projections_alone.passed
        assert not check.researched.passed
        assert check.passed  # the findings changed nothing that matters
        assert check.failures == ()
        assert check.notes[0].startswith(
            "the projections alone do not pass the market check (rank correlation with "
            "the consensus is -1.00, below 0.80"
        )
        assert "The findings did not cause that" in check.notes[0]
        assert "note: the projections alone do not pass the market check" in describe_check(check)
    assert len(check.notes) == 1
    assert re.search(
        r"warning: \d+ far from the consensus with no finding behind it", describe_check(check)
    )


def test_players_pushed_down_by_others_are_said_to_have_no_finding_of_their_own() -> None:
    # Twenty-six players jump over the forty ahead of them.
    findings = [finding(n, 0.25) for n in range(41, 67)]
    check = checked(board(80), findings)
    assert not check.passed
    pushed = [moved for moved in check.moved if not moved.reasons]
    jumped = {f"sleeper:{n}" for n in range(41, 67)}
    assert {moved.player_id for moved in check.moved if moved.reasons} == jumped
    assert len(pushed) > 20
    assert not {moved.player_id for moved in pushed} & jumped
    assert "sleeper:20" in {moved.player_id for moved in pushed}
    assert all(-26 <= moved.spots < -24 for moved in pushed)
    # Long lists are cut in the printed check and say so.
    lines = describe_check(check).split("\n")
    start = next(i for i, line in enumerate(lines) if line.startswith("moved more than"))
    end = next(i for i, line in enumerate(lines) if line.startswith("more than 24 spots from"))
    assert end - start - 1 == MAX_LISTED + 1
    assert lines[end - 1].startswith("  ... and ")
    assert lines[end - 1].endswith(" more (see --json)")


def test_a_player_others_jumped_over_is_printed_as_such() -> None:
    # A small board and a short distance, so that the whole list is printed.
    near = CheckSettings(mover_spots=3)
    check = checked(board(12), [finding(n, 0.25) for n in range(9, 13)], settings=near)
    assert [moved.spots for moved in check.moved] == [8] * 4 + [-4] * 8
    text = describe_check(check, near)
    assert "moved more than 3 spots by the findings: 12 of 12 (100%; at most 15% may be)" in text
    assert (
        "    -4  RB  Player 1: 1 to 5\n          no finding of his own: others were moved" in text
    )
    assert "    +8  RB  Player 9: 9 to 1\n          Made-up reason 9." in text


def test_a_listed_player_with_no_projection_is_left_out_and_named() -> None:
    check = checked(board(30, points={7: None}), [finding(7, 0.1)])
    assert check.players == 30
    assert check.without_projection == ("Player 7",)
    assert check.researched.players == 29
    assert check.passed
    assert "left out, no projected points: 1 (Player 7)" in describe_check(check)
    many = checked(board(40, points=dict.fromkeys(range(1, 13))), [])
    assert "left out, no projected points: 12 (Player 1, " in describe_check(many)
    assert ", ...)" in describe_check(many)


def test_too_few_players_cannot_be_measured() -> None:
    check = checked(board(5), [finding(1, 0.1)])
    assert check.researched.correlation is None
    assert check.passed  # nothing can be held against the findings
    assert "only 5 players are on both lists" in check.notes[0]
    assert "rank agreement with the market: not measurable (projections alone: not measurable" in (
        describe_check(check)
    )


def test_the_position_mix_at_the_top_is_shown_where_it_differs() -> None:
    # Every receiver is projected the same, so few of them stand out from the rest.
    points = {n: 250.0 - n * 0.01 for n in range(1, 61) if n % 2 == 0}
    check = checked(board(60, positions=("WR", "RB"), points=points), [])
    assert check.researched.position_mix == {Position.RB: (29, 25), Position.WR: (21, 25)}
    text = describe_check(check)
    assert "top 50 by position, RB: ours 29, market 25" in text
    assert "top 50 by position, WR: ours 21, market 25" in text
    assert "warning: 29 RB in our top 50, 25 in the consensus top 50" in text


# --------------------------------------------------------------- what is assumed


def test_every_list_of_draft_positions_has_its_league() -> None:
    assert set(FORMATS) == set(ADP_KEYS)
    assert [FORMATS[key].points_per_reception for key in ADP_KEYS] == [1.0, 0.5, 0.0, 1.0]
    assert [key for key in ADP_KEYS if FORMATS[key].superflex] == ["adp_2qb"]
    usual = standard_lineup()
    assert sum(usual.slots.values()) == 15
    assert RosterSlot.SUPER_FLEX not in usual.slots
    assert standard_lineup(superflex=True).slots[RosterSlot.SUPER_FLEX] == 1


def test_the_league_follows_the_list_of_draft_positions() -> None:
    rows = board(40, positions=("QB", "RB", "WR", "TE"))
    check = checked(rows, [], adp_key="adp_2qb", teams=10)
    assert (check.adp_key, check.scoring, check.teams) == ("adp_2qb", "PPR with a superflex", 10)
    assert "in a 10-team PPR with a superflex league" in describe_check(check)


def test_settings_that_make_no_sense_are_refused() -> None:
    rows = board(20)
    players = players_from_rows(rows, top=20)
    with pytest.raises(ValueError, match="adp_key"):
        check_board(rows, players, [], adp_key="adp_dynasty")
    for teams in (1, MAX_TEAMS + 1):
        with pytest.raises(ValueError, match="teams"):
            check_board(rows, players, [], teams=teams)
    for drop in (-0.1, 2.5):
        with pytest.raises(ValueError, match="max_agreement_drop"):
            check_board(rows, players, [], max_agreement_drop=drop)
    with pytest.raises(ValueError, match="names one twice"):
        check_board(rows, [*players, players[0]], [])


# ------------------------------------------------------------------ the command


def save(folder: Path, rows: list[SleeperStatRow]) -> Path:
    path = folder / "projections.json"
    path.write_text(json.dumps([row.model_dump(mode="json") for row in rows]))
    return path


def keep(store: ResearchStore, *findings: Finding) -> None:
    for one in findings:
        store.save_finding(
            SEASON,
            StoredFinding(
                finding=one,
                model="judge",
                judged_at=NOW,
                pack_digest="a" * 64,
                prompt_version="1",
            ),
        )


def command(payload: Path, cache: Path, *more: str) -> list[str]:
    start = ["research", "check", "--projections", str(payload), "--season", SEASON]
    return [*start, "--dir", str(cache), *more]


def test_the_command_checks_the_findings_in_the_cache(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    payload = save(tmp_path, board(60))
    cache = tmp_path / "cache"
    keep(ResearchStore(cache), finding(1, -0.10, summary="Lost the job."), finding(2, 0.01))
    keep(ResearchStore(cache), finding(3, 0.01, criterion="age_arc"))
    assert cli.main(command(payload, cache)) == 0
    out = capsys.readouterr().out
    assert "findings in the cache: 3 about 3 of these players (57 have none)" in out
    assert "   -29  RB  Player 1: 1 to 30" in out
    assert "          Lost the job." in out
    assert out.rstrip().endswith("PASSED: the findings may be used")
    # Another season's findings are not this season's.
    assert cli.main([*command(payload, cache)[:5], "2026", "--dir", str(cache)]) == 0
    assert "there are no findings in the cache" in capsys.readouterr().out


def test_the_command_fails_a_board_the_findings_broke(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    payload = save(tmp_path, board(40))
    cache = tmp_path / "cache"
    keep(ResearchStore(cache), *(finding(n, 0.25) for n in range(33, 41)))
    assert cli.main(command(payload, cache)) == research_cli.EXIT_CHECK_FAILED == 1
    assert "FAILED: the findings moved 8 of 40 players (20%)" in capsys.readouterr().out
    # A smaller list leaves the broken part out, and passes.
    assert cli.main(command(payload, cache, "--top", "30")) == 0
    capsys.readouterr()


def test_the_command_prints_the_whole_check_as_json(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    payload = save(tmp_path, board(60, positions=("WR", "RB")))
    cache = tmp_path / "cache"
    keep(ResearchStore(cache), finding(1, -0.10))
    assert cli.main(command(payload, cache, "--json", "--adp", "adp_std", "--teams", "10")) == 0
    printed = json.loads(capsys.readouterr().out)
    assert printed["passed"] is True
    assert (printed["adp_key"], printed["scoring"], printed["teams"]) == ("adp_std", "standard", 10)
    assert printed["findings"] == 1
    assert [moved["player_id"] for moved in printed["moved"]] == ["sleeper:1"]
    assert printed["researched"]["players"] == 60
    assert printed["failures"] == []


def test_the_command_refuses_what_it_cannot_check(tmp_path: Path) -> None:
    payload = save(tmp_path, board(20))
    cache = tmp_path / "cache"
    for teams in ("1", str(MAX_TEAMS + 1)):
        with pytest.raises(SystemExit, match="--teams must be between 2 and 32"):
            cli.main(command(payload, cache, "--teams", teams))
    with pytest.raises(SystemExit, match="cannot check research"):
        cli.main([*command(payload, cache)[:4], "--season", "next year", "--dir", str(cache)])
    with pytest.raises(SystemExit, match="--top must be between 1 and"):
        cli.main(command(payload, cache, "--top", "0"))
    not_a_payload = tmp_path / "notes.json"
    not_a_payload.write_text("these are not rows")
    with pytest.raises(SystemExit, match="it is not a projections payload"):
        cli.main(command(not_a_payload, cache))


def test_the_command_refuses_rows_of_one_week(tmp_path: Path) -> None:
    rows = [row.model_copy(update={"week": 3}) for row in board(20)]
    payload = save(tmp_path, rows)
    with pytest.raises(
        SystemExit, match=r"cannot check .*projections\.json: these are weekly rows"
    ):
        cli.main(command(payload, tmp_path / "cache"))


def test_checking_calls_nothing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    def no_client() -> None:
        raise AssertionError("no client may be built here: nothing is to be called")

    monkeypatch.setattr(research_cli, "_sdk", no_client)
    payload = save(tmp_path, board(20))
    assert cli.main(command(payload, tmp_path / "cache")) == 0
    assert not (tmp_path / "cache").exists()  # and it writes nothing
    capsys.readouterr()
