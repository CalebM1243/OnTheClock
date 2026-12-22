"""The survival engine from an ESPN snapshot, on a made-up Knockout league."""

from __future__ import annotations

from typing import Any

from ontheclock.waivers import survival as sv
from ontheclock.waivers.elimination import elimination_state
from ontheclock.waivers.espn import EspnWaiverSnapshot
from ontheclock.waivers.survival_espn import espn_survival

QUICK = sv.Settings(worlds=600, screen_worlds=200, time_limit=60.0)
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


def _snapshot(**change: Any) -> EspnWaiverSnapshot:
    players = [_player(900, 2, 24.0)]
    teams = []
    for team in range(1, 5):
        ids = [team * 100 + i for i in range(len(SPOTS))]
        players += [_player(p, pos, pts) for p, (pos, pts) in zip(ids, SPOTS, strict=True)]
        players.append(_player(team * 100 + 50, 2, 20.0))
        teams.append(
            {
                "id": team,
                "players": [*ids, team * 100 + 50],
                "reserve": [team * 100 + 50],
                "faabSpent": 100 * team,
                "waiverRank": team,
                "eliminatedInWeek": 0,
            }
        )
    raw: dict[str, Any] = {
        "season": 2026,
        "period": 16,
        "teamId": 1,
        "lineupSlotCounts": {"0": 1, "2": 2, "4": 2, "6": 1, "20": 3, "21": 1},
        "faabBudget": 500,
        "faabSpent": 100,
        "regularWeeks": 18,
        "playoffTeams": 0,
        "firstScoringPeriod": 1,
        "finalScoringPeriod": 18,
        "scoringType": "WEEKLY_ALL_PLAY_POINTS",
        "leagueType": 6,
        "teams": teams,
        "players": players,
    }
    return EspnWaiverSnapshot.model_validate(raw | change)


def test_claims_and_odds_from_a_snapshot() -> None:
    snapshot = _snapshot()
    state = elimination_state(snapshot)
    assert state is not None
    answer = espn_survival(snapshot, state, settings=QUICK)
    assert answer is not None
    assert [c.add for c in answer.claims][:1] == ["900"]
    assert answer.claims[0].drop is None  # the IR player doesn't take a bench spot
    assert answer.claims[0].bid <= 400
    assert set(answer.out_this_week) == {1, 2, 3, 4}
    assert abs(sum(answer.out_this_week.values()) - 1) < 1e-9
    assert max(answer.money_worth) == 400


def test_an_unknown_rival_budget_is_guessed_and_an_unknown_own_one_gives_nothing() -> None:
    teams = [t.model_dump(by_alias=True) for t in _snapshot().teams]
    teams[2].pop("faabSpent")
    teams[2]["faabSpent"] = None
    snapshot = _snapshot(teams=teams)
    state = elimination_state(snapshot)
    assert state is not None
    assert espn_survival(snapshot, state, settings=QUICK) is not None
    no_faab = _snapshot(faabBudget=None)
    state = elimination_state(no_faab)
    assert state is not None
    assert espn_survival(no_faab, state, settings=QUICK) is None


def test_nothing_to_advise_when_i_am_out_or_the_league_is_past_its_end() -> None:
    teams = [t.model_dump(by_alias=True) for t in _snapshot().teams]
    teams[0]["eliminatedInWeek"] = 12
    out = _snapshot(teams=teams)
    state = elimination_state(out)
    assert state is not None
    assert espn_survival(out, state, settings=QUICK) is None
    late = _snapshot(period=19)
    state = elimination_state(late)
    assert state is not None
    assert espn_survival(late, state, settings=QUICK) is None
