"""What-if standings inputs on tiny leagues whose answers are known by hand."""

from __future__ import annotations

from ontheclock.transactions.grade import Move, MoveKind, Side
from ontheclock.transactions.whatif import (
    MAX_TRADES_PER_WEEK,
    Game,
    Schedule,
    schedule_of_weeks,
    whatif_of,
)
from tests.unit.test_transactions_grade import data, three_for_one, trade

NAMES = {"star": "Star Back", "bad1": "Bad One"}


def schedule(*games: Game, regular: int = 14, playoffs: int | None = 1) -> Schedule:
    return Schedule(tuple(games), regular, playoffs)


def test_the_three_for_one_trade_swings_both_teams_by_fourteen_a_week() -> None:
    games = [Game(w, 1, 2, 28.0 if w > 1 else 14.0, 14.0 if w > 1 else 28.0) for w in (1, 2, 3)]
    result = whatif_of(three_for_one(), [trade(1)], schedule(*games), NAMES)
    assert result is not None
    cells = {(c.team, c.week): c for c in result.cells}
    # Week 1 is before the trade shows in either roster: no cell. Weeks 2 and 3: undoing
    # the trade takes team 1's star away (-14) and gives team 2 back the star (+14).
    assert set(cells) == {(1, 2), (1, 3), (2, 2), (2, 3)}
    assert cells[(1, 2)].effects == (0.0, -14.0)
    assert cells[(2, 2)].effects == (0.0, 14.0)
    assert result.trades[0].sides[0].gets == ("Star Back",)
    assert result.trades[0].sides[1].gets[0] == "Unknown player" or "Bad One" in (
        result.trades[0].sides[1].gets
    )


def test_two_trades_on_one_roster_get_exact_combined_effects() -> None:
    # Team 1 gets star in one trade and mid in another, but has only two RB seats:
    # undoing both is not the sum of undoing each (the second-best player fills in).
    pts = {"star": 20.0, "mid": 15.0, "bad1": 6.0, "other": 8.0}
    d = data(
        {
            1: {1: {"bad1", "other"}, 2: {"star", "mid"}},
            2: {1: {"star", "mid", "other"}, 2: {"bad1"}},
        },
        {1: dict(pts), 2: dict(pts)},
    )
    t1 = Move(
        MoveKind.TRADE,
        1,
        (Side(1, frozenset({"star"}), frozenset()), Side(2, frozenset(), frozenset({"star"}))),
    )
    t2 = Move(
        MoveKind.TRADE,
        1,
        (Side(1, frozenset({"mid"}), frozenset()), Side(2, frozenset(), frozenset({"mid"}))),
    )
    result = whatif_of(d, [t1, t2], schedule(Game(2, 1, 2, 35.0, 0.1)), {})
    assert result is not None
    cell = next(c for c in result.cells if c.team == 1)
    assert cell.trades == (0, 1)
    # Real: star + mid = 35. Without star: mid + other = 23 (-12). Without mid: star +
    # other = 28 (-7). Without both: other 8 + a replacement 4 = 12 (-23), not -19.
    assert cell.effects == (0.0, -12.0, -7.0, -23.0)


def test_no_trades_or_no_games_gives_nothing() -> None:
    assert whatif_of(three_for_one(), [], schedule(Game(2, 1, 2, 1, 2)), {}) is None
    assert whatif_of(three_for_one(), [trade(1)], schedule(), {}) is None
    late = schedule(Game(15, 1, 2, 9.0, 8.0))
    assert whatif_of(three_for_one(), [trade(1)], late, {}) is None  # a playoff week only


def test_more_trades_than_the_table_holds_leave_the_rest_real() -> None:
    def sides(i: int) -> tuple[Side, Side]:
        return (
            Side(1, frozenset({f"p{i}"}), frozenset()),
            Side(2, frozenset(), frozenset({f"p{i}"})),
        )

    n = MAX_TRADES_PER_WEEK + 2
    moves = [Move(MoveKind.TRADE, 1, sides(i)) for i in range(n)]
    d = data(
        {1: {1: {"a"}, 2: set()}, 2: {1: {f"p{i}" for i in range(n)}, 2: set()}},
        {1: {}, 2: {}},
    )
    result = whatif_of(d, moves, schedule(Game(2, 1, 2, 5.0, 4.0)), {})
    assert result is not None
    cell = next(c for c in result.cells if c.team == 1)
    assert len(cell.trades) == MAX_TRADES_PER_WEEK
    assert len(cell.effects) == 2**MAX_TRADES_PER_WEEK


def test_a_sleeper_schedule_pairs_teams_and_skips_unscored_weeks() -> None:
    s = schedule_of_weeks(
        {
            1: [(1, 1, 90.0), (2, 1, 80.0), (3, 2, 70.0), (4, 2, 60.0)],
            2: [(1, 1, 0.0), (2, 1, 0.0)],  # not played yet
            3: [(1, 1, 50.0), (2, None, 40.0), (3, 7, 10.0)],  # a bye and a lone team
        },
        regular_weeks=None,
        playoff_teams=4,
    )
    assert [(g.week, g.home, g.away) for g in s.games] == [(1, 1, 2), (1, 3, 4)]
    assert (s.regular_weeks, s.playoff_teams) == (14, 4)
