"""A pickup that only makes sense after the one above it says so (issue #941): the
helper's wording on the page's answer and in the phone messages. The moves, their order,
points and bids are not touched."""

from __future__ import annotations

import random
from collections.abc import Mapping
from dataclasses import replace

import pytest

from ontheclock.alerts_push.evening import evening_lines
from ontheclock.alerts_push.order import only_after
from ontheclock.alerts_push.sunday import waiver_lines
from ontheclock.api.waivers import WaiverAdvice, WaiverMove
from ontheclock.domain.enums import Position
from ontheclock.waivers.helper import TIE
from ontheclock.waivers.live import (
    HELPER,
    PLAIN_HELPER,
    LiveAdvice,
    LiveKnowledge,
    LivePlayer,
    advise,
    with_unlisted,
)
from ontheclock.waivers.replay import Claim, SeatView, lineup_seats


def pl(pid: str, name: str, pos: Position, pts: float) -> LivePlayer:
    return LivePlayer(pid, name, pos, "KC", None, pts, pts)


def _case_players() -> dict[str, LivePlayer]:
    players = [
        pl("d", "Darnold", Position.QB, 14),
        pl("r", "Reed", Position.WR, 6),
        pl("j", "Raymond", Position.WR, 2),
        pl("s", "Stroud", Position.QB, 22),
        pl("g", "Gay", Position.K, 5),
        *(pl(f"q{n}", f"Spare{n}", Position.QB, 3) for n in range(3)),
    ]
    return {p.player_id: p for p in players}


def case(**extra: object) -> LiveAdvice:
    """Stroud (QB) for Raymond, then Gay (K) for Darnold, the only quarterback."""
    return advise(
        week=8,
        roster_positions=["QB", "WR", "K"],
        roster=["d", "r", "j"],
        rostered=frozenset({"d", "r", "j"}),
        players=_case_players(),
        budget_left=None,
        projections_at=None,
        **extra,  # type: ignore[arg-type]
    )


def test_the_second_pickup_names_the_first_and_the_starter_it_drops() -> None:
    first, second = case().moves
    assert (first.add.name, first.drop.name if first.drop else None) == ("Stroud", "Raymond")
    assert (second.add.name, second.drop.name if second.drop else None) == ("Gay", "Darnold")
    assert first.after == ()
    assert not first.drop_starts
    assert [p.name for p in second.after] == ["Stroud"]
    assert second.drop_starts is True
    page = WaiverAdvice.of(case()).moves
    assert page[0].after == []
    assert [p.name for p in page[1].after] == ["Stroud"]
    assert only_after(page[0]) == ""
    assert only_after(page[1]) == "Only after you get Stroud: until then you need Darnold."


def test_the_moves_are_the_helpers_own_claims_unchanged() -> None:
    advice = case()
    args = {
        "roster_positions": ["QB", "WR", "K"],
        "roster": ["d", "r", "j"],
        "players": _case_players(),
    }
    view, _ = _view(args)
    claims = PLAIN_HELPER.claims(view)
    assert [
        (m.add.player_id, m.drop.player_id if m.drop else None, m.bid, m.gain) for m in advice.moves
    ] == [(c.add, c.drop, None, c.gain) for c in claims]


def test_a_pickup_that_stands_on_its_own_shows_nothing() -> None:
    # The same two moves, but a spare bench player is there for the kicker.
    players = [
        pl("d", "Darnold", Position.QB, 14),
        pl("j", "Raymond", Position.WR, 2),
        pl("n", "Nobody", Position.TE, 1),
        pl("s", "Stroud", Position.QB, 22),
        pl("g", "Gay", Position.K, 5),
        *(pl(f"q{n}", f"Spare{n}", Position.QB, 3) for n in range(3)),
    ]
    advice = advise(
        week=8,
        roster_positions=["QB", "WR", "K", "BN"],
        roster=["d", "j", "n"],
        rostered=frozenset({"d", "j", "n"}),
        players={p.player_id: p for p in players},
        budget_left=None,
        projections_at=None,
    )
    assert len(advice.moves) >= 2
    assert all(m.after == () and not m.drop_starts for m in advice.moves)


def _direct(
    positions: list[str], players: list[LivePlayer], roster: list[str], remaining: int = 7
) -> SeatView:
    view, _ = _view(
        {
            "roster_positions": positions,
            "roster": roster,
            "players": {p.player_id: p for p in players},
        }
    )
    return replace(view, remaining=tuple(range(8, 8 + remaining)))


def _three() -> SeatView:
    players = [
        pl("D", "D", Position.QB, 14),
        pl("W1", "W1", Position.WR, 8),
        pl("W2", "W2", Position.WR, 1),
        pl("B", "B", Position.WR, 0.5),
        pl("S", "S", Position.QB, 22),
        pl("N", "N", Position.WR, 16),
        pl("G", "G", Position.K, 5),
    ]
    seats = ["QB", "WR", "WR", "K", "BN", "BN", "BN", "BN"]
    return _direct(seats, players, ["D", "W1", "W2", "B"])


def test_a_third_move_that_needs_only_one_of_the_two_above_names_only_it() -> None:
    view = _three()
    s_for_b, n_for_w2, g_for_d = Claim("S", "B"), Claim("N", "W2"), Claim("G", "D")
    assert HELPER.depends_on(view, [s_for_b, n_for_w2, g_for_d]) == [(), (), (0,)]
    assert HELPER.depends_on(view, [n_for_w2, s_for_b, g_for_d]) == [(), (), (1,)]


def test_when_either_of_two_would_do_the_first_is_named() -> None:
    # Gay for Darnold holds after either quarterback is added: the earlier is named.
    players = [
        pl("D", "D", Position.QB, 14),
        pl("W", "W", Position.WR, 8),
        pl("B", "B", Position.WR, 0.5),
        pl("C", "C", Position.WR, 0.4),
        pl("S", "S", Position.QB, 22),
        pl("T", "T", Position.QB, 21),
        pl("G", "G", Position.K, 5),
    ]
    view = _direct(["QB", "WR", "K", "BN", "BN", "BN"], players, ["D", "W", "B", "C"])
    claims = [Claim("S", "B"), Claim("T", "C"), Claim("G", "D")]
    assert HELPER.depends_on(view, claims)[2] == (0,)


def test_the_floor_shrinks_with_the_weeks_left_and_a_defense_keeps_it_whole() -> None:
    kicker = [
        pl("D", "D", Position.QB, 14),
        pl("B", "B", Position.WR, 0.5),
        pl("G", "G", Position.K, 3),
    ]
    one_week = _direct(["QB", "K", "BN"], kicker, ["D", "B"], remaining=1)
    claims = [Claim("G", "B"), Claim("G", "B")]
    # With a single week the kicker's 3 points clear the lowered floor on their own.
    assert HELPER.depends_on(one_week, [Claim("D", None), claims[0]]) == [(), ()]
    assert HELPER.floor(one_week, "G") < 3
    defense = [
        pl("D", "D", Position.QB, 14),
        pl("B", "B", Position.WR, 0.5),
        pl("X", "X", Position.DEF, 3),
    ]
    view = _direct(["QB", "DEF", "BN"], defense, ["D", "B"], remaining=1)
    assert HELPER.floor(view, "X") == HELPER.min_gain


def test_a_move_with_a_dropped_player_already_gone_never_holds_alone() -> None:
    view = _three()
    # The second drops the player the first brought in, so it can only come after it.
    assert HELPER.depends_on(view, [Claim("S", "B"), Claim("G", "S")])[1] == (0,)


def test_the_dropped_player_is_only_marked_when_he_starts_and_the_move_has_a_line() -> None:
    players = {p.player_id: p for p in _case_players().values()}
    plain = advise(
        week=8,
        roster_positions=["QB", "WR"],
        roster=["d", "r"],
        rostered=frozenset({"d", "r"}),
        players=players,
        budget_left=None,
        projections_at=None,
    )
    # Stroud takes Darnold's place: a starter is dropped, but nothing is above it.
    assert [(m.add.name, m.drop.name if m.drop else None) for m in plain.moves][:1] == [
        ("Stroud", "Darnold")
    ]
    assert all(not m.drop_starts for m in plain.moves if not m.after)


def _view(advice_args: Mapping[str, object]) -> tuple[SeatView, LiveKnowledge]:
    players: dict[str, LivePlayer] = advice_args["players"]  # type: ignore[assignment]
    roster: list[str] = advice_args["roster"]  # type: ignore[assignment]
    players = with_unlisted(players, {}, roster)
    knowledge = LiveKnowledge(8, players)
    seats = lineup_seats(advice_args["roster_positions"])  # type: ignore[arg-type]
    cap = len(advice_args["roster_positions"])  # type: ignore[arg-type]
    view = SeatView(
        week=8,
        remaining=tuple(range(8, 15)),
        roster=frozenset(roster),
        free=frozenset(players) - frozenset(roster),
        budget=None,
        roster_cap=cap,
        seats=seats,
        positions={p: x.position for p, x in players.items() if x.position is not None},
        knowledge=knowledge,
    )
    return view, knowledge


@pytest.mark.parametrize("seed", range(40))
def test_every_later_move_has_the_line_or_is_worth_its_floor_alone(seed: int) -> None:
    rng = random.Random(seed)  # noqa: S311
    kinds = [Position.QB, Position.RB, Position.WR, Position.TE, Position.K]
    players = {
        f"p{n}": pl(f"p{n}", f"Name{n}", rng.choice(kinds), round(rng.uniform(0, 24), 1))
        for n in range(40)
    }
    roster = [f"p{n}" for n in range(rng.randint(5, 8))]
    slots = ["QB", "RB", "WR", "TE", "K"][: rng.randint(3, 5)]
    positions = [*slots, *["BN"] * (len(roster) - len(slots))]
    args: dict[str, object] = {
        "roster_positions": positions,
        "roster": roster,
        "players": players,
    }
    helper = replace(HELPER, max_moves=4, min_gain=rng.choice([2.0, 6.0]))
    advice = advise(
        week=8,
        roster_positions=positions,
        roster=roster,
        rostered=frozenset(roster),
        players=players,
        budget_left=None,
        projections_at=None,
        helper=helper,
    )
    view, _ = _view(args)
    held = set(roster)
    for i, move in enumerate(advice.moves):
        if i >= 1 and not move.after:
            alone = (held_start := frozenset(roster)) | {move.add.player_id}
            alone = alone - {move.drop.player_id if move.drop else ""}
            gain = helper.roster_value(view, alone) - helper.roster_value(view, held_start)
            assert gain >= helper.floor(view, move.add.player_id) - TIE
        assert move.drop_starts == (
            bool(move.after) and move.drop is not None and move.drop.player_id in advice.starters
        )
        if i >= 1 and move.after:
            assert all(
                a.player_id in {m.add.player_id for m in advice.moves[:i]} for a in move.after
            )
        held.add(move.add.player_id)
        held.discard(move.drop.player_id if move.drop else "")


# ----------------------------------------------------------- the phone messages


def _page() -> WaiverAdvice:
    advice = WaiverAdvice.of(case(addable={}))
    return advice.model_copy(
        update={"moves": [m.model_copy(update={"addable": "now"}) for m in advice.moves]}
    )


def test_the_sunday_message_carries_the_words_on_the_line() -> None:
    first, second = waiver_lines(_page())[:2]
    assert "Only after" not in first
    assert second.endswith("Only after you get Stroud: until then you need Darnold.")
    assert second.startswith("Add Gay, drop Darnold")


def test_the_evening_message_carries_the_words_on_the_line() -> None:
    advice = _page()
    moves = [m.model_copy(update={"addable": "claim"}) for m in advice.moves]
    lines = evening_lines(advice.model_copy(update={"moves": moves}))
    assert len(lines) == 2
    assert "Only after" not in lines[0]
    assert lines[1].endswith("Only after you get Stroud: until then you need Darnold.")


def test_a_move_that_needs_one_not_named_is_left_out_never_sent_bare() -> None:
    advice = _page()
    second = advice.moves[1]
    ghost = second.after[0].model_copy(update={"player_id": "elsewhere"})
    odd = advice.model_copy(
        update={"moves": [advice.moves[0], second.model_copy(update={"after": [ghost]})]}
    )
    assert len(waiver_lines(odd)) == 1
    assert (
        len(
            evening_lines(
                odd.model_copy(
                    update={"moves": [m.model_copy(update={"addable": "claim"}) for m in odd.moves]}
                )
            )
        )
        == 1
    )


def test_an_answer_without_the_field_reads_as_before() -> None:
    advice = _page()
    old = WaiverMove.model_validate(
        {
            k: v
            for k, v in advice.moves[1].model_dump(by_alias=True).items()
            if k not in ("after", "drop_starts", "dropStarts")
        }
    )
    assert old.after == []
    assert old.drop_starts is False
    assert only_after(old) == ""
    assert "Only after" not in waiver_lines(advice.model_copy(update={"moves": [old]}))[0]


def test_without_the_dropped_starter_the_line_says_only_after() -> None:
    advice = _page()
    second = advice.moves[1].model_copy(update={"drop_starts": False})
    assert only_after(second) == "Only after you get Stroud."


def test_two_earlier_moves_are_named_together() -> None:
    advice = _page()
    two = advice.moves[1].model_copy(
        update={"after": [advice.moves[0].add, advice.moves[1].add], "drop_starts": False}
    )
    assert only_after(two) == "Only after you get Stroud and Gay."


def test_a_player_dropped_by_an_earlier_move_leaves_the_roster_before_the_next_is_valued() -> None:
    players = [
        pl("D", "D", Position.QB, 14),
        pl("X", "X", Position.WR, 10),
        pl("B", "B", Position.WR, 0.5),
        pl("B2", "B2", Position.TE, 0.5),
        pl("T", "T", Position.TE, 3),
        pl("G", "G", Position.K, 12),
        pl("Y", "Y", Position.WR, 11),
    ]
    view = _direct(["QB", "WR", "K", "BN", "BN"], players, ["D", "X", "B", "B2"])
    # Alone, Y (11) barely beats X (10) who holds the seat; once the second move has
    # dropped X, Y fills it. The first move has nothing to do with it.
    claims = [Claim("T", "B2"), Claim("G", "X"), Claim("Y", "B")]
    assert HELPER.depends_on(view, claims) == [(), (), (1,)]


def test_a_dependent_move_that_drops_a_bench_player_is_not_marked_as_starting() -> None:
    def injured(pid: str, pos: Position, per_game: float) -> LivePlayer:
        return LivePlayer(pid, pid, pos, "KC", "Out", 0.0, per_game)

    players = [
        pl("p0", "p0", Position.QB, 10),
        injured("p1", Position.RB, 16),  # out this week, so on the bench, but worth holding
        pl("p2", "p2", Position.QB, 1),
        injured("p3", Position.QB, 21),
        pl("p4", "p4", Position.K, 8),
        pl("p20", "p20", Position.RB, 21),
        pl("p11", "p11", Position.QB, 15),
    ]
    roster = ["p0", "p1", "p2", "p3", "p4"]
    advice = advise(
        week=8,
        roster_positions=["QB", "RB", "BN", "BN", "BN"],
        roster=roster,
        rostered=frozenset(roster),
        players={p.player_id: p for p in players},
        budget_left=None,
        projections_at=None,
        helper=replace(HELPER, max_moves=3, min_gain=2.0),
    )
    second = advice.moves[1]
    assert (second.add.player_id, second.drop.player_id if second.drop else None) == ("p11", "p1")
    assert [p.player_id for p in second.after] == ["p20"]
    assert "p1" not in advice.starters
    assert second.drop_starts is False
    assert only_after(WaiverAdvice.of(advice).moves[1]) == "Only after you get p20."
