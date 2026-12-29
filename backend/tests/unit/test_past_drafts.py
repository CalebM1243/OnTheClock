"""Earlier drafts colored by their results (issue #2715)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient

from ontheclock.api.past_drafts import NAMES_LATER, NOT_KEPT, SHARE_AGAIN, SHARE_FIRST
from ontheclock.api.share import NEEDS_ACCOUNT
from ontheclock.config import Settings
from ontheclock.domain.enums import DraftType, LeagueKind, Position, RosterSlot
from ontheclock.main import create_app
from ontheclock.prediction.corpus import CorpusDraft, CorpusPick
from ontheclock.transactions.past_drafts import grade_past
from ontheclock.waivers.past_seasons import PastSeason, compact, unpacked
from tests.conftest import FakeSleeperAPI, load_sleeper
from tests.espn_helpers import PICK_ORDER, espn_past_season, owner_key
from tests.unit.test_league_imports import LEAGUE as ESPN_LEAGUE
from tests.unit.test_league_imports import imports_api, new_account, share

SCENARIO = "league_snake_3rr"
LEAGUE = "1180000000000000001"
LAST_YEAR = "1050000000000000001"
TWO_BACK = "920000000000000001"
ROUTE = f"/api/v1/sleeper/leagues/{LEAGUE}/past-drafts"


def _season(year: int, points: dict[str, tuple[str, float]]) -> PastSeason:
    """A season in which each player's score is his receptions."""
    rows = [
        {
            "player_id": pid,
            "team": "KC",
            "category": "stat",
            "stats": {"gp": 10, "rec": scored},
            "player": {"position": pos, "team": "KC", "metadata": {}},
        }
        for pid, (pos, scored) in points.items()
    ]
    return unpacked(json.loads(json.dumps(compact(year, rows))))


def _draft(
    picks: list[tuple[str, int, int]],
    *,
    auction: list[int] | None = None,
    keeper: str | None = None,
) -> CorpusDraft:
    """``picks``: (player, team, round), in order; two teams that start one RB each."""
    return CorpusDraft(
        platform="sleeper",
        draft_hash="1",
        season="2025",
        draft_type=DraftType.AUCTION if auction else DraftType.SNAKE,
        league_kind=LeagueKind.REDRAFT,
        teams=2,
        rounds=2,
        scoring_table={"rec": 1.0},
        roster_slots={RosterSlot.RB: 1, RosterSlot.BENCH: 1},
        team_managers={1: "a", 2: "b"},
        picks=tuple(
            CorpusPick(
                pick_no=n,
                round=rnd,
                team=team,
                player_id=pid,
                name=pid,
                position=Position.RB,
                is_keeper=pid == keeper,
                amount=auction[n - 1] if auction else None,
            )
            for n, (pid, team, rnd) in enumerate(picks, start=1)
        ),
    )


SNAKE = [("one", 1, 1), ("two", 2, 1), ("three", 2, 2), ("four", 1, 2)]
SCORES = {
    "one": ("RB", 50.0),
    "two": ("RB", 200.0),
    "three": ("RB", 180.0),
    "free": ("RB", 60.0),
}


def test_a_pick_is_judged_against_what_its_slot_returned() -> None:
    results = {r.pick.name: r for r in grade_past(_draft(SNAKE), _season(2025, SCORES))}
    assert results["two"].over > 0 > results["one"].over
    assert [results[n].rank for n in ("two", "three", "one")] == [1, 2, 4]
    assert (results["two"].points, results["two"].games, results["two"].club) == (200.0, 10, "KC")
    # "four" got into no game: he returned nothing, and is still judged.
    assert (results["four"].points, results["four"].rank, results["four"].unrated) == (
        0.0,
        None,
        False,
    )


def test_a_keeper_is_shown_and_not_judged() -> None:
    kept = grade_past(_draft(SNAKE, keeper="one"), _season(2025, SCORES))
    assert kept[0].over == 0.0
    assert kept[0].points == 50.0


def test_an_auction_is_judged_and_ordered_by_price() -> None:
    results = grade_past(_draft(SNAKE, auction=[1, 2, 60, 50]), _season(2025, SCORES))
    assert [r.round for r in results] == [2, 2, 1, 1]
    assert [r.pick.amount for r in results] == [1, 2, 60, 50]


def _api(*years: int) -> TestClient:
    app = create_app(Settings(environment="test", api_requests_per_minute=100_000))
    ids = {str(5000 + n): ("RB", float(300 - n)) for n in range(72)}
    app.state.past_seasons._held = {year: _season(year, ids) for year in years}
    return TestClient(app)


def _two_seasons(fake: FakeSleeperAPI) -> None:
    fake.load_scenario(SCENARIO)
    fake.add_past_season(SCENARIO, league_id=LAST_YEAR, season="2025", previous_league_id=TWO_BACK)
    fake.add_past_season(SCENARIO, league_id=TWO_BACK, season="2023")


def test_every_finished_season_newest_first(fake_sleeper: FakeSleeperAPI) -> None:
    _two_seasons(fake_sleeper)
    with _api(2025, 2023) as api:
        response = api.get(ROUTE)
        body: dict[str, Any] = response.json()
        calls = len(fake_sleeper.calls)
        api.get(ROUTE)
    assert response.status_code == 200
    assert [s["season"] for s in body["seasons"]] == ["2025", "2023"]
    assert body["closed"] is None
    first = body["seasons"][0]
    assert (first["kind"], first["teams"], len(first["picks"])) == ("snake", 12, 72)
    assert first["myTeam"] is None
    # The drafts are kept: a second look reads only the league's names.
    assert len(fake_sleeper.calls) - calls == 2
    # No user id leaves the server.
    order = load_sleeper(SCENARIO, "draft")["draft_order"]
    assert not any(user in response.text for user in order)


def test_my_column_is_marked(fake_sleeper: FakeSleeperAPI) -> None:
    _two_seasons(fake_sleeper)
    order = load_sleeper(SCENARIO, "draft")["draft_order"]
    user, slot = next(iter(order.items()))
    fake_sleeper.responses["/user/me"] = {"user_id": user, "username": "me"}
    with _api(2025, 2023) as api:
        body = api.get(ROUTE, params={"user": "me"}).json()
        unknown = api.get(ROUTE, params={"user": "nobody_here"}).json()
    assert body["seasons"][0]["myTeam"] == slot
    assert unknown["seasons"][0]["myTeam"] is None


def test_a_season_without_stats_is_noted_and_the_running_one_left_out(
    fake_sleeper: FakeSleeperAPI,
) -> None:
    _two_seasons(fake_sleeper)
    with _api(2025) as api:
        body = api.get(ROUTE).json()
    assert [s["season"] for s in body["seasons"]] == ["2025"]
    assert any(note.startswith("2023") for note in body["notes"])


def test_before_the_stats_are_read_it_says_so(fake_sleeper: FakeSleeperAPI) -> None:
    fake_sleeper.load_scenario(SCENARIO)
    with _api() as api:
        body = api.get(ROUTE).json()
    assert body["seasons"] == []
    assert body["closed"]


def test_a_league_that_is_not_there_is_a_404(fake_sleeper: FakeSleeperAPI) -> None:
    with _api(2025) as api:
        assert api.get(ROUTE).status_code == 404


def test_sleeper_down_is_a_503(fake_sleeper: FakeSleeperAPI) -> None:
    fake_sleeper.broken[f"/league/{LEAGUE}/users"] = 500
    with _api(2025) as api:
        assert api.get(ROUTE).status_code == 503


# --------------------------------------------------------------- shared ESPN drafts

ESPN = f"/api/v1/espn/leagues/{ESPN_LEAGUE}/past-drafts"


def _stats(api: TestClient) -> None:
    """Last year's stats, under the ids ESPN's players are matched to (none are)."""
    state = api.app.state  # type: ignore[attr-defined]
    state.past_seasons._held = {2025: _season(2025, {"free": ("RB", 60.0)})}


def _scouting(api: TestClient, headers: dict[str, str]) -> None:
    """The extension reads the league page: who owns which team now."""
    teams = [{"id": n, "name": f"Team name {n}", "ownerKey": owner_key(n)} for n in PICK_ORDER]
    body = {"season": 2026, "teams": teams, "seasons": []}
    made = api.post(f"/api/v1/espn/leagues/{ESPN_LEAGUE}/scouting", json=body, headers=headers)
    assert made.status_code == 200, made.text


def test_only_drafts_shared_under_the_new_words_are_shown(
    fake_sleeper: FakeSleeperAPI, tmp_path: Path
) -> None:
    with imports_api(tmp_path) as api:
        _stats(api)
        caleb, friend = new_account(api), new_account(api, "friend")
        nothing = api.get(ESPN, headers=caleb).json()
        share(api, caleb)
        old = api.get(ESPN, headers=caleb).json()
        share(api, caleb, wording=2, seasons=[espn_past_season("2025")])
        new = api.get(ESPN, headers=caleb).json()
        someone_else = api.get(ESPN, headers=friend).json()
        api.delete(f"/api/v1/espn/leagues/{ESPN_LEAGUE}/share", headers=caleb)
        deleted = api.get(ESPN, headers=caleb).json()
    assert [nothing["closed"], old["closed"]] == [SHARE_FIRST, SHARE_AGAIN]
    assert nothing["seasons"] == old["seasons"] == []
    assert [s["season"] for s in new["seasons"]] == ["2025"]
    assert someone_else["closed"] == deleted["closed"] == SHARE_FIRST


def test_columns_are_named_once_the_extension_has_sent_the_league(
    fake_sleeper: FakeSleeperAPI, tmp_path: Path
) -> None:
    with imports_api(tmp_path) as api:
        _stats(api)
        caleb = new_account(api)
        share(api, caleb, wording=2, seasons=[espn_past_season("2025")])
        before = api.get(ESPN, headers=caleb).json()
        _scouting(api, caleb)
        after = api.get(ESPN, headers=caleb)
    assert before["seasons"][0]["teamNames"]["1"] == "Draft spot 1"
    assert NAMES_LATER in before["notes"]
    names = after.json()["seasons"][0]["teamNames"]
    assert sorted(names.values()) == sorted(f"Team name {n}" for n in PICK_ORDER)
    assert NAMES_LATER not in after.json()["notes"]
    assert owner_key(1) not in after.text
    # An ESPN player Sleeper doesn't know is not rated, rather than counted as nothing.
    assert all(pick["unrated"] for pick in after.json()["seasons"][0]["picks"])


def test_a_caller_without_an_account_is_told_to_sign_in(
    fake_sleeper: FakeSleeperAPI, tmp_path: Path
) -> None:
    with imports_api(tmp_path, api_token="the-access-key") as api:
        said = api.get(ESPN, headers={"Authorization": "Bearer the-access-key"})
        assert said.json()["closed"] == NEEDS_ACCOUNT


def test_without_drafts_kept_at_all_it_says_so(fake_sleeper: FakeSleeperAPI) -> None:
    with _api(2025) as api:
        assert api.get(ESPN).json()["closed"] == NOT_KEPT
