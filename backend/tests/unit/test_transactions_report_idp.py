"""A trade with a defender in it names no winner and adds to no total (issue #1657)."""

from ontheclock.domain.enums import Position, RosterSlot
from ontheclock.transactions.grade import Move, MoveKind, SeasonData, Side, grade_season
from ontheclock.transactions.report import Card, card_of, counted_trades

NAMES = {"wr": "Ja'Marr Chase", "rb": "Bijan Robinson", "de": "Josh Hines-Allen", "lb": "Roquan"}
OURS = {"wr": Position.WR, "rb": Position.RB}


def _data(
    seats: tuple[RosterSlot, ...],
    positions: dict[str, Position],
    one: frozenset[str] = frozenset({"wr"}),
    two: frozenset[str] = frozenset({"de"}),
) -> SeasonData:
    """Two weeks in which the two teams already hold what the trade gave them."""
    rosters = {w: {1: two, 2: one} for w in (1, 2)}
    points = {w: {"wr": 20.0, "de": 9.0, "rb": 5.0, "lb": 7.0} for w in (1, 2)}
    return SeasonData(seats, positions, rosters, points, {}, {})


def _trade(one: set[str], two: set[str]) -> Move:
    return Move(
        MoveKind.TRADE,
        1,
        (
            Side(1, frozenset(two), frozenset(one)),
            Side(2, frozenset(one), frozenset(two)),
        ),
    )


def _card(
    one: set[str],
    two: set[str],
    seats: tuple[RosterSlot, ...] = (RosterSlot.WR, RosterSlot.DL),
    positions: dict[str, Position] = OURS,
) -> Card:
    data = _data(seats, positions, frozenset(one), frozenset(two))
    return card_of(grade_season(data, [_trade(one, two)]), NAMES, 2, data=data)


def test_a_defender_for_a_receiver_has_no_winner() -> None:
    card = _card({"wr"}, {"de"})
    (move,) = card.moves
    assert (move.winner, move.swing, move.unrated) == (None, 0.0, False)
    assert move.left_out == ("Josh Hines-Allen",)
    # The sides keep the points of the players we do rate, but no total takes them.
    assert any(side.gain for side in move.sides)
    assert [t.trades for t in card.teams] == [0.0, 0.0]
    assert [(p.trades, p.trade_net) for p in card.profiles] == [(1, 0.0), (1, 0.0)]


def test_two_for_one_names_only_the_players_left_out() -> None:
    (move,) = _card({"wr", "rb"}, {"de"}).moves
    assert move.left_out == ("Josh Hines-Allen",)
    assert move.winner is None


def test_defenders_only_stays_not_graded() -> None:
    (move,) = _card({"lb"}, {"de"}).moves
    assert (move.unrated, move.left_out) == (True, ())


def test_espn_defenders_have_positions_so_are_graded_as_before() -> None:
    positions = {**OURS, "de": Position.DL}
    card = _card({"wr"}, {"de"}, positions=positions)
    (move,) = card.moves
    assert (move.unrated, move.left_out) == (False, ())
    assert move.winner is not None
    assert move.swing > 0


def test_without_defender_spots_an_unknown_player_is_graded_as_before() -> None:
    card = _card({"wr"}, {"de"}, seats=(RosterSlot.WR,))
    (move,) = card.moves
    assert (move.unrated, move.left_out) == (False, ())
    assert move.winner == 2
    assert card.teams[0].trades > 0


def test_what_if_leaves_out_only_the_half_rated_trades() -> None:
    data = _data((RosterSlot.WR, RosterSlot.DL), OURS)
    half, plain, defenders = _trade({"wr"}, {"de"}), _trade({"wr"}, {"rb"}), _trade({"lb"}, {"de"})
    assert counted_trades([half, plain, defenders], data) == [plain, defenders]
