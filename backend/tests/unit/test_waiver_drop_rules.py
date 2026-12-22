"""Who is never dropped, and league position limits (docs/WAIVERS.md, issue #540)."""

from __future__ import annotations

from collections.abc import Mapping

from ontheclock.domain.enums import Position, RosterSlot
from ontheclock.trades.league import TradeLeague, TradeTeam
from ontheclock.trades.lineup import Lineups
from ontheclock.trades.points import PlayerPoints
from ontheclock.waivers.helper import Helper
from ontheclock.waivers.live import LiveAdvice, LivePlayer, Trending, advise
from ontheclock.waivers.replay import SeatView
from ontheclock.waivers.rules import over_limit, position_limits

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
    slots: tuple[str, ...] = ("QB", "RB"),
    bench: int = 1,
    limits: Mapping[Position, int] | None = None,
    unknown: tuple[str, ...] = (),
    unlisted: Mapping[str, LivePlayer] | None = None,
    trending: tuple[str, ...] = (),
    helper: Helper | None = None,
) -> LiveAdvice:
    players = {p: pl for p, pl in _players(points).items() if p not in unknown}
    return advise(
        week=2,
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
    assert not advice.has_defenders  # no IDP slot, and his position isn't known


def test_a_defensive_player_is_never_the_drop_even_when_he_counts_nothing() -> None:
    points = {"q1": 20.0, "r1": 10.0, "r2": 5.0, "d1": 0.0, "r9": 30.0}
    advice = _advise(["q1", "r1", "r2", "d1"], points, bench=2)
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
    points = {"d1": 0.0, "l1": 0.0, "r9": 30.0}
    advice = _advise(["d1", "l1"], points, bench=0, unknown=("d1",), trending=("r9",))
    assert advice.moves == ()
    (trend,) = advice.trending
    assert trend.drop is None
    assert trend.gain == 0.0
    assert not trend.worth_claim


def test_a_league_that_starts_defenders_says_so() -> None:
    assert _advise(["q1"], {"q1": 20.0}, slots=("QB", "IDP_FLEX")).has_defenders


def test_a_player_on_bye_is_still_known_and_can_be_dropped() -> None:
    points = {"q1": 20.0, "r1": 10.0, "r9": 30.0}
    advice = _advise(["q1", "r1", "w1"], points, unlisted={"w1": _player("w1", 0.0)})
    assert _moves(advice)[0] == ("r9", "w1", None)


# -------------------------------------------------------------------------- limits

LIMITED = {"q1": 10.0, "q9": 25.0, "r1": 12.0, "r2": 0.0}


def test_over_the_limit_the_drop_moves_to_the_same_position() -> None:
    free = _advise(["q1", "r1", "r2"], LIMITED)
    assert _moves(free)[0] == ("q9", "r2", None)
    held = _advise(["q1", "r1", "r2"], LIMITED, limits={Position.QB: 1})
    assert _moves(held)[0] == ("q9", "q1", None)


def test_with_no_same_position_drop_worth_it_the_move_is_noted() -> None:
    # q1 for q9 adds only 2 points, under the floor: the first move stands.
    same = _advise(["q1", "r1", "r2"], {**LIMITED, "q1": 24.0, "q9": 26.0, "r2": 0.0},
                   slots=("QB", "RB", "SUPER_FLEX"), bench=0, limits={Position.QB: 1})  # fmt: skip
    assert _moves(same)[0] == ("q9", "r2", 1)


def test_a_limit_already_exceeded_is_noted_even_on_a_same_position_swap() -> None:
    points = {"q1": 5.0, "q2": 4.0, "q9": 25.0, "r1": 12.0}
    advice = _advise(["q1", "q2", "r1"], points, bench=1, limits={Position.QB: 1})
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


def test_over_limit_counts_the_drop_and_the_bye() -> None:
    view = SeatView(2, (2,), frozenset(), frozenset(), None, 3, (RosterSlot.QB,),
                    {"q9": Position.QB}, knowledge=None,  # type: ignore[arg-type]
                    unseated={"q1": Position.QB}, position_limits={Position.QB: 1})  # fmt: skip
    assert over_limit(view, {"q1"}, "q9", None) == 1
    assert over_limit(view, {"q1"}, "q9", "q1") is None


# -------------------------------------------------------------------------- trades


def _league(players: Mapping[str, LivePlayer], unseated: Mapping[str, Position]) -> TradeLeague:
    return TradeLeague(
        week=2,
        regular_weeks=3,
        playoff_teams=2,
        playoff_weeks=1,
        seats=(RosterSlot.RB,),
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
