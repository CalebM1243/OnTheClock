"""The league's biggest steals and earliest reaches (#2573)."""

from __future__ import annotations

from types import SimpleNamespace
from typing import cast

from ontheclock.domain.enums import DraftType, DynastyDraftKind, Position
from ontheclock.domain.models import DraftContext
from ontheclock.engine.state import TeamState
from ontheclock.report.build import SWINGS, LeaguePick, MarketPick, _swings, report_draft
from tests.unit.test_report_build import ADP, BASELINES, QUICK, snake


def league(
    draft_type: DraftType = DraftType.SNAKE, kind: DynastyDraftKind | None = None, teams: int = 12
) -> DraftContext:
    settings = SimpleNamespace(draft_type=draft_type, teams=teams)
    return cast(DraftContext, SimpleNamespace(settings=settings, dynasty_kind=kind))


def teams(*ids: str) -> list[TeamState]:
    return [cast(TeamState, SimpleNamespace(manager_id=i)) for i in ids]


def pick(name: str, pick_no: int, adp: float, position: Position = Position.RB) -> MarketPick:
    # ``gain`` is clipped in a team's market view: the list works from the pick and place.
    return MarketPick(player_name=name, position=position, pick_no=pick_no, adp=adp, gain=0.0)


def bought(name: str, paid: int, expected: float) -> MarketPick:
    return MarketPick(
        player_name=name,
        position=Position.WR,
        adp=1.0,
        paid=paid,
        expected_price=expected,
        gain=round(expected - paid, 1),
    )


def names(picks: tuple[LeaguePick, ...]) -> list[str]:
    return [p.player_name for p in picks]


def test_ranked_by_the_share_of_the_usual_place_and_at_least_half_a_round() -> None:
    mine = [pick("Late", 140, 120.0), pick("Early steal", 30, 12.0), pick("Close", 17, 12.0)]
    theirs = [pick("Early reach", 10, 40.0), pick("Late reach", 100, 130.0)]
    steals, reaches = _swings(league(), teams("m1", "m2"), [mine, theirs])
    # 18 places at 12 is far more than 20 at 120; 5 places is under half of 12 teams.
    assert names(steals) == ["Early steal", "Late"]
    assert names(reaches) == ["Early reach", "Late reach"]
    assert steals[0].manager_id == "m1"
    assert (steals[0].gain, reaches[0].gain) == (18.0, -30.0)


def test_five_at_most_two_equal_by_pick_and_fewer_stay_fewer() -> None:
    mine = [pick(f"p{n}", 20 + n, 10.0) for n in range(8)]
    twins = [pick("second", 60, 30.0), pick("first", 30, 15.0)]
    steals, reaches = _swings(league(), teams("m1"), [mine])
    assert (len(steals), reaches) == (SWINGS, ())
    assert names(steals) == ["p7", "p6", "p5", "p4", "p3"]
    steals, _ = _swings(league(), teams("m1"), [twins])
    assert names(steals) == ["first", "second"]


def test_kickers_defenses_and_rookie_drafts_are_left_out() -> None:
    mine = [pick("K", 40, 10.0, Position.K), pick("D", 40, 10.0, Position.DEF)]
    assert _swings(league(), teams("m1"), [mine]) == ((), ())
    rookies = league(kind=DynastyDraftKind.ROOKIE)
    assert _swings(rookies, teams("m1"), [[pick("R", 40, 10.0)]]) == ((), ())


def test_an_auction_counts_dollars_at_least_five_apart() -> None:
    mine = [bought("Cheap", 31, 44.0), bought("Near", 20, 24.0), bought("Dear", 60, 40.0)]
    steals, reaches = _swings(league(DraftType.AUCTION), teams("m1"), [mine])
    assert (names(steals), names(reaches)) == (["Cheap"], ["Dear"])
    assert (steals[0].paid, steals[0].expected_price, steals[0].gain) == (31, 44.0, 13.0)


def test_the_report_carries_them_and_leaves_them_out_when_there_are_none() -> None:
    report = report_draft(snake("m1"), BASELINES, adp=ADP, sim=QUICK)
    assert report.steals or report.reaches
    assert all(p.gain >= 2 for p in report.steals)
    assert all(p.gain <= -2 for p in report.reaches)
    bare = report_draft(snake("m1"), BASELINES, sim=QUICK)
    assert "steals" not in bare.model_dump()
    assert "reaches" not in bare.model_dump()
