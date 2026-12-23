"""A pickup that only makes sense after the one above it says so (issue #941): the
helper's wording on the page's answer and in the phone messages. The moves, their order,
points and bids are not touched."""

from __future__ import annotations

import random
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
    LiveAdvice,
    LiveKnowledge,
    LivePlayer,
    advise,
    with_unlisted,
)
from ontheclock.waivers.replay import SeatView, lineup_seats


def pl(pid: str, name: str, pos: Position, pts: float) -> LivePlayer:
    return LivePlayer(pid, name, pos, "KC", None, pts, pts)


def case(**extra: object) -> LiveAdvice:
    """Stroud (QB) for Raymond, then Gay (K) for Darnold, the only quarterback."""
    players = [
        pl("d", "Darnold", Position.QB, 14),
        pl("r", "Reed", Position.WR, 6),
        pl("j", "Raymond", Position.WR, 2),
        pl("s", "Stroud", Position.QB, 22),
        pl("g", "Gay", Position.K, 5),
        *(pl(f"q{n}", f"Spare{n}", Position.QB, 3) for n in range(3)),
    ]
    return advise(
        week=8,
        roster_positions=["QB", "WR", "K"],
        roster=["d", "r", "j"],
        rostered=frozenset({"d", "r", "j"}),
        players={p.player_id: p for p in players},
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


def test_the_moves_are_the_same_with_and_without_the_note() -> None:
    old = case().moves
    plain = tuple(replace(m, after=(), drop_starts=False) for m in old)
    assert [(m.add.player_id, m.drop, m.gain, m.bid) for m in old] == [
        (m.add.player_id, m.drop, m.gain, m.bid) for m in plain
    ]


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


def test_a_third_move_that_needs_only_the_first_names_only_it() -> None:
    players = [
        pl("d", "Darnold", Position.QB, 14),
        pl("r", "Reed", Position.WR, 6),
        pl("j", "Raymond", Position.WR, 2),
        pl("t", "Tight", Position.TE, 4),
        pl("s", "Stroud", Position.QB, 22),
        pl("g", "Gay", Position.K, 5),
        pl("w", "Wideout", Position.WR, 16),
        *(pl(f"q{n}", f"Spare{n}", Position.QB, 3) for n in range(3)),
    ]
    advice = advise(
        week=8,
        roster_positions=["QB", "WR", "K", "BN"],
        roster=["d", "r", "j", "t"],
        rostered=frozenset({"d", "r", "j", "t"}),
        players={p.player_id: p for p in players},
        budget_left=None,
        projections_at=None,
        helper=replace(HELPER, max_moves=3),
    )
    named = {m.add.name: [p.name for p in m.after] for m in advice.moves}
    assert named.get("Gay") in (["Stroud"], [])  # never names the unrelated wideout
    assert all("Wideout" not in names for names in named.values())


def _view(advice_args: dict[str, object]) -> tuple[SeatView, LiveKnowledge]:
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
