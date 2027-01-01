"""The player view's answer: one player in one league (who has him, what he scored week by
week, what he is expected to score) on a made-up Sleeper league and an ESPN snapshot."""

from __future__ import annotations

import asyncio
import json
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from typing import Any

import httpx
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from ontheclock.adapters.espn.players import SleeperIndex, SleeperPlayer
from ontheclock.api import powerrank
from ontheclock.api.waivers import get_espn_store_of, restore_rules
from ontheclock.config import Settings
from ontheclock.domain.enums import Position
from ontheclock.keep_seconds import SEASON_OVER_SECONDS
from ontheclock.league_copies import Copy, Kind
from ontheclock.lineups.game_clock import GameClock
from ontheclock.main import create_app
from ontheclock.powerrank.service import LeagueWeeks
from ontheclock.time_out.parts import part_of
from ontheclock.waivers.espn import EspnKeptRules
from ontheclock.waivers.live import LivePlayer
from ontheclock.waivers.matchup import Game, Venue, WeekLines
from ontheclock.waivers.player_games import club_in, opponent_of, played_weeks, season_line
from ontheclock.waivers.season_end import season_over_text
from ontheclock.waivers.service import WaiverService
from ontheclock.waivers.stats import SeasonStats
from tests.conftest import FakeSleeperAPI
from tests.swap_helpers import LEAGUE, ROUTE, install

STATS = r".*/stats/nfl/.*"
"""The address the made-up league already answers (with nothing)."""
USER = {"user": "me_user"}
NOW = datetime(2026, 11, 20, 18, 0, tzinfo=UTC)
KICKOFF = NOW + timedelta(days=2)


class Lines:
    def __init__(self, games: dict[str, Game] | None = None, now: datetime = NOW) -> None:
        self.games = games or {}
        self.clock = now

    def now(self) -> datetime:
        return self.clock

    async def byes(self, season: int) -> dict[str, int] | None:
        return None

    async def week(self, season: int, week: int) -> WeekLines | None:
        return WeekLines(self.games, NOW)


SCHEDULE = {
    "KC": Game(-3, 44, True, KICKOFF, Venue("KAN")),
    "BUF": Game(3, 44, False, KICKOFF, Venue("KAN")),
    "DEN": Game(None, None, True, KICKOFF, Venue("DEN")),
    "LV": Game(None, None, False, KICKOFF, Venue("DEN")),
}


def _stat(pid: str, pos: str, receptions: float, team: str) -> dict[str, Any]:
    return {
        "player_id": pid,
        "team": team,
        "stats": {"rec": receptions, "rec_yd": 0.0, "pts_std": 0.0, "gms_active": 1.0},
        "player": {"position": pos, "team": team},
    }


def _weeks(fake: FakeSleeperAPI, seen: list[str] | None = None) -> None:
    """Weeks 1 to 10 of real stats, a point a catch: ``fa`` (KC) scores 10 a week, but his
    team is off in week 5 and he sits out week 7; ``theirs`` (BUF) scores 12."""

    def answer(request: httpx.Request) -> httpx.Response:
        # The preseason's line (#2710) reads its own answers, never into the season's store.
        if seen is not None and request.url.params.get("season_type") != "pre":
            seen.append(request.url.path)
        week = int(request.url.path.rsplit("/", 1)[1])
        rows = [_stat("theirs", "RB", 12, "BUF")]
        if week != 5:
            rows.append(_stat("q1", "QB", 1, "KC"))
            if week != 7:
                rows.append(_stat("fa", "RB", 10, "KC"))
        return httpx.Response(200, json=rows)

    fake.router.get(url__regex=STATS).mock(side_effect=answer)


@pytest.fixture
def league(fake_sleeper: FakeSleeperAPI) -> FakeSleeperAPI:
    install(fake_sleeper)
    _weeks(fake_sleeper)
    return fake_sleeper


def _api(lines: Lines | None = None) -> TestClient:
    app = create_app(Settings(environment="test", api_requests_per_minute=100_000))
    app.state.game_lines = lines or Lines(SCHEDULE)
    return TestClient(app)


def _hold_a_list(api: TestClient) -> None:
    """A list that has been read, so that a player not in it is one nobody knows."""
    other = SleeperPlayer("4901", "Somebody Else", Position.RB, "KC")
    api.app.state.sleeper_players = SimpleNamespace(  # type: ignore[attr-defined]
        positions=lambda: {"4901": other}
    )


def _view(api: TestClient, player: str, status: int = 200) -> dict[str, Any]:
    response = api.get(f"{ROUTE}/players/{player}", params=USER)
    assert response.status_code == status, response.text
    body: dict[str, Any] = response.json()
    return body


# -------------------------------------------------------------------------- Sleeper


def test_a_free_player_with_his_games_and_the_waivers_pages_numbers(
    league: FakeSleeperAPI,
) -> None:
    with _api() as api:
        view = _view(api, "fa")
        asked = api.get(f"{ROUTE}/player", params={**USER, "name": "fa"}).json()
    assert (view["status"], view["owner"], view["closed"]) == ("free", None, None)
    assert view["ahead"] == asked  # the same numbers as the Waivers page's, not new ones
    assert [g["week"] for g in view["games"]] == list(range(1, 11))
    # Each game says what he did in it; a week without a game says nothing.
    assert view["games"][0] == {
        "week": 1,
        "points": 10.0,
        "bye": False,
        "line": "10 rec, 0 yds",
    }
    assert view["games"][4] == {"week": 5, "points": None, "bye": True}
    assert view["games"][6] == {"week": 7, "points": None, "bye": False}
    assert view["season"] == {"games": 8, "points": 80.0, "perGame": 10.0, "rank": 2, "ranked": 2}
    assert view["matchup"]["opponent"] == "BUF"
    assert view["matchup"]["home"] is True
    assert view["matchup"]["started"] is False


class Season(Lines):
    """A schedule for every week: KC plays BUF, at home in the even weeks, DEN hosts LV.
    Week 5 is KC's and BUF's bye, and week 9's games can't be read."""

    async def byes(self, season: int) -> dict[str, int]:
        return {"KC": 5, "BUF": 5}

    async def week(self, season: int, week: int) -> WeekLines | None:
        if week == 9:
            return None
        games = {t: g for t, g in self.games.items() if week != 5 or t in ("DEN", "LV")}
        if week % 2:
            games = {
                t: replace(g, home=not g.home) if t in ("KC", "BUF") else g
                for t, g in games.items()
            }
        return WeekLines(games, NOW)


def test_the_view_says_who_he_is_for_a_followed_address(league: FakeSleeperAPI) -> None:
    with _api() as api:
        view = _view(api, "fa")
    who = view["ahead"]["player"]
    assert view["who"] == {key: who[key] for key in ("name", "position", "team")}


def test_every_week_says_who_he_played_or_will_play(league: FakeSleeperAPI) -> None:
    with _api(Season(SCHEDULE)) as api:
        view = _view(api, "fa")
    against = view["opponents"]
    assert (against["1"], against["2"]) == ("@ BUF", "vs BUF")
    ahead = view["ahead"]["weeks"]
    assert [against[str(w["week"])][-3:] for w in ahead] == ["BUF"] * len(ahead)
    assert "7" in against  # he sat out, his team played
    assert not {"5", "9"} & against.keys()  # his bye, and a week that can't be read


def test_no_schedule_leaves_the_opponents_out_and_asks_for_no_other(
    league: FakeSleeperAPI,
) -> None:
    lines = Lines(SCHEDULE)  # this week's games only: its season can't be read
    with _api(lines) as api:
        view = _view(api, "fa")
    assert view["opponents"] == {}
    assert view["matchup"]["opponent"] == "BUF"


def test_the_opponent_goes_with_the_team_he_played_for(league: FakeSleeperAPI) -> None:
    """KC until week 4, DEN from week 8 on; he misses weeks 2, 6 and 7."""

    def answer(request: httpx.Request) -> httpx.Response:
        week = int(request.url.path.rsplit("/", 1)[1])
        rows = [_stat("theirs", "RB", 12, "BUF"), _stat("q1", "QB", 1, "KC")]
        if week not in (2, 6, 7):
            rows.append(_stat("moved", "WR", 4, "KC" if week < 8 else "DEN"))
        return httpx.Response(200, json=rows)

    league.router.get(url__regex=STATS).mock(side_effect=answer)
    with _api(Season(SCHEDULE)) as api:
        against = _view(api, "moved")["opponents"]
    assert against["1"] == "@ BUF"
    assert against["2"] == "vs BUF"  # out, and back for the same team in week 3
    assert not {"6", "7"} & against.keys()  # between two teams: nothing says which
    assert against["8"] == "vs LV"


def test_the_team_of_a_week_he_missed_before_a_move_nobody_has_seen_yet() -> None:
    stats = SeasonStats(
        ({"a": 5.0}, {}, {}),
        {},
        (frozenset({"KC"}),) * 3,
        {"a": ((0, "BUF"), (1, "KC"))},
        {},
    )
    assert club_in(stats, "a", 1, "DEN") == "KC"
    assert club_in(stats, "a", 3, "KC") == "KC"
    assert club_in(stats, "a", 3, None) == "KC"
    assert club_in(stats, "a", 3, "DEN") is None
    assert club_in(stats, "b", 3, "DEN") is None


def test_a_defense_that_allowed_14_to_20_is_not_a_point_short(league: FakeSleeperAPI) -> None:
    """Issue #1597. This league pays for catches only, so the week is worth 0, not -1."""
    row = _stat("BUF", "DEF", 0, "BUF")
    row["stats"] |= {"gp": 1.0, "pts_std": 3.0, "sack": 3.0, "pts_allow_14_20": 1.0}
    league.router.get(url__regex=STATS).mock(return_value=httpx.Response(200, json=[row]))
    with _api() as api:
        view = _view(api, "BUF")
    assert {game["points"] for game in view["games"]} == {0.0}
    assert (view["season"]["points"], view["season"]["games"]) == (0.0, 10)


def test_the_rest_of_the_season_leaves_this_week_out(league: FakeSleeperAPI) -> None:
    with _api() as api:
        view = _view(api, "fa")
    later = [w["points"] for w in view["ahead"]["weeks"][1:]]
    assert view["restWeeks"] >= len(later)
    assert view["restPoints"] >= sum(later) - 0.2
    assert view["restPoints"] == pytest.approx(later[0] * view["restWeeks"], rel=0.2)


def test_mine_and_someone_elses(league: FakeSleeperAPI) -> None:
    with _api() as api:
        assert _view(api, "q1")["status"] == "yours"
        theirs = _view(api, "theirs")
    assert (theirs["status"], theirs["owner"]) == ("taken", "The Rivals")
    assert theirs["season"]["rank"] == 1


def test_a_player_this_weeks_numbers_leave_out_still_has_his_games(
    league: FakeSleeperAPI,
) -> None:
    def answer(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=[_stat("quiet", "WR", 4, "LV")])

    league.router.get(url__regex=STATS).mock(side_effect=answer)
    with _api() as api:
        _hold_a_list(api)
        view = _view(api, "quiet")
        assert view["ahead"] is None
        assert view["restPoints"] is None
        assert view["status"] == "free"
        assert view["season"]["points"] == 40.0
        assert view["matchup"]["opponent"] == "DEN"  # by the team he last played for
        assert _view(api, "nobody", 404)["detail"] == "This league's numbers don't have him."


def test_stats_that_cannot_be_read_leave_the_rest(fake_sleeper: FakeSleeperAPI) -> None:
    install(fake_sleeper)  # every week of stats comes back empty
    with _api(Lines()) as api:
        view = _view(api, "fa")
    assert (view["games"], view["season"], view["matchup"]) == ([], None, None)
    assert view["ahead"]["week"] == 11


def test_after_the_season_the_games_stay_and_the_reason_is_said(league: FakeSleeperAPI) -> None:
    league.responses["/state/nfl"] = {"season": "2026", "season_type": "post", "week": 1}
    with _api() as api:
        view = _view(api, "fa")
    assert view["closed"] == "this league's season is over"
    assert (view["status"], view["ahead"], view["matchup"]) == (None, None, None)
    assert len(view["games"]) == 18
    assert view["season"]["games"] == 16


def test_after_the_season_he_still_has_his_name(league: FakeSleeperAPI) -> None:
    """A link followed to him has only his id, and the league has no numbers to name him from."""
    league.responses["/state/nfl"] = {"season": "2026", "season_type": "post", "week": 1}
    listed = SleeperPlayer(player_id="fa", name="Free Agent", position=Position.RB, team="DEN")
    with _api() as api:
        assert "who" not in _view(api, "fa")
        api.app.state.sleeper_players = SimpleNamespace(positions=lambda: {"fa": listed})  # type: ignore[attr-defined]
        view = _view(api, "fa")
    assert view["who"] == {"name": "Free Agent", "position": "RB", "team": "DEN"}


@pytest.mark.parametrize(
    "state",
    [
        {"season": "2027", "season_type": "regular", "week": 3},
        {"season": "2026", "season_type": "pre", "week": 1},
    ],
)
def test_another_seasons_stats_are_never_asked_for(
    league: FakeSleeperAPI, state: dict[str, Any]
) -> None:
    """The store holds one season: a finished league must not empty it for everyone."""
    seen: list[str] = []
    _weeks(league, seen)
    league.responses["/state/nfl"] = state
    with _api() as api:
        seen.clear()  # what the start's own warm-up read
        view = _view(api, "fa")
    assert view["closed"] is not None
    assert view["games"] == []
    assert not [path for path in seen if "/2026/" in path]


def test_an_odd_id_is_refused(league: FakeSleeperAPI) -> None:
    with _api() as api:
        _view(api, "a%20b", 422)
        _view(api, "x" * 21, 422)


# ----------------------------------------------------------------------------- ESPN


def _usage_rows(request: httpx.Request) -> httpx.Response:
    """Ten weeks of a back (``fa``) and a quarterback with everything the usage line reads."""
    snaps = {"off_snp": 45.0, "tm_off_snp": 60.0, "rec_tgt": 5.0, "rush_att": 12.0}
    rows = [_stat("theirs", "RB", 12, "BUF"), _stat("fa", "RB", 10, "KC")]
    rows.append(_stat("q1", "QB", 0, "KC"))
    rows[1]["stats"] |= {**snaps, "rec_rz_tgt": 1.0, "rush_rz_att": 2.0, "rec_air_yd": 30.0}
    rows[2]["stats"] |= {**snaps, "pass_att": 31.0}
    return httpx.Response(200, json=rows)


def test_his_usage_by_week_from_the_stats_already_read(fake_sleeper: FakeSleeperAPI) -> None:
    install(fake_sleeper)
    fake_sleeper.router.get(url__regex=STATS).mock(side_effect=_usage_rows)
    with _api() as api:
        view = _view(api, "fa")
        passer = _view(api, "q1")
        asked = len(fake_sleeper.router.calls)
        again = _view(api, "fa")
        more = [c.request.url.path for c in list(fake_sleeper.router.calls)[asked:]]
    first = {"week": 1, "snaps": 75, "targets": 5, "carries": 12, "nearGoal": 3}
    assert view["usage"][0] == first
    assert len(view["usage"]) == 10
    assert passer["usage"][0] == {"week": 1, "carries": 12, "passes": 31}
    assert again["usage"] == view["usage"]
    assert not [path for path in more if "/stats/" in path]  # no request of its own
    assert len(json.dumps(view["usage"])) < 2048


def test_an_espn_player_has_the_same_usage(fake_sleeper: FakeSleeperAPI) -> None:
    install(fake_sleeper)
    fake_sleeper.router.get(url__regex=STATS).mock(side_effect=_usage_rows)
    with _api() as api:
        api.app.state.advice = SimpleNamespace(players=_Players())  # type: ignore[attr-defined]
        assert api.post(f"{ESPN}/waivers", json=_espn_body()).status_code == 200
        view = _espn_view(api, "8")
        unmatched = _espn_view(api, "1")
    assert view["usage"][0]["snaps"] == 75
    assert "usage" not in unmatched


ESPN = "/api/v1/espn/leagues/42"
WR = 3


def _espn_player(pid: int, points: float, **extra: Any) -> dict[str, Any]:
    return {
        "id": pid,
        "fullName": {8: "Theo Theirs"}.get(pid, f"Stranger {chr(65 + pid % 26)}"),
        "defaultPositionId": WR,
        "proTeamId": 12,
        "projected": points,
        "seasonProjected": points * 14,
        "seasonPerGame": points,
        **extra,
    }


def _espn_body(**change: Any) -> dict[str, Any]:
    return {
        "season": 2026,
        "period": 11,
        "teamId": 1,
        "lineupSlotCounts": {"4": 1, "20": 1},
        "regularWeeks": 14,
        "finalScoringPeriod": 17,
        "scoringType": "H2H_POINTS",
        "leagueType": 3,
        "teams": [
            {"id": 1, "players": [1, 2], "reserve": [], "name": "Mine"},
            {"id": 2, "players": [8], "reserve": [], "name": "The Rivals"},
        ],
        "players": [_espn_player(1, 9), _espn_player(2, 5), _espn_player(8, 20)],
        "scoringItems": [{"statId": 53, "points": 2.0}],
        **change,
    }


class _Players:
    async def index(self, *, again: bool = False) -> SleeperIndex:
        return SleeperIndex([SleeperPlayer("fa", "Theo Theirs", Position.WR, "KC", 8)])


def _espn_view(api: TestClient, player: str) -> dict[str, Any]:
    response = api.get(f"{ESPN}/players/{player}")
    assert response.status_code == 200, response.text
    body: dict[str, Any] = response.json()
    return body


def test_an_espn_player_gets_his_games_in_the_espn_leagues_scoring(
    league: FakeSleeperAPI,
) -> None:
    with _api() as api:
        api.app.state.advice = SimpleNamespace(players=_Players())  # type: ignore[attr-defined]
        assert api.post(f"{ESPN}/waivers", json=_espn_body()).status_code == 200
        view = _espn_view(api, "8")
        mine = _espn_view(api, "1")
    assert (view["status"], view["owner"]) == ("taken", "The Rivals")
    assert view["ahead"]["player"]["projected"] == 20
    assert view["games"][0]["points"] == 20.0  # ten catches at two points each
    assert view["games"][0]["line"] == "10 rec, 0 yds"  # found by his Sleeper id
    assert view["season"]["perGame"] == 20.0
    assert (mine["status"], mine["games"]) == ("yours", [])  # no sure match: no games


def test_an_espn_league_without_its_rules_has_no_games(league: FakeSleeperAPI) -> None:
    body = _espn_body()
    del body["scoringItems"]
    with _api() as api:
        api.app.state.advice = SimpleNamespace(players=_Players())  # type: ignore[attr-defined]
        assert api.post(f"{ESPN}/waivers", json=body).status_code == 200
        view = _espn_view(api, "8")
    assert view["games"] == []
    assert view["ahead"] is not None


def test_an_espn_league_nobody_sent_is_a_404(league: FakeSleeperAPI) -> None:
    with _api() as api:
        assert api.get(f"{ESPN}/players/8").status_code == 404


# ------------------------------------------------------------------------ the pieces


MATCHUPS = f"/league/{ROUTE.rsplit('/', 1)[1]}/matchups/11"
SCORES = [{"roster_id": 2, "players_points": {"theirs": 17.4, "q1": "odd"}}, "odd", {}]


def _game(api_at: datetime, fake: FakeSleeperAPI, player: str, scores: Any = SCORES) -> Any:
    fake.responses[MATCHUPS] = scores
    with _api(Lines(SCHEDULE, api_at)) as api:
        return _view(api, player)["matchup"]


def test_no_points_before_kickoff_and_no_read_for_them(league: FakeSleeperAPI) -> None:
    game = _game(NOW, league, "theirs")
    assert (game["started"], game["over"], game["scored"]) == (False, False, None)


def test_the_points_he_has_while_he_plays_and_when_it_is_over(league: FakeSleeperAPI) -> None:
    game = _game(KICKOFF + timedelta(hours=1), league, "theirs")
    assert (game["started"], game["over"], game["scored"]) == (True, False, 17.4)
    assert game["scoredAt"] is None
    game = _game(KICKOFF + timedelta(hours=6), league, "theirs")
    assert (game["over"], game["scored"], game["scoredAt"]) == (True, 17.4, None)


def test_his_clubs_real_score_is_shown_once_the_game_starts(league: FakeSleeperAPI) -> None:
    async def feed(season: int, week: int) -> object:
        return [{"metadata": {"away_team": "BUF", "home_team": "KC", "away_score": 17,
                              "home_score": 10, "is_over": True}}]  # fmt: skip

    league.responses[MATCHUPS] = SCORES
    for at, shown in ((NOW, False), (KICKOFF + timedelta(hours=6), True)):
        with _api(Lines(SCHEDULE, at)) as api:
            api.app.state.game_clock = GameClock(feed)  # type: ignore[attr-defined]
            game = _view(api, "theirs")["matchup"]
        assert ("game" in game) is shown
    assert (game["game"]["opponent"], game["game"]["points"], game["game"]["against"]) == (
        "BUF",
        10,
        17,
    )
    assert game["opponent"] == "BUF"


def test_a_real_zero_is_a_number(league: FakeSleeperAPI) -> None:
    zero = [{"players_points": {"theirs": 0}}]
    assert _game(KICKOFF + timedelta(hours=1), league, "theirs", zero)["scored"] == 0.0


def test_unknown_points_are_never_zero(league: FakeSleeperAPI) -> None:
    playing = KICKOFF + timedelta(hours=1)
    assert _game(playing, league, "fa")["scored"] is None  # in nobody's lineup
    odds: list[Any] = [
        {},
        [{"players_points": {"theirs": "x"}}],
        [{"players_points": None}],
    ]
    for odd in odds:
        assert _game(playing, league, "theirs", odd)["scored"] is None
    league.broken[MATCHUPS] = 500
    game = _game(playing, league, "theirs")
    assert (game["started"], game["scored"]) == (True, None)


@pytest.mark.parametrize(
    ("read", "now", "scored", "stopped"),
    [
        (-1, 1, None, False),  # read before kickoff: nothing known
        (1, 3, 17.4, True),  # read two hours ago, still on
        (1, 6, 17.4, True),  # over since: the points stopped mid-game
        (5, 6, 17.4, False),  # read after the end: final
    ],
)
def test_an_espn_player_has_the_points_of_the_last_visit(
    league: FakeSleeperAPI, read: int, now: int, scored: float | None, stopped: bool
) -> None:
    players = [_espn_player(1, 9), _espn_player(2, 5), _espn_player(8, 20, actual=17.4)]
    lines = Lines(SCHEDULE, KICKOFF + timedelta(hours=now))
    with _api(lines) as api:
        body = _espn_body(players=players, actuals=True)
        assert api.post(f"{ESPN}/waivers", json=body).status_code == 200
        [leagues] = api.app.state.espn_waivers._by_caller.values()  # type: ignore[attr-defined]
        leagues["42"] = replace(leagues["42"], read_at=KICKOFF + timedelta(hours=read))
        game = _espn_view(api, "8")["matchup"]
        nothing_yet = _espn_view(api, "1")["matchup"]
    assert game["started"] is True
    assert game["scored"] == scored
    assert (game["scoredAt"] is not None) is stopped
    assert nothing_yet["scored"] == (None if scored is None else 0.0)


def test_an_espn_visit_without_scores_knows_none(league: FakeSleeperAPI) -> None:
    with _api(Lines(SCHEDULE, KICKOFF + timedelta(hours=1))) as api:
        assert api.post(f"{ESPN}/waivers", json=_espn_body()).status_code == 200
        assert _espn_view(api, "8")["matchup"]["scored"] is None


def _stats(*weeks: dict[str, float], positions: dict[str, Position]) -> SeasonStats:
    return SeasonStats(tuple(weeks), positions, tuple(frozenset({"KC"}) for _ in weeks), {}, {})


def test_level_players_share_a_place_and_other_positions_do_not_count() -> None:
    rb = Position.RB
    stats = _stats(
        {"a": 0.1, "b": 0.3, "c": 5.0, "q": 40.0},
        {"a": 0.2, "c": 5.0},
        positions={"a": rb, "b": rb, "c": rb, "q": Position.QB, "idle": rb},
    )
    a, b = season_line(stats, "a"), season_line(stats, "b")
    assert a is not None
    assert b is not None
    assert (a.rank, b.rank, a.ranked) == (2, 2, 3)
    assert season_line(stats, "idle") is None
    assert season_line(stats, "stranger") is None


def test_a_player_whose_team_is_not_known_is_never_said_to_be_on_a_bye() -> None:
    stats = _stats({"a": 1.0}, positions={"a": Position.RB, "b": Position.RB})
    assert [(w.points, w.bye) for w in played_weeks(stats, "b")] == [(None, False)]


def test_an_opponent_is_only_named_when_the_schedule_settles_it() -> None:
    assert opponent_of(SCHEDULE, "KC") == "BUF"
    assert opponent_of(SCHEDULE, "LV") == "DEN"
    assert opponent_of(SCHEDULE, "NYJ") is None
    # Two games at one time with no place and no line: nobody can say who plays whom.
    vague = {t: Game(None, None, home, KICKOFF) for t, home in
             (("KC", True), ("BUF", False), ("DEN", True), ("LV", False))}  # fmt: skip
    assert opponent_of(vague, "KC") is None


def test_this_week_is_the_lineups_averaged_number(
    league: FakeSleeperAPI, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Issue #1470: the view says the same for this week as Lineup and Waivers do."""

    async def shown(*args: object, **kwargs: object) -> dict[str, LivePlayer]:
        return {"fa": LivePlayer("fa", "fa", Position.WR, "DEN", None, 99.0, 99.0, share=0.5)}

    with _api() as api:
        before = _view(api, "fa")
        monkeypatch.setattr(WaiverService, "shown_numbers", shown)
        after = _view(api, "fa")
        other = _view(api, "q1")
    assert after["ahead"]["weeks"][0]["points"] == 49.5  # what he is counted for
    assert after["ahead"]["weeks"][1:] == before["ahead"]["weeks"][1:]
    assert after["ahead"]["thisWeekSource"] == "average of Sleeper's and ESPN's projections"
    assert (after["restPoints"], after["season"]) == (before["restPoints"], before["season"])
    assert other["ahead"]["thisWeekSource"] == before["ahead"]["thisWeekSource"]


@pytest.mark.parametrize(("switch", "expected"), [("stand_in=off", False), ("", True)])
def test_the_printed_number_follows_the_stand_in_switch(
    league: FakeSleeperAPI, monkeypatch: pytest.MonkeyPatch, switch: str, expected: bool
) -> None:
    """As on Lineup and Waivers: with the switch off the owner gets no stand-in either."""
    asked: list[object] = []

    async def shown(*args: object, **kwargs: object) -> dict[str, LivePlayer]:
        asked.append(kwargs["owner"])
        return {}

    monkeypatch.setattr(WaiverService, "shown_numbers", shown)
    app = create_app(Settings(environment="test", api_requests_per_minute=100_000, features=switch))
    app.state.game_lines = Lines(SCHEDULE)
    with TestClient(app) as api:
        _view(api, "fa")
    assert asked == [expected]


def test_a_defender_on_a_roster_opens_with_who_he_is_and_no_numbers(
    league: FakeSleeperAPI,
) -> None:
    rosters = league.responses[f"/league/{LEAGUE}/rosters"]
    rosters[1]["players"] = ["theirs", "4901"]
    listed = SleeperPlayer("4901", "Dee Fender", Position.LB, "DEN")
    with _api() as api:
        api.app.state.sleeper_players = SimpleNamespace(positions=lambda: {"4901": listed})  # type: ignore[attr-defined]
        view = _view(api, "4901")
        assert view["unrated"] == {"position": "LB", "team": "DEN"}
        assert view["who"] == {"name": "Dee Fender", "position": "LB", "team": "DEN"}
        assert (view["status"], view["owner"]) == ("taken", "The Rivals")
        assert (view["ahead"], view["season"], view["games"]) == (None, None, [])
        assert "unrated" not in _view(api, "fa")
        assert _view(api, "nobody", 404)["detail"] == "This league's numbers don't have him."
        rosters[1]["players"] = ["theirs"]  # dropped: a move's row still names him
    with _api() as api:
        api.app.state.sleeper_players = SimpleNamespace(positions=lambda: {"4901": listed})  # type: ignore[attr-defined]
        view = _view(api, "4901")
        assert view["unrated"] == {"position": "LB", "team": "DEN"}
        assert view["who"] == {"name": "Dee Fender", "position": "LB", "team": "DEN"}
        assert (view["status"], view["owner"]) == ("free", None)


# ----------------------------------------------------------------- after the season (#2496)

AFTER = {"season": "2026", "season_type": "post", "week": 2}
FINISHED = {"period": 17, "finalScoringPeriod": 16}


def _forget_the_read(api: TestClient) -> None:
    """Three weeks on: the read is gone, the finished season's history is kept."""
    [caller] = api.app.state.espn_waivers._by_caller  # type: ignore[attr-defined]
    api.app.state.espn_waivers.drop_league(caller, "42")  # type: ignore[attr-defined]
    weeks = LeagueWeeks({16: {1: 90.0}}, {})
    keep = SEASON_OVER_SECONDS
    store = powerrank.get_store_of(api.app)  # type: ignore[arg-type]
    store.put(caller, "42", 2026, weeks, datetime.now(UTC), keep=keep, final_week=16)


@pytest.mark.parametrize("weeks_later", [False, True])
def test_a_finished_espn_league_keeps_his_games(league: FakeSleeperAPI, weeks_later: bool) -> None:
    with _api() as api:
        api.app.state.advice = SimpleNamespace(players=_Players())  # type: ignore[attr-defined]
        assert api.post(f"{ESPN}/waivers", json=_espn_body(**FINISHED)).status_code == 200
        league.responses["/state/nfl"] = AFTER
        if weeks_later:
            _forget_the_read(api)
        view = _espn_view(api, "8")
        lineup = api.get(f"{ESPN}/lineup")
    assert view["closed"] == season_over_text(16)
    assert (view["status"], view["ahead"]) == (None, None)
    assert view["games"][0]["points"] == 20.0  # the league's two points a catch
    assert "gamesUnread" not in view
    assert lineup.status_code == 409


def test_a_finished_league_whose_games_cant_be_read_says_so(league: FakeSleeperAPI) -> None:
    with _api() as api:
        api.app.state.advice = SimpleNamespace(players=_Players())  # type: ignore[attr-defined]
        assert api.post(f"{ESPN}/waivers", json=_espn_body(**FINISHED)).status_code == 200
        league.responses["/state/nfl"] = AFTER
        unmatched = _espn_view(api, "1")  # no sure match
    assert (unmatched["games"], unmatched["gamesUnread"]) == ([], True)


@pytest.mark.parametrize(
    "state",
    [
        {"season": "2027", "season_type": "regular", "week": 3},  # another season by now
        {"season": "2026", "season_type": "pre", "week": 1},
    ],
)
def test_last_seasons_games_never_stand_for_another_season(
    league: FakeSleeperAPI, state: dict[str, Any]
) -> None:
    with _api() as api:
        api.app.state.advice = SimpleNamespace(players=_Players())  # type: ignore[attr-defined]
        assert api.post(f"{ESPN}/waivers", json=_espn_body(**FINISHED)).status_code == 200
        league.responses["/state/nfl"] = state
        view = _espn_view(api, "8")
    assert view["games"] == []
    assert "gamesUnread" not in view


class _Pairs(Lines):
    async def pairs(self, season: int, week: int) -> list[tuple[str, str, datetime]]:
        return [("KC", "BUF", KICKOFF)]


def test_what_defenses_give_up_is_there_after_the_season(league: FakeSleeperAPI) -> None:
    with _api(_Pairs(SCHEDULE, KICKOFF + timedelta(days=200))) as api:
        assert api.post(f"{ESPN}/waivers", json=_espn_body(**FINISHED)).status_code == 200
        league.responses["/state/nfl"] = AFTER
        first = api.get(f"{ESPN}/allowed")
        _forget_the_read(api)
        later = api.get(f"{ESPN}/allowed")
    assert (first.status_code, later.status_code) == (200, 200), later.text
    assert later.json()["unread"] is False


def test_the_rules_come_back_from_their_copy_and_leave_with_the_account() -> None:
    rules = EspnKeptRules.model_validate(
        {"season": 2026, "scoringItems": [{"statId": 53, "points": 2.0}]}
    )
    app = FastAPI()
    copy = Copy(Kind.RULES, "42", datetime.now(UTC), rules.model_dump_json(by_alias=True).encode())
    asyncio.run(restore_rules(app, "me", copy, 0.0))()
    store = get_espn_store_of(app)
    assert store.rules("me", "42") == rules
    store.drop_league("me", "42")  # the week's read going leaves them
    assert store.rules("me", "42") == rules
    store.forget("me")
    assert store.rules("me", "42") is None


# -------------------------------------------------------------------------- No league


def test_without_a_league_he_has_his_season_and_game_and_nothing_of_a_league(
    league: FakeSleeperAPI,
) -> None:
    with _api() as api:
        _hold_a_list(api)
        body = api.get("/api/v1/players/fa", params={"scoring": "ppr"}).json()
        std = api.get("/api/v1/players/fa", params={"scoring": "std"}).json()
        gone = api.get("/api/v1/players/nobody")
        odd = api.get("/api/v1/players/fa", params={"scoring": "idp"})
    assert (body["status"], body["owner"], body["ahead"], body["closed"]) == (None,) * 4
    assert body["season"]["points"] == 80.0
    assert std["season"]["points"] == 0.0  # no point for a catch
    assert [g["week"] for g in body["games"]] == list(range(1, 11))
    assert (body["matchup"]["opponent"], body["matchup"]["home"]) == ("BUF", True)
    assert gone.status_code == 404
    assert odd.status_code == 422


def test_an_espn_league_can_be_asked_by_sleepers_id(league: FakeSleeperAPI) -> None:
    listed = {"fa": SleeperPlayer("fa", "P fa", Position.RB, "KC", espn_id=10)}
    with _api() as api:
        api.app.state.sleeper_players = SimpleNamespace(  # type: ignore[attr-defined]
            positions=lambda: listed
        )
        known = api.get("/api/v1/espn/leagues/1/players/fa", params={"from": "sleeper"})
        unknown = api.get("/api/v1/espn/leagues/1/players/zz", params={"from": "sleeper"})
    # No ESPN league has been sent: the id is turned first, then the league is missing.
    assert unknown.json()["detail"] == "This league's numbers don't have him."
    assert known.json()["detail"] != unknown.json()["detail"]


def test_an_injury_to_the_body_names_the_part_the_time_out_page_knows() -> None:
    assert part_of("Right Hamstring") == "hamstring"
    assert part_of("Illness") is None


def test_an_espn_player_is_looked_up_by_his_sleeper_id(
    league: FakeSleeperAPI, monkeypatch: pytest.MonkeyPatch
) -> None:
    asked: list[str | None] = []

    async def seen(request: object, key: str | None, **_: object) -> None:
        asked.append(key)

    monkeypatch.setattr("ontheclock.api.player.stands_out", seen)
    with _api() as api:
        api.app.state.advice = SimpleNamespace(players=_Players())  # type: ignore[attr-defined]
        assert api.post(f"{ESPN}/waivers", json=_espn_body()).status_code == 200
        matched = _espn_view(api, "8")
        _espn_view(api, "1")
        _view(api, "fa")
    assert asked == ["fa", None, "fa"]  # no match, no key: no block
    assert "standsOut" not in matched


def test_a_season_not_begun_is_not_asked_for(league: FakeSleeperAPI) -> None:
    """In the off-season the calendar already names the next season: asking for its weeks
    would fail, and take every page's weekly numbers with it for a minute."""
    league.responses["/state/nfl"] = {
        "season": "2026", "season_type": "off", "week": 0, "season_has_scores": False,
    }  # fmt: skip
    with _api() as api:
        _hold_a_list(api)
        body = api.get("/api/v1/players/fa", params={"scoring": "ppr"}).json()
    assert body.get("season") is None
    assert not [str(c.request.url) for c in league.router.calls if "/stats/" in str(c.request.url)]


def test_a_defense_the_week_leaves_out_is_said_to_be_on_its_bye(league: FakeSleeperAPI) -> None:
    def answer(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=[_stat("NYG", "DEF", 0, "NYG")])

    league.router.get(url__regex=STATS).mock(side_effect=answer)
    with _api() as api:  # SCHEDULE has no game of NYG's this week
        view = _view(api, "NYG")
    assert view["ahead"] is None
    assert view["byeWeek"] is not None
    with _api(Lines()) as api:  # no games known at all: nothing is claimed
        assert _view(api, "NYG")["byeWeek"] is None
