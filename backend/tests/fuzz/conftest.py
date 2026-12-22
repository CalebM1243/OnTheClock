"""Hypothesis profiles for the property tests.

``ci`` (the default) is derandomized: every run tries the same cases, so a pull
request can't fail on a case an unrelated change happened to draw. ``explore`` draws
fresh cases each run and twenty times as many (see :func:`examples`); run it to look for new bugs:

    HYPOTHESIS_PROFILE=explore uv run pytest tests/fuzz

A failure it finds is replayed by the seed hypothesis prints; fix it, then pin it as a
plain unit test next to the code it broke.
"""

from __future__ import annotations

import os

from hypothesis import HealthCheck, settings

settings.register_profile(
    "ci",
    derandomize=True,
    database=None,
    deadline=None,
    print_blob=True,
    suppress_health_check=[HealthCheck.too_slow],
)
settings.register_profile(
    "explore",
    deadline=None,
    database=None,
    print_blob=True,
    suppress_health_check=[HealthCheck.too_slow],
)
PROFILE = os.environ.get("HYPOTHESIS_PROFILE", "ci")
settings.load_profile(PROFILE)
