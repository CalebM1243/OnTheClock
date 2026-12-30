"""``GET /api/v1/league-news?platform=espn`` (#3046): told from the account's own copy of
the league's last season."""

from __future__ import annotations

from typing import Any

from ontheclock.adapters.espn.players import SleeperIndex, SleeperPlayer
from ontheclock.api.league_news import espn_holders
from ontheclock.domain.enums import Position
from ontheclock.practice.last_season import LastSeason


def _last(**changes: Any) -> LastSeason:
    pick = {"overallPickNumber": 1, "roundId": 1, "teamId": 1, "playerId": 11}
    body: dict[str, Any] = {
        "season": 2026,
        "teamId": 1,
        "readAt": "2027-01-05T00:00:00Z",
        "league": {
            "teams": [{"id": 1, "name": "Mine"}, {"id": 2, "name": "Alpha"}],
            "draftDetail": {"drafted": True, "picks": [pick]},
        },
        "players": [{"id": 11, "fullName": "Ada Example", "defaultPositionId": 2}],
        "owners": {},
        "places": [],
        "rosters": {"2": [11, 22, 99]},
    }
    return LastSeason.model_validate(body | changes)


def _index() -> SleeperIndex:
    return SleeperIndex(
        [
            SleeperPlayer("a", "Ada Example", Position.RB, "KC", espn_id=11),
            SleeperPlayer("b", "Bo Sample", Position.WR, "KC", espn_id=22),
        ]
    )


def test_whose_each_player_is_comes_from_the_draft_and_the_last_rosters() -> None:
    held = espn_holders(_last(), _index())
    assert set(held) == {"a", "b"}  # the one Sleeper doesn't know is left out
    assert (held["a"].team, held["a"].round, held["a"].drafted_by) == (2, 1, 1)
    assert (held["b"].team, held["b"].round) == (2, None)


def test_a_drafted_player_nobody_kept_stays_with_who_drafted_him() -> None:
    held = espn_holders(_last(rosters={}), _index())
    assert (held["a"].team, held["a"].round, held["a"].drafted_by) == (1, 1, None)
