"""The title odds on the Lineup tab's numbers (issue #949, the lineup basis)."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import replace
from datetime import UTC, datetime, timedelta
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
from ontheclock.lineups.advice import advise, set_lineup_points
from ontheclock.lineups.league import LineupTeam, LineupWeek, Live
from ontheclock.lineups.live import side_chance
from ontheclock.lineups.odds import player_spread
from ontheclock.main import create_app
from ontheclock.playoffodds.bracket import Field, Game, title_odds, win_this_round
from ontheclock.playoffodds.lineup_basis import (
    HURT_SHARES,
    TeamLine,
    fill_all,
    hurt_share,
    lineup_forecast,
    team_line,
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


def test_filling_the_gaps_raises_every_teams_week() -> None:
    lines = {**LINES, 1: TeamLine(70.0, 90.0, (90.0, 90.0), ("no K set",))}
    filled = fill_all(lines)
    assert filled[1].this_week == 90.0
    assert filled[2].this_week == lines[2].this_week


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

    async def read(league_id: str) -> tuple[int, Mapping[int, TeamLine], str | None]:
        assert league_id == LEAGUE
        gap = TeamLine(100.0, 130.0, (130.0, 130.0), ("no K set",))
        return (
            4,
            {
                1: TeamLine(90.0, 90.0, (90.0, 90.0)),
                2: TeamLine(100.0, 100.0, (100.0, 100.0)),
                3: TeamLine(110.0, 110.0, (110.0, 110.0)),
                4: gap,
            },
            None,
        )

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
    # with a gap anywhere, every team's chance if every gap is filled is given
    assert got[3].title_if_filled is not None
    assert got[3].title_if_filled < got[3].title
    assert four.projected == 100.0  # the set lineup this week


async def test_a_failed_lineup_read_falls_back_to_points_so_far(
    fake_sleeper: FakeSleeperAPI, sleeper_client: Any
) -> None:
    _league(fake_sleeper, week=4, bracket=_bracket((None, None)))

    async def read(league_id: str) -> tuple[int, Mapping[int, TeamLine], str | None]:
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

    async def read(league_id: str) -> tuple[int, Mapping[int, TeamLine], str | None]:
        return 9, {1: TeamLine(1.0, 1.0, (1.0,))}, None

    got = await _service(fake_sleeper, sleeper_client, read)
    assert got["report"].basis == "points"
    assert "another week" in got["report"].note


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


def test_a_healthy_man_the_site_expects_to_score_nothing_is_not_counted_at_his_season_rate() -> (
    None
):
    players = [pl("q", QB, 20.0, 20.0), pl("rb", RB, 0.0, 15.0), pl("rb2", RB, 4.0, 4.0)]
    line = team_line(week(players, ["q", "rb2"]))
    assert line.later[0] == pytest.approx(24.0)  # not 35: his number this week is 0


def test_a_man_ruled_out_still_counts_by_his_season_rate_and_a_share() -> None:
    players = [pl("q", QB, 20.0, 20.0), pl("star", RB, 0.0, 15.0, "Out")]
    assert team_line(week(players, ["q", "star"])).later[0] == pytest.approx(20.0 + 15.0 * 0.33)


def test_a_man_on_reserve_is_looked_at_for_a_later_week() -> None:
    players = [pl("q", QB, 20.0, 20.0), pl("ir", RB, 0.0, 30.0, "IR")]
    w = week(players, ["q"])
    w = LineupWeek(**{**w.__dict__, "mine": LineupTeam("1", "Me", ("q",), ("q",), True, ("ir",))})
    assert team_line(w, 6).later[5] == pytest.approx(20.0 + 30.0 * hurt_share(players[1], 6))


def test_one_bench_man_fills_one_gap_and_a_filler_of_nothing_fills_none() -> None:
    two_back = LineupWeek(
        week=4,
        seats=(RosterSlot.RB, RosterSlot.RB),
        players={
            p.player_id: p
            for p in [
                pl("a", RB, 0.0, 9.0, "Out"),
                pl("b", RB, 0.0, 9.0, "Out"),
                pl("c", RB, 7.0, 7.0),
                pl("z", RB, 0.0, 0.0),
            ]
        },
        mine=LineupTeam("1", "Me", ("a", "b", "c", "z"), ("a", "b"), in_slot_order=True),
        opponent=None,
    )
    points = set_lineup_points(two_back)
    assert len(points.holes) == 2
    assert points.mean == 0.0
    assert points.filled == pytest.approx(7.0)  # c fills one seat; z (0 points) fills none


# ------------------------------------------------------------ games in progress


def _live_week(scored: dict[str, float], started: set[str], share: dict[str, float]) -> LineupWeek:
    players = [pl("q", QB, 20.0, 20.0), pl("rb", RB, 15.0, 15.0)]
    base = week(players, ["q", "rb"])
    return LineupWeek(
        **{
            **base.__dict__,
            "scored": scored,
            "live": Live(started=frozenset(started), share=share, points=scored, scores=True),
        }
    )


def test_a_week_not_started_has_each_players_own_spread_to_play() -> None:
    side = set_lineup_points(week(STAR, ["q", "sub"])).side
    assert (side.points, side.scores) == (0.0, False)
    whole = player_spread(QB, 20.0).variance + player_spread(RB, 5.0).variance
    assert side.total().variance == pytest.approx(whole)


def test_a_week_half_played_counts_its_points_and_half_the_variance() -> None:
    now = set_lineup_points(_live_week({"q": 10.0, "rb": 7.0}, {"q", "rb"}, {"q": 0.5, "rb": 0.5}))
    whole = player_spread(QB, 20.0).variance + player_spread(RB, 15.0).variance
    assert now.side.points == 17.0
    assert now.side.total().variance == pytest.approx(whole / 2)
    assert now.mean == pytest.approx(17.0 + 0.5 * 20.0 + 0.5 * 15.0)


def test_a_week_all_played_is_its_points_and_no_variance() -> None:
    done = set_lineup_points(
        _live_week({"q": 31.0, "rb": 24.0}, {"q", "rb"}, {"q": 0.0, "rb": 0.0})
    )
    assert done.side.total().variance == 0.0
    assert done.mean == pytest.approx(55.0)


def test_a_starter_who_scored_and_then_left_hurt_is_no_gap() -> None:
    players = [pl("q", QB, 20.0, 20.0), pl("star", RB, 0.0, 15.0, "Out"), pl("sub", RB, 5.0, 5.0)]
    base = week(players, ["q", "star"])
    scored = {"q": 31.0, "star": 24.0}
    live = LineupWeek(
        **{
            **base.__dict__,
            "scored": scored,
            "live": Live(
                started=frozenset({"q", "star"}),
                share={"q": 0.0, "star": 0.0},
                points=scored,
                scores=True,
            ),
        }
    )
    got = set_lineup_points(live)
    assert got.holes == ()
    assert got.mean == pytest.approx(55.0)
    assert got.side.total().variance == 0.0


def _pair(live: bool, few: bool) -> tuple[LineupWeek, LineupWeek]:
    """One game from each side: six starters a side, or two."""
    per_side = 2 if few else 6
    seats = (RosterSlot.QB, *(RosterSlot.RB,) * (per_side - 1))
    names = {t: [f"{t}{i}" for i in range(per_side)] for t in "ab"}
    players = {
        p: pl(p, RB if i else QB, 18.0 - i - 2.0 * (t == "b"), 12.0)
        for t, ids in names.items()
        for i, p in enumerate(ids)
    }
    scored = {names["a"][0]: 9.0, names["b"][0]: 25.0}
    now = None
    if live:
        now = Live(
            started=frozenset(scored), share=dict.fromkeys(scored, 0.4), points=scored, scores=True
        )
    a, b = (
        LineupTeam(t, t, tuple(ids), tuple(ids), in_slot_order=True) for t, ids in names.items()
    )
    first = LineupWeek(
        week=4,
        seats=seats,
        players=players,
        mine=a,
        opponent=b,
        live=now,
        scored=scored if live else None,
    )
    return first, replace(first, mine=b, opponent=a)


FINAL = Field((Game(1, 2),), 1, 2, {1: 0, 2: 1}, week_counts=(1, 1))


@pytest.mark.parametrize("live", [False, True])
@pytest.mark.parametrize("few", [False, True])
def test_the_round_being_played_has_the_lineup_tabs_chance(live: bool, few: bool) -> None:
    """Issue #1952: the two pages gave one game two chances (12% and 33%)."""
    mine, theirs = _pair(live, few)
    fmt = SeasonFormat(regular_weeks=2, playoff_teams=4, round_weeks=(1, 1))
    g = _games()
    g = replace(g, opponent=g.opponent[:2], fmt=fmt)
    lines = {1: team_line(mine), 2: team_line(theirs)}
    forecast = lineup_forecast(g, [1, 2, 3, 4], FINAL, 3, lines)
    this = win_this_round(FINAL, forecast)
    tab, other = advise(mine).odds_set, advise(theirs).odds_set
    assert tab is not None
    assert 0.05 < tab < 0.95
    assert this[1][1] == pytest.approx(tab, abs=1e-6)
    assert this[2][1] == pytest.approx(other, abs=1e-6)
    # in a final, the title is the same event
    assert title_odds(FINAL, forecast)[1] == pytest.approx(tab, abs=1e-6)


def test_a_two_week_round_adds_the_week_played_to_the_lineup_tabs_chance() -> None:
    mine, theirs = _pair(True, True)
    fmt = SeasonFormat(regular_weeks=2, playoff_teams=2, round_weeks=(2,))
    g = _games()
    g.points[:2, 2] = [110.0, 90.0]
    g = replace(g, opponent=g.opponent[:2], fmt=fmt)
    final = Field((Game(1, 2),), 0, 1, {1: 0, 2: 1}, week_counts=(2,))
    sides = team_line(mine), team_line(theirs)
    lines = dict(zip((1, 2), sides, strict=True))
    first, second = sides[0].side, sides[1].side
    assert first is not None
    assert second is not None
    second_week = lineup_forecast(g, [1, 2, 3, 4], final, 3, lines)
    expected = side_chance(replace(first, points=first.points + 20.0), second)
    assert win_this_round(final, second_week)[1][1] == pytest.approx(expected)
    # In its first week the round has a week more to play: two bell curves.
    opening = lineup_forecast(g, [1, 2, 3, 4], final, 2, lines)
    assert opening.beats(1, 2, 0) is None
    usual = (0.22 * float(g.points[:, :2].mean())) ** 2
    assert opening(1, 0)[1] == pytest.approx(first.total().variance + usual)


def test_a_later_round_and_a_team_without_a_lineup_keep_the_leagues_spread() -> None:
    mine, theirs = _pair(False, False)
    g = _games()
    field = Field((Game(1, 2), Game(3, 4)), 0, 2, {1: 0, 2: 1, 3: 2, 4: 3}, week_counts=(1, 2))
    lines = {**LINES, 1: team_line(mine), 2: team_line(theirs)}
    forecast = lineup_forecast(g, [1, 2, 3, 4], field, 3, lines)
    assert forecast.beats(1, 2, 0) is not None
    assert forecast.beats(1, 3, 0) is None  # team 3's players aren't known
    assert forecast.beats(1, 2, 1) is None
    assert forecast(1, 1)[1] == pytest.approx(2 * (0.22 * 105.0) ** 2)


def test_a_filled_gap_counts_with_the_bench_mans_spread() -> None:
    line = team_line(week(STAR, ["q", "star"]))
    filled = fill_all({1: line})[1]
    assert line.side is not None
    assert filled.side is not None
    assert filled.side.total().mean == pytest.approx(filled.this_week)
    more = filled.side.total().variance - line.side.total().variance
    assert more == pytest.approx(player_spread(RB, 5.0).variance)


async def test_scores_that_could_not_be_read_say_the_chances_are_from_before_kickoff(
    fake_sleeper: FakeSleeperAPI, sleeper_client: Any
) -> None:
    _league(fake_sleeper, week=4, bracket=_bracket((None, None)))

    async def read(league_id: str) -> tuple[int, Mapping[int, TeamLine], str | None]:
        return (
            4,
            LINES,
            "Some games' scores could not be read: the chances are from before kickoff.",
        )

    got = await _service(fake_sleeper, sleeper_client, read)
    assert "before kickoff" in got["report"].note
    assert got["report"].basis == "lineup"


async def test_the_lineups_are_read_again_after_two_minutes_in_the_playoffs(
    fake_sleeper: FakeSleeperAPI, sleeper_client: Any
) -> None:
    _league(fake_sleeper, week=4, bracket=_bracket((None, None)))
    calls: list[int] = []
    clock = [0.0]

    async def read(league_id: str) -> tuple[int, Mapping[int, TeamLine], str | None]:
        calls.append(1)
        return 4, LINES, None

    service = OddsService(sleeper_client, lines=read, monotonic=lambda: clock[0])
    await service.report(LEAGUE, None)
    clock[0] = 100.0
    await service.report(LEAGUE, None)
    assert len(calls) == 1
    clock[0] = 130.0
    await service.report(LEAGUE, None)
    assert len(calls) == 2


async def test_a_slow_lineup_read_is_given_up_on(
    fake_sleeper: FakeSleeperAPI, sleeper_client: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    import asyncio

    from ontheclock.playoffodds import service as odds_service

    monkeypatch.setattr(odds_service, "LINEUP_SECONDS", 0.05)
    _league(fake_sleeper, week=4, bracket=_bracket((None, None)))

    async def read(league_id: str) -> tuple[int, Mapping[int, TeamLine], str | None]:
        await asyncio.sleep(5)
        return 4, LINES, None

    got = await _service(fake_sleeper, sleeper_client, read)
    assert got["report"].basis == "points"
    assert "points so far" in got["report"].note


def test_a_team_with_only_a_co_owner_is_read_and_the_average_is_asked_for(
    league: FakeSleeperAPI, monkeypatch: pytest.MonkeyPatch
) -> None:
    rosters = league.responses[f"/league/{LEAGUE_9}/rosters"]
    rosters[1] = {**rosters[1], "owner_id": None, "co_owners": ["2"]}
    league.responses[f"/league/{LEAGUE_9}/matchups/9"] = []
    with TestClient(
        create_app(Settings(environment="test", api_requests_per_minute=100_000))
    ) as api:
        service = get_lineups(cast("Request", SimpleNamespace(app=api.app)))
        asked: list[Any] = []
        real = service._waivers.league_players

        async def spy(*args: Any, **kwargs: Any) -> Any:
            asked.append(kwargs)
            return await real(*args, **kwargs)

        monkeypatch.setattr(service._waivers, "league_players", spy)
        assert api.portal is not None
        weeks = api.portal.call(service.team_weeks, LEAGUE_9)
    assert sorted(weeks) == [1, 2]  # roster 2 has an owner, roster 1 only a co-owner
    assert asked[0]["average"] is True


# ------------------------------------------------- the reading the route does (live games)


def test_a_man_on_his_bye_this_week_still_counts_by_his_season_rate_later() -> None:
    players = [pl("q", QB, 20.0, 20.0), pl("star", RB, 0.0, 16.0, bye_week=4)]
    assert team_line(week(players, ["q", "star"])).later[0] == pytest.approx(36.0)


class _Services:
    """A lineup service with a week per team, and game lines, as ``_lines_of`` reads them."""

    def __init__(self, weeks: dict[int, LineupWeek], games: Any, boom: bool = False) -> None:
        self.weeks, self.games, self.boom = weeks, games, boom

    async def team_weeks(self, league_id: str) -> dict[int, LineupWeek]:
        return self.weeks

    async def week(self, season: int, week: int) -> Any:
        if self.boom:
            raise RuntimeError("no schedule")
        return self.games

    def now(self) -> Any:
        return NOW


NOW = datetime(2026, 12, 27, 23, 0, tzinfo=UTC)


def _played_week(scored: dict[str, float] | None) -> LineupWeek:
    players = [pl("q", QB, 20.0, 20.0), pl("star", RB, 0.0, 15.0, "Out")]
    base = week(players, ["q", "star"])
    return LineupWeek(**{**base.__dict__, "scored": scored, "season": 2026})


def _lines(weeks: dict[int, LineupWeek], games: Any, boom: bool = False) -> Any:
    from ontheclock.api.playoff_odds import _lines_of

    services = _Services(weeks, games, boom)
    return _lines_of(cast("Any", services), cast("Any", services))


def _over() -> Any:
    from ontheclock.waivers.matchup import Game as Lines
    from ontheclock.waivers.matchup import WeekLines

    return WeekLines({"KC": Lines(None, None, True, NOW - timedelta(hours=6), None)}, NOW)


async def test_a_game_that_is_over_counts_its_points_and_its_variance_is_gone() -> None:
    read = _lines({1: _played_week({"q": 31.0, "star": 24.0})}, _over())
    week_read, lines, note = await read(LEAGUE)
    assert week_read == 4
    assert lines[1].this_week == pytest.approx(55.0)
    assert lines[1].holes == ()
    assert lines[1].side is not None
    assert lines[1].side.total().variance == 0.0
    assert note is None


async def test_a_schedule_that_cannot_be_read_says_the_chances_are_from_before_kickoff() -> None:
    read = _lines({1: _played_week({"q": 31.0, "star": 24.0})}, None, boom=True)
    _, lines, note = await read(LEAGUE)
    assert lines[1].this_week == pytest.approx(20.0)  # nothing known of the games
    assert note is not None
    assert "before kickoff" in note


async def test_scores_that_are_not_there_say_the_chances_are_from_before_kickoff() -> None:
    _, _, note = await _lines({1: _played_week(None)}, _over())(LEAGUE)
    assert note is not None
    assert "before kickoff" in note


async def test_a_league_without_a_team_to_read_gives_nothing() -> None:
    assert await _lines({}, None)(LEAGUE) == (0, {}, None)


# --------------------------------------------------------------- the bracket's edges


def test_a_gap_only_in_a_team_that_is_out_gives_no_title_if_filled() -> None:
    from datetime import UTC as _UTC

    from ontheclock.playoffodds.title import bracket_report

    g = _games()
    report = bracket_report(
        g,
        [1, 2, 3, 4],
        3,
        start=1,
        now=datetime(2026, 12, 23, tzinfo=_UTC),
        holes={1: ("no K set",)},
        filled_of=lambda f: lineup_forecast(g, [1, 2, 3, 4], f, 3, fill_all(LINES)),
    )
    # every team of this four-team playoff is in the semifinals, so fill: team 1 is in
    assert any(t.title_if_filled is not None for t in report.teams)
    out_only = bracket_report(
        g,
        [1, 2, 3, 4],
        5,
        start=1,
        now=datetime(2026, 12, 23, tzinfo=_UTC),
        holes={1: ("no K set",)},  # team 1 lost the semifinal: it is out
        filled_of=lambda f: lineup_forecast(g, [1, 2, 3, 4], f, 5, fill_all(LINES)),
    )
    assert all(t.title_if_filled is None for t in out_only.teams)
    assert out_only.teams[0].state == "in"


async def test_a_finished_league_reads_no_lineups_and_has_no_note(
    fake_sleeper: FakeSleeperAPI, sleeper_client: Any
) -> None:
    _league(
        fake_sleeper,
        week=6,
        season_type="post",
        status="complete",
        bracket=_bracket((1, 3), final=3),
        semi_points={4: 1.0, 1: 2.0, 3: 3.0, 2: 1.0},
        final_points={1: 1.0, 3: 2.0},
    )
    reads: list[str] = []

    async def read(league_id: str) -> tuple[int, Mapping[int, TeamLine], str | None]:
        reads.append(league_id)
        return 9, {1: TeamLine(1.0, 1.0, (1.0,))}, None

    got = await _service(fake_sleeper, sleeper_client, read)
    assert got["report"].round == "done"
    assert got["report"].note is None
    assert reads == []
