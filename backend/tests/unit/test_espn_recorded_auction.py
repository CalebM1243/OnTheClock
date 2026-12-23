"""A real ESPN auction room's lines, replayed: a public 8-team PPR salary cap mock,
December 2026.

The recording (``tests/fixtures/espn/auction-8-team-ppr-2026-12.json``) holds what the
room sent from joining before the draft until the tab was reloaded mid-auction, then
the reloaded room's INIT (its sales as numbers, encoded back here) and the lines after
it, with every team's budget as ESPN's own draft page showed it after each sale. The
budgets the server works out from the lines must be ESPN's, sale by sale, both ways in.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from ontheclock.adapters.espn.board import PickTracker
from ontheclock.adapters.espn.frames import FORWARDED, encode_init, parse_line
from ontheclock.adapters.espn.mapping import build_context
from ontheclock.adapters.espn.players import PlayerResolver
from ontheclock.adapters.espn.schemas import EspnLeague
from ontheclock.domain.enums import DraftStatus, DraftType
from ontheclock.domain.events import (
    AuctionBlockChanged,
    DraftEvent,
    PickMade,
    PicksInvalidated,
    SourceDegraded,
)
from ontheclock.engine import DraftEngine
from tests.espn_helpers import espn_league

FIXTURE = Path(__file__).parents[1] / "fixtures" / "espn" / "auction-8-team-ppr-2026-12.json"
START = datetime(2026, 12, 15, 16, 5, tzinfo=UTC)


@pytest.fixture(scope="module")
def recording() -> dict[str, Any]:
    data: dict[str, Any] = json.loads(FIXTURE.read_text(encoding="utf-8"))
    return data


def board_for(recording: dict[str, Any]) -> PickTracker:
    teams = list(range(1, recording["teams"] + 1))
    league = EspnLeague.model_validate(
        espn_league(
            draft_type="AUCTION",
            teams=teams,
            pick_order=recording["pickOrder"],
            lineup=recording["lineup"],
        )
    )
    context, _ = build_context(
        league, draft_id="espn-auction-mock", league_id=str(recording["leagueId"]), season="2026"
    )
    assert context.settings.draft_type is DraftType.AUCTION
    assert context.settings.auction_budget == recording["budget"]
    return PickTracker(context, PlayerResolver(None, {}))


def timed(lines: list[str]) -> list[tuple[datetime, str]]:
    """``+<ms> <line>``: each line with when it came (ms after the one before)."""
    out: list[tuple[datetime, str]] = []
    at = START
    for entry in lines:
        delay, line = entry.split(" ", 1)
        at += timedelta(milliseconds=int(delay))
        out.append((at, line))
    return out


def init_line(recording: dict[str, Any]) -> str:
    part = recording["reloaded"]
    sold = part["initPicks"]
    blob = encode_init(
        [(team, player) for team, _no, player, _price, _nominator in sold],
        league_id=recording["leagueId"],
        board_size=recording["teams"] * recording["rounds"],
        board_teams=part["boardTeams"],
        my_team=recording["myTeam"],
        prices=[price for *_rest, price, _nominator in sold],
    )
    return f"INIT {blob} {'#' * 2048}"


def check_budgets(
    board: PickTracker,
    recording: dict[str, Any],
    lines: list[tuple[datetime, str]],
    *,
    sold_before: int,
    budgets: list[list[Any]],
) -> list[DraftEvent]:
    """Replay ``lines``; after each sale, every team's budget must be ESPN's."""
    engine = DraftEngine(board.context)
    engine.apply_all(PickMade(pick=board.picks[n]) for n in sorted(board.picks))
    wanted = {sold: left for sold, left in budgets}
    checked = 0
    events: list[DraftEvent] = []
    for at, line in lines:
        news = board.apply(parse_line(line, league_id=recording["leagueId"]), at)
        events += news
        engine.apply_all(news)
        sold = len(board.picks) - sold_before
        if any(isinstance(e, PickMade) for e in news) and sold in wanted:
            left = [engine.team(str(team)).budget_left for team in range(1, recording["teams"] + 1)]
            assert left == wanted[sold], f"after sale {len(board.picks)} ({line})"
            checked += 1
    assert checked == len(budgets)
    return events


def test_the_recording_is_safe_to_publish(recording: dict[str, Any]) -> None:
    text = FIXTURE.read_text(encoding="utf-8")
    assert "{" not in "".join(recording["joined"]["lines"] + recording["reloaded"]["lines"])
    assert "SWID" not in text.upper().replace('"SWID"', "")
    for part in ("joined", "reloaded"):
        for entry in recording[part]["lines"]:
            line = entry.split(" ", 1)[1]
            assert line.split()[0] in FORWARDED, line
            assert not line.startswith("SOLD") or len(line.split()) == 5


def test_the_room_from_the_start_follows_every_budget(recording: dict[str, Any]) -> None:
    board = board_for(recording)
    part = recording["joined"]
    events = check_budgets(
        board, recording, timed(part["lines"]), sold_before=0, budgets=part["budgets"]
    )
    sales = [e.pick for e in events if isinstance(e, PickMade)]
    assert len(sales) == part["sales"]
    assert [p.pick_no for p in sales] == list(range(1, len(sales) + 1))
    assert all(p.auction_amount is not None and p.auction_amount >= 1 for p in sales)
    assert board.status is DraftStatus.DRAFTING
    assert board.stats.unknown == {}
    assert not any(isinstance(e, (PicksInvalidated, SourceDegraded)) for e in events)
    # The block: someone was up between every nomination and sale.
    blocks = [e for e in events if isinstance(e, AuctionBlockChanged)]
    assert sum(1 for b in blocks if b.block is None) >= len(sales)
    bids = [b.block for b in blocks if b.block is not None]
    assert len({b.player_key for b in bids}) >= len(sales)
    assert all(b.bidder_slot is not None and b.ends_at is not None for b in bids)


def test_the_reloaded_room_gets_the_sales_and_prices_back(recording: dict[str, Any]) -> None:
    board = board_for(recording)
    part = recording["reloaded"]
    at = START + timedelta(minutes=20)
    events = board.apply(parse_line(init_line(recording), league_id=recording["leagueId"]), at)
    sold = part["initPicks"]
    assert [p.auction_amount for p in board.picks.values()] == [s[3] for s in sold]
    assert [p.manager.platform_id for p in board.picks.values()] == [str(s[0]) for s in sold]
    assert not any(isinstance(e, PicksInvalidated) for e in events)
    # The INIT's prices give the budgets ESPN showed when the tab was reloaded...
    engine = DraftEngine(board.context)
    engine.apply_all(events)
    left = [engine.team(str(team)).budget_left for team in range(1, recording["teams"] + 1)]
    assert left == part["budgetsAtReload"]
    # ...and every sale after it keeps them right.
    more = check_budgets(
        board, recording, timed(part["lines"]), sold_before=len(sold), budgets=part["budgets"]
    )
    assert sum(1 for e in more if isinstance(e, PickMade)) == part["sales"]
    assert board.stats.unknown == {}


def test_the_whole_recording_agrees_with_itself(recording: dict[str, Any]) -> None:
    """The sales heard live before the reload are the INIT's first ones, prices and
    all: what a tab hears and what a reloaded tab reads are the same board."""
    live = board_for(recording)
    for at, line in timed(recording["joined"]["lines"]):
        live.apply(parse_line(line, league_id=recording["leagueId"]), at)
    heard = [
        (int(p.manager.platform_id), int(p.player.platform_id), p.auction_amount)
        for p in live.picks.values()
    ]
    init = [(s[0], s[2], s[3]) for s in recording["reloaded"]["initPicks"]]
    assert heard == init[: len(heard)]


def test_the_team_named_is_right_on_every_nomination_of_the_recording(
    recording: dict[str, Any],
) -> None:
    """Every nomination of the real room, before and after the reload: the team the
    board names as choosing is the one the room said (and the nomination clock agrees),
    and it is gone as soon as a bid or a sale moves the room on."""
    nominations = 0
    ours = 0
    for part in ("joined", "reloaded"):
        board = board_for(recording)
        if part == "reloaded":
            board.apply(parse_line(init_line(recording), league_id=recording["leagueId"]), START)
        choosing: int | None = None
        for at, line in timed(recording[part]["lines"]):
            frame = parse_line(line, league_id=recording["leagueId"])
            board.apply(frame, at)
            words = line.split()
            if words[0] == "NOMINATION":
                choosing = int(words[1])
                nominations += 1
                ours += choosing == recording["myTeam"]
            elif words[0] in ("BID", "SOLD"):
                choosing = None
            elif words[:2] == ["CLOCK", "1"] and len(words) > 3 and board.block is None:
                choosing = int(words[3]) if choosing is None else choosing
                assert int(words[3]) == choosing, line  # the clock agrees with the nomination
            expected = None if choosing is None else board.context.manager(str(choosing)).draft_slot
            if board.block is not None:
                assert board.choosing is None, line
            elif board.status is DraftStatus.DRAFTING and choosing is not None:
                assert board.choosing == expected, line
    assert nominations == 47
    assert ours == 5
