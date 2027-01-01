"""This week's number in a Sleeper league as the average of Sleeper's and ESPN's
projection (waivers/sleeper_average.py, docs/LINEUP.md). Made-up rows only; no network:
ESPN's read and Sleeper's player list are stood in for."""

from __future__ import annotations

import asyncio
import json
from dataclasses import replace
from datetime import timedelta
from types import MappingProxyType, SimpleNamespace
from typing import Any

import pytest

from ontheclock.adapters.espn.players import SleeperIndex, SleeperPlayer
from ontheclock.adapters.espn.projections import (
    EspnProjection,
    EspnProjections,
    EspnWeek,
    parse,
)
from ontheclock.adapters.sleeper.projections import (
    FIRST_DOWNS_PER_CARRY,
    STANDARD,
    SleeperStatRow,
    league_points,
    league_table,
)
from ontheclock.alerts_push.loop import SleeperReader
from ontheclock.alerts_push.store import League
from ontheclock.api.lineup import AVERAGED_NOTE, get_lineups, lineup_out
from ontheclock.api.waivers import shown_of
from ontheclock.domain.enums import Position
from ontheclock.domain.models import ScoringSettings
from ontheclock.lineups.sleeper import LineupService
from ontheclock.waivers.live import LivePlayer
from ontheclock.waivers.service import WaiverService
from ontheclock.waivers.sleeper_average import (
    SleeperAverage,
    average_players,
    espn_by_sleeper_id,
    espn_row,
)
from tests.unit import test_sleeper_questionable as q
from tests.unit.test_alerts_loop import SUNDAY, slate

QB, RB, WR, TE = Position.QB, Position.RB, Position.WR, Position.TE


def table(**more: float) -> ScoringSettings:
    """A league's own table: standard scoring with a point per catch, then ``more``."""
    return ScoringSettings(raw={**STANDARD, "rec": 1.0, **more})


def sleeper_row(pid: str, pos: str, stats: dict[str, float], **extra: Any) -> SleeperStatRow:
    """A projection row whose ``pts_std`` is what standard scoring pays for ``stats``."""
    standard = sum(STANDARD.get(key, 0.0) * value for key, value in stats.items())
    return SleeperStatRow.model_validate(
        {
            "player_id": pid,
            "category": "proj",
            "week": 16,
            "stats": {**stats, "pts_std": standard},
            "player": {"position": pos, "team": "ATL", "first_name": "P", "last_name": pid},
            **extra,
        }
    )


def espn_line(pid: int, pos: Position, stats: dict[int, float], total: float = 10.0) -> Any:
    return EspnProjection(pid, f"Player {pid}", pos, "ATL", total, MappingProxyType(stats))


def live(pid: str, pos: Position, points: float) -> LivePlayer:
    return LivePlayer(pid, pid, pos, "ATL", None, points, points)


# ---- known answers, worked by hand --------------------------------------------------
RB_SLEEPER = {"rush_yd": 50.0, "rush_td": 0.4, "rec": 2.0, "rec_yd": 15.0, "rec_td": 0.1}
RB_ESPN = {24: 62.0, 25: 0.5, 53: 3.0, 42: 21.0}  # ESPN: no rec_td, so 0
# PPR: Sleeper 5 + 2.4 + 2 + 1.5 + 0.6 = 11.5; ESPN 6.2 + 3 + 3 + 2.1 = 14.3
TE_SLEEPER = {"rec": 4.0, "rec_yd": 40.0, "rec_td": 0.3, "bonus_rec_te": 4.0}
TE_ESPN = {53: 5.0, 42: 50.0, 43: 0.4}
QB_SLEEPER = {"pass_yd": 250.0, "pass_td": 1.5, "pass_int": 0.8, "rush_yd": 20.0}
QB_ESPN = {3: 270.0, 4: 2.0, 20: 0.6, 24: 25.0}


def close(got: tuple[float, ...], *want: float) -> None:
    assert got == pytest.approx(want)


def both(
    pos: str, sleeper: dict[str, float], espn: dict[int, float], scoring: ScoringSettings
) -> tuple[float, float, float]:
    row = sleeper_row("1", pos, sleeper)
    position = Position[pos]
    mine = league_points(row, league_table(scoring)) or 0.0
    players = {"1": live("1", position, mine)}
    index = SleeperIndex([SleeperPlayer("1", "Player 1", position, "ATL", espn_id=11)])
    week = EspnWeek(2026, 16, {11: espn_line(11, position, espn)})
    made = average_players(players, [row], week, index, scoring)["1"]
    assert made.averaged
    theirs = league_points(espn_row(row, week.players[11]), league_table(scoring)) or 0.0
    return mine, theirs, made.this_week


def test_ppr_known_answer() -> None:
    sleeper, espn, mixed = both("RB", RB_SLEEPER, RB_ESPN, table())
    assert sleeper == pytest.approx(11.5)
    assert espn == pytest.approx(14.3)
    assert mixed == pytest.approx(12.9)


def test_half_ppr_known_answer() -> None:
    sleeper, espn, mixed = both("RB", RB_SLEEPER, RB_ESPN, table(rec=0.5))
    close((sleeper, espn, mixed), 10.5, 12.8, 11.65)


def test_te_premium_pays_the_catches_in_the_bonus_row_too() -> None:
    # PPR + 0.5 per TE catch. Sleeper 4 + 4 + 1.8 + 2 = 11.8; ESPN 5 + 5 + 2.4 + 2.5 = 14.9.
    sleeper, espn, mixed = both("TE", TE_SLEEPER, TE_ESPN, table(bonus_rec_te=0.5))
    close((sleeper, espn, mixed), 11.8, 14.9, 13.35)


def test_te_premium_is_not_half_wrong_if_the_bonus_row_were_left_alone() -> None:
    row = sleeper_row("1", "TE", TE_SLEEPER)
    made = espn_row(row, espn_line(11, TE, TE_ESPN))
    assert made.stats["bonus_rec_te"] == made.stats["rec"] == 5.0
    # The rb and wr bonus rows are set the same way when a row has them.
    for key in ("bonus_rec_rb", "bonus_rec_wr"):
        other = sleeper_row("2", "RB", {**RB_SLEEPER, key: 2.0})
        assert espn_row(other, espn_line(12, RB, RB_ESPN)).stats[key] == 3.0


def test_six_point_passing_touchdowns() -> None:
    # Sleeper 10 + 9 - 0.8 + 2 = 20.2; ESPN 10.8 + 12 - 0.6 + 2.5 = 24.7.
    sleeper, espn, mixed = both("QB", QB_SLEEPER, QB_ESPN, table(pass_td=6.0))
    close((sleeper, espn, mixed), 20.2, 24.7, 22.45)
    four = both("QB", QB_SLEEPER, QB_ESPN, table())
    assert four[0] == pytest.approx(17.2)  # 4 points: the same stat line pays less


def test_first_down_scoring_pays_both_sides_by_the_same_rule() -> None:
    # A first down is paid from carries (Sleeper's own projected first downs are known
    # to be wrong), so ESPN's 20 carries pay twice Sleeper's 10, and both sides alike.
    per = FIRST_DOWNS_PER_CARRY[RB]
    sleeper_stats = {"rush_att": 10.0, "rush_yd": 40.0, "rush_fd": 4.0}
    espn_stats = {23: 20.0, 24: 80.0, 212: 9.0}
    sleeper, espn, mixed = both("RB", sleeper_stats, espn_stats, table(rush_fd=1.0))
    assert sleeper == pytest.approx(4.0 + per * 10)
    assert espn == pytest.approx(8.0 + per * 20)
    assert mixed == pytest.approx((sleeper + espn) / 2)


def test_a_stat_espn_lacks_counts_as_zero_and_others_keep_sleepers() -> None:
    row = sleeper_row("1", "WR", {"rec": 5.0, "rec_yd": 60.0, "rec_td": 0.5, "xpm": 0.0})
    made = espn_row(row, espn_line(11, WR, {53: 4.0, 42: 50.0}))
    assert made.stats["rec_td"] == 0.0
    assert made.stats["rec"] == 4.0
    assert made.stats["rec_yd"] == 50.0
    # Sleeper's own row is untouched.
    assert row.stats["rec"] == 5.0
    assert row.stats["rec_td"] == 0.5
    # A stat the Sleeper row didn't carry and ESPN doesn't give stays out.
    assert "pass_yd" not in made.stats
    # ESPN's yardage bonus is not carried over, so only one side is never paid for it.
    bonus = espn_row(row, espn_line(11, WR, {53: 4.0, 17: 1.0}))
    assert set(bonus.stats) <= {*row.stats, "rec", "pts_std"}


# ---- each fallback ---------------------------------------------------------------------
INDEX = SleeperIndex(
    [
        SleeperPlayer("rb", "Back One", RB, "ATL", espn_id=1),
        SleeperPlayer("rbz", "Zero Back", RB, "ATL", espn_id=2),
        SleeperPlayer("rbs", "Sleeper Zero", RB, "ATL", espn_id=3),
        SleeperPlayer("named", "Named Guy", WR, "DAL"),  # no ESPN id: matched by name
        SleeperPlayer("k", "Kick Man", Position.K, "ATL", espn_id=6),
        SleeperPlayer("qb", "Quarter Back", QB, "ATL", espn_id=7),
        SleeperPlayer("twin1", "Twin Man", WR, "ATL", espn_id=8),
        SleeperPlayer("twin2", "Twin Man", WR, "ATL", espn_id=9),
    ]
)
ROWS = [
    sleeper_row("rb", "RB", RB_SLEEPER),
    sleeper_row("rbz", "RB", RB_SLEEPER),
    sleeper_row("rbs", "RB", {}),
    sleeper_row("named", "WR", {"rec": 3.0, "rec_yd": 30.0}),
    sleeper_row("k", "K", {"xpm": 3.0}),
    sleeper_row("qb", "QB", QB_SLEEPER),
    sleeper_row("nomatch", "RB", RB_SLEEPER),
    sleeper_row("twin1", "WR", {"rec": 3.0}),
    sleeper_row("twin2", "WR", {"rec": 3.0}),
]


def _week(**lines: EspnProjection) -> EspnWeek:
    return EspnWeek(2026, 16, {line.espn_id: line for line in lines.values()})


def _players() -> dict[str, LivePlayer]:
    pts = {"rb": 11.5, "rbz": 11.5, "rbs": 0.0, "named": 6.0, "k": 3.0, "qb": 17.2, "nomatch": 11.5}
    out = {
        pid: live(pid, {"named": WR, "k": Position.K, "qb": QB}.get(pid, RB), p)
        for pid, p in pts.items()
    }
    return out


def test_every_fallback_keeps_sleepers_number() -> None:
    week = _week(
        rb=espn_line(1, RB, RB_ESPN),
        rbz=espn_line(2, RB, {}, total=0.0),  # ESPN's 0: not known, never "worth 0"
        rbs=espn_line(3, RB, RB_ESPN),  # Sleeper's number is 0
        named=espn_line(4, WR, {53: 5.0, 42: 50.0}),
        k=espn_line(6, Position.K, {}),
        qb=espn_line(7, QB, QB_ESPN),
        other=espn_line(99, RB, RB_ESPN),  # a player with no Sleeper row
    )
    named = replace(week.players[4], name="Named Guy", team="DAL")
    week = EspnWeek(2026, 16, {**week.players, 4: named})
    made = average_players(_players(), ROWS, week, INDEX, table())
    before = _players()
    assert made["rb"].averaged
    assert made["rb"].this_week == pytest.approx(12.9)
    assert made["named"].averaged  # matched by name, position and team
    assert made["named"].this_week == pytest.approx((6.0 + 5.0 + 5.0) / 2)
    assert made["qb"].averaged
    assert made["qb"].this_week == pytest.approx((17.2 + 20.7) / 2)
    for pid in ("rbz", "rbs", "k", "nomatch"):
        assert made[pid] == before[pid], pid  # unchanged, not even flagged
        assert not made[pid].averaged


def test_a_player_two_espn_players_claim_is_believed_for_neither() -> None:
    week = _week(a=espn_line(8, WR, {53: 9.0}), b=espn_line(9, WR, {53: 1.0}))
    assert espn_by_sleeper_id(week, INDEX).keys() == {"twin1", "twin2"}  # by ESPN id
    clash = SleeperIndex([SleeperPlayer("only", "Same Man", WR, "ATL", espn_id=5)])
    two = _week(a=espn_line(5, WR, {53: 9.0}), b=replace(espn_line(6, WR, {}), name="Same Man"))
    assert espn_by_sleeper_id(two, clash).keys() == set()  # both claim him: neither


def test_a_wrong_position_is_not_a_match() -> None:
    week = _week(a=espn_line(1, WR, RB_ESPN))  # ESPN id 1 is a Sleeper RB
    assert espn_by_sleeper_id(week, INDEX) == {}


def test_kickers_and_defenses_never_change() -> None:
    players = {
        "k": live("k", Position.K, 8.0),
        "DET": live("DET", Position.DEF, 7.0),
    }
    week = _week(k=espn_line(6, RB, {53: 5.0}))
    assert average_players(players, ROWS, week, INDEX, table()) == players


def test_the_input_players_are_not_changed() -> None:
    players = _players()
    average_players(players, ROWS, _week(rb=espn_line(1, RB, RB_ESPN)), INDEX, table())
    assert players == _players()


# ---- the service: lineup, alert, switch, ESPN down -------------------------------------
def _rows() -> list[dict[str, Any]]:
    """The two-team league of the Questionable tests, with stat lines."""
    return [
        {
            "player_id": "q",
            "week": 16,
            "category": "proj",
            "stats": {"pts_std": 14.2, "rush_yd": 100.0, "rush_td": 0.7},
            "player": {
                "position": "RB",
                "team": "ATL",
                "injury_status": "Questionable",
                "first_name": "P",
                "last_name": "q",
            },
        },
        {
            "player_id": "h12",
            "week": 16,
            "category": "proj",
            "stats": {"pts_std": 12.0, "rush_yd": 90.0, "rush_td": 0.5},
            "player": {"position": "RB", "team": "BUF", "first_name": "P", "last_name": "h12"},
        },
        {
            "player_id": "h8",
            "week": 16,
            "category": "proj",
            "stats": {"pts_std": 8.0, "rush_yd": 80.0},
            "player": {"position": "RB", "team": "CHI", "first_name": "P", "last_name": "h8"},
        },
        {
            "player_id": "free",
            "week": 16,
            "category": "proj",
            "stats": {"pts_std": 3.0},
            "player": {"position": "RB", "team": "HOU", "first_name": "P", "last_name": "free"},
        },
    ]


class _Client(q._Client):
    async def get_raw(self, path: str) -> Any:
        found = await super().get_raw(path)
        if isinstance(found, dict) and "scoring_settings" in found:
            return {**found, "scoring_settings": dict(STANDARD)}
        return found


class _List:
    def __init__(self, index: SleeperIndex | None) -> None:
        self._index = index

    async def index(self) -> SleeperIndex | None:
        return self._index


class _Espn:
    """ESPN's read, stood in for: ``answer`` for the week, or a failure/delay."""

    def __init__(self, rows: list[dict[str, Any]], delay: float = 0.0, fail: bool = False) -> None:
        self.body = json.dumps({"players": rows}).encode()
        self.delay, self.fail, self.calls = delay, fail, 0

    async def __call__(self, season: int, week: int) -> bytes:
        self.calls += 1
        if self.delay:
            await asyncio.sleep(self.delay)
        if self.fail:
            raise OSError("down")
        return self.body


def _espn_rows(total: float = 10.0, stats: dict[str, float] | None = None) -> list[dict[str, Any]]:
    def line(stats: dict[str, float], total: float) -> dict[str, Any]:
        return {
            "appliedTotal": total,
            "scoringPeriodId": 16,
            "seasonId": 2026,
            "statSourceId": 1,
            "statSplitTypeId": 1,
            "stats": stats,
        }

    def player(eid: int, name: str, stat_line: dict[str, Any]) -> dict[str, Any]:
        return {
            "id": eid,
            "player": {
                "fullName": name,
                "defaultPositionId": 2,
                "proTeamId": 1,
                "stats": [stat_line],
            },
        }

    # q: 60 yards and no touchdown (6.0) against Sleeper's 14.2; h12: 100 yards (10).
    return [
        player(1, "P q", line(stats or {"24": 60.0}, total)),
        player(2, "P h12", line({"24": 100.0}, 10.0)),
    ]


_INDEX = SleeperIndex(
    [
        SleeperPlayer("q", "P q", RB, "ATL", espn_id=1),
        SleeperPlayer("h12", "P h12", RB, "BUF", espn_id=2),
        SleeperPlayer("h8", "P h8", RB, "CHI", espn_id=3),
        SleeperPlayer("free", "P free", RB, "HOU", espn_id=4),
    ]
)


def _service(
    *, espn: _Espn | None = None, index: SleeperIndex | None = _INDEX, wait: float = 3.0
) -> tuple[WaiverService, EspnProjections | None]:
    clock = [q.KICKOFF - timedelta(days=1)]
    client = _Client(_rows())
    lines = q._Lines(clock, {"ATL": q.KICKOFF})
    projections = None if espn is None else EspnProjections(espn, wait_seconds=wait)
    average = (
        None
        if projections is None
        else SleeperAverage(projections, lambda: _List(index), wait_seconds=wait)  # type: ignore[arg-type,return-value]
    )
    service = WaiverService(
        client,  # type: ignore[arg-type]
        in_season_form=False,
        clock=lambda: clock[0],
        lines=lines,  # type: ignore[arg-type]
        average=average,
    )
    return service, projections


def _lineup(service: WaiverService) -> Any:
    return asyncio.run(LineupService(service).week("1", "me"))


def test_the_lineup_uses_the_average_and_marks_the_week() -> None:
    service, _ = _service(espn=_Espn(_espn_rows()))
    week = _lineup(service)
    assert week.averaged
    assert week.players["h12"].this_week == pytest.approx((12.0 + 10.0) / 2)
    assert week.players["h12"].averaged
    # Not in ESPN's list, or the row has no stats: Sleeper's number alone.
    assert week.players["h8"].this_week == 8.0
    assert not week.players["h8"].averaged
    assert week.players["free"].this_week == 3.0


def test_a_questionable_player_is_marked_down_once_after_averaging() -> None:
    service, _ = _service(espn=_Espn(_espn_rows()))
    week = _lineup(service)
    player = week.players["q"]
    assert player.this_week == pytest.approx((14.2 + 6.0) / 2)  # 10.1, shown as such
    assert player.share == 0.63  # the mark-down, applied once
    assert player.counted == pytest.approx(10.1 * 0.63)
    plain = _lineup(_service()[0]).players["q"]
    assert (plain.this_week, plain.share) == (pytest.approx(14.2), 0.63)


def test_the_tab_and_the_alert_read_the_same_week() -> None:
    service, _ = _service(espn=_Espn(_espn_rows()))
    first, second = _lineup(service), asyncio.run(LineupService(service).week("1", "me"))
    assert first.players == second.players
    assert first.averaged
    assert second.averaged


def test_the_tab_says_so_only_when_the_average_was_used() -> None:
    averaged = _lineup(_service(espn=_Espn(_espn_rows()))[0])
    assert AVERAGED_NOTE in lineup_out(averaged).notes
    plain = _lineup(_service()[0])
    assert AVERAGED_NOTE not in lineup_out(plain).notes
    assert not plain.averaged


@pytest.mark.parametrize(
    "espn",
    [
        _Espn([]),  # an empty answer: changed shape
        _Espn(_espn_rows(), fail=True),  # ESPN down
        _Espn(_espn_rows(), delay=0.5),  # slower than the wait
    ],
    ids=["changed-shape", "down", "slow"],
)
def test_espn_failing_gives_todays_lineup_exactly(espn: _Espn) -> None:
    week = _lineup(_service(espn=espn, wait=0.1)[0])
    base = _lineup(_service()[0])
    assert week.players == base.players
    assert not week.averaged
    assert AVERAGED_NOTE not in lineup_out(week).notes


def test_a_player_espn_has_no_number_for_keeps_sleepers() -> None:
    week = _lineup(_service(espn=_Espn(_espn_rows(total=0.0, stats={})))[0])
    base = _lineup(_service()[0])
    assert week.players["q"] == base.players["q"]  # ESPN's 0 is "not known"
    assert week.players["h12"].averaged  # the others still are


def test_a_slow_espn_never_holds_an_answer_past_the_wait() -> None:
    service, _ = _service(espn=_Espn(_espn_rows(), delay=30.0), wait=0.2)

    async def go() -> float:
        loop = asyncio.get_running_loop()
        started = loop.time()
        await LineupService(service).week("1", "me")
        return loop.time() - started

    assert asyncio.run(go()) < 2.0


def test_no_player_list_means_sleepers_alone() -> None:
    service, projections = _service(espn=_Espn(_espn_rows()), index=None)
    assert _lineup(service).players == _lineup(_service()[0]).players
    assert projections is not None
    assert projections.reads == 0


def test_the_switch_off_changes_nothing() -> None:
    off, _ = _service()  # no average wired, as when the setting is off
    on, _ = _service(espn=_Espn(_espn_rows()))
    assert _lineup(off).players["h12"].this_week == 12.0
    assert _lineup(on).players["h12"].this_week != 12.0


def test_waivers_and_trades_keep_sleepers_number_with_the_switch_on_or_off() -> None:
    off, _ = _service()
    on, projections = _service(espn=_Espn(_espn_rows()))
    rosters = asyncio.run(on.client.get_raw("/x/rosters"))

    def read(service: WaiverService) -> Any:
        return asyncio.run(service.league_players({}, "2026", 16, rosters))[0]

    assert read(on) == read(off)
    assert not any(p.averaged for p in read(on).values())
    assert projections is not None
    assert projections.reads == 0
    on_advice = asyncio.run(on.advice("1", "me"))
    off_advice = asyncio.run(off.advice("1", "me"))
    assert [(p.player_id, p.this_week) for p in on_advice.roster] == [
        (p.player_id, p.this_week) for p in off_advice.roster
    ]


def test_many_leagues_cause_one_espn_read() -> None:
    espn = _Espn(_espn_rows(), delay=0.05)
    service, projections = _service(espn=espn)

    async def go() -> None:
        lineups = LineupService(service)
        await asyncio.gather(*(lineups.week("1", "me") for _ in range(12)))

    asyncio.run(go())
    assert espn.calls == 1
    assert projections is not None
    assert projections.reads == 1


def test_a_read_for_another_week_is_not_used() -> None:
    stale = EspnWeek(2026, 15, {1: espn_line(1, RB, RB_ESPN)})
    average = SleeperAverage(
        EspnProjections(),
        lambda: _List(_INDEX),  # type: ignore[arg-type,return-value]
    )

    async def fake(season: int, week: int) -> EspnWeek:
        return stale

    average._espn.week = fake  # type: ignore[method-assign]
    players = {"q": live("q", RB, 5.0)}
    got = asyncio.run(average.apply(players, [], "2026", 16, table()))
    assert got is players  # handed back as it was


def test_the_season_must_be_a_season() -> None:
    average = SleeperAverage(EspnProjections(), lambda: None)
    players = {"q": live("q", RB, 5.0)}
    assert asyncio.run(average.apply(players, [], "", 16, table())) is players


def test_espn_and_sleeper_agree_on_the_parse_of_a_real_shaped_answer() -> None:
    week = parse(json.dumps({"players": _espn_rows()}).encode(), 2026, 16)
    assert {p.name for p in week.players.values()} == {"P q", "P h12"}


# ---- review of PR 746 ------------------------------------------------------------------
def test_a_slow_espn_with_a_copy_in_hand_still_averages() -> None:
    espn = _Espn(_espn_rows())
    clock = [1000.0]
    projections = EspnProjections(espn, monotonic=lambda: clock[0], wait_seconds=0.2)
    average = SleeperAverage(projections, lambda: _List(_INDEX), wait_seconds=0.2)  # type: ignore[arg-type,return-value]
    service = WaiverService(
        _Client(_rows()),  # type: ignore[arg-type]
        in_season_form=False,
        clock=lambda: q.KICKOFF - timedelta(days=1),
        lines=q._Lines([q.KICKOFF - timedelta(days=1)], {"ATL": q.KICKOFF}),  # type: ignore[arg-type]
        average=average,
    )
    first = _lineup(service)
    assert first.averaged
    clock[0] += 11 * 60  # the copy is 11 minutes old; ESPN is now slow
    espn.delay = 30.0
    again = _lineup(service)
    assert again.averaged  # the copy it holds, not Sleeper's alone
    assert again.players["h12"].this_week == first.players["h12"].this_week


def test_the_stand_in_forecast_is_left_alone() -> None:
    from tests.unit import test_waiver_stand_in as si

    client = si._Client()
    client.week_rows = None  # Sleeper's week is broken, so the owner gets the stand-in
    espn = _Espn(_espn_rows())
    average = SleeperAverage(
        EspnProjections(espn),
        lambda: _List(_INDEX),  # type: ignore[arg-type,return-value]
    )
    import tempfile
    from pathlib import Path

    with tempfile.TemporaryDirectory() as tmp:
        stand_in = si._stand_in(Path(tmp), client)
        service = WaiverService(
            client,  # type: ignore[arg-type]
            in_season_form=False,
            stand_in=stand_in,
            average=average,
        )
        players, _, _, _, source = asyncio.run(
            service.league_players({}, si.SEASON, si.WEEK, owner=True, average=True)
        )
    assert source == "own"
    assert not any(p.averaged for p in players.values())
    assert espn.calls == 0


def test_the_server_wires_the_average_to_its_own_player_list() -> None:
    from ontheclock.api.waivers import get_waivers_of
    from ontheclock.config import Settings
    from ontheclock.main import create_app

    app = create_app(Settings(_env_file=None, sleeper_projection_average=True))
    app.state.sleeper_client = _Client(_rows())
    marker = _List(_INDEX)
    app.state.advice = type("A", (), {"players": marker})()
    average = get_waivers_of(app)._average
    assert isinstance(average, SleeperAverage)
    assert average._players() is marker  # type: ignore[comparison-overlap]  # the app's own list, found
    app.state.advice = None
    assert average._players() is None  # no advice service yet: no list, no average
    off = create_app(Settings(_env_file=None, sleeper_projection_average=False))
    off.state.sleeper_client = _Client(_rows())
    assert get_waivers_of(off)._average is None


def test_once_sign_up_is_open_only_the_operator_gets_espns_number() -> None:
    service, _ = _service(espn=_Espn(_espn_rows()))
    lineups = LineupService(service, espn_for_all=False)
    other = asyncio.run(lineups.week("1", "me"))
    operator = asyncio.run(lineups.week("1", "me", operator=True))
    assert not other.averaged
    assert other.players["h12"].this_week == 12.0
    assert operator.averaged
    assert operator.players["h12"].this_week == pytest.approx((12.0 + 10.0) / 2)
    # Shared by every account (the playoff odds): Sleeper's number.
    assert not any(w.averaged for w in asyncio.run(lineups.team_weeks("1")).values())


@pytest.mark.parametrize("operator", [False, True])
def test_the_alert_reads_the_same_number_as_the_page(operator: bool) -> None:
    service, _ = _service(espn=_Espn(_espn_rows()))
    seen: list[bool] = []

    class _Lineups(LineupService):
        async def week(self, *args: Any, **kwargs: Any) -> Any:
            week = await super().week(*args, **kwargs)
            seen.append(week.averaged)
            return week

    reader = SleeperReader(
        service,
        _Lineups(service, espn_for_all=False),
        clock=lambda: q.KICKOFF - timedelta(days=1),
        operator=lambda _: operator,
    )
    asyncio.run(reader(1, League("sleeper", "1", "me"), slate(BUF=SUNDAY)))
    assert seen == [operator]


@pytest.mark.parametrize(("signup", "for_all"), [("invite", True), ("open", False)])
def test_the_page_follows_the_sign_up_setting(signup: str, for_all: bool) -> None:
    service, _ = _service()
    state = SimpleNamespace(waivers=service, settings=SimpleNamespace(signup=signup))
    request = SimpleNamespace(app=SimpleNamespace(state=state))
    assert get_lineups(request)._espn_for_all is for_all  # type: ignore[arg-type]


# ---- the number the Waivers tab prints (issue #1470) ------------------------------------
def _shown(service: WaiverService) -> dict[str, LivePlayer]:
    return asyncio.run(service.shown_numbers("1", 2026, 16))


def test_the_waivers_tab_prints_the_lineups_number_for_every_rostered_player() -> None:
    service, _ = _service(espn=_Espn(_espn_rows()))
    lineup = _lineup(service)  # Lineup first: its copy of ESPN's week is the one used
    advised = asyncio.run(service.advice("1", "me"))
    shown = _shown(service)
    assert advised.roster
    assert shown["q"].averaged
    listed = [p for p in advised.roster if p.player_id in lineup.players]
    assert {p.player_id for p in listed} >= {"q", "h12", "h8"}
    for player in listed:
        theirs = lineup.players[player.player_id]
        printed = shown_of(shown.get(player.player_id, player))
        assert printed == shown_of(theirs), player.player_id


def test_the_waivers_tab_never_reads_espn_itself() -> None:
    espn = _Espn(_espn_rows())
    service, projections = _service(espn=espn)
    assert _shown(service) == {}
    assert espn.calls == 0
    assert projections is not None
    assert projections.reads == 0


def test_no_number_is_printed_with_the_average_off() -> None:
    assert _shown(_service()[0]) == {}


@pytest.mark.parametrize("espn", [_Espn(_espn_rows(), fail=True), _Espn([])], ids=["down", "odd"])
def test_espn_unreadable_leaves_sleepers_number(espn: _Espn) -> None:
    service, _ = _service(espn=espn)
    _lineup(service)
    assert _shown(service) == {}
