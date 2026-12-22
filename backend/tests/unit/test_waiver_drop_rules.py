"""Who is never dropped, and league position limits (docs/WAIVERS.md, issue #540)."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import replace

import pytest

from ontheclock.adapters.sleeper.projections import STAT_ROWS, SleeperStatRow
from ontheclock.backtest.scoring import league_scoring
from ontheclock.domain.enums import Position, RosterSlot
from ontheclock.trades.league import TradeLeague, TradeTeam
from ontheclock.trades.lineup import Lineups
from ontheclock.trades.points import PlayerPoints
from ontheclock.waivers.helper import Helper, _Hold, _Worth
from ontheclock.waivers.live import (
    LiveAdvice,
    LiveKnowledge,
    LivePlayer,
    Trending,
    advise,
    live_players,
)
from ontheclock.waivers.replay import SeatView
from ontheclock.waivers.rules import over_limit, position_limits
from ontheclock.waivers.stats import SeasonStats

POSITIONS = {
    "q": Position.QB,
    "r": Position.RB,
    "w": Position.WR,
    "d": Position.DL,
    "l": Position.LB,
}


def _player(pid: str, points: float, position: Position | None = None) -> LivePlayer:
    """A player whose position is his id's first letter; ``points`` a game."""
    return LivePlayer(pid, pid, position or POSITIONS[pid[0]], "KC", None, points, points)


def _players(points: Mapping[str, float]) -> dict[str, LivePlayer]:
    return {pid: _player(pid, pts) for pid, pts in points.items()}


def _advise(
    roster: list[str],
    points: Mapping[str, float],
    *,
    slots: tuple[str, ...] = ("QB", "RB", "IDP_FLEX"),
    bench: int = 0,
    limits: Mapping[Position, int] | None = None,
    unknown: tuple[str, ...] = (),
    unlisted: Mapping[str, LivePlayer] | None = None,
    trending: tuple[str, ...] = (),
    helper: Helper | None = None,
    week: int = 2,
) -> LiveAdvice:
    players = {p: pl for p, pl in _players(points).items() if p not in unknown}
    return advise(
        week=week,
        roster_positions=[*slots, *["BN"] * bench],
        roster=roster,
        rostered=frozenset(roster),
        players=players,
        budget_left=None,
        projections_at=None,
        position_limits=limits,
        unlisted=unlisted,
        trending=Trending(dict.fromkeys(trending, 10), None) if trending else None,
        helper=helper or Helper(),
    )


def _moves(advice: LiveAdvice) -> list[tuple[str, str | None, int | None]]:
    return [
        (m.add.player_id, None if m.drop is None else m.drop.player_id, m.over_limit)
        for m in advice.moves
    ]


def test_the_only_droppable_player_is_the_drop() -> None:
    points = {"q1": 20.0, "r1": 3.0, "d1": 0.0, "r9": 15.0}
    advice = _advise(["q1", "r1", "d1"], points, unknown=("d1",))
    assert _moves(advice) == [("r9", "r1", None)]


def test_a_defensive_player_is_never_the_drop_even_when_he_counts_nothing() -> None:
    points = {"q1": 20.0, "r1": 10.0, "r2": 5.0, "d1": 0.0, "r9": 30.0}
    advice = _advise(["q1", "r1", "r2", "d1"], points, bench=1)
    assert _moves(advice)[0] == ("r9", "r2", None)
    assert advice.has_defenders


def test_nothing_droppable_but_protected_players_and_starters_means_no_move() -> None:
    points = {"q1": 20.0, "r1": 14.0, "d1": 0.0, "r9": 15.0}
    advice = _advise(["q1", "r1", "d1"], points, trending=("r9",))
    assert advice.moves == ()
    (trend,) = advice.trending
    assert trend.drop is not None
    assert trend.drop.player_id == "r1"
    assert not trend.worth_claim


def test_a_roster_of_only_protected_players_gets_no_move_and_no_drop() -> None:
    points = {"d1": 0.0, "d2": 0.0, "l1": 0.0, "r9": 30.0}
    advice = _advise(["d1", "d2", "l1"], points, unknown=("d1",), trending=("r9",))
    assert advice.moves == ()
    (trend,) = advice.trending
    assert trend.drop is None
    assert trend.gain == 0.0
    assert not trend.worth_claim


def test_a_league_that_starts_defenders_says_so() -> None:
    assert _advise(["q1"], {"q1": 20.0}, slots=("QB", "IDP_FLEX")).has_defenders


def test_a_player_on_bye_is_still_known_and_can_be_dropped() -> None:
    points = {"q1": 20.0, "r1": 10.0, "r9": 30.0, "w9": 25.0}
    advice = _advise(["q1", "r1", "w1"], points, unlisted={"w1": _player("w1", 0.0)})
    assert _moves(advice)[0] == ("r9", "w1", None)


# -------------------------------------------------------------------------- limits

LIMITED = {"q1": 10.0, "q9": 25.0, "r1": 12.0, "r2": 0.0}


def test_over_the_limit_the_drop_moves_to_the_same_position() -> None:
    slots = ("QB", "RB", "SUPER_FLEX")
    free = _advise(["q1", "r1", "r2"], LIMITED, slots=slots)
    assert _moves(free)[0] == ("q9", "r2", None)
    held = _advise(["q1", "r1", "r2"], LIMITED, slots=slots, limits={Position.QB: 1})
    assert _moves(held)[0] == ("q9", "q1", None)


def test_with_no_same_position_drop_worth_it_the_move_is_noted() -> None:
    # q1 for q9 adds only 1.5 points a week (4.8 over four), under the floor: the first move stands.
    same = _advise(["q1", "r1", "r2"], {**LIMITED, "q1": 24.0, "q9": 25.5, "r2": 0.0},
                   slots=("QB", "RB", "SUPER_FLEX"), bench=0, limits={Position.QB: 1})  # fmt: skip
    assert _moves(same)[0] == ("q9", "r2", 1)


@pytest.mark.parametrize("week", [2, 17])
def test_the_same_position_drop_is_held_to_the_floor_of_the_weeks_left(week: int) -> None:
    # q1 for q9 adds 5 points a week: enough over four weeks, and enough in the final one.
    points = {**LIMITED, "q9": 15.0}
    slots = ("QB", "RB", "SUPER_FLEX")
    advice = _advise(["q1", "r1", "r2"], points, slots=slots, limits={Position.QB: 1}, week=week)
    assert _moves(advice)[0] == ("q9", "q1", None)


def test_a_limit_already_exceeded_is_noted_even_on_a_same_position_swap() -> None:
    points = {"q1": 5.0, "q2": 4.0, "q9": 25.0, "r1": 12.0}
    advice = _advise(["q1", "q2", "r1"], points, limits={Position.QB: 1})
    (add, drop, limit), *_ = _moves(advice)
    assert (add, limit) == ("q9", 1)
    assert drop in ("q1", "q2")


def test_a_trending_player_over_the_limit_is_noted() -> None:
    points = {"q1": 25.0, "r1": 12.0, "q9": 26.0}
    advice = _advise(["q1", "r1"], points, limits={Position.QB: 1}, trending=("q9",))
    (trend,) = advice.trending
    assert trend.over_limit == 1
    assert all(a.over_limit == 1 for a in advice.alerts if a.kind.value == "rising")


def test_a_limit_of_zero_or_missing_is_no_limit() -> None:
    settings = {"position_limit_qb": 0.0, "position_limit_rb": 4.0, "other": 3.0}
    assert position_limits(settings) == {Position.RB: 4}
    assert position_limits({}) == {}


def test_over_limit_counts_the_drop() -> None:
    view = SeatView(2, (2,), frozenset(), frozenset(), None, 3, (RosterSlot.QB,),
                    {"q1": Position.QB, "q9": Position.QB},
                    knowledge=None, position_limits={Position.QB: 1})  # type: ignore[arg-type]  # fmt: skip
    assert over_limit(view, {"q1"}, "q9", None) == 1
    assert over_limit(view, {"q1"}, "q9", "q1") is None


# -------------------------------------------------------------------------- trades


def _league(
    players: Mapping[str, LivePlayer],
    unseated: Mapping[str, Position],
    seats: tuple[RosterSlot, ...] = (RosterSlot.RB, RosterSlot.IDP_FLEX),
) -> TradeLeague:
    return TradeLeague(
        week=2,
        regular_weeks=3,
        playoff_teams=2,
        playoff_weeks=1,
        seats=seats,
        roster_cap=3,
        players=players,
        teams=(TradeTeam("1", "A", ()), TradeTeam("2", "B", ())),
        free=frozenset(),
        unseated=unseated,
    )


def test_two_players_for_one_never_force_a_defender_out() -> None:
    players = _players({"r1": 8.0, "r2": 6.0, "r3": 5.0, "r4": 4.0})
    lineups = Lineups(PlayerPoints(_league(players, {})), draws=0)
    # Gave one, got two: one over. "d1" (unknown) counts nothing and still stays.
    kept, dropped = lineups.fit({"d1", "r1", "r3", "r4"}, 3)
    assert dropped == ["r4"]
    assert "d1" in kept


def test_forced_drops_stop_when_only_protected_players_are_left() -> None:
    lineups = Lineups(PlayerPoints(_league(_players({"r1": 8.0}), {})), draws=0)
    kept, dropped = lineups.fit({"d1", "d2", "r1"}, 1)
    assert dropped == ["r1"]
    assert kept == {"d1", "d2"}


def test_a_player_on_bye_can_be_a_forced_drop() -> None:
    league = _league(_players({"r1": 8.0}), {"w1": Position.WR})
    kept, dropped = Lineups(PlayerPoints(league), draws=0).fit({"r1", "w1"}, 1)
    assert dropped == ["w1"]
    assert kept == {"r1"}


# ------------------------------------------------------- no defensive slot, two-way

OFFENCE = ("QB", "RB", "WR")
BOTH_KINDS = [OFFENCE, (*OFFENCE, "IDP_FLEX")]


def test_without_a_defensive_slot_a_defender_is_a_fair_drop() -> None:
    points = {"q1": 20.0, "r1": 10.0, "d1": 0.0, "r9": 30.0}
    advice = _advise(["q1", "r1", "d1"], points, slots=("QB", "RB", "RB"), unknown=("d1",))
    assert _moves(advice)[0] == ("r9", "d1", None)
    assert not advice.has_defenders
    lineups = Lineups(PlayerPoints(_league(_players({"r1": 8.0}), {}, (RosterSlot.RB,))), draws=0)
    assert lineups.fit({"d1", "r1"}, 1)[1] == ["d1"]


def _two_way_row(points: float) -> list[SleeperStatRow]:
    player = {"first_name": "T", "last_name": "H", "position": "DB", "team": "JAX",
              "fantasy_positions": ["DB", "WR"]}  # fmt: skip
    return STAT_ROWS.validate_python(
        [{"player_id": "two", "stats": {"pts_std": points}, "player": player}]
    )


@pytest.mark.parametrize("slots", BOTH_KINDS)
@pytest.mark.parametrize(("points", "dropped"), [(40.0, False), (0.0, True)])
def test_a_two_way_player_is_judged_on_his_offensive_value(
    slots: tuple[str, ...], points: float, dropped: bool
) -> None:
    two = live_players(_two_way_row(points), None, _two_way_row(points * 17), league_scoring(0.0))
    assert two["two"].position is Position.WR
    players = {**_players({"q1": 20.0, "r1": 12.0, "w1": 15.0, "w9": 25.0}), **two}
    advice = advise(
        week=2,
        roster_positions=[*slots, *["BN"] * (4 - len(slots))],
        roster=["q1", "r1", "w1", "two"],
        rostered=frozenset({"q1", "r1", "w1", "two"}),
        players=players,
        budget_left=None,
        projections_at=None,
    )
    assert [p for p in advice.starters if p == "two"] == ([] if dropped else ["two"])
    drops = [m.drop.player_id for m in advice.moves if m.drop is not None]
    assert ("two" in drops) is dropped


def test_the_backtest_reads_a_two_way_player_as_offence_too() -> None:
    stats = SeasonStats.build([_two_way_row(9.0)], _two_way_row(90.0), league_scoring(0.0))
    assert stats.positions["two"] is Position.WR


@pytest.mark.parametrize(
    ("limit", "held", "over"),
    [(1, 0, False), (1, 1, True), (3, 2, False), (3, 3, True), (3, 4, True)],
)
def test_the_limit_counts_every_player_held_there(limit: int, held: int, over: bool) -> None:
    roster = [f"q{i}" for i in range(held)]
    positions = dict.fromkeys([*roster, "new"], Position.QB)
    view = SeatView(2, (2,), frozenset(), frozenset(), None, 9, (RosterSlot.QB,), positions,
                    knowledge=None, position_limits={Position.QB: limit})  # type: ignore[arg-type]  # fmt: skip
    assert over_limit(view, roster, "new", None) == (limit if over else None)


def test_a_limit_of_one_is_a_limit() -> None:
    assert position_limits({"position_limit_qb": 1.0}) == {Position.QB: 1}


# --------------------------------------------------------------------- with IR slots


def _view(
    roster: list[str],
    *,
    seats: tuple[RosterSlot, ...] = (RosterSlot.QB, RosterSlot.IDP_FLEX),
    cap: int = 2,
    stash: tuple[str, ...] = (),
    limits: Mapping[Position, int] | None = None,
) -> SeatView:
    points = {"q1": 10.0, "q9": 25.0, "r1": 1.0, "d1": 0.0, "d2": 0.0}
    players = _players(points)
    positions = {p: pl.position for p, pl in players.items() if pl.position is not None}
    return SeatView(2, (2, 3), frozenset(roster), frozenset({"q9"}), None, cap, seats,
                    positions, LiveKnowledge(2, players), stash=stash,
                    position_limits=limits or {})  # fmt: skip


def test_the_cut_for_a_returning_player_is_never_a_protected_one() -> None:
    assert Helper().cheapest_drop(_view(["d1", "r1"]), {"d1", "r1"}) == "r1"


def test_nobody_is_cut_when_nobody_may_be() -> None:
    assert Helper().cheapest_drop(_view(["d1", "d2"]), {"d1", "d2"}) is None
    assert Helper().cheapest_drop(_view(["d1"]), set()) is None
    advice = advise(
        week=2,
        roster_positions=["QB", "IDP_FLEX", "IR"],
        roster=["d1", "d2"],
        rostered=frozenset({"d1", "d2", "d3"}),
        players=_players({"d1": 0.0, "d2": 0.0, "d3": 0.0}),
        budget_left=None,
        projections_at=None,
        returning=["d3"],
    )
    (back,) = advice.ir_returns
    assert back.drop is None
    assert back.to_ir is None
    assert back.no_room


def test_a_player_going_to_ir_no_longer_counts_against_a_limit() -> None:
    view = _view(["q1", "r1"], stash=("q1",), limits={Position.QB: 1})
    (claim,) = Helper(max_moves=1).claims(view)
    assert claim.to_ir == "q1"
    assert claim.drop is None


def test_a_spot_that_is_open_or_freed_is_not_no_room() -> None:
    for roster, returning in ((["d1"], ["d2"]), (["d1", "r1"], ["d2"])):
        advice = advise(
            week=2,
            roster_positions=["QB", "IDP_FLEX", "IR"],
            roster=roster,
            rostered=frozenset([*roster, *returning]),
            players=_players({"d1": 0.0, "d2": 0.0, "r1": 1.0}),
            budget_left=None,
            projections_at=None,
            returning=returning,
        )
        (back,) = advice.ir_returns
        assert not back.no_room


@pytest.mark.parametrize(("limit", "drop"), [(2, "r1"), (1, "q2")])
def test_a_player_already_in_ir_neither_counts_nor_is_paired(limit: int, drop: str) -> None:
    # q1 went to IR for an earlier claim: at a limit of 2, q2 and q9 fit; at 1 the
    # paired drop is q2, never q1, who would gain more if he still counted as a drop.
    players = _players({"q1": 0.0, "q2": 5.0, "q9": 30.0, "r1": 3.0, "r9": 20.0})
    roster = {"q1", "q2", "r1", "r9"}
    view = SeatView(2, (2,), frozenset(roster), frozenset({"q9"}), None, 3,
                    (RosterSlot.QB, RosterSlot.RB, RosterSlot.SUPER_FLEX),
                    {p: pl.position for p, pl in players.items() if pl.position},
                    LiveKnowledge(2, players), position_limits={Position.QB: limit})  # fmt: skip
    helper = Helper()
    best = helper._best_move(
        view, roster, {"q9"}, _Worth(view, (2,), 1.0), _Hold(view), {"q9": 10.0}, {"q1"}
    )
    assert best is not None
    assert best[1:] == ("q9", drop)


def test_the_player_sent_to_ir_for_an_add_is_not_counted_on_the_page() -> None:
    players = _players({"q1": 0.0, "r1": 12.0, "q9": 30.0})
    advice = advise(
        week=2,
        roster_positions=["QB", "RB", "IR"],
        roster=["q1", "r1"],
        rostered=frozenset({"q1", "r1"}),
        players=players,
        budget_left=None,
        projections_at=None,
        stash=["q1"],
        open_ir=1,
        position_limits={Position.QB: 1},
        trending=Trending({"q9": 5}, None),
    )
    (move,) = advice.moves
    (trend,) = advice.trending
    for suggestion in (move, trend):
        assert suggestion.to_ir is not None
        assert suggestion.to_ir.player_id == "q1"
        assert suggestion.over_limit is None


def test_equal_same_position_drops_go_by_what_each_is_worth_to_hold() -> None:
    # q9 takes over from q0, so any QB gains the same to drop; q2 is worth least, though last by id.
    # The free RB makes r2 the drop before the limit moves it to a QB.
    players = _players({"q0": 20.0, "q1": 5.0, "q2": 1.0, "q9": 40.0,
                        "r1": 12.0, "r2": 0.0, "r9": 100.0})  # fmt: skip
    roster = {"q0", "q1", "q2", "r1", "r2"}
    view = SeatView(2, (2,), frozenset(roster), frozenset({"q9", "r9"}), None, 5,
                    (RosterSlot.QB, RosterSlot.RB),
                    {p: pl.position for p, pl in players.items() if pl.position},
                    LiveKnowledge(2, players), position_limits={Position.QB: 3})  # fmt: skip
    worth, hold = _Worth(view, (2,), 1.0), _Hold(view)
    best = Helper()._best_move(view, roster, {"q9"}, worth, hold, {"q9": 10.0}, set())
    assert best is not None
    assert best[1:] == ("q9", "q2")
    unlimited = replace(view, position_limits={})
    first = Helper()._best_move(unlimited, roster, {"q9"}, worth, hold, {"q9": 10.0}, set())
    assert first is not None
    assert first[1:] == ("q9", "r2")
