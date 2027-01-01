"""A trade checked without a league (issue #2143)."""

from __future__ import annotations

from dataclasses import replace
from typing import Any

import pytest

from ontheclock.domain.enums import Position
from ontheclock.trades.analysis import TradeError, analyze_trade, shown
from ontheclock.trades.no_league import Asked, Read, Spots, check_trade, rostered
from ontheclock.trades.points import PlayerPoints
from ontheclock.trades.sleeper import sleeper_league
from ontheclock.waivers.live import LivePlayer
from tests.conftest import FakeSleeperAPI
from tests.unit.test_trades_api import _api, league

__all__ = ["league"]  # the Sleeper fixture, used by name

URL = "/api/v1/trade-check"


def _player(pid: str, position: Position, points: float) -> LivePlayer:
    return LivePlayer(pid, f"P {pid}", position, "KC", None, points, points, True)


def _players(per_position: int = 90) -> dict[str, LivePlayer]:
    """Every position best first: ``rb0`` scores most, each after him a little less."""
    made = {}
    for position in (Position.QB, Position.RB, Position.WR, Position.TE, Position.K, Position.DEF):
        for n in range(per_position):
            pid = f"{position.value.lower()}{n}"
            made[pid] = _player(pid, position, 20 - n * 0.2)
    return made


def _read(**more: Any) -> Read:
    return Read(9, {**_players(), **more}, None, None)


def _check(give: str, get: str, teams: int = 12, spots: Spots | None = None, team: str = "") -> Any:
    asked = Asked(
        teams, spots or Spots(), tuple(give.split()), tuple(get.split()), tuple(team.split())
    )
    return check_trade(asked, _read())


def test_one_for_one_and_both_directions() -> None:
    better = _check("rb10", "rb2")
    assert better.change > 0
    assert better.weeks_counted == 6
    assert _check("rb2", "rb10").change == pytest.approx(-better.change)


def test_the_free_spot_of_a_two_for_one_is_a_free_player() -> None:
    # Two players no better than a free one are worth nothing more than the empty spot.
    pair = _check("rb80 rb81", "rb5")
    assert pair.worth["rb80"] == pair.worth["rb81"] == 0
    assert pair.change == pytest.approx(pair.worth["rb5"])
    # Two good ones for one as good as either is a loss.
    assert _check("rb5 rb6", "rb4").change < 0


def test_five_for_five() -> None:
    found = _check("rb0 rb1 wr0 wr1 te0", "rb10 rb11 wr10 wr11 te10")
    assert found.change < 0
    assert len(found.worth) == 10


@pytest.mark.parametrize(
    ("give", "get", "words"),
    [
        ("rb1", "rb1", "twice"),
        ("rb1 rb1", "rb2", "twice"),
        ("rb1", "nobody", "no numbers"),
        ("", "rb1", "each side"),
    ],
)
def test_what_cannot_be_checked(give: str, get: str, words: str) -> None:
    with pytest.raises(TradeError, match=words):
        _check(give, get)


def test_a_defender_is_refused() -> None:
    read = _read(lb=_player("lb", Position.LB, 9))
    with pytest.raises(TradeError, match="Dynasty"):
        check_trade(Asked(12, Spots(), ("lb",), ("rb1",)), read)


def test_the_size_and_spots_of_the_league_matter() -> None:
    assert _check("rb40", "rb2", teams=8).change != _check("rb40", "rb2", teams=14).change
    # With a second quarterback spot the free quarterback is far worse.
    one = _check("rb20", "qb12")
    two = _check("rb20", "qb12", spots=Spots(superflex=1))
    assert two.worth["qb12"] > one.worth["qb12"]


def _bare(players: dict[str, LivePlayer]) -> Any:
    """A league as Trades holds one, with no rosters yet."""
    rosters: list[dict[str, Any]] = [
        {"roster_id": n, "owner_id": str(n), "players": []} for n in (1, 2)
    ]
    made = sleeper_league(
        league={"roster_positions": ["QB"]},
        rosters=rosters,
        users=[],
        week=9,
        players=players,
        projections_at=None,
        user_id=None,
    )
    return replace(made, regular_weeks=14, playoff_weeks=3)


def test_who_counts_as_taken_is_as_many_as_real_leagues_free_level_needs() -> None:
    points = PlayerPoints(_bare(_players()))
    taken = rostered(points, 12, Spots())
    counts = {
        position: sum(points.league.players[p].position == position for p in taken)
        for position in (Position.QB, Position.RB, Position.WR, Position.TE, Position.K)
    }
    assert counts == {
        Position.QB: 18,
        Position.RB: 39,
        Position.WR: 47,
        Position.TE: 21,
        Position.K: 12,
    }
    assert "rb0" in taken
    assert "rb89" not in taken


def test_with_your_team_it_is_the_trades_tab_answer_for_the_same_league() -> None:
    players, spots = _players(), Spots()
    team = "qb3 rb3 rb4 wr3 wr4 te3 k3 def3"
    mine = (*team.split(), "rb40")
    base = _bare(players)
    taken = rostered(PlayerPoints(base), 12, spots) | {*mine, "rb2"}
    same = replace(
        base,
        seats=spots.seats,
        roster_cap=spots.cap,
        free=frozenset(players) - taken,
        teams=(replace(base.teams[0], players=mine), replace(base.teams[1], players=("rb2",))),
    )
    tab = analyze_trade(same, "1", "2", ["rb40"], ["rb2"]).sides[0]
    found = _check("rb40", "rb2", team=team)
    assert found.with_team
    assert found.change == pytest.approx(shown(tab.value))


def test_the_route_answers_and_refuses(league: FakeSleeperAPI) -> None:
    with _api() as api:
        body = api.post(URL, json={"give": ["w1"], "get": ["r2"], "teams": 4})
        assert body.status_code == 200, body.text
        out = body.json()
        assert (out["week"], out["weeksCounted"], out["withTeam"]) == (9, 6, False)
        assert out["change"] > 0
        assert out["get"][0]["name"] == "P r2"
        bonus = api.post(
            URL,
            json={"give": ["w1"], "get": ["r2"], "team": ["q1", "r1"], "scoring": "std"},
        ).json()
        assert bonus["withTeam"] is True
        unknown = api.post(URL, json={"give": ["w1"], "get": ["zz"]})
        assert (unknown.status_code, "no numbers" in unknown.text) == (422, True)
        six = api.post(URL, json={"give": ["a", "b", "c", "d", "e", "f"], "get": ["w1"]})
        assert six.status_code == 422


def test_the_route_is_closed_outside_the_season(league: FakeSleeperAPI) -> None:
    for state, words in (
        ({"season": "2026", "season_type": "pre", "week": 1}, "opens with week 1"),
        ({"season": "2027", "season_type": "off", "week": 0}, "opens with week 1"),
        ({"season": "2026", "season_type": "regular", "week": 18}, "season is over"),
        ({"season": "2026", "season_type": "post", "week": 1}, "season is over"),
    ):
        league.responses["/state/nfl"] = state
        with _api() as api:
            found = api.post(URL, json={"give": ["w1"], "get": ["r2"]})
        assert found.status_code == 409
        assert words in found.json()["detail"]
