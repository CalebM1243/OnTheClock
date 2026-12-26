"""Sleeper guillotine ("Chopped", type 3) leagues, on made-up answers."""

from __future__ import annotations

import argparse
import logging
from collections.abc import AsyncIterator
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient

from ontheclock.adapters.sleeper import SleeperClient, seasons
from ontheclock.adapters.sleeper.client import (
    DEFAULT_PROJECTIONS_URL,
    DEFAULT_WEEKLY_PROJECTIONS_URL,
)
from ontheclock.adapters.sleeper.mapping import map_league_kind
from ontheclock.adapters.sleeper.schemas import SleeperLeague
from ontheclock.adapters.sleeper.season_crawl import SeasonCrawlFilter, SleeperSeasonCrawler
from ontheclock.adapters.sleeper.team_names import owner_team_names
from ontheclock.config import Settings
from ontheclock.domain.enums import LeagueKind
from ontheclock.domain.nfl import NFL_TEAMS
from ontheclock.inseason import seasons_cli
from ontheclock.inseason.seasons import LeagueKindCode, LeagueSeason
from ontheclock.lineups.espn import GUILLOTINE, KNOCKED_OUT
from ontheclock.lineups.sleeper import sleeper_week
from ontheclock.main import create_app
from ontheclock.prediction.corpus import UserHasher
from ontheclock.waivers.elimination_sleeper import (
    elimination_state,
    guillotine_view,
    roster_players,
)
from ontheclock.waivers.matchup import Game, WeekLines
from tests.conftest import FakeSleeperAPI
from tests.season_graph import add_league, list_leagues, rosters_json, user_id

LEAGUE = "1180000000000000777"
ME = "100000000000000001"
HASH = UserHasher(b"0123456789abcdef-test-salt")


def _league(**settings: Any) -> dict[str, Any]:
    base = {"type": 3, "waiver_type": 2, "waiver_budget": 1000, "last_scored_leg": 1}
    return {
        "league_id": LEAGUE,
        "season": "2026",
        "roster_positions": ["QB", "RB", "WR", "FLEX", "BN"],
        "scoring_settings": {"rec": 1.0},
        "settings": base | settings,
    }


def _rosters(alive: int, out: int = 0) -> list[dict[str, Any]]:
    """``alive`` teams with players, then ``out`` chopped ones, one a week from 1."""
    teams: list[dict[str, Any]] = [
        {"roster_id": i + 1, "owner_id": str(i + 1), "players": [f"p{i}"],
         "settings": {"waiver_budget_used": 10 * i, "waiver_position": i + 1}}
        for i in range(alive)
    ]  # fmt: skip
    teams += [
        {"roster_id": alive + i + 1, "owner_id": str(alive + i + 1), "players": None,
         "settings": {"eliminated": i + 1, "waiver_budget_used": 0}}
        for i in range(out)
    ]  # fmt: skip
    return teams


@pytest.mark.parametrize(
    ("alive", "out", "week", "final"),
    [(18, 0, 1, 17), (12, 6, 7, 17), (4, 14, 15, 17), (2, 16, 17, 17)],
)
def test_living_teams_budgets_and_weeks(alive: int, out: int, week: int, final: int) -> None:
    state = elimination_state(_league(), _rosters(alive, out), week=week)
    assert state is not None
    assert [t.roster_id for t in state.alive] == list(range(1, alive + 1))
    assert state.alive[1].budget_left == 990
    assert state.alive[1].waiver_rank == 2
    assert state.out == {alive + i + 1: i + 1 for i in range(out)}
    assert (state.week, state.final_week, state.weeks_left) == (week, final, final - week + 1)


def test_a_chop_already_posted_moves_on_to_the_next_week() -> None:
    state = elimination_state(_league(), _rosters(3, 1), week=1)
    assert state is not None
    assert (state.week, state.final_week) == (2, 3)


def test_two_chops_a_week_end_sooner() -> None:
    rosters = _rosters(9, 0) + [
        {"roster_id": 10 + i, "settings": {"eliminated": 1 + i // 2}} for i in range(4)
    ]
    state = elimination_state(_league(), rosters, week=3)
    assert state is not None
    assert state.final_week == 6  # 8 more chops, two a week


def test_an_empty_roster_counts_only_after_a_scored_week() -> None:
    rosters = _rosters(3)
    rosters[2]["players"] = []
    unscored = elimination_state(_league(last_scored_leg=0), rosters, week=1)
    assert unscored is not None
    assert len(unscored.alive) == 3
    scored = elimination_state(_league(), rosters, week=2)
    assert scored is not None
    assert scored.out == {3: None}
    before_start = elimination_state(_league(start_week=5), rosters, week=2)
    assert before_start is not None
    assert len(before_start.alive) == 3


def test_missing_or_odd_fields_are_unknown() -> None:
    rosters: list[Any] = [
        {"roster_id": 1, "players": ["a"], "settings": {}},
        {"roster_id": 2, "settings": None},  # no roster key: not evidence
        {"roster_id": 3, "players": [], "settings": {"eliminated": "soon"}},
        {"roster_id": 4, "players": ["b"], "settings": {"eliminated": 40}},
        "junk",
        {"roster_id": "x"},
    ]
    state = elimination_state(_league(waiver_budget=None), rosters, week=4)
    assert state is not None
    assert [t.roster_id for t in state.alive] == [1, 2, 3, 4]
    assert {t.budget_left for t in state.alive} == {None}
    assert not state.out
    no_counter = elimination_state(_league(), rosters, week=4)
    assert no_counter is not None
    assert no_counter.alive[0].budget_left is None
    assert elimination_state(_league(), [], week=4) is None
    assert elimination_state(_league(type=0), rosters, week=4) is None
    assert elimination_state({"settings": "?"}, rosters, week=4) is None


@pytest.mark.parametrize("stamp", [0, -1])
def test_a_stamp_that_is_no_week_means_still_in(stamp: int) -> None:
    rosters = _rosters(3)
    rosters[2]["settings"]["eliminated"] = stamp
    state = elimination_state(_league(), rosters, week=4)
    assert state is not None
    assert len(state.alive) == 3


def test_an_overspent_counter_leaves_no_money() -> None:
    rosters = _rosters(2)
    rosters[0]["settings"]["waiver_budget_used"] = 1200
    state = elimination_state(_league(), rosters, week=2)
    assert state is not None
    assert state.alive[0].budget_left == 0


def test_roster_zero_is_not_a_team() -> None:
    state = elimination_state(_league(), [{"roster_id": 0, "players": ["a"]}, *_rosters(2)], week=2)
    assert state is not None
    assert [t.roster_id for t in state.alive] == [1, 2]


def test_a_long_league_is_still_decided_by_week_18() -> None:
    state = elimination_state(_league(), _rosters(32), week=5)
    assert state is not None
    assert state.final_week == 18


def test_reserve_and_taxi_players_belong_to_the_team() -> None:
    roster = {"players": ["a"], "reserve": ["b"], "taxi": ["c"]}
    assert roster_players(roster) == ("a", "b", "c")


def test_a_team_without_a_name_is_never_given_the_managers_shown_name() -> None:
    users = [
        {"user_id": "1", "display_name": "Ann", "metadata": {}},
        {"user_id": "2", "display_name": "Bo", "metadata": {"team_name": "Bees"}},
    ]
    assert owner_team_names(users) == {"2": "Bees"}


def test_the_guillotine_card_names_a_team_by_its_co_owner_too() -> None:
    rosters = _rosters(3, 1)
    rosters[0]["owner_id"] = "u-plain"
    rosters[0]["co_owners"] = ["u-co"]
    users = [
        {"user_id": "u-plain", "display_name": "SecretName"},
        {"user_id": "u-co", "display_name": "Other", "metadata": {"team_name": "Lambs"}},
    ]
    league = _league()
    state = elimination_state(league, rosters, week=3)
    assert state is not None
    view = guillotine_view(state, league, rosters, users, 1)
    assert view.names[rosters[0]["roster_id"]] == "Lambs"
    assert "SecretName" not in repr(view.names)


def test_a_season_past_week_18_is_over() -> None:
    rosters = _rosters(3, 1)
    rosters[3]["settings"]["eliminated"] = 18
    league = _league()
    state = elimination_state(league, rosters, week=18)
    assert state is not None
    view = guillotine_view(state, league, rosters, [], 1)
    assert view.over


def test_type_3_is_a_kind_of_its_own_without_a_warning(caplog: pytest.LogCaptureFixture) -> None:
    league = SleeperLeague(league_id="1", season="2026", settings={"type": 3})  # type: ignore[arg-type]
    with caplog.at_level(logging.WARNING):
        assert map_league_kind(league) is LeagueKind.GUILLOTINE
    assert not caplog.records


def test_the_shape_is_logged_once_without_values(
    caplog: pytest.LogCaptureFixture, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(seasons, "_shape_logged", False)
    with caplog.at_level(logging.INFO, logger=seasons.__name__):
        seasons.log_guillotine_shape(_league(last_chopped_leg=987), _rosters(2, 1))
        seasons.log_guillotine_shape(_league(), [])
    assert len(caplog.records) == 1
    text = caplog.records[0].getMessage()
    assert "last_chopped_leg:int" in text
    assert "eliminated:int" in text
    assert "987" not in text
    assert LEAGUE not in text


# ----------------------------------------------------------------------- live page


@pytest.fixture
def live(fake_sleeper: FakeSleeperAPI) -> FakeSleeperAPI:
    def row(pid: str, pos: str, pts: float, status: str | None = None) -> dict[str, Any]:
        player = {"first_name": "P", "last_name": pid, "position": pos, "team": "KC",
                  "injury_status": status}  # fmt: skip
        return {"player_id": pid, "stats": {"pts_std": pts}, "player": player}

    projected = [row("q1", "QB", 20), row("r1", "RB", 5), row("fa", "RB", 9),
                 row("chopped", "RB", 15), row("theirs", "RB", 30),
                row("hurt", "RB", 2, "Out")]  # fmt: skip
    fake_sleeper.responses.update({
        f"/league/{LEAGUE}": _league(last_scored_leg=14),
        f"/league/{LEAGUE}/rosters": [
            {"roster_id": 1, "owner_id": ME, "players": ["q1", "r1"],
             "settings": {"waiver_budget_used": 300, "waiver_position": 2}},
            {"roster_id": 2, "owner_id": "2", "players": ["theirs"], "settings": {}},
            {"roster_id": 3, "owner_id": "3", "players": ["chopped"],
             "settings": {"eliminated": 14}},
        ],
        f"/league/{LEAGUE}/users": [
            {"user_id": ME, "display_name": "me", "metadata": {"team_name": "Mine"}},
        ],
        "/state/nfl": {"season": "2026", "season_type": "regular", "week": 15},
        f"/league/{LEAGUE}/matchups/15": [],
        "/user/me_user": {"user_id": ME, "username": "me_user"},
        "/user/gone": {"user_id": "3", "username": "gone"},
    })  # fmt: skip
    for base in (DEFAULT_WEEKLY_PROJECTIONS_URL, DEFAULT_PROJECTIONS_URL):
        fake_sleeper.router.get(url__startswith=f"{base}/projections/").mock(
            side_effect=lambda request: httpx.Response(200, json=projected)
        )
    fake_sleeper.router.get(url__regex=r".*/stats/nfl/.*").mock(
        return_value=httpx.Response(200, json=[])
    )
    return fake_sleeper


def _api() -> TestClient:
    return TestClient(create_app(Settings(environment="test", api_requests_per_minute=100_000)))


def _advice(api: TestClient, user: str) -> dict[str, Any]:
    response = api.get(f"/api/v1/sleeper/leagues/{LEAGUE}/waivers", params={"user": user})
    assert response.status_code == 200, response.text
    body: dict[str, Any] = response.json()
    return body


def _lineup(api: TestClient, user: str) -> dict[str, Any]:
    response = api.get(f"/api/v1/sleeper/leagues/{LEAGUE}/lineup", params={"user": user})
    assert response.status_code == 200, response.text
    body: dict[str, Any] = response.json()
    return body


def test_a_chopped_teams_players_are_free(live: FakeSleeperAPI) -> None:
    with _api() as api:
        body = _advice(api, "me_user")
        form = api.get(f"/api/v1/sleeper/leagues/{LEAGUE}/format")
    assert form.json()["guillotine"] is True
    assert body["moves"][0]["add"]["playerId"] == "chopped"
    assert body["budgetLeft"] == 700
    card = body["guillotine"]
    assert (card["weeksLeft"], card["finalWeek"], card["teamsOut"]) == (1, 15, 1)
    assert card["youAreOut"] is False
    assert card["over"] is False
    assert [t["name"] for t in card["teams"]] == ["Mine", "Team 2"]
    assert [t["budgetLeft"] for t in card["teams"]] == [700, None]


def test_a_team_that_is_out_gets_no_advice(live: FakeSleeperAPI) -> None:
    with _api() as api:
        body = _advice(api, "gone")
    assert body["guillotine"]["youAreOut"] is True
    assert body["moves"] == body["roster"] == body["starters"] == body["alerts"] == []
    assert body["budgetLeft"] is None
    out = body["guillotine"]["out"]
    assert [(t["mine"], t["week"]) for t in out] == [(True, body["guillotine"]["outWeek"])]
    with _api() as api:
        lineup = _lineup(api, "gone")
    assert lineup["knockedOut"] == {"week": body["guillotine"]["outWeek"]}


def test_only_a_team_that_is_out_loses_its_alerts(live: FakeSleeperAPI) -> None:
    rosters = live.responses[f"/league/{LEAGUE}/rosters"]
    rosters[0]["players"].append("hurt")
    with _api() as api:
        alive = _advice(api, "me_user")
    assert [a["player"]["playerId"] for a in alive["alerts"]] == ["hurt"]
    rosters[0]["players"].remove("hurt")
    rosters[2]["players"].append("hurt")
    with _api() as api:
        gone = _advice(api, "gone")
    assert gone["guillotine"]["youAreOut"] is True
    assert gone["alerts"] == []


class _Sunday:
    """Every team has kicked off."""

    def now(self) -> datetime:
        return datetime(2026, 12, 20, 21, 0, tzinfo=UTC)

    async def byes(self, season: int) -> None:
        return None

    async def week(self, season: int, week: int) -> WeekLines | None:
        kickoff = datetime(2026, 12, 20, 18, 0, tzinfo=UTC)
        return WeekLines({team: Game(None, None, True, kickoff) for team in NFL_TEAMS}, kickoff)


@pytest.mark.parametrize("out", [False, True])
def test_games_under_way_in_a_guillotine_league(live: FakeSleeperAPI, out: bool) -> None:
    rosters = live.responses[f"/league/{LEAGUE}/rosters"]
    rosters[0]["starters"] = ["q1", "r1"]
    rosters[2]["starters"] = ["chopped"]
    with _api() as api:
        api.app.state.game_lines = _Sunday()  # type: ignore[attr-defined]
        body = _advice(api, "gone" if out else "me_user")
    assert body["guillotine"]["youAreOut"] is out
    if out:
        assert body["moves"] == body["starters"] == []
    else:
        assert set(body["starters"]) == {"q1", "r1"}
        assert all(m["fromNextWeek"] for m in body["moves"])
        assert all(m["drop"] is None or m["drop"]["playerId"] not in {"q1", "r1"}
                   for m in body["moves"])  # fmt: skip


class _Night(_Sunday):
    """Every game is over."""

    def now(self) -> datetime:
        return datetime(2026, 12, 21, 6, 0, tzinfo=UTC)


@pytest.mark.parametrize(
    ("theirs", "points"),
    [
        ([{"players_points": {"theirs": 31.0}}], 31.0),
        ([{"players_points": None}], None),
        ([{"players_points": {}}], None),
        ([], None),
    ],
    ids=["sent", "no scores", "not in them", "no matchup"],
)
def test_a_rival_whose_score_was_not_sent_has_none(
    live: FakeSleeperAPI, theirs: list[dict[str, Any]], points: float | None
) -> None:
    rosters = live.responses[f"/league/{LEAGUE}/rosters"]
    for roster, starters in zip(rosters, (["q1", "r1"], ["theirs"], ["chopped"]), strict=False):
        roster["starters"] = starters
    mine = {"roster_id": 1, "matchup_id": None, "starters": ["q1", "r1"],
            "players_points": {"q1": 3.0, "r1": 2.0}}  # fmt: skip
    live.responses[f"/league/{LEAGUE}/matchups/15"] = [
        mine,
        *({"roster_id": 2, "matchup_id": None, "starters": ["theirs"], **t} for t in theirs),
    ]
    with _api() as api:
        api.app.state.game_lines = _Night()  # type: ignore[attr-defined]
        teams = _lineup(api, "me_user")["survive"]["teams"]
    assert {t["teamId"]: t["points"] for t in teams} == {"1": 5.0, "2": points}
    # Without it nobody can say who had the lowest score.
    assert next(t for t in teams if t["teamId"] == "2")["left"] == (None if points is None else 0)


def test_unreadable_team_names_do_not_fail_the_page(live: FakeSleeperAPI) -> None:
    del live.responses[f"/league/{LEAGUE}/users"]
    with _api() as api:
        body = _advice(api, "me_user")
    assert [t["name"] for t in body["guillotine"]["teams"]] == ["Team 1", "Team 2"]


def test_team_names_are_read_once_a_day(
    live: FakeSleeperAPI, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The day's keep is the shared Sleeper reader's (adapters/sleeper/shared.py)."""
    monkeypatch.setenv("ONTHECLOCK_SLEEPER_SHARE_READS", "true")
    with _api() as api:
        _advice(api, "me_user")
        _advice(api, "me_user")
    assert sum(c.endswith("/users") for c in live.calls) == 1


def test_an_ordinary_league_has_no_card(live: FakeSleeperAPI) -> None:
    live.responses[f"/league/{LEAGUE}"] = _league(type=0)
    with _api() as api:
        body = _advice(api, "me_user")
        form = api.get(f"/api/v1/sleeper/leagues/{LEAGUE}/format")
    assert body["guillotine"] is None
    assert form.json()["guillotine"] is False


def test_the_lineup_tab_shows_the_chance_to_survive(live: FakeSleeperAPI) -> None:
    # Sleeper pairs nobody in these leagues; a stray pairing must not make an opponent.
    live.responses[f"/league/{LEAGUE}/matchups/15"] = [
        {"roster_id": n, "matchup_id": 1, "starters": starters}
        for n, starters in ((1, ["q1", "r1"]), (2, ["0", "theirs"]), (3, ["chopped"]))
    ]
    with _api() as api:
        body = _lineup(api, "me_user")
    assert (body["noOdds"], body["opponent"], body["oddsBest"]) == (None, None, None)
    survive = body["survive"]
    assert survive["teamsLeft"] == 2
    assert {t["team"] for t in survive["teams"]} == {"Mine", "Team 2"}
    assert sum(t["chanceOut"] for t in survive["teams"]) == pytest.approx(1, abs=0.01)
    assert 0 < survive["chanceBest"] < 1


def test_a_chopped_team_gets_no_lineup(live: FakeSleeperAPI) -> None:
    live.responses[f"/league/{LEAGUE}/matchups/15"] = []
    with _api() as api:
        body = _lineup(api, "gone")
    assert body["noOdds"] == KNOCKED_OUT
    assert "survive" not in body or body["survive"] is None


def test_nobody_readable_as_in_still_has_no_opponent(live: FakeSleeperAPI) -> None:
    rosters: list[dict[str, Any]] = [
        {"roster_id": n, "owner_id": str(n), "players": [], "settings": {"eliminated": 3}}
        for n in (1, 2)
    ]
    rosters[0]["owner_id"] = ME
    week = sleeper_week(
        league=_league(), rosters=rosters, users=[], week=15, players={}, projections_at=None,
        matchups=[], user_id=ME,
    )  # fmt: skip
    assert (week.knockout, week.opponent, week.no_odds) == (None, None, GUILLOTINE)


# --------------------------------------------------------------------------- crawl


@pytest.fixture
async def client(fake_sleeper: FakeSleeperAPI) -> AsyncIterator[SleeperClient]:
    async def no_sleep(_: float) -> None:
        return None

    async with SleeperClient(sleep=no_sleep, backoff_seconds=0, max_attempts=1) as c:
        yield c


async def _crawl(
    fake: FakeSleeperAPI, client: SleeperClient, kinds: set[LeagueKindCode]
) -> list[LeagueSeason]:
    owners = [user_id(n) for n in range(1, 5)]
    chopped, ordinary = "1180000000000001001", "1180000000000001002"
    leagues = [
        add_league(fake, ordinary, owners),
        add_league(fake, chopped, owners, kind=3),
    ]
    rosters = rosters_json(owners)
    rosters[3]["settings"]["eliminated"] = 2
    fake.responses[f"/league/{chopped}/rosters"] = rosters
    for owner in owners:
        list_leagues(fake, owner, "2025", leagues)
    found: list[LeagueSeason] = []
    crawl_filter = SeasonCrawlFilter(
        seasons=("2025",), min_teams=4, max_teams=32, kinds=frozenset(kinds)
    )
    await SleeperSeasonCrawler(client, HASH, crawl_filter=crawl_filter).run(
        [owners[0]], found.append
    )
    return found


@pytest.mark.parametrize(
    ("given", "kinds"),
    [
        ([], {"redraft", "keeper"}),
        (["--kinds", "guillotine"], {"guillotine"}),
        (["--kinds=guillotine", "--kinds=redraft"], {"guillotine", "redraft"}),
    ],
)
def test_the_kinds_option(given: list[str], kinds: set[str], tmp_path: Path) -> None:
    parser = argparse.ArgumentParser()
    seasons_cli.add_parser(
        parser.add_subparsers(), default_salt=tmp_path, default_forgotten=tmp_path
    )
    args = parser.parse_args(["seasons", "--seed=a", "--season=2025", "--out=x", *given])
    assert seasons_cli._filter(args).kinds == kinds


async def test_the_crawl_keeps_a_guillotine_league_when_asked(
    fake_sleeper: FakeSleeperAPI, client: SleeperClient
) -> None:
    found = await _crawl(fake_sleeper, client, {LeagueKindCode.GUILLOTINE})
    assert [s.kind for s in found] == [LeagueKindCode.GUILLOTINE]
    season = found[0]
    assert season.living(2) == (1, 2, 3, 4)
    assert season.living(3) == (1, 2, 3)
    assert any(t.bid is not None for w in season.weeks for t in w.transactions)
    assert LeagueSeason.model_validate_json(season.model_dump_json(exclude_defaults=True)) == season


async def test_the_crawl_skips_it_by_default(
    fake_sleeper: FakeSleeperAPI, client: SleeperClient
) -> None:
    found = await _crawl(fake_sleeper, client, {LeagueKindCode.REDRAFT, LeagueKindCode.KEEPER})
    assert [s.kind for s in found] == [LeagueKindCode.REDRAFT]
    assert all(t.eliminated_week is None for t in found[0].rosters)
    assert "eliminated_week" not in found[0].model_dump_json(exclude_defaults=True)


@pytest.mark.parametrize(
    ("sent", "name", "status", "draft_id"),
    [
        ({"status": "pre_draft", "draft_id": "555", "name": " Mine "}, "Mine", "pre_draft", "555"),
        ({"status": "drafting", "draft_id": "556"}, None, "drafting", "556"),
        (
            {"status": "in_season", "draft_id": "557", "name": "x" * 300},
            "x" * 100,
            "in_season",
            "557",
        ),
        ({"status": "complete"}, None, "complete", None),
        ({"status": 4, "draft_id": ["a"], "name": 12}, None, None, None),
        ({"status": "who knows", "draft_id": "12ab", "name": "  "}, None, None, None),
    ],
)
def test_the_format_says_the_leagues_state_and_draft(
    live: FakeSleeperAPI, sent: dict[str, Any], name: str | None, status: str | None,
    draft_id: str | None,
) -> None:  # fmt: skip
    live.responses[f"/league/{LEAGUE}"] = {**_league(type=0), **sent}
    with _api() as api:
        form = api.get(f"/api/v1/sleeper/leagues/{LEAGUE}/format")
    assert form.status_code == 200, form.text
    assert form.json() == {
        "guillotine": False, "name": name, "status": status, "draftId": draft_id,
        "hasPlayers": True if status in ("pre_draft", "drafting") else None,
        "draftSlot": None, "draftStart": None, "draftStatus": None,
        "leagueKind": "redraft", "kept": None, "keepersUnset": False,
        "defenders": 0,
    }  # fmt: skip


@pytest.mark.parametrize(
    ("rosters", "has"),
    [
        ([{"roster_id": 1, "players": None}, {"roster_id": 2, "players": []}], False),
        ([{"roster_id": 1, "players": None}, {"roster_id": 2, "players": ["4046"]}], True),
        ({"odd": 1}, None),
    ],
)
@pytest.mark.parametrize("status", ["pre_draft", "drafting"])
def test_before_the_draft_the_format_says_whether_any_team_has_players(
    live: FakeSleeperAPI, status: str, rosters: Any, has: bool | None
) -> None:
    live.responses[f"/league/{LEAGUE}"] = {**_league(type=2), "status": status}
    live.responses[f"/league/{LEAGUE}/rosters"] = rosters
    with _api() as api:
        form = api.get(f"/api/v1/sleeper/leagues/{LEAGUE}/format").json()
    assert form["hasPlayers"] is has


def test_when_the_rosters_cannot_be_read_the_format_still_answers(live: FakeSleeperAPI) -> None:
    live.responses[f"/league/{LEAGUE}"] = {**_league(type=0), "status": "pre_draft"}
    live.broken[f"/league/{LEAGUE}/rosters"] = 500
    with _api() as api:
        form = api.get(f"/api/v1/sleeper/leagues/{LEAGUE}/format")
    assert form.status_code == 200
    assert form.json()["hasPlayers"] is None
