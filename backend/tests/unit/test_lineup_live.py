"""The Lineup tab once games have started (docs/LINEUP.md, "During the games")."""

from __future__ import annotations

import json
from dataclasses import replace
from datetime import datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

import numpy as np
import pytest
from scipy import stats

from ontheclock.api.lineup import player_out
from ontheclock.domain.enums import Position, RosterSlot
from ontheclock.domain.nfl import NFL_TEAMS
from ontheclock.lineups.advice import _Planner, _Roster, _upside, advise
from ontheclock.lineups.espn import espn_week
from ontheclock.lineups.league import Knockout, LineupTeam, LineupWeek, Live
from ontheclock.lineups.live import (
    NO_SCHEDULE,
    NO_SCORES,
    STILL_LEFT,
    Remaining,
    live_week,
    share_left,
)
from ontheclock.lineups.odds import Spread, player_spread
from ontheclock.waivers.espn import EspnWaiverSnapshot
from ontheclock.waivers.live import LivePlayer
from ontheclock.waivers.matchup import Game, WeekLines
from tests.conftest import FakeSleeperAPI
from tests.unit.test_lineup_api import AT, _api, _espn, _matchups
from tests.unit.test_trades_api import LEAGUE, ROUTE, league
from tests.unit.test_waiver_espn import LEAGUE as ESPN_LEAGUE

__all__ = ["league"]  # the Sleeper fixture, used by name

ET = ZoneInfo("America/New_York")
THURSDAY = datetime(2026, 11, 5, 20, 15, tzinfo=ET)
SUNDAY_1 = datetime(2026, 11, 8, 13, 0, tzinfo=ET)
SUNDAY_4 = datetime(2026, 11, 8, 16, 25, tzinfo=ET)
SUNDAY_NIGHT = datetime(2026, 11, 8, 20, 20, tzinfo=ET)
MONDAY = datetime(2026, 11, 9, 20, 15, tzinfo=ET)
AFTER = MONDAY + timedelta(hours=5)


def _games(**kickoffs: datetime) -> WeekLines:
    return WeekLines({t: Game(None, None, True, k) for t, k in kickoffs.items()}, THURSDAY)


GAMES = _games(THU=THURSDAY, EAR=SUNDAY_1, LAT=SUNDAY_4, SNF=SUNDAY_NIGHT, MNF=MONDAY)


def _player(pid: str, team: str, points: float, position: Position = Position.WR) -> LivePlayer:
    return LivePlayer(
        player_id=pid, name=pid, position=position, team=team, injury=None,
        this_week=points, per_game=points,
    )  # fmt: skip


def _week(
    players: list[LivePlayer],
    mine: tuple[str, ...],
    theirs: tuple[str, ...],
    *,
    bench: tuple[str, ...] = (),
    scored: dict[str, float] | None = None,
    seats: tuple[RosterSlot, ...] | None = None,
    **extra: Any,
) -> LineupWeek:
    seats = seats or (RosterSlot.WR,) * len(mine)
    return LineupWeek(
        week=9,
        seats=seats,
        players={p.player_id: p for p in players},
        mine=LineupTeam("1", "Mine", (*mine, *bench), mine, in_slot_order=True),
        opponent=LineupTeam("2", "Them", theirs, theirs, in_slot_order=True),
        scored={} if scored is None else scored,
        **extra,
    )


def test_share_of_a_game_left() -> None:
    assert share_left(SUNDAY_1, SUNDAY_1 - timedelta(hours=1)) == 1.0
    assert share_left(SUNDAY_1, SUNDAY_1) == 1.0
    assert share_left(SUNDAY_1, SUNDAY_1 + timedelta(minutes=97.5)) == 0.5
    # A game running long is still being played until four hours after kickoff.
    assert share_left(SUNDAY_1, SUNDAY_1 + timedelta(minutes=196)) == STILL_LEFT
    assert share_left(SUNDAY_1, SUNDAY_1 + timedelta(minutes=239)) == STILL_LEFT
    assert share_left(SUNDAY_1, SUNDAY_1 + timedelta(minutes=240)) == 0.0
    assert share_left(SUNDAY_1, AFTER) == 0.0


def _full_week() -> LineupWeek:
    teams = ["THU", "EAR", "LAT", "SNF", "MNF"]
    players = [_player(f"m{t}", t, 10.0) for t in teams]
    players += [_player(f"o{t}", t, 10.0) for t in teams]
    players += [_player(f"b{t}", t, 12.0) for t in teams]
    return _week(
        players,
        tuple(f"m{t}" for t in teams),
        tuple(f"o{t}" for t in teams),
        bench=tuple(f"b{t}" for t in teams),
        scored={f"m{t}": 11.0 for t in teams} | {f"o{t}": 9.0 for t in teams},
    )


def test_before_the_first_kickoff_the_week_is_untouched() -> None:
    week = _full_week()
    early = live_week(week, GAMES, THURSDAY - timedelta(minutes=1))
    assert early is week
    assert advise(early) == advise(week)


@pytest.mark.parametrize(
    ("now", "started"),
    [
        (THURSDAY, {"THU"}),
        (SUNDAY_4, {"THU", "EAR", "LAT"}),
        (SUNDAY_NIGHT, {"THU", "EAR", "LAT", "SNF"}),
        (MONDAY, {"THU", "EAR", "LAT", "SNF", "MNF"}),
        (AFTER, {"THU", "EAR", "LAT", "SNF", "MNF"}),
    ],
)
def test_started_players_never_move(now: datetime, started: set[str]) -> None:
    advice = advise(live_week(_full_week(), GAMES, now))
    best = [p for _, p in advice.best]
    for index, team in enumerate(["THU", "EAR", "LAT", "SNF", "MNF"]):
        if team in started:
            assert best[index] == f"m{team}"  # he keeps his seat
    swaps = [*advice.changes, *advice.close_calls]
    swaps += [advice.upside.swap] if advice.upside else []
    swaps += [h.fix for h in advice.holes if h.fix]
    for swap in swaps:
        for player in (swap.start, swap.sit, *(p for p, _ in swap.moves)):
            assert player is None or player[1:] not in started


@pytest.mark.parametrize(
    ("mine", "theirs", "odds"), [(12.0, 9.0, 1.0), (9.0, 12.0, 0.0), (10.0, 10.0, 0.5)]
)
def test_after_the_last_game_the_odds_are_settled(mine: float, theirs: float, odds: float) -> None:
    week = _week(
        [_player("a", "MNF", 10.0), _player("z", "THU", 10.0)],
        ("a",),
        ("z",),
        scored={"a": mine, "z": theirs},
    )
    advice = advise(live_week(week, GAMES, AFTER))
    assert (advice.odds_set, advice.odds_best) == (odds, odds)
    board = advice.scoreboard
    assert board is not None
    assert (board.points, board.opponent_points, board.left, board.rough) == (
        mine, theirs, 0, False,
    )  # fmt: skip
    assert advice.points_set == mine


def test_a_game_in_progress_counts_what_is_left_and_is_marked_rough() -> None:
    week = _week(
        [_player("a", "EAR", 12.0), _player("z", "MNF", 10.0)],
        ("a",),
        ("z",),
        scored={"a": 8.0},
    )
    advice = advise(live_week(week, GAMES, SUNDAY_1 + timedelta(minutes=97.5)))
    assert advice.points_set == pytest.approx(8.0 + 6.0)
    assert advice.scoreboard is not None
    assert advice.scoreboard.rough


def _late_swap(trail: float, high: float, steady: float) -> LineupWeek:
    """One seat left: the set quarterback against a tight end with a longer upside."""
    players = [
        _player("done", "THU", 10.0),
        _player("steady", "MNF", steady, Position.QB),
        _player("wild", "MNF", high, Position.TE),
        _player("z", "THU", 10.0),
    ]
    return _week(
        players,
        ("done", "steady"),
        ("z",),
        bench=("wild",),
        seats=(RosterSlot.WR, RosterSlot.SUPER_FLEX),
        scored={"done": 0.0, "z": trail},
    )


def test_trailing_with_one_seat_left_takes_the_better_chance_though_he_projects_lower() -> None:
    week = live_week(_late_swap(trail=24.0, high=9.5, steady=10.0), _flex(), MONDAY)
    advice = advise(week)
    assert advice.upside is not None
    assert (advice.upside.swap.start, advice.upside.swap.sit) == ("wild", "steady")
    assert advice.upside.kind == "more upside"
    assert advice.upside.swap.odds is not None
    assert advice.upside.swap.odds >= 0.005


def test_nothing_is_suggested_when_the_chances_are_too_close() -> None:
    # So far behind that neither can catch up.
    week = live_week(_late_swap(trail=200.0, high=9.5, steady=10.0), _flex(), MONDAY)
    advice = advise(week)
    assert advice.upside is None
    assert advice.changes == ()


def test_more_projected_points_that_lower_the_chance_are_not_a_change() -> None:
    week = _late_swap(trail=24.0, high=9.5, steady=10.0)
    swapped = LineupTeam("1", "Mine", week.mine.active, ("done", "wild"), in_slot_order=True)
    live = live_week(LineupWeek(**{**week.__dict__, "mine": swapped}), _flex(), MONDAY)
    advice = advise(live)
    assert advice.changes == ()
    assert [p for _, p in advice.best] == ["done", "wild"]


def _flex() -> WeekLines:
    return _games(THU=THURSDAY, MNF=MONDAY + timedelta(minutes=1))


def test_the_same_input_gives_the_same_answer() -> None:
    week = live_week(_late_swap(24.0, 9.5, 10.0), _flex(), MONDAY)
    assert advise(week) == advise(week)


def test_no_schedule_keeps_the_plain_answer_and_says_so() -> None:
    week = _full_week()
    plain, told = advise(week), advise(live_week(week, None, MONDAY))
    assert told.notes == (NO_SCHEDULE,)
    assert (told.odds_best, told.best, told.changes) == (plain.odds_best, plain.best, plain.changes)
    assert told.scoreboard is None


def test_missing_scores_lock_but_are_not_counted() -> None:
    week = _full_week()
    unsent = LineupWeek(**{**week.__dict__, "scored": None})
    advice = advise(live_week(unsent, GAMES, SUNDAY_4))
    assert NO_SCORES in advice.notes
    assert advice.scoreboard is None
    assert advice.points_set == pytest.approx(50.0)
    assert [p for _, p in advice.best][:3] == ["mTHU", "mEAR", "mLAT"]


def test_an_espn_read_from_before_a_kickoff_needs_no_scores() -> None:
    week = _full_week()
    stale = LineupWeek(**{**week.__dict__, "scored": None, "scored_at": THURSDAY - timedelta(1)})
    advice = advise(live_week(stale, GAMES, SUNDAY_4))
    assert NO_SCORES not in advice.notes
    assert advice.points_set == pytest.approx(50.0)
    assert advice.best[0] == ("WR", "mTHU")


def test_a_guillotine_week_counts_real_scores() -> None:
    week = _full_week()
    rival = week.opponent
    assert rival is not None
    knockout = LineupWeek(**{**week.__dict__, "opponent": None, "knockout": Knockout((rival,))})
    advice = advise(live_week(knockout, GAMES, AFTER))
    assert advice.survive is not None
    assert advice.survive.chance_set == pytest.approx(1.0)
    assert advice.scoreboard is not None
    assert advice.scoreboard.opponent_points is None


# ------------------------------------------------------------------------- the routes


class _Lines:
    def __init__(self, games: WeekLines, now: datetime) -> None:
        self._games, self._now = games, now

    def now(self) -> datetime:
        return self._now

    async def week(self, season: int, week: int) -> WeekLines:
        return self._games

    async def byes(self, season: int) -> dict[str, int] | None:
        return None


def test_the_sleeper_route_shows_the_score_and_the_locks(league: FakeSleeperAPI) -> None:
    teams = {t: THURSDAY for t in ("KC", "BUF", "SF", "DAL", "PHI", "MIA")}
    matchups = _matchups(["q1", "r1", "w1", "0"], ["q2", "r2", "w2", "0"])
    matchups[0]["players_points"] = {"q1": 21.5, "r1": 3.0, "w1": 7.0}
    matchups[1]["players_points"] = {"q2": 10.0, "r2": 1.0, "w2": "?"}
    league.responses[f"/league/{LEAGUE}/matchups/9"] = matchups
    with _api() as api:
        api.app.state.game_lines = _Lines(_games(**teams), AFTER)  # type: ignore[attr-defined]
        response = api.get(f"{ROUTE}/lineup", params={"user": "me_user"})
    assert response.status_code == 200, response.text
    body = response.json()
    locked = [s["player"] for s in body["best"] if s["player"] and s["player"].get("locked")]
    assert locked, body
    for player in locked:
        assert player["projected"] == player["low"] == player["high"] == player["scored"]
    assert body["live"]["points"] == pytest.approx(31.5)
    # What was expected of him before his game stays, though the game is over.
    for player in locked:
        assert player["before"] > 0
    unplayed = [s["player"] for s in body["best"] if s["player"] and "scored" not in s["player"]]
    assert all("before" not in player for player in unplayed)


def test_the_figure_from_before_the_game_is_left_out_until_it_counts() -> None:
    week = _week([_player("a", "EAR", 12.3), _player("z", "MNF", 10.0)], ("a",), ("z",),
                 scored={"a": 8.0})  # fmt: skip
    early = player_out(week, "a")
    assert early is not None
    assert "before" not in early.model_dump()
    half = player_out(live_week(week, GAMES, SUNDAY_1 + timedelta(minutes=97.5)), "a")
    assert half is not None
    assert half.before == 12.3
    assert half.projected == pytest.approx(8.0 + 6.15, abs=0.1)


def test_an_espn_read_with_scores_is_counted() -> None:
    raw = _espn(actuals=True)
    mine = next(t for t in raw["teams"] if t["id"] == raw["teamId"])
    first = mine["starters"][0]
    for player in raw["players"]:
        if player["id"] == first:
            player["actual"] = 17.5
    raw["lineup"] = [{"playerId": first, "slotId": 0, "locked": True}]
    week = espn_week(EspnWaiverSnapshot.model_validate(raw), AT)
    assert week.scored is not None
    assert week.scored[str(first)] == 17.5
    assert week.locked == {str(first)}
    assert week.mine.in_slot_order
    assert week.mine.starters is not None
    assert len(week.mine.starters) == len(week.seats)
    older = espn_week(EspnWaiverSnapshot.model_validate(_espn()), AT)
    assert older.scored is None
    route = f"/api/v1/espn/leagues/{ESPN_LEAGUE}"
    with _api() as api:
        assert api.post(f"{route}/waivers", content=json.dumps(raw)).status_code == 200
        assert api.get(f"{route}/lineup").status_code == 200


@pytest.mark.parametrize("missing", [0, 1])
def test_a_sleeper_matchup_without_player_points_has_no_scores(
    league: FakeSleeperAPI, missing: int
) -> None:
    teams = {t: THURSDAY for t in ("KC", "BUF", "SF", "DAL", "PHI", "MIA")}
    matchups = _matchups(["q1", "r1", "w1", "0"], ["q2", "r2", "w2", "0"])
    matchups[1 - missing]["players_points"] = {"q1": 21.5}
    league.responses[f"/league/{LEAGUE}/matchups/9"] = matchups
    with _api() as api:
        api.app.state.game_lines = _Lines(_games(**teams), AFTER)  # type: ignore[attr-defined]
        response = api.get(f"{ROUTE}/lineup", params={"user": "me_user"})
    assert response.status_code == 200, response.text
    body = response.json()
    assert NO_SCORES in body["notes"]
    assert "live" not in body


def test_a_game_running_long_is_not_settled() -> None:
    week = _week(
        [_player("a", "EAR", 12.0), _player("z", "THU", 10.0)],
        ("a",),
        ("z",),
        scored={"a": 9.5, "z": 10.0},
    )
    advice = advise(live_week(week, GAMES, SUNDAY_1 + timedelta(minutes=196)))
    assert advice.odds_set is not None
    assert 0.0 < advice.odds_set < 1.0
    assert advice.scoreboard is not None
    assert (advice.scoreboard.left, advice.scoreboard.rough) == (1, True)


@pytest.mark.parametrize("position", [Position.WR, Position.RB, Position.QB])
@pytest.mark.parametrize("trail", [5.0, 10.0, 15.0])
def test_identical_players_are_never_suggested(position: Position, trail: float) -> None:
    for n in range(40):
        ids = [f"p{n}-{i}" for i in range(4)]
        players = [_player(p, "MNF", 9.0, position) for p in ids]
        players.append(_player("z", "THU", 10.0))
        week = _week(
            players,
            (ids[0],),
            ("z",),
            bench=tuple(ids[1:]),
            seats=(RosterSlot.SUPER_FLEX,),
            scored={"z": trail},
        )
        advice = advise(live_week(week, _flex(), MONDAY))
        assert advice.upside is None
        assert advice.changes == ()
        assert {c.odds for c in advice.close_calls} == {0.0}


@pytest.mark.parametrize(
    ("position", "exact"),
    [
        (Position.TE, float(stats.gamma.sf(14.0, 9.0**2 / 40.5, scale=40.5 / 9.0))),
        (Position.QB, float(stats.norm.sf(14.0, 9.0, 55.4**0.5))),
    ],
)
def test_one_player_left_matches_his_own_curve(position: Position, exact: float) -> None:
    players = [_player("a", "MNF", 9.0, position), _player("z", "THU", 10.0)]
    week = _week(players, ("a",), ("z",), seats=(RosterSlot.SUPER_FLEX,), scored={"z": 14.0})
    advice = advise(live_week(week, _flex(), MONDAY))
    assert advice.odds_set == pytest.approx(exact, abs=5e-4)


def test_two_sides_left_match_many_draws() -> None:
    left = Spread(12.0, 50.0)
    other = Spread(10.0, 45.0)
    exact = Remaining().chance([(Position.WR, left)], [(Position.WR, other)], -3.0)
    rng = np.random.default_rng(1)
    mine = rng.gamma(12.0**2 / 50.0, 50.0 / 12.0, 4_000_000)
    theirs = rng.gamma(10.0**2 / 45.0, 45.0 / 10.0, 4_000_000)
    assert exact == pytest.approx(float((mine - 3.0 > theirs).mean()), abs=1e-3)


@pytest.mark.parametrize("guillotine", [False, True])
def test_an_unsent_lineup_gives_no_odds_once_games_start(guillotine: bool) -> None:
    week = _full_week()
    rival = week.opponent
    assert rival is not None
    unsent = LineupTeam(rival.team_id, rival.label, rival.active, None)
    change: dict[str, Any] = (
        {"opponent": None, "knockout": Knockout((unsent,))} if guillotine else {"opponent": unsent}
    )
    changed = LineupWeek(**{**week.__dict__, **change})
    advice = advise(live_week(changed, GAMES, AFTER))
    assert (advice.odds_set, advice.odds_best, advice.survive) == (None, None, None)
    assert any("wasn't sent, so there are no odds" in note for note in advice.notes)
    # Before the games their best lineup is still assumed.
    before = advise(live_week(changed, GAMES, THURSDAY - timedelta(hours=1)))
    assert (before.odds_set is None) is guillotine


def test_a_game_in_progress_has_that_share_of_its_variance() -> None:
    players = [_player("a", "EAR", 12.0, Position.TE), _player("z", "THU", 10.0)]
    week = _week(players, ("a",), ("z",), scored={"a": 3.0, "z": 12.0})
    advice = advise(live_week(week, GAMES, SUNDAY_1 + timedelta(minutes=97.5)))
    # Half the game left: mean 6 and half of 4.5 x 12 of variance, 9 points to make up.
    exact = float(stats.gamma.sf(9.0, 6.0**2 / 27.0, scale=27.0 / 6.0))
    assert advice.odds_set == pytest.approx(exact, abs=5e-4)


def test_a_player_the_platform_locked_cannot_move() -> None:
    players = [_player("a", "MNF", 8.0), _player("b", "MNF", 12.0), _player("z", "MNF", 9.0)]
    week = _week(players, ("a",), ("z",), bench=("b",), locked=frozenset({"a"}))
    assert [s.start for s in advise(week).changes] == ["b"]
    advice = advise(live_week(week, GAMES, THURSDAY - timedelta(hours=1)))
    assert advice.changes == ()
    assert advice.best == (("WR", "a"),)


def test_ahead_the_late_swap_is_called_safer() -> None:
    advice = advise(live_week(_late_swap(trail=4.0, high=9.8, steady=10.0), _flex(), MONDAY))
    assert advice.upside is not None
    assert advice.upside.swap.start == "wild"
    assert advice.upside.kind == "safer"


@pytest.mark.parametrize(("scores", "kind"), [(False, "safer"), (True, "more upside")])
def test_without_scores_the_wording_goes_by_variance(scores: bool, kind: str) -> None:
    players = {p.player_id: p for p in (_player("sit", "MNF", 10.0), _player("in", "MNF", 8.0))}
    week = _week(list(players.values()), ("sit",), ("sit",), live=Live(frozenset(), scores=scores))
    planner = _Planner(_Roster(week), ["sit"], lambda lineup: 0.4 if "in" in lineup else 0.3)
    upside = _upside(planner, [("in", "sit")], {"sit"})
    assert upside is not None
    assert upside.kind == kind


def test_another_teams_games_dont_hide_an_unsent_lineup_that_hasnt_started() -> None:
    players = [_player("a", "THU", 10.0), _player("z", "MNF", 10.0)]
    week = _week(players, ("a",), ("z",), scored={"a": 8.0})
    assert week.opponent is not None
    unsent = LineupTeam("2", "Them", ("z",), None)
    changed = LineupWeek(**{**week.__dict__, "opponent": unsent})
    advice = advise(live_week(changed, GAMES, SUNDAY_1))
    assert advice.odds_set is not None


def test_an_espn_starter_in_a_slot_the_league_doesnt_list_is_kept() -> None:
    raw = _espn()
    mine = next(t for t in raw["teams"] if t["id"] == raw["teamId"])
    first = mine["starters"][0]
    raw["lineup"] = [{"playerId": first, "slotId": 6, "locked": False}]
    week = espn_week(EspnWaiverSnapshot.model_validate(raw), AT)
    assert week.mine.starters == (str(first),)


def _stale(scored_at: datetime, now: datetime) -> Any:
    players = [
        _player("a", "THU", 10.0),
        _player("b", "EAR", 10.0),
        _player("c", "SNF", 10.0),
        _player("x", "LAT", 10.0),
        _player("y", "MNF", 10.0),
        _player("z", "SNF", 10.0),
    ]
    week = _week(players, ("a", "b", "c"), ("x", "y", "z"), scored={"a": 20.0, "b": 5.0})
    week = replace(week, scored_at=scored_at)
    return advise(live_week(week, GAMES, now))


def test_a_visit_before_every_game_counts_no_scores_and_says_so() -> None:
    board = _stale(THURSDAY - timedelta(hours=14), SUNDAY_1 + timedelta(hours=1)).scoreboard
    assert board is not None
    assert board.unscored
    assert not board.known
    assert board.as_of == THURSDAY - timedelta(hours=14)
    # By the clock an hour after Sunday's 1 PM kickoff: Thursday's game is over, that
    # one is still on, and the rest are to come. Mine: b (on), c. Theirs: x, y, z.
    assert (board.left, board.opponent_left) == (2, 3)
    # The names are the players the two counts count.
    assert (board.left_ids, board.opponent_left_ids) == (("b", "c"), ("x", "y", "z"))


def test_between_two_kickoffs() -> None:
    visit = THURSDAY + timedelta(hours=4)  # after Thursday's game, before Sunday's
    board = _stale(visit, SUNDAY_1 + timedelta(hours=1)).scoreboard
    assert board is not None
    assert board.unscored
    assert board.known  # Thursday's score is real
    assert board.points == 20.0
    assert board.as_of == visit


def test_during_a_game_the_players_left_follow_the_clock() -> None:
    board = _stale(THURSDAY - timedelta(hours=14), SUNDAY_1 + timedelta(minutes=30)).scoreboard
    assert board is not None
    assert board.unscored
    assert board.left == 2  # EAR's game is still on, SNF's not begun, THU's is over


def test_a_visit_after_the_last_kickoff_so_far_is_as_before() -> None:
    visit = SUNDAY_1 + timedelta(minutes=45)
    board = _stale(visit, SUNDAY_1 + timedelta(minutes=50)).scoreboard
    assert board is not None
    assert not board.unscored
    assert board.known
    assert board.as_of is None


def test_a_sleeper_week_has_no_visit_to_be_older_than() -> None:
    players = [_player("a", "THU", 10.0), _player("x", "EAR", 10.0)]
    week = _week(players, ("a",), ("x",), scored={"a": 20.0, "x": 5.0})
    board = advise(live_week(week, GAMES, SUNDAY_1 + timedelta(hours=1))).scoreboard
    assert board is not None
    assert not board.unscored
    assert board.known


def test_a_visit_during_the_last_game_is_old_once_it_has_ended() -> None:
    """Reviewer M1: the scores stop mid-game, so no margin and no "0 left" beside them."""
    board = _stale(SUNDAY_1 + timedelta(hours=1), SUNDAY_1 + timedelta(hours=6)).scoreboard
    assert board is not None
    assert board.ended
    assert board.as_of == SUNDAY_1 + timedelta(hours=1)
    assert board.known
    quiet = _stale(SUNDAY_1 + timedelta(hours=1), SUNDAY_1 + timedelta(hours=2)).scoreboard
    assert quiet is not None
    assert not quiet.ended  # the game is still on


def test_a_visit_at_the_exact_kickoff_second_is_old_too() -> None:
    board = _stale(SUNDAY_1, SUNDAY_1 + timedelta(minutes=30)).scoreboard
    assert board is not None
    assert board.unscored


def test_a_bench_player_whose_game_began_after_the_visit_brings_up_no_note() -> None:
    players = [_player("a", "THU", 10.0), _player("x", "THU", 10.0), _player("bn", "EAR", 5.0)]
    week = _week(players, ("a",), ("x",), bench=("bn",), scored={"a": 20.0, "x": 5.0})
    week = replace(week, scored_at=THURSDAY + timedelta(hours=1))
    board = advise(live_week(week, GAMES, SUNDAY_1 + timedelta(hours=1))).scoreboard
    assert board is not None
    assert not board.unscored


def test_known_looks_at_both_sides_starters_and_not_the_bench() -> None:
    players = [_player("a", "SNF", 10.0), _player("x", "THU", 10.0), _player("bn", "THU", 5.0)]
    week = _week(players, ("a",), ("x",), bench=("bn",), scored={"x": 5.0, "bn": 3.0})
    week = replace(week, scored_at=THURSDAY + timedelta(hours=1))
    board = advise(live_week(week, GAMES, SUNDAY_1 + timedelta(hours=1))).scoreboard
    assert board is not None
    assert board.known  # the opponent's starter has a real score
    assert board.points == 0.0
    only_bench = _week(players, ("a",), ("a",), bench=("bn",), scored={"bn": 3.0})
    only_bench = replace(only_bench, scored_at=THURSDAY + timedelta(hours=1))
    board = advise(live_week(only_bench, GAMES, SUNDAY_1 + timedelta(hours=1))).scoreboard
    assert board is not None
    assert not board.known


def test_the_api_passes_on_the_old_visit_fields() -> None:
    from ontheclock.api.lineup import lineup_out

    week = replace(
        _week(
            [_player("a", "THU", 10.0), _player("x", "EAR", 10.0)],
            ("a",),
            ("x",),
            scored={"a": 20.0},
        ),
        scored_at=THURSDAY + timedelta(hours=1),
    )
    out = lineup_out(live_week(week, GAMES, SUNDAY_1 + timedelta(hours=1)))
    assert out.live is not None
    assert out.live.unscored
    assert out.live.known
    assert out.live.as_of == THURSDAY + timedelta(hours=1)
    ended = lineup_out(
        live_week(
            replace(week, scored_at=SUNDAY_1 + timedelta(hours=1)),
            GAMES,
            SUNDAY_1 + timedelta(hours=6),
        )
    )
    assert ended.live is not None
    assert ended.live.ended


def test_a_visit_during_the_last_game_keeps_its_time_with_nothing_begun_after_it() -> None:
    players = [_player("a", "THU", 10.0), _player("x", "THU", 10.0)]
    week = _week(players, ("a",), ("x",), scored={"a": 12.0, "x": 9.0})
    visit = THURSDAY + timedelta(hours=1)
    week = replace(week, scored_at=visit)
    board = advise(live_week(week, GAMES, THURSDAY + timedelta(hours=6))).scoreboard
    assert board is not None
    assert board.ended
    assert not board.unscored
    assert board.as_of == visit


def test_a_bench_player_whose_game_ended_since_the_visit_brings_up_no_note() -> None:
    players = [_player("a", "SNF", 10.0), _player("x", "MNF", 10.0), _player("bn", "THU", 5.0)]
    week = _week(players, ("a",), ("x",), bench=("bn",), scored={"bn": 3.0})
    week = replace(week, scored_at=THURSDAY + timedelta(hours=1))
    board = advise(live_week(week, GAMES, SUNDAY_1 + timedelta(hours=6))).scoreboard
    assert board is not None
    assert not board.ended
    assert not board.unscored


def test_the_api_says_when_no_score_is_known() -> None:
    from ontheclock.api.lineup import lineup_out

    week = replace(
        _week([_player("a", "THU", 10.0), _player("x", "EAR", 10.0)], ("a",), ("x",)),
        scored_at=THURSDAY - timedelta(hours=3),
    )
    out = lineup_out(live_week(week, GAMES, SUNDAY_1 + timedelta(hours=1)))
    assert out.live is not None
    assert out.live.unscored
    assert not out.live.known


def test_the_page_says_so_when_only_the_opponents_games_have_started() -> None:
    mine, theirs = _player("mine", "MNF", 10.0), _player("theirs", "THU", 10.0)
    week = _week([mine, theirs], ("mine",), ("theirs",))
    unsent = LineupWeek(**{**week.__dict__, "scored": None})
    advice = advise(live_week(unsent, GAMES, THURSDAY + timedelta(hours=1)))
    assert NO_SCORES in advice.notes  # their starter has played, and no scores are in


def test_the_page_says_so_when_only_a_guillotine_rivals_games_have_started() -> None:
    mine, theirs = _player("mine", "MNF", 10.0), _player("theirs", "THU", 10.0)
    week = _week([mine, theirs], ("mine",), ("theirs",))
    rival = week.opponent
    assert rival is not None
    knockout = LineupWeek(
        **{**week.__dict__, "opponent": None, "knockout": Knockout((rival,)), "scored": None}
    )
    advice = advise(live_week(knockout, GAMES, THURSDAY + timedelta(hours=1)))
    assert NO_SCORES in advice.notes


def test_an_hour_old_espn_score_counts_the_game_left_at_the_read() -> None:
    raw = _espn(actuals=True)
    week = espn_week(EspnWaiverSnapshot.model_validate(raw), AT)
    kickoff = AT - timedelta(minutes=30)
    games = WeekLines({t: Game(None, None, True, kickoff) for t in NFL_TEAMS}, kickoff)
    live = live_week(week, games, AT + timedelta(hours=1)).live
    assert live is not None
    assert live.share  # the starters' games have started
    # The score is as old as the read: 30 minutes into the game, not 90.
    assert set(live.share.values()) == {share_left(kickoff, AT)}
    assert share_left(kickoff, AT) > share_left(kickoff, AT + timedelta(hours=1))


def test_a_level_game_reads_the_same_from_both_sides() -> None:
    """One side has a little left and the other nothing: the two chances add up to one
    (issue #2177)."""
    left = [(Position.RB, player_spread(Position.RB, 1.0))]
    mine = Remaining().chance(left, [], 0.0)
    theirs = Remaining().chance([], left, 0.0)
    assert mine + theirs == pytest.approx(1.0, abs=1e-9)
    assert 0.5 < mine < 1.0


def test_a_postponed_game_is_not_over() -> None:
    """PIT at TEN, week 4 of 2020: called off, and still on the schedule at its old time."""
    off = WeekLines({**GAMES.games, "EAR": replace(GAMES.games["EAR"], postponed=True)}, THURSDAY)
    week = _week([_player("a", "EAR", 10), _player("b", "THU", 10)], ("a",), ("b",), scored={})
    live = live_week(week, off, AFTER).live
    assert live is not None
    assert (live.finished, live.pending) == (frozenset({"b"}), frozenset({"a"}))
    assert "a" not in live.started
