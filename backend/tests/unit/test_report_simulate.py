"""Seasons played out week by week: lineups, injuries, byes and the odds they give."""

from __future__ import annotations

import time
from typing import cast

import numpy as np
import pytest

from ontheclock.backtest.season import SeasonFormat
from ontheclock.domain.enums import Position, RosterSlot
from ontheclock.domain.models import RosterRequirements
from ontheclock.report import simulate
from ontheclock.report.simulate import (
    MISSED,
    SEASON_WEEKS,
    SimPlayer,
    SimSettings,
    SimTeam,
    lineup_order,
    play_seasons,
)

QB, RB, WR, TE, K, DEF = (
    Position.QB,
    Position.RB,
    Position.WR,
    Position.TE,
    Position.K,
    Position.DEF,
)
S = RosterSlot
STANDARD = RosterRequirements.from_slot_list(
    [S.QB, S.RB, S.RB, S.WR, S.WR, S.TE, S.FLEX, S.K, S.DEF, *[S.BENCH] * 6]
)
NFL = ("KC", "BUF", "DAL", "PHI", "SF", "MIA", "DET", "GB", "LAR", "CIN", "BAL", "NYJ")
WIRE = {QB: 13.0, RB: 5.0, WR: 6.0, TE: 4.5, K: 7.0, DEF: 6.0}
QUICK = SimSettings(seasons=400, schedules=50)


def team(strength: float, index: int = 0) -> SimTeam:
    """A full roster whose every player is ``strength`` times a typical one."""
    shape = ((QB, 2, 300), (RB, 5, 220), (WR, 5, 230), (TE, 1, 160), (K, 1, 140), (DEF, 1, 120))
    players = [
        SimPlayer(
            f"{index}-{position}-{n}",
            position,
            base * (1 - 0.12 * n) * strength,
            nfl_team=NFL[(index + n) % len(NFL)],
        )
        for position, count, base in shape
        for n in range(count)
    ]
    return SimTeam(tuple(players))


def test_fixed_slots_are_filled_before_flex_slots_narrowest_first() -> None:
    roster = RosterRequirements.from_slot_list(
        [S.SUPER_FLEX, S.FLEX, S.QB, S.RB, S.RB, S.REC_FLEX, S.BENCH]
    )
    assert lineup_order(roster) == [S.QB, S.RB, S.RB, S.REC_FLEX, S.FLEX, S.SUPER_FLEX]


def test_the_missed_games_table_is_the_measured_one() -> None:
    assert len(MISSED) == 17  # 0 to 16 of a team's sixteen games
    assert sum(MISSED) == 344
    mean = sum(n * count for n, count in enumerate(MISSED)) / sum(MISSED)
    assert mean == pytest.approx(2.42, abs=0.01)


def test_a_player_rejects_numbers_that_are_not_a_season() -> None:
    with pytest.raises(ValueError, match="numbers"):
        SimPlayer("x", RB, float("nan"))
    with pytest.raises(ValueError, match="games"):
        SimPlayer("x", RB, 100.0, games=0.0)
    with pytest.raises(ValueError, match="games"):
        SimPlayer("x", RB, 100.0, games=18.0)
    assert SimPlayer("x", RB, -10.0).rate == 0.0
    # Points over fewer games: the rate is per game played.
    assert SimPlayer("x", RB, 100.0, games=10.0).rate == pytest.approx(10.0)
    assert SimPlayer("x", RB, 100.0, games=10.0).known_missed == 7


def test_settings_are_bounded() -> None:
    with pytest.raises(ValueError, match="seasons"):
        SimSettings(seasons=0)
    with pytest.raises(ValueError, match="seasons"):
        SimSettings(seasons=simulate.MAX_SEASONS + 1)
    with pytest.raises(ValueError, match="schedules"):
        SimSettings(schedules=0)


def test_a_defense_plays_every_week_but_its_bye_which_teammates_share() -> None:
    rng = np.random.default_rng(3)
    players = [
        SimPlayer("a", DEF, 100.0, nfl_team="KC"),
        SimPlayer("b", DEF, 100.0, nfl_team="KC"),
        SimPlayer("c", DEF, 100.0, nfl_team="BUF"),
    ]
    byes = simulate._byes([SimTeam(tuple(players))], 300, rng)
    free = simulate._availability(players, byes, 300, SEASON_WEEKS, rng)
    assert free.shape == (300, SEASON_WEEKS, 3)
    out = ~free
    assert (out.sum(axis=1) == 1).all()  # one bye, no injuries
    assert (out[:, :, 0] == out[:, :, 1]).all()  # the same team's bye
    weeks = np.argmax(out, axis=1)
    assert weeks.min() >= simulate.BYE_WEEKS[0]
    assert weeks.max() <= simulate.BYE_WEEKS[1]


def test_a_player_the_research_expects_to_miss_games_misses_at_least_those() -> None:
    rng = np.random.default_rng(5)
    player = SimPlayer("a", RB, 100.0, nfl_team="KC", games=10.0)
    byes = simulate._byes([SimTeam((player,))], 500, rng)
    free = simulate._availability([player], byes, 500, SEASON_WEEKS, rng)
    # Seven games out at least; a bye inside the block adds nothing.
    assert ((~free[:, :, 0]).sum(axis=1) >= 7).all()


def test_an_eighteen_week_season_can_lose_a_player_in_its_last_week() -> None:
    rng = np.random.default_rng(6)
    # Out 16 of 18 weeks: the block can start in weeks 1, 2 or 3, so it sometimes ends
    # in week 18 (and he plays the first two), never past it.
    player = SimPlayer("a", RB, 100.0, games=1.0)
    free = simulate._availability([player], {}, 300, 18, rng)
    assert free.shape == (300, 18, 1)
    assert (~free[:, 17, 0]).any()
    assert (free[:, 0, 0] & free[:, 1, 0]).any()
    assert ((~free[:, :, 0]).sum(axis=1) >= 16).all()


def test_injuries_take_out_as_many_games_as_measured() -> None:
    rng = np.random.default_rng(9)
    players = [SimPlayer(str(n), WR, 200.0, nfl_team="KC") for n in range(50)]
    byes = simulate._byes([SimTeam(tuple(players))], 400, rng)
    free = simulate._availability(players, byes, 400, SEASON_WEEKS, rng)
    missed = (~free).sum(axis=1) - 1  # the bye
    # A block may overlap the bye: slightly fewer than the table's 2.42 on average.
    assert 2.0 < missed.mean() < 2.5


def test_the_same_seed_gives_the_same_seasons() -> None:
    teams = [team(1.0, i) for i in range(4)]
    one = play_seasons(teams, STANDARD, WIRE, QUICK)
    two = play_seasons(teams, STANDARD, WIRE, QUICK)
    assert np.array_equal(one.points, two.points)
    assert np.array_equal(one.seed, two.seed)


def test_a_better_roster_wins_more_and_the_odds_add_up() -> None:
    teams = [team(1.0 + 0.05 * (5 - i), i) for i in range(12)]
    played = play_seasons(teams, STANDARD, WIRE, QUICK)
    assert played.fmt is not None
    assert (played.fmt.regular_weeks, played.fmt.playoff_teams) == (14, 6)
    win = played.win_rate.mean(axis=0)
    assert win.mean() == pytest.approx(0.5)
    assert list(np.argsort(-win)) == list(range(12))
    assert played.playoffs is not None
    assert played.titles is not None
    assert played.playoffs.sum() == pytest.approx(6.0)
    assert played.titles.sum() == pytest.approx(1.0)
    assert played.titles[0] > played.titles[-1]
    assert played.playoffs[0] > 0.8 > 0.2 > played.playoffs[-1]
    # Every season has every place once.
    assert (np.sort(played.seed, axis=1) == np.arange(12)).all()
    assert played.points.shape == (400, 12)


def test_even_teams_are_even() -> None:
    teams = [team(1.0, i) for i in range(10)]
    played = play_seasons(teams, STANDARD, WIRE, SimSettings(seasons=1_000))
    win = played.win_rate.mean(axis=0)
    assert np.abs(win - 0.5).max() < 0.03
    assert played.titles is not None
    assert np.abs(played.titles - 0.1).max() < 0.04


def test_a_league_too_small_for_playoffs_has_no_playoff_odds() -> None:
    played = play_seasons([team(1.0, i) for i in range(4)], STANDARD, WIRE, QUICK)
    assert played.fmt is None
    assert played.playoffs is None
    assert played.titles is None
    assert played.win_rate.shape == (400, 4)


def test_an_empty_roster_plays_waiver_pickups_and_a_thin_one_leans_on_them() -> None:
    empty = SimTeam(())
    played = play_seasons([empty, team(1.0, 1), team(1.0, 2), team(1.0, 3)], STANDARD, WIRE, QUICK)
    # Nine starters of waiver pickups, every week (four teams: no playoffs, so the
    # whole season is regular): about their rates added up.
    expected = WIRE[QB] + 2 * WIRE[RB] + 2 * WIRE[WR] + WIRE[TE] + WIRE[WR] + WIRE[K] + WIRE[DEF]
    assert played.points[:, 0].mean() == pytest.approx(expected * SEASON_WEEKS, rel=0.03)
    assert played.win_rate[:, 0].mean() < 0.1


def test_a_backup_fills_in_when_a_starter_is_out() -> None:
    # Two quarterbacks, one slot: a deep team scores more than one with only the starter.
    lone = SimTeam((SimPlayer("q1", QB, 340.0, nfl_team="KC"),))
    deep = SimTeam(
        (SimPlayer("q2", QB, 340.0, nfl_team="BUF"), SimPlayer("q3", QB, 300.0, nfl_team="DAL"))
    )
    roster = RosterRequirements.from_slot_list([S.QB, S.BENCH])
    played = play_seasons([lone, deep], roster, {QB: 10.0}, SimSettings(seasons=2_000))
    lone_points, deep_points = played.points.mean(axis=0)
    assert deep_points > lone_points


def test_a_waiver_pickup_starts_over_a_worse_rostered_player() -> None:
    weak = SimTeam((SimPlayer("k1", K, 17.0, nfl_team="KC"),))  # 1 point a game
    roster = RosterRequirements.from_slot_list([S.K])
    played = play_seasons([weak, SimTeam(())], roster, {K: 8.0}, QUICK)
    # Both field the waiver kicker every week.
    first, second = played.points.mean(axis=0)
    assert first == pytest.approx(second, rel=0.1)
    assert first == pytest.approx(8.0 * SEASON_WEEKS, rel=0.1)


def test_a_full_league_is_quick() -> None:
    teams = [team(1.0 + 0.01 * i, i) for i in range(16)]
    started = time.monotonic()
    play_seasons(teams, STANDARD, WIRE)
    assert time.monotonic() - started < 6.0  # about 1 s on a laptop, 2,000 seasons


def test_a_player_starts_in_one_slot_a_week() -> None:
    # One star back and nobody else for RB, RB and FLEX: the other two slots go to
    # waiver pickups, not to the same star three times.
    star = SimTeam((SimPlayer("r1", RB, 340.0, nfl_team="KC"),))
    roster = RosterRequirements.from_slot_list([S.RB, S.RB, S.FLEX])
    wire = {RB: 5.0, WR: 6.0}
    played = play_seasons([star, SimTeam(())], roster, wire, QUICK)
    star_points, empty_points = played.points.mean(axis=0)
    weeks = SEASON_WEEKS
    assert empty_points == pytest.approx((5.0 + 5.0 + 6.0) * weeks, rel=0.05)
    # At most the star plus two pickups (he misses some weeks, a pickup fills in).
    assert star_points < (20.0 + 5.0 + 6.0) * weeks * 1.05
    assert star_points > (5.0 + 5.0 + 6.0) * weeks


# ------------------------------------------------------------- a league's own season


@pytest.mark.parametrize(("teams", "playoff_teams"), [(12, 6), (10, 6), (8, 4)])
def test_a_league_whose_season_is_the_common_one_gets_the_very_same_seasons(
    teams: int, playoff_teams: int
) -> None:
    league = [team(1.0 + 0.03 * i, i) for i in range(teams)]
    common = play_seasons(league, STANDARD, WIRE, QUICK)
    own = play_seasons(
        league,
        STANDARD,
        WIRE,
        QUICK,
        fmt=SeasonFormat(regular_weeks=14, playoff_teams=playoff_teams),
    )
    assert common.fmt == own.fmt
    assert common.playoffs is not None
    assert common.titles is not None
    assert own.playoffs is not None
    assert own.titles is not None
    assert np.array_equal(common.points, own.points)
    assert np.array_equal(common.win_rate, own.win_rate)
    assert np.array_equal(common.seed, own.seed)
    assert np.array_equal(common.playoffs, own.playoffs)
    assert np.array_equal(common.titles, own.titles)


def test_a_short_season_is_still_played_over_seventeen_weeks(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # The common format of an eight-team league needs 16 weeks; 17 are played anyway, so
    # its random draws, and its odds, are what they were before leagues had their own.
    spans: list[int] = []
    real = simulate._team_weeks

    def spy(*args: object) -> object:
        spans.append(cast(int, args[5]))
        return real(*args)  # type: ignore[arg-type]

    monkeypatch.setattr(simulate, "_team_weeks", spy)
    league = [team(1.0, i) for i in range(8)]
    play_seasons(league, STANDARD, WIRE, QUICK)
    play_seasons(league, STANDARD, WIRE, QUICK, fmt=SeasonFormat(regular_weeks=12, playoff_teams=4))
    play_seasons(league, STANDARD, WIRE, QUICK, fmt=SeasonFormat(regular_weeks=15, playoff_teams=6))
    assert spans == [SEASON_WEEKS] * 16 + [18] * 8


def test_the_leagues_own_playoff_field_and_weeks_set_the_odds() -> None:
    league = [team(1.0 + 0.05 * (5 - i), i) for i in range(12)]
    common = play_seasons(league, STANDARD, WIRE, QUICK)
    four = play_seasons(league, STANDARD, WIRE, QUICK, fmt=SeasonFormat(13, 4))
    eight = play_seasons(league, STANDARD, WIRE, QUICK, fmt=SeasonFormat(13, 8))
    for played, field in ((four, 4), (eight, 8)):
        assert played.playoffs is not None
        assert played.titles is not None
        assert played.playoffs.sum() == pytest.approx(field)
        assert played.titles.sum() == pytest.approx(1.0)
    assert common.playoffs is not None
    assert four.playoffs is not None
    assert eight.playoffs is not None
    # The middle of the league makes a field of eight far more often than one of four.
    assert eight.playoffs[6] > common.playoffs[6] > four.playoffs[6]
    # Thirteen regular weeks: fewer points than fourteen.
    assert four.points.mean() == pytest.approx(common.points.mean() * 13 / 14, rel=0.02)


def test_a_season_into_week_eighteen_plays_eighteen_weeks() -> None:
    league = [team(1.0, i) for i in range(10)]
    common = play_seasons(league, STANDARD, WIRE, QUICK)
    fmt = SeasonFormat(regular_weeks=15, playoff_teams=6)
    long = play_seasons(league, STANDARD, WIRE, QUICK, fmt=fmt)
    assert long.fmt == fmt
    assert long.titles is not None
    assert long.titles.sum() == pytest.approx(1.0)
    assert long.points.mean() == pytest.approx(common.points.mean() * 15 / 14, rel=0.03)


def test_a_small_league_with_its_own_playoffs_gets_playoff_odds() -> None:
    league = [team(1.0 + 0.1 * (3 - i), i) for i in range(4)]
    played = play_seasons(league, STANDARD, WIRE, QUICK, fmt=SeasonFormat(14, 2))
    assert played.playoffs is not None
    assert played.titles is not None
    assert played.playoffs.sum() == pytest.approx(2.0)
    assert played.titles[0] > played.titles[-1]


def test_the_median_game_counts_toward_seeds_only() -> None:
    league = [team(1.0 + 0.02 * i, i) for i in range(12)]
    head = play_seasons(league, STANDARD, WIRE, QUICK, fmt=SeasonFormat(14, 6))
    median = play_seasons(league, STANDARD, WIRE, QUICK, fmt=SeasonFormat(14, 6, median_game=True))
    # The same weeks are played; only who makes the playoffs changes.
    assert np.array_equal(head.points, median.points)
    assert np.array_equal(head.win_rate, median.win_rate)
    assert not np.array_equal(head.seed, median.seed)
    assert median.playoffs is not None
    assert median.playoffs.sum() == pytest.approx(6.0)


def test_a_season_the_league_cannot_hold_is_refused() -> None:
    league = [team(1.0, i) for i in range(6)]
    with pytest.raises(ValueError, match="8 playoff teams in a league of 6"):
        play_seasons(league, STANDARD, WIRE, QUICK, fmt=SeasonFormat(14, 8))
    with pytest.raises(ValueError, match="past NFL week 18"):
        play_seasons(league, STANDARD, WIRE, QUICK, fmt=SeasonFormat(16, 6))


# ------------------------------------------------------------------------ divisions


def test_a_lone_divisions_team_always_makes_the_playoffs() -> None:
    league = [team(1.0 + 0.05 * (5 - i), i) for i in range(12)]
    divisions = (0,) * 11 + (1,)
    plain = play_seasons(league, STANDARD, WIRE, QUICK, fmt=SeasonFormat(14, 6))
    split = play_seasons(
        league, STANDARD, WIRE, QUICK, fmt=SeasonFormat(14, 6, divisions=divisions)
    )
    assert plain.playoffs is not None
    assert split.playoffs is not None
    # The worst team wins its division of one: in every season, seeded first or second.
    assert split.playoffs[11] == 1.0 > 0.2 > plain.playoffs[11]
    assert (split.seed[:, 11] <= 1).all()
    assert split.playoffs.sum() == pytest.approx(6.0)
    # The same weeks are played; only the seeds move.
    assert np.array_equal(plain.points, split.points)
    assert np.array_equal(plain.win_rate, split.win_rate)


def test_divisions_must_name_one_per_team() -> None:
    league = [team(1.0, i) for i in range(6)]
    with pytest.raises(ValueError, match="2 divisions given for 6 teams"):
        play_seasons(league, STANDARD, WIRE, QUICK, fmt=SeasonFormat(14, 4, divisions=(0, 1)))
