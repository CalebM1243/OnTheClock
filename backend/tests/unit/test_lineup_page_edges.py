"""What the Lineup tab is told about a close swap: an edge no other test noticed when the
code was broken on purpose."""

from __future__ import annotations

import pytest

from ontheclock.api.lineup import lineup_out
from ontheclock.lineups.live import live_week
from tests.unit.test_lineup_live import MONDAY, _flex, _late_swap


@pytest.mark.parametrize(("trail", "kind"), [(4.0, "safer"), (24.0, "more upside")])
def test_the_page_calls_the_late_swap_what_the_advice_calls_it(trail: float, kind: str) -> None:
    # The same swap: with a lead to keep it is the safer one, behind it has more upside.
    out = lineup_out(live_week(_late_swap(trail, high=9.8, steady=10.0), _flex(), MONDAY))
    assert out.upside is not None
    assert out.upside.swap.start is not None
    assert (out.upside.swap.start.player_id, out.upside.kind) == ("wild", kind)
