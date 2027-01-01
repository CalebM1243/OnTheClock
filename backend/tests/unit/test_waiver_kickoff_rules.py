"""The locked-slot rules once games have started (#499), one at a time."""

from __future__ import annotations

import asyncio
import json
from collections.abc import Mapping
from dataclasses import dataclass, replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any, cast

import pytest
from fastapi.testclient import TestClient

from ontheclock.api import waivers as waivers_api
from ontheclock.config import Settings
from ontheclock.domain.enums import Position, RosterSlot
from ontheclock.main import create_app
from ontheclock.waivers.alerts import _would_start
from ontheclock.waivers.espn import EspnWaiverSnapshot, espn_advice, kickoffs
from ontheclock.waivers.espn_store import EspnWaiverStore
from ontheclock.waivers.helper import Helper
from ontheclock.waivers.live import (
    AfterKickoff,
    LiveAdvice,
    LiveKnowledge,
    LiveOutlook,
    LivePlayer,
    advise,
)
from ontheclock.waivers.matchup import Game, GameLines, WeekLines
from ontheclock.waivers.replay import SeatView
from ontheclock.waivers.service import WaiverService

SNAPSHOT = Path(__file__).parent.parent / "fixtures/espn/league/snapshots/waivers.json"
THURSDAY = datetime(2026, 12, 18, 1, 15, tzinfo=UTC)
SUNDAY = datetime(2026, 12, 20, 21, 0, tzinfo=UTC)
RB, FLEX = RosterSlot.RB, RosterSlot.FLEX


def _week(**kickoffs_by_team: datetime) -> WeekLines:
    games = {t: Game(None, None, True, when) for t, when in kickoffs_by_team.items()}
    return WeekLines(games, THURSDAY)


@dataclass(frozen=True)
class Flat:
    """The same points every week."""

    points: Mapping[str, float]

    def per_game(self, player_id: str, week: int) -> float:
        return self.points.get(player_id, 0.0)

    def expected(self, player_id: str, week: int) -> float:
        return self.points.get(player_id, 0.0)

    def outlook(self, player_id: str, week: int, now: int) -> float:
        return self.points.get(player_id, 0.0)


def _view(
    points: Mapping[str, float],
    locked: Mapping[str, RosterSlot],
    *,
    roster: str = "l a b",
    seats: tuple[RosterSlot, ...] = (RB, FLEX),
) -> SeatView:
    mine = frozenset(roster.split())
    return SeatView(
        week=9, remaining=(9, 10), roster=mine, free=frozenset(points) - mine, budget=100,
        roster_cap=len(mine), seats=seats, positions=dict.fromkeys(points, Position.RB),
        knowledge=Flat(points), locked=locked,
    )  # fmt: skip


HELPER = Helper(horizon=2, discount=1.0, min_gain=0.0, max_moves=1)


def test_the_gain_around_a_locked_flex_worked_out_by_hand() -> None:
    view = _view({"l": 15.0, "a": 10.0, "b": 1.0, "fa": 20.0}, {"l": FLEX})
    (claim,) = HELPER.claims(view)
    # Week 9 has only the RB slot: 10 before, 20 after. Week 10 has both: 15+10 before,
    # 20+15 after. (The locked player's week 9 points are left out of both.)
    assert claim.add == "fa"
    assert claim.gain == pytest.approx((20 + 35) - (10 + 25))
    assert claim.drop != "l"


def test_the_cheapest_drop_is_never_a_locked_player() -> None:
    view = _view({"l": 0.5, "a": 10.0, "b": 1.0}, {"l": FLEX})
    assert HELPER.cheapest_drop(view, view.roster) == "b"
    assert HELPER.cheapest_drop(replace(view, locked={}), view.roster) == "l"


def test_a_locked_player_is_not_offered_as_the_drop() -> None:
    view = _view({"l": 0.5, "a": 10.0, "b": 9.0, "fa": 20.0}, {"l": FLEX})
    (claim,) = HELPER.claims(view)
    assert claim.drop == "b"


def test_a_position_limit_never_swaps_out_a_locked_starter() -> None:
    view = _view({"l": 10.0, "w": 8.0, "fa": 20.0}, {"l": RB}, roster="l w", seats=(RB, FLEX))
    view = replace(
        view,
        positions={"l": Position.RB, "w": Position.WR, "fa": Position.RB},
        position_limits={Position.RB: 1},
    )
    (claim,) = HELPER.claims(view)
    assert claim.drop == "w"  # over the limit and said so, not the locked running back


@pytest.mark.parametrize(
    ("points", "locked", "starts"),
    [
        ({"p": 0.0, "l": 15.0, "b": 1.0}, {"p": RB}, True),  # locked in: he starts
        ({"p": 5.0, "l": 15.0, "b": 1.0}, {"l": RB}, True),  # the locked one takes no open slot
        ({"p": 5.0, "l": 15.0, "b": 8.0}, {"l": RB}, False),  # only one slot is open
    ],
)
def test_would_start_honours_locked_slots(
    points: dict[str, float], locked: dict[str, RosterSlot], starts: bool
) -> None:
    view = _view(points, locked, roster="p l b", seats=(RB, RB))
    assert _would_start(view, cast(LiveOutlook, view.knowledge), "p") is starts


def _player(pid: str, pts: float, injury: str | None = None, team: str = "KC") -> LivePlayer:
    return LivePlayer(pid, pid, Position.RB, team, injury, pts, pts)


def test_after_kickoff_holds_for_the_healthy_outlook_too() -> None:
    players = {"p": _player("p", 10.0, "Out"), "q": _player("q", 8.0)}
    after = AfterKickoff(LiveKnowledge(9, players), 9, frozenset({"p", "q"}))
    assert after.expected("q", 9) == 0.0
    assert after.outlook("q", 9, 9) == 0.0
    assert after.outlook("q", 10, 9) > 0
    healthy = after.healthy({**players, "p": _player("p", 10.0)}, "p")
    assert healthy.expected("p", 9) == 0.0
    assert healthy.outlook("p", 10, 9) > 0


def _advise(
    players: list[LivePlayer], roster: str, positions: list[str], **kwargs: Any
) -> LiveAdvice:
    mine = roster.split()
    return advise(
        week=9, roster_positions=positions, roster=mine, rostered=frozenset(mine),
        players={p.player_id: p for p in players}, budget_left=100, projections_at=None,
        **kwargs,
    )  # fmt: skip


def test_a_played_free_agent_is_found_behind_many_who_have_not() -> None:
    players = [_player("mine", 1.0), _player("star", 30.0)]
    players += [LivePlayer(f"x{i}", f"x{i}", Position.RB, "BUF", None, 3.0, 2.0) for i in range(9)]
    advice = _advise(players, "mine", ["RB"], started=frozenset({"star"}), locked={})
    assert advice.moves[0].add.player_id == "star"
    assert advice.moves[0].from_next_week


def test_a_player_who_has_played_outside_the_lineup_is_never_put_in() -> None:
    players = [_player("mine", 9.0)]
    lineups: tuple[dict[str, RosterSlot] | None, ...] = (None, {})
    for locked in lineups:
        advice = _advise(players, "mine", ["RB"], started=frozenset({"mine"}), locked=locked)
        assert advice.starters == ()


def test_a_locked_slot_is_not_filled_twice() -> None:
    players = [_player("r", 3.0), _player("s", 9.0)]
    advice = _advise(players, "r s", ["RB", "BN"], started=frozenset({"r"}), locked={"r": RB})
    assert list(advice.starters) == ["r"]
    # Nor listed a second time when nothing says he has played.
    assert list(_advise(players, "r s", ["RB", "RB"], locked={"s": RB}).starters) == ["s", "r"]


def test_a_locked_starter_is_not_sent_to_ir() -> None:
    players = [_player("p", 0.0, "Out"), _player("q", 5.0), _player("fa", 20.0)]
    kwargs: dict[str, Any] = {"stash": ["p"], "open_ir": 1}
    free = _advise(players, "p q", ["RB", "BN"], **kwargs)
    assert free.moves[0].to_ir is not None
    locked = _advise(
        players, "p q", ["RB", "BN"], started=frozenset({"p"}), locked={"p": RB}, **kwargs
    )
    assert all(m.to_ir is None for m in locked.moves)


def _espn(**change: Any) -> EspnWaiverSnapshot:
    raw = json.loads(SNAPSHOT.read_text(encoding="utf-8"))
    return EspnWaiverSnapshot.model_validate(raw | change)


def test_espn_lock_flag_defenses_and_bench_slots() -> None:
    base = _espn()
    mine = next(t for t in base.teams if t.id == base.team_id)
    first, second = (p for p in mine.players[:2])
    defense = base.players[0].model_copy(update={"id": -16012, "pro_team_id": 0})
    snapshot = base.model_copy(
        update={
            "players": [*base.players, defense],
            "lineup": [
                base.lineup[0].model_copy(
                    update={"player_id": first, "slot_id": 2, "locked": True}
                ),
                base.lineup[0].model_copy(
                    update={"player_id": second, "slot_id": 20, "locked": True}
                ),
            ]
            if base.lineup
            else [],
        }
    )
    # Only Kansas City (the defense's team) has kicked off.
    started, locked = kickoffs(snapshot, _week(KC=THURSDAY), SUNDAY)
    assert "-16012" in started
    assert {str(first), str(second)} <= started  # ESPN says they are locked
    assert locked is not None
    assert str(first) in locked
    assert str(second) not in locked  # a bench slot holds no seat


def test_espn_uses_the_time_now_not_when_it_was_read() -> None:
    from ontheclock.domain.nfl import NFL_TEAMS

    games = _week(**dict.fromkeys(NFL_TEAMS, THURSDAY))
    early = THURSDAY - timedelta(days=1)  # before kickoff when ESPN was read
    before = espn_advice(_espn(), early, games, early)
    after = espn_advice(_espn(), early, games, SUNDAY)
    assert before != after
    assert all(m.from_next_week for m in after.moves)


def test_the_store_drops_names_and_keeps_a_newer_snapshot() -> None:
    store = EspnWaiverStore()
    snapshot = _espn()
    named = [t.model_copy(update={"name": "Secret", "wins": 3}) for t in snapshot.teams]
    advice = espn_advice(snapshot, THURSDAY)

    def put() -> None:
        store.put(
            "me", "1", 2026, advice, THURSDAY,
            snapshot=snapshot.model_copy(update={"teams": named}),
        )  # fmt: skip

    put()
    old = store.get("me", "1")
    assert old is not None
    assert old.snapshot is not None
    assert all(t.name is None and t.wins is None for t in old.snapshot.teams)
    put()
    newer = store.get("me", "1")
    store.refreshed("me", old, replace(advice, week=1), frozenset({"x"}), old.inputs)
    assert store.get("me", "1") is newer


class Lines:
    def __init__(self, games: WeekLines) -> None:
        self.games = games
        self.at = THURSDAY - timedelta(hours=1)

    def now(self) -> datetime:
        return self.at

    async def byes(self, season: int) -> None:
        return None

    async def week(self, season: int, week: int) -> WeekLines | None:
        return self.games


def _app(lines: Lines) -> TestClient:
    app = create_app(Settings(environment="test", api_requests_per_minute=100_000))
    app.state.game_lines = lines
    return TestClient(app)


def test_a_kept_answer_is_worked_out_again_only_when_more_has_started(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from ontheclock.domain.nfl import NFL_TEAMS

    worked: list[int] = []
    real = vars(waivers_api)["league_advice"]

    def counting(*args: Any, **kwargs: Any) -> LiveAdvice:
        worked.append(1)
        advice: LiveAdvice = real(*args, **kwargs)
        return advice

    monkeypatch.setattr(waivers_api, "league_advice", counting)
    lines = Lines(_week(**dict.fromkeys(NFL_TEAMS, THURSDAY)))
    with _app(lines) as api:
        url = "/api/v1/espn/leagues/11111111/waivers"
        sent = api.post(url, json=json.loads(SNAPSHOT.read_text(encoding="utf-8")))
        assert sent.status_code == 200, sent.text
        api.get(url)
        assert len(worked) == 1  # nothing more had started
        lines.at = SUNDAY
        api.get(url)
        api.get(url)
        assert len(worked) == 2  # once, then the new answer is kept


@pytest.mark.parametrize("out", [False, True])
def test_a_guillotine_answer_keeps_its_rules_after_kickoff(out: bool) -> None:
    from ontheclock.domain.nfl import NFL_TEAMS

    teams: list[dict[str, Any]] = [
        {"id": 8, "players": [] if out else [800], "eliminatedInWeek": 12 if out else 0},
        {"id": 3, "players": [300], "eliminatedInWeek": 0},
        {"id": 5, "players": [500], "eliminatedInWeek": 9},
    ]
    body = {
        "season": 2026, "period": 16, "teamId": 8, "lineupSlotCounts": {"2": 1, "20": 2},
        "faabBudget": 1000, "regularWeeks": 18, "playoffTeams": 0, "firstScoringPeriod": 8,
        "finalScoringPeriod": 18, "scoringType": "WEEKLY_ALL_PLAY_POINTS", "leagueType": 6,
        "teams": [t | {"reserve": [], "faabSpent": 100} for t in teams],
        "lineup": [{"playerId": 800, "slotId": 2, "locked": False}],
        "players": [
            {"id": i, "fullName": f"P {i}", "defaultPositionId": 2, "proTeamId": 12,
             "projected": pts, "seasonProjected": pts * 3}
            for i, pts in ((800, 5.0), (300, 6.0), (500, 20.0))
        ],
    }  # fmt: skip
    lines = Lines(_week(**dict.fromkeys(NFL_TEAMS, THURSDAY)))
    with _app(lines) as api:
        url = "/api/v1/espn/leagues/1/waivers"
        sent = api.post(url, json=body)
        assert sent.status_code == 200, sent.text
        lines.at = SUNDAY
        late = api.get(url).json()
    assert late["guillotine"]["youAreOut"] is out
    if out:
        assert (late["moves"], late["starters"], late["budgetLeft"]) == ([], [], None)
    else:
        # The knocked out team's player is free, and has played: from next week.
        assert [m["add"]["playerId"] for m in late["moves"]] == ["500"]
        assert late["moves"][0]["fromNextWeek"]
        assert late["starters"] == ["800"]


def test_the_sleeper_starters_line_up_with_the_starting_slots() -> None:
    players = {
        p.player_id: p
        for p in [
            _player("qb", 9.0), _player("rb", 9.0),
            _player("later", 9.0, team="BUF"), _player("bench", 9.0),
        ]
    }  # fmt: skip
    lines = Lines(_week(KC=THURSDAY, BUF=SUNDAY + timedelta(days=1)))
    lines.at = SUNDAY
    service = cast(WaiverService, None)

    def kicked(team: dict[str, Any]) -> tuple[frozenset[str], Any]:
        return asyncio.run(
            WaiverService._kickoffs(
                service, cast(GameLines, lines), 2026, 9, players, team,
                ["BN", "QB", "BN", "RB", "WR"],
            )
        )  # fmt: skip

    team = {"players": list(players), "starters": ["qb", "rb", "later"]}
    started, locked = kicked(team)
    assert started == {"qb", "rb", "bench"}
    assert locked == {"qb": RosterSlot.QB, "rb": RB}  # "later" hasn't kicked off
    started, locked = kicked({"players": ["qb", "bench"]})
    assert locked is None
    assert started == {"rb"}  # own players are left as they are
