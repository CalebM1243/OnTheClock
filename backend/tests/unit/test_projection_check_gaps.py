"""The projection check (waivers/projection_check.py) pinned exactly: who counts at a
deciding week, which weeks become cases, what each estimate is asked for each case,
how errors and the paired bootstrap are computed, and its settings guard."""

from __future__ import annotations

import random
from typing import Any

import pytest

from ontheclock.domain.enums import Position
from ontheclock.waivers.projection_check import (
    Case,
    Difference,
    _errors,
    _mean,
    _paired,
    cases,
    check_projections,
    players_at,
)
from ontheclock.waivers.stats import SeasonStats
from tests.waiver_helpers import make_stats


def _stats(
    points: list[dict[str, float]],
    positions: dict[str, Position],
    preseason: dict[str, float] | None = None,
    teams_playing: list[set[str]] | None = None,
    teams_seen: dict[str, tuple[tuple[int, str], ...]] | None = None,
) -> SeasonStats:
    weeks = len(points)
    return SeasonStats(
        points=tuple(points),
        positions=positions,
        teams_playing=tuple(
            frozenset(t) for t in (teams_playing or [{"AAA"} for _ in range(weeks)])
        ),
        teams_seen=teams_seen or {p: ((0, "AAA"),) for p in positions},
        preseason=preseason or {},
    )


# ---------------------------------------------------------------- who counts


@pytest.mark.parametrize(
    ("position", "top"),
    [(Position.QB, 36), (Position.RB, 90), (Position.WR, 110), (Position.TE, 40)],
)
def test_each_position_counts_its_top_by_preseason_projection(position: Position, top: int) -> None:
    players = {f"p{i}": position for i in range(top + 5)}
    # A kicker with the best projection of all never takes a place.
    players["k"] = Position.K
    pre = {f"p{i}": float(i) for i in range(top + 5)} | {"k": 999.0}
    chosen = players_at(_stats([{}], players, pre), 1)
    assert chosen == {f"p{i}" for i in range(5, top + 5)}


def test_other_positions_never_crowd_out_a_positions_top() -> None:
    players = {f"q{i}": Position.QB for i in range(36)} | {f"r{i}": Position.RB for i in range(5)}
    pre = {f"r{i}": 500.0 for i in range(5)}  # the QBs count by points only
    week1 = {f"q{i}": 1.0 + i for i in range(36)} | {f"r{i}": 500.0 for i in range(5)}
    chosen = players_at(_stats([week1, {}], players, pre), 2)
    # Every QB makes the QB top 36, however much more the running backs scored.
    assert chosen == set(players)


def test_points_so_far_count_weeks_before_the_deciding_one_only() -> None:
    players = {f"q{i}": Position.QB for i in range(40)} | {"late": Position.QB}
    pre = {f"q{i}": 100.0 + i for i in range(40)}
    weeks = [
        {f"q{i}": 10.0 + i / 100 for i in range(40)} | {"late": 50.0},  # week 1 counts at week 2
        {"late": 0.0},
        {f"q{i}": 1000.0 for i in range(40)},  # week 3 never counts at week 3
    ]
    stats = _stats(weeks, players, pre)
    assert "late" not in players_at(stats, 1)  # no game yet, projection too low
    assert "late" in players_at(stats, 2)  # 50 points in week 1: best so far
    assert "late" in players_at(stats, 3)
    # The points top 36 is computed per position too: q0..q3 are outside both tops.
    assert players_at(stats, 3) == {f"q{i}" for i in range(4, 40)} | {"late"}


# ---------------------------------------------------------------- which cases


def test_cases_cover_each_deciding_week_and_the_weeks_ahead_his_team_plays() -> None:
    players = {"a": Position.WR}
    weeks: list[dict[str, float]] = [{"a": 10.0}, {"a": 11.0}, {}, {"a": 13.0}, {"a": 0.0}]
    playing = [{"AAA"}, {"AAA"}, {"AAA"}, {"BBB"}, {"AAA"}]  # his team is off in week 4
    stats = _stats(weeks, players, {"a": 5.0}, teams_playing=playing)
    got = cases(stats, last_week=5, ahead=2)
    assert got == [
        Case("a", 2, 2, True, 11.0),
        Case("a", 2, 3, False, 0.0),  # his team played, he did not
        Case("a", 3, 3, False, 0.0),
        Case("a", 4, 5, True, 0.0),  # played for zero points
        Case("a", 5, 5, True, 0.0),
    ]
    # The last week caps both the deciding weeks and the weeks ahead.
    assert [(c.now, c.week) for c in cases(stats, last_week=3, ahead=5)] == [
        (2, 2),
        (2, 3),
        (3, 3),
    ]
    # And a last week past the season is the season's end.
    assert cases(stats, last_week=30, ahead=2) == got


def test_a_player_without_a_known_team_has_no_cases() -> None:
    stats = _stats(
        [{"a": 1.0}, {"a": 1.0}],
        {"a": Position.WR},
        {"a": 5.0},
        teams_seen={"a": ((2, "AAA"),)},  # first seen in week 2
    )
    assert cases(stats, last_week=2, ahead=1) == []


# ---------------------------------------------------------------- what is asked, and the errors


class _Knowing:
    """Answers that tell which question was asked."""

    def __init__(self) -> None:
        self.calls: list[tuple[Any, ...]] = []

    def per_game(self, player_id: str, week: int, *, later: bool = False) -> float:
        self.calls.append(("per_game", player_id, week, later))
        return 20.0 if later else 10.0

    def plays(self, player_id: str, week: int) -> float:
        self.calls.append(("plays", player_id, week))
        return 0.9

    def expected(self, player_id: str, week: int) -> float:
        self.calls.append(("expected", player_id, week))
        return 9.0

    def _chance_later(self, player_id: str, week: int, now: int) -> float:
        self.calls.append(("chance_later", player_id, week, now))
        return 0.5

    def outlook(self, player_id: str, week: int, now: int) -> float:
        self.calls.append(("outlook", player_id, week, now))
        return 6.0


def test_the_deciding_week_and_later_weeks_ask_different_questions() -> None:
    knowing = _Knowing()
    out = _errors(knowing, [Case("a", 3, 3, True, 12.0), Case("a", 3, 4, False, 0.0)])  # type: ignore[arg-type]
    assert knowing.calls == [
        ("per_game", "a", 3, False),
        ("plays", "a", 3),
        ("expected", "a", 3),
        ("per_game", "a", 3, True),
        ("chance_later", "a", 4, 3),
        ("outlook", "a", 4, 3),
    ]
    # Points per game only on games played; chance and expected on every case.
    assert out["per_game"] == {"a": [pytest.approx(4.0)]}
    assert out["chance"] == {"a": [pytest.approx(0.01), pytest.approx(0.25)]}
    assert out["expected"] == {"a": [pytest.approx(9.0), pytest.approx(36.0)]}
    assert out["rest"] == {}  # two weeks ahead is too few for the rest-of-season view


def test_rest_of_season_needs_four_weeks_and_scores_the_averages() -> None:
    knowing = _Knowing()
    four = [
        Case("a", 2, w, True, p) for w, p in zip(range(2, 6), (4.0, 8.0, 12.0, 0.0), strict=True)
    ]
    three = [Case("b", 2, w, True, 6.0) for w in range(2, 5)]
    out = _errors(knowing, four + three)  # type: ignore[arg-type]
    # Guesses: 9 (deciding week), then 6, 6, 6: mean 6.75; real mean 6.
    assert out["rest"] == {"a": [pytest.approx(0.75**2)]}
    # Each deciding week is its own rest-of-season guess.
    later = [Case("a", 3, w, True, 6.0) for w in range(3, 7)]
    again = _errors(_Knowing(), four + later)  # type: ignore[arg-type]
    assert again["rest"] == {"a": [pytest.approx(0.75**2), pytest.approx(0.75**2)]}


def test_the_mean_error_is_per_case_across_players() -> None:
    assert _mean({"a": [1.0, 3.0], "b": [8.0]}) == pytest.approx(4.0)
    assert _mean({}) == 0.0
    assert _mean({"a": []}) == 0.0


def test_the_paired_bootstrap_is_a_95_percent_interval_over_players() -> None:
    first = {"a": [1.0, 1.0], "b": [4.0], "c": [0.0, 0.0, 0.0], "d": [2.0]}
    other = {"a": [0.5, 0.5], "b": [5.0], "c": [3.0, 0.0, 0.0], "d": [0.0]}
    # Differences (other minus first) per player: -1, +1, +3, -2 over 7 cases.
    assert _paired(first, other, seed=3).mean == pytest.approx(1.0 / 7)
    assert _paired({}, {}, seed=0) == Difference(0.0, 0.0, 0.0)


def test_the_bootstrap_interval_drops_ten_of_four_hundred_draws_from_each_end() -> None:
    gen = random.Random(5)  # noqa: S311 - made-up errors
    first = {f"p{i}": [gen.uniform(0, 9) for _ in range(1 + i % 3)] for i in range(15)}
    other = {p: [v + gen.uniform(-3, 4) for v in errs] for p, errs in first.items()}
    diffs = [(sum(other[p]) - sum(first[p]), len(first[p])) for p in sorted(first)]
    rng = random.Random(3)  # noqa: S311 - replays the bootstrap
    draws = []
    for _ in range(400):
        sample = [diffs[rng.randrange(len(diffs))] for _ in diffs]
        draws.append(sum(d for d, _ in sample) / sum(n for _, n in sample))
    draws.sort()
    got = _paired(first, other, seed=3)
    assert (got.low, got.high) == (draws[10], draws[389])
    assert got.mean == pytest.approx(sum(d for d, _ in diffs) / sum(n for _, n in diffs))


# ---------------------------------------------------------------- settings


@pytest.mark.parametrize("ahead", [1, 18])
def test_one_to_eighteen_weeks_ahead_are_allowed(ahead: int) -> None:
    report = check_projections(make_stats(), last_week=4, ahead=ahead)
    assert report.cases > 0


@pytest.mark.parametrize("ahead", [0, 19, -1])
def test_other_weeks_ahead_are_refused(ahead: int) -> None:
    with pytest.raises(ValueError, match="ahead"):
        check_projections(make_stats(), last_week=4, ahead=ahead)


def test_one_week_ahead_scores_only_the_deciding_weeks() -> None:
    report = check_projections(make_stats(), last_week=4, ahead=1)
    assert report.cases == len([c for c in cases(make_stats(), 4, 1) if c.week == c.now])
    assert report.players == len({c.player_id for c in cases(make_stats(), 4, 1)})
