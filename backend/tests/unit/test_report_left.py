"""Who nobody took, after a draft (issue #2380)."""

from __future__ import annotations

from typing import Any

from ontheclock.domain.enums import (
    DraftType,
    DynastyDraftKind,
    LeagueKind,
    Position,
    RosterSlot,
)
from ontheclock.report.build import report_draft
from ontheclock.report.left import MOST, depth_of, left_over, listed
from ontheclock.valuation.value import Adjusted, Baseline, adjust
from tests.factories import make_context
from tests.unit.test_report_build import BASELINES, QUICK, snake


def _everyone(rows: list[tuple[str, Position, float, str | None]]) -> dict[str, Adjusted]:
    baselines = [
        Baseline(player_id=key, name=key.title(), position=position, points=points, injury=injury)
        for key, position, points, injury in rows
    ]
    return adjust(baselines, (), None)[0]


S = RosterSlot
WITH_DEFENDERS = [S.QB, S.RB, S.K, S.DEF, S.IDP_FLEX, S.BENCH]


def test_best_first_with_two_kickers_and_no_injured_reserve() -> None:
    everyone = _everyone(
        [
            ("kicker1", Position.K, 150.0, None),
            ("kicker2", Position.K, 140.0, None),
            ("kicker3", Position.K, 130.0, None),
            ("hurt", Position.RB, 300.0, "IR"),
            ("sore", Position.RB, 120.0, "Questionable"),
            ("kept", Position.RB, 200.0, None),
            ("tackler", Position.LB, 90.0, None),
            ("passer", Position.WR, 80.0, None),
        ]
    )
    ctx = make_context(lineup=WITH_DEFENDERS, rounds=6)
    got = left_over(ctx, everyone, {"kept"})
    # No receiver spot in this league, so no receiver; the defender spot brings a linebacker.
    assert [p.player_id for p in got] == ["kicker1", "kicker2", "sore", "tackler"]
    assert got[2].injury == "Questionable"


def test_at_most_twenty_five() -> None:
    everyone = _everyone([(f"r{n}", Position.RB, 200.0 - n, None) for n in range(40)])
    got = left_over(make_context(lineup=[S.RB, S.BENCH], rounds=2), everyone, ())
    assert len(got) == MOST
    assert got[0].player_id == "r0"


def test_none_for_best_ball_or_a_rookie_draft() -> None:
    assert not listed(make_context(best_ball=True))
    rookies: Any = make_context(league_kind=LeagueKind.DYNASTY, rounds=2, lineup=[S.QB, S.RB, S.WR])
    assert rookies.dynasty_kind is DynastyDraftKind.ROOKIE
    assert not listed(rookies)


def test_the_report_carries_the_list_and_each_teams_depth() -> None:
    report = report_draft(snake(), BASELINES, sim=QUICK)
    names = [p.name for p in report.left]
    assert names
    assert len(names) <= MOST
    taken = snake().taken_player_keys()
    assert not {p.player_id for p in report.left} & taken
    points = [p.points for p in report.left]
    assert points == sorted(points, reverse=True)
    depth = {d.position: d.points for d in report.teams[0].depth}
    assert depth[Position.RB] == tuple(sorted(depth[Position.RB], reverse=True))
    assert "left" in report.model_dump(mode="json")


def test_an_empty_list_leaves_the_answer_as_it_was() -> None:
    report = report_draft(snake(), BASELINES, sim=QUICK).model_copy(update={"left": ()})
    assert "left" not in report.model_dump(mode="json")


def test_an_auction_has_one_too() -> None:
    assert listed(make_context(draft_type=DraftType.AUCTION))


def test_depth_is_best_first_by_position() -> None:
    got = depth_of([(Position.RB, 10.04), (None, 5.0), (Position.RB, 20.0), (Position.QB, 1.0)])
    assert [(d.position, d.points) for d in got] == [
        (Position.QB, (1.0,)),
        (Position.RB, (20.0, 10.0)),
    ]
