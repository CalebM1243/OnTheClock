"""The waiver backtest: fair knowledge, the season replay, baselines, report and CLI."""

from __future__ import annotations

import json
import random
from collections.abc import Sequence
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

import pytest

from ontheclock import cli
from ontheclock.adapters.sleeper.projections import STAT_ROWS
from ontheclock.backtest.scoring import league_scoring
from ontheclock.domain.enums import Position, RosterSlot
from ontheclock.inseason.seasons import LeagueSeason, TeamWeek, write_seasons
from ontheclock.sealed import is_sealed
from ontheclock.waivers.backtest import WaiverBacktestConfig, _ByLeague, run_waiver_backtest
from ontheclock.waivers.checks import leg_offset_check, scoring_check
from ontheclock.waivers.helper import Helper
from ontheclock.waivers.knowledge import (
    ACTIVE_BACK,
    ACTIVE_DRESSED_LAST,
    ACTIVE_PLAYED_LAST,
    MISSED_LAST,
    NO_GAME_YET,
    PLAYED_LAST,
    RB_SNAP_LATER,
    RECOVERY_PER_WEEK,
    Estimate,
    Knowledge,
    News,
    rb_snap_gain,
)
from ontheclock.waivers.replay import (
    EMPTY_SLOT,
    Claim,
    ReplayError,
    ReplayLeague,
    SeatView,
    real_season,
    replay,
    rival_points,
)
from ontheclock.waivers.stats import SeasonStats
from ontheclock.waivers.strategies import DoNothing, Late, SimpleRule, _Lagged, top_free
from tests.waiver_helpers import (
    DRAFT,
    WEEKS,
    base_points,
    claim,
    make_season,
    make_stats,
)


@dataclass(frozen=True)
class Scripted:
    """Makes the given claims in the given weeks."""

    plan: dict[int, tuple[Claim, ...]]
    name: str = "scripted"

    def claims(self, view: SeatView) -> Sequence[Claim]:
        return self.plan.get(view.week, ())


def _simple(*args: Any, **kwargs: Any) -> Knowledge:
    """The first estimate, which these tests pin exactly."""
    return Knowledge(*args, **{**kwargs, "estimate": Estimate.SIMPLE})


def _league(**kwargs: object) -> ReplayLeague:
    stats = make_stats()
    return ReplayLeague.build(make_season(stats, **kwargs), stats)  # type: ignore[arg-type]


# -------------------------------------------------------------------- knowledge


def test_estimates_blend_the_projection_with_games_already_played() -> None:
    stats = make_stats(preseason={"r1": 5.0})
    knowledge = _simple(stats, prior_games=4)
    assert knowledge.per_game("r1", 1) == 5.0
    assert knowledge.per_game("r1", 3) == pytest.approx((4 * 5 + 2 * 13) / 6)
    assert knowledge.per_game("w1", 3) == 11.0  # no projection: games only
    assert knowledge.per_game("w1", 1) == 0.0


def test_no_estimate_reads_this_week_or_later() -> None:
    """Changing week 3's and 4's results never changes what is known before week 3
    (in the results mode)."""
    plain = Knowledge(make_stats())
    changed = Knowledge(make_stats(missing={3: {"r1", "w1"}, 4: {"r1"}}))
    for player in ("r1", "w1", "q1"):
        for week in (1, 2, 3):
            assert plain.expected(player, week) == changed.expected(player, week)


def test_chance_to_play_by_news_mode() -> None:
    stats = make_stats(missing={2: {"r1"}, 3: {"w1"}})
    results = _simple(stats, news=News.RESULTS)
    assert results.plays("r1", 1) == NO_GAME_YET
    assert results.plays("r1", 3) == MISSED_LAST
    assert results.plays("w1", 3) == PLAYED_LAST  # his week-3 absence isn't known yet
    inactives = _simple(stats, news=News.INACTIVES)
    assert inactives.plays("w1", 3) == 0.0
    assert inactives.plays("r1", 3) == ACTIVE_BACK  # missed week 2, active again
    assert inactives.plays("w1", 2) == ACTIVE_PLAYED_LAST
    assert inactives.plays("r1", 1) == NO_GAME_YET


def test_inactives_mode_reads_the_active_list_not_who_got_snaps() -> None:
    """A back on the gameday active list who never saw the field counts as active:
    the inactive list is news before kickoff, the snaps are a result."""
    stats = make_stats(missing={3: {"w1"}})
    assert Knowledge(stats, news=News.INACTIVES).plays("w1", 3) == 0.0
    listed = replace(
        stats,
        active=tuple(
            week | {"w1"} if number == 3 else week
            for number, week in enumerate(stats.active, start=1)
        ),
    )
    assert listed.is_active("w1", 3)
    assert Knowledge(listed, news=News.INACTIVES).plays("w1", 3) == ACTIVE_PLAYED_LAST
    # Dressed in week 3 without playing: in week 4 he is a dressed backup.
    assert Knowledge(listed, news=News.INACTIVES).plays("w1", 4) == ACTIVE_DRESSED_LAST
    assert not listed.is_active("w1", 0)
    assert not listed.is_active("w1", stats.weeks + 1)


def test_inactives_mode_refuses_stats_without_active_lists() -> None:
    """Without ``gms_active`` the only stand-in is who played: the old leak."""
    stats = make_stats()
    assert stats.has_active_lists
    unlisted = replace(stats, active=())
    assert not unlisted.has_active_lists
    assert not unlisted.is_active("w1", 1)  # no fall back to who played
    with pytest.raises(ValueError, match="active list"):
        Knowledge(unlisted, news=News.INACTIVES)
    Knowledge(unlisted, news=News.RESULTS)  # results news never reads it
    one_missing = replace(stats, active=(frozenset(), *stats.active[1:]))
    assert not one_missing.has_active_lists
    with pytest.raises(ValueError, match="active list"):
        Knowledge(one_missing, news=News.INACTIVES)
    nobody_played = replace(
        stats,
        points=(stats.points[0], {}, *stats.points[2:]),
        active=(stats.active[0], frozenset(), *stats.active[2:]),
    )
    assert nobody_played.has_active_lists  # an empty week needs no list
    config = WaiverBacktestConfig(news=News.INACTIVES)
    seasons = [s for s in _seasons(4) if not is_sealed(_ByLeague(s.league_hash))]
    report = run_waiver_backtest(seasons, lambda _: unlisted, [Helper()], config)
    assert report.leagues == 0
    assert sum(n for why, n in report.skipped.items() if "active list" in why) == len(seasons)
    assert len(seasons) >= 2


def _changed(stats: SeasonStats, week: int, player: str, points: float | None) -> SeasonStats:
    """``stats`` with one player's points in ``week`` replaced (None: he did not play)."""
    weeks = list(stats.points)
    this = dict(weeks[week - 1])
    if points is None:
        this.pop(player, None)
    else:
        this[player] = points
    weeks[week - 1] = this
    return replace(stats, points=tuple(weeks))


def test_the_chance_to_play_follows_the_last_game_not_the_week_itself() -> None:
    """Deciding week 3 reads week 2 and never week 3's own result (the leak)."""
    played_then_out = replace(
        make_stats(missing={3: {"w1"}}),
        active=tuple(
            week | {"w1"} if number == 3 else week
            for number, week in enumerate(make_stats().active, start=1)
        ),
    )
    out_then_played = make_stats(missing={2: {"w1"}})
    for estimate in (Estimate.SIMPLE, Estimate.FORM):
        inactives = News.INACTIVES
        # Played week 2, active but unused in week 3: the week-2 result decides.
        assert Knowledge(played_then_out, inactives, estimate=estimate).plays("w1", 3) == (
            ACTIVE_PLAYED_LAST
        )
        # Missed week 2, played week 3: still "back from missing a game".
        assert Knowledge(out_then_played, inactives, estimate=estimate).plays("w1", 3) == (
            ACTIVE_BACK
        )
    results = Knowledge(make_stats(missing={3: {"w1"}}), estimate=Estimate.SIMPLE)
    assert results.plays("w1", 3) == PLAYED_LAST  # his week-3 absence isn't known yet
    results = Knowledge(out_then_played, estimate=Estimate.SIMPLE)
    assert results.plays("w1", 3) == MISSED_LAST  # his week-3 game isn't known yet


def test_no_points_estimate_reads_the_week_it_is_for() -> None:
    """Week W's own result moves nothing about week W's estimate (both estimates), and
    week 4's result does move the estimate for week 5 (the season's last week counts)."""
    base = make_stats()
    for estimate in (Estimate.SIMPLE, Estimate.FORM):
        before = Knowledge(base, estimate=estimate)
        for week in (2, 3, 4):
            other = Knowledge(_changed(base, week, "r5", 99.0), estimate=estimate)
            assert other.per_game("r5", week) == before.per_game("r5", week)
            assert other.expected("r5", week) == before.expected("r5", week)
            assert other.per_game("r5", week + 1) != before.per_game("r5", week + 1)
    # Missing the last week lowers next week's chance to play, and not week 4's own.
    left = Knowledge(_changed(base, 4, "r5", None), estimate=Estimate.SIMPLE)
    assert left.plays("r5", 4) == PLAYED_LAST
    assert left.plays("r5", WEEKS + 1) == 0.0  # past the season: no game


def test_a_snap_share_in_the_deciding_week_does_not_move_the_trend() -> None:
    stats = _with_snaps({"r5": [0.2, 0.2, 0.2, 0.95]})
    plain, usage = Knowledge(stats), Knowledge(stats, usage=1.0)
    assert usage.per_game("r5", 4) == plain.per_game("r5", 4)  # week 4's 0.95 is unseen
    assert usage.per_game("r5", 5) > plain.per_game("r5", 5)  # seen a week later
    # His last game's share counts but not twice: earlier is weeks before it only.
    stats = _with_snaps({"r5": [0.2, 0.2, 0.8, 0.2]})
    gain = rb_snap_gain(0.0)
    lift = Knowledge(stats, usage=1.0).per_game("r5", 4) - Knowledge(stats).per_game("r5", 4)
    assert lift == pytest.approx(gain * (0.8 - 0.2))


def test_outlook_bounds_and_the_deciding_week() -> None:
    stats = make_stats(missing={2: {"w1"}})
    knowledge = _simple(stats, News.RESULTS)
    # The deciding week itself is the plain estimate, not a later-week chance.
    assert knowledge.outlook("w1", 3, 3) == knowledge.expected("w1", 3)
    assert knowledge.expected("w1", 3) == pytest.approx(MISSED_LAST * knowledge.per_game("w1", 3))
    assert knowledge.outlook("w1", 2, 3) == knowledge.expected("w1", 3)  # earlier: same
    # A later week: he comes back step by step, capped at the usual chance.
    later = min(PLAYED_LAST, MISSED_LAST + RECOVERY_PER_WEEK)
    assert knowledge.outlook("w1", 4, 3) == pytest.approx(
        later * knowledge.per_game("w1", 3, later=True)
    )
    # With the snap trend on, the deciding week keeps the full next-game gain (not the
    # halved gain of later games).
    snaps = _with_snaps({"r5": [0.2, 0.2, 0.6]})
    trending = _simple(snaps, News.RESULTS, usage=1.0)
    assert trending.outlook("r5", 4, 4) == trending.expected("r5", 4)
    assert trending.outlook("r5", 4, 4) > trending.outlook("r5", 5, 4)
    # Bounds: the season's last week counts, week 0 and the week after the season don't.
    assert knowledge._chance_later("r1", WEEKS, 2) > 0.0
    assert knowledge._chance_later("r1", WEEKS + 1, 2) == 0.0
    assert knowledge._chance_later("r1", 0, 2) == 0.0
    assert knowledge.outlook("r1", WEEKS + 1, 2) == 0.0
    assert knowledge.outlook("r1", WEEKS, 2) > 0.0
    # Nothing from the deciding week on is read: week 3's result leaves week 4's outlook.
    for estimate in (Estimate.SIMPLE, Estimate.FORM):
        for news in (News.RESULTS, News.INACTIVES):
            a = Knowledge(stats, news, estimate=estimate)
            b = Knowledge(_changed(stats, 3, "r5", None), news, estimate=estimate)
            assert a.outlook("r5", 4, 3) == b.outlook("r5", 4, 3)


def test_no_game_no_points() -> None:
    stats = make_stats()
    bye = replace(
        stats, teams_playing=(*stats.teams_playing[:2], frozenset(), stats.teams_playing[3])
    )
    knowledge = _simple(bye)
    assert knowledge.expected("q1", 3) == 0.0
    assert knowledge.plays("q1", 4) == PLAYED_LAST  # looks back past the bye


def test_season_stats_keep_the_gameday_active_list() -> None:
    def row(pid: str, stats: dict[str, float]) -> dict[str, object]:
        return {"player_id": pid, "week": 1, "stats": stats,
                "player": {"position": "RB", "team": "KC"}}  # fmt: skip

    weekly = [STAT_ROWS.validate_python([
        row("starter", {"pts_std": 12, "gp": 1, "gms_active": 1}),
        row("dressed", {"gp": 0, "gms_active": 1}),  # active, never on the field
        row("out", {"gp": 0, "gms_active": 0}),
        {"player_id": "KC", "week": 1, "stats": {"pts_std": 7},  # no gms_active on defences
         "player": {"position": "DEF", "team": "KC"}},
        {"player_id": "BUF", "week": 1, "stats": {},  # a defence with no points: not active
         "player": {"position": "DEF", "team": "BUF"}},
    ])]  # fmt: skip
    stats = SeasonStats.build(weekly, [], league_scoring(0.0))
    assert stats.active == (frozenset({"starter", "dressed", "KC"}),)
    assert stats.is_active("KC", 1)
    assert not stats.is_active("BUF", 1)
    assert "dressed" not in stats.week_points(1)
    assert stats.is_active("dressed", 1)
    assert not stats.is_active("out", 1)


def test_a_defence_alone_does_not_make_a_week_listed() -> None:
    """Every week has a defence row but no ``gms_active`` anywhere: no real list, so the
    inactives guard must refuse (else every non-defence player reads as inactive)."""

    def rows(week: int) -> list[dict[str, object]]:
        return [
            {"player_id": "r1", "week": week, "stats": {"pts_std": 9, "gp": 1},
             "player": {"position": "RB", "team": "KC"}},
            {"player_id": "KC", "week": week, "stats": {"pts_std": 6},
             "player": {"position": "DEF", "team": "KC"}},
        ]  # fmt: skip

    weekly = [STAT_ROWS.validate_python(rows(w)) for w in (1, 2)]
    stats = SeasonStats.build(weekly, [], league_scoring(0.0))
    assert stats.is_active("KC", 1)
    assert not stats.has_active_lists
    with pytest.raises(ValueError, match="active list"):
        Knowledge(stats, news=News.INACTIVES)
    listed = [dict(r) for r in rows(1)]
    listed[0]["stats"] = {"pts_std": 9, "gp": 1, "gms_active": 1}
    with_list = SeasonStats.build([STAT_ROWS.validate_python(listed)], [], league_scoring(0.0))
    assert with_list.has_active_lists


def test_season_stats_from_payload_rows() -> None:
    def row(pid: str, position: str, team: str, pts: float, week: int | None) -> dict[str, object]:
        return {"player_id": pid, "week": week, "stats": {"pts_std": pts, "gp": 1},
                "player": {"position": position, "team": team}}  # fmt: skip

    weekly = [
        STAT_ROWS.validate_python([row("1", "RB", "KC", 10, 1), row("KC", "DEF", "KC", 5, 1)]),
        STAT_ROWS.validate_python([row("1", "RB", "BUF", 8, 2)]),
    ]
    preseason = STAT_ROWS.validate_python([row("1", "RB", "KC", 170, None)])
    stats = SeasonStats.build(weekly, preseason, league_scoring(0.0))
    assert stats.weeks == 2
    # no gms_active in these rows: only the defence (no inactive list) counts as active
    assert stats.active == (frozenset({"KC"}), frozenset())
    assert not stats.is_active("1", 1)  # no list: not known active (no fall back)
    assert not stats.has_active_lists
    assert stats.positions == {"1": Position.RB, "KC": Position.DEF}
    assert stats.week_points(1) == {"1": 10.0, "KC": 5.0}
    assert stats.week_points(9) == {}
    assert stats.teams_playing[0] == {"KC"}
    assert stats.preseason["1"] == pytest.approx(10.0)
    # Traded after week 1: his new team counts only once he has played for it.
    assert stats.team_before("1", 2) == "KC"
    assert stats.team_before("1", 3) == "BUF"
    assert stats.has_game("1", 2) is False  # KC has no game in week 2's stats
    assert stats.has_game("nobody", 1) is False


def test_snap_shares_from_payload_rows() -> None:
    rows = STAT_ROWS.validate_python([
        {"player_id": "1", "stats": {"pts_std": 9, "off_snp": 30, "tm_off_snp": 60}},
        {"player_id": "2", "stats": {"pts_std": 4, "off_snp": 5, "tm_off_snp": 0}},  # no team count
        {"player_id": "3", "stats": {"pts_std": 2}},  # no snaps at all
        {"player_id": "4", "stats": {"off_snp": 70, "tm_off_snp": 60}},  # bad data: capped
        {"player_id": "5", "stats": {"off_snp": 10, "tm_off_snp": -60}},  # bad team count
    ])  # fmt: skip
    stats = SeasonStats.build([rows], [], league_scoring(0.0))
    assert stats.snap_share("1", 1) == pytest.approx(0.5)
    assert stats.snap_share("2", 1) is None
    assert stats.snap_share("3", 1) is None
    assert stats.snap_share("4", 1) == 1.0
    assert stats.snap_share("5", 1) is None
    assert stats.snap_share("1", 2) is None  # no such week
    assert stats.snap_share("1", 0) is None
    assert stats.points_per_reception == 0.0
    assert SeasonStats.build([rows], [], league_scoring(0.5)).points_per_reception == 0.5


def _with_snaps(shares: dict[str, list[float | None]]) -> SeasonStats:
    stats = make_stats()
    weeks = [
        {p: s[w] for p, s in shares.items() if w < len(s) and s[w] is not None}
        for w in range(WEEKS)
    ]
    return replace(stats, snap_shares=tuple(weeks))  # type: ignore[arg-type]


def test_a_running_backs_growing_snap_share_raises_his_estimate() -> None:
    stats = _with_snaps({"r5": [0.2, 0.2, 0.6], "w5": [0.2, 0.2, 0.6]})
    plain = Knowledge(stats)
    usage = Knowledge(stats, usage=1.0)
    gain = rb_snap_gain(0.0)
    # Before week 4 his last game (week 3) was 0.4 above his average before it.
    assert usage.per_game("r5", 4) == pytest.approx(plain.per_game("r5", 4) + gain * 0.4)
    assert usage.per_game("r5", 4, later=True) == pytest.approx(
        plain.per_game("r5", 4) + RB_SNAP_LATER * gain * 0.4
    )
    assert Knowledge(stats, usage=2.0).per_game("r5", 4) == pytest.approx(
        plain.per_game("r5", 4) + 2 * gain * 0.4
    )
    assert usage.per_game("r5", 4) == pytest.approx(usage.per_game("r5", 4))  # cached alike
    assert usage.per_game("w5", 4) == plain.per_game("w5", 4)  # running backs only
    assert usage.per_game("r5", 3) == plain.per_game("r5", 3)  # flat so far
    assert usage.per_game("r5", 2) == plain.per_game("r5", 2)  # one game: no trend
    assert usage.per_game("r6", 4) == plain.per_game("r6", 4)  # no snap counts
    assert Knowledge(stats, usage=0.0).per_game("r5", 4) == plain.per_game("r5", 4)


def test_the_snap_gain_follows_the_leagues_reception_points() -> None:
    assert rb_snap_gain(0.0) == pytest.approx(6.09)
    assert rb_snap_gain(0.5) == pytest.approx(6.83)
    assert rb_snap_gain(1.0) == pytest.approx(7.57)
    assert rb_snap_gain(2.0) == rb_snap_gain(1.0)  # only the range fitted
    assert rb_snap_gain(-1.0) == rb_snap_gain(0.0)
    stats = replace(_with_snaps({"r5": [0.2, 0.2, 0.6]}), points_per_reception=1.0)
    lift = Knowledge(stats, usage=1.0).per_game("r5", 4) - Knowledge(stats).per_game("r5", 4)
    assert lift == pytest.approx(7.57 * 0.4)


def test_later_games_get_part_of_the_snap_gain() -> None:
    stats = _with_snaps({"r5": [0.2, 0.6]})
    plain, usage = Knowledge(stats), Knowledge(stats, usage=1.0)
    trend = rb_snap_gain(0.0) * 0.4
    # Deciding week 3: this week's game gets it all, week 4's game half.
    assert usage.expected("r5", 3) == pytest.approx(
        plain.expected("r5", 3) + plain.plays("r5", 3) * trend
    )
    chance = plain.outlook("r5", 4, 3) / plain.per_game("r5", 3)
    assert chance > 0
    assert usage.outlook("r5", 4, 3) == pytest.approx(
        chance * (plain.per_game("r5", 3) + RB_SNAP_LATER * trend)
    )


def test_the_snap_trend_reads_only_games_before_the_week() -> None:
    stats = _with_snaps({"r5": [0.2, 0.2, 0.2, 0.9]})
    plain, usage = Knowledge(stats), Knowledge(stats, usage=1.0)
    assert usage.per_game("r5", 4) == plain.per_game("r5", 4)  # week 4's 0.9 is unseen


def test_no_trend_when_his_last_team_game_has_no_snap_count() -> None:
    stats = _with_snaps({"r5": [0.2, 0.6, None]})  # missed his team's last game
    assert Knowledge(stats, usage=1.0).per_game("r5", 4) == Knowledge(stats).per_game("r5", 4)


def _record_usage(monkeypatch: pytest.MonkeyPatch, attr: str = "usage") -> list[float]:
    built: list[float] = []

    def recording(*args: Any, **kwargs: Any) -> Knowledge:
        made = Knowledge(*args, **kwargs)
        built.append(getattr(made, attr))
        return made

    monkeypatch.setattr("ontheclock.waivers.backtest.Knowledge", recording)
    return built


def test_the_backtest_passes_the_usage_weight_on(monkeypatch: pytest.MonkeyPatch) -> None:
    with pytest.raises(ValueError, match="usage"):
        WaiverBacktestConfig(usage=-1.0)
    with pytest.raises(ValueError, match="usage"):
        WaiverBacktestConfig(usage=5.5)
    built = _record_usage(monkeypatch)
    stats = make_stats()
    run_waiver_backtest(_seasons(6), lambda _: stats, [Helper()], WaiverBacktestConfig())
    assert built
    assert set(built) == {0.0}
    built.clear()
    run_waiver_backtest(_seasons(6), lambda _: stats, [Helper()], WaiverBacktestConfig(usage=1.0))
    assert built
    assert set(built) == {1.0}


# --------------------------------------------------------------- news a week late


def test_late_news_reads_the_week_before() -> None:
    stats = make_stats(missing={4: {"star"}})
    knowledge = _simple(stats, News.INACTIVES)
    lagged = _Lagged(knowledge, 1)
    assert knowledge.expected("star", 4) == 0.0  # same-day news: he is out
    assert lagged.expected("star", 4) == knowledge.outlook("star", 4, 3) > 0  # a week late
    assert lagged.outlook("w1", 4, 3) == knowledge.outlook("w1", 4, 2)
    moving = _simple(make_stats(preseason={"w2": 20.0}), News.INACTIVES)
    assert moving.per_game("w2", 4) != moving.per_game("w2", 3)
    assert _Lagged(moving, 1).per_game("w2", 4) == moving.per_game("w2", 3)
    assert lagged.per_game("w2", 1) == knowledge.per_game("w2", 1)
    preseason = _simple(stats, News.RESULTS)
    assert lagged.expected("w2", 1) == preseason.expected("w2", 1) == NO_GAME_YET * 10.0
    assert lagged.outlook("w2", 3, 1) == preseason.expected("w2", 1)
    assert lagged.outlook("w2", WEEKS + 1, 1) == 0.0  # no game
    assert _Lagged(knowledge, 2).outlook("w1", 4, 2) == lagged.expected("w1", 1)
    assert _Lagged(knowledge, 2).outlook("w1", 4, 3) == knowledge.outlook("w1", 4, 1)


def test_late_news_before_the_season_uses_the_week_1_team() -> None:
    # w2 is traded to BBB after week 1; BBB has a week-3 bye.
    stats = make_stats()
    stats = replace(
        stats,
        teams_seen={**stats.teams_seen, "w2": ((0, "AAA"), (2, "BBB"))},
        teams_playing=tuple(
            t if w == 3 else t | {"BBB"} for w, t in enumerate(stats.teams_playing, start=1)
        ),
    )
    knowledge = Knowledge(stats)
    assert stats.team_before("w2", 3) == "BBB"  # what a later look would see
    lagged = _Lagged(knowledge, 1)
    assert lagged.outlook("w2", 3, 1) == Knowledge(stats).expected("w2", 1) > 0
    assert knowledge.outlook("w2", 3, 1) > 0  # the honest view agrees he has a game
    unknown = replace(stats, teams_seen={**stats.teams_seen, "w2": ((2, "BBB"),)})
    assert _Lagged(Knowledge(unknown), 1).outlook("w2", 2, 1) == 0.0  # no team yet
    bye = replace(stats, teams_playing=tuple(
        frozenset({"BBB"}) if w == 3 else t for w, t in enumerate(stats.teams_playing, start=1)
    ))  # fmt: skip
    assert _Lagged(Knowledge(bye), 1).outlook("w1", 3, 1) == 0.0  # AAA's bye


@dataclass(frozen=True)
class _Seen:
    name: str = "seen"

    def claims(self, view: SeatView) -> Sequence[Claim]:
        return (Claim(add=f"{type(view.knowledge).__name__}:{view.week}"),)


def test_the_late_arm_hands_its_strategy_old_news() -> None:
    with pytest.raises(ValueError, match="delay"):
        Late(_Seen(), delay=0)
    league = _league()
    view = SeatView(2, (2, 3, 4), league.initial[1], frozenset(), 100, 6, league.seats,
                    league.stats.positions, Knowledge(league.stats))  # fmt: skip
    (seen,) = Late(_Seen()).claims(view)
    assert seen.add == "_Lagged:2"
    assert Late(_Seen()).name == "late"
    with pytest.raises(TypeError, match="backtest"):
        Late(_Seen()).claims(replace(view, knowledge=_Lagged(Knowledge(league.stats), 1)))


def test_the_late_arm_reacts_later_than_the_helper() -> None:
    stats = make_stats(missing={w: {"r1"} for w in (3, 4)})
    league = ReplayLeague.build(make_season(stats), stats)
    knowledge = Knowledge(stats, News.INACTIVES)
    now = replay(league, 1, Helper(min_gain=0.0), knowledge)
    late = replay(league, 1, Late(Helper(min_gain=0.0)), knowledge)
    assert now.points != late.points


# ------------------------------------------------------------------- the league


def test_the_league_is_read_for_replay() -> None:
    league = _league()
    assert league.seats == (RosterSlot.QB, RosterSlot.RB, RosterSlot.WR, RosterSlot.FLEX)
    assert league.roster_cap == 6
    assert league.weeks == (1, 2, 3, 4)
    assert league.initial[2] == frozenset(DRAFT[2])
    assert league.opponent(1, 1) == 2
    assert league.opponent(3, 2) == 4


def test_regular_season_stops_before_the_playoffs() -> None:
    stats = make_stats()
    season = make_season(stats)
    season = season.model_copy(update={"settings": season.settings | {"playoff_week_start": 3.0}})
    assert ReplayLeague.build(season, stats).weeks == (1, 2)


@pytest.mark.parametrize(
    ("update", "message"),
    [
        ({"roster_positions": ("QB", "WIZARD", "BN")}, "unknown lineup slot"),
        ({"roster_positions": ("BN", "IR")}, "no starting slots"),
        ({"weeks": ()}, "no week was played"),
    ],
)
def test_leagues_that_cannot_be_replayed(update: dict[str, object], message: str) -> None:
    stats = make_stats()
    season = make_season(stats).model_copy(update=update)
    with pytest.raises(ReplayError, match=message):
        ReplayLeague.build(season, stats)


def _late_start(
    stats: SeasonStats, first: int, *, keep_players: bool = False, **kwargs: object
) -> LeagueSeason:
    """The league's season with no lineups before week ``first`` (a league started
    later in the NFL season). Sleeper lists those weeks with empty starters and no
    players (the first crawl's 8 late leagues); ``keep_players`` keeps the rosters."""
    season = make_season(stats, **kwargs)  # type: ignore[arg-type]

    def blank(team: TeamWeek) -> TeamWeek:
        update: dict[str, object] = {"starters": (EMPTY_SLOT,) * len(team.starters)}
        if not keep_players:
            update["players"] = ()
        return team.model_copy(update=update)

    weeks = tuple(
        w if w.week >= first else w.model_copy(update={"teams": tuple(map(blank, w.teams))})
        for w in season.weeks
    )
    return season.model_copy(update={"weeks": weeks})


def test_a_league_that_started_late_is_replayed_from_its_first_week() -> None:
    stats = make_stats()
    picked_up = ["q1", "r1", "r2", "w1", "w9"]  # added before the league's first week
    season = _late_start(stats, 3, keep_players=True, rosters={(2, 2): picked_up})
    league = ReplayLeague.build(season, stats)
    assert league.weeks == (3, 4)
    assert league.held_before(2, 3) == frozenset(picked_up)  # not free to the seat
    knowledge = Knowledge(stats)
    real = real_season(league, 1)
    nothing = replay(league, 1, DoNothing(), knowledge)
    assert len(real.points) == len(nothing.points) == 2
    assert min(real.points) > 0  # never a week the real team didn't play


def test_when_sleeper_lists_nobody_before_the_start_draft_and_first_week_are_taken() -> None:
    stats = make_stats()
    first_week = ["q1", "r1", "r2", "w1", "w9"]  # w9 picked up before the start
    season = _late_start(stats, 3, rosters={(2, 3): first_week})
    league = ReplayLeague.build(season, stats)
    assert league.team_week(2, 2) is not None
    assert not league.team_week(2, 2).players  # type: ignore[union-attr]
    assert league.held_before(2, 3) == league.initial[2] | frozenset(first_week)
    assert league.held_before(2, 4) == frozenset(first_week)  # later weeks as before


def test_a_late_league_missing_a_week_after_its_first_cannot_be_replayed() -> None:
    stats = make_stats()
    season = _late_start(stats, 2)
    season = season.model_copy(update={"weeks": tuple(w for w in season.weeks if w.week != 3)})
    with pytest.raises(ReplayError, match="weeks are missing"):
        ReplayLeague.build(season, stats)


def test_without_a_draft_a_late_league_starts_from_its_first_weeks_roster() -> None:
    stats = make_stats()
    rosters = {(1, 3): ["q1", "r1", "r2", "w1"]}
    season = _late_start(stats, 3, draft=None, rosters=rosters)
    assert ReplayLeague.build(season, stats).initial[1] == frozenset({"q1", "r1", "r2", "w1"})


def test_a_league_with_no_lineup_in_any_week_cannot_be_replayed() -> None:
    stats = make_stats()
    with pytest.raises(ReplayError, match="no week was played"):
        ReplayLeague.build(_late_start(stats, WEEKS + 1), stats)


def test_without_a_draft_the_first_week_is_the_start() -> None:
    stats = make_stats()
    season = make_season(stats, draft=None, rosters={(1, 1): ["q1", "r1", "r2", "w1"]})
    assert ReplayLeague.build(season, stats).initial[1] == frozenset({"q1", "r1", "r2", "w1"})


# ---------------------------------------------------------------------- replay


def test_doing_nothing_starts_the_best_lineup_every_week() -> None:
    league = _league()
    result = replay(league, 1, DoNothing(), Knowledge(league.stats))
    week = base_points("q1") + base_points("r1") + base_points("r2") + base_points("w1")
    assert result.points == (week,) * WEEKS
    assert (result.adds, result.spent) == (0, 0)


def test_a_higher_bid_wins_a_contested_player_and_a_tie_loses() -> None:
    contested = [claim(2, "star", 3, 10), claim(2, "star", 2, 5, won=False)]
    league = _league(
        claims=contested,
        rosters={(3, w): ["q3", "star", "r6", "w5", "w6", "r5"] for w in (2, 3, 4)},
    )
    knowledge = Knowledge(league.stats)
    win = replay(league, 1, Scripted({2: (Claim("star", "r9", 11),)}), knowledge)
    assert (win.adds, win.spent) == (1, 11)
    nothing = replay(league, 1, DoNothing(), knowledge)
    # Week 2 is his first game: nothing known yet, so he sits; from week 3 he starts.
    assert win.points[1] == nothing.points[1]
    assert win.points[2] > nothing.points[2]
    tie = replay(league, 1, Scripted({2: (Claim("star", "r9", 10),)}), knowledge)
    assert (tie.adds, tie.spent) == (0, 0)
    # The team that really won him loses him, and starts its bench RB in his place.
    with_star = frozenset({*DRAFT[1], "star"})
    lost = rival_points(league, 3, 2, frozenset()) - rival_points(league, 3, 2, with_star)
    assert lost == base_points("star") - base_points("r5")


def test_the_real_seats_own_claims_never_compete() -> None:
    league = _league(claims=[claim(2, "star", 1, 50)])
    won = replay(league, 1, Scripted({2: (Claim("star", "r9", 0),)}), Knowledge(league.stats))
    assert won.adds == 1


def test_claims_that_break_the_rules_fail() -> None:
    league = _league(rosters={(2, 1): [*DRAFT[2], "spare"]})
    knowledge = Knowledge(league.stats)
    plans = {
        "over budget": Claim("w9", "r9", 101),
        "roster full, no drop": Claim("w9", None, 0),
        "drop not held": Claim("w9", "q4", 0),
        "held by a rival": Claim("spare", "r9", 0),
        "negative bid": Claim("w9", "r9", -1),
    }
    for name, bad in plans.items():
        result = replay(league, 1, Scripted({2: (bad,)}), knowledge)
        assert result.adds == 0, name


def test_in_a_waiver_order_league_any_rival_claim_blocks() -> None:
    stats = make_stats()
    season = make_season(stats, claims=[claim(2, "w9", 3, 0)])
    season = season.model_copy(update={"settings": season.settings | {"waiver_type": 0.0}})
    league = ReplayLeague.build(season, stats)
    knowledge = Knowledge(stats)
    assert replay(league, 1, Scripted({2: (Claim("w9", "r9"),)}), knowledge).adds == 0
    assert replay(league, 1, Scripted({2: (Claim("w10", "r9"),)}), knowledge).adds == 1


def test_a_player_dropped_by_a_rival_becomes_free_next_week() -> None:
    league = _league(rosters={(2, 1): [*DRAFT[2], "spare"], (2, 2): DRAFT[2]})
    knowledge = Knowledge(league.stats)
    early = replay(league, 1, Scripted({2: (Claim("spare", "r9"),)}), knowledge)
    late = replay(league, 1, Scripted({3: (Claim("spare", "r9"),)}), knowledge)
    assert (early.adds, late.adds) == (0, 1)


def test_the_real_manager_is_scored_on_real_starters() -> None:
    league = _league()
    real = real_season(league, 1)
    week = base_points("q1") + base_points("r1") + base_points("w1") + base_points("r2")
    assert real.points == (week,) * WEEKS
    # Team 1 (the best roster) beats team 2 every week and tops the all-play table.
    assert real.wins == WEEKS
    assert real.all_play == 1.0
    assert real.made_playoffs
    assert not real_season(league, 4).made_playoffs


# ------------------------------------------------------------------ strategies


def test_the_simple_rule_fills_a_hole_and_otherwise_waits() -> None:
    stats = make_stats(missing={w: {"w1"} for w in (1, 2, 3, 4)})
    league = ReplayLeague.build(make_season(stats), stats)
    result = replay(league, 1, SimpleRule(), Knowledge(stats))
    assert result.adds == 1  # w1 never plays: the best free WR replaces the worst bench
    assert result.total > replay(league, 1, DoNothing(), Knowledge(stats)).total
    quiet = make_stats(star_from=99)  # nobody free is worth a move
    quiet_league = ReplayLeague.build(make_season(quiet), quiet)
    assert replay(quiet_league, 1, SimpleRule(), Knowledge(quiet)).adds == 0
    # A free star who has shown what he can do is picked up the week after.
    found = replay(_league(), 1, SimpleRule(), Knowledge(make_stats()))
    assert found.adds == 1
    assert found.points[2] > found.points[1]


def test_top_free_agents_by_position() -> None:
    league = _league()
    knowledge = Knowledge(league.stats)
    view = SeatView(2, (2, 3, 4), league.initial[1], frozenset({"w9", "w10", "w11", "q5", "star"}),
                    100, 6, league.seats, league.stats.positions, knowledge)  # fmt: skip
    assert top_free(view, 1) == ["q5", "w9"]  # star has no record or projection yet


# ------------------------------------------------------------- backtest, report


def _seasons(n: int) -> list:  # type: ignore[type-arg]
    stats = make_stats(missing={w: {"w1", "w3"} for w in (1, 2, 3, 4)})
    return [make_season(stats, league_hash=f"{i:016x}") for i in range(n)]


def test_the_backtest_compares_strategies_seat_by_seat() -> None:
    seasons = _seasons(30)
    stats = make_stats(missing={w: {"w1", "w3"} for w in (1, 2, 3, 4)})
    report = run_waiver_backtest(
        seasons, lambda _: stats, [DoNothing(), SimpleRule()], WaiverBacktestConfig()
    )
    assert report.leagues + report.skipped["sealed"] == 30
    assert len(report.results) == 4 * report.leagues
    mean, low, high = report.difference("simple", "nothing", "per_week")
    assert mean > 0
    assert low <= mean <= high
    text = report.summary()
    assert "simple - real" in text
    assert "real - nothing" in text
    rows = json.loads(report.to_json())["seats"]
    assert {"real", "nothing", "simple"} <= set(rows[0])


def test_parts_seats_and_limits() -> None:
    seasons = _seasons(40)
    stats = make_stats()
    tune = run_waiver_backtest(
        seasons, lambda _: stats, [DoNothing()], WaiverBacktestConfig(part="tune")
    )
    test = run_waiver_backtest(
        seasons, lambda _: stats, [DoNothing()], WaiverBacktestConfig(part="test")
    )
    sealed = tune.skipped["sealed"]
    assert tune.leagues + test.leagues + sealed == 40
    assert tune.skipped["other part"] == test.leagues
    few = run_waiver_backtest(
        seasons, lambda _: stats, [DoNothing()],
        WaiverBacktestConfig(seats_per_league=2, max_leagues=3, seed=1),
    )  # fmt: skip
    assert (few.leagues, len(few.results)) == (3, 6)
    again = run_waiver_backtest(
        seasons, lambda _: stats, [DoNothing()],
        WaiverBacktestConfig(seats_per_league=2, max_leagues=3, seed=1),
    )  # fmt: skip
    assert [r.seat for r in few.results] == [r.seat for r in again.results]


@pytest.mark.parametrize(
    "kwargs",
    [{"part": "best"}, {"seats_per_league": 0}, {"max_leagues": 0}, {"leg_offset": 2}],
)
def test_bad_configs(kwargs: dict[str, object]) -> None:
    with pytest.raises(ValueError):  # noqa: PT011
        WaiverBacktestConfig(**kwargs)  # type: ignore[arg-type]


def test_unusable_leagues_are_counted_not_fatal() -> None:
    stats = make_stats()
    bad = make_season(stats).model_copy(update={"roster_positions": ("QB", "WIZARD")})
    report = run_waiver_backtest([bad], lambda _: stats, [DoNothing()], WaiverBacktestConfig())
    assert report.leagues == 0
    assert report.skipped == {"unknown lineup slot": 1}  # the slot's name is not shown


# ---------------------------------------------------------------------- checks


def test_leg_offset_check() -> None:
    stats = make_stats()
    same = make_season(stats, claims=[claim(2, "spare", 1, 3)],
                       rosters={(1, w): [*DRAFT[1], "spare"] for w in (2, 3, 4)})  # fmt: skip
    later = make_season(stats, claims=[claim(2, "spare", 1, 3)],
                        rosters={(1, w): [*DRAFT[1], "spare"] for w in (3, 4)})  # fmt: skip
    assert leg_offset_check([same]).best_offset == 0
    assert leg_offset_check([later]).best_offset == 1
    assert "100%" in leg_offset_check([same]).summary()
    assert "no won claims" in leg_offset_check([]).summary()


def test_scoring_check() -> None:
    stats = make_stats()
    assert scoring_check(make_season(stats), stats).matched == 4 * 4 * 6
    assert "100.0%" in scoring_check(make_season(stats), stats).summary()


# ------------------------------------------------------------------------- CLI


def _stats_payloads(folder: Path) -> Path:
    folder.mkdir()
    for week in range(1, WEEKS + 1):
        rows = [{"player_id": p, "week": week, "stats": {"pts_std": base_points(p), "gp": 1},
                 "player": {"position": "RB" if p.startswith(("r", "star")) else
                            "QB" if p.startswith("q") else "WR", "team": "KC"}}
                for p in ("q1", "q2", "q3", "q4", *[f"r{i}" for i in range(1, 13)],
                          *[f"w{i}" for i in range(1, 13)])]  # fmt: skip
        (folder / f"2025-w{week:02d}.json").write_text(json.dumps(rows))
    projections = folder.parent / "projections.json"
    projections.write_text("[]")
    return projections


def test_the_command_end_to_end(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    write_seasons(tmp_path / "seasons", _seasons(6))
    projections = _stats_payloads(tmp_path / "weekly")
    out = tmp_path / "report.json"
    args = ["backtest", "waivers", "--seasons", str(tmp_path / "seasons"), "--season", "2025",
            "--weekly-stats", str(tmp_path / "weekly"), "--projections", str(projections),
            "--out", str(out)]  # fmt: skip
    assert cli.main(args) == 0
    captured = capsys.readouterr()
    assert "simple - nothing" in captured.out
    assert "scoring: replay points match" in captured.err
    assert json.loads(out.read_text())["seats"]
    with pytest.raises(SystemExit, match="strategies"):
        cli.main([*args, "--strategies", "magic"])
    with pytest.raises(SystemExit, match="no 2024 seasons"):
        cli.main([*args[:5], "2024", *args[6:]])


def test_the_command_runs_the_usage_experiment(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    write_seasons(tmp_path / "seasons", _seasons(6))
    projections = _stats_payloads(tmp_path / "weekly")
    args = ["backtest", "waivers", "--seasons", str(tmp_path / "seasons"), "--season", "2025",
            "--weekly-stats", str(tmp_path / "weekly"),
            "--projections", str(projections)]  # fmt: skip
    built = _record_usage(monkeypatch)
    assert cli.main(args) == 0
    assert built
    assert set(built) == {0.0}
    built.clear()
    assert cli.main([*args, "--usage"]) == 0
    assert built
    assert set(built) == {1.0}


def test_the_command_runs_the_late_arm(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    write_seasons(tmp_path / "seasons", _seasons(6))
    projections = _stats_payloads(tmp_path / "weekly")
    args = ["backtest", "waivers", "--seasons", str(tmp_path / "seasons"), "--season", "2025",
            "--weekly-stats", str(tmp_path / "weekly"),
            "--projections", str(projections), "--strategies", "helper,late"]  # fmt: skip
    assert cli.main(args) == 0
    assert "\nlate " in capsys.readouterr().out


def test_leagues_used_to_tune_can_be_left_out(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    seasons = _seasons(6)
    write_seasons(tmp_path / "all", seasons)
    write_seasons(tmp_path / "tuned", seasons[:4])
    projections = _stats_payloads(tmp_path / "weekly")
    out = tmp_path / "report.json"
    args = ["backtest", "waivers", "--seasons", str(tmp_path / "all"), "--season", "2025",
            "--weekly-stats", str(tmp_path / "weekly"), "--projections", str(projections),
            "--out", str(out), "--exclude", str(tmp_path / "tuned")]  # fmt: skip
    assert cli.main(args) == 0
    assert "left out: 4 seasons" in capsys.readouterr().err
    kept = {seat["league"] for seat in json.loads(out.read_text())["seats"]}
    assert kept <= {s.league_hash for s in seasons[4:]}
    assert kept
    write_seasons(tmp_path / "every", seasons)
    with pytest.raises(SystemExit, match="no 2025 seasons"):
        cli.main([*args[:-1], str(tmp_path / "every")])


# ---------------------------------------------------------------------- helper


def test_the_outlook_reads_nothing_from_the_week_decided_or_later() -> None:
    plain = Knowledge(make_stats())
    changed = Knowledge(make_stats(missing={3: {"r1"}, 4: {"r1", "w2"}}))
    for player in ("r1", "w2"):
        for week in (3, 4):
            assert plain.outlook(player, week, 3) == changed.outlook(player, week, 3)


def test_the_outlook_sees_byes_and_recovery() -> None:
    stats = make_stats(missing={2: {"r1"}})
    knowledge = _simple(stats)
    later = [knowledge.outlook("r1", w, 3) for w in (3, 4)]
    assert later[0] < later[1]  # coming back from a missed game
    assert knowledge.outlook("r2", 4, 3) == pytest.approx(PLAYED_LAST * base_points("r2"))
    bye = replace(stats, teams_playing=(*stats.teams_playing[:3], frozenset()))
    assert _simple(bye).outlook("r2", 4, 3) == 0.0
    assert knowledge.outlook("nobody", 4, 3) == 0.0


def test_the_helper_claims_a_proven_star_and_bids_for_him() -> None:
    league = _league()
    result = replay(
        league, 1, Helper(dollars_per_point=1.0, max_share=0.5), Knowledge(league.stats)
    )
    assert result.adds >= 1
    assert 0 < result.spent <= 50
    nothing = replay(league, 1, DoNothing(), Knowledge(league.stats))
    assert result.total > nothing.total


def test_the_helper_waits_when_nothing_is_worth_a_claim() -> None:
    quiet = make_stats(star_from=99)
    league = ReplayLeague.build(make_season(quiet), quiet)
    assert replay(league, 1, Helper(), Knowledge(quiet)).adds == 0


def test_a_move_is_claimed_only_when_its_gain_clears_the_floor() -> None:
    league = _league()
    knowledge = Knowledge(league.stats)
    view = SeatView(
        1, league.weeks, league.initial[1], frozenset(league.stats.positions) - frozenset().union(
            *(league.held_before(t, 1) for t in league.teams)
        ), 100, league.roster_cap, league.seats, league.stats.positions, knowledge,
    )  # fmt: skip
    (best,) = Helper(min_gain=0.0, max_moves=1).claims(view)
    assert Helper(min_gain=best.gain, max_moves=1).claims(view)  # at the floor: claimed
    assert not Helper(min_gain=best.gain + 0.01, max_moves=1).claims(view)


def test_the_default_floor_is_the_tuned_one() -> None:
    """10 points over the horizon: tuned on the first crawl (docs/WAIVERS.md, "Tuning");
    change the docs with it."""
    assert Helper().min_gain == 10.0


@pytest.mark.parametrize(
    ("left", "floor"),
    [
        (0, 10.0),  # no week to play: nothing may clear it at a gain of 0
        (1, 10 * 1 / 3.186625),
        (2, 10 * 1.85 / 3.186625),
        (3, 10 * 2.5725 / 3.186625),
        (4, 10.0),
        (9, 10.0),
    ],
)
def test_the_floor_shrinks_with_the_weeks_left(left: int, floor: float) -> None:
    league = _league()
    view = SeatView(
        1, tuple(range(1, left + 1)), league.initial[1], frozenset(), None, league.roster_cap,
        league.seats, {"back": Position.RB, "kicker": Position.K, "KC": Position.DEF},
        Knowledge(league.stats),
    )  # fmt: skip
    assert Helper().floor(view, "back") == Helper().floor(view, "kicker") == pytest.approx(floor)
    assert Helper().floor(view, "KC") == 10.0  # the betting-line pick's question
    assert Helper(min_gain=0.0).floor(view, "back") == 0.0


def test_helper_bids() -> None:
    helper = Helper(dollars_per_point=2.0, max_share=0.25)
    assert helper._bid(10.0, None) == 0  # a waiver-order league
    assert helper._bid(10.0, 0) == 0
    assert helper._bid(10.0, 100) == 20
    assert helper._bid(100.0, 100) == 25


@pytest.mark.parametrize(
    "kwargs",
    [
        {"horizon": 0},
        {"discount": 0.0},
        {"max_share": 1.5},
        {"dollars_per_point": -1.0},
        {"candidates_per_position": 0},
        {"max_moves": -1},
    ],
)
def test_bad_helper_settings(kwargs: dict[str, object]) -> None:
    with pytest.raises(ValueError):  # noqa: PT011
        Helper(**kwargs)  # type: ignore[arg-type]


def test_the_helper_beats_doing_nothing_when_starters_go_missing() -> None:
    stats = make_stats(missing={w: {"w1", "w3"} for w in (1, 2, 3, 4)})
    report = run_waiver_backtest(
        _seasons(20), lambda _: stats, [DoNothing(), Helper()], WaiverBacktestConfig()
    )
    mean, low, _ = report.difference("helper", "nothing", "per_week")
    assert mean > 0
    assert low > 0


# ------------------------------------------------------- review 190: guards


def test_the_real_managers_own_pickups_stay_his_while_he_keeps_them() -> None:
    """A player the seat's real manager added is never claimed by a rival, but he is
    not free: the replay can't wait for proof and add him later for nothing."""
    stats = make_stats()
    season = make_season(
        stats,
        claims=[claim(2, "star", 1, 50)],
        rosters={(1, w): [*DRAFT[1], "star"] for w in (2, 3, 4)},
    )
    league = ReplayLeague.build(season, stats)
    knowledge = Knowledge(stats)
    for week in (3, 4):
        late = replay(league, 1, Scripted({week: (Claim("star", "r9", 0),)}), knowledge)
        assert (late.adds, late.spent) == (0, 0), week
    # At the run where the real manager won him he is still free to the replay.
    same = replay(league, 1, Scripted({2: (Claim("star", "r9", 0),)}), knowledge)
    assert same.adds == 1
    # And a draftee the replay dropped can't come back while the real manager had him.
    dropped = replay(
        league, 1, Scripted({2: (Claim("w9", "w2", 0),), 3: (Claim("w2", "w9", 0),)}), knowledge
    )
    assert dropped.adds == 1


def test_rivals_draftees_are_taken_in_week_one() -> None:
    league = _league()
    result = replay(league, 1, Scripted({1: (Claim("r3", "r9"),)}), Knowledge(league.stats))
    assert result.adds == 0


def test_the_leg_offset_moves_rival_claims_to_the_next_run() -> None:
    stats = make_stats()
    season = make_season(stats, claims=[claim(2, "star", 3, 10)])
    knowledge = Knowledge(stats)
    same = ReplayLeague.build(season, stats)
    later = ReplayLeague.build(season, stats, leg_offset=1)
    week2 = Scripted({2: (Claim("star", "r9", 5),)})
    week3 = Scripted({3: (Claim("star", "r9", 5),)})
    assert (replay(same, 1, week2, knowledge).adds, replay(same, 1, week3, knowledge).adds) == (
        0,
        1,
    )
    assert (replay(later, 1, week2, knowledge).adds, replay(later, 1, week3, knowledge).adds) == (
        1,
        0,
    )


def test_a_second_claim_cannot_spend_past_the_budget_left() -> None:
    league = _league()
    plan = Scripted({2: (Claim("w9", "r9", 60), Claim("w10", "w2", 50))})
    result = replay(league, 1, plan, Knowledge(league.stats))
    assert (result.adds, result.spent) == (1, 60)


def test_exactly_the_playoff_teams_make_the_playoffs() -> None:
    league = _league()
    made = [real_season(league, t).made_playoffs for t in league.teams]
    assert sum(made) == 2


def test_a_rival_never_subs_in_a_player_the_seat_holds() -> None:
    league = _league()
    team = league.team_week(3, 1)
    assert team is not None
    total = team.points or 0.0
    # Team 3 starts r5; its bench RB r11 subs in, unless the seat holds r11 too.
    assert rival_points(league, 3, 1, frozenset({"r5"})) == total - base_points("r5") + base_points(
        "r11"
    )
    assert rival_points(league, 3, 1, frozenset({"r5", "r11"})) == total - base_points("r5")


def test_a_sub_who_scored_below_zero_counts_as_zero() -> None:
    stats = make_stats()
    season = make_season(stats)
    weeks = list(season.weeks)
    teams = [
        t.model_copy(update={"player_points": {**t.player_points, "r11": -3.0}})
        if t.roster_id == 3
        else t
        for t in weeks[0].teams
    ]
    weeks[0] = weeks[0].model_copy(update={"teams": tuple(teams)})
    league = ReplayLeague.build(season.model_copy(update={"weeks": tuple(weeks)}), stats)
    team = league.team_week(3, 1)
    assert team is not None
    total = team.points or 0.0
    assert rival_points(league, 3, 1, frozenset({"r5"})) == total - base_points("r5")


def test_after_a_bye_the_outlook_reads_his_last_game() -> None:
    stats = make_stats()
    bye = replace(
        stats, teams_playing=(*stats.teams_playing[:2], frozenset(), stats.teams_playing[3])
    )
    knowledge = _simple(bye)
    assert knowledge.outlook("r2", 4, 3) == pytest.approx(PLAYED_LAST * base_points("r2"))


def test_sealed_best_ball_and_ownerless_seats_are_left_out() -> None:
    stats = make_stats()
    hashes = [f"{i:016x}" for i in range(200)]
    sealed = next(h for h in hashes if is_sealed(_ByLeague(h)))
    kept = next(h for h in hashes if not is_sealed(_ByLeague(h)))
    report = run_waiver_backtest(
        [make_season(stats, league_hash=sealed)], lambda _: stats, [DoNothing()],
        WaiverBacktestConfig(),
    )  # fmt: skip
    assert (report.leagues, dict(report.skipped)) == (0, {"sealed": 1})
    ball = make_season(stats, league_hash=kept, best_ball=True)
    report = run_waiver_backtest([ball], lambda _: stats, [DoNothing()], WaiverBacktestConfig())
    assert dict(report.skipped) == {"best ball": 1}
    plain = make_season(stats, league_hash=kept)
    rosters = tuple(
        r.model_copy(update={"owner_hash": None}) if r.roster_id != 2 else r for r in plain.rosters
    )
    ownerless = plain.model_copy(update={"rosters": rosters})
    report = run_waiver_backtest(
        [ownerless], lambda _: stats, [DoNothing()], WaiverBacktestConfig()
    )
    assert [r.seat for r in report.results] == [2]


def test_the_leg_check_counts_only_won_claims_and_ties_go_to_the_same_week() -> None:
    stats = make_stats()
    lost = make_season(stats, claims=[claim(2, "spare", 1, 3, won=False)],
                       rosters={(1, w): [*DRAFT[1], "spare"] for w in (3, 4)})  # fmt: skip
    assert leg_offset_check([lost]).claims == 0
    same = make_season(stats, claims=[claim(2, "spare", 1, 3)],
                       rosters={(1, w): [*DRAFT[1], "spare"] for w in (2, 3, 4)})  # fmt: skip
    later = make_season(stats, claims=[claim(2, "w9", 1, 3)],
                        rosters={(1, w): [*DRAFT[1], "w9"] for w in (3, 4)})  # fmt: skip
    check = leg_offset_check([same, later])
    assert (check.same_week, check.next_week, check.best_offset) == (1, 1, 0)


def test_the_scoring_check_adds_up_over_leagues() -> None:
    from ontheclock.waivers.cli import _scoring

    stats = make_stats()
    one = scoring_check(make_season(stats), stats)
    both = _scoring([make_season(stats), make_season(stats)], lambda _: stats)
    assert (both.compared, both.matched) == (2 * one.compared, 2 * one.matched)


# ----------------------------------------------------------------- who is dropped


@dataclass(frozen=True)
class _Table:
    """Expected points written out by hand: one list a week, from week 1."""

    points: dict[str, list[float]]

    def per_game(self, player_id: str, week: int) -> float:
        return max(self.points[player_id])  # what he scores in a game he plays

    def expected(self, player_id: str, week: int) -> float:
        return self.outlook(player_id, week, week)

    def outlook(self, player_id: str, week: int, now: int) -> float:
        return self.points[player_id][week - 1]


def _table_view(
    roster: dict[str, tuple[Position, list[float]]],
    free: dict[str, tuple[Position, list[float]]],
    *,
    seats: tuple[RosterSlot, ...] = (RosterSlot.RB,),
    cap: int | None = None,
    weeks: int = 6,
) -> SeatView:
    everyone = {**roster, **free}
    return SeatView(
        1,
        tuple(range(1, weeks + 1)),
        frozenset(roster),
        frozenset(free),
        None,
        len(roster) if cap is None else cap,
        seats,
        {p: position for p, (position, _) in everyone.items()},
        _Table({p: points for p, (_, points) in everyone.items()}),
    )


def _rb(*points: float) -> tuple[Position, list[float]]:
    return Position.RB, list(points) if len(points) > 1 else list(points) * 6


def _renamed(view: SeatView, names: dict[str, str]) -> SeatView:
    table = view.knowledge
    assert isinstance(table, _Table)
    return replace(
        view,
        roster=frozenset(names[p] for p in view.roster),
        free=frozenset(names[p] for p in view.free),
        positions={names[p]: position for p, position in view.positions.items()},
        knowledge=_Table({names[p]: points for p, points in table.points.items()}),
    )


@pytest.mark.parametrize(("lesser", "better"), [("1", "2"), ("2", "1")])
def test_of_two_bench_players_who_never_start_the_lesser_is_dropped(
    lesser: str, better: str
) -> None:
    view = _table_view(
        {"starter": _rb(20), lesser: _rb(2), better: _rb(5)}, {"add": _rb(30)}
    )  # fmt: skip
    (claim_,) = Helper(max_moves=1).claims(view)
    assert (claim_.add, claim_.drop) == ("add", lesser)
    gain, drop = Helper().add_value(view, "add")
    assert drop == lesser
    assert gain == pytest.approx(claim_.gain)


def test_weeks_past_the_horizon_count_in_what_a_player_is_worth_to_hold() -> None:
    view = _table_view(
        {"starter": _rb(20), "1": _rb(2, 2, 2, 2, 15, 15), "2": _rb(5)}, {"add": _rb(30)}
    )
    assert Helper().add_value(view, "add")[1] == "2"


def test_a_bench_player_on_bye_who_is_worth_more_later_is_kept() -> None:
    view = _table_view(
        {"starter": _rb(20), "bye": _rb(0, 9, 9, 9, 9, 9), "filler": _rb(3)}, {"add": _rb(30)}
    )
    assert Helper().add_value(view, "add")[1] == "filler"


@pytest.mark.parametrize(("wr", "dropped"), [(2.0, "rb"), (0.5, "wr")])
def test_what_could_be_had_free_is_the_three_best_at_the_position(wr: float, dropped: str) -> None:
    """The three best free RBs score 30, 9 and 9 (16 a week), so RB "rb" (17) is worth
    1 above them. No WR is free, so WR "wr" is worth all he scores. Averaging 2, 4 or
    every free RB would change one of the two answers."""
    free = {f"f{i}": _rb(9) for i in range(3)} | {"poor": _rb(0.5), "add": _rb(30)}
    roster = {"starter": _rb(40), "rb": _rb(17), "wr": (Position.WR, [wr] * 6)}
    assert Helper().add_value(_table_view(roster, free), "add")[1] == dropped


def test_a_better_defense_replaces_the_old_one() -> None:
    """Every bench player costs nothing to drop, and once all four drops tried were
    bench players; the old defense costs nothing too once the new one is added."""
    bench = {f"b{i}": _rb(1) for i in range(5)}
    view = _table_view(
        {"rb": _rb(20), "old": (Position.DEF, [5.0] * 6), **bench},
        {"new": (Position.DEF, [9.0] * 6)},
        seats=(RosterSlot.RB, RosterSlot.DEF),
    )
    (claim_,) = Helper(min_gain=0.0, max_moves=1).claims(view)
    assert (claim_.add, claim_.drop) == ("new", "old")


def test_between_adds_that_gain_the_same_the_one_worth_more_to_hold_is_claimed() -> None:
    view = _table_view(
        {"starter": _rb(20), "bench": _rb(2)},
        {"a": _rb(30), "b": _rb(30, 30, 30, 30, 40, 40)},
    )
    (first,) = Helper(max_moves=1).claims(view)
    assert first.add == "b"


def _random_view(seed: int) -> SeatView:
    rng = random.Random(seed)  # noqa: S311 - a repeatable test
    positions = (Position.QB, Position.RB, Position.WR, Position.TE)

    def player() -> tuple[Position, list[float]]:
        # Byes and backups: many zeroes, so that equal gains are common.
        level = rng.choice([0.0, rng.uniform(0, 20)])
        return rng.choice(positions), [rng.choice([0.0, level, level]) for _ in range(6)]

    seats = (RosterSlot.QB, RosterSlot.RB, RosterSlot.WR, RosterSlot.FLEX)
    roster = {str(i): player() for i in range(8)}
    free = {str(i): player() for i in range(8, 20)}
    return _table_view(roster, free, seats=seats)


def test_no_drop_is_missed_and_the_gain_is_never_below_the_four_cheapest() -> None:
    """Against trying every drop the slow way, and against the old rule, which tried
    only the four players the roster missed least."""
    helper = Helper()
    for seed in range(40):
        view = _random_view(seed)
        roster = set(view.roster)
        base = helper.roster_value(view, roster)
        cost = {p: base - helper.roster_value(view, roster - {p}) for p in roster}
        cheapest = sorted(roster, key=lambda p: (cost[p], p))[:4]
        for add in sorted(view.free)[:4]:
            gains = {d: helper.roster_value(view, (roster | {add}) - {d}) - base for d in roster}
            gain, drop = helper.add_value(view, add)
            assert drop is not None
            assert gain == pytest.approx(max(gains.values()))
            assert gains[drop] == pytest.approx(gain)
            assert gain >= max(gains[d] for d in cheapest) - 1e-9


def test_renaming_the_players_does_not_change_the_moves() -> None:
    for seed in range(40):
        view = _random_view(seed)
        table = view.knowledge
        assert isinstance(table, _Table)
        # Make every player's total differ (zero weeks stay zero).
        rng = random.Random(seed)  # noqa: S311 - a repeatable test
        points = {
            p: [v * (1 + rng.random() / 100) if v else 0.0 for v in weeks[:5]] + [rng.random()]
            for p, weeks in table.points.items()
        }
        view = replace(view, knowledge=_Table(points))
        order = list(table.points)
        rng.shuffle(order)
        names = {p: f"n{i:02d}" for i, p in enumerate(order)}
        helper = Helper(min_gain=1.0)
        moves = [(names[c.add], names[c.drop or ""]) for c in helper.claims(view)]
        assert moves == [(c.add, c.drop) for c in helper.claims(_renamed(view, names))]


def test_with_an_open_spot_nobody_is_dropped_and_the_first_best_add_is_claimed() -> None:
    view = _table_view(
        {"starter": _rb(20)}, {"a": _rb(30), "b": _rb(30, 30, 30, 30, 40, 40)}, cap=2
    )
    (first,) = Helper(max_moves=1).claims(view)
    assert (first.add, first.drop) == ("a", None)


def test_gains_that_differ_only_by_rounding_are_equal() -> None:
    """Dropping "1" costs a trillionth of a point more than dropping "2", which is not
    a difference: "1" is worth less to hold, so he goes."""
    view = _table_view(
        {"starter": _rb(20), "1": _rb(20 + 1e-12, 0, 0, 0, 0, 0), "2": _rb(5)},
        {"add": _rb(0, 30, 30, 30, 30, 30)},
    )
    assert Helper().add_value(view, "add")[1] == "1"


@pytest.mark.parametrize(("total", "dollars"), [(100, 12), (200, 24), (1000, 120)])
def test_bids_are_the_same_share_of_any_budget(total: int, dollars: int) -> None:
    assert Helper()._bid(12.0, total, total) == dollars


def test_the_bid_scale_is_the_full_budget_and_the_cap_is_what_is_left() -> None:
    helper = Helper()
    assert helper._bid(12.0, 500, 1000) == 120  # half spent: still the full-budget scale
    assert helper._bid(12.0, 100, 1000) == 50  # never over half of what is left
    assert helper._bid(12.0, 0, 1000) == 0
    assert helper._bid(12.0, None, 1000) == 0  # a waiver-order league


@pytest.mark.parametrize("total", [None, 0, -5])
def test_a_missing_budget_total_counts_as_100(total: int | None) -> None:
    assert Helper()._bid(12.0, 40, total) == 12


def test_the_replay_shows_the_strategy_the_full_budget() -> None:
    stats = make_stats()
    season = make_season(stats, settings={"waiver_type": 2, "waiver_budget": 1000})
    league = ReplayLeague.build(season, stats)
    seen: list[tuple[int | None, int | None]] = []

    class Spy:
        name = "spy"

        def claims(self, view: SeatView) -> list[Claim]:
            seen.append((view.budget, view.budget_total))
            return []

    replay(league, 1, Spy(), Knowledge(stats))
    assert seen
    assert set(seen) == {(1000, 1000)}
