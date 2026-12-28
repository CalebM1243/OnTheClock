"""A hurt player's practice days on Who is hurt and in the player view (issue #2576)."""

from __future__ import annotations

from datetime import date, timedelta
from types import SimpleNamespace
from typing import Any

import pytest

from ontheclock.adapters.espn.players import SleeperIndex, SleeperPlayer
from ontheclock.api.practice_line import practice_line
from ontheclock.domain.enums import Position
from ontheclock.waivers.practice_days import Kept, Player, Report, Week, player_days
from tests.conftest import FakeSleeperAPI
from tests.swap_helpers import ROUTE
from tests.unit.test_api_hurt import league
from tests.unit.test_api_player_view import (
    ESPN,
    KICKOFF,
    NOW,
    USER,
    _api,
    _espn_body,
    _espn_player,
)

__all__ = ["league"]  # the made-up league, used by name

NONE = "Did Not Participate In Practice"
SOME = "Limited Participation in Practice"
# Published early in the morning, so each tells of the day before: Wednesday the 18th, then
# Thursday the 19th. ``NOW`` is Friday the 20th and the game is Sunday.
WED = "2026-11-19T07:01:00+00:00"
THU = "2026-11-20T07:01:00+00:00"
DAYS = [
    {"day": "2026-11-18", "mark": "none"},
    {"day": "2026-11-19", "mark": "limited"},
    {"day": "2026-11-20", "mark": "later"},
]


def _listed(name: str, team: str, position: str = "RB") -> Player:
    reports = (Report(WED, NONE, "Knee", ""), Report(THU, SOME, "Knee", ""))
    return Player(name, team, position, reports)


def _kept(*players: Player, week: int = 11) -> Any:
    held = Week((WED, THU), {str(n): p for n, p in enumerate(players)})
    return SimpleNamespace(kept=Kept(2026, "", {2026: {week: held}}))


class _Listed:
    """Sleeper's player list, as the app holds it."""

    def __init__(self, *players: SleeperPlayer) -> None:
        self.found = SleeperIndex(players)

    def positions(self) -> dict[str, SleeperPlayer]:
        return self.found.players

    async def index(self, *, again: bool = False) -> SleeperIndex:
        return self.found


def _sleeper(pid: str, name: str, team: str, espn: int | None = None) -> SleeperPlayer:
    return SleeperPlayer(pid, name, Position.RB, team, espn)


PEOPLE = (_sleeper("r2", "Rex Two", "KC", 1), _sleeper("theirs", "Theo Theirs", "BUF", 8))
REPORT = (_listed("Rex Two", "KC"), _listed("Theo Theirs", "BUF", "FB"))


def test_hurt_and_the_view_show_a_sleeper_players_days(league: FakeSleeperAPI) -> None:
    with _api() as api:
        state = api.app.state  # type: ignore[attr-defined]
        state.practice_days, state.sleeper_players = _kept(*REPORT), _Listed(*PEOPLE)
        hurt = api.get(f"{ROUTE}/hurt", params=USER).json()
        view = api.get(f"{ROUTE}/players/r2", params=USER).json()
    days = {p["playerId"]: p.get("practice") for p in hurt["players"]}
    assert days["r2"] == {"days": DAYS, "published": THU.replace("+00:00", "Z")}
    assert days["theirs"]["days"] == DAYS  # a fullback is a running back on the report
    assert days["out_free"] is None  # not on the report: no line
    assert view["practice"]["days"] == DAYS


def test_an_espn_league_matches_by_espns_id_only(league: FakeSleeperAPI) -> None:
    body = _espn_body(
        players=[_espn_player(1, 9, injuryStatus="OUT"), _espn_player(8, 20, injuryStatus="OUT")],
        opponentTeamId=2,
    )
    with _api() as api:
        state = api.app.state  # type: ignore[attr-defined]
        # Sleeper has no one for ESPN's 8.
        listed = _Listed(SleeperPlayer("s1", "Stranger B", Position.WR, "KC", 1))
        report = _kept(_listed("Stranger B", "KC", "WR"), _listed("Theo Theirs", "KC", "WR"))
        state.practice_days, state.sleeper_players = report, listed
        state.advice = SimpleNamespace(players=listed)
        assert api.post(f"{ESPN}/waivers", json=body).status_code == 200
        hurt = api.get(f"{ESPN}/hurt").json()
        view = api.get(f"{ESPN}/players/1").json()
    days = {p["playerId"]: p.get("practice") for p in hurt["players"]}
    assert days["1"]["days"] == DAYS
    assert days["8"] is None
    assert view["practice"]["days"] == DAYS


def _line(player: SleeperPlayer | None = PEOPLE[0], **change: Any) -> Any:
    app: Any = SimpleNamespace(state=SimpleNamespace(practice_days=_kept(*REPORT)))
    given: dict[str, Any] = {"season": 2026, "week": 11, "kickoff": KICKOFF, "injury": "Out"}
    return practice_line(app, player, now=NOW, **(given | change))


@pytest.mark.parametrize(
    "change",
    [
        {"injury": "IR"},
        {"injury": "PUP"},
        {"kickoff": NOW},  # his game has started
        {"kickoff": None},  # a bye
        {"season": None},
        {"week": 12},  # a second week: nothing read for it yet
    ],
)
def test_no_line(change: dict[str, Any]) -> None:
    assert _line() is not None
    assert _line(**change) is None


@pytest.mark.parametrize(
    ("ahead", "days"),
    [
        (timedelta(days=2), 18),  # Sunday: Wednesday to Friday
        (timedelta(days=3, hours=7), 19),  # Monday night: a day later
        (timedelta(hours=7), 17),  # a Friday: the three days before it
    ],
)
def test_the_days_follow_the_game(ahead: timedelta, days: int) -> None:
    found = _line(kickoff=NOW + ahead)
    assert found.days[0].day == date(2026, 11, days)


def test_two_who_could_be_him_are_nobody() -> None:
    week = Week((WED,), {"a": _listed("Rex Two", "KC"), "b": _listed("Rex Two", "KC")})
    today = date(2026, 11, 20)
    assert player_days(week, "Rex Two", "KC", "RB", KICKOFF, today) == ()
    one = Week((WED,), {"a": _listed("Rex Two", "KC")})
    assert player_days(one, "Rex Two", "DEN", "RB", KICKOFF, today) == ()
    assert player_days(one, "Rex Two", "KC", "WR", KICKOFF, today) == ()
    assert len(player_days(one, "Rex Two", "KC", "RB", KICKOFF, today)) == 3
