"""Defenders on the Lineup pages of a Sleeper league (issue #1655): who can't play, what
their rows say before and after kickoff, and that no number of the advice moves."""

from __future__ import annotations

import asyncio
from datetime import datetime, timedelta
from typing import Any

import pytest

from ontheclock.adapters.errors import AdapterError
from ontheclock.adapters.sleeper.client import SleeperClient
from ontheclock.adapters.sleeper.projections import SleeperStatRow
from ontheclock.lineups.advice import UNRATED_NOTE, UNRATED_PLAYING_NOTE
from ontheclock.waivers.defenders import defenders_in
from ontheclock.waivers.service import WaiverService
from tests.conftest import FakeSleeperAPI
from tests.unit.test_lineup_api import _api, _matchups
from tests.unit.test_lineup_defenders import _defenders
from tests.unit.test_lineup_live import MONDAY, THURSDAY, _games, _Lines
from tests.unit.test_trades_api import LEAGUE, ROUTE, league

__all__ = ["league"]  # the Sleeper fixture, used by name

BEFORE = THURSDAY - timedelta(days=1)
TEAMS = ("KC", "BUF", "SF", "DAL", "PHI", "MIA", "MIN")
NUMBERS = ("pointsSet", "pointsBest", "oddsSet", "oddsBest", "changes")
MINE, THEIRS = ["q1", "r1", "w1", "0", "9001", "9002"], ["q2", "r2", "w2", "0", "9003", "9004"]


def _row(player_id: str, **player: Any) -> SleeperStatRow:
    about = {"first_name": "Andrew", "last_name": f"Backer{player_id}", "position": "LB"}
    return SleeperStatRow.model_validate(
        {"player_id": player_id, "stats": {"pts_std": 9.0}, "player": about | player}
        | {"team": "MIN"}
    )


def _sleeper_says(monkeypatch: pytest.MonkeyPatch, rows: list[SleeperStatRow] | None) -> list[int]:
    """What the defenders' read answers (``None``: it fails); how often it was asked."""
    asked: list[int] = []

    async def read(self: SleeperClient, season: str, week: int) -> list[SleeperStatRow]:
        asked.append(week)
        if rows is None:
            raise AdapterError("down")
        return rows

    monkeypatch.setattr(SleeperClient, "get_week_defenders", read)
    return asked


def _week(
    fake: FakeSleeperAPI,
    now: datetime,
    points: dict[str, float] | None = None,
    page: str = "lineup",
) -> Any:
    if "LB" not in fake.responses[f"/league/{LEAGUE}"]["roster_positions"]:
        _defenders(fake)
    games = _matchups(MINE, THEIRS)
    games[0]["players_points"] = {p: (points or {}).get(p, 0.0) for p in MINE}
    games[1]["players_points"] = {p: (points or {}).get(p, 0.0) for p in THEIRS}
    fake.responses[f"/league/{LEAGUE}/matchups/9"] = games
    with _api() as api:
        api.app.state.game_lines = _Lines(  # type: ignore[attr-defined]
            _games(**dict.fromkeys(TEAMS, THURSDAY)), now
        )
        response = api.get(f"{ROUTE}/{page}", params={"user": "me_user"})
    assert response.status_code == 200, response.text
    return response.json()


def _seat(fake: FakeSleeperAPI, now: datetime, player_id: str, **points: float) -> Any:
    """His row on Both lineups."""
    body = _week(fake, now, points or None, page="lineup/matchup")
    players = [s["mine"] for s in body["seats"] if s["mine"] is not None]
    return next(p for p in players if p["playerId"] == player_id)


def _out(body: Any) -> list[tuple[str, str, str]]:
    return [
        (h["slot"], h["player"]["playerId"], h["reason"])
        for h in body["holes"]
        if h["player"] is not None and h["player"].get("unrated")
    ]


@pytest.mark.parametrize("status", ["Out", "IR", "PUP", "Sus"])
def test_a_started_defender_who_cannot_play_is_said_and_nothing_else_moves(
    league: FakeSleeperAPI, monkeypatch: pytest.MonkeyPatch, status: str
) -> None:
    _sleeper_says(monkeypatch, None)
    without = _week(league, BEFORE)
    _sleeper_says(monkeypatch, [_row("9001", injury_status=status), _row("9002")])
    body = _week(league, BEFORE)
    assert _out(body) == [("LB", "9001", status)]
    assert not body["fine"]
    assert [body[k] for k in NUMBERS] == [without[k] for k in NUMBERS]
    seat = _seat(league, BEFORE, "9001")
    assert (seat["position"], seat["team"], seat["injury"]) == ("LB", "MIN", status)
    assert seat["name"] == "Andrew Backer9001"
    assert "kickoff" in seat  # when he plays
    assert "scored" not in seat  # and not rated yet


def test_questionable_is_only_his_tag(
    league: FakeSleeperAPI, monkeypatch: pytest.MonkeyPatch
) -> None:
    _sleeper_says(monkeypatch, [_row("9001", injury_status="Questionable"), _row("9002")])
    body = _week(league, BEFORE)
    assert _out(body) == []
    assert _seat(league, BEFORE, "9001")["injury"] == "Questionable"


def test_a_bye_is_said(league: FakeSleeperAPI, monkeypatch: pytest.MonkeyPatch) -> None:
    async def byes(lines: object, season: str) -> dict[str, int]:
        return {"MIN": 9}

    monkeypatch.setattr("ontheclock.waivers.service._byes", byes)
    _sleeper_says(monkeypatch, [_row("9001")])
    body = _week(league, BEFORE)
    assert _out(body) == [("LB", "9001", "on a bye")]
    # The page's locked-drop line goes by this, for him as for anyone (#3006).
    assert [h.get("onBye", False) for h in body["holes"] if h["player"] is not None] == [True]


def test_a_zero_counts_only_once_his_game_has_begun(
    league: FakeSleeperAPI, monkeypatch: pytest.MonkeyPatch
) -> None:
    _sleeper_says(monkeypatch, [_row("9001", injury_status="Out"), _row("9002")])
    playing = _week(league, THURSDAY + timedelta(hours=1), {"q1": 8.0})
    seat = _seat(league, THURSDAY + timedelta(hours=1), "9002", q1=8.0)
    assert (seat["scored"], seat.get("finished", False)) == (0.0, False)
    assert _out(playing) == []  # his game is on: nothing can be changed
    over = _week(league, MONDAY, {"q1": 8.0})
    assert _seat(league, MONDAY, "9002", q1=8.0)["finished"] is True
    assert over["live"]["points"] == playing["live"]["points"] == 8.0


def test_a_failed_read_leaves_the_pages_as_they_were(
    league: FakeSleeperAPI, monkeypatch: pytest.MonkeyPatch
) -> None:
    _sleeper_says(monkeypatch, None)
    body = _week(league, BEFORE)
    assert _out(body) == []
    assert _seat(league, BEFORE, "9001").get("position") is None


def test_a_league_without_defender_spots_asks_nothing_new(
    league: FakeSleeperAPI, monkeypatch: pytest.MonkeyPatch
) -> None:
    asked = _sleeper_says(monkeypatch, [_row("9001")])
    league.responses[f"/league/{LEAGUE}/matchups/9"] = _matchups(MINE[:4], THEIRS[:4])
    with _api() as api:
        assert api.get(f"{ROUTE}/lineup", params={"user": "me_user"}).status_code == 200
    assert asked == []


def test_only_names_club_position_and_status_are_kept() -> None:
    [(player_id, found)] = defenders_in([_row("9001", injury_status="")], {"MIN": 6}).items()
    assert player_id == "9001"
    assert (found.name, found.position, found.team, found.injury, found.bye_week) == (
        "Andrew Backer9001", "LB", "MIN", None, 6
    )  # fmt: skip


@pytest.mark.parametrize(
    ("now", "said"),
    [
        (BEFORE, UNRATED_NOTE),
        (THURSDAY + timedelta(hours=1), UNRATED_PLAYING_NOTE),
        (MONDAY, UNRATED_PLAYING_NOTE),
    ],
)
def test_the_note_holds_before_and_during_the_games(
    league: FakeSleeperAPI, monkeypatch: pytest.MonkeyPatch, now: datetime, said: str
) -> None:
    _sleeper_says(monkeypatch, [_row("9001")])
    notes = _week(league, now, {"q1": 8.0} if now > BEFORE else None)["notes"]
    assert [n for n in notes if "defensive players" in n] == [said]


def test_a_week_with_no_defenders_to_read_starts_no_rest() -> None:
    service = WaiverService.__new__(WaiverService)
    assert asyncio.run(service.defenders("2026", 19)) == {}
