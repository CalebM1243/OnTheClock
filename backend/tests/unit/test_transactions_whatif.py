"""What-if standings inputs on tiny leagues whose answers are known by hand."""

from __future__ import annotations

from dataclasses import replace

import pytest

from ontheclock.domain.enums import Position, RosterSlot
from ontheclock.transactions.extras import move_key
from ontheclock.transactions.grade import Move, MoveKind, SeasonData, Side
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


def test_a_team_with_many_trades_can_still_switch_off_the_late_one_that_mattered() -> None:
    # Team 1 makes six small trades in week 1 (each brings a 1-point player) and then,
    # in week 3, the trade that made its season (a 30-point star). The cumulative list
    # at week 4 holds seven trades, more than the exact table.
    n = MAX_TRADES_PER_WEEK + 1
    small = [f"p{i}" for i in range(n)]

    def gave(player: str, week: int) -> Move:
        return Move(
            MoveKind.TRADE,
            week,
            (Side(1, frozenset({player}), frozenset()), Side(2, frozenset(), frozenset({player}))),
        )

    moves = [gave(p, 1) for p in small] + [gave("star", 3)]
    pts = {p: 1.0 for p in small} | {"star": 30.0}
    d = data(
        {
            1: {1: set(), 2: set(small) | {"star"}},
            2: {1: set(small), 2: {"star"}},
            3: {1: set(small), 2: {"star"}},
            4: {1: set(small) | {"star"}, 2: set()},
        },
        {w: dict(pts) for w in (1, 2, 3, 4)},
        repl=0.0,
    )
    result = whatif_of(d, moves, schedule(Game(4, 1, 2, 31.0, 0.5)), {})
    assert result is not None
    cell = next(c for c in result.cells if (c.team, c.week) == (1, 4))
    late = len(moves) - 1
    assert late in cell.trades  # the star trade moves the lineup most: in the exact table
    assert len(cell.trades) == MAX_TRADES_PER_WEEK
    assert len(cell.effects) == 2**MAX_TRADES_PER_WEEK
    assert cell.effects[1 << cell.trades.index(late)] == -30.0  # star 30 -> replacement 0
    # The rest are still switchable, each on its own.
    assert len(cell.extra_trades) == len(moves) - MAX_TRADES_PER_WEEK
    assert set(cell.trades) | set(cell.extra_trades) == set(range(len(moves)))
    assert all(e <= 0 for e in cell.extra_effects)


def test_a_few_trades_need_no_extras() -> None:
    result = whatif_of(three_for_one(), [trade(1)], schedule(Game(2, 1, 2, 28.0, 14.0)), {})
    assert result is not None
    assert all(c.extra_trades == () and c.extra_effects == () for c in result.cells)


def test_a_sleeper_schedule_pairs_teams_and_skips_unscored_weeks() -> None:
    s = schedule_of_weeks(
        {
            1: [(1, 1, 90.0), (2, 1, 80.0), (3, 2, 70.0), (4, 2, 60.0)],
            2: [(1, 1, 0.0), (2, 1, 0.0), (3, 2, 0.0), (4, 2, 55.0)],  # unplayed; a real 0
            3: [(1, 1, 50.0), (2, None, 40.0), (3, 7, 10.0)],  # a bye and a lone team
        },
        regular_weeks=None,
        playoff_teams=4,
    )
    assert [(g.week, g.home, g.away) for g in s.games] == [(1, 1, 2), (1, 3, 4), (2, 3, 4)]
    assert (s.regular_weeks, s.playoff_teams) == (14, 4)


def test_the_last_regular_week_counts_and_the_next_is_playoffs() -> None:
    games = (Game(2, 1, 2, 28.0, 14.0), Game(3, 1, 2, 28.0, 14.0))
    result = whatif_of(three_for_one(), [trade(1)], schedule(*games, regular=2), {})
    assert result is not None
    assert [g.week for g in result.games] == [2]
    assert {c.week for c in result.cells} == {2}


def test_a_matchup_of_three_teams_is_skipped() -> None:
    s = schedule_of_weeks(
        {1: [(1, 1, 90.0), (2, 1, 80.0), (3, 1, 70.0), (4, 2, 60.0), (5, 2, 50.0)]},
        regular_weeks=14,
        playoff_teams=None,
    )
    assert [(g.home, g.away) for g in s.games] == [(4, 5)]


def test_a_trade_says_what_changed_hands_besides_players() -> None:
    games = schedule(Game(2, 1, 2, 28.0, 14.0))
    plain = whatif_of(three_for_one(), [trade(1)], games, {})
    picks = replace(trade(1), picks=2)
    both = whatif_of(three_for_one(), [picks], games, {}, money=frozenset({move_key(picks)}))
    assert plain is not None
    assert (plain.trades[0].picks, plain.trades[0].money) == (0, False)
    assert both is not None
    assert (both.trades[0].picks, both.trades[0].money) == (2, True)


def test_a_three_team_trade_is_left_out() -> None:
    three = Move(
        MoveKind.TRADE,
        1,
        (
            Side(1, frozenset({"star"}), frozenset({"bad1"})),
            Side(2, frozenset({"bad1"}), frozenset({"bad2"})),
            Side(3, frozenset({"bad2"}), frozenset({"star"})),
        ),
    )
    games = schedule(Game(2, 1, 2, 28.0, 14.0))
    assert whatif_of(three_for_one(), [three], games, {}) is None
    result = whatif_of(three_for_one(), [three, trade(1)], games, {})
    assert result is not None
    assert len(result.trades) == 1


def _bought(players: list[str], points: list[float]) -> tuple[SeasonData, list[Move]]:
    """Team 1 buys each player from team 2 in its own week-1 trade; it starts everyone
    it holds (one RB seat per player) and replacement is 0, so undoing a trade costs
    exactly that player's points."""
    rosters = {
        1: {1: frozenset(), 2: frozenset(players)},
        2: {1: frozenset(players), 2: frozenset()},
    }
    data = SeasonData(
        (RosterSlot.RB,) * len(players),
        {p: Position.RB for p in players},
        rosters,
        {w: dict(zip(players, points, strict=True)) for w in (1, 2)},
        {w: {Position.RB: 0.0} for w in (1, 2)},
    )
    moves = [
        Move(
            MoveKind.TRADE,
            1,
            (Side(1, frozenset({p}), frozenset()), Side(2, frozenset(), frozenset({p}))),
        )
        for p in players
    ]
    return data, moves


def test_six_trades_in_play_put_the_five_that_matter_most_in_the_exact_table() -> None:
    players = [f"p{i}" for i in range(7)]
    data, moves = _bought(players, [1.0, 10.0, 2.0, 9.0, 8.0, 7.0, 6.0])
    result = whatif_of(data, moves, schedule(Game(2, 1, 2, 42.0, 0.5)), {})
    assert result is not None
    cell = next(c for c in result.cells if (c.team, c.week) == (1, 2))
    assert MAX_TRADES_PER_WEEK == 5
    assert cell.trades == (1, 3, 4, 5, 6)  # the five biggest effects, in trade order
    assert len(cell.effects) == 32
    assert cell.effects[0b00001] == -10.0
    assert cell.effects[0b11111] == -40.0  # 10 + 9 + 8 + 7 + 6
    # The two smallest are switched on their own, with their own effect.
    assert cell.extra_trades == (0, 2)
    assert cell.extra_effects == (-1.0, -2.0)


def test_five_trades_in_play_need_no_extras() -> None:
    players = [f"p{i}" for i in range(5)]
    data, moves = _bought(players, [1.0, 2.0, 3.0, 4.0, 5.0])
    result = whatif_of(data, moves, schedule(Game(2, 1, 2, 15.0, 0.5)), {})
    assert result is not None
    cell = next(c for c in result.cells if (c.team, c.week) == (1, 2))
    assert cell.trades == (0, 1, 2, 3, 4)
    assert cell.extra_trades == ()
    assert cell.effects[-1] == -15.0


def test_equal_effects_put_the_newest_trades_in_the_exact_table() -> None:
    players = [f"p{i}" for i in range(6)]
    data, moves = _bought(players, [3.0] * 6)
    result = whatif_of(data, moves, schedule(Game(2, 1, 2, 18.0, 0.5)), {})
    assert result is not None
    cell = next(c for c in result.cells if (c.team, c.week) == (1, 2))
    assert cell.trades == (1, 2, 3, 4, 5)
    assert (cell.extra_trades, cell.extra_effects) == ((0,), (-3.0,))


def test_a_team_outside_the_trade_gets_no_cell() -> None:
    pts = {"star": 20.0, "bad1": 6.0, "bad2": 5.0, "bad3": 5.0, "other": 8.0, "mid": 7.0}
    d = data(
        {
            1: {1: {"bad1", "bad2", "bad3", "other"}, 2: {"star"}, 3: {"mid"}, 4: set()},
            2: {1: {"star", "other"}, 2: {"bad1", "bad2", "bad3"}, 3: {"mid"}, 4: set()},
        },
        {w: dict(pts) for w in (1, 2)},
    )
    games = schedule(Game(2, 1, 2, 28.0, 11.0), Game(2, 3, 4, 11.0, 8.0))
    result = whatif_of(d, [trade(1)], games, {})
    assert result is not None
    assert result.teams == (1, 2, 3, 4)
    assert {(c.team, c.week) for c in result.cells} == {(1, 2), (2, 2)}


def test_effects_are_rounded_to_hundredths() -> None:
    pts = {"star": 20.004, "bad1": 6.0, "bad2": 5.0, "bad3": 5.0, "other": 8.0}
    d = data(
        {
            1: {1: {"bad1", "bad2", "bad3", "other"}, 2: {"star", "other"}},
            2: {1: {"star", "other"}, 2: {"bad1", "bad2", "bad3", "other"}},
        },
        {w: dict(pts) for w in (1, 2)},
    )
    result = whatif_of(d, [trade(1)], schedule(Game(2, 1, 2, 28.0, 14.0)), {})
    assert result is not None
    cell = next(c for c in result.cells if c.team == 1)
    assert cell.effects == (0.0, -14.0)  # 14.004 shown to the hundredth


def test_a_trade_lists_at_most_twelve_names_a_side() -> None:
    many = [f"p{i:02}" for i in range(13)]
    big = Move(
        MoveKind.TRADE,
        1,
        (
            Side(1, frozenset(many), frozenset({"star"})),
            Side(2, frozenset({"star"}), frozenset(many)),
        ),
    )
    names = {p: f"Player {p}" for p in many}
    result = whatif_of(three_for_one(), [big, trade(1)], schedule(Game(2, 1, 2, 28.0, 14.0)), names)
    assert result is not None
    one, two = result.trades[0].sides
    assert one.gets == tuple(f"Player {p}" for p in many[:12])
    assert two.gives == one.gets


def test_a_trade_for_picks_is_judged_like_the_trade_grade_does() -> None:
    """Team 1 gives its third back for a pick (no player comes back). The what-if
    doesn't cut the roster, so its effect is the same as the grade's."""
    from ontheclock.transactions.grade import grade_move

    base = {"star": 20.0, "mid": 9.0, "back": 9.0, "other": 8.0}
    pts = {1: dict(base), 2: dict(base), 3: {**base, "mid": 0.0}}
    rosters = {
        1: {1: {"star", "mid", "back"}, 2: {"star", "mid"}, 3: {"star", "mid"}},
        2: {1: {"other"}, 2: {"other", "back"}, 3: {"other", "back"}},
    }
    d = data(rosters, pts)
    move = Move(
        MoveKind.TRADE,
        2,
        (
            Side(1, frozenset(), frozenset({"back"})),
            Side(2, frozenset({"back"}), frozenset()),
        ),
    )
    grade = grade_move(d, move).sides[0]
    result = whatif_of(d, [move], schedule(Game(2, 1, 2, 1.0, 2.0), Game(3, 1, 2, 1.0, 2.0)), {})
    assert result is not None
    undone = sum(c.effects[1] for c in result.cells if c.team == 1)  # the effect of undoing it
    assert -undone == grade.gain


def test_a_many_for_one_trade_with_a_bye_week_is_cut_like_the_grade() -> None:
    """Team 1 turns three bench players into a star; its old starter is on bye in week
    2. Undoing the trade cuts the roster to the real size, as the trade grade does. A
    second trade only gives a player for a pick: undone alone, nothing is cut."""
    from ontheclock.transactions.grade import grade_move

    base = {"star": 20.0, "other": 8.0, "bad1": 6.0, "bad2": 5.0, "bad3": 5.0, "mid": 7.0}
    pts = {1: dict(base), 2: {**base, "other": 0.0}}
    rosters = {
        1: {1: {"other", "bad1", "bad2", "bad3", "mid"}, 2: {"mid"}},
        2: {1: {"star", "other"}, 2: {"mid", "bad1", "bad2", "bad3"}},
    }
    many = Move(
        MoveKind.TRADE,
        2,
        (
            Side(1, frozenset({"star"}), frozenset({"bad1", "bad2", "bad3"})),
            Side(2, frozenset({"bad1", "bad2", "bad3"}), frozenset({"star"})),
        ),
    )
    picks = Move(
        MoveKind.TRADE,
        2,
        (Side(1, frozenset(), frozenset({"mid"})), Side(2, frozenset({"mid"}), frozenset())),
    )
    rosters[1][2] = {"star", "other"}
    d = data(rosters, pts, repl=4.0)
    result = whatif_of(d, [many, picks], schedule(Game(2, 1, 2, 1.0, 2.0)), {})
    assert result is not None
    cell = next(c for c in result.cells if c.team == 1)
    assert cell.trades == (0, 1)
    # real: star 20 + a replacement 4 = 24 (other is on bye).
    # many undone: cut to 2 (other, bad1) -> bad1 6 + 4 = 10: -14, the grade's number.
    # picks undone alone: no cut, star 20 + mid 7 = 27: +3.
    # both: cut to 2 (other, mid) -> mid 7 + 4 = 11: -13.
    assert cell.effects == (0.0, -14.0, 3.0, -13.0)
    assert cell.effects[1] == -grade_move(d, many).sides[0].gain


def _swap(week: int, a: int, a_gets: str, b: int, b_gets: str) -> Move:
    got, gave = frozenset({a_gets}), frozenset({b_gets})
    return Move(MoveKind.TRADE, week, (Side(a, got, gave), Side(b, gave, got)))


@pytest.mark.parametrize("newest_first", [False, True])
def test_a_player_traded_on_is_not_given_back_when_both_trades_are_undone(
    newest_first: bool,
) -> None:
    # Team 1 traded bad1 for star, then star for mid. Without either trade it still has
    # bad1 (5) + other (10) = 15, not the star it never would have had.
    pts = {"bad1": 5.0, "other": 10.0, "star": 25.0, "mid": 20.0}
    d = data(
        {
            1: {1: {"bad1", "other"}, 2: {"star"}, 3: {"mid"}},
            2: {1: {"star", "other"}, 2: {"bad1"}, 3: {"mid"}},
            3: {1: {"mid", "other"}, 2: {"bad1"}, 3: {"star"}},
        },
        {w: dict(pts) for w in (1, 2, 3)},
    )
    trades = [_swap(1, 1, "star", 2, "bad1"), _swap(2, 1, "mid", 3, "star")]
    if newest_first:
        trades.reverse()
    result = whatif_of(d, trades, schedule(Game(3, 1, 2, 30.0, 5.0)), {})
    assert result is not None
    cell = next(c for c in result.cells if c.team == 1)
    assert cell.trades == (0, 1)
    assert cell.effects[0b11] == 15.0 - 30.0


def test_a_player_traded_away_and_back_is_left_as_the_roster_has_him() -> None:
    pts = {"bad1": 5.0, "other": 10.0, "star": 25.0}
    d = data(
        {
            1: {1: {"star", "other"}, 2: {"bad1"}},
            2: {1: {"bad1", "other"}, 2: {"star"}},
            3: {1: {"star", "other"}, 2: {"bad1"}},
        },
        {w: dict(pts) for w in (1, 2, 3)},
    )
    trades = [_swap(2, 1, "bad1", 2, "star"), _swap(3, 1, "star", 2, "bad1")]
    result = whatif_of(d, trades, schedule(Game(3, 1, 2, 35.0, 5.0)), {})
    assert result is not None
    cell = next(c for c in result.cells if c.team == 1)
    assert cell.effects[0b11] == 0.0
