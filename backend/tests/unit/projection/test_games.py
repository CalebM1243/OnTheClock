from __future__ import annotations

import datetime as dt
import math
import random
from pathlib import Path

import numpy as np
import pytest

from ontheclock.cli import main
from ontheclock.projection.asof import AsOfData, PlayerId, PlayerWeek, TeamAssignment, TeamMode
from ontheclock.projection.games import (
    BINS,
    EDGES,
    GameModel,
    GameRow,
    bin_of,
    crps,
    features,
    flat_distribution,
    game_rows,
    games_backtest,
    history_distribution,
    lastbin_distribution,
    lastbin_tables,
    log_score,
    score_rows,
    seasons_better,
    shuffled_rows,
    training_rows,
)

from .world import world


def row(
    pid: str = "p",
    position: str = "RB",
    s1: float = 1.0,
    actual: int = 5,
    *,
    season: int = 2020,
    s2: float | None = None,
    age: float | None = 26.0,
    bins: tuple[int, ...] = (5,),
    team: str = "A",
) -> GameRow:
    return GameRow(season, pid, position, team, age, s1, s2, bins, actual)


@pytest.mark.parametrize(
    ("games", "total", "want"),
    [(0, 17, 0), (3, 17, 0), (4, 17, 1), (7, 17, 1), (8, 17, 2), (11, 17, 2), (12, 17, 3),
     (15, 17, 3), (16, 17, 4), (17, 17, 5), (15, 16, 4), (16, 16, 5), (0, 0, 0),
     (19, 20, 4), (20, 20, 5)],
)  # fmt: skip
def test_bins_by_share_of_team_games(games: int, total: int, want: int) -> None:
    assert bin_of(games, total) == want


def test_bin_edges_are_ordered_and_cover_the_range() -> None:
    assert list(EDGES) == sorted(EDGES)
    assert BINS == len(EDGES) + 1 == 6


def test_features_fall_back_and_encode_position_and_age() -> None:
    plain = features(row(s1=0.4, s2=None, age=None, position="QB"))
    assert plain[0] == 1.0
    assert plain[1] == plain[2] == 0.4  # no second season: reuse the first
    assert plain[4] == 1.0  # a lost season
    assert plain[5] == 0.0  # unknown age sits at 26
    assert plain[-3:] == [0.0, 0.0, 0.0]  # QB is the base position
    older = features(row(s1=0.9, s2=0.5, age=31.0, position="TE"))
    assert older[4] == 0.0
    assert older[2] == 0.5
    assert older[5] == pytest.approx(1.0)
    assert older[6] == pytest.approx(1.0)
    assert older[-3:] == [0.0, 0.0, 1.0]


def test_scores_by_hand() -> None:
    probs = np.array([0.1, 0.1, 0.1, 0.1, 0.1, 0.5])
    assert log_score(probs, 5) == pytest.approx(math.log(0.5))
    assert log_score(np.array([0.0, 1.0, 0, 0, 0, 0]), 0) == pytest.approx(math.log(1e-9))
    assert crps(np.eye(BINS)[3], 3) == 0.0
    assert crps(np.eye(BINS)[0], 5) == pytest.approx(5.0)  # five bins out
    cdf = np.cumsum(probs)
    assert crps(probs, 2) == pytest.approx(
        sum((cdf[i] - (1.0 if i >= 2 else 0.0)) ** 2 for i in range(BINS))
    )


def test_flat_and_history_distributions() -> None:
    rows = [row(position="RB", actual=5)] * 3 + [row(position="WR", actual=0)]
    flat = flat_distribution(rows, "RB")
    assert flat.sum() == pytest.approx(1.0)
    assert flat[5] == pytest.approx(4 / 9)  # three plus one smoothing, over 3 + six
    assert flat_distribution([], "QB") == pytest.approx(np.full(BINS, 1 / BINS))
    mixed = history_distribution(row(bins=(0, 0)), flat)
    assert mixed.sum() == pytest.approx(1.0)
    assert mixed[0] == pytest.approx((flat[0] * 2 + 2) / 4)
    assert mixed[5] == pytest.approx(flat[5] * 2 / 4)
    assert flat.sum() == pytest.approx(1.0)  # the input is not modified


def test_the_fit_learns_that_last_season_predicts_this_one() -> None:
    rng = random.Random(1)  # noqa: S311
    rows = []
    for i in range(600):
        s1 = rng.choice([0.2, 0.6, 1.0])
        actual = bin_of(round(s1 * 17), 17) if rng.random() < 0.8 else rng.randrange(BINS)
        rows.append(row(f"p{i}", s1=s1, actual=actual, s2=s1))
    model = GameModel().fit(rows)
    assert model.weights is not None
    healthy = model.predict(row(s1=1.0, s2=1.0))
    hurt = model.predict(row(s1=0.2, s2=0.2))
    assert healthy is not None
    assert hurt is not None
    assert healthy.sum() == pytest.approx(1.0)
    assert healthy.argmax() == 5
    assert hurt.argmax() == 0  # 0.2 of 17 games rounds to 3: the first bin
    assert healthy[5] > 0.6


def test_too_little_history_leaves_the_model_unfitted() -> None:
    model = GameModel().fit([row(f"p{i}") for i in range(10)])
    assert model.weights is None
    assert model.predict(row()) is None


def test_the_placebo_shuffle_is_a_derangement_within_season_and_position() -> None:
    rows = [row(f"r{i}", "RB", s1=i / 10, actual=i % 6, bins=(i % 6,)) for i in range(8)]
    rows += [row("w0", "WR", s1=0.33, actual=2), row("old", "RB", s1=0.77, season=2019)]
    for seed in range(10):
        out = shuffled_rows(rows, random.Random(seed))  # noqa: S311
        assert [r.player_id for r in out] == [r.player_id for r in rows]
        assert [r.actual for r in out] == [r.actual for r in rows]  # labels stay
        rb = [(a, b) for a, b in zip(rows[:8], out[:8], strict=True)]
        assert all(a.share1 != b.share1 for a, b in rb)  # nobody keeps their own history
        assert sorted(b.share1 for _, b in rb) == sorted(a.share1 for a, _ in rb)
        assert out[8].share1 == 0.33  # a pool of one stays
        assert out[9].share1 == 0.77  # another season is its own pool


def test_game_rows_and_backtest_on_a_small_league(tmp_path: Path) -> None:
    with world(tmp_path, seasons=range(2012, 2020), per_position=30) as cache:
        rows = game_rows(cache, [2014, 2015], first_season=2012)
        assert {r.season for r in rows} == {2014, 2015}
        assert all(0.0 <= r.share1 <= 17 / 16 for r in rows)  # the made-up league plays 17 weeks
        assert all(1 <= len(r.bins) <= 3 for r in rows)
        assert all(0 <= r.actual < BINS for r in rows)
        result = games_backtest(cache, [2018, 2019], first_season=2012, resamples=30)
        fake = games_backtest(cache, [2018, 2019], first_season=2012, resamples=30, placebo=True)
    assert result.seasons == (2018, 2019)
    assert set(result.scores) == {"model", "flat", "history", "lastbin"}
    assert {c.baseline for c in result.comparisons} == {"flat", "history", "lastbin"}
    assert {c.metric for c in result.comparisons} == {"log_score", "crps"}
    assert len(result.reliability) == BINS
    assert sum(b[1] for b in result.reliability) == pytest.approx(1.0)
    assert sum(b[2] for b in result.reliability) == pytest.approx(1.0)
    assert fake.scores["flat"] == result.scores["flat"]  # the baseline sees no history


def test_games_command(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    with world(tmp_path / "d", seasons=range(2012, 2018), per_position=20):
        args = ["projection", "games", "--data", str(tmp_path / "d"), "--seasons", "2017",
                "--first-season", "2012", "--resamples", "20"]  # fmt: skip
        assert main(args) == 0
        text = capsys.readouterr().out
        assert main([*args, "--placebo"]) == 0
        assert capsys.readouterr().out.startswith("PLACEBO")
    assert "pooled scores" in text
    assert "reliability of the model" in text
    assert main(["projection", "games", "--data", str(tmp_path / "none"), "--seasons", "2020"]) == 1
    with pytest.raises(SystemExit):
        main(["projection", "games", "--data", str(tmp_path), "--seasons", "2020",
              "--resamples", "0"])  # fmt: skip


# ---- pins: the leak guards, the denominators, the baselines and the acceptance counts ----


def test_seasons_better_counts_seasons_with_a_positive_mean() -> None:
    per_season = {
        2020: [1.0, -0.5],
        2021: [-1.0, 0.5],
        2022: [0.1],
        2023: [-2.0, -1.0],
        2024: [0.0],
    }
    assert seasons_better(per_season) == 2  # +0.25 and +0.1; a mean of exactly zero is not better
    assert seasons_better({2020: [-1.0]}) == 0


def test_training_rows_are_only_earlier_seasons() -> None:
    by_season = {y: [row(f"p{y}", season=y)] for y in (2018, 2019, 2020, 2021)}
    assert [r.season for r in training_rows(by_season, 2020)] == [2018, 2019]
    assert training_rows(by_season, 2018) == []


def _persistence_rows(season: int, n: int, *, flipped: bool) -> list[GameRow]:
    """Players whose bin repeats last season's (or, flipped, is the opposite end)."""
    out = []
    for i in range(n):
        last = (0, 5)[i % 2]
        actual = (5 - last) if flipped else last
        out.append(
            row(f"{season}-{i}", s1=0.2 if last == 0 else 1.0, actual=actual, season=season,
                bins=(last,), team=f"T{i % 7}")
        )  # fmt: skip
    return out


def test_the_test_seasons_own_labels_never_reach_the_fit() -> None:
    """The earlier seasons say 'last year repeats'; the test season does the opposite. The
    model must lose to the lastbin baseline, and its predictions must not move with the
    test season's labels (a fit that saw them would move)."""
    train = {y: _persistence_rows(y, 80, flipped=False) for y in (2016, 2017, 2018, 2019)}
    opposite = {**train, 2020: _persistence_rows(2020, 80, flipped=True)}
    same = {**train, 2020: _persistence_rows(2020, 80, flipped=False)}
    lost = score_rows(opposite, [2020], resamples=50)
    kept = score_rows(same, [2020], resamples=50)
    assert [r[1] for r in lost.reliability] == pytest.approx([r[1] for r in kept.reliability])
    assert lost.scores["model"]["log_score"] < lost.scores["flat"]["log_score"]
    assert kept.scores["model"]["log_score"] > kept.scores["flat"]["log_score"]
    assert kept.scores["lastbin"]["log_score"] > lost.scores["lastbin"]["log_score"]
    versus = {(c.baseline, c.metric): c for c in lost.comparisons if c.position is None}
    assert not versus[("flat", "log_score")].wins
    assert versus[("flat", "log_score")].seasons_better == 0


def test_lastbin_baseline_is_the_smoothed_conditional_distribution() -> None:
    rows = [row(f"a{i}", actual=5, bins=(5,)) for i in range(3)] + [row("b", actual=0, bins=(5,))]
    rows.append(row("c", position="WR", actual=2, bins=(0,)))
    tables = lastbin_tables(rows)
    assert set(tables) == {("RB", 5), ("WR", 0)}
    assert tables[("RB", 5)][5] == pytest.approx(4 / 10)  # 3 + 1 smoothing over 4 + 6
    assert tables[("RB", 5)][0] == pytest.approx(2 / 10)
    flat = np.full(BINS, 1 / BINS)
    assert lastbin_distribution(row(bins=(5,)), tables, flat)[5] == pytest.approx(0.4)
    assert lastbin_distribution(row(position="TE", bins=(3,)), tables, flat) is flat


def _history(pid: str, games_by_year: dict[int, int], position: str = "WR") -> list[PlayerWeek]:
    return [
        PlayerWeek(pid, pid, position, year, wk, "AAA", "X", {"receiving_yards": 50.0})
        for year, games in games_by_year.items()
        for wk in range(1, games + 1)
    ]


def _asof(season: int, weeks: list[PlayerWeek]) -> AsOfData:
    pids = {w.player_id for w in weeks}
    return AsOfData(
        season, dt.date(season, 8, 20), TeamMode.PRIOR_TEAM, tuple(weeks), (), (), (),
        {p: PlayerId(p, p, "WR", "1998-01-01", "", "") for p in pids},
        {p: TeamAssignment("AAA", "prior_season") for p in pids},
    )  # fmt: skip


def test_each_share_and_the_label_use_that_seasons_own_game_count() -> None:
    """17 team games from 2021, 16 before: season 2022 looks back at 2021 (17), 2020 (16)
    and 2019 (16); the label is the 2022 season itself (17)."""
    from ontheclock.projection.games import _season_rows

    weeks = _history("p", {2019: 16, 2020: 16, 2021: 16})
    out = _season_rows(_asof(2022, weeks), {"p": 16}, {"WR": 1})
    assert len(out) == 1
    got = out[0]
    assert got.share1 == pytest.approx(16 / 17)
    assert got.share2 == pytest.approx(1.0)
    assert got.bins == (4, 5, 5)  # 16 of 17 is under 100%; 16 of 16 is a full season
    assert got.actual == 4  # 16 games of 17 in 2022
    early = _season_rows(
        _asof(2021, _history("p", {2018: 16, 2019: 16, 2020: 16})), {"p": 16}, {"WR": 1}
    )
    assert early[0].bins == (5, 5, 5)
    assert early[0].actual == 4  # 2021 is already a 17-game season


def test_a_player_without_last_season_gets_no_row_and_missing_lags_are_left_out() -> None:
    from ontheclock.projection.games import _season_rows

    # q's only line is two seasons back: in the population, but with no last season
    weeks = _history("p", {2020: 10, 2021: 12}) + _history("q", {2020: 16})
    out = {r.player_id: r for r in _season_rows(_asof(2022, weeks), {}, {"WR": 5})}
    assert set(out) == {"p"}
    assert out["p"].bins == (bin_of(12, 17), bin_of(10, 16))  # no third season
    assert out["p"].actual == 0  # absent from the season's actuals: played nothing
    # (a drafted rookie is skipped by ``c.rookie`` and, having no lines, again by the
    # ``one is None`` guard: the first is an equivalent mutant, pinned here.)


def test_the_backtest_builds_rows_from_the_third_season_of_history(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    seen: list[list[int]] = []

    def fake_rows(cache: object, seasons: object, **kw: object) -> list[GameRow]:
        seen.append(list(seasons))  # type: ignore[call-overload]
        return []

    monkeypatch.setattr("ontheclock.projection.games.game_rows", fake_rows)
    from ontheclock.projection.games import games_backtest as run

    result = run(object(), [2018, 2019], first_season=2012, resamples=10)  # type: ignore[arg-type]
    assert seen == [[2014, 2015, 2016, 2017, 2018, 2019]]
    assert result.comparisons == []


def test_the_intercept_is_not_penalised() -> None:
    rows = [row(f"p{i}", actual=5) for i in range(300)]
    heavy = GameModel(ridge=1e6).fit(rows)
    probs = heavy.predict(row())
    assert probs is not None
    assert probs[5] > 0.9  # a penalised intercept would stay near the uniform 1/6


def test_the_placebo_pool_of_one_is_left_alone_even_among_others() -> None:
    rows = [row("only", "QB", s1=0.4), row("a", "RB", s1=0.1), row("b", "RB", s1=0.9)]
    out = shuffled_rows(rows, random.Random(3))  # noqa: S311
    assert out[0] == rows[0]
    assert (out[1].share1, out[2].share1) == (0.9, 0.1)
