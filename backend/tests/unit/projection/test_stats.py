from __future__ import annotations

import math

import pytest

from ontheclock.projection.stats import cluster_mean_ci, spearman


def test_mean_and_constant_data_has_no_spread() -> None:
    est = cluster_mean_ci([2.0] * 10, ["a", "a", "b", "b", "c", "c", "d", "d", "e", "e"])
    assert (est.mean, est.low, est.high, est.n, est.clusters) == (2.0, 2.0, 2.0, 10, 5)
    assert not est.excludes_zero or est.low > 0


def test_interval_contains_the_mean_and_excludes_zero_for_a_clear_shift() -> None:
    values = [1.0 + 0.1 * (i % 5) for i in range(200)]
    clusters = [i % 20 for i in range(200)]
    est = cluster_mean_ci(values, clusters, seed=3)
    assert est.low <= est.mean <= est.high
    assert est.excludes_zero
    assert est.low > 0.9


def test_noise_around_zero_includes_zero() -> None:
    values = [(-1.0) ** i for i in range(200)]
    est = cluster_mean_ci(values, [i // 2 for i in range(200)], seed=1)
    assert not est.excludes_zero


def test_the_interval_is_wider_when_clusters_carry_the_signal() -> None:
    values = [float(i // 20) for i in range(200)]  # each cluster is internally constant
    by_cluster = cluster_mean_ci(values, [i // 20 for i in range(200)], seed=0)
    by_row = cluster_mean_ci(values, list(range(200)), seed=0)
    assert by_cluster.high - by_cluster.low > by_row.high - by_row.low


def test_same_seed_same_answer() -> None:
    values = [float(i % 7) for i in range(50)]
    clusters = [i % 5 for i in range(50)]
    assert cluster_mean_ci(values, clusters, seed=9) == cluster_mean_ci(values, clusters, seed=9)


def test_single_cluster_has_no_interval() -> None:
    est = cluster_mean_ci([1.0, 2.0, 3.0], ["x", "x", "x"])
    assert est.mean == 2.0
    assert math.isnan(est.low)
    assert math.isnan(est.high)
    assert not est.excludes_zero


@pytest.mark.parametrize(
    ("values", "clusters", "kwargs", "message"),
    [
        ([1.0], [1, 2], {}, "same length"),
        ([], [], {}, "no values"),
        ([1.0, 2.0], [1, 2], {"level": 1.5}, "level"),
        ([1.0, 2.0], [1, 2], {"resamples": 0}, "resamples"),
    ],
)
def test_bad_inputs(
    values: list[float], clusters: list[int], kwargs: dict[str, float], message: str
) -> None:
    with pytest.raises(ValueError, match=message):
        cluster_mean_ci(values, clusters, **kwargs)  # type: ignore[arg-type]


def test_spearman() -> None:
    assert spearman([1, 2, 3, 4], [10, 20, 30, 40]) == pytest.approx(1.0)
    assert spearman([1, 2, 3, 4], [40, 30, 20, 10]) == pytest.approx(-1.0)
    assert spearman([1, 2, 2, 3], [1, 2, 2, 3]) == pytest.approx(1.0)  # ties
    assert math.isnan(spearman([1, 1, 1], [1, 2, 3]))
    assert math.isnan(spearman([1], [1]))
    with pytest.raises(ValueError, match="same length"):
        spearman([1, 2], [1])
