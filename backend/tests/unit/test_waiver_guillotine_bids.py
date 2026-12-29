"""Guillotine bids, from made-up ESPN snapshots worked out by hand."""

from __future__ import annotations

import asyncio
import json
import random
import time
from collections.abc import Callable, Mapping
from dataclasses import replace
from datetime import UTC, datetime
from itertools import combinations
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from ontheclock.adapters.espn.mapping import nfl_team
from ontheclock.api import waivers as waiver_api
from ontheclock.api.waivers import get_espn_store_of
from ontheclock.config import Settings
from ontheclock.domain.enums import Position
from ontheclock.main import create_app
from ontheclock.waivers import guillotine_bids as bids
from ontheclock.waivers.alerts import AlertAction, following
from ontheclock.waivers.elimination import elimination_state, league_advice
from ontheclock.waivers.espn import EspnWaiverSnapshot, SleeperStatus, espn_advice
from ontheclock.waivers.espn_inputs import NOTHING
from ontheclock.waivers.guillotine_bids import (
    Resting,
    _likely_to_sit,
    guillotine_bids,
    horizon,
    simple_claims,
)
from ontheclock.waivers.live import LiveAdvice, LivePlayer
from ontheclock.waivers.matchup import GameLines, WeekLines
from ontheclock.waivers.replay import SeatView, best_lineup, lineup_seats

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
    moves = guillotine_bids(snapshot, state)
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
    assert guillotine_bids(snapshot, state) == ()


@pytest.mark.parametrize(
    "change",
    [{"faabBudget": None}, {"period": 19}],
    ids=["no FAAB", "season over"],
)
def test_outside_what_was_tested_the_usual_moves_stand(change: dict[str, Any]) -> None:
    snapshot = _snapshot(**change)
    state = elimination_state(snapshot)
    assert state is not None
    assert guillotine_bids(snapshot, state) is None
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
    assert guillotine_bids(snapshot, state) is None
    assert league_advice(snapshot, datetime(2026, 12, 22, tzinfo=UTC)).moves == ()


def _full_league(teams: int = 6, period: int = 16) -> EspnWaiverSnapshot:
    """Every team has a full roster of seven (a spare RB on the bench). Each player is
    worth the same every week, so the gains can be worked out by hand."""

    def player(player_id: int, position: int, points: float) -> dict[str, Any]:
        entry = _player(player_id, position, points)
        entry["seasonPerGame"] = points / 0.92  # later weeks count 92% of a game
        entry["seasonProjected"] = 0.0
        return entry

    free = ((900, 2, 24.0), (901, 3, 20.0), (902, 4, 11.5), (903, 1, 18.5), (904, 2, 5.0))
    players = [player(*p) for p in free]
    rosters = []
    for team in range(1, teams + 1):
        # Big leagues start at 10100 so no roster reaches the free players, 900-904.
        ids = [(10000 if teams > 8 else 0) + team * 100 + i for i in range(7)]
        spots = (*SPOTS, (2, 3.0))
        players += [player(p, pos, pts) for p, (pos, pts) in zip(ids, spots, strict=True)]
        rosters.append(
            {"id": team, "players": ids, "faabSpent": 100, "eliminatedInWeek": 0}
        )  # fmt: skip
    return _snapshot(teams=4).__class__.model_validate(
        _snapshot().model_dump(by_alias=True)
        | {"teams": rosters, "players": players, "period": period}
    )


def _claims(snapshot: EspnWaiverSnapshot) -> list[tuple[str, str | None, int | None, float]]:
    state = elimination_state(snapshot)
    assert state is not None
    moves = guillotine_bids(snapshot, state)
    assert moves is not None
    return [
        (m.add.player_id, m.drop.player_id if m.drop else None, m.bid, round(m.gain, 2))
        for m in moves
    ]


def test_three_claims_from_a_full_roster_at_six_teams() -> None:
    # $400 and three weeks. The RB adds 12 a week (24 for 12): $100, dropping the spare.
    # Then the WR adds 8 (20 for 12) for a quarter of $300, then the TE 2.5 for a
    # quarter of $225. The QB (half a point) is a fourth claim, which is never made.
    assert _claims(_full_league()) == [
        ("900", "106", 100, 36.0),
        ("901", "104", 75, 24.0),  # the WR he replaces
        ("902", "105", 56, 7.5),  # the TE he replaces
    ]


def test_two_teams_still_get_bids_and_one_does_not() -> None:
    assert len(_claims(_full_league(teams=2))) == 3
    state = elimination_state(_full_league(teams=1))
    assert state is not None
    assert guillotine_bids(_full_league(teams=1), state) is None


def test_a_free_player_who_has_played_counts_from_next_week() -> None:
    state = elimination_state(_full_league())
    assert state is not None
    moves = guillotine_bids(_full_league(), state, frozenset({"900"}))
    assert moves is not None
    # The RB (24 for 12) now adds 12 points in two of the three weeks: 24, not 36. That
    # ties the WR, and the lower id goes first. The TE's gain is unchanged.
    assert [(m.add.player_id, round(m.gain, 2), m.from_next_week) for m in moves] == [
        ("900", 24.0, True),
        ("901", 24.0, False),
        ("902", 7.5, False),
    ]


LOCKED = {"100": 0, "101": 2, "102": 2, "103": 4, "104": 4}
"""The person's QB, RBs and WRs, by ESPN's slot id; the TE (105) is still to play."""


def _in_the_last_week(free: tuple[tuple[int, int, float], ...]) -> EspnWaiverSnapshot:
    """The last week, once everyone in ``LOCKED`` has played."""
    raw = _snapshot(free=free, finalScoringPeriod=16).model_dump(by_alias=True)
    lineup = [{"playerId": int(p), "slotId": s, "locked": True} for p, s in LOCKED.items()]
    raw["lineup"] = [*lineup, {"playerId": 105, "slotId": 6, "locked": False}]
    return EspnWaiverSnapshot.model_validate(raw)


Played = Callable[[EspnWaiverSnapshot], LiveAdvice]


@pytest.fixture
def played(monkeypatch: pytest.MonkeyPatch) -> Played:
    """The page's advice once the games of everyone in ``LOCKED`` have started."""
    clubs = {nfl_team(1 + int(p) % 30) for p in LOCKED}
    monkeypatch.setattr(WeekLines, "started", lambda self, team, now: team in clubs)
    read = datetime(2026, 12, 27, tzinfo=UTC)
    return lambda snapshot: league_advice(snapshot, read, WeekLines(games={}, read_at=read), read)


def test_nobody_is_claimed_for_a_slot_a_played_starter_holds(played: Played) -> None:
    # The RB and the QB are better than the ones who played, whose slots are taken.
    assert played(_in_the_last_week(((900, 2, 24.0), (901, 1, 30.0)))).moves == ()


def test_a_slot_still_open_this_week_gets_a_claim(played: Played) -> None:
    advice = played(_in_the_last_week(((900, 2, 24.0), (902, 4, 12.0))))
    # Only the TE's slot is open: 12 points for 9.
    assert [(m.add.player_id, round(m.gain, 2)) for m in advice.moves] == [("902", 3.0)]


def test_a_taken_slot_is_open_again_next_week(played: Played) -> None:
    raw = _in_the_last_week(((900, 2, 24.0),)).model_dump(by_alias=True)
    snapshot = EspnWaiverSnapshot.model_validate(raw | {"finalScoringPeriod": 17})
    (move,) = played(snapshot).moves
    # The RB (24 for 12) helps in week 17 alone, where a player counts for 0.92 of his game.
    assert (move.add.player_id, round(move.gain, 2)) == ("900", 11.04)


@pytest.mark.parametrize(
    ("free", "claims"),
    [((902, 3, 14.5), []), ((900, 2, 20.0), [("900", "101")])],
    ids=["a WR who helps next week only", "a better RB"],
)
def test_no_claim_whose_drop_costs_more_than_it_adds(
    monkeypatch: pytest.MonkeyPatch, free: tuple[int, int, float], claims: list[tuple[str, str]]
) -> None:
    """Two weeks left, and all but the first RB (14 points) have played, the spare RB (3)
    too: he is the only one free to go. The WR adds 2.5 points next week and costs 14 now
    and 11 then. The RB (20 for 14) is worth it in both weeks."""
    clubs = {nfl_team(1 + i % 30) for i in (100, 102, 103, 104, 105, 106)}
    monkeypatch.setattr(WeekLines, "started", lambda self, team, now: team in clubs)
    raw = _full_league().model_dump(by_alias=True)
    players = [p for p in raw["players"] if p["id"] < 900]
    slots = {100: 0, 101: 2, 102: 2, 103: 4, 104: 4, 105: 6}
    lineup = [{"playerId": p, "slotId": s, "locked": p != 101} for p, s in slots.items()]
    change = {"players": [*players, _player(*free)], "lineup": lineup, "finalScoringPeriod": 17}
    snapshot = EspnWaiverSnapshot.model_validate(raw | change)
    read = datetime(2026, 12, 27, tzinfo=UTC)
    advice = league_advice(snapshot, read, WeekLines(games={}, read_at=read), read)
    assert [(m.add.player_id, m.drop and m.drop.player_id) for m in advice.moves] == claims


def test_few_free_players_are_looked_at_when_none_is_worth_his_drop(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    looks = 0

    def never(*_: object) -> bool:
        nonlocal looks
        looks += 1
        return False

    monkeypatch.setattr(bids, "_worth_its_drop", never)
    raw = _full_league().model_dump(by_alias=True)
    players = [p for p in raw["players"] if p["id"] < 900]
    free = [_player(1000 + i, 2, 24.0) for i in range(100)]
    snapshot = EspnWaiverSnapshot.model_validate(raw | {"players": [*players, *free]})
    state = elimination_state(snapshot)
    assert state is not None
    assert guillotine_bids(snapshot, state) == ()
    assert looks == bids.MOST_LOOKED_AT


def test_the_page_knows_which_games_have_kicked_off(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(WeekLines, "started", lambda self, team, now: team is not None)
    read = datetime(2026, 12, 22, tzinfo=UTC)
    raw = _full_league().model_dump(by_alias=True)
    raw["lineupSlotCounts"][20] += 1  # a spare spot: everyone held has played and is locked
    snapshot = EspnWaiverSnapshot.model_validate(raw)
    advice = league_advice(snapshot, read, WeekLines(games={}, read_at=read), read)
    assert advice.moves
    assert all(m.from_next_week and m.drop is None for m in advice.moves)


def test_the_news_alert_names_the_move_the_page_lists() -> None:
    """A starter is out and an IR spot is open. The usual moves would put him there; the
    guillotine's bid drops someone, and the alert says the same."""
    raw = _full_league().model_dump(by_alias=True)
    for player in raw["players"]:
        if player["id"] in (101, 102):  # both his starting backs
            player |= {"injuryStatus": "OUT", "projected": 0.0}
    snapshot = EspnWaiverSnapshot.model_validate(raw)
    read = datetime(2026, 12, 22, tzinfo=UTC)
    usual = espn_advice(snapshot, read)
    assert any(a.replacement is not None and a.replacement.to_ir for a in usual.alerts)

    advice = league_advice(snapshot, read)
    move = next(m for m in advice.moves if m.add.position is Position.RB)
    assert move.drop is not None
    told = [a for a in advice.alerts if a.replacement is not None]
    assert {a.player.player_id for a in told} == {"101", "102"}
    assert all(a.replacement == move for a in told)


def test_the_news_alert_names_no_pickup_when_the_page_lists_none_at_his_position() -> None:
    raw = _full_league().model_dump(by_alias=True)
    for player in raw["players"]:
        if player["id"] == 101:
            player |= {"injuryStatus": "OUT", "projected": 0.0}
    advice = league_advice(
        EspnWaiverSnapshot.model_validate(raw), datetime(2026, 12, 22, tzinfo=UTC)
    )
    (alert,) = following(advice.alerts, [m for m in advice.moves if m.add.position is Position.WR])
    assert (alert.action, alert.replacement) == (AlertAction.SIT, None)
    assert alert.points_at_stake == advice.alerts[0].points_at_stake


def test_a_later_drop_never_counts_on_an_earlier_claim() -> None:
    # A better TE first (dropping the spare RB), then a WR. Without the safe
    # drop the old TE would go next. The second claim must not
    # drop the old TE: if the first one loses, nobody else could start there.
    free = ((900, 4, 24.0), (901, 3, 20.0))
    base = _full_league().model_dump(by_alias=True)
    players = [p for p in base["players"] if p["id"] < 900]
    players += [_player(*p) | {"seasonPerGame": p[2] / 0.92} for p in free]
    snapshot = EspnWaiverSnapshot.model_validate(base | {"players": players})
    claims = _claims(snapshot)
    assert [(add, drop) for add, drop, _, _ in claims][:2] == [("900", "106"), ("901", "104")]
    assert all(drop != "105" for _, drop, _, _ in claims)


def test_the_only_player_at_a_position_goes_for_one_who_plays_it() -> None:
    free = ((902, 4, 24.0),)
    base = _full_league().model_dump(by_alias=True)
    players = [p for p in base["players"] if p["id"] < 900]
    players += [_player(*p) | {"seasonPerGame": p[2] / 0.92} for p in free]
    snapshot = EspnWaiverSnapshot.model_validate(base | {"players": players})
    state = elimination_state(snapshot)
    assert state is not None
    moves = guillotine_bids(snapshot, state)
    assert moves is not None
    assert moves[0].drop is not None
    assert moves[0].add.player_id == "902"
    assert moves[0].drop.player_id in {"105", "106"}


def _espn_had_him_out() -> EspnWaiverSnapshot:
    base = _snapshot().model_dump(by_alias=True)
    for player in base["players"]:
        if player["id"] == 900:  # ESPN projects nothing for a player it has out
            player |= {"injuryStatus": "OUT", "projected": 0.0}
    return EspnWaiverSnapshot.model_validate(base)


def _bids(
    snapshot: EspnWaiverSnapshot, statuses: dict[int, SleeperStatus] | None = None
) -> list[tuple[str, int | None]]:
    state = elimination_state(snapshot)
    assert state is not None
    moves = guillotine_bids(snapshot, state, statuses=statuses)
    assert moves is not None
    read = datetime(2026, 12, 22, tzinfo=UTC)
    assert league_advice(snapshot, read, statuses=statuses).moves == moves
    return [(m.add.player_id, m.bid) for m in moves]


@pytest.mark.parametrize(
    ("status", "bids"),
    [
        # He may be back for weeks 17 and 18: worth a dollar, not a quarter of the money.
        ("Out", [("900", 1), ("901", 1)]),
        ("IR", [("901", 1)]),
    ],
)
def test_news_after_the_read_cuts_the_bid_on_a_hurt_free_player(
    status: str, bids: list[tuple[str, int]]
) -> None:
    assert _bids(_snapshot()) == [("900", 100), ("901", 1)]
    assert _bids(_snapshot(), {900: SleeperStatus(status, projected=False)}) == bids


def test_a_free_player_cleared_after_the_read_is_bid_on_in_full() -> None:
    assert _bids(_espn_had_him_out()) == [("900", 1), ("901", 1)]
    cleared = {900: SleeperStatus(None, projected=True)}
    assert _bids(_espn_had_him_out(), cleared) == [("900", 100), ("901", 1)]


class _Fixed:
    """Every player scores the same every week."""

    def __init__(self, worth: dict[str, float]) -> None:
        self.worth = worth

    def per_game(self, player_id: str, week: int) -> float:
        return self.worth[player_id]

    def outlook(self, player_id: str, week: int, now: int) -> float:
        return self.worth[player_id]

    def expected(self, player_id: str, week: int) -> float:
        return self.worth[player_id]


def _random_view(rng: random.Random) -> SeatView:
    names = rng.choice(
        [
            ["QB", "RB", "RB", "WR", "WR", "TE", "FLEX", "K", "DEF"],
            ["QB", "RB", "RB", "WR", "WR", "TE", "FLEX", "FLEX"],
            ["QB", "QB", "RB", "WR", "WR", "TE", "FLEX"],
        ]
    )
    bench = rng.choice([0, 1, 2, 3])
    worth: dict[str, float] = {}
    positions: dict[str, Position] = {}

    def new(position: Position, low: float, high: float) -> str:
        player = str(len(worth))
        worth[player] = rng.uniform(low, high)
        positions[player] = position
        return player

    flex = [Position.RB, Position.WR, Position.TE]
    roster = [new(rng.choice(flex) if n == "FLEX" else Position(n), 2, 20) for n in names]
    roster += [new(rng.choice([Position.QB, *flex]), 0, 15) for _ in range(bench)]
    if rng.random() < 0.2:
        roster.pop()
    free = [new(rng.choice(list(Position)[:6]), 0, 26) for _ in range(12)]
    return SeatView(
        week=15,
        remaining=(15, 16),
        roster=frozenset(roster),
        free=frozenset(free),
        budget=100,
        roster_cap=len(names) + bench,
        seats=lineup_seats(names),
        positions=positions,
        knowledge=_Fixed(worth),
    )


def _filled(view: SeatView, roster: set[str]) -> int:
    worth = dict.fromkeys(roster, 1.0)
    return len(best_lineup(view.seats, sorted(roster), view.positions, worth))


def test_whichever_claims_win_no_starting_seat_is_left_empty() -> None:
    rng = random.Random(1)  # noqa: S311
    claimed = 0
    for _ in range(150):
        view = _random_view(rng)
        claims = simple_claims(view)
        claimed += len(claims)
        today = _filled(view, set(view.roster))
        for count in range(1, len(claims) + 1):
            for won in combinations(claims, count):
                roster = set(view.roster) - {c.drop for c in won} | {c.add for c in won}
                assert len(roster) <= view.roster_cap
                assert _filled(view, roster) >= today
    assert claimed > 200


def test_a_rostered_player_espn_does_not_list_is_never_the_drop() -> None:
    base = _full_league().model_dump(by_alias=True)
    base["players"] = [p for p in base["players"] if p["id"] != 106]
    claims = _claims(EspnWaiverSnapshot.model_validate(base))
    assert claims
    # A full roster, so every claim names a drop the page can show.
    assert all(drop not in (None, "106") for _, drop, _, _ in claims)


def test_a_full_roster_with_an_empty_spot_still_gets_claims() -> None:
    base = _full_league().model_dump(by_alias=True)
    for player in base["players"]:
        if player["id"] == 105:  # the only TE is now a third-string RB: nobody at TE
            player["defaultPositionId"] = 2
    claims = _claims(EspnWaiverSnapshot.model_validate(base))
    assert claims
    assert all(drop is not None for _, drop, _, _ in claims)


def test_a_regular_whose_club_has_its_seed_counts_for_less_in_week_18() -> None:
    snapshot = _full_league(period=18)
    state = elimination_state(snapshot)
    assert state is not None
    club = next(p for p in snapshot.players if p.id == 900).pro_team_id
    team = nfl_team(club)
    assert team is not None
    full = guillotine_bids(snapshot, state)
    rested = guillotine_bids(snapshot, state, settled=frozenset({team}))
    assert full is not None
    assert rested is not None
    # One week left. The RB adds 12 points (24 for 12): $100. Rested, he is worth 6.72,
    # less than the 12-point starter, so he is not claimed at all.
    assert (full[0].add.player_id, full[0].gain) == ("900", 12.0)
    assert "900" not in [m.add.player_id for m in rested]


def test_resting_changes_week_18_only_and_leaves_backups_alone() -> None:
    state = elimination_state(_full_league())
    assert state is not None
    everyone = frozenset(t for i in range(1, 35) if (t := nfl_team(i)) is not None)
    raw = _full_league().model_dump(by_alias=True)
    for player in raw["players"]:
        player["seasonPerGame"] = 5.0
    weak = EspnWaiverSnapshot.model_validate(raw)
    strong = guillotine_bids(_full_league(), state, settled=everyone)
    assert strong is not None
    # Week 16: two weeks still count in full, the third at 28%.
    assert strong[0].gain == pytest.approx(12 * 2.28)
    assert guillotine_bids(weak, state, settled=everyone) == guillotine_bids(weak, state)


def test_a_regular_is_ten_points_a_game_at_a_position_that_rests() -> None:
    state = elimination_state(_full_league(period=18))
    assert state is not None
    club = nfl_team(next(p for p in _full_league().players if p.id == 900).pro_team_id)
    assert club is not None

    def player(points: float, position: Position) -> LivePlayer:
        return LivePlayer("1", "One", position, club, None, points, points)

    settled = frozenset({club})
    assert _likely_to_sit({"1": player(10.0, Position.TE)}, settled) == {"1"}
    assert _likely_to_sit({"1": player(9.9, Position.TE)}, settled) == set()
    assert _likely_to_sit({"1": player(15.0, Position.K)}, settled) == set()
    assert _likely_to_sit({"1": player(15.0, Position.DEF)}, settled) == set()


def test_a_rested_player_counts_for_less_in_week_18_however_he_is_asked_for() -> None:
    rested = Resting(_Fixed({"1": 10.0}), frozenset({"1"}))
    assert rested.expected("1", 18) == pytest.approx(2.8)
    assert rested.outlook("1", 18, 18) == pytest.approx(2.8)
    assert (rested.expected("1", 17), rested.outlook("1", 17, 17)) == (10.0, 10.0)
    assert rested.per_game("1", 18) == 10.0


class _Seeds(GameLines):
    """A schedule that answers the settled clubs only once ``known`` is set."""

    known: frozenset[str] | None = None

    async def settled_clubs(self, season: int) -> frozenset[str] | None:
        return self.known

    async def week(self, season: int, week: int) -> WeekLines | None:
        return None

    async def byes(self, season: int) -> Mapping[str, int] | None:
        return None


def _quiet_app() -> FastAPI:
    return create_app(
        Settings(
            environment="test",
            api_requests_per_minute=100000,
            espn_waiver_form=False,
            espn_injury_news=False,
        )
    )


def test_seeds_worked_out_after_the_upload_change_the_kept_bids() -> None:
    snapshot = _full_league(period=18)
    club = nfl_team(next(p for p in snapshot.players if p.id == 900).pro_team_id)
    assert club is not None
    body = json.dumps(snapshot.model_dump(by_alias=True, mode="json"))
    route = "/api/v1/espn/leagues/1/waivers"

    def adds(response: Any) -> list[str]:
        assert response.status_code == 200, response.text
        return [m["add"]["playerId"] for m in response.json()["moves"]]

    app = _quiet_app()
    with TestClient(app) as api:
        lines = app.state.game_lines = _Seeds()
        assert "900" in adds(api.post(route, content=body))  # not worked out yet
        lines.known = frozenset({club})
        assert "900" not in adds(api.get(route))
        assert "900" not in adds(api.get(route))
        assert "900" not in adds(api.post(route, content=body))


def test_late_kicker_values_keep_sleepers_numbers(monkeypatch: pytest.MonkeyPatch) -> None:
    given: list[object] = []
    real = league_advice

    def spy(*args: Any, **kwargs: Any) -> Any:
        given.append(kwargs.get("sleeper"))
        return real(*args, **kwargs)

    async def corrected(*args: object) -> dict[str, float]:
        return {}

    monkeypatch.setattr(waiver_api, "league_advice", spy)
    monkeypatch.setattr(waiver_api, "_corrected", corrected)
    snapshot = _full_league()
    app = _quiet_app()
    with TestClient(app):
        store = get_espn_store_of(app)
        read = datetime.now(UTC)
        store.put(
            "me", "1", 2026, league_advice(snapshot, read), read,
            snapshot=snapshot, inputs=replace(NOTHING, sleeper={900: 12.0}),
        )  # fmt: skip
        asyncio.run(waiver_api._with_late_values(app, "me", "1", _Seeds()))
    assert given == [{900: 12.0}]


def test_new_seeds_keep_the_kicker_values_already_had(monkeypatch: pytest.MonkeyPatch) -> None:
    given: list[object] = []
    real = league_advice

    def spy(*args: Any, **kwargs: Any) -> Any:
        given.append(args[5])
        return real(*args, **kwargs)

    monkeypatch.setattr(waiver_api, "league_advice", spy)
    snapshot = _full_league(period=18)
    club = nfl_team(1)
    assert club is not None
    app = _quiet_app()
    with TestClient(app):
        store = get_espn_store_of(app)
        read = datetime.now(UTC)
        store.put(
            "me", "1", 2026, league_advice(snapshot, read), read,
            snapshot=snapshot, inputs=replace(NOTHING, corrected={"5": 3.0}),
        )  # fmt: skip
        lines = _Seeds()
        lines.known = frozenset({club})
        asyncio.run(waiver_api._with_late_values(app, "me", "1", lines))
    assert given == [{"5": 3.0}]


def test_twelve_and_eighteen_teams_bid_a_quarter_of_what_is_left_over_four_weeks() -> None:
    for teams in (12, 18):
        # Week 3 of 18: the rule counts only this week and the next three.
        snapshot = _full_league(teams=teams, period=3)
        state = elimination_state(snapshot)
        assert state is not None
        assert len(state.alive) == teams
        moves = guillotine_bids(snapshot, state)
        assert moves is not None
        assert [m.bid for m in moves] == [100, 75, 56]  # a quarter of $400, $300, $225
        assert [m.weeks_left for m in moves] == [4, 4, 4]
        assert [m.add.player_id for m in moves] == ["900", "901", "902"]


def test_a_small_gain_early_is_a_dollar() -> None:
    snapshot = _snapshot(teams=12, free=((9000, 3, 13.0),), period=3)
    state = elimination_state(snapshot)
    assert state is not None
    moves = guillotine_bids(snapshot, state)
    assert moves is not None
    assert [m.bid for m in moves] == [1]


def test_early_weeks_count_four_weeks_and_the_end_of_the_season_caps_them() -> None:
    view = _random_view(random.Random(3))  # noqa: S311
    long = replace(view, week=3, remaining=tuple(range(3, 19)))
    assert horizon(long, 7).remaining == (3, 4, 5, 6)
    assert horizon(long, 6) is long
    assert horizon(long, None) is long
    assert horizon(long, 2) is long
    near_end = replace(view, week=16, remaining=(16, 17, 18))
    assert horizon(near_end, 12).remaining == (16, 17, 18)


def test_a_player_who_only_helps_after_four_weeks_is_not_bid_on_early() -> None:
    names = ["QB", "RB", "RB", "WR", "WR", "TE", "FLEX"]
    worth = {str(i): 10.0 for i in range(8)}
    positions = {str(i): Position.RB for i in range(8)}
    worth["99"] = 30.0
    positions["99"] = Position.RB

    class Late(_Fixed):
        def outlook(self, player_id: str, week: int, now: int) -> float:
            return self.worth[player_id] if player_id != "99" or week >= 7 else 0.0

    view = SeatView(
        week=3,
        remaining=tuple(range(3, 19)),
        roster=frozenset(str(i) for i in range(7)),
        free=frozenset({"7", "99"}),
        budget=100,
        roster_cap=9,
        seats=lineup_seats(names),
        positions=positions,
        knowledge=Late(worth),
    )
    early = simple_claims(view, teams_left=12)
    assert all(c.add != "99" for c in early)
    assert "99" in [c.add for c in simple_claims(view, teams_left=6)]


def test_every_answer_with_two_to_six_teams_is_the_old_one() -> None:
    rng = random.Random(7)  # noqa: S311
    for _ in range(60):
        view = _random_view(rng)
        for teams in range(2, 7):
            assert simple_claims(view, teams_left=teams) == simple_claims(view)
    for teams in range(2, 7):
        snapshot = _full_league(teams=teams)
        state = elimination_state(snapshot)
        assert state is not None
        moves = guillotine_bids(snapshot, state)
        assert moves is not None
        assert [m.weeks_left for m in moves] == [3, 3, 3]  # weeks 16 to 18, as before


def test_an_eighteen_team_league_answers_in_two_seconds() -> None:
    snapshot = _full_league(teams=18, period=3)
    state = elimination_state(snapshot)
    assert state is not None
    best = float("inf")
    for _ in range(3):  # the best of three, so a busy CI machine does not fail it
        start = time.monotonic()
        assert guillotine_bids(snapshot, state) is not None
        best = min(best, time.monotonic() - start)
    assert best < 2.0
