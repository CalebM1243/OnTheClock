"""The board a Yahoo room's frames build: numbered picks, corrections, undo, gaps."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from ontheclock.adapters.yahoo.board import YahooBoard
from ontheclock.adapters.yahoo.frames import Frame, parse_line
from ontheclock.adapters.yahoo.mapping import build_context
from ontheclock.adapters.yahoo.players import YahooPlayerResolver, catalog_from
from ontheclock.adapters.yahoo.schemas import YahooLeague, YahooPlayer
from ontheclock.domain.enums import DraftStatus
from ontheclock.domain.events import (
    ContextLoaded,
    DraftEvent,
    PickMade,
    PicksInvalidated,
    SourceDegraded,
    SourceRecovered,
    StatusChanged,
)
from tests.yahoo_helpers import (
    ORDER,
    ROUNDS,
    order_line,
    pick_line,
    picks_line,
    snake_owners,
    yahoo_league,
    yahoo_players,
)

NOW = datetime(2027, 8, 28, 19, 0, tzinfo=UTC)
OWNERS = snake_owners(ORDER)
"""Team ids are not draft positions: pick 1 is team 7's."""


def board(**league: Any) -> YahooBoard:
    context, _ = build_context(
        YahooLeague.model_validate(yahoo_league(**league)),
        draft_id="yahoo-d",
        league_id="1",
        season="2027",
    )
    players = catalog_from(YahooPlayer.model_validate(p) for p in yahoo_players())
    return YahooBoard(context, YahooPlayerResolver(None, players))


def feed(b: YahooBoard, *lines: str) -> list[DraftEvent]:
    events: list[DraftEvent] = []
    for line in lines:
        frame: Frame = parse_line(line)
        events.extend(b.apply(frame, NOW))
    return events


def made(events: list[DraftEvent]) -> list[int]:
    return [e.pick.pick_no for e in events if isinstance(e, PickMade)]


def test_the_order_makes_the_board_and_picks_are_placed_by_their_number() -> None:
    b = board()
    events = feed(b, order_line(OWNERS), pick_line(1, 40001, 7), pick_line(2, 40002, 3))
    assert isinstance(events[0], ContextLoaded)
    assert made(events) == [1, 2]
    first, second = b.picks[1], b.picks[2]
    assert (first.manager.platform_id, first.draft_slot, first.round, first.round_pick) == (
        "7",
        1,
        1,
        1,
    )
    assert (second.manager.platform_id, second.draft_slot) == ("3", 2)
    assert first.player.platform_id == "40001"
    assert first.platform.value == "yahoo"
    assert b.status is DraftStatus.DRAFTING
    assert StatusChanged(previous=DraftStatus.PRE_DRAFT, current=DraftStatus.DRAFTING) in events


def test_a_pick_in_the_second_round_runs_backwards_and_team_ids_are_not_positions() -> None:
    b = board()
    feed(b, order_line(OWNERS), pick_line(13, 40001, 6))
    pick = b.picks[13]
    assert (pick.round, pick.round_pick, pick.draft_slot) == (2, 1, 12)
    assert pick.manager.platform_id == "6"


def test_a_pick_with_no_order_yet_still_has_a_place() -> None:
    b = board()
    events = feed(b, pick_line(1, 40001, 7), pick_line(2, 40002, 3))
    assert made(events) == [1, 2]
    assert not b.context.has_pick_order
    assert (b.picks[2].round, b.picks[2].round_pick) == (1, 2)
    # The order arrives after the picks: they are made again by it.
    events = feed(b, order_line(OWNERS))
    assert [type(e) for e in events[:2]] == [ContextLoaded, PicksInvalidated]
    assert made(events) == [1, 2]
    assert b.picks[2].draft_slot == 2
    assert b.picks[2].manager.platform_id == "3"


def test_the_same_pick_twice_is_one_pick() -> None:
    b = board()
    feed(b, order_line(OWNERS), pick_line(1, 40001, 7))
    again = feed(b, pick_line(1, 40001, 7))
    assert made(again) == []
    assert not any(isinstance(e, PicksInvalidated) for e in again)
    assert len(b.picks) == 1
    assert b.stats.duplicates == 1


def test_a_reload_in_the_middle_replays_everything_and_changes_nothing() -> None:
    b = board()
    seen = [(n, 40000 + n, OWNERS[n - 1]) for n in range(1, 25)]
    feed(b, order_line(OWNERS), *[pick_line(*p) for p in seen[:10]])
    before = dict(b.picks)
    # The room is joined again: the order, every pick so far, then the new ones.
    events = feed(
        b, order_line(OWNERS), picks_line(seen[:10]), *[pick_line(*p) for p in seen[10:12]]
    )
    assert made(events) == [11, 12]
    assert not any(isinstance(e, ContextLoaded | PicksInvalidated) for e in events)
    assert {n: b.picks[n] for n in before} == before


def test_picks_the_replay_has_and_we_missed_are_filled_and_the_gap_is_reported() -> None:
    b = board()
    feed(b, order_line(OWNERS), pick_line(1, 40001, 7))
    events = feed(b, pick_line(4, 40004, 1))
    assert b.missing() == (2, 3)
    (degraded,) = [e for e in events if isinstance(e, SourceDegraded)]
    assert "missing picks 2, 3" in degraded.message
    filled = feed(b, picks_line([(1, 40001, 7), (2, 40002, 3), (3, 40003, 11), (4, 40004, 1)]))
    assert made(filled) == [2, 3]
    assert b.missing() == ()
    assert any(isinstance(e, SourceRecovered) for e in filled)


def test_a_single_missing_pick_is_said_in_the_singular_and_long_gaps_are_cut() -> None:
    b = board()
    events = feed(b, order_line(OWNERS), pick_line(3, 40003, 11))
    (degraded,) = [e for e in events if isinstance(e, SourceDegraded)]
    assert "missing picks 1, 2:" in degraded.message
    again = feed(b, pick_line(10, 40005, 4))
    (longer,) = [e for e in again if isinstance(e, SourceDegraded)]
    assert longer.message.count(",") == 4
    assert longer.message.split(":")[0].endswith("...")
    one = board()
    (single,) = [e for e in feed(one, pick_line(2, 40002, 3)) if isinstance(e, SourceDegraded)]
    assert "missing pick 1:" in single.message
    assert "fill it" in single.message


def test_a_pick_taken_back_is_removed_with_everything_after_it() -> None:
    b = board()
    feed(
        b,
        order_line(OWNERS),
        pick_line(1, 40001, 7),
        pick_line(2, 40002, 3),
        pick_line(3, 40003, 11),
    )
    events = feed(b, "u|2|3|40002")
    assert events == [PicksInvalidated(from_pick_no=2)]
    assert sorted(b.picks) == [1]
    # Taken again, differently.
    again = feed(b, pick_line(2, 40005, 3))
    assert made(again) == [2]
    assert b.picks[2].player.platform_id == "40005"
    assert b.stats.undone == 1


def test_undoing_a_pick_that_is_not_there_does_nothing() -> None:
    b = board()
    feed(b, order_line(OWNERS), pick_line(1, 40001, 7))
    assert feed(b, "u|5|3|40002") == []
    assert sorted(b.picks) == [1]


def test_a_reset_empties_the_board_and_starts_over() -> None:
    b = board()
    feed(b, order_line(OWNERS), pick_line(1, 40001, 7), pick_line(2, 40002, 3))
    events = feed(b, "r")
    assert PicksInvalidated(from_pick_no=1) in events
    assert StatusChanged(previous=DraftStatus.DRAFTING, current=DraftStatus.PRE_DRAFT) in events
    assert b.picks == {}
    assert b.missing() == ()
    # And a second reset on an empty board says nothing.
    assert feed(b, "r") == []
    assert made(feed(b, pick_line(1, 40001, 7))) == [1]


def test_a_pick_the_room_corrects_rewinds_the_board_to_it() -> None:
    b = board()
    feed(
        b,
        order_line(OWNERS),
        pick_line(1, 40001, 7),
        pick_line(2, 40002, 3),
        pick_line(3, 40003, 11),
    )
    events = feed(b, picks_line([(1, 40001, 7), (2, 40009, 3), (3, 40003, 11)]))
    assert events[0] == PicksInvalidated(from_pick_no=2)
    assert made(events) == [2, 3]
    assert b.picks[2].player.platform_id == "40009"
    assert b.stats.corrections == 1


def test_a_record_that_leaves_out_a_pick_we_hold_below_its_end_undoes_it() -> None:
    b = board()
    feed(
        b,
        order_line(OWNERS),
        pick_line(1, 40001, 7),
        pick_line(2, 40002, 3),
        pick_line(3, 40003, 11),
    )
    events = feed(b, picks_line([(1, 40001, 7), (3, 40003, 11)]))
    assert events[0] == PicksInvalidated(from_pick_no=2)
    assert sorted(b.picks) == [1, 3]


def test_picks_after_the_end_of_the_rooms_record_are_not_removed_on_its_word() -> None:
    b = board()
    feed(b, order_line(OWNERS), *[pick_line(n, 40000 + n, OWNERS[n - 1]) for n in range(1, 5)])
    events = feed(b, picks_line([(1, 40001, 7), (2, 40002, 3)]))
    assert events == []
    assert sorted(b.picks) == [1, 2, 3, 4]


def test_an_empty_record_removes_nothing() -> None:
    b = board()
    feed(b, order_line(OWNERS), pick_line(1, 40001, 7))
    assert feed(b, "P") == []
    assert sorted(b.picks) == [1]


def test_a_player_held_at_another_pick_moves_to_the_pick_the_room_says() -> None:
    b = board()
    feed(
        b,
        order_line(OWNERS),
        pick_line(1, 40001, 7),
        pick_line(2, 40002, 3),
        pick_line(3, 40003, 11),
    )
    # The room says player 40001 was taken at pick 3, nothing at pick 1.
    events = feed(b, pick_line(3, 40001, 11))
    assert PicksInvalidated(from_pick_no=1) in events
    assert b.picks[3].player.platform_id == "40001"
    assert 1 not in b.picks  # he was not taken there, after all
    assert sorted(b.picks) == [2, 3]
    assert b.missing() == (1,)


def test_a_traded_pick_belongs_to_its_new_owner() -> None:
    owners = list(OWNERS)
    owners[14] = 5  # pick 15 (round 2, column 10's, team 4) now belongs to team 5
    b = board()
    feed(b, order_line(owners), pick_line(15, 40003, 5))
    pick = b.picks[15]
    assert pick.manager.platform_id == "5"
    assert pick.draft_slot == 10
    assert [
        (t.round, t.original_manager_id, t.owner_manager_id) for t in b.context.traded_picks
    ] == [(2, "4", "5")]


def test_a_league_still_filling_is_given_its_teams_by_the_order() -> None:
    b = board(team_ids=[1, 2, 3, 4, 5, 6, 7, 8])
    assert b.context.settings.teams == 8
    events = feed(b, order_line(OWNERS), pick_line(1, 40001, 7))
    assert b.context.settings.teams == 12
    assert b.total_picks == 12 * ROUNDS
    assert isinstance(events[0], ContextLoaded)
    assert b.picks[1].draft_slot == 1


def test_a_second_order_that_changes_nothing_says_nothing() -> None:
    b = board()
    feed(b, order_line(OWNERS))
    assert feed(b, order_line(OWNERS)) == []


def test_an_order_that_changes_while_picks_stand_makes_them_again() -> None:
    b = board()
    feed(b, order_line(OWNERS), pick_line(1, 40001, 7), pick_line(2, 40002, 3))
    swapped = list(ORDER)
    swapped[0], swapped[1] = swapped[1], swapped[0]
    events = feed(b, order_line(snake_owners(swapped)))
    assert isinstance(events[0], ContextLoaded)
    assert PicksInvalidated(from_pick_no=1) in events
    assert made(events) == [1, 2]
    assert b.picks[1].draft_slot == 1
    assert b.picks[1].manager.platform_id == "7"


def test_a_pick_past_the_end_of_the_board_is_dropped() -> None:
    b = board()
    feed(b, order_line(OWNERS))
    assert feed(b, pick_line(12 * ROUNDS + 1, 40001, 7)) == []
    assert b.picks == {}


def test_the_draft_is_complete_when_every_pick_is_on_the_board() -> None:
    b = board(
        team_ids=[1, 2], roster=[{"position": "QB", "count": 1}, {"position": "BN", "count": 1}]
    )
    events = feed(b, order_line([1, 2, 2, 1]), pick_line(1, 40001, 1), pick_line(2, 40002, 2))
    assert b.status is DraftStatus.DRAFTING
    assert not b.complete
    events = feed(b, pick_line(3, 40003, 2), pick_line(4, 40004, 1))
    assert b.complete
    assert StatusChanged(previous=DraftStatus.DRAFTING, current=DraftStatus.COMPLETE) in events


def test_yahoos_own_finished_status_alone_does_not_end_a_board_with_picks_missing() -> None:
    b = board()
    feed(b, order_line(OWNERS), pick_line(1, 40001, 7))
    assert feed(b, "H|S|30|0|0|2") == []
    assert b.status is DraftStatus.DRAFTING


def test_the_clock_and_a_status_of_during_start_the_draft() -> None:
    b = board()
    events = feed(b, "D|1|7|60")
    assert events == [StatusChanged(previous=DraftStatus.PRE_DRAFT, current=DraftStatus.DRAFTING)]
    assert b.clock is not None
    assert (b.clock.team_id, b.clock.pick_no, b.clock.seconds) == (7, 1, 60)
    started = board()
    assert feed(started, "H|S|30|0|0|1") == [
        StatusChanged(previous=DraftStatus.PRE_DRAFT, current=DraftStatus.DRAFTING)
    ]
    assert feed(started, "C|12", "H|S|30|0|0|0") == []


def test_autopick_notes_are_kept_and_unknown_frames_are_counted_and_ignored() -> None:
    b = board()
    assert feed(b, "X|1", "5|9", "5|oops", "Z|1", "Z|2", "hello") == []
    assert b.autopicked == {9}
    assert b.stats.unknown == {"5": 1, "Z": 2, "hello": 1}
    assert b.picks == {}


def test_the_kinds_of_unknown_frame_are_bounded() -> None:
    b = board()
    feed(b, *[f"k{n}|1" for n in range(100)])
    assert len(b.stats.unknown) == 32


def test_the_players_are_matched_again_when_sleepers_list_arrives() -> None:
    from ontheclock.adapters.espn.players import SleeperIndex, SleeperPlayer
    from ontheclock.domain.enums import Position

    b = board()
    feed(b, order_line(OWNERS), pick_line(1, 40001, 7), pick_line(2, 40002, 3))
    assert b.picks[1].player.player_key == "yahoo:40001"
    index = SleeperIndex(
        [SleeperPlayer("9221", "Jahmyr Gibbs", Position.RB, "DET", yahoo_id=40001)]
    )
    events = b.rematch(index, NOW)
    assert made(events) == [1]
    assert b.picks[1].player.player_key == "sleeper:9221"
    assert b.picks[2].player.player_key == "yahoo:40002"
    assert b.rematch(index, NOW) == []


def test_there_are_no_keepers() -> None:
    assert board().keepers([(1, 7, 40001)], NOW) == []
