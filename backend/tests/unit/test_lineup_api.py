"""The Lineup tab's routes and the Sleeper and ESPN readers."""

from __future__ import annotations

import json
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient

from ontheclock.adapters.sleeper.client import (
    DEFAULT_PROJECTIONS_URL,
    DEFAULT_WEEKLY_PROJECTIONS_URL,
)
from ontheclock.api.lineup import lineup_out
from ontheclock.api.listed import with_names
from ontheclock.config import Settings
from ontheclock.lineups.advice import advise
from ontheclock.lineups.espn import (
    KNOCKED_OUT,
    NO_OPPONENT,
    espn_week,
)
from ontheclock.lineups.league import LONG_MATCHUP, Live
from ontheclock.main import create_app
from ontheclock.waivers.espn import EspnWaiverSnapshot
from ontheclock.waivers.matchup import Game, WeekLines
from ontheclock.waivers.resting import CLUBS
from tests.conftest import FakeSleeperAPI
from tests.unit.test_trades_api import LEAGUE, ME, PROJECTED, ROUTE, league
from tests.unit.test_waiver_espn import LEAGUE as ESPN_LEAGUE
from tests.unit.test_waiver_espn import _snapshot

AT = datetime(2026, 12, 15, tzinfo=UTC)


__all__ = ["league"]  # the Sleeper fixture, used by name


def _api() -> TestClient:
    return TestClient(create_app(Settings(environment="test", api_requests_per_minute=100_000)))


def _matchups(mine: list[str], theirs: list[str], other: int | None = 1) -> list[dict[str, Any]]:
    return [
        {"roster_id": 1, "matchup_id": 1, "starters": mine},
        {"roster_id": 2, "matchup_id": other, "starters": theirs},
    ]


def _read(fake: FakeSleeperAPI, matchups: object, user: str = "me_user") -> Any:
    fake.responses[f"/league/{LEAGUE}/matchups/9"] = matchups
    with _api() as api:
        return api.get(f"{ROUTE}/lineup", params={"user": user})


def test_the_sleeper_week_shows_odds_holes_and_the_opponent(league: FakeSleeperAPI) -> None:
    response = _read(league, _matchups(["q1", "r1", "0", "0"], ["q2", "r2", "w2", "0"]))
    assert response.status_code == 200, response.text
    body = response.json()
    assert (body["week"], body["team"], body["opponent"]) == (9, "Mine", "Team 2")
    assert (body["noOdds"], body["startersKnown"]) == (None, True)
    assert [(h["slot"], h["reason"]) for h in body["holes"]] == [("WR", "empty"), ("FLEX", "empty")]
    assert body["holes"][0]["fix"]["start"]["playerId"] == "w1"
    assert body["holes"][1]["fix"] is None
    assert 0 < body["oddsSet"] < body["oddsBest"] < 1
    # Their injured-reserve receiver can't start, so their set lineup has holes.
    assert [s["player"] and s["player"]["playerId"] for s in body["best"]] == [
        "q1", "r1", "w1", None,
    ]  # fmt: skip
    assert body["projectionsAt"] is not None
    player = body["best"][0]["player"]
    assert player["low"] < player["projected"] < player["high"]


_A_GAME = [{"roster_id": number, "matchup_id": 2} for number in (3, 4)]
_BYE = "No opponent this week."


@pytest.mark.parametrize(
    ("matchups", "said"),
    [
        (_matchups(["q1"], ["q2"], other=None) + _A_GAME, _BYE),
        (_matchups(["q1"], ["q2"], other=3) + _A_GAME, _BYE),
        # Every team alone in a matchup of its own: the league has no games.
        (_matchups(["q1"], ["q2"], other=2), "Teams in this league don't play each other."),
        ([], _BYE),
        ({"oops": 1}, _BYE),
    ],
)
def test_no_opponent_still_gets_advice(league: FakeSleeperAPI, matchups: object, said: str) -> None:
    response = _read(league, matchups)
    assert response.status_code == 200, response.text
    body = response.json()
    assert (body["opponent"], body["oddsSet"], body["oddsBest"]) == (None, None, None)
    assert body["noOdds"] == said
    assert body["best"]


@pytest.mark.parametrize(
    ("change", "status"),
    [
        ({"/state/nfl": {"season": "2026", "season_type": "post", "week": 18}}, 409),
        ({"/state/nfl": {"season": "2027", "season_type": "regular", "week": 1}}, 409),
        ({f"/league/{LEAGUE}/rosters": {"oops": 1}}, 502),
        ({"/user/me_user": {"user_id": "999", "username": "me_user"}}, 404),
    ],
)
def test_a_league_that_cannot_be_read(
    league: FakeSleeperAPI, change: dict[str, Any], status: int
) -> None:
    league.responses.update(change)
    assert _read(league, []).status_code == status


@pytest.mark.parametrize(
    ("state", "said"),
    [
        ({"season": "2026", "season_type": "post", "week": 1}, "this league's season is over"),
        ({"season": "2027", "season_type": "pre", "week": 0}, "this league's season is over"),
        ({"season": "2026", "season_type": "pre", "week": 0}, "lineup advice is for the regular"),
    ],
)
def test_a_409_says_over_or_not_begun(
    league: FakeSleeperAPI, state: dict[str, Any], said: str
) -> None:
    league.responses["/state/nfl"] = state
    response = _read(league, [])
    assert response.status_code == 409
    assert response.json()["detail"].startswith(said)


def test_a_team_with_no_owner_and_odd_starters_answers(league: FakeSleeperAPI) -> None:
    league.responses[f"/league/{LEAGUE}/rosters"] = [
        {"roster_id": 1, "owner_id": ME, "players": ["q1", "nobody"]},
        {"roster_id": 2, "owner_id": None, "players": None},
    ]
    response = _read(league, _matchups([None, "nobody"], []))  # type: ignore[list-item]
    assert response.status_code == 200, response.text


def test_a_league_without_matchups_is_no_bye(league: FakeSleeperAPI) -> None:
    nobody_plays: list[dict[str, object]] = [
        {"roster_id": n, "matchup_id": None, "starters": []} for n in (1, 2)
    ]
    never = "Teams in this league don't play each other."
    assert _read(league, nobody_plays).json()["noOdds"] == never
    settings = league.responses[f"/league/{LEAGUE}"]["settings"]
    settings["playoff_week_start"] = 15
    assert _read(league, nobody_plays).json()["noOdds"] == never
    settings["playoff_week_start"] = 9  # the playoffs: no more games can mean it is over
    assert _read(league, nobody_plays).json()["noOdds"] == "No opponent this week."


def test_odd_input_never_reaches_sleeper(league: FakeSleeperAPI) -> None:
    with _api() as api:
        assert api.get("/api/v1/sleeper/leagues/abc/lineup?user=a").status_code == 422
        assert api.get(f"{ROUTE}/lineup").status_code == 422
    assert league.router.calls.call_count == 0


# ---------------------------------------------------------------------------- ESPN


def _espn(**extra: Any) -> dict[str, Any]:
    snapshot = _snapshot()
    mine, theirs = snapshot["teams"][:2]
    mine["starters"] = mine["players"][:1]
    theirs["starters"] = theirs["players"][:1]
    return snapshot | {"opponentTeamId": theirs["id"]} | extra


def _week(snapshot: dict[str, Any]) -> Any:
    return espn_week(EspnWaiverSnapshot.model_validate(snapshot), AT)


def test_an_espn_week_is_kept_and_answered() -> None:
    route = f"/api/v1/espn/leagues/{ESPN_LEAGUE}"
    with _api() as api:
        assert api.get(f"{route}/lineup").status_code == 404
        assert api.post(f"{route}/waivers", content=json.dumps(_espn())).status_code == 200
        response = api.get(f"{route}/lineup")
    assert response.status_code == 200, response.text
    body = response.json()
    assert (body["team"], body["opponent"]) == ("Team 3", "Team 5")
    assert body["startersKnown"] is True
    assert 0 <= body["oddsSet"] <= body["oddsBest"] <= 1
    assert body["holes"]  # one starter set for a whole lineup


def test_an_older_extension_is_still_accepted() -> None:
    route = f"/api/v1/espn/leagues/{ESPN_LEAGUE}"
    with _api() as api:
        assert api.post(f"{route}/waivers", content=json.dumps(_snapshot())).status_code == 200
        body = api.get(f"{route}/lineup").json()
    assert body["startersKnown"] is False
    assert body["noOdds"] == NO_OPPONENT
    assert (body["changes"], body["holes"]) == ([], [])


def test_espn_reasons_for_no_odds() -> None:
    assert _week(_espn()).no_odds is None
    assert _week(_espn(matchupWeeks=2)).no_odds == LONG_MATCHUP
    assert _week(_espn(opponentTeamId=None)).no_odds == NO_OPPONENT
    assert _week(_espn(opponentTeamId=999)).no_odds == NO_OPPONENT
    assert _week(_espn(opponentTeamId=_snapshot()["teamId"])).opponent is None


def test_espn_starters_the_advice_cannot_seat_are_left_out() -> None:
    snapshot = _espn()
    snapshot["teams"][0]["starters"] = [*snapshot["teams"][0]["starters"], 123456789]
    week = _week(snapshot)
    assert week.mine.starters is not None
    assert "123456789" not in week.mine.starters


def _knockout(mine: dict[str, Any], **extra: Any) -> dict[str, Any]:
    """The ESPN snapshot as a guillotine league whose schedule still pairs the teams."""
    raw = _espn(leagueType=6, scoringType="WEEKLY_ALL_PLAY_POINTS", **extra)
    next(t for t in raw["teams"] if t["id"] == raw["teamId"]).update(mine)
    return raw


def test_a_guillotine_league_has_no_opponent_whatever_the_schedule_pairs() -> None:
    raw = _knockout({"eliminatedInWeek": 0})
    assert raw["opponentTeamId"] is not None
    week = _week(raw)
    assert (week.opponent, week.no_odds, week.out) == (None, None, False)
    assert week.knockout is not None
    advice = advise(week)
    assert (advice.odds_set, advice.odds_best) == (None, None)
    assert advice.survive is not None
    assert advice.best


def test_a_team_out_of_a_guillotine_league_is_told_so_and_not_advised() -> None:
    week = _week(_knockout({"players": [], "starters": [], "eliminatedInWeek": 9}))
    assert (week.opponent, week.no_odds, week.out) == (None, KNOCKED_OUT, True)
    advice = advise(week)
    assert (advice.best, advice.holes, advice.changes, advice.close_calls) == ((), (), (), ())
    assert lineup_out(week).model_dump(by_alias=True)["knockedOut"] == {"week": 9}
    still_in = _week(_knockout({"eliminatedInWeek": 0}))
    assert "knockedOut" not in lineup_out(still_in).model_dump(by_alias=True)


class Rested:
    """Every club's seed is settled; no betting lines."""

    def now(self) -> datetime:
        return AT

    async def week(self, season: int, week: int) -> None:
        return None

    async def byes(self, season: int) -> None:
        return None

    async def settled_clubs(self, season: int) -> frozenset[str]:
        assert season == 2026
        return frozenset(CLUBS)


@pytest.mark.parametrize(("week", "said"), [(18, True), (17, False)])
def test_week_18_says_whose_seed_is_settled(week: int, said: bool) -> None:
    route = f"/api/v1/espn/leagues/{ESPN_LEAGUE}"
    with _api() as api:
        api.app.state.game_lines = Rested()  # type: ignore[attr-defined]
        snapshot = _espn(period=week, season=2026)
        for player in snapshot["players"]:
            player["proTeamId"] = 12  # Kansas City
        api.post(f"{route}/waivers", content=json.dumps(snapshot))
        body = api.get(f"{route}/lineup").json()
    assert any("Chiefs' seed is settled" in n for n in body["notes"]) is said


@pytest.mark.parametrize("known", [True, False])
def test_a_starter_on_bye_is_named_on_lineup_and_valued_on_trades(
    league: FakeSleeperAPI, monkeypatch: pytest.MonkeyPatch, known: bool
) -> None:
    """This week's list leaves him out; the season's does not. The bye is said of him only
    where the schedule was read (#3006)."""

    async def byes(lines: object, season: str) -> dict[str, int] | None:
        return {"DET": 9} if known else None

    monkeypatch.setattr("ontheclock.waivers.service._byes", byes)
    rosters: Any = league.responses[f"/league/{LEAGUE}/rosters"]
    rosters[0]["players"] = [*rosters[0]["players"], "bye"]
    row = {"player_id": "bye", "stats": {"pts_std": 170.0},
           "player": {"first_name": "Off", "last_name": "Week", "position": "WR",
                      "team": "DET"}}  # fmt: skip
    season = f"{DEFAULT_PROJECTIONS_URL}/projections/"
    league.router.get(url__startswith=season).mock(
        side_effect=lambda request: httpx.Response(200, json=[*PROJECTED, row])
    )
    league.responses[f"/league/{LEAGUE}/matchups/9"] = _matchups(["q1", "r1", "bye"], ["q2"])
    with _api() as api:
        lineup = api.get(f"{ROUTE}/lineup", params={"user": "me_user"}).json()
        trade = api.get(f"{ROUTE}/trade-league", params={"user": "me_user"}).json()
    (hole, *_) = [h for h in lineup["holes"] if h["player"]]
    assert (hole["player"]["name"], hole["player"]["position"]) == ("Off Week", "WR")
    assert hole["player"]["projected"] == 0.0
    assert hole.get("onBye", False) is known
    shown = next(p for p in trade["teams"][0]["players"] if p["playerId"] == "bye")
    assert (shown["name"], shown["position"]) == ("Off Week", "WR")
    assert shown["rosPoints"] > 0


@pytest.mark.parametrize(("status", "floor"), [("QUESTIONABLE", False), ("ACTIVE", True)])
def test_a_questionable_espn_player_shows_espns_number_and_no_floor(
    status: str, floor: bool
) -> None:
    snapshot = _espn()
    mine = next(t for t in snapshot["teams"] if t["id"] == snapshot["teamId"])
    best = next(p for p in snapshot["players"] if p["id"] == mine["players"][0])
    best |= {"injuryStatus": status, "projected": 99.0}  # starts either way
    route = f"/api/v1/espn/leagues/{ESPN_LEAGUE}"
    with _api() as api:
        assert api.post(f"{route}/waivers", content=json.dumps(snapshot)).status_code == 200
        body = api.get(f"{route}/lineup").json()
    seats = [s["player"] for s in body["best"] if s["player"] is not None]
    shown = next(p for p in seats if p["playerId"] == str(best["id"]))
    assert shown["projected"] == 99.0
    assert (shown["low"] > 0.0) is floor


@pytest.mark.parametrize(
    ("status", "points", "noted"),
    [("Questionable", 9.0, True), ("Out", 9.0, False), (None, 0.0, False)],
)
def test_a_player_in_ir_who_is_projected_to_play_is_named(
    league: FakeSleeperAPI, status: str | None, points: float, noted: bool
) -> None:
    """Waivers counts him as coming back; Lineup left him out without a word."""
    rosters: Any = league.responses[f"/league/{LEAGUE}/rosters"]
    row = {"player_id": "back", "stats": {"pts_std": points},
           "player": {"first_name": "Coming", "last_name": "Back", "position": "WR",
                      "team": "KC", "injury_status": status}}  # fmt: skip
    for base in (DEFAULT_WEEKLY_PROJECTIONS_URL, DEFAULT_PROJECTIONS_URL):
        league.router.get(url__startswith=f"{base}/projections/").mock(
            side_effect=lambda request: httpx.Response(200, json=[*PROJECTED, row])
        )
    rosters[0].update(players=[*rosters[0]["players"], "back"], reserve=["back"])
    body = _read(league, _matchups(["q1", "r1", "w1"], ["q2"])).json()
    assert any("Coming Back is in an IR slot" in n for n in body["notes"]) is noted


def test_an_espn_ir_player_who_is_projected_to_play_is_named() -> None:
    raw = _espn()
    mine = next(t for t in raw["teams"] if t["id"] == raw["teamId"])
    healthy = mine["starters"][0]
    mine["reserve"] = [healthy]
    name = next(p["fullName"] for p in raw["players"] if p["id"] == healthy)
    assert any(f"{name} is in an IR slot" in n for n in advise(_week(raw)).notes)


def test_an_ir_player_whose_game_has_started_is_not_named() -> None:
    """Moving him off IR can no longer get him into this week's lineup."""
    raw = _espn()
    mine = next(t for t in raw["teams"] if t["id"] == raw["teamId"])
    healthy = mine["starters"][0]
    mine["reserve"] = [healthy]
    week = replace(_week(raw), live=Live(frozenset({str(healthy)})))
    assert not any("IR slot" in n for n in advise(week).notes)


@pytest.mark.parametrize(("hours", "told"), [(3, True), (-1, False)])
def test_a_player_says_when_his_game_starts_until_it_has(hours: int, told: bool) -> None:
    kickoff = AT + timedelta(hours=hours)

    class Scheduled(Rested):
        async def week(self, season: int, week: int) -> Any:
            return WeekLines({"KC": Game(None, None, True, kickoff)}, AT)

    route = f"/api/v1/espn/leagues/{ESPN_LEAGUE}"
    with _api() as api:
        api.app.state.game_lines = Scheduled()  # type: ignore[attr-defined]
        snapshot = _espn()
        for player in snapshot["players"]:
            player["proTeamId"] = 12  # Kansas City
        assert api.post(f"{route}/waivers", content=json.dumps(snapshot)).status_code == 200
        body = api.get(f"{route}/lineup").json()
    said = {s["player"].get("kickoff") for s in body["best"] if s["player"] is not None}
    assert {None if k is None else datetime.fromisoformat(k) for k in said} == (
        {kickoff} if told else {None}
    )


def test_the_lineup_route_says_so_after_the_last_week(league: FakeSleeperAPI) -> None:
    """One round of playoffs from week 15 (two rosters): week 16 is past the last week."""
    from ontheclock.waivers.season_end import season_over_text

    body = league.responses[f"/league/{LEAGUE}"]
    body["settings"] = {**body["settings"], "playoff_week_start": 15, "playoff_teams": 2}
    league.responses["/state/nfl"] = {"season": "2026", "season_type": "regular", "week": 16}
    with _api() as api:
        answer = api.get(f"{ROUTE}/lineup", params={"user": "me_user"})
    assert answer.status_code == 409
    assert season_over_text(15) in answer.text


@pytest.mark.parametrize("tab", ["lineup", "trade-league"])
@pytest.mark.parametrize(("chopped", "over"), [(15, True), (17, False)])
def test_a_decided_guillotine_league_is_over_for_its_winner(
    league: FakeSleeperAPI, tab: str, chopped: int, over: bool
) -> None:
    """The only other team went out in week 15 (or hasn't: Sleeper's stamp is ahead)."""
    body = league.responses[f"/league/{LEAGUE}"]
    body["settings"] = {**body["settings"], "type": 3, "playoff_week_start": 0}
    for roster in league.responses[f"/league/{LEAGUE}/rosters"]:
        if roster["roster_id"] != 1:
            roster["settings"] = {**roster.get("settings", {}), "eliminated": chopped}
    league.responses["/state/nfl"] = {"season": "2026", "season_type": "regular", "week": 16}
    with _api() as api:
        answer = api.get(f"{ROUTE}/{tab}", params={"user": "me_user"})
    assert ("season ended after week 15" in answer.text) is over


@pytest.mark.parametrize("tab", ["lineup", "trade-league"])
@pytest.mark.parametrize(
    ("change", "over"),
    [
        ({"playoff_week_start": 15, "playoff_teams": 2}, True),
        ({"playoff_week_start": 15, "playoff_teams": 2, "type": 3}, False),  # guillotine
        ({"playoff_week_start": 0, "playoff_teams": 2}, False),  # Sleeper's "no playoffs"
    ],
)
def test_the_lineup_and_trade_tabs_call_a_finished_sleeper_league_over(
    league: FakeSleeperAPI, tab: str, change: dict[str, int], over: bool
) -> None:
    """Week 16 of a one-round playoff from week 15 (two rosters) is past the last week."""
    body = league.responses[f"/league/{LEAGUE}"]
    body["settings"] = {**body["settings"], **change}
    league.responses["/state/nfl"] = {"season": "2026", "season_type": "regular", "week": 16}
    with _api() as api:
        answer = api.get(f"{ROUTE}/{tab}", params={"user": "me_user"})
    assert ("season ended after week 15" in answer.text) is over


def test_espn_answers_are_not_named_from_sleepers_list(monkeypatch: pytest.MonkeyPatch) -> None:
    """``with_names`` matches Sleeper's ids, which ESPN's overlap."""

    def by_nobody(answer: object, listed: object) -> object:
        assert not listed, "an ESPN answer was named by Sleeper's ids"
        return with_names(answer, {})

    monkeypatch.setattr("ontheclock.api.lineup.with_names", by_nobody)
    route = f"/api/v1/espn/leagues/{ESPN_LEAGUE}"
    with _api() as api:
        assert api.post(f"{route}/waivers", content=json.dumps(_espn())).status_code == 200
        assert api.get(f"{route}/lineup").status_code == 200
        assert api.get(f"{route}/lineup/matchup").status_code == 200


def test_a_refresh_reads_who_plays_where_anew(
    league: FakeSleeperAPI, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The page looks for a change just made on Sleeper (issue #2003): the seats are read
    past every kept copy, Sleeper's own too."""
    monkeypatch.setenv("ONTHECLOCK_SLEEPER_SHARE_READS", "true")  # as the server runs
    league.responses[f"/league/{LEAGUE}/matchups/9"] = _matchups(["q1"], ["q2"])

    def past_cdn() -> set[str]:
        return {
            call.request.url.path.removeprefix(f"/v1/league/{LEAGUE}/")
            for call in league.router.calls
            if "_" in call.request.url.params and f"/league/{LEAGUE}/" in call.request.url.path
        }

    with _api() as api:
        asked = {"user": "me_user"}
        assert api.get(f"{ROUTE}/lineup", params=asked).status_code == 200
        assert past_cdn() == set()
        assert api.get(f"{ROUTE}/lineup", params={**asked, "refresh": "true"}).status_code == 200
    assert past_cdn() == {"rosters", "matchups/9"}
