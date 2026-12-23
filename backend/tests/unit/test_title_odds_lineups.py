"""The title odds on the Lineup tab's numbers (issue #949, the lineup basis)."""

from __future__ import annotations

from collections.abc import Mapping
from types import SimpleNamespace
from typing import Any, cast

import numpy as np
import pytest
from fastapi import Request
from fastapi.testclient import TestClient

from ontheclock.api.lineup import get_lineups
from ontheclock.backtest.season import SeasonFormat
from ontheclock.config import Settings
from ontheclock.domain.enums import Position, RosterSlot
from ontheclock.lineups.advice import set_lineup_points
from ontheclock.lineups.league import LineupTeam, LineupWeek
from ontheclock.main import create_app
from ontheclock.playoffodds.bracket import Field, Game
from ontheclock.playoffodds.lineup_basis import (
    HURT_SHARES,
    TeamLine,
    hurt_share,
    lineup_forecast,
    team_line,
    with_filled,
)
from ontheclock.playoffodds.service import OddsService
from ontheclock.playoffodds.weekly import SeasonGames
from ontheclock.waivers.live import LivePlayer
from tests.conftest import FakeSleeperAPI
from tests.unit.test_title_odds_report import LEAGUE, _bracket, _league
from tests.unit.test_trades_api import LEAGUE as LEAGUE_9
from tests.unit.test_trades_api import ROUTE, league

__all__ = ["league"]  # the Sleeper fixture, used by name
QB, RB = Position.QB, Position.RB


def pl(
    pid: str, pos: Position, now: float, per_game: float, injury: str | None = None, **kw: Any
) -> LivePlayer:
    return LivePlayer(pid, pid, pos, "KC", injury, now, per_game, **kw)


def week(players: list[LivePlayer], set_to: list[str]) -> LineupWeek:
    return LineupWeek(
        week=4,
        seats=(RosterSlot.QB, RosterSlot.RB),
        players={p.player_id: p for p in players},
        mine=LineupTeam(
            "1", "Me", tuple(p.player_id for p in players), tuple(set_to), in_slot_order=True
        ),
        opponent=None,
    )


STAR = [pl("q", QB, 20.0, 20.0), pl("star", RB, 0.0, 15.0, "Out"), pl("sub", RB, 5.0, 5.0)]


@pytest.mark.parametrize(
    ("ahead", "share"), [(1, 0.33), (2, 0.20), (3, 0.12), (4, 0.12), (9, 0.12)]
)
def test_a_man_ruled_out_counts_for_a_share_of_a_healthy_number(ahead: int, share: float) -> None:
    assert HURT_SHARES == (0.33, 0.20, 0.12)
    assert hurt_share(pl("a", RB, 0.0, 15.0, "Out"), ahead) == share
    assert hurt_share(pl("a", RB, 0.0, 15.0, "Doubtful"), ahead) == share


def test_a_healthy_or_questionable_man_counts_fully_and_a_reserve_man_by_his_chance() -> None:
    assert hurt_share(pl("a", RB, 9.0, 9.0), 2) == 1.0
    assert hurt_share(pl("a", RB, 9.0, 9.0, "Questionable"), 1) == 1.0
    ir = pl("a", RB, 0.0, 9.0, "IR")
    assert hurt_share(ir, 1) == ir.return_chance(1)
    assert 0.0 < hurt_share(ir, 1) < hurt_share(ir, 6)


def test_a_star_out_this_week_costs_this_week_in_full_and_next_week_by_a_third() -> None:
    w = week(STAR, ["q", "star"])
    line = team_line(w)
    assert line.this_week == pytest.approx(20.0)  # the empty seat scores nothing
    assert line.filled == pytest.approx(25.0)  # the bench man fills it
    assert len(line.holes) == 1
    assert "star" in line.holes[0]
    # next week the star is worth 15 x 0.33 = 4.95, less than the man on the bench
    assert line.later[0] == pytest.approx(25.0)
    healthy = team_line(week([pl("q", QB, 20.0, 20.0), pl("star", RB, 15.0, 15.0)], ["q", "star"]))
    assert healthy.this_week == pytest.approx(35.0)
    assert healthy.later[0] == pytest.approx(35.0)


def test_a_bye_next_week_scores_nothing_and_a_man_on_reserve_can_come_back() -> None:
    players = [
        pl("q", QB, 20.0, 20.0, bye_week=5),
        pl("rb", RB, 10.0, 10.0),
        pl("ir", RB, 0.0, 30.0, "IR"),
    ]
    w = week(players, ["q", "rb"])
    line = team_line(w)
    assert line.this_week == pytest.approx(30.0)
    # next week (5) the quarterback is on his bye, and the man on reserve (7%) is worth
    # less than the healthy back
    assert line.later[0] == pytest.approx(10.0)
    assert line.later[1] == pytest.approx(20.0 + 10.0)  # week 6: the quarterback is back
    # six weeks on, the man on reserve has a 45% chance to play: worth more than the back
    far = team_line(w, 6)
    assert far.later[5] == pytest.approx(20.0 + 30.0 * hurt_share(players[2], 6))


def test_the_set_lineup_is_what_the_lineup_tab_counts() -> None:
    w = week(STAR, ["q", "sub"])
    assert set_lineup_points(w).mean == pytest.approx(25.0)
    assert team_line(w).this_week == pytest.approx(25.0)
    assert team_line(w).holes == ()


def _games() -> SeasonGames:
    fmt = SeasonFormat(regular_weeks=3, playoff_teams=4, round_weeks=(1, 2))
    base = np.array([90.0, 100.0, 110.0, 120.0])
    points = np.tile(base[:, None], (1, fmt.weeks))
    opponent = np.array([[1, 0, 3, 2], [2, 3, 0, 1], [3, 2, 1, 0]], dtype=np.int64)
    return SeasonGames(points, opponent, fmt)


LINES = {
    1: TeamLine(90.0, 90.0, (90.0, 90.0)),
    2: TeamLine(100.0, 100.0, (100.0, 100.0)),
    3: TeamLine(110.0, 110.0, (110.0, 110.0)),
    4: TeamLine(150.0, 150.0, (140.0, 130.0)),
}


def test_the_forecast_takes_this_week_from_the_set_lineup_and_later_ones_from_the_best() -> None:
    g = _games()
    field = Field((Game(4, 1), Game(3, 2)), 0, 2, {4: 0, 3: 1, 2: 2, 1: 3}, week_counts=(1, 2))
    forecast = lineup_forecast(g, [1, 2, 3, 4], field, 3, LINES)
    assert forecast(4, 0)[0] == 150.0  # the semifinal is this week: the set lineup
    assert forecast(4, 1)[0] == 140.0 + 130.0  # the final's two weeks: the best lineups
    assert forecast(3, 0)[1] == pytest.approx((0.22 * 105.0) ** 2)
    # a week played counts its points
    done = lineup_forecast(g, [1, 2, 3, 4], field, 4, LINES)
    assert done(4, 0)[0] == 120.0
    assert done(4, 0)[1] == 0.0


def test_a_team_without_a_line_is_on_its_points_so_far() -> None:
    g = _games()
    field = Field((Game(4, 1), Game(3, 2)), 0, 2, {4: 0, 3: 1, 2: 2, 1: 3}, week_counts=(1, 2))
    partial = {t: v for t, v in LINES.items() if t != 2}
    assert lineup_forecast(g, [1, 2, 3, 4], field, 3, partial)(2, 0)[0] == pytest.approx(
        100.0, abs=10.0
    )


def test_filling_a_gap_raises_only_that_team() -> None:
    lines = {**LINES, 1: TeamLine(70.0, 90.0, (90.0, 90.0), ("no K set",))}
    filled = with_filled(lines, 1)
    assert filled[1].this_week == 90.0
    assert filled[2] is lines[2]


# ----------------------------------------------------------- through the service


async def _service(fake: FakeSleeperAPI, client: Any, lines: Any) -> dict[Any, Any]:
    service = OddsService(client, lines=lines)
    report, _ = await service.report(LEAGUE, None)
    assert report.bracket is not None
    return {t.team: t for t in report.bracket.teams} | {"report": report.bracket}


async def test_a_playoff_walkthrough_on_the_lineup_basis(
    fake_sleeper: FakeSleeperAPI, sleeper_client: Any
) -> None:
    _league(fake_sleeper, week=4, bracket=_bracket((None, None)))

    async def read(league_id: str) -> tuple[int, Mapping[int, TeamLine]]:
        assert league_id == LEAGUE
        gap = TeamLine(100.0, 130.0, (130.0, 130.0), ("no K set",))
        return 4, {
            1: TeamLine(90.0, 90.0, (90.0, 90.0)),
            2: TeamLine(100.0, 100.0, (100.0, 100.0)),
            3: TeamLine(110.0, 110.0, (110.0, 110.0)),
            4: gap,
        }

    got = await _service(fake_sleeper, sleeper_client, read)
    bracket = got["report"]
    assert bracket.basis == "lineup"
    assert bracket.note is None
    assert sum(t.title for t in bracket.teams) == pytest.approx(1.0)
    four = got[4]
    assert four.holes == ("no K set",)
    assert four.title_if_filled is not None
    assert four.title_if_filled > four.title  # filling the gap helps
    assert got[3].holes == ()
    assert got[3].title_if_filled is None
    assert four.projected == 100.0  # the set lineup this week


async def test_a_failed_lineup_read_falls_back_to_points_so_far(
    fake_sleeper: FakeSleeperAPI, sleeper_client: Any
) -> None:
    _league(fake_sleeper, week=4, bracket=_bracket((None, None)))

    async def read(league_id: str) -> tuple[int, Mapping[int, TeamLine]]:
        raise RuntimeError("boom")

    got = await _service(fake_sleeper, sleeper_client, read)
    bracket = got["report"]
    assert bracket.basis == "points"
    assert bracket.note is not None
    assert "points so far" in bracket.note
    assert sum(t.title for t in bracket.teams) == pytest.approx(1.0)


async def test_lineups_read_for_another_week_are_not_used(
    fake_sleeper: FakeSleeperAPI, sleeper_client: Any
) -> None:
    _league(fake_sleeper, week=4, bracket=_bracket((None, None)))

    async def read(league_id: str) -> tuple[int, Mapping[int, TeamLine]]:
        return 9, {1: TeamLine(1.0, 1.0, (1.0,))}

    got = await _service(fake_sleeper, sleeper_client, read)
    assert got["report"].basis == "points"


def test_every_teams_projected_points_equal_the_lineup_tabs(league: FakeSleeperAPI) -> None:
    league.responses[f"/league/{LEAGUE_9}/matchups/9"] = [
        {"roster_id": 1, "matchup_id": 1, "starters": ["q1", "r1", "0", "0"]},
        {"roster_id": 2, "matchup_id": 1, "starters": ["q2", "r2", "w2", "0"]},
    ]
    league.responses["/user/them"] = {"user_id": "2", "username": "them"}
    with TestClient(
        create_app(Settings(environment="test", api_requests_per_minute=100_000))
    ) as api:
        tab = {
            user: api.get(f"{ROUTE}/lineup", params={"user": user}).json()["pointsSet"]
            for user in ("me_user", "them")
        }
        service = get_lineups(cast("Request", SimpleNamespace(app=api.app)))
        assert api.portal is not None
        weeks = api.portal.call(service.team_weeks, LEAGUE_9)
    assert sorted(weeks) == [1, 2]
    assert team_line(weeks[1]).this_week == pytest.approx(tab["me_user"])
    assert team_line(weeks[2]).this_week == pytest.approx(tab["them"])
