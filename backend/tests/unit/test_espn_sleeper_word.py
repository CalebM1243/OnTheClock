"""A Sleeper read from after the inactive lists settles an ESPN Questionable player when
the last ESPN visit was before them (issue #759). One made-up league: my only receiver
(player 1) is Questionable at 14.0 on ESPN, a healthy 12.0 one (player 2) is on the
bench. The visit was 20 hours before kickoff, the alert goes out 45 minutes before it."""

from __future__ import annotations

import asyncio
import json
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient

from ontheclock.adapters.espn.mapping import PRO_TEAMS, nfl_team
from ontheclock.adapters.espn.players import SleeperIndex
from ontheclock.adapters.sleeper.projections import SleeperStatRow
from ontheclock.api import waivers as api_waivers
from ontheclock.api.waivers import _from_sleeper, espn_alert_week, get_espn_store_of
from ontheclock.config import Settings
from ontheclock.league_copies import Copy, Kind
from ontheclock.lineups.advice import advise
from ontheclock.lineups.espn import espn_week
from ontheclock.main import create_app
from ontheclock.trades.store import get_trade_store_of
from ontheclock.waivers.espn import EspnWaiverSnapshot
from ontheclock.waivers.espn_news import News
from ontheclock.waivers.live import INACTIVES_OUT
from ontheclock.waivers.matchup import Game, WeekLines

KICKOFF = datetime(2026, 12, 27, 18, 0, tzinfo=UTC)  # 12:00 PM Central
VISIT = KICKOFF - timedelta(hours=20)
ALERT = KICKOFF - timedelta(minutes=45)
TEAMS = [t for t in map(nfl_team, PRO_TEAMS) if t]
ROUTE = "/api/v1/espn/leagues/11111111"


def _player(pid: int, projected: float, status: str = "ACTIVE", team: int = 1) -> dict[str, Any]:
    return {
        "id": pid,
        "fullName": f"Player {pid}",
        "defaultPositionId": 3,
        "proTeamId": team,
        "injuryStatus": status,
        "projected": projected,
        "seasonProjected": 48.0,
        "seasonPerGame": 12.0,
    }


def _raw(**change: Any) -> dict[str, Any]:
    raw: dict[str, Any] = {
        "season": 2026,
        "period": 15,
        "teamId": 1,
        "lineupSlotCounts": {"4": 1, "20": 2},
        "regularWeeks": 14,
        "playoffTeams": 2,
        "finalScoringPeriod": 17,
        "opponentTeamId": 2,
        "teams": [
            {"id": 1, "players": [1, 2], "starters": [1]},
            {"id": 2, "players": [3], "starters": [3]},
        ],
        "players": [_player(1, 14.0, "QUESTIONABLE"), _player(2, 12.0), _player(3, 10.0)],
    }
    return raw | change


def _snapshot(**change: Any) -> EspnWaiverSnapshot:
    return EspnWaiverSnapshot.model_validate(_raw(**change))


def _games(kickoff: datetime = KICKOFF, **teams: datetime) -> WeekLines:
    return WeekLines({t: Game(None, None, True, teams.get(t, kickoff)) for t in TEAMS}, kickoff)


def _index(*ids: int) -> SleeperIndex:
    return SleeperIndex.from_payload(
        {
            f"s{i}": {
                "first_name": "Player",
                "last_name": str(i),
                "position": "WR",
                "team": nfl_team(1),
                "espn_id": i,
            }
            for i in ids
        }
    )


def _entry(i: int, team: str | None) -> dict[str, Any]:
    return {
        "first_name": "Player",
        "last_name": str(i),
        "position": "WR",
        "team": team,
        "espn_id": i,
    }


def _row(pid: str, number: float | None, tag: str | None, *, stamp: datetime = VISIT) -> Any:
    return SleeperStatRow.model_validate(
        {
            "player_id": pid,
            "week": 15,
            "stats": {} if number is None else {"pts_std": number},
            "player": {
                "injury_status": tag,
                "news_updated": int((stamp - timedelta(days=1)).timestamp() * 1000),
            },
        }
    )


def _news(
    number: float | None = 14.0,
    tag: str | None = "Questionable",
    *,
    read: datetime = ALERT,
    row: bool = True,
    index: bool = True,
) -> News:
    rows = {"s1": _row("s1", number, tag)} if row else {}
    return News(False, rows, read, _index(1, 2) if index else _index(2))


def _app(average: bool = True) -> Any:
    app = create_app(
        Settings(
            environment="test",
            api_requests_per_minute=100_000,
            espn_injury_news=True,
            espn_projection_average=average,
        )
    )
    return app


def _week(news: News | None, games: WeekLines | None = None, **change: Any) -> Any:
    snapshot = _snapshot(**change)
    sleeper = _from_sleeper(_app(), snapshot, news, VISIT)
    week = espn_week(snapshot, VISIT, sleeper.statuses, {}, games or _games(), sleeper.points)
    return week


def _counted(week: Any, pid: str = "1") -> float:
    return float(week.players[pid].counted)


def test_he_plays_and_is_not_marked_down() -> None:
    week = _week(_news(14.0, "Questionable"))
    assert _counted(week) == 14.0
    assert week.players["1"].plays == 1.0
    assert advise(week).changes == ()
    assert advise(week).holes == ()
    assert advise(week).best[0][1] == "1"


def test_he_is_scratched_but_his_tag_has_not_moved() -> None:
    week = _week(_news(0.0, "Questionable"))
    assert _counted(week) == 0.0
    assert week.players["1"].status == "out"
    advice = advise(week)
    assert advice.changes == ()
    [hole] = advice.holes
    assert (hole.player, hole.fix.start, hole.reason) == ("1", "2", "Out")  # type: ignore[union-attr]
    assert advice.best[0][1] == "2"


def test_a_missing_number_on_a_row_is_a_scratch_too() -> None:
    week = _week(_news(None, "Questionable"))
    assert _counted(week) == 0.0
    assert week.players["1"].status == "out"


def test_his_tag_already_out_is_counted_0() -> None:
    week = _week(_news(0.0, "Out"))
    assert _counted(week) == 0.0


def test_the_old_answer_before_the_inactives() -> None:
    week = _week(_news(14.0, "Questionable", read=KICKOFF - INACTIVES_OUT - timedelta(minutes=1)))
    assert _counted(week) == pytest.approx(8.82)
    assert [(c.start, c.sit) for c in advise(week).changes] == [("2", "1")]


def test_the_edge_of_the_inactives() -> None:
    early = _week(_news(read=KICKOFF - timedelta(minutes=91)))
    late = _week(_news(read=KICKOFF - timedelta(minutes=89)))
    assert _counted(early) == pytest.approx(8.82)
    assert _counted(late) == 14.0


def test_the_boundaries_are_exact() -> None:
    at_90 = _week(_news(read=KICKOFF - INACTIVES_OUT))
    at_kickoff = _week(_news(read=KICKOFF))
    assert _counted(at_90) == 14.0  # exactly 90 minutes before kickoff settles it
    assert _counted(at_kickoff) == 14.0  # nor does his game starting: the number stays (#893)


def test_an_early_read_with_no_number_leaves_him_alone() -> None:
    week = _week(_news(None, "Questionable", read=KICKOFF - timedelta(hours=3)))
    assert _counted(week) == pytest.approx(8.82)
    assert week.players["1"].status == "questionable"


def test_a_league_read_newer_than_sleepers_keeps_the_newer_time() -> None:
    snapshot = _snapshot()
    visit = KICKOFF - timedelta(minutes=30)  # after the inactives, after Sleeper's read
    sleeper = _from_sleeper(
        _app(), snapshot, _news(14.0, read=KICKOFF - timedelta(minutes=80)), visit
    )
    week = espn_week(snapshot, visit, sleeper.statuses, {}, _games(), sleeper.points)
    assert _counted(week) == 14.0


def test_only_the_player_whose_game_is_near_is_settled() -> None:
    # 12:15 PM Central: the 1 PM game is 45 minutes away, the 4 PM game is not.
    now = KICKOFF + timedelta(minutes=15)
    one = KICKOFF + timedelta(hours=1)
    four = KICKOFF + timedelta(hours=4)
    raw = _raw(
        players=[
            _player(1, 14.0, "QUESTIONABLE", team=1),
            _player(2, 12.0),
            _player(3, 10.0, "QUESTIONABLE", team=2),
        ],
        teams=[
            {"id": 1, "players": [1, 2, 3], "starters": [1]},
            {"id": 2, "players": [], "starters": []},
        ],
    )
    teams = [nfl_team(1), nfl_team(2)]
    games = _games(KICKOFF, **{str(teams[0]): one, str(teams[1]): four})
    index = SleeperIndex.from_payload(
        {
            "s1": {
                "first_name": "Player",
                "last_name": "1",
                "position": "WR",
                "team": teams[0],
                "espn_id": 1,
            },
            "s3": {
                "first_name": "Player",
                "last_name": "3",
                "position": "WR",
                "team": teams[1],
                "espn_id": 3,
            },
        }
    )
    news = News(
        False,
        {"s1": _row("s1", 14.0, "Questionable"), "s3": _row("s3", 10.0, "Questionable")},
        now,
        index,
    )
    snapshot = EspnWaiverSnapshot.model_validate(raw)
    sleeper = _from_sleeper(_app(), snapshot, news, VISIT)
    week = espn_week(snapshot, VISIT, sleeper.statuses, {}, games, sleeper.points)
    assert _counted(week, "1") == 14.0
    assert _counted(week, "3") == pytest.approx(6.3)


@pytest.mark.parametrize(
    "news",
    [
        _news(index=False),  # no sure match
        _news(row=False),  # no row at all
        None,  # Sleeper down
    ],
    ids=["no-match", "no-row", "down"],
)
def test_without_a_sure_word_nothing_changes(news: News | None) -> None:
    assert _counted(_week(news)) == pytest.approx(8.82)


def test_an_unknown_kickoff_changes_nothing() -> None:
    snapshot = _snapshot()
    sleeper = _from_sleeper(_app(), snapshot, _news(), VISIT)
    week = espn_week(snapshot, VISIT, sleeper.statuses, {}, None, sleeper.points)
    assert _counted(week) == pytest.approx(8.82)


def test_it_works_with_the_average_off() -> None:
    snapshot = _snapshot()
    sleeper = _from_sleeper(_app(average=False), snapshot, _news(0.0), VISIT)
    assert sleeper.points == {}
    week = espn_week(snapshot, VISIT, sleeper.statuses, {}, _games(), sleeper.points)
    assert _counted(week) == 0.0


def test_a_fresh_visit_is_as_before() -> None:
    snapshot = _snapshot()
    visit = KICKOFF - timedelta(minutes=60)
    sleeper = _from_sleeper(_app(), snapshot, _news(14.0), visit)
    week = espn_week(snapshot, visit, sleeper.statuses, {}, _games(), sleeper.points)
    alone = espn_week(snapshot, visit, games=_games())
    assert _counted(week) == _counted(alone) == 14.0  # ESPN's own, read after the inactives


def test_a_healthy_or_doubtful_player_is_not_touched() -> None:
    news = News(False, {"s2": _row("s2", 0.0, None)}, ALERT, _index(1, 2))
    assert _counted(_week(news), "2") == 12.0


class Lines:
    def __init__(self, clock: datetime) -> None:
        self.clock = clock

    def now(self) -> datetime:
        return self.clock

    async def week(self, season: int, week: int) -> WeekLines | None:
        return _games()

    async def byes(self, season: int) -> dict[str, int]:
        return {}


def test_the_alert_loop_reads_it_45_minutes_before_kickoff() -> None:
    app = _app()
    app.state.game_lines = Lines(ALERT)
    week, _ = asyncio.run(espn_alert_week(app, _snapshot(), VISIT, _news(0.0)))
    assert week.players["1"].counted == 0.0
    assert [h.player for h in advise(week).holes] == ["1"]
    week, _ = asyncio.run(espn_alert_week(app, _snapshot(), VISIT, _news(14.0)))
    assert (advise(week).changes, advise(week).holes) == ((), ())
    assert advise(week).best[0][1] == "1"


class Service:
    """The server's read of Sleeper, as a test sets it."""

    def __init__(self, news: News) -> None:
        self.news = news

    async def read(self, season: int, week: int, max_age: float) -> News:
        return self.news

    async def week_now(self, season: int) -> int | None:
        return None


@pytest.mark.parametrize(("number", "counted"), [(14.0, 14.0), (0.0, 0.0)])
def test_every_page_agrees_also_after_a_restart(number: float, counted: float) -> None:
    app = _app()
    app.state.game_lines = Lines(ALERT)
    app.state.espn_news = Service(_news(number))
    snapshot = json.dumps(_raw()).encode()
    with TestClient(app) as api:
        sent = api.post(f"{ROUTE}/waivers", content=snapshot)
        assert sent.status_code == 200, sent.text
        shown = next(p for p in sent.json()["roster"] if p["playerId"] == "1")
        assert shown["counted"] is None  # shown as sent, or as ruled out
        assert (shown["injury"], shown["projected"]) == (
            ("Questionable", 14.0) if number else ("Out", 0.0)
        )
        # A restart: the league comes back from the sent copy, with nothing from Sleeper.
        copy = Copy(Kind.WAIVERS, "11111111", VISIT, snapshot)
        assert api.portal is not None
        callers = list(get_trade_store_of(app)._by_caller)
        assert callers
        for caller in callers:
            apply = api.portal.call(api_waivers.restore_waivers, app, caller, copy, 0.0)
            apply()
            restored = get_espn_store_of(app).get(caller, "11111111")
            assert restored is not None
            assert restored.inputs.statuses is None
        lineup = api.get(f"{ROUTE}/lineup").json()
        [league] = [
            get_trade_store_of(app).get(k, "11111111") for k in get_trade_store_of(app)._by_caller
        ]
    assert league is not None
    assert league.players["1"].counted == counted
    if number > 0:
        assert lineup["changes"] == []
    else:
        assert lineup["changes"] == []
        [hole] = lineup["holes"]
        assert (hole["player"]["playerId"], hole["fix"]["start"]["playerId"]) == ("1", "2")


def _starter(espn: float) -> dict[str, Any]:
    return {
        "players": [_player(1, espn, "QUESTIONABLE"), _player(2, 12.0), _player(3, 10.0)],
        # The league's scoring: without it Sleeper's number is not the league's.
        "scoringItems": [
            {"statId": 3, "points": 0.04},
            {"statId": 4, "points": 4},
            {"statId": 53, "points": 1},
        ],
    }


@pytest.mark.parametrize("espn", [0.0, 15.0])
def test_his_number_is_the_same_a_minute_before_and_after_kickoff(espn: float) -> None:
    """Issue #893: nothing changed but the kickoff, so the number didn't either."""
    before = _week(_news(14.0, read=KICKOFF - timedelta(minutes=1)), **_starter(espn))
    after = _week(_news(14.0, read=KICKOFF + timedelta(minutes=1)), **_starter(espn))
    assert _counted(before) == _counted(after) > 0
    assert before.players["1"].doubt_settled
    assert after.players["1"].doubt_settled
    assert after.players["1"].plays == 1.0


def test_with_no_read_before_kickoff_a_number_after_it_still_counts() -> None:
    week = _week(_news(14.0, read=KICKOFF + timedelta(hours=1)), **_starter(0.0))
    assert _counted(week) == 14.0


def test_a_fresh_visit_during_the_game_has_points_left() -> None:
    visit = KICKOFF + timedelta(minutes=30)
    snapshot = _snapshot(**_starter(0.0))
    news = _news(14.0, read=visit)
    sleeper = _from_sleeper(_app(), snapshot, news, visit)
    week = espn_week(snapshot, visit, sleeper.statuses, {}, _games(), sleeper.points)
    assert _counted(week) == 14.0
    assert not week.players["1"].averaged


def test_ruled_out_is_0_before_and_after_kickoff() -> None:
    for read in (KICKOFF - timedelta(minutes=1), KICKOFF + timedelta(minutes=1)):
        week = _week(_news(None, "Out", read=read), **_starter(15.0))
        assert _counted(week) == 0.0
        assert week.players["1"].status == "out"


def test_no_number_after_kickoff_means_he_was_scratched() -> None:
    """Sleeper keeps projecting a man who plays, so no number is a man who doesn't."""
    week = _week(_news(None, "Questionable", read=KICKOFF + timedelta(minutes=30)))
    assert _counted(week) == 0.0
    assert week.players["1"].status == "out"


def test_the_doubt_is_not_settled_before_the_inactives() -> None:
    week = _week(_news(14.0, read=KICKOFF - INACTIVES_OUT - timedelta(minutes=1)))
    assert not week.players["1"].doubt_settled
