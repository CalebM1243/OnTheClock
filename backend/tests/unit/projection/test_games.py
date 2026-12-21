from __future__ import annotations

import math
import random
from pathlib import Path

import numpy as np
import pytest

from ontheclock.cli import main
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
    log_score,
    shuffled_rows,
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
     (15, 17, 3), (16, 17, 4), (17, 17, 5), (15, 16, 4), (16, 16, 5), (0, 0, 0)],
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
    assert set(result.scores) == {"model", "flat", "history"}
    assert {c.baseline for c in result.comparisons} == {"flat", "history"}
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
