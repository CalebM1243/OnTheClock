"""Late guillotine bids, from made-up ESPN snapshots worked out by hand."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

import pytest

from ontheclock.waivers.elimination import elimination_state, league_advice
from ontheclock.waivers.espn import EspnWaiverSnapshot, espn_advice
from ontheclock.waivers.guillotine_bids import late_bids

SPOTS = ((1, 18.0), (2, 14.0), (2, 12.0), (3, 14.0), (3, 12.0), (4, 9.0))
"""(ESPN position id, projected points): a QB, two RBs, two WRs and a TE."""


def _player(player_id: int, position: int, points: float) -> dict[str, Any]:
    return {
        "id": player_id,
        "fullName": f"Player {player_id}",
        "defaultPositionId": position,
        "proTeamId": 1 + player_id % 30,
        "projected": points,
        "seasonProjected": points * 3,
        "seasonPerGame": points,
    }


def _snapshot(
    teams: int = 4,
    free: tuple[tuple[int, int, float], ...] = ((900, 2, 24.0), (901, 3, 13.0)),
    **change: Any,
) -> EspnWaiverSnapshot:
    players = [_player(*p) for p in free]
    rosters = []
    for team in range(1, teams + 1):
        ids = [team * 100 + i for i in range(len(SPOTS))]
        players += [_player(p, pos, pts) for p, (pos, pts) in zip(ids, SPOTS, strict=True)]
        players.append(_player(team * 100 + 50, 2, 20.0))
        rosters.append(
            {
                "id": team,
                "players": [*ids, team * 100 + 50],
                "reserve": [team * 100 + 50],
                "faabSpent": 100,
                "waiverRank": team,
                "eliminatedInWeek": 0,
            }
        )
    raw: dict[str, Any] = {
        "season": 2026,
        "period": 16,
        "teamId": 1,
        "lineupSlotCounts": {"0": 1, "2": 2, "4": 2, "6": 1, "20": 1, "21": 1},
        "faabBudget": 500,
        "faabSpent": 100,
        "regularWeeks": 18,
        "playoffTeams": 0,
        "firstScoringPeriod": 1,
        "finalScoringPeriod": 18,
        "scoringType": "WEEKLY_ALL_PLAY_POINTS",
        "leagueType": 6,
        "teams": rosters,
        "players": players,
    }
    return EspnWaiverSnapshot.model_validate(raw | change)


def test_a_quarter_of_the_money_for_a_big_gain_and_a_dollar_for_a_small_one() -> None:
    snapshot = _snapshot()
    state = elimination_state(snapshot)
    assert state is not None
    moves = late_bids(snapshot, state)
    assert moves is not None
    # The RB (24) replaces the 12-point one: 12 points a week, a quarter of $400. Then the
    # WR (13) replaces the 12-point one: 1 point a week, $1. The IR player takes no spot.
    assert [(m.add.player_id, m.bid) for m in moves] == [("900", 100), ("901", 1)]
    assert moves[0].drop is None
    assert moves[1].drop is not None
    assert moves[1].drop.player_id != "900"
    assert moves[0].gain > moves[1].gain > 0
    advice = league_advice(snapshot, datetime(2026, 12, 22, tzinfo=UTC))
    assert advice.moves == moves
    assert [m.weeks_left for m in moves] == [3, 3]  # weeks 16 to 18


def test_no_free_player_who_helps_means_no_claim() -> None:
    snapshot = _snapshot(free=((900, 2, 1.0),))
    state = elimination_state(snapshot)
    assert state is not None
    assert late_bids(snapshot, state) == ()


@pytest.mark.parametrize(
    "change",
    [{"teams": 7}, {"faabBudget": None}, {"period": 19}],
    ids=["too many teams", "no FAAB", "season over"],
)
def test_outside_what_was_tested_the_usual_moves_stand(change: dict[str, Any]) -> None:
    snapshot = _snapshot(**change)
    state = elimination_state(snapshot)
    assert state is not None
    assert late_bids(snapshot, state) is None
    read = datetime(2026, 12, 22, tzinfo=UTC)
    assert league_advice(snapshot, read).moves == espn_advice(snapshot, read).moves


def test_a_person_who_is_out_gets_nothing() -> None:
    teams = [t.model_dump(by_alias=True) for t in _snapshot().teams]
    teams[0]["eliminatedInWeek"] = 12
    snapshot = EspnWaiverSnapshot.model_validate(
        _snapshot().model_dump(by_alias=True) | {"teams": teams}
    )
    state = elimination_state(snapshot)
    assert state is not None
    assert late_bids(snapshot, state) is None
    assert league_advice(snapshot, datetime(2026, 12, 22, tzinfo=UTC)).moves == ()
