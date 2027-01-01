"""Practice in a league with keepers, with traded picks, and with a small auction budget."""

from __future__ import annotations

import random
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from ontheclock.adapters.espn.players import SleeperIndex, SleeperPlayer
from ontheclock.domain.enums import Position
from ontheclock.practice.espn import espn_practice_context
from ontheclock.practice.kept import TypedKeeper, kept_picks, with_typed
from ontheclock.practice.league import LeftOut
from tests.conftest import FakeSleeperAPI
from tests.espn_helpers import PICK_ORDER
from tests.factories import make_context
from tests.unit.test_api_practice import LEAGUE, PRACTICE, practice_api
from tests.unit.test_practice_espn import kept


def keeper_league(fake_sleeper: FakeSleeperAPI, **draft: object) -> None:
    """A keeper league with traded picks. Its draft holds one kept player already (pick 26,
    roster 4); roster 1 lists another, with no pick yet."""
    fake_sleeper.load_scenario("league_snake_3rr")
    drafts = fake_sleeper.responses[f"/league/{LEAGUE}/drafts"]
    fake_sleeper.responses[f"/league/{LEAGUE}/drafts"] = [d | draft for d in drafts]
    rosters = fake_sleeper.responses[f"/league/{LEAGUE}/rosters"]
    fake_sleeper.responses[f"/league/{LEAGUE}/rosters"] = [
        r | {"keepers": ["5002"]} if r["roster_id"] == 1 else r for r in rosters
    ]


def started(api: TestClient, team: str = "4") -> dict[str, Any]:
    answer = api.post(PRACTICE, json={"sleeperLeague": LEAGUE, "team": team})
    assert answer.status_code == 201, answer.text
    state: dict[str, Any] = answer.json()
    return state


def play_out(api: TestClient, state: dict[str, Any]) -> dict[str, Any]:
    while not state["complete"]:
        base = f"{PRACTICE}/{state['draftId']}"
        found = api.get(f"{base}/players", params={"limit": 1}).json()
        answer = api.post(f"{base}/pick", json={"playerId": found["players"][0]["playerId"]})
        assert answer.status_code == 200, answer.text
        state = answer.json()
    return state


def test_kept_players_and_traded_picks_are_where_the_league_has_them(
    fake_sleeper: FakeSleeperAPI, tmp_path: Path
) -> None:
    keeper_league(fake_sleeper)
    with practice_api(tmp_path) as api:
        state = started(api)
        notes = " ".join(state["notes"]).lower()
        assert "2 kept players are already on their teams." in notes
        assert "not used" not in notes
        # Roster 4's kept player is theirs from the start, on the pick he cost.
        (held,) = [p for p in state["mine"] if p["kept"]]
        assert (held["pickNo"], held["round"], held["playerId"]) == (26, 3, "4984")
        assert not any(p["kept"] for p in state["recent"])
        left = api.get(f"{PRACTICE}/{state['draftId']}/players", params={"limit": 300}).json()
        assert not {"4984", "5002"} & {p["playerId"] for p in left["players"]}
        done = play_out(api, state)
        picks = [p["pickNo"] for p in done["mine"]]
        assert len(picks) == len(set(picks))
        assert 26 in picks
        assert "4984" in {p["playerId"] for p in done["mine"]}
        assert done["picksMade"] == done["totalPicks"]


def test_the_setup_lists_the_kept_players_with_the_round_each_costs(
    fake_sleeper: FakeSleeperAPI, tmp_path: Path
) -> None:
    keeper_league(fake_sleeper)
    with practice_api(tmp_path) as api:
        answer = api.get(f"{PRACTICE}/leagues/{LEAGUE}")
        assert answer.status_code == 200, answer.text
        kept = answer.json()["kept"]
        # The one with a pick on the board first; the one with none last.
        assert [(k["teamId"], k["round"]) for k in kept] == [("4", 3), ("1", None)]
        assert all(k["name"] and k["position"] for k in kept)


def test_a_league_without_keepers_lists_none(fake_sleeper: FakeSleeperAPI, tmp_path: Path) -> None:
    fake_sleeper.load_scenario("league_snake_3rr")
    for path in [p for p in fake_sleeper.responses if p.endswith("/picks")]:
        fake_sleeper.responses[path] = []
    rosters = f"/league/{LEAGUE}/rosters"
    fake_sleeper.responses[rosters] = [
        r | {"keepers": None} for r in fake_sleeper.responses[rosters]
    ]
    with practice_api(tmp_path) as api:
        assert api.get(f"{PRACTICE}/leagues/{LEAGUE}").json()["kept"] == []


def test_practice_without_the_kept_players_leaves_them_all_in_the_draft(
    fake_sleeper: FakeSleeperAPI, tmp_path: Path
) -> None:
    keeper_league(fake_sleeper)
    with practice_api(tmp_path) as api:
        answer = api.post(
            PRACTICE, json={"sleeperLeague": LEAGUE, "team": "4", "withoutKept": True}
        )
        assert answer.status_code == 201, answer.text
        state = answer.json()
        notes = " ".join(state["notes"]).lower()
        assert "this league has keepers: they are not used here" in notes
        assert "already on" not in notes
        assert not any(p["kept"] for p in state["mine"])


def test_a_traded_pick_goes_to_the_team_that_has_it(
    fake_sleeper: FakeSleeperAPI, tmp_path: Path
) -> None:
    keeper_league(fake_sleeper)
    with practice_api(tmp_path) as api:
        # Roster 9 has roster 5's second-round pick; roster 5 has none in that round.
        for team, seconds in (("9", 2), ("5", 0)):
            done = play_out(api, started(api, team))
            assert [p["round"] for p in done["mine"]].count(2) == seconds


def test_a_kept_player_stays_through_undo_and_going_back(
    fake_sleeper: FakeSleeperAPI, tmp_path: Path
) -> None:
    keeper_league(fake_sleeper)
    with practice_api(tmp_path) as api:
        state = started(api)
        base = f"{PRACTICE}/{state['draftId']}"
        while state["clock"]["pickNo"] < 27:
            found = api.get(f"{base}/players", params={"limit": 1}).json()
            best = found["players"][0]["playerId"]
            state = api.post(f"{base}/pick", json={"playerId": best}).json()
        taken_back = api.post(f"{base}/undo", json={}).json()
        assert taken_back["clock"]["pickNo"] < 26
        assert [p["pickNo"] for p in taken_back["mine"] if p["kept"]] == [26]
        done = play_out(api, taken_back)
        chosen = [p["pickNo"] for p in done["mine"] if not p["kept"]]
        twin = api.post(f"{base}/again", json={"pickNo": chosen[0]}).json()
        assert [p["pickNo"] for p in twin["mine"] if p["kept"]] == [26]
        assert twin["clock"]["pickNo"] == chosen[0]
        kept = api.post(f"{base}/again", json={"pickNo": 26})
        assert kept.status_code == 422, kept.text


def test_a_draft_already_held_keeps_nothing_and_says_so(
    fake_sleeper: FakeSleeperAPI, tmp_path: Path
) -> None:
    keeper_league(fake_sleeper, status="complete")
    with practice_api(tmp_path) as api:
        state = started(api)
        assert not any(p["kept"] for p in state["mine"])
        assert "keepers" in " ".join(state["notes"]).lower()


def test_a_draft_entered_by_hand_has_them_too(
    fake_sleeper: FakeSleeperAPI, tmp_path: Path
) -> None:
    keeper_league(fake_sleeper)
    with practice_api(tmp_path) as api:
        answer = api.post(PRACTICE, json={"sleeperLeague": LEAGUE, "team": "4", "mode": "byHand"})
        assert answer.status_code == 201, answer.text
        state = answer.json()
        assert state["picksMade"] == 1  # the kept player on pick 26
        assert state["clock"]["pickNo"] == 1
        assert state["entered"] == []


AUCTION = "1180000000000000003"


@pytest.mark.parametrize("budget", [1, 10, 14])
def test_a_sleeper_auction_with_less_than_a_dollar_a_spot_is_refused_in_words(
    fake_sleeper: FakeSleeperAPI, tmp_path: Path, budget: int
) -> None:
    fake_sleeper.load_scenario("league_auction")
    for path, body in fake_sleeper.responses.items():
        for draft in body if isinstance(body, list) else [body]:
            if isinstance(draft, dict) and "budget" in (draft.get("settings") or {}):
                draft["settings"]["budget"] = budget
        assert path
    with practice_api(tmp_path) as api:
        team = api.get(f"{PRACTICE}/leagues/{AUCTION}").json()["teams"][0]["teamId"]
        answer = api.post(PRACTICE, json={"sleeperLeague": AUCTION, "team": team})
        assert answer.status_code == 422, answer.text
        assert "budget" in answer.json()["detail"]


def test_a_plain_league_gets_no_note_and_a_dollar_a_spot_still_plays(
    fake_sleeper: FakeSleeperAPI, tmp_path: Path
) -> None:
    fake_sleeper.load_scenario("league_auction")
    for body in fake_sleeper.responses.values():
        for draft in body if isinstance(body, list) else [body]:
            if isinstance(draft, dict) and "budget" in (draft.get("settings") or {}):
                draft["settings"]["budget"] = draft["settings"]["rounds"]
    with practice_api(tmp_path) as api:
        team = api.get(f"{PRACTICE}/leagues/{AUCTION}").json()["teams"][0]["teamId"]
        answer = api.post(PRACTICE, json={"sleeperLeague": AUCTION, "team": team})
        assert answer.status_code == 201, answer.text
        notes = " ".join(answer.json()["notes"]).lower()
        assert "keepers" not in notes
        assert "traded picks" not in notes


@pytest.mark.parametrize(("keeper_count", "kept_noted"), [(0, False), (2, True)])
def test_an_espn_keeper_league_is_noted(keeper_count: int, kept_noted: bool) -> None:
    league = kept()
    settings = league.league.settings
    draft = settings.draft_settings.model_copy(update={"keeper_count": keeper_count})
    league = replace(
        league,
        league=league.league.model_copy(
            update={"settings": settings.model_copy(update={"draft_settings": draft})}
        ),
    )
    left_out = LeftOut()
    espn_practice_context(
        league,
        draft_id="practice-x",
        season="2027",
        rng=random.Random(1),  # noqa: S311
        left_out=left_out,
    )
    assert (left_out.keepers, left_out.traded_picks) == (kept_noted, False)


@pytest.mark.parametrize("drafted", [False, True])
def test_an_espn_leagues_traded_picks_are_kept_until_its_draft(drafted: bool) -> None:
    # Pick 11, in the second round, is listed with the team that has pick 1.
    traded = {"overallPickNumber": 11, "teamId": PICK_ORDER[0], "roundId": 2, "playerId": -1}
    league = kept(picks=[traded], drafted=drafted)
    left_out = LeftOut()
    context = espn_practice_context(
        league,
        draft_id="practice-x",
        season="2027",
        rng=random.Random(1),  # noqa: S311
        left_out=left_out,
        carry=True,
    )
    assert [(t.round, t.owner_manager_id) for t in context.traded_picks] == (
        [] if drafted else [(2, str(PICK_ORDER[0]))]
    )
    assert left_out.traded_picks is drafted


@pytest.mark.parametrize(
    ("known", "drafted", "carried"),
    [(True, False, True), (False, False, False), (True, True, False)],
)
def test_espn_keepers_on_the_board_are_carried_until_the_draft(
    known: bool, drafted: bool, carried: bool
) -> None:
    # Pick 11, the second round's first, holds a kept player of the team listed with it.
    team = PICK_ORDER[-1]
    pick = {"overallPickNumber": 11, "teamId": team, "roundId": 2, "playerId": 501, "keeper": True}
    index = SleeperIndex(
        [SleeperPlayer("4984", "Kept Back", Position.RB, "BUF", espn_id=501)] if known else []
    )
    left_out = LeftOut()
    context = espn_practice_context(
        kept(picks=[pick], drafted=drafted),
        draft_id="practice-x",
        season="2027",
        rng=random.Random(1),  # noqa: S311
        left_out=left_out,
        carry=True,
        players=index,
    )
    assert [(k.manager_id, k.player_platform_id, k.round) for k in context.keepers] == (
        [(str(team), "4984", 2)] if carried else []
    )
    # Kept players we can't carry are still said to be left out.
    assert left_out.keepers is not carried


def typed_start(api: TestClient, *typed: dict[str, object], **more: object) -> Any:
    body = {"sleeperLeague": LEAGUE, "team": "4", "kept": list(typed), **more}
    return api.post(PRACTICE, json=body)


def names_left(api: TestClient, draft_id: str) -> set[str]:
    left = api.get(f"{PRACTICE}/{draft_id}/players", params={"limit": 300}).json()
    return {p["playerId"] for p in left["players"]}


def test_the_setup_says_how_long_the_draft_is_and_which_league_keeps(
    fake_sleeper: FakeSleeperAPI, tmp_path: Path
) -> None:
    keeper_league(fake_sleeper)
    with practice_api(tmp_path) as api:
        answer = api.get(f"{PRACTICE}/leagues/{LEAGUE}").json()
        assert answer["keeperLeague"] is True
        assert answer["rounds"] > 3
        assert [k["playerId"] for k in answer["kept"]] == ["4984", "5002"]


def test_a_typed_kept_player_is_on_his_team_on_the_pick_he_costs(
    fake_sleeper: FakeSleeperAPI, tmp_path: Path
) -> None:
    keeper_league(fake_sleeper)
    with practice_api(tmp_path) as api:
        answer = typed_start(api, {"player": "5000", "team": "4", "round": 1})
        assert answer.status_code == 201, answer.text
        state = answer.json()
        assert "5000" not in names_left(api, state["draftId"])
        assert {"4984", "5000"} == {p["playerId"] for p in state["mine"] if p["kept"]}
        assert "3 kept players are already on their teams." in " ".join(state["notes"])


def test_typing_a_listed_player_with_no_team_leaves_him_in_the_draft(
    fake_sleeper: FakeSleeperAPI, tmp_path: Path
) -> None:
    keeper_league(fake_sleeper)
    with practice_api(tmp_path) as api:
        answer = typed_start(api, {"player": "4984"})
        assert answer.status_code == 201, answer.text
        state = answer.json()
        assert not any(p["kept"] for p in state["mine"])
        assert "1 kept player is already on his team." in " ".join(state["notes"])


@pytest.mark.parametrize(
    ("typed", "says"),
    [
        ([{"player": "nobody", "team": "4"}], "don't know one of"),
        ([{"player": "5000", "team": "4"}, {"player": "5000", "team": "1"}], "twice"),
        ([{"player": "5000", "team": "99"}], "isn't in this league"),
        ([{"player": "5000", "team": "4", "round": 40}], "no round 40"),
        (
            [
                {"player": "5000", "team": "1", "round": 1},
                {"player": "5001", "team": "1", "round": 1},
            ],
            "No pick is left in round 1",
        ),
        ([{"player": str(5000 + i), "team": "1"} for i in range(7)], "At most 6"),
    ],
)
def test_a_wrong_typed_entry_says_which_and_starts_nothing(
    fake_sleeper: FakeSleeperAPI, tmp_path: Path, typed: list[dict[str, object]], says: str
) -> None:
    keeper_league(fake_sleeper)
    with practice_api(tmp_path) as api:
        answer = typed_start(api, *typed)
        assert answer.status_code == 422, answer.text
        assert says in answer.json()["detail"]


def test_fourteen_teams_can_each_type_six_kept_players() -> None:
    context = make_context(teams=14, rounds=15)
    teams = [m.platform_id for m in context.managers]
    typed = [
        TypedKeeper(player=f"{team}-{round_}", team=team, round=round_)
        for team in teams
        for round_ in range(1, 7)
    ]
    placed = kept_picks(with_typed(context, typed, str))
    assert len(placed) == len({pick for pick, _ in placed}) == 14 * 6
