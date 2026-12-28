"""The free players on a game day (issue #2571): each row says when the player plays, and
while games are on, those still to play aren't crowded out by those who have played."""

from __future__ import annotations

from dataclasses import replace
from datetime import datetime, timedelta

import pytest

from ontheclock.api.waivers import lock_note
from ontheclock.domain.enums import Position
from ontheclock.waivers.free_list import FreePlayer, free_players
from ontheclock.waivers.matchup import Game, WeekLines
from ontheclock.waivers.swap import Context
from tests.unit.test_waiver_free_list import FREE, _league

NOW = datetime.fromisoformat("2027-11-14T12:40:00-05:00")
HOUR = timedelta(hours=1)
THURSDAY, SUNDAY_NIGHT, MONDAY = NOW - 65 * HOUR, NOW + 8 * HOUR, NOW + 31 * HOUR


def _on_clubs(clubs: dict[str, str]) -> Context:
    """The made-up league with each free player on the club named (others on "OUT")."""
    ctx = _league()
    players = {
        pid: replace(p, team=clubs.get(pid, "OUT")) if pid in FREE else p
        for pid, p in ctx.players.items()
    }
    return replace(ctx, players=players)


def _lines(**kickoffs: datetime) -> WeekLines:
    return WeekLines({club: Game(3, 44, True, at) for club, at in kickoffs.items()}, NOW)


def _rows(ctx: Context, lines: WeekLines | None, position: Position | None = None,
          limit: int = 25) -> list[FreePlayer]:  # fmt: skip
    return list(free_players(ctx, position, limit, games=lines, now=NOW).players)


def _state(rows: list[FreePlayer]) -> dict[str, tuple[str, datetime | None]]:
    return {row.player.player_id: (row.state, row.kickoff) for row in rows}


def test_each_row_says_when_he_plays() -> None:
    ctx = _on_clubs({"rbest": "THU", "rnext": "SNF", "rlow": "MNF"})
    lines = _lines(THU=THURSDAY, SNF=SUNDAY_NIGHT, MNF=MONDAY)
    found = _state(_rows(ctx, lines, Position.RB))
    assert found == {
        "rbest": ("started", THURSDAY),
        "rnext": ("ahead", SUNDAY_NIGHT),
        "rlow": ("ahead", MONDAY),
    }
    assert _state(_rows(ctx, lines, Position.WR)) == {"wfree": ("bye", None)}


def test_without_a_schedule_nothing_is_said_and_nothing_moves() -> None:
    ctx = _on_clubs({})
    assert {row.state for row in _rows(ctx, None)} == {"unknown"}
    assert [r.player.player_id for r in _rows(ctx, None)] == [
        r.player.player_id for r in free_players(_league()).players
    ]
    assert free_players(ctx, games=None, now=NOW).in_play is False


@pytest.mark.parametrize(
    "kickoffs",
    [(MONDAY, MONDAY), (THURSDAY, THURSDAY)],
    ids=["before the first game", "after the last"],
)
def test_outside_the_games_the_order_is_as_before(kickoffs: tuple[datetime, datetime]) -> None:
    ctx = _on_clubs({"rbest": "A", "rnext": "B"})
    lines = _lines(A=kickoffs[0], B=kickoffs[1])
    answer = free_players(ctx, games=lines, now=NOW)
    assert answer.in_play is False
    assert [r.player.player_id for r in answer.players] == [
        r.player.player_id for r in free_players(_league()).players
    ]


def test_while_games_are_on_the_gains_and_those_who_help_are_as_before() -> None:
    ctx = _on_clubs({"rbest": "THU", "rnext": "SNF", "rlow": "MNF"})
    lines = _lines(THU=THURSDAY, SNF=SUNDAY_NIGHT, MNF=MONDAY)
    answer = free_players(ctx, games=lines, now=NOW)
    assert answer.in_play is True
    before = {r.player.player_id: (r.gain, r.drop) for r in free_players(_league()).players}
    assert {r.player.player_id: (r.gain, r.drop) for r in answer.players} == before
    helps = [r.player.player_id for r in answer.players if (r.gain or 0) >= 0.05]
    assert helps == [
        r.player.player_id for r in free_players(_league()).players if (r.gain or 0) >= 0.05
    ]


def test_a_short_list_reaches_past_those_who_have_played() -> None:
    """The one row a list of one holds: nobody who has played crowds out the one who can
    still play, unless adding the one who has played helps."""
    ctx = _on_clubs({"rbest": "THU", "rnext": "THU", "rlow": "MNF"})
    lines = _lines(THU=THURSDAY, MNF=MONDAY)
    helps = {r.player.player_id for r in free_players(_league()).players if (r.gain or 0) >= 0.05}
    [row] = _rows(ctx, lines, Position.RB, limit=1)
    assert row.player.player_id == ("rbest" if "rbest" in helps else "rlow")
    two = [r.player.player_id for r in _rows(ctx, lines, Position.RB, limit=2)]
    assert "rlow" in two


def test_the_lock_note_allows_for_a_player_on_a_bye() -> None:
    """A player with no game isn't locked, so the note must not read as if everyone were."""
    roster = list(_league().players.values())[:3]
    assert lock_note("drops", roster, 11) == "drops"
    assert lock_note("drops", [*roster, replace(roster[0], bye_week=11)], 11) == "open"
    assert lock_note("ir", [replace(roster[0], bye_week=11)], 11) == "ir"
    assert lock_note("", [replace(roster[0], bye_week=11)], 11) == ""
