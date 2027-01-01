"""Whom the other teams will probably keep (#2147), on a made-up keeper league."""

from __future__ import annotations

import time
from datetime import date
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient

from ontheclock.adapters.sleeper.client import DEFAULT_PROJECTIONS_URL
from ontheclock.api import keepers as keepers_api
from ontheclock.config import Settings
from ontheclock.main import create_app
from ontheclock.recommend.keeper_league import ReadCandidate
from ontheclock.recommend.keepers_everyone import TeamRead, ask_of
from ontheclock.sessions import advice as advice_module
from ontheclock.sessions import findings as findings_module
from tests.conftest import FakeSleeperAPI, load_sleeper

SCENARIO = "league_snake_3rr"
LEAGUE_ID = "1180000000000000001"
PAST_ID = "1050000000000000001"
ME = "800000000000000003"  # roster 3, draft spot 4
POSITIONS = ("QB", "RB", "WR", "TE")


@pytest.fixture(autouse=True)
def in_2027(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(advice_module, "_today", lambda: date(2027, 8, 20))
    monkeypatch.setattr(findings_module, "_today", lambda: date(2027, 8, 20))


def _rows(count: int = 400) -> list[dict[str, Any]]:
    return [
        {
            "player_id": f"{9000 + n}",
            "player": {
                "position": POSITIONS[n % 4],
                "first_name": "Made",
                "last_name": f"Up{n}",
                "team": "KC",
            },
            "stats": {
                "pts_std": 330.0 - 0.7 * n,
                "rec": 20.0,
                "adp_ppr": float(n + 1),
                "adp_2qb": float(n + 1),
            },
            "season": "2027",
            "company": "madeup",
        }
        for n in range(count)
    ]


class League:
    """The fixture's keeper league with made-up rosters: roster ``r`` holds the players
    ``9000 + r - 1 + teams * k``, drafted last season in round ``4 + k``."""

    def __init__(self, fake: FakeSleeperAPI, teams: int = 12, held: int = 8) -> None:
        self.fake = fake
        self.teams = teams
        fake.load_scenario(SCENARIO)
        draft = load_sleeper(SCENARIO, "draft")
        league = load_sleeper(SCENARIO, "league")
        users = load_sleeper(SCENARIO, "users")
        users += [
            {**users[0], "user_id": f"8100000000000000{n:02}", "metadata": {}}
            for n in range(len(users), teams)
        ]
        for n, user in enumerate(users[len(load_sleeper(SCENARIO, "users")) :]):
            user["display_name"] = f"Extra{n}"
        order = {u["user_id"]: draft["draft_order"].get(u["user_id"]) for u in users[:teams]}
        free = iter(s for s in range(1, teams + 1) if s not in order.values())
        order = {u: s if s is not None and s <= teams else next(free) for u, s in order.items()}
        self.draft = draft | {
            "draft_order": order,
            "slot_to_roster_id": {
                str(order[u["user_id"]]): n + 1 for n, u in enumerate(users[:teams])
            },
            "settings": draft["settings"] | {"teams": teams},
            "status": "pre_draft",
        }
        self.league = league | {
            "settings": league["settings"] | {"num_teams": teams, "max_keepers": 3}
        }
        self.rosters = [
            {
                "roster_id": n + 1,
                "owner_id": users[n]["user_id"],
                "players": [f"{9000 + n + teams * k}" for k in range(held)],
                "keepers": None,
            }
            for n in range(teams)
        ]
        self.past = [
            {
                "draft_id": f"{PAST_ID}9",
                "pick_no": teams * (3 + k) + n + 1,
                "round": 4 + k,
                "draft_slot": n + 1,
                "roster_id": n + 1,
                "player_id": f"{9000 + n + teams * k}",
                "metadata": {},
            }
            for n in range(teams)
            for k in range(held)
        ]
        self.traded: list[dict[str, Any]] = []
        fake.responses[f"/league/{LEAGUE_ID}/users"] = users
        fake.responses["/user/tacotuesday"] = {"user_id": ME, "username": "tacotuesday"}
        previous = {
            **self.draft,
            "draft_id": f"{PAST_ID}9",
            "league_id": PAST_ID,
            "season": "2026",
            "status": "complete",
        }
        fake.responses[f"/league/{PAST_ID}"] = self.league | {
            "league_id": PAST_ID,
            "previous_league_id": None,
        }
        fake.responses[f"/league/{PAST_ID}/drafts"] = [previous]
        self.publish()

    def publish(self) -> None:
        draft_id = self.draft["draft_id"]
        self.fake.responses |= {
            f"/league/{LEAGUE_ID}": self.league,
            f"/league/{LEAGUE_ID}/rosters": self.rosters,
            f"/league/{LEAGUE_ID}/drafts": [self.draft],
            f"/draft/{draft_id}/picks": [],
            f"/draft/{draft_id}/traded_picks": self.traded,
            f"/draft/{PAST_ID}9/picks": self.past,
        }

    def api(self, rows: int = 400) -> TestClient:
        self.fake.router.get(url__startswith=f"{DEFAULT_PROJECTIONS_URL}/projections/").mock(
            side_effect=lambda request: httpx.Response(200, json=_rows(rows))
        )
        settings = Settings(
            environment="test", advice_projections="sleeper", api_requests_per_minute=100_000
        )
        return TestClient(create_app(settings))


def _everyone(api: TestClient, **params: Any) -> dict[str, Any]:
    answer = api.get(
        f"/api/v1/keepers/sleeper/{LEAGUE_ID}/everyone",
        params={"user": "tacotuesday", **params},
    )
    assert answer.status_code == 200, answer.text
    body: dict[str, Any] = answer.json()
    return body


def _mine(out: dict[str, Any]) -> dict[str, Any]:
    teams: list[dict[str, Any]] = [t for t in out["teams"] if t["mine"]]
    (team,) = teams
    return team


def _ids(team: dict[str, Any]) -> list[str]:
    return [p["playerId"] for p in team["keepers"]]


def test_your_own_teams_result_is_the_pages(fake_sleeper: FakeSleeperAPI) -> None:
    league = League(fake_sleeper)
    with league.api() as api:
        out = _everyone(api)
        read = api.get(
            f"/api/v1/keepers/sleeper/{LEAGUE_ID}", params={"user": "tacotuesday"}
        ).json()
        fmt = read["league"]
        body = {
            "league": {
                "teams": fmt["teams"],
                "lineup": fmt["lineup"],
                "scoring": fmt["scoring"],
                "bench": fmt["bench"],
                "flex": fmt["flex"],
                "tePremium": fmt["tePremium"],
                "kicker": fmt["kicker"],
                "slots": fmt["slots"],
                "draftType": fmt["draftType"],
                "reversalRound": fmt["reversalRound"],
                "slot": fmt["slot"],
                "maxKeepers": fmt["maxKeepers"],
            },
            "candidates": [
                {"playerId": p["playerId"], "round": p["round"]} for p in read["players"]
            ],
        }
        plan = api.post("/api/v1/keepers", json=body).json()
    assert set(_ids(_mine(out))) == set(plan["best"]["players"])
    assert plan["best"]["players"]
    assert out["maxKeepers"] == 3
    assert not out["final"]


def test_every_team_is_listed_and_the_rest_come_back(fake_sleeper: FakeSleeperAPI) -> None:
    league = League(fake_sleeper)
    with league.api() as api:
        out = _everyone(api)
    assert len(out["teams"]) == 12
    assert out["teams"][1]["name"] == "Team Waiverwire"
    kept = {p for team in out["teams"] for p in _ids(team)}
    assert all(len(t["keepers"]) <= 3 for t in out["teams"])
    assert {p["likely"] for t in out["teams"] for p in t["keepers"]} <= {"likely", "maybe"}
    back = out["back"]
    assert len(back) == 20
    assert not kept & {p["playerId"] for p in back}
    assert [p["pick"] for p in back] == sorted(p["pick"] for p in back)


def test_named_keepers_come_first_and_stay(fake_sleeper: FakeSleeperAPI) -> None:
    league = League(fake_sleeper)
    worst = league.rosters[0]["players"][-1]
    league.rosters[0]["keepers"] = [worst]
    league.publish()
    with league.api() as api:
        out = _everyone(api)
    first = out["teams"][0]["keepers"]
    assert first[0]["playerId"] == worst
    assert first[0]["named"]
    assert first[0]["likely"] is None
    assert 1 < len(first) <= 3
    assert not any(p["named"] for p in first[1:])


def test_a_named_keeper_without_a_cost_takes_a_place(fake_sleeper: FakeSleeperAPI) -> None:
    league = League(fake_sleeper)
    league.rosters[0]["keepers"] = ["9399", "9398"]  # nobody drafted them
    league.publish()
    with league.api() as api:
        out = _everyone(api)
    keepers = out["teams"][0]["keepers"]
    assert [p["playerId"] for p in keepers[:2]] == ["9399", "9398"]
    assert len(keepers) == 3
    assert out["teams"][0]["noCost"] == 2


def test_once_the_draft_starts_only_the_named_count(fake_sleeper: FakeSleeperAPI) -> None:
    league = League(fake_sleeper)
    league.draft["status"] = "drafting"
    league.publish()
    draft_id = league.draft["draft_id"]
    fake_sleeper.responses[f"/draft/{draft_id}/picks"] = [
        {
            "draft_id": draft_id,
            "pick_no": 1,
            "round": 1,
            "draft_slot": 1,
            "roster_id": 2,
            "player_id": "9001",
            "is_keeper": True,
            "metadata": {},
        }
    ]
    with league.api() as api:
        out = _everyone(api)
    assert out["final"]
    assert [_ids(t) for t in out["teams"]][:3] == [[], ["9001"], []]


def test_a_team_with_nobody_worth_it(fake_sleeper: FakeSleeperAPI) -> None:
    league = League(fake_sleeper)
    for pick in league.past:
        if pick["roster_id"] == 1:
            pick["round"] = 1  # every player costs a first
            pick["player_id"] = f"{9300 + (int(str(pick['pick_no'])) - 37) // 12}"
    league.rosters[0]["players"] = [f"{9300 + k}" for k in range(8)]
    league.publish()
    with league.api() as api:
        out = _everyone(api)
    assert out["teams"][0]["keepers"] == []


def test_a_traded_away_round_cannot_be_kept_at(fake_sleeper: FakeSleeperAPI) -> None:
    league = League(fake_sleeper)
    with league.api() as api:
        before = _everyone(api)["teams"][0]
    rounds = {p["round"] for p in before["keepers"]}
    assert rounds
    league.traded += [
        {"season": "2027", "round": r, "roster_id": 1, "owner_id": 2, "previous_owner_id": 1}
        for r in rounds
    ]
    league.publish()
    with league.api() as api:
        after = _everyone(api)["teams"][0]
    assert not rounds & {p["round"] for p in after["keepers"]}


def test_an_auction_uses_prices(fake_sleeper: FakeSleeperAPI) -> None:
    league = League(fake_sleeper)
    league.draft["type"] = "auction"
    league.draft["settings"]["budget"] = 200
    for pick in league.past:
        pick["metadata"] = {"amount": "3"}
    league.publish()
    fake_sleeper.responses[f"/league/{PAST_ID}/drafts"][0]["type"] = "auction"
    with league.api() as api:
        out = _everyone(api)
    assert out["draftType"] == "auction"
    keepers = out["teams"][0]["keepers"]
    assert keepers
    assert all(p["price"] == 3 and p["round"] is None for p in keepers)


def test_the_most_keepers_a_league_may_have_and_one_that_says_none(
    fake_sleeper: FakeSleeperAPI,
) -> None:
    league = League(fake_sleeper)
    league.league["settings"]["max_keepers"] = 0
    league.publish()
    with league.api() as api:
        asked = _everyone(api)
        out = _everyone(api, maxKeepers=6)
    assert asked["maxKeepers"] is None
    assert asked["teams"] == []
    assert out["maxKeepers"] == 6
    assert any(len(t["keepers"]) > 3 for t in out["teams"])
    assert all(len(t["keepers"]) <= 6 for t in out["teams"])


def test_dynasty_leagues_and_strangers_are_refused(fake_sleeper: FakeSleeperAPI) -> None:
    league = League(fake_sleeper)
    url = f"/api/v1/keepers/sleeper/{LEAGUE_ID}/everyone"
    with league.api() as api:
        fake_sleeper.responses["/user/stranger"] = {"user_id": "999", "username": "stranger"}
        assert api.get(url, params={"user": "stranger"}).status_code == 404
        assert api.get(url, params={"user": "nobody"}).status_code == 404
        league.league["settings"]["type"] = 2
        league.publish()
        refused = api.get(url, params={"user": "tacotuesday"})
    assert refused.status_code == 422
    assert "Dynasty" in refused.json()["detail"]


def test_fourteen_teams_are_quick_and_worked_out_once(
    fake_sleeper: FakeSleeperAPI, monkeypatch: pytest.MonkeyPatch
) -> None:
    league = League(fake_sleeper, teams=14, held=16)
    calls: list[int] = []
    real = keepers_api._run

    def counted(*args: Any) -> Any:
        calls.append(1)
        return real(*args)

    monkeypatch.setattr(keepers_api, "_run", counted)
    with league.api(rows=600) as api:
        started = time.monotonic()
        first = _everyone(api)
        took = time.monotonic() - started
        second = _everyone(api)
    assert len(calls) == 14
    assert first == second
    # The page waits 40 seconds (clients/src/keepers/load.ts).
    assert took < 20, took


def test_the_candidates_are_those_the_page_offers() -> None:
    team = TeamRead(
        roster_id=1,
        name="Team",
        mine=False,
        candidates=(
            *(ReadCandidate(player_id=str(n), round=1 + n % 5, drafted=True) for n in range(30)),
            ReadCandidate(player_id="wire", drafted=False),
        ),
        named=(),
        slot=None,
    )
    points = {str(n): 300.0 - n for n in range(30)} | {"wire": 500.0}
    ask = ask_of(team, points, auction=False, rounds=4, most=3)
    assert ask is not None
    assert len(ask.candidates) == 16
    assert all((c.round or 0) <= 4 and c.player_id != "wire" for c in ask.candidates)
    assert ask_of(team, {}, auction=False, rounds=4, most=3) is None


def test_before_a_new_draft_is_set_up_an_auction_league_is_still_an_auction(
    fake_sleeper: FakeSleeperAPI,
) -> None:
    league = League(fake_sleeper)
    league.past = [p | {"metadata": {"amount": "7"}} for p in league.past]
    league.publish()
    previous = fake_sleeper.responses[f"/league/{PAST_ID}/drafts"][0]
    previous |= {"type": "auction", "settings": previous["settings"] | {"budget": 300}}
    fake_sleeper.responses[f"/league/{LEAGUE_ID}/drafts"] = []
    with league.api() as api:
        out = _everyone(api)
        read = api.get(
            f"/api/v1/keepers/sleeper/{LEAGUE_ID}", params={"user": "tacotuesday"}
        ).json()
    assert (read["league"]["draftType"], read["league"]["budget"]) == ("auction", 300)
    assert out["draftType"] == "auction"
    assert _ids(_mine(out))
    assert _mine(out)["keepers"][0]["price"] == 7
