"""``news score-2027`` (#653) on made-up values: the statistics against hand-worked numbers
and planted effects, the plan's reading table row by row, and both tests end to end
through the command line with every refusal. No network and no real result."""

from __future__ import annotations

import csv
import hashlib
import itertools
import json
from collections.abc import Callable
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

import numpy as np
import pytest

from ontheclock.cli import main
from ontheclock.inseason.store import CaptureStore
from ontheclock.news import score2027 as s27
from ontheclock.news.events import parse_event
from ontheclock.news.ranks import parquet_rows
from tests.unit.news.test_ranks import parquet
from tests.unit.news.test_seal import (  # noqa: F401 (pytest fixtures)
    Clock,
    Stamps,
    authority,
    clock,
    stamps,
    tsa,
)

# ------------------------------------------------------------------- by hand


def hand() -> tuple[s27.Floats, s27.Floats, s27.Floats, s27.Ints]:
    """Four weeks of the same three players. Sleeper says 100, 99, 10; the experts rank
    them third, first, second; each scores exactly what the mix says."""
    sleeper = np.array([100.0, 99.0, 10.0] * 4)
    ecr = np.array([3.0, 1.0, 2.0] * 4)
    group = np.repeat(np.arange(4), 3)
    keys = [str(1 + i % 3) for i in range(12)]
    numbers = s27.slot_numbers(keys, sleeper, ecr, group)
    mix = 0.75 * sleeper + 0.25 * numbers
    return sleeper, mix, mix.copy(), group


def test_the_rank_numbers_and_the_mix() -> None:
    sleeper, mix, _, _ = hand()
    assert mix[:3].tolist() == [77.5, 99.25, 32.25]
    assert mix.tolist() == mix[:3].tolist() * 4
    assert sleeper.tolist()[:3] == [100.0, 99.0, 10.0]


def test_equal_ranks_go_to_the_higher_projection_then_the_lower_id() -> None:
    numbers = s27.slot_numbers(
        ["10", "9", "3"],
        np.array([50.0, 50.0, 80.0]),
        np.array([1.0, 1.0, 1.0]),
        np.zeros(3, dtype=np.int64),
    )
    assert numbers.tolist() == [50.0, 50.0, 80.0]  # "3" first, then "9" before "10"
    order = s27.slot_numbers(
        ["10", "9"],
        np.array([50.0, 40.0]),
        np.array([2.0, 1.0]),
        np.zeros(2, dtype=np.int64),
    )
    assert order.tolist() == [40.0, 50.0]


def test_the_control_hands_the_versions_numbers_out_in_sleepers_order() -> None:
    sleeper, mix, _, group = hand()
    control = s27.reshaped(sleeper, mix, group)
    assert control[:3].tolist() == [99.25, 77.5, 32.25]
    assert sorted(control.tolist()) == sorted(mix.tolist())


def test_the_verdict_by_hand() -> None:
    sleeper, mix, y, group = hand()
    cell = group * 1000 + np.tile([0, 0, 0], 4)
    found = s27.judge(
        sleeper, mix, y, clusters=(group,), group=group, cell=cell, seeds=(1, 2), draws=200
    )
    # Sleeper's errors are 22.5, 0.25 and 22.25 points; the version's are 0
    assert round(found.sleeper, 4) == 333.7917
    assert round(found.change, 4) == -333.7917
    assert [(round(a, 4), round(b, 4)) for a, b in found.ranges] == [(-333.7917, -333.7917)]
    # the control gets two players 21.75 points wrong, the third right
    assert round(found.against_reshaped, 4) == -315.375
    assert found.shown


def test_the_dealt_changes_by_hand() -> None:
    sleeper, version = np.array([10.0, 20.0]), np.array([12.0, 20.0])
    actual = np.array([12.0, 20.0])
    cell = np.zeros(2, dtype=np.int64)
    dealt = s27.dealt_changes(sleeper, version, actual, cell, np.random.default_rng(1), 1000, 64)
    # kept: (0 - 4 + 0 - 0) / 2; swapped: (4 - 4 + 4 - 0) / 2
    assert sorted(set(dealt.tolist())) == [-2.0, 2.0]
    assert 400 < int((dealt == -2.0).sum()) < 600
    apart = s27.dealt_changes(sleeper, version, actual, np.arange(2), np.random.default_rng(1), 10)
    assert apart.tolist() == [-2.0] * 10  # nobody to swap with


def test_shifts_stay_inside_their_cell() -> None:
    sleeper = np.array([1.0, 2.0, 3.0, 4.0])
    version = sleeper + np.array([1.0, 1.0, 100.0, 100.0])
    cell = np.array([1, 1, 0, 0])
    dealt = s27.dealt_changes(sleeper, version, version, cell, np.random.default_rng(1), 50)
    # a swap inside a cell changes nothing here, so every deal is the version itself
    assert set(dealt.tolist()) == {float(s27.error_change(sleeper, version, version).mean())}


def test_whole_clusters_are_resampled() -> None:
    change = np.array([-1.0, -1.0, 3.0, 3.0])
    weight = np.ones(4)
    together = s27.resampled_range(
        change, weight, np.zeros(4, dtype=np.int64), np.random.default_rng(1), 500
    )
    assert together == (1.0, 1.0)
    apart = s27.resampled_range(change, weight, np.arange(4), np.random.default_rng(1), 500)
    assert apart[0] < 1.0 < apart[1]
    heavy = s27.resampled_range(
        change, np.array([3.0, 3.0, 1.0, 1.0]), np.zeros(4, dtype=np.int64),
        np.random.default_rng(1), 10,
    )  # fmt: skip
    assert heavy == (0.0, 0.0)


def test_the_preseason_verdict_by_hand() -> None:
    """Twelve players, a team and a position to each three; the sealed version is exactly
    what happens."""
    ids = tuple(str(i) for i in range(12))
    sleeper, mix, y, _ = hand()
    pool = s27.Pool(
        2027,
        ids,
        tuple(p for p in s27.POSITIONS for _ in range(3)),
        tuple(t for t in ("KC", "BUF", "PHI", "DAL") for _ in range(3)),
        (0,) * 12,
        {"sleeper": sleeper, "sleeper-news-ranks": mix},
    )
    # player 2 of each three played 3 games, the others 17
    games = {p: 3 if int(p) % 3 == 2 else 17 for p in ids}
    results = s27.SeasonResults(dict(zip(ids, y.tolist(), strict=True)), games)
    data = s27.assemble([pool], [results])
    found = s27.judge_preseason(data, "sleeper-news-ranks", 10_000)
    assert round(found.change, 4) == -333.7917
    assert [(round(a, 4), round(b, 4)) for a, b in found.ranges] == [(-333.7917, -333.7917)]
    assert round(found.against_reshaped, 4) == -315.375
    assert found.shown
    # every way the three changes of each position can be dealt: the 2.0% point
    shift, sleeper3, y3 = mix[:3] - sleeper[:3], sleeper[:3], y[:3]
    one = [
        ((sleeper3 + shift[list(order)] - y3) ** 2 - (sleeper3 - y3) ** 2).sum()
        for order in itertools.permutations(range(3))
    ]
    every = [sum(four) / 12 for four in itertools.product(one, repeat=4)]
    assert round(found.dealt_limit, 4) == round(
        float(np.percentile(every, 2.0, method="inverted_cdf")), 4
    )
    assert found.level == s27.PRESEASON_LEVEL == 2.0
    # two players of each three have 4 games: 22.5 and 0.25 points out under Sleeper
    change, _, _, count = s27.per_game(data, "sleeper-news-ranks", 100)
    assert (round(change, 4), count) == (round(-(22.5**2 + 0.25**2) / 2, 4), 8)


# ------------------------------------------------------------------- the fixed rules


def test_the_plans_constants() -> None:
    """Spelled out again: the file is frozen by its hash, so a slip can't be repaired."""
    assert (s27.SCRIPT_VERSION, s27.RANK_SHARE, s27.DRAWS) == ("score2027_v1", 0.25, 10_000)
    assert (s27.WEEKLY_SEEDS, s27.SEASON_SEEDS) == ((4261, 4262), (4263, 4264))
    assert (s27.NEIGHBOURS, s27.RANGE_GAIN, s27.FIRST_SEASON) == (6, 0.3, 2027)
    assert (tuple(range(2, 18)), 12) == (s27.WEEKS, s27.MIN_WEEKS)
    assert s27.TOP == {"QB": 36, "RB": 90, "WR": 110, "TE": 40}
    assert (tuple(range(1, 19)), 200.0, (60, 120)) == (s27.SEASON_WEEKS, s27.MAX_ADP, s27.BANDS)
    assert (s27.MIN_GAMES, s27.GAMES, s27.MIN_PLAYED) == (4, 17, 200)
    assert s27.MAIN_ORDER == ("sleeper-news-ranks", "sleeper-ranks", "sleeper-news")
    days = {(c.month, c.day): (d.month, d.day) for c, d in s27.PLAN.items()}
    assert days == {(7, 16): (7, 23), (8, 13): (8, 20), (8, 27): (9, 7)}


def uneven() -> tuple[s27.Floats, s27.Floats, s27.Floats, s27.Ints]:
    rng = np.random.default_rng(11)
    sleeper = rng.uniform(20, 300, 60)
    version = sleeper + rng.normal(0, 20, 60)
    actual = sleeper + rng.normal(0, 40, 60)
    return sleeper, version, actual, rng.integers(0, 7, 60)


def test_each_draw_takes_its_own_seed_and_the_range_is_95_percent() -> None:
    sleeper, version, actual, cluster = uneven()
    found = s27.judge(
        sleeper,
        version,
        actual,
        clusters=(cluster,),
        group=cluster,
        cell=cluster,
        seeds=(5, 6),
        draws=400,
    )
    change = (version - actual) ** 2 - (sleeper - actual) ** 2
    sizes = np.bincount(cluster)
    drawn = np.random.default_rng(5).multinomial(7, np.full(7, 1 / 7), 400)
    means = drawn @ np.bincount(cluster, change) / (drawn @ sizes)
    assert len(found.ranges) == 1
    assert list(found.ranges[0]) == pytest.approx(np.percentile(means, [2.5, 97.5]).tolist())
    dealt = s27.dealt_changes(sleeper, version, actual, cluster, np.random.default_rng(6), 400)
    assert found.dealt_limit == pytest.approx(float(np.percentile(dealt, 2.5)))


def test_the_weights_are_resampled_with_their_clusters() -> None:
    change = np.array([-4.0, 1.0, 2.0, 6.0])
    weight = np.array([10.0, 1.0, 2.0, 1.0])
    cluster = np.arange(4)
    found = s27.resampled_range(change, weight, cluster, np.random.default_rng(8), 300)
    drawn = np.random.default_rng(8).multinomial(4, np.full(4, 0.25), 300)
    means = drawn @ (change * weight) / (drawn @ weight)
    assert found == pytest.approx(tuple(np.percentile(means, [2.5, 97.5])))


def test_the_two_tests_use_the_plans_seeds() -> None:
    sleeper, version, actual, cluster = uneven()
    weekly = s27.Scored(sleeper, version, actual, cluster, cluster, cluster % 4, cluster * 0)
    season = s27.Preseason(
        (), actual, actual, cluster, cluster % 4, cluster % 4
    )  # arms come from the pools
    for found, seeds, clusters, group, cell in (
        (s27.judge_weekly(weekly, 200), (4261, 4262), (weekly.player, weekly.week),
         weekly.group, weekly.cell),
    ):  # fmt: skip
        same = s27.judge(
            sleeper,
            version,
            actual,
            clusters=clusters,
            group=group,
            cell=cell,
            seeds=seeds,
            draws=200,
        )
        assert found == same
    pool = s27.Pool(
        2027,
        tuple(str(i) for i in range(60)),
        ("RB",) * 60,
        ("KC",) * 60,
        (0,) * 60,
        {"sleeper": sleeper, "x": version},
    )
    data = s27.Preseason((pool,), season.y, season.games, season.team, season.position, season.cell)
    assert s27.judge_preseason(data, "x", 200) == s27.judge(
        sleeper,
        version,
        actual,
        clusters=(cluster,),
        group=cluster % 4,
        cell=cluster % 4,
        seeds=(4263, 4264),
        draws=200,
        level=2.0,
    )
    assert s27.judge_preseason(data, "x", 200).level == 2.0
    assert found.level == 2.5  # the weekly test keeps its own


def week_of(ids: tuple[str, ...], positions: tuple[str, ...]) -> s27.WeekPlayers:
    count = len(ids)
    return s27.WeekPlayers(
        2,
        date(2027, 9, 17),
        friday(2),
        ids,
        positions,
        tuple(float(100 - i) for i in range(count)),
        tuple(float(count - i) for i in range(count)),
        (False,) * count,
    )


def test_only_players_who_played_are_scored_and_mixed() -> None:
    players = week_of(("1", "2", "3"), ("RB", "RB", "RB"))
    result = s27.Week({"1": 9.0, "2": 50.0, "3": 7.0}, frozenset({"1", "3"}))
    scored = s27.score_weeks([(2027, players, result)])
    assert scored.y.tolist() == [9.0, 7.0]
    # between the two who played, the experts have them the other way round
    assert scored.version.tolist() == [0.75 * 100 + 0.25 * 98, 0.75 * 98 + 0.25 * 100]


def test_neighbours_are_six_and_never_cross_a_week_or_position() -> None:
    ids = tuple(str(i) for i in range(14))
    players = week_of(ids, ("RB",) * 7 + ("WR",) * 7)
    result = s27.Week(dict.fromkeys(ids, 1.0), frozenset(ids))
    scored = s27.score_weeks([(2027, players, result), (2027, players, result)])
    cells = scored.cell.tolist()
    assert [cells.count(c) for c in dict.fromkeys(cells)] == [6, 1] * 4


def test_a_game_of_zero_is_not_played_and_other_seasons_are_refused(tmp_path: Path) -> None:
    results_week(tmp_path, 3, {"1": 5.0})
    path = tmp_path / "2027-w03.json"
    rows = json.loads(path.read_text())
    rows[0]["stats"] = {"gp": 0.0, "pts_ppr": 0.0}
    path.write_text(json.dumps(rows))
    found = s27.load_week(tmp_path, 2027, 3)
    assert "1" in found.points
    assert "1" not in found.played
    for wrong in ({"season": "2026"}, {"week": 4}):
        path.write_text(json.dumps([rows[0] | wrong, *rows[1:]]))
        with pytest.raises(s27.ScoreError, match="is not week 3 of 2027"):
            s27.load_week(tmp_path, 2027, 3)


def test_only_the_seasons_regular_games_are_in_the_schedule(tmp_path: Path) -> None:
    path = schedule(tmp_path / "games.csv")
    with path.open("a", encoding="utf-8", newline="") as handle:
        csv.writer(handle).writerow([2027, "PRE", 2, "2027-09-18", "13:00", "KC", "BUF"])
    games = s27.load_schedule(path, 2027)
    assert len(games) == 54
    assert {g.week for g in games} == set(range(1, 19))


def test_no_more_than_the_top_are_taken_by_rank_alone(tmp_path: Path) -> None:
    week_test = Weekly(tmp_path)
    store = CaptureStore(week_test.captures, min_free_bytes=0)
    ids = [str(100 + i) for i in range(37)]
    rows = projection_rows(2, {p: 10.0 for p in ids})
    for row in rows:
        row["team"], row["player"] = "KC", {"position": "QB"}
    store.record("week-projections", "2027/w02", rows, friday(2), rows=len(rows))
    # the first in line has no projection: nobody moves up into the top
    ranked = [(float(i + 1), p) for i, p in enumerate(["0", *ids])]
    scrapes = {friday(2).date(): {p: ranked if p == "QB" else [] for p in s27.POSITIONS}}
    games = s27.load_schedule(week_test.schedule, 2027)
    found = s27.week_players(2027, 2, games, scrapes, store)
    assert isinstance(found, s27.WeekPlayers)
    assert found.ids == tuple(ids[:35])


def test_the_draft_positions_that_count_and_their_bands() -> None:
    adps = {"1": 0.0, "2": 1.0, "3": 60.0, "4": 60.5, "5": 120.0, "6": 120.5, "7": 200.0}
    adps |= {"8": 200.5}
    rows = [
        {"player_id": p, "player": {"position": "RB"}, "stats": {"pts_ppr": 10.0, "adp_ppr": a}}
        for p, a in adps.items()
    ]
    seal = s27.Seal(CUTOFFS[-1], {"sleeper": json.dumps(rows).encode()}, ("sleeper",), {})
    pool = s27.seal_pool(seal)
    assert pool.ids == ("2", "3", "4", "5", "6", "7")
    assert pool.bands == (0, 0, 1, 1, 2, 2)


def test_a_drafted_player_without_a_projection_counts_as_zero() -> None:
    hurt = {"player_id": "1", "player": {"position": "RB"}, "stats": {"adp_ppr": 70.0}}
    body = json.dumps([hurt]).encode()
    pool = s27.seal_pool(s27.Seal(CUTOFFS[-1], dict.fromkeys(FULL, body), FULL, {}))
    assert [pool.points[arm].tolist() for arm in FULL] == [[0.0]] * 4
    report = {"events": [{"id": "x", "class": "injury", "playerId": "1", "status": "applied"}]}
    files = {"sleeper": body, "sleeper-news": body}
    files |= {"report": json.dumps(report).encode(), "events": b"[]"}
    seal = s27.Seal(CUTOFFS[-1], files, FULL, {})
    lines = s27._news_lines(seal, s27.SeasonResults({"1": 8.0}, {"1": 1}))
    assert "actual minus Sleeper +8.0, actual minus sleeper-news +8.0" in lines[0]
    assert s27._taken_in([seal, seal]) == []


def two_seasons() -> list[s27.Pool]:
    return [
        s27.Pool(
            season,
            ("1", "2"),
            ("RB", "RB"),
            ("KC", "KC"),
            (0, 1),
            {"sleeper": np.array([10.0, 20.0]), "x": np.array([11.0, 21.0])},
        )
        for season in (2027, 2028)
    ]


def test_seasons_bands_and_missing_players_stay_apart() -> None:
    results = [s27.SeasonResults({"1": 30.0}, {"1": 4}), s27.SeasonResults({"2": 9.0}, {"2": 3})]
    data = s27.assemble(two_seasons(), results)
    assert data.y.tolist() == [30.0, 0.0, 0.0, 9.0]
    assert data.team.tolist() == [0, 0, 1, 1]
    assert data.position.tolist() == [0, 0, 1, 1]
    assert len(set(data.cell.tolist())) == 4  # season, position and band


def test_points_per_game_needs_four_games_and_weighs_by_games() -> None:
    results = [
        s27.SeasonResults({"1": 8.0, "2": 16.0}, {"1": 4, "2": 8}),
        s27.SeasonResults({"1": 6.0, "2": 9.0}, {"1": 3, "2": 3}),
    ]
    data = s27.assemble(two_seasons(), results)
    change, _, _, count = s27.per_game(data, "x", 50)
    assert count == 2
    # both score 2 a game, 34 over 17: (11-34)^2 - (10-34)^2 and (21-34)^2 - (20-34)^2
    assert change == pytest.approx((4 * (529 - 576) + 8 * (169 - 196)) / 12)


# ------------------------------------------------------------------- dummies and luck


def made_up_season(
    rng: np.random.Generator, players: int = 120
) -> tuple[s27.Floats, s27.Floats, s27.Ints, s27.Ints]:
    """Sleeper's numbers, results around 0.85 of them (so shrinking them helps), the
    position and the team of each player."""
    sleeper = rng.uniform(20, 300, players)
    actual = np.clip(0.85 * sleeper + rng.normal(0, 50, players), 0, None)
    position = rng.integers(0, 4, players)
    team = rng.integers(0, 32, players)
    return sleeper, actual, position, team


def judged(
    sleeper: s27.Floats,
    version: s27.Floats,
    actual: s27.Floats,
    position: s27.Ints,
    team: s27.Ints,
    draws: int = 500,
) -> s27.Verdict:
    rank = np.argsort(np.argsort(-sleeper))
    return s27.judge(
        sleeper,
        version,
        actual,
        clusters=(team,),
        group=position,
        cell=position * 1000 + rank // 6,
        seeds=(1, 2),
        draws=draws,
    )


def scaled(s: s27.Floats, p: s27.Ints) -> s27.Floats:
    return 0.9 * s


def pulled(s: s27.Floats, p: s27.Ints) -> s27.Floats:
    means = np.array([s[p == q].mean() for q in range(4)])
    return 0.9 * s + 0.1 * means[p]


def one_position_cut(s: s27.Floats, p: s27.Ints) -> s27.Floats:
    return np.where(p == 1, 0.9 * s, s)


@pytest.mark.parametrize("dummy", [scaled, pulled, one_position_cut])
def test_a_dummy_that_only_changes_the_level_never_passes(
    dummy: Callable[[s27.Floats, s27.Ints], s27.Floats],
) -> None:
    rng = np.random.default_rng(3)
    helped = 0
    for _ in range(20):
        sleeper, actual, position, team = made_up_season(rng)
        found = judged(sleeper, dummy(sleeper, position), actual, position, team, 100)
        helped += found.change < 0
        assert found.against_reshaped == 0.0
        assert not found.shown
    assert helped > 10  # it does lower the error, and still does not pass


def test_no_real_effect_is_rarely_shown() -> None:
    rng = np.random.default_rng(4)
    shown = 0
    for _ in range(400):
        sleeper, actual, position, team = made_up_season(rng)
        version = sleeper + rng.normal(0, 15, len(sleeper))
        shown += judged(sleeper, version, actual, position, team, 200).shown
    assert shown <= 16


def test_a_large_planted_effect_is_found() -> None:
    rng = np.random.default_rng(5)
    for _ in range(5):
        sleeper, _, position, team = made_up_season(rng)
        version = sleeper + rng.normal(0, 30, len(sleeper))
        actual = version + rng.normal(0, 10, len(sleeper))
        assert judged(sleeper, version, actual, position, team).shown


# ------------------------------------------------------------------- the reading table


def verdict(
    change: float = -1.0,
    ranges: tuple[tuple[float, float], ...] = ((-2.0, -0.1),),
    control: float = -1.0,
    limit: float = 0.0,
) -> s27.Verdict:
    return s27.Verdict(change, 40.0, ranges, control, limit)


@pytest.mark.parametrize(
    "found",
    [
        verdict(ranges=((-2.0, 0.1),)),
        verdict(ranges=((-2.0, -0.1), (-2.0, 0.0))),
        verdict(control=0.0),
        verdict(limit=-1.5),
    ],
)
def test_each_condition_is_needed(found: s27.Verdict) -> None:
    assert verdict().shown
    assert not found.shown
    assert found.lines(("players", "weeks")[: len(found.ranges)])[-1] == "verdict: not shown"


@pytest.mark.parametrize(
    ("found", "text"),
    [
        (verdict(), "Weekly shown"),
        (verdict(ranges=((0.1, 2.0),)), "closed for good"),
        (verdict(ranges=((-0.3, 0.2),)), "once more in 2028"),
        (verdict(ranges=((-0.29, 0.2),)), "number stays. Closed"),
        (verdict(ranges=((-0.5, 0.2), (-0.2, 0.2))), "number stays. Closed"),
        (verdict(ranges=((0.1, 2.0), (-0.5, 0.2))), "number stays. Closed"),
    ],
)
def test_every_weekly_row(found: s27.Verdict, text: str) -> None:
    assert text in s27.weekly_reading(found, False)


@pytest.mark.parametrize(
    ("found", "text"),
    [
        (verdict(), "Weekly shown"),
        (verdict(ranges=((0.1, 2.0),)), "closed for good"),
        (verdict(ranges=((-0.5, 0.2),)), "not shown in the 2028 look"),
        (verdict(ranges=((-0.1, 0.2),)), "not shown in the 2028 look"),
    ],
)
def test_the_weekly_second_look_has_no_third(found: s27.Verdict, text: str) -> None:
    said = s27.weekly_reading(found, True)
    assert text in said
    assert "once more" not in said


@pytest.mark.parametrize("change", [-1.0, 1.0])
def test_the_preseason_second_look_has_no_third(change: float) -> None:
    lost = verdict(change=change, ranges=((-2.0, 3.0),))
    said = s27.preseason_reading(lost, "sleeper-news-ranks", {"sleeper-news": -1.0}, True)
    assert "2028 look not shown: no third season" in said
    assert "sealed again" not in said


BOTH = "sleeper-news-ranks"


def test_a_fallback_main_version_closes_only_itself() -> None:
    higher = verdict(change=1.0, ranges=((-2.0, 3.0),))
    text = s27.preseason_reading(higher, "sleeper-ranks", {"sleeper-news": -1.0}, False)
    assert "sleeper-ranks stays off and is not sealed again" in text
    assert "not judged" in text
    shown = s27.preseason_reading(verdict(), "sleeper-news", {"sleeper-ranks": 2.0}, False)
    assert "Left out" not in shown


def test_every_preseason_row() -> None:
    shown = s27.preseason_reading(verdict(), BOTH, {"sleeper-news": -1.0}, False)
    assert "replay's range is not all below 0" in shown
    assert "Left out" not in shown
    half = s27.preseason_reading(
        verdict(), BOTH, {"sleeper-ranks": 2.0, "sleeper-news": -1.0}, False
    )
    assert half.endswith("Left out, it made the error bigger: sleeper-ranks.")
    lower = verdict(ranges=((-2.0, 0.5),))
    assert "same versions are sealed again" in s27.preseason_reading(lower, BOTH, {}, False)
    higher = verdict(change=1.0, ranges=((-2.0, 3.0),))
    again = s27.preseason_reading(higher, BOTH, {"sleeper-ranks": -1.0, "sleeper-news": 1.0}, False)
    assert "only sleeper-ranks is sealed again" in again
    closed = s27.preseason_reading(higher, BOTH, {"sleeper-ranks": 1.0, "sleeper-news": 0.0}, False)
    assert "news agents stop" in closed
    assert "no third season" in s27.preseason_reading(higher, BOTH, {}, True)
    assert "Preseason shown" in s27.preseason_reading(verdict(), BOTH, {}, True)


# ------------------------------------------------------------------- the weekly test

RANKED = {"QB": ["11", "12", "13"], "RB": ["21", "22", "23"]}
RANKED |= {"WR": ["31", "32", "33"], "TE": ["41", "42", "43"]}
PLAYERS = [p for players in RANKED.values() for p in players]
POSITION = {p: position for position, players in RANKED.items() for p in players}
TEAMS = {p: ["KC", "BUF", "PHI"][int(p) % 10 - 1] for p in PLAYERS}
SLEEPER = {p: (17.0, 16.0, 5.0)[int(p) % 10 - 1] for p in PLAYERS}
# the experts have them in reverse, so the rank numbers are 5, 16, 17
MIXED = {p: (14.0, 16.0, 8.0)[int(p) % 10 - 1] for p in PLAYERS}
PAGES = {"QB": "qb", "RB": "ppr-rb", "WR": "ppr-wr", "TE": "ppr-te"}


def sunday(week: int) -> date:
    return date(2027, 9, 12) + timedelta(weeks=week - 1)


def friday(week: int) -> datetime:
    return datetime.combine(sunday(week) - timedelta(days=2), datetime.min.time(), UTC)


def schedule(path: Path) -> Path:
    with path.open("w", encoding="utf-8", newline="") as handle:
        out = csv.writer(handle)
        out.writerow(
            ["season", "game_type", "week", "gameday", "gametime", "home_team", "away_team"]
        )
        for week in range(1, 19):
            out.writerow([2027, "REG", week, sunday(week), "13:00", "KC", "BUF"])
            out.writerow([2027, "REG", week, sunday(week), "16:25", "PHI", "LA"])
            out.writerow(
                [2027, "REG", week, sunday(week) - timedelta(days=3), "20:15", "NE", "NYJ"]
            )
        out.writerow([2027, "POST", 19, "2028-01-15", "13:00", "KC", "BUF"])
        out.writerow([2026, "REG", 1, "2026-09-13", "13:00", "KC", "BUF"])
    return path


def projection_rows(week: int, points: dict[str, float]) -> list[dict[str, Any]]:
    return [
        {
            "player_id": p,
            "season": "2027",
            "week": week,
            "team": TEAMS.get(p, "NE"),
            "category": "proj",
            "player": {
                "position": POSITION.get(p, "RB"),
                "injury_status": "Questionable" if p.endswith("1") else None,
            },
            "stats": {"pts_ppr": value},
        }
        for p, value in points.items()
    ]


def wp_rows(week: int, scraped: date) -> list[dict[str, Any]]:
    """The experts have each position in the reverse of Sleeper's order."""
    out = [
        {
            "ecr_type": "wp",
            "fp_page": f"/nfl/rankings/{PAGES[position]}.php",
            "scrape_date": scraped.isoformat(),
            "id": f"fp{player}",
            "pos": position,
            "ecr": float(3 - number),
            "player": player,
        }
        for position, players in RANKED.items()
        for number, player in enumerate(players)
    ]
    return out


def results_week(folder: Path, week: int, points: dict[str, float], season: int = 2027) -> None:
    folder.mkdir(exist_ok=True)
    everyone = points | {str(i): 1.0 for i in range(5000, 5200)}
    rows = [
        {
            "player_id": p,
            "season": str(season),
            "week": week,
            "category": "stat",
            "stats": {"gp": 1.0, "pts_ppr": value},
        }
        for p, value in everyone.items()
    ]
    (folder / f"{season}-w{week:02d}.json").write_text(json.dumps(rows), encoding="utf-8")


class Weekly:
    def __init__(self, root: Path) -> None:
        self.captures = root / "captures"
        self.results = root / "results"
        self.schedule = schedule(root / "games.csv")
        self.ranks = root / "r.parquet"
        self.ids = root / "ids.csv"
        lines = ["fantasypros_id,sleeper_id", *(f"fp{p},{p}" for p in PLAYERS)]
        self.ids.write_text("\n".join(lines) + "\n", encoding="utf-8")

    def make(self, weeks: range = range(2, 18), actual: dict[str, float] | None = None) -> None:
        store = CaptureStore(self.captures, min_free_bytes=0)
        ranked: list[dict[str, Any]] = []
        for week in weeks:
            ranked += wp_rows(week, friday(week).date())
            before = friday(week) + timedelta(hours=12)
            store.record(
                "week-projections",
                f"2027/w{week:02d}",
                projection_rows(week, SLEEPER),
                before,
                rows=len(SLEEPER),
            )
            # after the cut-off (Saturday 00:00): never used
            late = {p: value + 50 for p, value in SLEEPER.items()}
            store.record(
                "week-projections",
                f"2027/w{week:02d}",
                projection_rows(week, late),
                friday(week) + timedelta(days=1, hours=1),
                rows=len(late),
            )
        parquet(self.ranks, ranked)
        for week in weeks:
            results_week(self.results, week, actual or MIXED)

    def run(self, *more: str) -> int:
        args = ["news", "score-2027", "weekly", "--captures", str(self.captures)]
        args += ["--ranks", str(self.ranks), "--ids", str(self.ids)]
        args += ["--schedule", str(self.schedule), "--results", str(self.results)]
        return main([*args, *more])


@pytest.fixture
def few_draws(monkeypatch: pytest.MonkeyPatch) -> None:
    real = s27.weekly
    monkeypatch.setattr(s27, "weekly", lambda request, say: real(request, say, draws=300))
    pre = s27.preseason
    monkeypatch.setattr(
        s27,
        "preseason",
        lambda request, say, authorities, now: pre(request, say, authorities, now, draws=300),
    )


@pytest.fixture
def week_test(tmp_path: Path, few_draws: None) -> Weekly:
    return Weekly(tmp_path)


def test_the_weekly_test_end_to_end(week_test: Weekly, capsys: pytest.CaptureFixture[str]) -> None:
    week_test.make()
    assert week_test.run() == 0
    out = capsys.readouterr().out
    assert f"score2027_v1 sha256:{s27.sha256_of(Path(s27.__file__))}" in out
    for path in (week_test.ranks, week_test.ids, week_test.schedule):
        assert f"input {path.name} sha256:{hashlib.sha256(path.read_bytes()).hexdigest()}" in out
    assert "input 2027-w02.json sha256:" in out
    assert "2027 week 2: ranks of 2027-09-17, Sleeper saved 2027-09-17T12:00:00+00:00" in out
    assert "3 QB, 3 RB, 3 WR, 3 TE" in out
    assert "192 player-weeks" in out
    # per position Sleeper is 3, 0 and 3 points out and the mix is exact
    assert "Sleeper's squared error 6.00, change -6.00" in out
    # Sleeper's order with the mix's numbers is 2 points out for two of the three
    assert "against the reshaped control -2.67" in out
    assert "verdict: SHOWN" in out
    assert "Weekly shown" in out
    assert "  TE: -6.00 (48 player-weeks)" in out
    # player 11 of each position is listed as hurt in the copy used
    assert "  with an injury status: -9.00 (64 player-weeks)" in out
    assert "  without one: -4.50 (128 player-weeks)" in out
    assert week_test.run() == 0
    assert capsys.readouterr().out == out


@pytest.mark.parametrize(("first", "second"), [(2027, False), (2026, True)])
def test_a_season_after_the_first_is_the_second_look(
    week_test: Weekly,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    first: int,
    second: bool,
) -> None:
    week_test.make()
    monkeypatch.setattr(s27, "FIRST_SEASON", first)
    monkeypatch.setattr(s27, "weekly_reading", lambda found, look: f"second look: {look}")
    assert week_test.run() == 0
    assert f"second look: {second}" in capsys.readouterr().out


def test_check_opens_no_results_file(
    week_test: Weekly, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    week_test.make()

    def forbidden(*args: object) -> None:
        raise AssertionError("a results file was opened")

    monkeypatch.setattr(s27, "load_week", forbidden)
    assert week_test.run("--check") == 0
    out = capsys.readouterr().out
    assert "--check: no results file was opened" in out
    assert "verdict" not in out


def test_fewer_than_twelve_weeks_gives_no_verdict(
    week_test: Weekly, capsys: pytest.CaptureFixture[str]
) -> None:
    week_test.make(range(2, 13))
    assert week_test.run() == 0
    out = capsys.readouterr().out
    assert "2027 week 13: does not count: no rank scrape in time" in out
    assert "2027: 11 weeks count, 12 are needed: no verdict" in out
    assert "verdict: " not in out


def test_a_week_with_only_a_later_copy_does_not_count(
    week_test: Weekly, capsys: pytest.CaptureFixture[str]
) -> None:
    week_test.make()
    manifest = week_test.captures / "manifest.jsonl"
    store = CaptureStore(week_test.captures, min_free_bytes=0)
    games = s27.load_schedule(week_test.schedule, 2027)
    rows = parquet_rows(week_test.ranks.read_bytes(), "wp")
    scrapes = s27.rank_scrapes(rows, {f"fp{p}": p for p in PLAYERS})
    lines = manifest.read_text().splitlines()
    assert len(lines) == 32
    assert isinstance(s27.week_players(2027, 2, games, scrapes, store), s27.WeekPlayers)
    empty = CaptureStore(week_test.captures.parent / "later", min_free_bytes=0)
    empty.record(
        "week-projections",
        "2027/w02",
        projection_rows(2, SLEEPER),
        friday(2) + timedelta(days=1),  # exactly the cut-off
        rows=12,
    )
    found = s27.week_players(2027, 2, games, scrapes, empty)
    assert found == "no Sleeper copy before 2027-09-18T00:00:00+00:00"


def test_who_is_in_a_week(tmp_path: Path) -> None:
    week_test = Weekly(tmp_path)
    games = s27.load_schedule(week_test.schedule, 2027)
    assert games[0].kickoff == datetime(2027, 9, 12, 17, 0, tzinfo=UTC)
    assert games[1].teams == ("PHI", "LAR")
    store = CaptureStore(week_test.captures, min_free_bytes=0)
    points = SLEEPER | {"13": 0.0, "21": 9.0, "99": 30.0}
    rows = projection_rows(2, points)
    rows[PLAYERS.index("21")]["team"] = "NE"  # played on Thursday, before the scrape
    store.record("week-projections", "2027/w02", rows, friday(2), rows=len(rows))
    day = friday(2).date()
    ranked = s27.rank_scrapes(wp_rows(2, day), {f"fp{p}": p for p in PLAYERS})
    found = s27.week_players(2027, 2, games, ranked, store)
    assert isinstance(found, s27.WeekPlayers)
    # no QB 13 (no points), no RB 21 (kicked off), nobody unranked
    assert found.ids == ("12", "11", "23", "22", "33", "32", "31", "43", "42", "41")


def test_the_scrape_of_a_week() -> None:
    games = [
        s27.Game(1, date(2027, 9, 9), friday(1), ("NE", "NYJ")),
        s27.Game(1, date(2027, 9, 12), friday(1), ("KC", "BUF")),
        s27.Game(1, date(2027, 9, 13), friday(1), ("PHI", "LAR")),
        s27.Game(2, date(2027, 9, 19), friday(2), ("KC", "BUF")),
        s27.Game(2, date(2027, 9, 19), friday(2), ("PHI", "LAR")),
        s27.Game(2, date(2027, 9, 20), friday(2), ("NE", "NYJ")),
    ]
    days = [date(2027, 9, d) for d in (10, 13, 17, 19, 20)]
    assert s27.week_scrape(games, 2, days) == date(2027, 9, 19)  # not Monday's
    assert s27.week_scrape(games, 2, days[:2]) is None  # nothing since week 1 ended


def test_only_the_four_positions_own_pages_are_ranks() -> None:
    good = wp_rows(2, date(2027, 9, 17))[0]
    rows = [
        good,
        good | {"fp_page": "/nfl/rankings/ppr-flex.php"},
        good | {"ecr_type": "ro"},
        good | {"pos": "DB"},
        good | {"ecr": "nan"},
        good | {"scrape_date": "soon"},
        good | {"id": "unknown"},
    ]
    found = s27.rank_scrapes(rows, {"fp11": "11"})
    assert found == {date(2027, 9, 17): {"QB": [(3.0, "11"), (3.0, "")]}}


@pytest.mark.parametrize(
    ("damage", "message"),
    [
        ("missing", "week 5 of 2027 is missing from the results"),
        ("short", "has only 12 players with a game"),
        ("other", "is not week 5 of 2027's results"),
        ("twice", "lists player 11 twice"),
    ],
)
def test_a_bad_results_folder_is_refused(
    week_test: Weekly, capsys: pytest.CaptureFixture[str], damage: str, message: str
) -> None:
    week_test.make()
    path = week_test.results / "2027-w05.json"
    rows = json.loads(path.read_text())
    if damage == "missing":
        path.unlink()
    elif damage == "short":
        path.write_text(json.dumps(rows[:12]))
    elif damage == "other":
        path.write_text(json.dumps([rows[0] | {"category": "proj"}, *rows[1:]]))
    else:
        path.write_text(json.dumps([*rows, rows[0]]))
    assert week_test.run() == 1
    assert message in capsys.readouterr().err


def test_broken_weekly_inputs_are_refused(
    week_test: Weekly, capsys: pytest.CaptureFixture[str]
) -> None:
    assert week_test.run() == 1
    assert "has no manifest.jsonl" in capsys.readouterr().err
    week_test.make()
    manifest = week_test.captures / "manifest.jsonl"
    lines = manifest.read_text().splitlines()
    manifest.write_text("\n".join(lines[1:]) + "\n")
    assert week_test.run() == 1
    assert "the captures:" in capsys.readouterr().err
    manifest.write_text("\n".join(lines) + "\n")
    assert week_test.run("--season", "2029") == 1
    assert "holds no 2029 regular season" in capsys.readouterr().err


def test_two_seasons_are_pooled_for_the_second_look(
    week_test: Weekly, capsys: pytest.CaptureFixture[str]
) -> None:
    week_test.make()
    assert week_test.run("--season", "2027", "--season", "2028", "--check") == 1
    assert "holds no 2028 regular season" in capsys.readouterr().err


# ------------------------------------------------------------------- the preseason test

CUTOFFS = sorted(s27.PLAN)
SKILL = {"1": "QB", "2": "RB", "3": "WR", "4": "TE"}
TEAM_CODES = ["KC", "BUF", "PHI", "DAL", "SF", "DET"]
POOL = [f"{p}{n:02d}" for p in SKILL for n in range(12)]
BASE = {p: 300.0 - 15 * int(p[1:]) for p in POOL}
NEWS = BASE | {"200": 200.0, "305": 100.0}
FULL = ("sleeper", "sleeper-news", "sleeper-ranks", "sleeper-news-ranks")


def arm_rows(points: dict[str, float]) -> list[dict[str, Any]]:
    rows = [
        {
            "player_id": p,
            "team": TEAM_CODES[int(p[1:]) % 6],
            "player": {"position": SKILL[p[0]]},
            "stats": {"pts_ppr": value, "adp_ppr": 1.0 + 15 * int(p[1:])},
        }
        for p, value in points.items()
    ]
    # not in the test: no draft position, a kicker
    rows.append(
        {
            "player_id": "999",
            "player": {"position": "RB"},
            "stats": {"pts_ppr": 5.0, "adp_ppr": 999.0},
        }
    )
    rows.append(
        {
            "player_id": "998",
            "player": {"position": "K"},
            "stats": {"pts_ppr": 90.0, "adp_ppr": 150.0},
        }
    )
    return rows


def swapped(points: dict[str, float]) -> dict[str, float]:
    """Neighbours change places: the ranks say what the results will."""
    out = dict(points)
    for p in POOL:
        number = int(p[1:])
        out[p] = points[p] + (-12.0 if number % 2 == 0 else 12.0)
    return out


EVENT = parse_event(
    {
        "class": "injury",
        "detail": "out_long",
        "confidence": "high",
        "player_id": "200",
        "player_name": "Made Up",
        "evidence": [{"seq": 1, "url": "https://example.test/a", "quote": "out for the year"}],
    }
)


class Sealer:
    def __init__(self, root: Path, clock: Clock) -> None:  # noqa: F811
        self.root, self.clock = root, clock
        self.evidence = root / "news"
        self.results = root / "results"

    def seal(
        self,
        cutoff: datetime,
        arms: tuple[str, ...] = FULL,
        folder: Path | None = None,
        deadline: datetime | None = None,
    ) -> int:
        folder = folder or self.evidence
        made = self.root / f"made-{cutoff:%Y%m%d}"
        made.mkdir(exist_ok=True)
        points = {
            "sleeper": BASE,
            "sleeper-news": NEWS | {"200": 200.0},
            "sleeper-ranks": swapped(BASE),
            "sleeper-news-ranks": swapped(NEWS),
            "sleeper-news-paid": BASE,
        }
        if cutoff == CUTOFFS[0]:
            points["sleeper"] = BASE | {"200": 300.0}
            points["sleeper-news"] = NEWS | {"200": 100.0}
        args = ["news", "seal", "--out", str(folder), "--cutoff", cutoff.isoformat()]
        args += ["--deadline", (deadline or s27.PLAN[cutoff]).isoformat(), "--require", *arms]
        for arm in arms:
            (made / f"{arm}.json").write_text(json.dumps(arm_rows(points[arm])))
            args += ["--arm", f"{arm}={made / f'{arm}.json'}"]
        report = {
            "events": [
                {"id": EVENT.id, "class": "injury", "playerId": "200", "status": "applied"},
                {"id": "x", "class": "role_change", "playerId": "305", "status": "unpriced"},
                {"id": "y", "class": "role_change", "playerId": "310", "status": "conflict"},
            ]
        }
        (made / "report.json").write_text(json.dumps(report))
        (made / "events.json").write_text(json.dumps([EVENT.to_dict()]))
        for name in ("report", "events"):
            args += ["--support", f"{name}={made / f'{name}.json'}"]
        self.clock.now = cutoff + timedelta(hours=1)
        return main(args)

    def season(self, season: int = 2027, points: dict[str, float] | None = None) -> None:
        """18 weeks in which each player scores an 18th of what the ranks said."""
        total = points or swapped(NEWS)
        for week in range(1, 19):
            results_week(self.results, week, {p: v / 18 for p, v in total.items()}, season)

    def run(self, *more: str, now: datetime = datetime(2028, 1, 20, tzinfo=UTC)) -> int:
        self.clock.now = now
        args = ["news", "score-2027", "preseason", "--evidence", str(self.evidence)]
        return main([*args, "--results", str(self.results), *more])


@pytest.fixture
def sealer(
    tmp_path: Path,
    stamps: Stamps,  # noqa: F811
    clock: Clock,  # noqa: F811
    few_draws: None,
) -> Sealer:
    return Sealer(tmp_path, clock)


def test_the_preseason_test_end_to_end(sealer: Sealer, capsys: pytest.CaptureFixture[str]) -> None:
    for cutoff in CUTOFFS:
        assert sealer.seal(cutoff) == 0
    sealer.season()
    capsys.readouterr()
    assert sealer.run() == 0
    out = capsys.readouterr().out
    assert "score2027_v1 sha256:" in out
    assert "input seal 2027-08-27 sleeper-news-ranks sha256:" in out
    assert "input 2027-w18.json sha256:" in out
    assert "2027: 48 players, arms " in out
    assert "main version: sleeper-news-ranks" in out
    # Sleeper is 12 points out for each player but two, whose news it lacks too, and the
    # main version is exactly what happened
    errors = [(swapped(NEWS)[p] - BASE[p]) ** 2 for p in POOL]
    assert f"Sleeper's squared error {np.mean(errors):.2f}, change {-np.mean(errors):+.2f}" in out
    assert "verdict: SHOWN" in out
    assert "Preseason shown: if the draft replay" in out
    for side in (
        "sleeper-news-ranks, points per game x 17:",
        "sleeper-ranks, season points:",
        "sleeper-news, season points:",
        "sleeper-news-ranks, QB:",
        "sleeper-news-ranks, TE:",
        "applied injury:out_long: 1 players, actual minus Sleeper",
        "unpriced role_change: 1 players",
        "events: 1 applied, 1 conflict, 1 unpriced",
        "other cutoffs, side results:",
        "2027-07-16 sleeper-news-ranks:",
        "2027-08-13 sleeper-news-ranks:",
        # mid-July cut 300 to 100; a month later Sleeper had come down to 300
        "2027-07-16 player 200: Sleeper had taken in 0% by 2027-08-13",
    ):
        assert side in out
    assert sealer.run() == 0
    assert capsys.readouterr().out == out


def test_an_extra_sealed_version_is_a_side_result_only(
    sealer: Sealer, capsys: pytest.CaptureFixture[str]
) -> None:
    assert sealer.seal(CUTOFFS[-1], (*FULL, "sleeper-news-paid")) == 0
    sealer.season()
    capsys.readouterr()
    assert sealer.run() == 0
    out = capsys.readouterr().out
    assert "main version: sleeper-news-ranks" in out
    assert "sleeper-news-paid, season points:" in out
    assert "sleeper-news-paid, points per game x 17:" in out
    assert "Left out" not in out  # it is no half of the main version


def test_preseason_check_opens_no_results_file(
    sealer: Sealer, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    assert sealer.seal(CUTOFFS[-1]) == 0

    def forbidden(*args: object) -> None:
        raise AssertionError("a results file was opened")

    monkeypatch.setattr(s27, "load_week", forbidden)
    capsys.readouterr()
    assert sealer.run("--check") == 0
    out = capsys.readouterr().out
    assert "main version: sleeper-news-ranks" in out
    assert "sleeper-ranks: differs from sleeper for 48" in out
    assert "--check: no results file was opened" in out


@pytest.mark.parametrize(
    ("arms", "main_version"),
    [
        (("sleeper", "sleeper-ranks"), "sleeper-ranks"),  # the news could not be read
        (("sleeper", "sleeper-news"), "sleeper-news"),  # no ranks
    ],
)
def test_the_plans_fallbacks_decide_the_main_version(
    sealer: Sealer,
    capsys: pytest.CaptureFixture[str],
    arms: tuple[str, ...],
    main_version: str,
) -> None:
    assert sealer.seal(CUTOFFS[-1], arms) == 0
    sealer.season()
    assert sealer.run() == 0
    out = capsys.readouterr().out
    assert f"main version: {main_version}" in out
    assert f"main comparison: {main_version} minus sleeper" in out


def test_without_a_late_seal_there_is_no_preseason_verdict(
    sealer: Sealer, capsys: pytest.CaptureFixture[str]
) -> None:
    assert sealer.seal(CUTOFFS[0]) == 0
    sealer.season()
    assert sealer.run() == 0
    out = capsys.readouterr().out
    assert "no valid late-August seal: no preseason verdict" in out
    assert "2027-07-16 sleeper-news-ranks:" in out
    assert "verdict: " not in out


@pytest.mark.parametrize("fault", ["unproven", "changed"])
def test_a_failed_earlier_seal_is_left_out(
    sealer: Sealer,
    stamps: Stamps,  # noqa: F811
    capsys: pytest.CaptureFixture[str],
    fault: str,
) -> None:
    stamps.down = fault == "unproven"
    sealer.seal(CUTOFFS[0])
    stamps.down = False
    assert sealer.seal(CUTOFFS[-1]) == 0
    if fault == "changed":
        july_rows = arm_rows(NEWS | {"200": 100.0})
        # July's news arm, not August's
        july = next(
            p
            for p in sealer.evidence.rglob("sleeper-news")
            if json.loads(p.read_bytes()) == july_rows
        )
        july.write_bytes(july.read_bytes() + b" ")
    sealer.season()
    capsys.readouterr()
    assert sealer.run() == 0
    out = capsys.readouterr().out
    assert "the seal of 2027-07-16 is left out: seal at seq" in out
    assert "main version: sleeper-news-ranks" in out
    assert "input seal 2027-07-16" not in out
    assert "2027-07-16 sleeper-news-ranks:" not in out


def test_a_broken_log_stops_the_run(sealer: Sealer, capsys: pytest.CaptureFixture[str]) -> None:
    assert sealer.seal(CUTOFFS[0]) == 0
    assert sealer.seal(CUTOFFS[-1]) == 0
    log = sealer.evidence / "evidence.jsonl"
    lines = log.read_text().splitlines()
    log.write_text("\n".join(lines[1:]) + "\n")
    sealer.season()
    capsys.readouterr()
    assert sealer.run() == 1
    assert "failed:" in capsys.readouterr().err


def test_an_unproven_seal_stops_the_run(
    sealer: Sealer,
    stamps: Stamps,  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    stamps.down = True
    sealer.seal(CUTOFFS[-1])
    sealer.season()
    monkeypatch.setattr(s27, "load_week", pytest.fail)
    capsys.readouterr()
    assert sealer.run() == 1
    assert "seal --verify does not pass" in capsys.readouterr().err


def test_a_changed_arm_file_stops_the_run(
    sealer: Sealer, capsys: pytest.CaptureFixture[str]
) -> None:
    assert sealer.seal(CUTOFFS[-1]) == 0
    sealer.season()
    target = next(sealer.evidence.rglob("sleeper-ranks"))
    target.write_bytes(target.read_bytes() + b" ")
    capsys.readouterr()
    assert sealer.run() == 1
    assert "seal --verify does not pass" in capsys.readouterr().err


def test_a_missing_week_stops_the_run(sealer: Sealer, capsys: pytest.CaptureFixture[str]) -> None:
    assert sealer.seal(CUTOFFS[-1]) == 0
    sealer.season()
    (sealer.results / "2027-w18.json").unlink()
    assert sealer.run() == 1
    assert "week 18 of 2027 is missing" in capsys.readouterr().err


def pool_args(sealer: Sealer) -> tuple[str, ...]:
    folder = sealer.root / "news2028"
    cutoff = datetime(2028, 8, 25, 23, 59, tzinfo=UTC)
    deadline = datetime(2028, 9, 5, tzinfo=UTC)
    return (
        "--pool",
        str(folder),
        "--pool-protocol",
        f"{cutoff.isoformat()}={deadline.isoformat()}",
    )


def seal_2028(sealer: Sealer, arms: tuple[str, ...]) -> None:
    cutoff = datetime(2028, 8, 25, 23, 59, tzinfo=UTC)
    made = sealer.root / "made-2028"
    made.mkdir()
    args = ["news", "seal", "--out", str(sealer.root / "news2028"), "--require", *arms]
    args += ["--cutoff", cutoff.isoformat(), "--deadline", "2028-09-05T00:00:00+00:00"]
    for arm in arms:
        (made / arm).write_text(json.dumps(arm_rows(BASE if arm == "sleeper" else swapped(BASE))))
        args += ["--arm", f"{arm}={made / arm}"]
    sealer.clock.now = cutoff + timedelta(hours=1)
    assert main(args) == 0


@pytest.mark.parametrize(
    ("arms", "more", "said"),
    [
        (FULL, (), "both seasons pooled"),
        (FULL, ("--alone",), "not pooled: 2028 is scored alone"),
        (("sleeper", "sleeper-ranks"), (), "not pooled: 2028 is scored alone"),
    ],
)
def test_pooling_needs_the_same_main_version(
    sealer: Sealer,
    capsys: pytest.CaptureFixture[str],
    arms: tuple[str, ...],
    more: tuple[str, ...],
    said: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(s27, "preseason_reading", lambda *args: f"second look: {args[-1]}")
    assert sealer.seal(CUTOFFS[-1]) == 0
    seal_2028(sealer, arms)
    sealer.season(2027)
    sealer.season(2028, swapped(BASE))
    capsys.readouterr()
    assert sealer.run(*pool_args(sealer), *more, now=datetime(2029, 1, 20, tzinfo=UTC)) == 0
    out = capsys.readouterr().out
    assert said in out
    assert "second look: True" in out  # pooled or 2028 alone, it is the last one
    assert "input pool evidence.jsonl sha256:" in out
    assert "input 2028-w01.json sha256:" in out
    assert ("input 2027-w01.json" in out) == (said == "both seasons pooled")


def test_a_pool_needs_its_protocol_and_a_late_seal(
    sealer: Sealer, capsys: pytest.CaptureFixture[str]
) -> None:
    assert sealer.seal(CUTOFFS[-1]) == 0
    sealer.season()
    folder = str(sealer.root / "news2028")
    assert sealer.run("--pool", folder) == 1
    assert "give the 2028 seal's cutoff and deadline" in capsys.readouterr().err
    assert sealer.run(*pool_args(sealer)) == 1
    assert "failed:" in capsys.readouterr().err


def test_the_level_moves_the_range_and_the_dealt_limit_only() -> None:
    sleeper, version, actual, cluster = uneven()

    def at(level: float) -> s27.Verdict:
        return s27.judge(
            sleeper,
            version,
            actual,
            clusters=(cluster,),
            group=cluster % 4,
            cell=cluster % 4,
            seeds=(1, 2),
            draws=400,
            level=level,
        )

    plain, strict = at(2.5), at(2.0)
    assert (plain.level, strict.level) == (2.5, 2.0)
    assert plain.change == strict.change
    assert plain.against_reshaped == strict.against_reshaped
    (low, high), (low2, high2) = plain.ranges[0], strict.ranges[0]
    assert low2 <= low + 1e-9
    assert high2 >= high - 1e-9
    assert "95% range" in plain.lines(("teams",))[1]
    assert "96% range" in strict.lines(("teams",))[1]
    assert "97.5% of dealt" in plain.lines(("teams",))[3]
    assert "98% of dealt" in strict.lines(("teams",))[3]
