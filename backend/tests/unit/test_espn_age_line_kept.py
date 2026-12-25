"""A shortened phone alert keeps how old the ESPN lineup is."""

from __future__ import annotations

from datetime import UTC, datetime

from ontheclock.alerts_push.espn import read_note
from ontheclock.alerts_push.loop import MAX_LINES
from tests.unit.test_alerts_compose import BIG, OUT, SWAP, compose


def test_the_real_age_line_is_kept_when_the_message_is_cut() -> None:
    note = read_note(datetime(2027, 10, 3, 1, 10, tzinfo=UTC), "America/New_York")
    three = [OUT, SWAP, BIG]
    out = compose([[*three, note], three, three, three, three])
    assert len(out) <= MAX_LINES
    assert out[out.index(note) - 1] == OUT  # in its own league's part
