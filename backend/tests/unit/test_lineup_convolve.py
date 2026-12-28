"""The lineup's own convolution gives ``fftconvolve``'s numbers to the last bit."""

import numpy as np
from scipy.signal import fftconvolve

from ontheclock.lineups.live import _convolve


def test_the_same_numbers_as_scipy_signal() -> None:
    rng = np.random.default_rng(1)
    sizes = [(1, 1), (1, 7), (7, 1), (2, 2), (97, 40)]
    sizes += [(int(rng.integers(1, 900)), int(rng.integers(1, 200))) for _ in range(200)]
    for first, second in sizes:
        a, b = rng.random(first), rng.random(second)
        np.testing.assert_array_equal(_convolve(a, b), fftconvolve(a, b))
