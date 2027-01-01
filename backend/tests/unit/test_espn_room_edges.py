"""An ESPN room's lines when the board it sends again can't be read."""

from __future__ import annotations

from tests.unit.test_espn_source import Clock, make_feeds, owner_line, start


def test_picks_ahead_of_a_board_that_cannot_be_read_are_kept() -> None:
    # The room rejoined, and everything came in one batch: the pick lines wait for the new
    # board, which says it all. Broken off on the way, it says nothing, so they count.
    source = start(make_feeds(Clock()))
    lines = [owner_line(source, n, 2000 + n) for n in range(1, 4)]
    result = source.push([*lines, "INIT !!!!", owner_line(source, 4, 2004)])
    assert result.picks == 4
    assert result.missing == ()
    held = {n: pick.player.platform_id for n, pick in source.tracker.picks.items()}
    assert held == {1: "2001", 2: "2002", 3: "2003", 4: "2004"}
