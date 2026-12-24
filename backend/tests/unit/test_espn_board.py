"""ESPN frames as numbered picks: replays, missed lines, INIT and the engine."""

from __future__ import annotations

import base64
import struct
from datetime import UTC, datetime
from itertools import pairwise

import pytest

from ontheclock.adapters.espn.board import PickTracker
from ontheclock.adapters.espn.frames import encode_init, parse_line
from ontheclock.adapters.espn.mapping import build_context
from ontheclock.adapters.espn.players import PlayerResolver
from ontheclock.adapters.espn.schemas import EspnLeague
from ontheclock.domain.enums import DraftStatus, DraftType
from ontheclock.domain.events import (
    ContextLoaded,
    DraftEvent,
    PickMade,
    PicksInvalidated,
    SourceDegraded,
    SourceRecovered,
    StatusChanged,
)
from ontheclock.domain.models import DraftContext, TradedPick
from ontheclock.engine import DraftEngine
from tests.espn_helpers import espn_league

NOW = datetime(2027, 8, 28, 19, 0, tzinfo=UTC)
LEAGUE = 424242


def context(**kwargs: object) -> DraftContext:
    league = EspnLeague.model_validate(espn_league(**kwargs))  # type: ignore[arg-type]
    ctx, _ = build_context(league, draft_id="espn-x", league_id=str(LEAGUE), season="2027")
    return ctx


def tracker(**kwargs: object) -> PickTracker:
    return PickTracker(context(**kwargs), PlayerResolver(None, {}))


def feed(board: PickTracker, *lines: str) -> list[DraftEvent]:
    events: list[DraftEvent] = []
    for line in lines:
        events += board.apply(parse_line(line, league_id=LEAGUE), NOW)
    return events


def owner_line(board: PickTracker, pick_no: int, player: int) -> str:
    return f"SELECTED {board.context.owner_of_pick(pick_no)} {player} 20"


def picks_of(events: list[DraftEvent]) -> list[tuple[int, str, str]]:
    return [
        (e.pick.pick_no, e.pick.manager.platform_id, e.pick.player.platform_id)
        for e in events
        if isinstance(e, PickMade)
    ]


def test_picks_in_order_are_numbered_by_the_board() -> None:
    board = tracker()
    lines = [owner_line(board, n, 1000 + n) for n in range(1, 13)]
    events = feed(board, "STATE 1", *lines)
    assert isinstance(events[0], StatusChanged)
    assert events[0].current is DraftStatus.DRAFTING
    assert picks_of(events) == [
        (n, board.context.owner_of_pick(n), str(1000 + n)) for n in range(1, 13)
    ]
    pick_12 = board.picks[12]
    assert (pick_12.round, pick_12.round_pick, pick_12.draft_slot) == (2, 2, 9)  # snake
    assert board.missing() == ()


def test_a_replay_after_a_reconnect_changes_nothing() -> None:
    board = tracker()
    lines = [owner_line(board, n, 1000 + n) for n in range(1, 8)]
    feed(board, *lines)
    assert picks_of(feed(board, *lines)) == []
    assert board.stats.duplicates == 7
    assert len(board.picks) == 7


def test_a_missed_line_leaves_a_gap_that_the_replay_fills() -> None:
    board = tracker()
    lines = [owner_line(board, n, 1000 + n) for n in range(1, 8)]
    # Pick 4's line never arrives.
    events = feed(board, *lines[:3], *lines[4:])
    assert sorted(board.picks) == [1, 2, 3, 5, 6, 7]
    degraded = [e for e in events if isinstance(e, SourceDegraded)]
    assert degraded
    assert "missing pick 4" in degraded[-1].message
    # The room replays everything after a reconnect.
    events = feed(board, *lines)
    assert picks_of(events) == [(4, board.context.owner_of_pick(4), "1004")]
    assert any(isinstance(e, SourceRecovered) for e in events)
    assert board.missing() == ()


def test_a_pick_by_a_team_not_on_the_clock_goes_to_its_next_pick() -> None:
    board = tracker()
    # Pick 1's team picks, then the line for pick 2 is lost, and pick 3 arrives.
    feed(board, owner_line(board, 1, 1001), owner_line(board, 3, 1003))
    assert sorted(board.picks) == [1, 3]
    assert board.missing() == (2,)


def test_a_team_far_from_its_turn_is_trusted_to_the_next_empty_pick() -> None:
    board = tracker()
    # Team 5 owns pick 1 and pick 20; a line from team 5 right after pick 1 is not
    # within its turn, so the room's order wins.
    feed(board, "SELECTED 5 1001 20", "SELECTED 5 1002 20")
    assert sorted(board.picks) == [1, 2]
    assert board.picks[2].manager.platform_id == "5"


def test_init_fills_a_board_joined_late() -> None:
    board = tracker()
    order = [board.context.owner_of_pick(n) for n in range(1, 6)]
    blob = encode_init([(int(team), 2000 + i) for i, team in enumerate(order)], league_id=LEAGUE)
    events = feed(board, f"INIT {blob}")
    assert [p[0] for p in picks_of(events)] == [1, 2, 3, 4, 5]
    # The live lines after it continue from pick 6.
    events = feed(board, owner_line(board, 6, 3006))
    assert picks_of(events) == [(6, board.context.owner_of_pick(6), "3006")]


def test_a_room_joined_before_the_draft_numbers_live_picks_from_one() -> None:
    # A real room's INIT before the draft lists every pick with no player, after a
    # header that reads like "team 8 took player 1 with pick 1". The live picks that
    # follow must start at pick 1 (once they started at 2: every pick was one off).
    board = tracker()
    total = board.context.settings.total_picks
    blob = encode_init([], league_id=LEAGUE, board_size=total, my_team=8)
    assert picks_of(feed(board, f"INIT {blob}", "STATE 1")) == []
    events = feed(board, *(owner_line(board, n, 5000 + n) for n in range(1, 14)))
    assert [p[0] for p in picks_of(events)] == list(range(1, 14))
    assert not board.missing()
    assert all(
        p.manager.platform_id == board.context.owner_of_pick(n) for n, p in board.picks.items()
    )


def test_a_room_rejoined_mid_draft_keeps_the_picks_it_has() -> None:
    board = tracker()
    total = board.context.settings.total_picks
    feed(board, *(owner_line(board, n, 5000 + n) for n in range(1, 8)))
    made = [(int(board.context.owner_of_pick(n)), 5000 + n) for n in range(1, 10)]
    blob = encode_init(made, league_id=LEAGUE, board_size=total, my_team=8)
    events = feed(board, f"INIT {blob}")
    assert not any(isinstance(e, PicksInvalidated) for e in events)
    assert [p[0] for p in picks_of(events)] == [8, 9]
    assert sorted(board.picks) == list(range(1, 10))


def test_an_untyped_init_is_read_the_older_way_and_counted() -> None:
    board = tracker()
    made = [(int(board.context.owner_of_pick(n)), 6000 + n) for n in range(1, 4)]
    body = b"\x00" * 7
    for number, (team, player) in enumerate(made, start=1):
        record = struct.pack(">iiiii", LEAGUE, team, number, player, 20)
        body += record + b"\x00" * (45 - len(record))
    events = feed(board, f"INIT {base64.b64encode(body).decode()}")
    assert [p[0] for p in picks_of(events)] == [1, 2, 3]
    assert board.stats.untyped_inits == 1
    feed(board, f"INIT {encode_init(made, league_id=LEAGUE, board_size=30)}")
    assert board.stats.untyped_inits == 1


def test_init_corrects_a_pick_placed_differently() -> None:
    board = tracker()
    feed(board, *(owner_line(board, n, 1000 + n) for n in range(1, 5)))
    # The room says pick 3 was a different player (a commissioner fixed it).
    records = [(int(board.context.owner_of_pick(n)), 1000 + n) for n in range(1, 5)]
    records[2] = (records[2][0], 9999)
    events = feed(board, f"INIT {encode_init(records, league_id=LEAGUE)}")
    assert isinstance(events[0], PicksInvalidated)
    assert events[0].from_pick_no == 3
    assert [p[2] for p in picks_of(events)] == ["9999", "1004"]
    assert board.picks[3].player.platform_id == "9999"


def test_init_moves_a_player_placed_at_another_pick_to_a_missed_one() -> None:
    board = tracker()
    owner = board.context.owner_of_pick
    # Pick 2's line never came, and pick 2's player arrived as pick 3's team's pick.
    feed(board, owner_line(board, 1, 1001), f"SELECTED {owner(3)} 1002 20")
    assert board.picks[3].player.platform_id == "1002"
    assert board.missing() == (2,)
    records = [(int(owner(n)), 1000 + n) for n in range(1, 4)]
    events = feed(board, f"INIT {encode_init(records, league_id=LEAGUE)}")
    assert isinstance(events[0], PicksInvalidated)
    assert events[0].from_pick_no == 2
    assert picks_of(events) == [(2, owner(2), "1002"), (3, owner(3), "1003")]
    assert isinstance(events[-1], SourceRecovered)
    assert sorted(board.picks) == [1, 2, 3]


def test_init_that_changes_a_pick_keeps_our_later_picks_whose_players_are_free() -> None:
    board = tracker()
    owner = board.context.owner_of_pick
    feed(board, *(owner_line(board, n, 1000 + n) for n in range(1, 6)))
    # The room says pick 3 was pick 5's player; it lists nothing past pick 3.
    records = [(int(owner(n)), 1000 + n) for n in range(1, 4)]
    records[2] = (records[2][0], 1005)
    events = feed(board, f"INIT {encode_init(records, league_id=LEAGUE)}")
    assert isinstance(events[0], PicksInvalidated)
    assert events[0].from_pick_no == 3
    # Pick 4 is ours again; pick 5's player is pick 3 now, so pick 5 is empty.
    assert picks_of(events) == [(3, owner(3), "1005"), (4, owner(4), "1004")]
    assert sorted(board.picks) == [1, 2, 3, 4]
    assert board._pick_of_player == {p.player.player_key: n for n, p in board.picks.items()}


def test_init_shorter_than_the_board_removes_nothing() -> None:
    board = tracker()
    feed(board, *(owner_line(board, n, 1000 + n) for n in range(1, 6)))
    records = [(int(board.context.owner_of_pick(n)), 1000 + n) for n in range(1, 3)]
    events = feed(board, f"INIT {encode_init(records, league_id=LEAGUE)}")
    assert events == []
    assert len(board.picks) == 5


def test_a_full_board_completes_the_draft() -> None:
    board = tracker()
    total = board.context.settings.total_picks
    events = feed(board, *(owner_line(board, n, 1000 + n) for n in range(1, total + 1)))
    assert board.complete
    assert isinstance(events[-1], StatusChanged)
    assert events[-1].current is DraftStatus.COMPLETE
    # Nothing is placed past the end.
    assert feed(board, "SELECTED 1 99999 20") == []


def test_auction_picks_are_numbered_in_the_order_won() -> None:
    board = tracker(draft_type="AUCTION")
    events = feed(board, "SELECTED 3 1001 20", "SELECTED 3 1002 20", "SELECTED 7 1003 20")
    assert picks_of(events) == [(1, "3", "1001"), (2, "3", "1002"), (3, "7", "1003")]
    assert not board.complete


def test_an_unknown_team_is_kept_as_a_team_of_its_own() -> None:
    board = tracker(draft_type="AUCTION")
    events = feed(board, "SELECTED 40 1001 20")
    assert picks_of(events) == [(1, "40", "1001")]


def test_clock_and_autodraft_and_unknown_lines_are_counted() -> None:
    board = tracker()
    feed(board, "SELECTING 5 30000", "AUTODRAFT 9 true", "NOMINATE 1 2 3", "CLOCK 1 2 3")
    assert board.clock is not None
    assert board.clock.team_id == 5
    assert board.autodraft == {9: True}
    assert board.stats.unknown == {"NOMINATE": 1}


def test_kept_players_listed_before_the_draft() -> None:
    board = tracker()
    events = board.keepers([(25, 1, 4429795), (999, 1, 5)], NOW)
    assert picks_of(events) == [(25, "1", "4429795")]
    assert board.picks[25].is_keeper
    # A live line for the same player later is a duplicate.
    assert picks_of(feed(board, "SELECTED 5 4429795 20")) == []


def test_the_engine_takes_the_events() -> None:
    board = tracker()
    engine = DraftEngine(board.context)
    engine.apply(ContextLoaded(context=board.context))
    lines = [owner_line(board, n, 1000 + n) for n in range(1, 15)]
    for event in feed(board, "STATE 1", *lines[:5], *lines[6:], *lines):
        engine.apply(event)
    snapshot = engine.snapshot()
    assert len(engine.picks) == 14
    assert snapshot.status is DraftStatus.DRAFTING


def test_a_non_espn_context_is_refused() -> None:
    ctx = context().model_copy(update={"platform": "sleeper"})
    with pytest.raises(ValueError, match="ESPN"):
        PickTracker(ctx, PlayerResolver(None, {}))


def test_linear_draft_order() -> None:
    board = tracker(draft_type="LINEAR")
    assert board.context.settings.draft_type is DraftType.LINEAR
    feed(board, *(owner_line(board, n, 1000 + n) for n in range(1, 13)))
    assert board.picks[11].manager.platform_id == board.picks[1].manager.platform_id


# --------------------------------------- edges that mutation testing found unchecked


def test_only_a_state_of_1_starts_the_draft() -> None:
    board = tracker()
    assert feed(board, "STATE 0", "STATE 2") == []
    assert board.status is DraftStatus.PRE_DRAFT
    events = feed(board, "STATE 1")
    assert [e.current for e in events if isinstance(e, StatusChanged)] == [DraftStatus.DRAFTING]


def test_only_lines_that_carry_account_data_count_as_refused() -> None:
    board = tracker()
    feed(board, "TOKEN abc", "JOINED 1 x", "LEFT 1 x", "PING", "AUTOSUGGEST 4429795")
    assert board.stats.refused == 3


def test_the_missing_picks_message_names_one_pick_or_the_first_five() -> None:
    board = tracker()

    def message(*picks: int) -> list[str]:
        events = feed(board, *(owner_line(board, n, 1000 + n) for n in picks))
        return [e.message for e in events if isinstance(e, SourceDegraded)]

    fill = ": the draft room's next update should fill"
    assert message(1, 3) == [f"missing pick 2{fill} it"]
    assert message(4, 6) == [f"missing picks 2, 5{fill} them"]
    assert message(10) == [f"missing picks 2, 5, 7, 8, 9{fill} them"]
    assert message(15) == [f"missing picks 2, 5, 7, 8, 9...{fill} them"]


def test_before_the_order_is_known_a_picks_round_comes_from_its_number() -> None:
    board = tracker(pick_order=[])
    events = feed(board, *(f"SELECTED {team} {1000 + team} 20" for team in (5, 2, 11)))
    assert [(e.pick.round, e.pick.round_pick) for e in events if isinstance(e, PickMade)] == [
        (1, 1),
        (1, 2),
        (1, 3),
    ]


def test_an_auctions_eleventh_sale_starts_its_second_round() -> None:
    board = tracker(draft_type="AUCTION")
    feed(board, *(f"SELECTED 5 {1000 + n} 20" for n in range(1, 12)))
    eleventh = board.picks[11]
    assert (eleventh.round, eleventh.round_pick) == (2, 1)


def test_kept_players_at_the_boards_first_and_last_picks_are_placed() -> None:
    board = tracker()
    total = board.context.settings.total_picks
    kept = [(0, 1, 101), (1, 5, 102), (total, 5, 103), (total + 1, 5, 104)]
    events = board.keepers(kept, NOW)
    assert [e.pick.pick_no for e in events if isinstance(e, PickMade)] == [1, total]


@pytest.mark.parametrize(("price", "amount"), [(1, 1), (0, None)])
def test_an_auction_keeper_costs_what_espn_lists(price: int, amount: int | None) -> None:
    board = tracker(draft_type="AUCTION")
    board.keepers([(1, 5, 4429795, price)], NOW)
    assert board.picks[1].auction_amount == amount


def test_the_older_init_search_never_reads_team_zero_as_a_pick() -> None:
    """A record whose team id is 0 is not a pick, and ends a run of them (the older
    search's lower bound on the team id)."""
    board = tracker()
    made = [(int(board.context.owner_of_pick(n)), 6000 + n) for n in range(1, 5)]
    made[2] = (0, made[2][1])  # pick 3 has no team
    body = b"\x00" * 7
    for number, (team, player) in enumerate(made, start=1):
        record = struct.pack(">iiiii", LEAGUE, team, number, player, 20)
        body += record + b"\x00" * (45 - len(record))
    events = feed(board, f"INIT {base64.b64encode(body).decode()}")
    assert [p[0] for p in picks_of(events)] == [1, 2]


# ------------------------------------------------------------ the room undoes a pick


def selecting(board: PickTracker, pick_no: int) -> str:
    return f"SELECTING {board.context.owner_of_pick(pick_no)} 90000"


def play(board: PickTracker, upto: int, *, clock: bool = True) -> list[DraftEvent]:
    """Picks 1..upto as the room sends them: a clock line, then the pick."""
    events: list[DraftEvent] = feed(board, "STATE 1")
    for n in range(1, upto + 1):
        if clock:
            events += feed(board, selecting(board, n))
        events += feed(board, owner_line(board, n, 1000 + n))
    return events


def test_an_undo_then_a_new_pick_by_the_same_team_replaces_the_pick() -> None:
    board = tracker()
    play(board, 3)
    feed(board, selecting(board, 4))
    events = feed(board, selecting(board, 3))
    assert [e.from_pick_no for e in events if isinstance(e, PicksInvalidated)] == [3]
    assert sorted(board.picks) == [1, 2]
    assert board._cursor == 2
    events = feed(board, owner_line(board, 3, 7777))
    assert picks_of(events) == [(3, board.context.owner_of_pick(3), "7777")]
    assert board.picks[3].player.platform_id == "7777"
    assert "1003" not in {p.player.platform_id for p in board.picks.values()}
    assert board.missing() == ()


def test_the_undone_player_can_be_picked_again_at_the_same_number() -> None:
    board = tracker()
    play(board, 3)
    feed(board, selecting(board, 4), selecting(board, 3))
    events = feed(board, owner_line(board, 3, 1003))
    assert picks_of(events) == [(3, board.context.owner_of_pick(3), "1003")]


def test_an_undo_after_a_shorter_init_is_recovered_too() -> None:
    board = tracker()
    play(board, 3)
    records = [(int(board.context.owner_of_pick(n)), 1000 + n) for n in range(1, 3)]
    feed(board, f"INIT {encode_init(records, league_id=LEAGUE)}")
    assert sorted(board.picks) == [1, 2, 3]  # an INIT never removes picks
    feed(board, selecting(board, 4), selecting(board, 3))
    assert sorted(board.picks) == [1, 2]
    feed(board, owner_line(board, 3, 7777))
    assert sorted(board.picks) == [1, 2, 3]
    assert board.picks[3].player.platform_id == "7777"
    assert board._cursor == 3


def test_an_undo_reaches_the_engine_and_the_new_pick_counts() -> None:
    board = tracker()
    engine = DraftEngine(board.context)
    engine.apply(ContextLoaded(context=board.context))
    for event in play(board, 3):
        engine.apply(event)
    assert len(engine.picks) == 3
    for event in feed(board, selecting(board, 4), selecting(board, 3)):
        engine.apply(event)
    assert len(engine.picks) == 2
    for event in feed(board, owner_line(board, 3, 7777)):
        engine.apply(event)
    assert len(engine.picks) == 3
    assert engine.picks[-1].player.platform_id == "7777"


def test_a_normal_draft_with_clock_lines_drops_nothing() -> None:
    board = tracker()
    events = play(board, 40)
    assert not [e for e in events if isinstance(e, PicksInvalidated)]
    assert sorted(board.picks) == list(range(1, 41))
    assert board.missing() == ()


def test_the_snakes_back_to_back_turns_drop_nothing() -> None:
    board = tracker()
    owners = [board.context.owner_of_pick(n) for n in range(1, 25)]
    assert any(a == b for a, b in pairwise(owners))  # the turnarounds
    events = play(board, 24)
    assert not [e for e in events if isinstance(e, PicksInvalidated)]
    assert sorted(board.picks) == list(range(1, 25))


def test_a_repeated_or_late_clock_line_for_the_team_on_the_clock_drops_nothing() -> None:
    board = tracker()
    play(board, 2)
    feed(board, selecting(board, 3), selecting(board, 3), selecting(board, 3))
    feed(board, owner_line(board, 3, 1003))
    # The same team's clock line again, after its pick, while it still holds the clock.
    events = feed(board, selecting(board, 3))
    assert not [e for e in events if isinstance(e, PicksInvalidated)]
    assert sorted(board.picks) == [1, 2, 3]


def test_a_pick_without_a_clock_line_in_front_of_it_is_not_undone_by_the_next_clock() -> None:
    board = tracker()
    play(board, 3, clock=False)
    events = feed(board, selecting(board, 4), selecting(board, 5))
    assert not [e for e in events if isinstance(e, PicksInvalidated)]
    assert sorted(board.picks) == [1, 2, 3]


def test_a_team_picking_twice_far_from_its_turn_still_works_with_clock_lines() -> None:
    board = tracker()
    feed(
        board, "SELECTING 5 90000", "SELECTED 5 1001 20", "SELECTING 5 90000", "SELECTED 5 1002 20"
    )
    assert sorted(board.picks) == [1, 2]
    assert board.picks[2].manager.platform_id == "5"


def test_an_autopick_without_a_clock_line_is_never_dropped() -> None:
    board = tracker()
    play(board, 2)
    feed(board, selecting(board, 3), owner_line(board, 3, 1003), owner_line(board, 4, 1004))
    feed(board, selecting(board, 5))
    assert sorted(board.picks) == [1, 2, 3, 4]


def test_nothing_is_dropped_before_the_order_is_known() -> None:
    board = tracker()
    board.context = board.context.model_copy(update={"slot_to_manager_id": {}})
    assert not board.context.has_pick_order
    feed(board, "SELECTING 1 90000", "SELECTED 1 1001 20", "SELECTING 2 90000", "SELECTING 1 90000")
    assert sorted(board.picks) == [1]


def test_a_whole_snake_with_clock_lines_ends_with_the_rooms_list() -> None:
    board = tracker()
    total = board.context.settings.total_picks
    events = play(board, total)
    assert not [e for e in events if isinstance(e, PicksInvalidated)]
    assert [(n, p.player.platform_id) for n, p in sorted(board.picks.items())] == [
        (n, str(1000 + n)) for n in range(1, total + 1)
    ]
    assert board.status is DraftStatus.COMPLETE


def test_an_undo_at_every_third_pick_of_a_snake_ends_with_the_rooms_list() -> None:
    board = tracker()
    total = board.context.settings.total_picks
    owner = board.context.owner_of_pick
    undone = {n for n in range(3, total, 3) if owner(n) != owner(n + 1)}
    assert len(undone) > 30
    feed(board, "STATE 1")
    for n in range(1, total + 1):
        feed(board, selecting(board, n), owner_line(board, n, 1000 + n))
        if n in undone:  # the room undoes it and the team picks someone else
            feed(board, selecting(board, n + 1), selecting(board, n))
            feed(board, owner_line(board, n, 5000 + n))
    expected = {n: str(5000 + n if n in undone else 1000 + n) for n in range(1, total + 1)}
    assert {n: p.player.platform_id for n, p in board.picks.items()} == expected
    assert board.missing() == ()


def test_an_undo_of_a_pick_before_the_same_teams_next_turn_waits_for_the_rooms_list() -> None:
    # The clock line for pick n+1 names the same team: the room's order cannot tell an
    # undo from the turnaround, so nothing is dropped; the next INIT (a rejoin) fixes it.
    board = tracker()
    n = next(
        k
        for k in range(2, 20)
        if board.context.owner_of_pick(k) == board.context.owner_of_pick(k + 1)
    )
    play(board, n - 1)
    feed(board, selecting(board, n), owner_line(board, n, 1000 + n), selecting(board, n + 1))
    events = feed(board, selecting(board, n + 1))
    assert not [e for e in events if isinstance(e, PicksInvalidated)]
    assert sorted(board.picks) == list(range(1, n + 1))


def test_traded_picks_follow_their_owner_through_an_undo() -> None:
    board = tracker()
    first, second = board.context.owner_of_pick(1), board.context.owner_of_pick(2)
    traded = TradedPick(round=1, original_manager_id=second, owner_manager_id=first)
    board.context = board.context.model_copy(update={"traded_picks": (traded,)})
    assert board.context.owner_of_pick(2) == first  # one team now picks 1 and 2 back to back
    events = play(board, 4)
    assert not [e for e in events if isinstance(e, PicksInvalidated)]
    feed(board, selecting(board, 5), selecting(board, 4))
    assert sorted(board.picks) == [1, 2, 3]
    feed(board, owner_line(board, 4, 7777))
    assert board.picks[4].player.platform_id == "7777"


# ------------------------------------------------- missed picks taken for an undo


def first_turn_of(board: PickTracker, team: str, after: int) -> int:
    return next(n for n in range(after + 1, 100) if board.context.owner_of_pick(n) == team)


def missed_at_the_turn(board: PickTracker) -> tuple[int, int, int]:
    """(n, n+1 .. later): picks 1..n heard, the clock for n+1, then the turn team's two
    picks missed and the clock for its next turn arrives."""
    teams = board.context.settings.teams
    return teams - 1, teams, teams + 1


def test_two_missed_picks_at_the_turn_are_not_taken_for_an_undo() -> None:
    board = tracker()
    n, _, after_turn = missed_at_the_turn(board)
    play(board, n)
    team = board.context.owner_of_pick(n)
    later = first_turn_of(board, team, after_turn - 1)
    assert later == n + 3
    # The clock for pick n+1, then picks n+1 and n+2 are missed; the clock for n+3
    # arrives, and its pick, then the clock for the next team.
    feed(board, selecting(board, n + 1))
    feed(board, selecting(board, later))
    feed(board, owner_line(board, later, 8888))
    events = feed(board, selecting(board, later + 1))
    assert board.picks[n].player.platform_id == str(1000 + n)
    assert board.picks[later].player.platform_id == "8888"
    assert board.missing() == (n + 1, n + 2)
    assert any(isinstance(e, PicksInvalidated) for e in events)
    assert board._cursor == later


def test_the_same_lines_with_a_real_undo_keep_the_replacement() -> None:
    board = tracker()
    n, _, _ = missed_at_the_turn(board)
    play(board, n)
    team = board.context.owner_of_pick(n)
    feed(board, selecting(board, n + 1), selecting(board, n))
    feed(board, owner_line(board, n, 8888))
    events = feed(board, selecting(board, n + 1))
    assert not [e for e in events if isinstance(e, PicksInvalidated)]
    assert board.picks[n].player.platform_id == "8888"
    assert board.picks[n].manager.platform_id == team
    assert board.missing() == ()


def test_a_real_undo_followed_by_the_next_pick_without_a_clock_line_stays() -> None:
    board = tracker()
    n, _, _ = missed_at_the_turn(board)
    play(board, n)
    feed(board, selecting(board, n + 1), selecting(board, n), owner_line(board, n, 8888))
    feed(board, owner_line(board, n + 1, 9999), selecting(board, n + 2))
    assert board.picks[n].player.platform_id == "8888"
    assert board.picks[n + 1].player.platform_id == "9999"
    assert board.missing() == ()


def test_a_clock_line_after_the_last_pick_drops_nothing() -> None:
    board = tracker()
    total = board.context.settings.total_picks
    play(board, total)
    assert board.complete
    team = board.context.owner_of_pick(total)
    events = feed(board, f"SELECTING {team} 90000", selecting(board, total - 1))
    assert not [e for e in events if isinstance(e, PicksInvalidated)]
    assert len(board.picks) == total


def test_a_rejoin_after_a_dropped_pick_restores_the_rooms_list() -> None:
    board = tracker()
    n, _, _ = missed_at_the_turn(board)
    play(board, n)
    feed(board, selecting(board, n + 1), selecting(board, n))
    assert n not in board.picks
    records = [(int(board.context.owner_of_pick(k)), 1000 + k) for k in range(1, n + 1)]
    feed(board, f"INIT {encode_init(records, league_id=LEAGUE)}")
    assert board.picks[n].player.platform_id == str(1000 + n)


def test_kept_picks_at_the_turn_do_not_make_a_clock_line_an_undo() -> None:
    board = tracker()
    n, _, _ = missed_at_the_turn(board)
    play(board, n)
    board.keepers([(n + 1, int(board.context.owner_of_pick(n + 1)), 7001)], NOW)
    board.keepers([(n + 2, int(board.context.owner_of_pick(n + 2)), 7002)], NOW)
    team = board.context.owner_of_pick(n)
    assert board.context.owner_of_pick(n + 3) == team
    # The clock line before it was missed: the first clock line is for pick n+3.
    events = feed(board, selecting(board, n + 3))
    assert not [e for e in events if isinstance(e, PicksInvalidated)]
    assert board.picks[n].player.platform_id == str(1000 + n)


def test_a_kept_pick_at_the_cursor_is_never_dropped() -> None:
    board = tracker()
    team = board.context.owner_of_pick(5)
    board.keepers([(5, int(team), 7005)], NOW)
    records = [(int(board.context.owner_of_pick(k)), 1000 + k) for k in range(1, 5)]
    records.append((int(team), 7005))
    feed(board, "STATE 1", f"INIT {encode_init(records, league_id=LEAGUE)}")
    assert board.picks[5].is_keeper
    assert board._cursor == 5
    feed(board, selecting(board, 6), selecting(board, 5))
    assert 5 in board.picks


def test_a_dropped_pick_updates_the_pick_count() -> None:
    board = tracker()
    play(board, 3)
    feed(board, selecting(board, 4), selecting(board, 3))
    assert board.stats.picks == len(board.picks) == 2


def test_the_first_clock_line_after_a_join_is_not_an_undo() -> None:
    board = tracker()
    play(board, 3, clock=False)
    assert board.clock is None
    events = feed(board, selecting(board, 3))
    assert not [e for e in events if isinstance(e, PicksInvalidated)]
    assert sorted(board.picks) == [1, 2, 3]


def test_a_team_with_two_picks_in_a_row_and_a_stale_clock_is_not_an_undo() -> None:
    board = tracker()
    owner = board.context.owner_of_pick
    n = next(k for k in range(3, 30) if owner(k) == owner(k + 1))
    play(board, n - 1)
    # Pick n arrives with no clock line; the clock line for n+1 names the same team.
    feed(board, owner_line(board, n, 1000 + n))
    events = feed(board, selecting(board, n + 1))
    assert not [e for e in events if isinstance(e, PicksInvalidated)]
    assert n in board.picks


def test_two_picks_undone_at_once_wait_for_the_rooms_list() -> None:
    board = tracker()
    play(board, 4)
    feed(board, selecting(board, 5), selecting(board, 3))
    assert sorted(board.picks) == [1, 2, 3, 4]  # the clock jumped back two: not recovered


def test_the_replacement_teams_clock_line_again_changes_nothing() -> None:
    board = tracker()
    play(board, 5)
    feed(board, selecting(board, 6), selecting(board, 5), owner_line(board, 5, 8888))
    events = feed(board, selecting(board, 5))  # repeated or late
    assert not events
    assert board.picks[5].player.platform_id == "8888"
    feed(board, selecting(board, 6))
    assert board.picks[5].player.platform_id == "8888"
    assert board.missing() == ()
    assert board._cursor == 5


def test_a_missed_pick_and_clock_after_an_undo_leave_the_board_alone() -> None:
    board = tracker()
    play(board, 5)
    feed(board, selecting(board, 6), selecting(board, 5), owner_line(board, 5, 8888))
    events = feed(board, selecting(board, 7))  # pick 6 and its clock line were missed
    assert not [e for e in events if isinstance(e, PicksInvalidated)]
    assert board.picks[5].player.platform_id == "8888"
    assert sorted(board.picks) == [1, 2, 3, 4, 5]


def test_an_undo_undone_again_before_the_clock_moves_never_moves_old_picks() -> None:
    board = tracker()
    play(board, 5)
    feed(board, selecting(board, 6), selecting(board, 5), owner_line(board, 5, 8888))
    feed(board, selecting(board, 5), owner_line(board, 5, 7777), selecting(board, 6))
    assert board.picks[1].player.platform_id == "1001"
    assert {n: p.player.platform_id for n, p in board.picks.items() if n < 5} == {
        n: str(1000 + n) for n in range(1, 5)
    }
    assert len(board.picks) <= 6  # no pick is sent a whole round away
    assert max(board.picks) <= 6


def test_an_undo_twice_with_a_clock_line_between_ends_on_the_last_replacement() -> None:
    board = tracker()
    play(board, 5)
    feed(board, selecting(board, 6), selecting(board, 5), owner_line(board, 5, 8888))
    feed(board, selecting(board, 6), selecting(board, 5), owner_line(board, 5, 7777))
    feed(board, selecting(board, 6))
    assert board.picks[5].player.platform_id == "7777"
    assert board.missing() == ()
