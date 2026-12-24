"""A game that has started scores nothing more this week (#499)."""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any, cast

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from ontheclock.api.waivers import get_waivers_of
from ontheclock.domain.enums import Position, RosterSlot
from ontheclock.waivers.espn import EspnWaiverSnapshot, espn_advice, kickoffs
from ontheclock.waivers.live import LiveAdvice, LiveKnowledge, LivePlayer, advise
from ontheclock.waivers.matchup import Game, WeekLines, parse_week, started_players
from tests.conftest import FakeSleeperAPI
from tests.unit.test_api_waivers import LEAGUE, ME, ROUTE, _api, league  # noqa: F401

SNAPSHOT = Path(__file__).parent.parent / "fixtures/espn/league/snapshots/waivers.json"
THURSDAY = datetime(2026, 12, 18, 1, 15, tzinfo=UTC)
SUNDAY = datetime(2026, 12, 20, 21, 0, tzinfo=UTC)
CALM = datetime(2026, 12, 21, 17, 0, tzinfo=UTC)
"""Monday noon Eastern: no waiver run or game day near, so no news window."""
POSITIONS = ["QB", "RB", "WR", "BN", "BN"]


def _week(**kickoffs_by_team: datetime) -> WeekLines:
    games = {t: Game(None, None, True, when) for t, when in kickoffs_by_team.items()}
    return WeekLines(games, THURSDAY)


@pytest.mark.parametrize(
    ("day", "clock", "utc"),
    [
        ("2026-10-11", "09:30", datetime(2026, 10, 11, 13, 30, tzinfo=UTC)),  # London
        ("2026-12-19", "17:00", datetime(2026, 12, 19, 22, 0, tzinfo=UTC)),  # Saturday
        ("2026-10-31", "13:00", datetime(2026, 10, 31, 17, 0, tzinfo=UTC)),  # still daylight
        ("2026-11-01", "13:00", datetime(2026, 11, 1, 18, 0, tzinfo=UTC)),  # clocks back
    ],
)
def test_kickoffs_are_eastern_time(day: str, clock: str, utc: datetime) -> None:
    teams = ["ARI", "ATL", "BAL", "BUF", "CAR", "CHI", "CIN", "CLE", "DAL", "DEN",
             "DET", "GB", "HOU", "IND", "JAX", "KC", "LAC", "LAR", "LV", "MIA",
             "MIN", "NE", "NO", "NYG", "NYJ", "PHI"]  # fmt: skip
    rows = [
        {"season": "2026", "week": "9", "gameday": day, "gametime": clock,
         "home_team": home, "away_team": away, "spread_line": "", "total_line": ""}
        for home, away in zip(teams[::2], teams[1::2], strict=True)
    ]  # fmt: skip
    lines = WeekLines(parse_week(rows, 2026, 9), THURSDAY)
    assert lines.started("ARI", utc)
    assert not lines.started("ARI", utc - timedelta(minutes=1))


def test_who_has_started() -> None:
    lines = _week(KC=THURSDAY, BUF=SUNDAY)
    teams = {"a": "KC", "b": "BUF", "c": "NYG", "d": None}  # c is on bye, d a free agent
    assert started_players(lines, teams, THURSDAY) == {"a"}
    assert started_players(lines, teams, THURSDAY - timedelta(seconds=1)) == frozenset()
    assert started_players(None, teams, SUNDAY) == frozenset()


def _player(pid: str, pos: Position, pts: float) -> LivePlayer:
    return LivePlayer(pid, pid, pos, "KC", None, pts, pts)


PLAYERS = {
    p.player_id: p
    for p in [
        _player("q", Position.QB, 20), _player("r", Position.RB, 3),
        _player("w", Position.WR, 12), _player("bench", Position.RB, 9),
        _player("spare", Position.WR, 1), _player("fa", Position.RB, 25),
    ]
}  # fmt: skip
ROSTER = ["q", "r", "w", "bench", "spare"]


def _advise(**kwargs: Any) -> LiveAdvice:
    return advise(
        week=9, roster_positions=POSITIONS, roster=ROSTER, rostered=frozenset(ROSTER),
        players=PLAYERS, budget_left=100, projections_at=None, **kwargs,
    )  # fmt: skip


def test_a_free_agent_who_has_played_counts_only_from_next_week() -> None:
    before = _advise().moves[0]
    after = _advise(started=frozenset({"fa"}), locked={}).moves[0]
    assert (before.add.player_id, before.from_next_week) == ("fa", False)
    assert (after.add.player_id, after.from_next_week) == ("fa", True)
    # Exactly this week's points are gone (he replaced the 9-point bench back).
    assert before.gain - after.gain == pytest.approx(25 - 9)
    assert after.bid is not None
    assert before.bid is not None
    assert after.bid < before.bid


def test_a_started_starter_keeps_his_slot_and_is_never_dropped() -> None:
    advice = _advise(started=frozenset({"r"}), locked={"r": RosterSlot.RB})
    assert "r" in advice.starters
    assert "bench" not in advice.starters  # the one RB spot is taken
    assert all(m.drop is None or m.drop.player_id != "r" for m in advice.moves)


@pytest.mark.parametrize("given", [False, True], ids=["no-lineup", "lineup-given"])
def test_a_started_bench_player_is_not_put_into_the_lineup(given: bool) -> None:
    extra: dict[str, Any] = {"lineup": LiveKnowledge(9, PLAYERS)} if given else {}
    assert "bench" in _advise(**extra).starters
    advice = _advise(started=frozenset({"bench"}), locked={}, **extra)
    assert "bench" not in advice.starters
    assert "r" in advice.starters


def test_a_locked_starter_who_has_played_stays_with_a_lineup_given() -> None:
    advice = _advise(
        started=frozenset({"r"}),
        locked={"r": RosterSlot.RB},
        lineup=LiveKnowledge(9, PLAYERS),
    )
    assert "r" in advice.starters
    assert "bench" not in advice.starters


def test_nothing_started_changes_nothing() -> None:
    assert _advise(started=frozenset(), locked={}) == _advise()


def _sleeper(api: TestClient, games: WeekLines | None, now: datetime) -> dict[str, Any]:
    class Lines:
        def now(self) -> datetime:
            return now

        async def byes(self, season: int) -> None:
            return None

        async def week(self, season: int, week: int) -> WeekLines | None:
            return games

    app = cast(FastAPI, api.app)
    app.state.game_lines = Lines()
    # The news window follows the clock: with the real one the page differs on game days.
    get_waivers_of(app)._clock = lambda: CALM
    response = api.get(ROUTE, params={"user": "me_user"})
    assert response.status_code == 200, response.text
    body: dict[str, Any] = response.json()
    return body


def test_the_sleeper_page_on_a_sunday(league: FakeSleeperAPI) -> None:  # noqa: F811
    rosters = league.responses[f"/league/{LEAGUE}/rosters"]
    assert rosters[0]["owner_id"] == ME
    # Slots are QB, RB, WR, FLEX: r2 (ruled out) is in the FLEX.
    rosters[0]["starters"] = ["q1", "r1", "w1", "r2"]
    games = _week(KC=THURSDAY)  # every projected player is on KC
    with _api() as api:
        before = _sleeper(api, games, THURSDAY - timedelta(hours=1))
        unknown = _sleeper(api, None, SUNDAY)
        after = _sleeper(api, games, SUNDAY)
    # Only the "look again Sunday" line depends on the day.
    assert before | {"lookAgain": None} == unknown
    assert set(after["starters"]) == {"q1", "r1", "w1", "r2"}
    assert all(m["fromNextWeek"] for m in after["moves"])
    assert not any(m["fromNextWeek"] for m in before["moves"])
    assert all(m["drop"] is None or m["drop"]["playerId"] not in {"q1", "r1", "w1", "r2"}
               for m in after["moves"])  # fmt: skip


def _real() -> dict[str, Any]:
    data: dict[str, Any] = json.loads(SNAPSHOT.read_text(encoding="utf-8"))
    return data


def _all_started() -> WeekLines:
    from ontheclock.domain.nfl import NFL_TEAMS

    return _week(**dict.fromkeys(NFL_TEAMS, THURSDAY))


def test_the_real_league_locks_the_lineup_espn_shows() -> None:
    raw = _real()
    assert raw["lineup"]  # the extension sends it
    snapshot = EspnWaiverSnapshot.model_validate(raw)
    started, locked = kickoffs(snapshot, _all_started(), SUNDAY)
    assert locked is not None
    assert set(locked) == {str(s["playerId"]) for s in raw["lineup"]}
    assert set(locked) <= started
    advice = espn_advice(snapshot, THURSDAY, _all_started(), SUNDAY)
    assert set(advice.starters) == set(locked)
    assert all(m.from_next_week for m in advice.moves)


def test_no_gain_for_a_started_game_on_the_real_league() -> None:
    raw = _real()
    games = _all_started()
    for team in raw["teams"]:
        snapshot = EspnWaiverSnapshot.model_validate(
            raw | {"teamId": team["id"], "lineup": None, "period": 17}
        )
        # Week 17 is the last one: with every game under way no move gains anything.
        assert espn_advice(snapshot, THURSDAY, games, SUNDAY).moves == ()


def test_an_older_extension_leaves_the_own_bench_alone() -> None:
    raw = _real()
    snapshot = EspnWaiverSnapshot.model_validate(raw | {"lineup": None})
    started, locked = kickoffs(snapshot, _all_started(), SUNDAY)
    mine = next(t for t in raw["teams"] if t["id"] == raw["teamId"])
    assert locked is None
    assert not started & {str(p) for p in mine["players"]}


def test_the_kept_espn_answer_is_worked_out_again_after_kickoff() -> None:
    clock = [THURSDAY - timedelta(hours=1)]

    class Lines:
        def now(self) -> datetime:
            return clock[0]

        async def byes(self, season: int) -> None:
            return None

        async def week(self, season: int, week: int) -> WeekLines | None:
            return _all_started()

    with _api() as api:
        api.app.state.game_lines = Lines()  # type: ignore[attr-defined]
        sent = api.post("/api/v1/espn/leagues/11111111/waivers", json=_real())
        assert sent.status_code == 200, sent.text
        early = api.get("/api/v1/espn/leagues/11111111/waivers").json()
        clock[0] = SUNDAY
        late = api.get("/api/v1/espn/leagues/11111111/waivers").json()
        again = api.get("/api/v1/espn/leagues/11111111/waivers").json()
    assert early == sent.json()
    assert late == again
    assert late["starters"] != early["starters"] or late["moves"] != early["moves"]


def test_a_bench_player_who_played_is_not_in_the_sleeper_best_lineup(
    league: FakeSleeperAPI,  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Issue #828: with the outlook that sets the lineup, a played bench back (14) must
    not beat the one who plays Sunday (8)."""
    from tests.unit import test_api_waivers as base

    later = base._row("r3", "RB", 8)
    later["player"]["team"] = "BUF"
    monkeypatch.setattr(base, "PROJECTED", [*base.PROJECTED, later])
    rosters = league.responses[f"/league/{LEAGUE}/rosters"]
    rosters[0]["players"] = ["q1", "r1", "w1", "r3"]
    rosters[0]["starters"] = ["q1", "w1"]
    games = _week(KC=THURSDAY, BUF=SUNDAY)
    with _api() as api:
        after = _sleeper(api, games, THURSDAY + timedelta(hours=1))
    assert "r1" not in after["starters"]
    assert "r3" in after["starters"]
    assert {"q1", "w1"} <= set(after["starters"])  # the locked starters stay
