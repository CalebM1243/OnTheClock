"""The ESPN room's whole board (INIT): its pick order and the players kept on it.

ESPN's keeper rounds do not snake ("Keeper rounds are Non-Snake. (even in Snake
Drafts)", ESPN's "Keeper Leagues" help page): with two keepers a team, rounds 1 and 2
both run in board order and the snake resumes in round 3. A league whose order is set
only when the draft starts has no ``pickOrder`` when the extension reads it. Traded
picks may or may not be in the league's ``draftDetail``. The room's INIT lists every pick
with its owner (seen in a real room, December 2026), so all three are read from there.
"""

from __future__ import annotations

import base64
from datetime import UTC, datetime

from ontheclock.adapters.espn.board import PickTracker
from ontheclock.adapters.espn.frames import encode_init, parse_line, read_board
from ontheclock.adapters.espn.mapping import build_context
from ontheclock.adapters.espn.players import PlayerResolver
from ontheclock.adapters.espn.schemas import EspnLeague
from ontheclock.domain.enums import DraftStatus
from ontheclock.domain.events import (
    ContextLoaded,
    DraftEvent,
    PickMade,
    PicksInvalidated,
    SourceDegraded,
)
from ontheclock.domain.models import DraftContext
from ontheclock.engine import DraftEngine
from tests.espn_helpers import PICK_ORDER, espn_league

NOW = datetime(2027, 8, 28, 19, 0, tzinfo=UTC)
LEAGUE = 424242
TEAMS = len(PICK_ORDER)
ROUNDS = 16
TOTAL = TEAMS * ROUNDS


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


def keeper_board(keeper_rounds: int) -> list[int]:
    """The owner of every pick when the first ``keeper_rounds`` rounds run in board
    order and the rest snake as usual (round 3 forward, round 4 back...)."""
    owners: list[int] = []
    for rnd in range(1, ROUNDS + 1):
        forward = rnd <= keeper_rounds or rnd % 2 == 1
        owners += PICK_ORDER if forward else PICK_ORDER[::-1]
    return owners


def init(made: dict[int, int], owners: list[int]) -> str:
    """An INIT of a room whose board is owned as ``owners``, with players at the picks
    in ``made`` (pick number: player)."""
    rows = [(owners[n - 1], made.get(n, -1)) for n in range(1, len(owners) + 1)]
    return f"INIT {encode_init(rows, league_id=LEAGUE, my_team=8)} {'#' * 64}"


def picks_of(events: list[DraftEvent]) -> list[tuple[int, str, str, bool]]:
    return [
        (e.pick.pick_no, e.pick.manager.platform_id, e.pick.player.platform_id, e.pick.is_keeper)
        for e in events
        if isinstance(e, PickMade)
    ]


def owners_of(ctx: DraftContext) -> list[int]:
    return [int(ctx.owner_of_pick(n)) for n in range(1, ctx.settings.total_picks + 1)]


# ----------------------------------------------------------------------- reading


def test_the_whole_board_is_read_made_or_not() -> None:
    owners = keeper_board(2)
    blob = encode_init([(owners[0], 4429795), *((t, -1) for t in owners[1:])], league_id=LEAGUE)
    board = read_board(blob, league_id=LEAGUE)
    assert len(board) == TOTAL
    assert board[0].player_id == 4429795
    assert all(b.player_id is None for b in board[1:])
    assert [b.team_id for b in board] == owners


def test_a_board_that_does_not_count_up_from_one_is_not_believed() -> None:
    rows = [(1, -1), (2, -1), (3, -1)]
    good = encode_init(rows, league_id=LEAGUE)
    assert len(read_board(good, league_id=LEAGUE)) == 3
    assert read_board(good, league_id=LEAGUE + 1) == ()
    # Two tables in one payload: pick numbers repeat.
    twice = base64.b64encode(base64.b64decode(good) * 2).decode()
    assert read_board(twice, league_id=LEAGUE) == ()
    assert read_board("", league_id=LEAGUE) == ()
    assert read_board("####", league_id=LEAGUE) == ()


def test_a_board_with_an_impossible_team_is_not_believed() -> None:
    assert read_board(encode_init([(1, -1), (65, -1)], league_id=LEAGUE), league_id=LEAGUE) == ()


# ------------------------------------------------------------------- pick order


def test_keeper_rounds_that_do_not_snake_become_the_order() -> None:
    board = tracker(keeper_count=2)
    assert owners_of(board.context) != keeper_board(2)  # the plain snake
    events = feed(board, init({}, keeper_board(2)))
    loaded = [e for e in events if isinstance(e, ContextLoaded)]
    assert len(loaded) == 1
    assert owners_of(board.context) == keeper_board(2)
    assert owners_of(loaded[0].context) == keeper_board(2)
    # The columns did not move: round 2's differences are kept as traded picks.
    assert board.context.slot_to_manager_id == context().slot_to_manager_id
    assert {tp.round for tp in board.context.traded_picks} == {2}
    assert (board.stats.boards, board.stats.order_changes) == (1, 1)
    # The same board again changes nothing.
    assert not any(isinstance(e, ContextLoaded) for e in feed(board, init({}, keeper_board(2))))


def test_a_board_that_matches_the_snake_changes_nothing() -> None:
    board = tracker()
    snake = owners_of(board.context)
    events = feed(board, init({}, snake))
    assert not any(isinstance(e, ContextLoaded) for e in events)
    assert (board.stats.boards, board.stats.order_changes) == (1, 0)


def test_an_order_set_only_at_the_start_comes_from_the_board() -> None:
    board = tracker(pick_order=[])
    assert not board.context.has_pick_order
    feed(board, init({}, keeper_board(0)))
    assert board.context.has_pick_order
    assert [board.context.slot_to_manager_id[s] for s in range(1, TEAMS + 1)] == [
        str(t) for t in PICK_ORDER
    ]
    assert owners_of(board.context) == keeper_board(0)
    assert board.context.manager("5").draft_slot == 1


def test_a_traded_pick_on_the_board_is_followed() -> None:
    board = tracker()
    owners = owners_of(board.context)
    owners[TEAMS * 3] = 6  # team 6 owns the first pick of round 4
    feed(board, init({}, owners))
    assert owners_of(board.context) == owners
    assert board.context.owner_of_pick(TEAMS * 3 + 1) == "6"


def test_a_board_naming_a_team_not_in_the_league_is_ignored() -> None:
    board = tracker()
    before = board.context
    owners = owners_of(before)
    owners[5] = 10  # team 10 left this league
    events = feed(board, init({}, owners))
    assert not any(isinstance(e, ContextLoaded) for e in events)
    assert board.context == before


def test_a_board_shorter_than_the_draft_is_not_taken_as_the_order() -> None:
    board = tracker(keeper_count=2)
    before = board.context
    feed(board, init({}, keeper_board(2)[: TEAMS * 3]))
    assert board.context == before
    assert board.stats.boards == 0


def test_with_no_order_and_no_board_the_first_round_gives_it() -> None:
    board = tracker(pick_order=[])
    lines = [f"SELECTED {team} {7000 + i} 20" for i, team in enumerate(PICK_ORDER)]
    events = feed(board, "STATE 1", *lines[:-1])
    assert not board.context.has_pick_order
    events = feed(board, lines[-1])
    assert any(isinstance(e, ContextLoaded) for e in events)
    assert owners_of(board.context) == keeper_board(0)
    # The next pick is the last team's again (the snake turns).
    feed(board, f"SELECTED {PICK_ORDER[-1]} 8000 20")
    assert board.picks[TEAMS + 1].manager.platform_id == str(PICK_ORDER[-1])
    assert not board.missing()


# ---------------------------------------------------------------------- keepers


def test_before_the_draft_every_player_on_the_board_is_a_keeper() -> None:
    owners = keeper_board(2)
    # Every team but the last two kept two players; one of those kept one.
    made = {n: 100 + n for n in range(1, 2 * TEAMS + 1) if owners[n - 1] not in (8, 6)}
    made[2 * TEAMS - 1] = 999  # team 8's second-round keeper only
    board = tracker(keeper_count=2)
    events = feed(board, init(made, owners))
    kept = picks_of(events)
    assert len(kept) == len(made)
    assert all(is_keeper for *_, is_keeper in kept)
    assert all(team == str(owners[n - 1]) for n, team, _, _ in kept)
    assert not board.missing()
    # The draft starts: the first live pick is the first empty one, team 8's in round 1.
    first_empty = next(n for n in range(1, TOTAL + 1) if n not in made)
    assert owners[first_empty - 1] == 8
    events = feed(board, "STATE 1", "SELECTED 8 5001 20", "SELECTED 6 5002 20")
    assert [p[0] for p in picks_of(events)] == [first_empty, first_empty + 1]
    events = feed(board, "SELECTED 6 5003 20", f"SELECTED {owners[2 * TEAMS]} 5004 20")
    assert [p[0] for p in picks_of(events)] == [2 * TEAMS, 2 * TEAMS + 1]
    assert not board.missing()
    assert not any(isinstance(e, (SourceDegraded, PicksInvalidated)) for e in events)


def test_in_a_league_without_keepers_players_on_the_board_are_picks() -> None:
    # The league was read before the draft, and the room was joined after it started.
    board = tracker()
    assert board.status is DraftStatus.PRE_DRAFT
    owners = owners_of(board.context)
    events = feed(board, init({n: 400 + n for n in range(1, 6)}, owners))
    assert [(n, keeper) for n, _, _, keeper in picks_of(events)] == [
        (n, False) for n in range(1, 6)
    ]
    feed(board, f"SELECTED {owners[5]} 6000 20")
    assert 6 in board.picks


def test_mid_draft_a_player_past_the_first_empty_pick_is_a_keeper() -> None:
    # A custom keeper round: team 3 keeps a player in round 6, the room is rejoined
    # at pick 13.
    board = tracker(in_progress=True)
    assert board.status is DraftStatus.DRAFTING
    owners = owners_of(board.context)
    keeper_at = next(n for n in range(5 * TEAMS + 1, 6 * TEAMS + 1) if owners[n - 1] == 3)
    made = {n: 200 + n for n in range(1, 13)} | {keeper_at: 4429795}
    events = feed(board, init(made, owners))
    by_pick = {n: keeper for n, _, _, keeper in picks_of(events)}
    assert by_pick[keeper_at] is True
    assert not any(by_pick[n] for n in range(1, 13))
    assert not board.missing()
    feed(board, f"SELECTED {owners[12]} 6000 20")
    assert 13 in board.picks
    assert not board.missing()


def test_the_engine_follows_the_keeper_rounds_and_skips_kept_picks() -> None:
    owners = keeper_board(2)
    made = {n: 300 + n for n in range(1, 2 * TEAMS + 1) if n != 2 * TEAMS}  # one hole
    board = tracker(keeper_count=2)
    engine = DraftEngine(board.context)
    for event in [ContextLoaded(context=board.context), *feed(board, init(made, owners))]:
        engine.apply(event)
    clock = engine.on_the_clock()
    assert clock is not None
    assert clock.pick_no == 2 * TEAMS
    assert clock.manager_id == str(owners[2 * TEAMS - 1])
    # That team's next turn after this one is in round 3, read from the board.
    until = engine.picks_until_next_turn(str(PICK_ORDER[0]))
    assert until.next_pick_no == 2 * TEAMS + 1
    assert len(until.picks) == 1
    teams = engine.snapshot().teams
    kept = sum(1 for t in teams for entry in t.entries if entry.is_keeper)
    assert kept == len(made)


def test_an_auction_keeper_costs_its_price() -> None:
    board = tracker(draft_type="AUCTION")
    engine = DraftEngine(board.context)
    engine.apply(ContextLoaded(context=board.context))
    for event in board.keepers([(1, 5, 4429795, 41), (2, 2, 4262921, 0)], NOW):
        engine.apply(event)
    assert board.picks[1].auction_amount == 41
    assert board.picks[2].auction_amount is None
    team = engine.team("5")
    assert team.budget_left == 200 - 41


def test_a_snake_keepers_price_is_not_an_auction_amount() -> None:
    board = tracker()
    board.keepers([(1, 5, 4429795, 41)], NOW)
    assert board.picks[1].auction_amount is None


# --------------------------------------- edges that mutation testing found unchecked


def test_a_first_round_where_a_team_picks_twice_gives_no_order() -> None:
    # A traded first-round pick: one team twice, another not at all.
    board = tracker(pick_order=[])
    teams = [*PICK_ORDER[:-1], PICK_ORDER[0]]
    feed(board, "STATE 1", *(f"SELECTED {team} {7000 + i} 20" for i, team in enumerate(teams)))
    assert len(board.picks) == TEAMS
    assert not board.context.has_pick_order


def test_an_init_of_a_finished_draft_places_its_last_pick_too() -> None:
    board = tracker(in_progress=True)
    owners = owners_of(board.context)
    feed(board, init({n: 300 + n for n in range(1, TOTAL + 1)}, owners))
    assert sorted(board.picks) == list(range(1, TOTAL + 1))
    assert board.complete
