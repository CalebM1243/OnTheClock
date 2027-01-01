"""A real ESPN draft room's lines, replayed: a public 12-team mock, December 2026.

The recording (``tests/fixtures/espn/mock-12-team-ppr-2026-12.json``) is what the
extension forwarded after the tab was reloaded at pick 57: the room's INIT (its picks
are kept as numbers and encoded back here, since the INIT's other bytes were not
saved) and every line to the end of the draft.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

from ontheclock.adapters.espn.board import PickTracker
from ontheclock.adapters.espn.frames import FORWARDED, encode_init, parse_line
from ontheclock.adapters.espn.mapping import build_context
from ontheclock.adapters.espn.players import PlayerResolver
from ontheclock.adapters.espn.schemas import EspnLeague
from ontheclock.domain.enums import DraftStatus, Position
from ontheclock.domain.events import DraftEvent, PickMade, PicksInvalidated, SourceDegraded
from tests.espn_helpers import espn_league

FIXTURE = Path(__file__).parents[1] / "fixtures" / "espn" / "mock-12-team-ppr-2026-12.json"
NOW = datetime(2026, 12, 12, 4, 55, tzinfo=UTC)


@pytest.fixture(scope="module")
def recording() -> dict[str, Any]:
    data: dict[str, Any] = json.loads(FIXTURE.read_text(encoding="utf-8"))
    return data


def board_for(recording: dict[str, Any]) -> PickTracker:
    teams = list(range(1, recording["teams"] + 1))
    league = EspnLeague.model_validate(espn_league(teams=teams, pick_order=teams))
    context, _ = build_context(
        league, draft_id="espn-mock", league_id=str(recording["leagueId"]), season="2026"
    )
    return PickTracker(context, PlayerResolver(None, {}))


def replay(board: PickTracker, recording: dict[str, Any], lines: list[str]) -> list[DraftEvent]:
    events: list[DraftEvent] = []
    for line in lines:
        events += board.apply(parse_line(line, league_id=recording["leagueId"]), NOW)
    return events


def init_line(recording: dict[str, Any], *, made: int | None = None) -> str:
    picks = [(team, player) for team, _pick, player, _last in recording["initPicks"]]
    blob = encode_init(
        picks[:made],
        league_id=recording["leagueId"],
        board_size=recording["teams"] * recording["rounds"],
        my_team=recording["myTeam"],
    )
    return f"INIT {blob} {'#' * 2048}"


def test_the_recording_is_safe_to_publish(recording: dict[str, Any]) -> None:
    text = FIXTURE.read_text(encoding="utf-8")
    assert "{" not in "".join(recording["lines"])  # no SWID or member id
    assert "SWID" not in text.upper().replace('"SWID"', "")
    for line in recording["lines"]:
        assert line.split()[0] in FORWARDED


def test_the_reloaded_room_rebuilds_the_whole_board(recording: dict[str, Any]) -> None:
    board = board_for(recording)
    events = replay(board, recording, [init_line(recording), *recording["lines"]])
    total = recording["teams"] * recording["rounds"]
    assert sorted(board.picks) == list(range(1, total + 1))
    assert not board.missing()
    assert not any(isinstance(e, (PicksInvalidated, SourceDegraded)) for e in events)
    # Every pick is by the team the snake order gives it.
    for pick_no, pick in board.picks.items():
        assert pick.manager.platform_id == board.context.owner_of_pick(pick_no), pick_no
    # The INIT's picks are where the room put them.
    for team, pick_no, player, _last in recording["initPicks"]:
        assert board.picks[pick_no].player.platform_id == str(player)
        assert board.picks[pick_no].manager.platform_id == str(team)
    assert board.status is DraftStatus.COMPLETE
    assert board.stats.unknown == {}


def test_twelve_defenses_are_drafted_as_defenses(recording: dict[str, Any]) -> None:
    board = board_for(recording)
    replay(board, recording, [init_line(recording), *recording["lines"]])
    defenses = [p for p in board.picks.values() if p.player.position is Position.DEF]
    assert len(defenses) == 12
    assert {p.manager.platform_id for p in defenses} == {str(t) for t in range(1, 13)}
    assert all(p.player.player_key.startswith("sleeper:") for p in defenses)


def test_a_room_joined_before_the_draft_numbers_every_pick_right(
    recording: dict[str, Any],
) -> None:
    # As the tab saw it first: an INIT with no picks made, then every pick live. The
    # live lines of picks 1-57 were not kept, so they are made from the INIT's picks.
    board = board_for(recording)
    early = [f"SELECTED {team} {player} 1" for team, _pick, player, _last in recording["initPicks"]]
    events = replay(
        board, recording, [init_line(recording, made=0), "STATE 1", *early, *recording["lines"]]
    )
    # All lines are applied at one instant, so a later clock line can date a pick and send
    # it again (#1279): only its first sending numbers it.
    made = list(dict.fromkeys(e.pick.pick_no for e in events if isinstance(e, PickMade)))
    assert made == list(range(1, recording["teams"] * recording["rounds"] + 1))
    for pick_no, pick in board.picks.items():
        assert pick.manager.platform_id == board.context.owner_of_pick(pick_no), pick_no
