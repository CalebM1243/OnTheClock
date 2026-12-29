"""Guillotine leagues: who is out, money left and waiver rank, from made-up snapshots."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

import pytest
from fastapi.testclient import TestClient

from ontheclock.config import Settings
from ontheclock.main import create_app
from ontheclock.waivers.elimination import elimination_state, is_guillotine, league_advice
from ontheclock.waivers.espn import EspnWaiverSnapshot

ALIVE = {8: (820, 4), 3: (1000, 1), 7: (966, 2), 5: (855, 3)}
"""team id -> (FAAB counter, waiver rank): 180, 0, 34 and 145 left of 1000."""


def _team(team_id: int, **extra: Any) -> dict[str, Any]:
    if team_id in ALIVE:
        spent, rank = ALIVE[team_id]
        base: dict[str, Any] = {
            "id": team_id,
            "players": [team_id * 100, team_id * 100 + 1],
            "reserve": [],
            "faabSpent": spent,
            "waiverRank": rank,
            "eliminatedInWeek": 0,
        }
    else:
        base = {"id": team_id, "players": [], "faabSpent": 500, "eliminatedInWeek": 9}
    return base | extra


def _snapshot(teams: list[dict[str, Any]] | None = None, **change: Any) -> EspnWaiverSnapshot:
    raw: dict[str, Any] = {
        "season": 2026,
        "period": 16,
        "teamId": 8,
        "lineupSlotCounts": {"0": 1, "2": 2, "4": 2, "20": 5},
        "faabBudget": 1000,
        "faabSpent": 820,
        "regularWeeks": 18,
        "playoffTeams": 0,
        "firstScoringPeriod": 8,
        "finalScoringPeriod": 18,
        "scoringType": "WEEKLY_ALL_PLAY_POINTS",
        "leagueType": 6,
        "teams": teams if teams is not None else [_team(i) for i in range(1, 13)],
        "players": [],
    }
    return EspnWaiverSnapshot.model_validate(raw | change)


def test_twelve_teams_four_alive() -> None:
    state = elimination_state(_snapshot())
    assert state is not None
    assert {t.team_id: (t.budget_left, t.waiver_rank) for t in state.alive} == {
        8: (180, 4),
        3: (0, 1),
        7: (34, 2),
        5: (145, 3),
    }
    assert sorted(state.out) == [1, 2, 4, 6, 9, 10, 11, 12]
    assert (state.week, state.final_week, state.weeks_left) == (16, 18, 3)


def test_the_first_week_and_the_last() -> None:
    teams = [_team(i) for i in ALIVE]
    start = elimination_state(_snapshot(teams, period=8))
    assert start is not None
    assert start.weeks_left == 11
    assert not start.out
    end = elimination_state(_snapshot(teams, period=18))
    assert end is not None
    assert end.weeks_left == 1


def test_other_leagues_are_none() -> None:
    assert elimination_state(_snapshot(scoringType="H2H_POINTS", leagueType=None)) is None
    assert elimination_state(_snapshot(scoringType=None, leagueType=None)) is None
    assert elimination_state(_snapshot(scoringType="H2H_POINTS", leagueType=3)) is None
    # League type 6 is enough, whatever the scoring type says.
    assert is_guillotine(_snapshot(scoringType="H2H_POINTS"))
    assert is_guillotine(_snapshot(scoringType=None))
    # ESPN's plain all-play league has the same scoring type and nobody goes out.
    teams = [_team(i) for i in ALIVE]
    assert elimination_state(_snapshot(teams, leagueType=5)) is None
    assert not is_guillotine(_snapshot(teams, leagueType=5))
    # Without the type the scoring type decides; with an elimination it always does.
    assert is_guillotine(_snapshot(teams, leagueType=None))
    assert is_guillotine(_snapshot(leagueType=0))
    first_out = [_team(8), _team(1, eliminatedInWeek=1)]
    assert is_guillotine(_snapshot(first_out, leagueType=5))


def test_an_empty_roster_counts_only_when_espn_says_nothing() -> None:
    silent = [
        _team(8, eliminatedInWeek=None),
        _team(3, eliminatedInWeek=None),
        _team(1, eliminatedInWeek=None),
    ]
    state = elimination_state(_snapshot(silent))
    assert state is not None
    assert state.out == {1: None}
    # ESPN's "still in" beats an empty roster.
    kept = elimination_state(_snapshot([_team(8), _team(1, eliminatedInWeek=0)]))
    assert kept is not None
    assert not kept.out
    # Not in the first week, nor when the first week is unknown.
    for change in ({"period": 8}, {"firstScoringPeriod": None}):
        unsure = elimination_state(_snapshot(silent, **change))
        assert unsure is not None
        assert not unsure.out
    # Nor when every roster came back empty (a bad read).
    empty = [_team(i, players=[], eliminatedInWeek=None) for i in (8, 3)]
    bad = elimination_state(_snapshot(empty))
    assert bad is not None
    assert not bad.out


@pytest.mark.parametrize(
    ("spent", "left"),
    [(None, None), (-200, 1200), (100_000, 0), (0, 1000)],
)
def test_odd_counters(spent: int | None, left: int | None) -> None:
    state = elimination_state(_snapshot([_team(8, faabSpent=spent)]))
    assert state is not None
    assert state.alive[0].budget_left == left


def test_a_team_out_this_week_is_out() -> None:
    listed = _team(1, eliminatedInWeek=16, players=[100, 101])
    state = elimination_state(_snapshot([_team(8), listed]))
    assert state is not None
    assert state.out == {1: 16}


def test_the_card_says_why_you_are_out() -> None:
    marked, _ = _posted(teams=[_team(8, eliminatedInWeek=12), _team(3)])
    assert marked["guillotine"]["outWeek"] == 12
    guessed, _ = _posted(teams=[_team(8, eliminatedInWeek=None, players=[]), _team(3)])
    assert (guessed["guillotine"]["youAreOut"], guessed["guillotine"]["outWeek"]) == (True, None)


def test_odd_data() -> None:
    assert elimination_state(_snapshot([_team(1), _team(2)], teamId=1)) is None  # all out
    later = elimination_state(_snapshot([_team(8, eliminatedInWeek=20)]))
    assert later is not None
    assert not later.out
    no_money = elimination_state(_snapshot(faabBudget=None))
    assert no_money is not None
    assert no_money.alive[0].budget_left is None
    no_end = elimination_state(_snapshot(finalScoringPeriod=None))
    assert no_end is not None
    assert no_end.final_week == 18


def test_the_kept_league_says_it_is_a_guillotine() -> None:
    app = create_app(Settings(environment="test", api_requests_per_minute=100_000))
    player = {"id": 800, "fullName": "A Runner", "defaultPositionId": 2, "projected": 10.0}
    with TestClient(app) as api:
        for league, scoring, kind in (("1", "WEEKLY_ALL_PLAY_POINTS", 6), ("2", "H2H_POINTS", 3)):
            body = _snapshot(scoringType=scoring, leagueType=kind, players=[player]).model_dump(
                mode="json", by_alias=True
            )
            sent = api.post(f"/api/v1/espn/leagues/{league}/waivers", json=body)
            assert sent.status_code == 200, sent.text
        kept = {k["leagueId"]: k["guillotine"] for k in api.get("/api/v1/espn/leagues").json()}
    assert kept == {"1": True, "2": False}


def _posted(**change: Any) -> tuple[dict[str, Any], dict[str, Any]]:
    """The answer to a sent snapshot, and the one kept for the League page."""
    app = create_app(Settings(environment="test", api_requests_per_minute=100_000))
    player = {"id": 800, "fullName": "A Runner", "defaultPositionId": 2, "projected": 10.0}
    body = _snapshot(players=[player], **change).model_dump(mode="json", by_alias=True)
    with TestClient(app) as api:
        sent = api.post("/api/v1/espn/leagues/1/waivers", json=body)
        assert sent.status_code == 200, sent.text
        kept = api.get("/api/v1/espn/leagues/1/waivers")
    return sent.json(), kept.json()


def test_the_waivers_answer_lists_who_is_left() -> None:
    teams = [_team(i) for i in range(1, 13)]
    teams[2]["name"] = "Made-up Three"
    sent, kept = _posted(teams=teams)
    assert sent == kept
    guillotine = sent["guillotine"]
    assert (guillotine["weeksLeft"], guillotine["finalWeek"]) == (3, 18)
    assert (guillotine["teamsOut"], guillotine["youAreOut"]) == (8, False)
    assert [
        (t["name"], t["mine"], t["budgetLeft"], t["waiverRank"]) for t in guillotine["teams"]
    ] == [
        ("Team 8", True, 180, 4),
        ("Team 5", False, 145, 3),
        ("Team 7", False, 34, 2),
        ("Made-up Three", False, 0, 1),
    ]
    assert sent["budgetLeft"] == 180


def test_an_unknown_budget_stays_unknown() -> None:
    teams = [_team(8, faabSpent=None), _team(3)]
    sent, _ = _posted(teams=teams, faabSpent=0)
    assert sent["budgetLeft"] is None
    assert [t["budgetLeft"] for t in sent["guillotine"]["teams"]] == [0, None]


def test_other_leagues_have_no_guillotine_and_an_out_team_is_told() -> None:
    other, _ = _posted(scoringType="H2H_POINTS", leagueType=3)
    assert other["guillotine"] is None
    out, _ = _posted(teams=[_team(8, eliminatedInWeek=12), _team(3)])
    assert out["guillotine"]["youAreOut"] is True


def test_a_decided_season_and_a_league_without_faab() -> None:
    going, _ = _posted()
    assert (going["guillotine"]["over"], going["guillotine"]["usesFaab"]) == (False, True)
    one, _ = _posted(teams=[_team(8)])
    assert one["guillotine"]["over"] is True
    past, _ = _posted(period=19, faabBudget=None)
    assert (past["guillotine"]["over"], past["guillotine"]["usesFaab"]) == (True, False)


READ_AT = datetime(2026, 12, 22, tzinfo=UTC)


def _player(player_id: int, points: float) -> dict[str, Any]:
    """A running back ESPN projects for ``points`` this week and each later one."""
    return {
        "id": player_id,
        "fullName": f"Back {player_id}",
        "defaultPositionId": 2,
        "projected": points,
        "seasonProjected": points * 3,
        "seasonPerGame": points,
    }


def _league(mine: int, out_keeps: list[int]) -> EspnWaiverSnapshot:
    """Team 8 is in; team 9 is out and ESPN may still list ``out_keeps`` on it."""
    teams = [
        _team(8, players=[1, 2]),
        _team(3, players=[3]),
        _team(9, players=out_keeps),
    ]
    players = [_player(1, 5.0), _player(2, 4.0), _player(3, 9.0), _player(4, 20.0)]
    return _snapshot(teams, teamId=mine, players=players)


def test_a_knocked_out_teams_players_are_free() -> None:
    moves = league_advice(_league(8, out_keeps=[4]), READ_AT).moves
    assert moves
    assert moves[0].add.player_id == "4"
    assert "3" not in {m.add.player_id for m in moves}  # a living team's stays his


@pytest.mark.parametrize("out_keeps", [[], [4]])
def test_no_advice_to_a_team_that_is_out(out_keeps: list[int]) -> None:
    advice = league_advice(_league(9, out_keeps), READ_AT)
    assert (advice.moves, advice.alerts, advice.starters, advice.roster) == ((), (), (), ())
    assert advice.budget_left is None
    assert advice.stream_pool is None


@pytest.mark.parametrize(("mine", "told"), [(8, ["2"]), (9, [])])
def test_only_a_living_team_is_told_to_empty_injured_reserve(mine: int, told: list[str]) -> None:
    league = _league(mine, out_keeps=[4])
    teams = [
        t.model_copy(update={"reserve": [p for p in t.players if p in (2, 4)]})
        for t in league.teams
    ]
    players = [p.model_copy(update={"injury_status": "ACTIVE"}) for p in league.players]
    league = league.model_copy(update={"teams": teams, "players": players})
    advice = league_advice(league, READ_AT)
    assert [r.player.player_id for r in advice.ir_returns] == told


def test_other_leagues_get_the_usual_advice() -> None:
    league = _league(9, out_keeps=[4]).model_copy(
        update={"league_type": 0, "scoring_type": "H2H_POINTS"}
    )
    advice = league_advice(league, READ_AT)
    assert [p.player_id for p in advice.roster] == ["4"]
    assert advice.budget_left is not None


def test_my_unknown_money_means_no_bids() -> None:
    """ESPN sent no counter for my team: moves are still named, but none with a bid."""
    league = _league(8, out_keeps=[4])
    teams = [t.model_copy(update={"faab_spent": None}) if t.id == 8 else t for t in league.teams]
    advice = league_advice(league.model_copy(update={"teams": teams, "faab_spent": 0}), READ_AT)
    assert advice.moves
    assert advice.budget_left is None
    assert all(m.bid is None for m in advice.moves)


def test_the_last_week_itself_is_not_over() -> None:
    last, _ = _posted(period=18)
    assert last["guillotine"]["over"] is False
    assert last["guillotine"]["weeksLeft"] == 1


def test_a_rival_without_a_counter_leaves_my_bids_alone() -> None:
    league = _league(8, out_keeps=[4])
    teams = [t.model_copy(update={"faab_spent": None}) if t.id == 3 else t for t in league.teams]
    advice = league_advice(league.model_copy(update={"teams": teams}), READ_AT)
    assert advice.budget_left == 180
    assert advice.moves
    assert all(m.bid is not None for m in advice.moves)


def test_a_knocked_out_teams_injured_reserve_is_free_too() -> None:
    league = _league(8, out_keeps=[4])
    teams = [t.model_copy(update={"reserve": [4]}) if t.id == 9 else t for t in league.teams]
    moves = league_advice(league.model_copy(update={"teams": teams}), READ_AT).moves
    assert moves[0].add.player_id == "4"


def test_unknown_money_is_listed_last_and_equal_money_by_waiver_rank() -> None:
    teams = [
        _team(8, faabSpent=None, waiverRank=1),
        _team(3, faabSpent=900, waiverRank=3),
        _team(7, faabSpent=900, waiverRank=2),
        _team(5, faabSpent=1000, waiverRank=4),
    ]
    sent, _ = _posted(teams=teams, faabSpent=0)
    listed = [(t["name"], t["budgetLeft"]) for t in sent["guillotine"]["teams"]]
    assert listed == [("Team 7", 100), ("Team 3", 100), ("Team 5", 0), ("Team 8", None)]


def test_the_answer_lists_who_is_out_latest_first() -> None:
    teams = [
        _team(8),
        _team(1, eliminatedInWeek=3),
        _team(2, eliminatedInWeek=12),
        _team(3, eliminatedInWeek=12),
        _team(4, eliminatedInWeek=None, players=[]),
    ]
    sent, kept = _posted(teams=teams)
    assert sent == kept
    guillotine = sent["guillotine"]
    assert [(t["teamId"], t["week"]) for t in guillotine["out"]] == [
        (2, 12),
        (3, 12),
        (1, 3),
        (4, None),
    ]
    assert [t["teamId"] for t in guillotine["teams"]] == [8]
    nobody, _ = _posted(teams=[_team(8), _team(3)])
    assert nobody["guillotine"]["out"] == []
