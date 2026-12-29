"""The Lineup tab in Sleeper leagues that start defensive players."""

from __future__ import annotations

from tests.conftest import FakeSleeperAPI
from tests.unit.test_lineup_api import _matchups, _read
from tests.unit.test_trades_api import LEAGUE, league

__all__ = ["league"]  # the Sleeper fixture, used by name


def _defenders(fake: FakeSleeperAPI) -> None:
    """The fixture league with two linebacker spots; each team holds two defenders."""
    base = fake.responses[f"/league/{LEAGUE}"]
    fake.responses[f"/league/{LEAGUE}"] = {
        **base,
        "roster_positions": [
            *base["roster_positions"][:4],
            "LB",
            "LB",
            *base["roster_positions"][4:],
        ],
    }
    rosters = fake.responses[f"/league/{LEAGUE}/rosters"]
    for roster, ids in zip(rosters, (["9001", "9002"], ["9003", "9004"]), strict=False):
        roster["players"] = [*roster["players"], *ids]


def test_a_filled_defender_spot_is_not_called_empty(league: FakeSleeperAPI) -> None:
    _defenders(league)
    mine, theirs = ["q1", "r1", "w1", "0", "9001", "0"], ["q2", "r2", "w2", "0", "9003", "9004"]
    body = _read(league, _matchups(mine, theirs)).json()
    holes = [(h["slot"], h["player"], h["reason"]) for h in body["holes"]]
    assert ("LB", None, "empty") in holes  # the one that really is empty
    assert [h for h in holes if h[0] == "LB"] == [("LB", None, "empty")]
    assert any("defensive players" in note for note in body["notes"])
