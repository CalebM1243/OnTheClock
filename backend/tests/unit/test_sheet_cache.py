"""What reading a typed ESPN league keeps in memory has a limit."""

from __future__ import annotations

import pytest

from ontheclock.sanity.leagues import League, _espn_read


def test_few_typed_espn_leagues_are_kept() -> None:
    for step in range(200):
        league = League(12, "1qb", "ppr", te_premium=step / 100, as_espn=True)
        assert league.scoring_settings.te_reception_bonus == pytest.approx(step / 100)
    assert _espn_read.cache_info().currsize <= 64
