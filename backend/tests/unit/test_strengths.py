"""Team strength by position (issue #1984): the sums, the places and the two routes."""

from __future__ import annotations

import time
from collections.abc import Mapping
from dataclasses import dataclass, replace

import pytest
from fastapi.testclient import TestClient

from ontheclock.config import Settings
from ontheclock.domain.enums import Position, RosterSlot
from ontheclock.main import create_app
from ontheclock.trades.league import TradeLeague, TradeTeam
from ontheclock.trades.points import PlayerPoints
from ontheclock.trades.strengths import PositionStrength, Strengths, strengths
from ontheclock.waivers.live import LivePlayer
from ontheclock.waivers.replay import best_lineup
from tests.conftest import FakeSleeperAPI
from tests.trade_helpers import make_league, player
from tests.unit.test_trades_api import ROUTE, league  # noqa: F401  (the fixture)


@dataclass(frozen=True)
class Flat:
    """Every player scores his ``per_game`` number every week, and nothing on his bye."""

    players: Mapping[str, LivePlayer]

    def per_game(self, player_id: str, week: int) -> float:
        known = self.players.get(player_id)
        return 0.0 if known is None else known.per_game

    def expected(self, player_id: str, week: int) -> float:
        return self.outlook(player_id, week, week)

    def outlook(self, player_id: str, week: int, now: int) -> float:
        known = self.players.get(player_id)
        return 0.0 if known is None or known.bye_week == week else known.per_game


def flat(made: TradeLeague) -> TradeLeague:
    return replace(made, outlook=Flat(made.players))


def flat_league(*args: object, **kwargs: object) -> TradeLeague:
    return flat(make_league(*args, **kwargs))  # type: ignore[arg-type]


def of(found: Strengths, team: str) -> dict[Position, PositionStrength]:
    return next({p.position: p for p in t.positions} for t in found.teams if t.team_id == team)


def test_a_flex_starter_counts_under_his_own_position() -> None:
    # Lineup QB, RB, WR, FLEX. Team 1: q1 20, star 30, r1 14 (the flex), w1 13.
    found = strengths(flat_league())
    one = of(found, "1")
    assert one[Position.QB].points == 20.0
    assert one[Position.RB].points == 44.0
    assert one[Position.WR].points == 13.0
    # Team 2: q2 18, r2 12, w2 11, and the flex goes to the WR "spare" 9.
    two = of(found, "2")
    assert (two[Position.RB].points, two[Position.WR].points) == (12.0, 20.0)
    assert list(one) == [Position.QB, Position.RB, Position.WR]  # no TE, K or DEF rows
    assert (found.weeks, found.week) == (7, 8)


def test_a_teams_positions_add_up_to_its_best_lineups_points() -> None:
    league_ = flat_league()
    points = PlayerPoints(league_)
    positions = {p: known.position for p, known in league_.players.items() if known.position}
    for team in league_.teams:
        worth = {p: points.weekly(p)[0] for p in team.active}
        best = best_lineup(league_.seats, team.active, positions, worth)
        total = sum(p.points for p in of(strengths(league_), team.team_id).values())
        assert total == pytest.approx(sum(worth[p] for p in best), abs=0.2)


def test_places_run_from_the_most_and_equal_numbers_share_one() -> None:
    same = {"q3": player("q3", Position.QB, 20.0)}
    found = strengths(flat_league(extra=same))
    assert [of(found, t)[Position.QB].place for t in "1234"] == [1, 3, 1, 4]


def test_a_bye_week_lowers_that_position_for_the_average() -> None:
    away = player("q1", Position.QB, 20.0)
    found = strengths(flat_league(extra={"q1": replace(away, bye_week=9)}))
    assert of(found, "1")[Position.QB].points == pytest.approx(round(20.0 * 6 / 7, 1))


def test_an_empty_spot_adds_nothing() -> None:
    found = strengths(flat_league(rosters={"1": ("q1",), "2": ("q2", "w2")}))
    assert of(found, "1")[Position.WR].points == 0.0
    assert of(found, "1")[Position.WR].place == 2


def test_two_quarterbacks_and_no_kicker() -> None:
    seats = (RosterSlot.QB, RosterSlot.SUPER_FLEX, RosterSlot.K)
    found = strengths(flat_league(seats=seats, extra={"b": player("b", Position.QB, 19.0)},
                                  rosters={"1": ("q1", "b", "r1"), "2": ("q2",)}))  # fmt: skip
    assert of(found, "1")[Position.QB].points == 39.0
    assert Position.K not in of(found, "1")


def test_injured_reserve_does_not_count_and_an_empty_team_has_no_place() -> None:
    base = flat_league()
    first, _, third, fourth = base.teams
    teams = (
        replace(first, reserve=("star",)),
        TradeTeam("2", "Empty", ()),
        third,
        fourth,
    )
    found = strengths(replace(base, teams=teams))
    assert [t.team_id for t in found.teams] == ["1", "3", "4"]
    assert of(found, "1")[Position.RB].points == 20.0  # r1 and r5
    assert max(p.place for t in found.teams for p in t.positions) == 3


def test_twelve_teams_and_fourteen_weeks_are_quick() -> None:
    base = make_league(week=1)
    rosters: dict[str, tuple[str, ...]] = {}
    players = dict(base.players)
    positions = [Position.QB] * 2 + [Position.RB] * 6 + [Position.WR] * 6 + [Position.TE] * 2
    for t in range(12):
        ids = []
        for i, position in enumerate(positions):
            pid = f"p{t}_{i}"
            players[pid] = player(pid, position, 5.0 + (t + i) % 11)
            ids.append(pid)
        rosters[str(t + 1)] = tuple(ids)
    seats = (RosterSlot.QB, RosterSlot.RB, RosterSlot.RB, RosterSlot.WR, RosterSlot.WR,
             RosterSlot.TE, RosterSlot.FLEX, RosterSlot.SUPER_FLEX)  # fmt: skip
    big = replace(
        base,
        seats=seats,
        players=players,
        teams=tuple(TradeTeam(t, t, ids) for t, ids in rosters.items()),
    )
    start = time.perf_counter()
    found = strengths(big)
    taken = time.perf_counter() - start
    print(f"strengths, 12 teams and {found.weeks} weeks: {taken:.3f} s")
    assert (found.weeks, len(found.teams)) == (14, 12)
    assert taken < 3.0  # about 0.05 s; the room is for a loaded runner


@pytest.mark.usefixtures("league")
def test_the_sleeper_route_answers_every_team() -> None:
    with TestClient(create_app(Settings(environment="test"))) as client:
        answer = client.get(f"{ROUTE}/strengths")
    assert answer.status_code == 200, answer.text
    body = answer.json()
    assert (body["week"], body["weeks"]) == (9, 6)
    assert [t["team"] for t in body["teams"]] == [1, 2]
    one = {p["position"]: p for p in body["teams"][0]["positions"]}
    assert (one["RB"]["place"], one["WR"]["place"]) == (2, 1)
    assert one["QB"]["points"] > 0


def test_a_league_outside_the_season_has_no_answer(
    fake_sleeper: FakeSleeperAPI,
    request: pytest.FixtureRequest,
) -> None:
    request.getfixturevalue("league")
    fake_sleeper.responses["/state/nfl"] = {"season": "2027", "season_type": "pre", "week": 1}
    with TestClient(create_app(Settings(environment="test"))) as client:
        assert client.get(f"{ROUTE}/strengths").status_code == 409
