"""An ESPN league's own draft rewound (#2263): the same answer as the same draft fed as
Sleeper's, players that can't be matched, traded and kept picks, and the routes."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from ontheclock.adapters.espn.players import SleeperIndex
from ontheclock.adapters.espn.schemas import EspnScoringItem
from ontheclock.backtest.rewind import RewindRefusedError
from ontheclock.domain.draft_order import position_of_pick
from ontheclock.domain.enums import DraftType, LeagueKind, Position, RosterSlot
from ontheclock.domain.models import ScoringSettings
from ontheclock.rewind.espn import EspnDraft, board, draft_of, lineup, matched, notes
from ontheclock.transactions.draft import DraftPick
from ontheclock.transactions.espn import EspnHistorySnapshot
from tests import backtest_helpers as h
from tests.conftest import FakeSleeperAPI
from tests.espn_helpers import read_player_list, whole_list
from tests.unit.test_league_copies import accounts, server  # noqa: F401  (fixtures)
from tests.unit.test_rewind_api import (  # noqa: F401  (fixtures)
    ROUTE,
    _api,
    _inline,
    _no_seal,
    packed,
    sleeper_draft,
    stats_api,
)

LEAGUE = "555"
MINE = 2
ESPN_POSITION = {Position.QB: 1, Position.RB: 2, Position.WR: 3, Position.TE: 4, Position.K: 5}
# The made-up league's lineup, as ESPN numbers its slots.
SLOT_IDS = {
    RosterSlot.QB: "0",
    RosterSlot.RB: "2",
    RosterSlot.WR: "4",
    RosterSlot.TE: "6",
    RosterSlot.FLEX: "23",
    RosterSlot.K: "17",
    RosterSlot.DEF: "16",
    RosterSlot.BENCH: "20",
}
PPR_ITEMS = [{"statId": 53, "points": 1.0}]


def _sleeper_list() -> dict[str, Any]:
    return whole_list(
        {
            f"p{n}": {
                "player_id": f"p{n}",
                "espn_id": 1000 + n,
                "first_name": "Player",
                "last_name": str(n),
                "position": h.position(n).value,
                "team": "KC",
                "active": True,
            }
            for n in range(1, h.PLAYERS + 1)
        }
    )


def _index() -> SleeperIndex:
    return SleeperIndex.from_payload(_sleeper_list())


def _history(order: list[int], *, teams: int, rounds: int) -> dict[str, Any]:
    picks = []
    for k, n in enumerate(order[: teams * rounds], start=1):
        place = position_of_pick(k, teams=teams, draft_type=DraftType.SNAKE)
        picks.append({"pick": k, "round": place.round, "team": place.slot, "player": 1000 + n})
    ids = [1000 + n for n in order[: teams * rounds]]
    rosters = [
        {"id": team, "players": ids[team - 1 :: teams], "starters": ids[team - 1 :: teams][:1],
         "points": {str(p): 1.0 for p in ids[team - 1 :: teams]}}
        for team in range(1, teams + 1)
    ]  # fmt: skip
    players = [
        {"id": p, "fullName": f"Player {p - 1000}",
         "defaultPositionId": ESPN_POSITION.get(h.position(p - 1000), 2)}
        for p in ids
    ]  # fmt: skip
    counts: dict[str, int] = {}
    for slot, count in h.draft(rounds=rounds).roster_slots.items():
        counts[SLOT_IDS[slot]] = counts.get(SLOT_IDS[slot], 0) + count
    return {
        "season": 2025,
        "lineupSlotCounts": counts,
        "weeks": [{"week": 1, "teams": rosters}],
        "moves": [],
        "players": players,
        "draft": picks,
        "teamId": MINE,
        "leagueName": "Made-up league",
    }


def _draft(given: list[tuple[int, int]], **changes: Any) -> EspnDraft:
    """``picks``: (team, ESPN id) in pick order, over 4 teams."""
    base: dict[str, Any] = {
        "season": "2025",
        "picks": tuple(
            DraftPick(n, (n - 1) // 4 + 1, team, str(player))
            for n, (team, player) in enumerate(given, start=1)
        ),
        "listed": {},
        "lineup_slot_counts": {0: 1, 2: 1, 20: 1},
        "auction": False,
        "team": 1,
        "name": None,
    }
    return EspnDraft(**(base | changes))


def _snake(teams: list[int], rounds: int) -> list[tuple[int, int]]:
    out: list[tuple[int, int]] = []
    for r in range(rounds):
        for team in teams if r % 2 == 0 else teams[::-1]:
            out.append((team, 1000 + len(out) + 1))
    return out


SCORING = ScoringSettings(raw={"rec": 1.0}, points_per_reception=1.0)


@pytest.mark.parametrize("teams", [8, 14])
def test_the_columns_of_a_snake_draft(teams: int) -> None:
    order = list(range(teams, 0, -1))  # team numbers are not their columns

    def who(pick_no: int) -> int:
        return order[position_of_pick(pick_no, teams=teams, draft_type=DraftType.SNAKE).slot - 1]

    picks = tuple(
        DraftPick(n, (n - 1) // teams + 1, who(n), str(n)) for n in range(1, teams * 3 + 1)
    )
    kind, columns = board(_draft([], picks=picks))
    assert kind is DraftType.SNAKE
    assert columns == {team: slot for slot, team in enumerate(order, start=1)}


def test_a_straight_draft_is_read_as_one() -> None:
    picks = [(team, 1000 + i) for i, team in enumerate([1, 2, 3, 4] * 3)]
    assert board(_draft(picks))[0] is DraftType.LINEAR


def test_a_traded_pick_moves_nobody() -> None:
    picks = _snake([1, 2, 3, 4], 4)
    picks[5] = (1, picks[5][1])  # team 3 gave its second-round pick to team 1
    kind, columns = board(_draft(picks))
    assert kind is DraftType.SNAKE
    assert columns == {1: 1, 2: 2, 3: 3, 4: 4}
    read = matched(_draft(picks), LEAGUE, SCORING, _index())
    assert read.draft.picks[5].team == 1


def test_an_auction_has_no_order_to_read() -> None:
    kind, columns = board(_draft(_snake([3, 7], 2), auction=True))
    assert kind is DraftType.AUCTION
    assert columns == {3: 1, 7: 2}


def test_kept_players_make_it_a_keeper_draft() -> None:
    draft = _draft(_snake([1, 2, 3, 4], 3))
    picks = (DraftPick(1, 1, 1, "1001", keeper=True), *draft.picks[1:])
    read = matched(_draft([], picks=picks), LEAGUE, SCORING, _index())
    assert read.draft.league_kind is LeagueKind.KEEPER
    assert read.draft.picks[0].is_keeper


def test_a_player_without_a_match_is_a_name_with_no_points() -> None:
    picks = _snake([1, 2, 3, 4], 3)
    picks[0] = (1, 9999)
    read = matched(_draft(picks, listed={9999: ("Nobody Known", 2)}), LEAGUE, SCORING, _index())
    assert read.draft.picks[0].player_id == "espn9999"
    assert read.draft.picks[0].name == "Nobody Known"
    assert read.unmatched == ("Nobody Known",)
    assert any("Nobody Known" in line for line in notes(read.unmatched))


def test_three_unmatched_early_picks_are_refused() -> None:
    picks = _snake([1, 2, 3, 4], 3)
    for i, espn_id in enumerate((9997, 9998, 9999)):
        picks[i] = (picks[i][0], espn_id)
    with pytest.raises(RewindRefusedError, match="3 players"):
        matched(_draft(picks), LEAGUE, SCORING, _index())


def test_a_late_unmatched_player_does_not_count() -> None:
    draft = _draft(_snake([1, 2, 3, 4], 14))
    late = draft.picks[:-3] + tuple(
        DraftPick(p.pick_no, p.round, p.team, str(9000 + p.pick_no)) for p in draft.picks[-3:]
    )
    assert len(matched(_draft([], picks=late), LEAGUE, SCORING, _index()).unmatched) == 3


def test_a_defense_is_matched_by_its_team() -> None:
    picks = _snake([1, 2, 3, 4], 3)
    picks[0] = (1, -16007)
    read = matched(_draft(picks), LEAGUE, SCORING, _index())
    assert read.draft.picks[0].player_id == "DEN"
    assert read.draft.picks[0].position is Position.DEF


def test_two_espn_players_matched_to_one_count_the_first() -> None:
    picks = _snake([1, 2, 3, 4], 3)
    picks[1] = (2, 2000)
    read = matched(_draft(picks, listed={2000: ("Player 1", 1)}), LEAGUE, SCORING, _index())
    assert read.unmatched == ("Player 1",)


def test_the_lineup_is_the_drafted_spots() -> None:
    assert lineup({0: 1, 2: 2, 23: 1, 20: 5, 21: 2, 22: 1, 16: 0}) == {
        RosterSlot.QB: 1,
        RosterSlot.RB: 2,
        RosterSlot.FLEX: 1,
        RosterSlot.BENCH: 5,
    }


def test_a_season_without_preseason_projections_is_refused() -> None:
    with pytest.raises(RewindRefusedError, match="drafts only"):
        matched(_draft(_snake([1, 2], 2), season="2024"), LEAGUE, SCORING, _index())


def test_a_read_with_no_draft_keeps_none() -> None:
    history = _history(h.sensible_order(4, 9), teams=4, rounds=9) | {"draft": []}
    assert draft_of(EspnHistorySnapshot.model_validate(history)) is None


def test_the_espn_scoring_reads_as_ppr() -> None:
    from ontheclock.adapters.espn.mapping import map_scoring

    scoring, _ = map_scoring([EspnScoringItem.model_validate(i) for i in PPR_ITEMS])
    assert scoring.points_per_reception == 1.0


# ----------------------------------------------------------------------- routes

TEAMS = 6


def _waiver_read(history: dict[str, Any]) -> dict[str, Any]:
    teams = [{"id": t["id"], "players": t["players"]} for t in history["weeks"][0]["teams"]]
    return {
        "season": 2025,
        "period": 14,
        "teamId": MINE,
        "lineupSlotCounts": history["lineupSlotCounts"],
        "teams": teams,
        "players": [],
        "scoringItems": PPR_ITEMS,
    }


def _send(api: TestClient, fake: FakeSleeperAPI, *, scoring: bool = True) -> None:
    fake.responses["/players/nfl"] = _sleeper_list()
    read_player_list(api)
    history = _history(h.sensible_order(TEAMS, h.ROUNDS), teams=TEAMS, rounds=h.ROUNDS)
    sent = api.post(f"/api/v1/espn/leagues/{LEAGUE}/transactions", json=history)
    assert sent.status_code == 200, sent.text
    if scoring:
        read = api.post(f"/api/v1/espn/leagues/{LEAGUE}/waivers", json=_waiver_read(history))
        assert read.status_code == 200, read.text


def test_the_espn_draft_is_listed_and_rewinds_as_the_sleeper_one_does(
    fake_sleeper: FakeSleeperAPI,
    stats_api: dict[str, int],  # noqa: F811
    tmp_path: Path,
) -> None:
    sleeper_draft(fake_sleeper)
    packed(tmp_path)
    with _api(tmp_path) as api:
        _inline(api, tmp_path)
        _send(api, fake_sleeper)
        listed = api.get("/api/v1/rewind/espn/drafts").json()
        assert [(d["draftId"], d["season"], d["problem"]) for d in listed] == [
            (LEAGUE, "2025", None)
        ]
        assert listed[0]["name"] == "Made-up league"
        espn = api.get(f"/api/v1/rewind/espn/{LEAGUE}/2025")
        assert espn.status_code == 200, espn.text
        sleeper = api.get(ROUTE, params={"user": "caleb_test"}).json()
        got = espn.json()
        assert got["seat"] == sleeper["seat"] == MINE
        assert got["totals"] == sleeper["totals"]
        assert [p["advised"]["playerId"] for p in got["picks"]] == [
            p["advised"]["playerId"] for p in sleeper["picks"]
        ]
        assert any("week before" in line for line in got["notes"])
        # Asked again: the same answer.
        assert api.get(f"/api/v1/rewind/espn/{LEAGUE}/2025").json() == got
        hindsight = api.get(f"/api/v1/rewind/espn/{LEAGUE}/2025/hindsight")
        assert hindsight.status_code == 200, hindsight.text
        assert hindsight.json()["seat"] == MINE
        assert hindsight.json()["notes"]


def test_without_the_leagues_scoring_it_asks_for_a_visit(
    fake_sleeper: FakeSleeperAPI,
    stats_api: dict[str, int],  # noqa: F811
    tmp_path: Path,
) -> None:
    with _api(tmp_path) as api:
        _inline(api, tmp_path)
        _send(api, fake_sleeper, scoring=False)
        answer = api.get(f"/api/v1/rewind/espn/{LEAGUE}/2025")
        assert answer.status_code == 409
        assert "Open your league on ESPN once" in answer.json()["detail"]


def test_a_league_not_sent_and_another_season_are_not_found(
    fake_sleeper: FakeSleeperAPI,
    stats_api: dict[str, int],  # noqa: F811
    tmp_path: Path,
) -> None:
    with _api(tmp_path) as api:
        _inline(api, tmp_path)
        assert api.get("/api/v1/rewind/espn/drafts").json() == []
        _send(api, fake_sleeper)
        assert api.get("/api/v1/rewind/espn/999/2025").status_code == 404
        assert api.get(f"/api/v1/rewind/espn/{LEAGUE}/2026").status_code == 404
        assert api.get(f"/api/v1/rewind/espn/{LEAGUE}/2026/hindsight").status_code == 404


def test_the_list_of_drafts_holds_no_league_after_it_has_answered(
    tmp_path: Path,
    accounts: dict[str, dict[str, str]],  # noqa: F811
) -> None:
    jake = accounts["jake"]
    history = _history(h.sensible_order(TEAMS, h.ROUNDS), teams=TEAMS, rounds=h.ROUNDS)
    drafts = "/api/v1/rewind/espn/drafts"
    with server(tmp_path) as api:
        sent = api.post(f"/api/v1/espn/leagues/{LEAGUE}/transactions", json=history, headers=jake)
        assert sent.status_code == 200, sent.text
        before = api.get(drafts, headers=jake).json()
        assert [d["draftId"] for d in before] == [LEAGUE]
    with server(tmp_path) as api:  # server limits: one league in memory at a time
        assert api.get(drafts, headers=jake).json() == before
        assert api.get(drafts, headers=jake).json() == before  # from what it remembers
        state = api.app.state  # type: ignore[attr-defined]
        assert not any(state.espn_transactions._by_caller.values())
