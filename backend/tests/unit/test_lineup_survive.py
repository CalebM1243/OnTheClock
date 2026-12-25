"""The Lineup tab in a guillotine league: the chance to survive the week (docs/LINEUP.md)."""

from __future__ import annotations

import json
import random
import time
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest

from ontheclock.api.lineup import lineup_out
from ontheclock.domain.enums import Position, RosterSlot
from ontheclock.lineups.advice import MIN_GAIN, advise
from ontheclock.lineups.league import Knockout, LineupTeam, LineupWeek, Live
from ontheclock.lineups.live import live_week
from ontheclock.lineups.odds import Spread, player_spread, total, win_chance
from ontheclock.lineups.survive import Survival, capped, out_chances
from ontheclock.waivers.live import LivePlayer
from ontheclock.waivers.matchup import Game, WeekLines
from tests.unit.test_lineup_api import _api, _espn, _week
from tests.unit.test_waiver_espn import LEAGUE as ESPN_LEAGUE

SEATS = (RosterSlot.QB, RosterSlot.RB, RosterSlot.RB, RosterSlot.WR, RosterSlot.WR)
SHAPE = (Position.QB, Position.RB, Position.RB, Position.WR, Position.WR)


def player(pid: str, position: Position, points: float) -> LivePlayer:
    return LivePlayer(pid, pid, position, "KC", None, points, points)


def league(
    mine: list[float],
    rivals: list[list[float]],
    *,
    bench: tuple[tuple[Position, float], ...] = (),
    set_to: tuple[str, ...] | None = None,
) -> LineupWeek:
    players: dict[str, LivePlayer] = {}

    def team(tid: str, points: list[float]) -> LineupTeam:
        ids = tuple(f"{tid}-{i}" for i in range(len(points)))
        for pid, position, value in zip(ids, SHAPE, points, strict=False):
            players[pid] = player(pid, position, value)
        return LineupTeam(tid, f"Team {tid}", ids, ids)

    me = team("me", mine)
    others = tuple(team(f"r{i}", points) for i, points in enumerate(rivals))
    extra = tuple(f"bench-{i}" for i in range(len(bench)))
    for pid, (position, value) in zip(extra, bench, strict=True):
        players[pid] = player(pid, position, value)
    starters = me.starters if set_to is None else set_to
    me = LineupTeam("me", "Mine", me.active + extra, starters)
    return LineupWeek(9, SEATS, players, me, None, knockout=Knockout(others))


EVEN = [18.0, 12.0, 11.0, 13.0, 10.0]


def spreads(points: list[float]) -> Spread:
    return total(player_spread(p, v) for p, v in zip(SHAPE, points, strict=False))


def test_four_equal_teams_each_risk_a_quarter() -> None:
    survive = advise(league(EVEN, [EVEN, EVEN, EVEN])).survive
    assert survive is not None
    assert survive.teams_left == 4
    assert [r.chance_out for r in survive.teams] == pytest.approx([0.25] * 4, abs=0.001)
    assert survive.chance_set == pytest.approx(0.75, abs=0.001)
    assert survive.teams[0].mine  # ties list my team first


@pytest.mark.parametrize(
    "theirs",
    [
        EVEN,
        [25.0, 16.0, 14.0, 15.0, 12.0],
        [12.0, 6.0, 5.0, 4.0, 3.0],
        [18.0, 12.0, 0.0, 13.0, 9.0],
    ],
)
def test_two_teams_is_the_ordinary_win_chance(theirs: list[float]) -> None:
    survive = advise(league(EVEN, [theirs])).survive
    assert survive is not None
    win = win_chance(spreads(EVEN), spreads(theirs))
    assert survive.chance_set == pytest.approx(win, abs=0.001)
    mine = next(r for r in survive.teams if r.mine)
    assert mine.chance_out == pytest.approx(1 - win, abs=0.001)
    assert sum(r.chance_out for r in survive.teams) == pytest.approx(1.0, abs=0.001)


@pytest.mark.parametrize("seed", range(20))
def test_chances_of_going_out_add_up(seed: int) -> None:
    rng = random.Random(seed)  # noqa: S311
    teams = [
        Spread(rng.uniform(0, 160), rng.choice([0.0, 2.0, rng.uniform(1, 600)]))
        for _ in range(rng.randint(2, 18))
    ]
    found = out_chances(teams)
    assert all(0 <= c <= 1 for c in found)
    assert sum(found) == pytest.approx(1.0, abs=0.003)


def test_lineups_that_cannot_score_share_the_risk() -> None:
    assert out_chances([Spread(0, 0)] * 3) == pytest.approx([1 / 3] * 3, abs=0.001)
    assert out_chances([Spread(90, 200)]) == [0.0]
    assert Survival([]).chance(Spread(0, 0)) == 1.0


@pytest.mark.parametrize("seed", range(10))
def test_an_empty_seat_is_never_as_safe_as_somebody_in_it(seed: int) -> None:
    rng = random.Random(seed)  # noqa: S311
    for _ in range(200):
        rivals = [
            Spread(rng.uniform(20, 120), rng.uniform(20, 500)) for _ in range(rng.randint(1, 17))
        ]
        lineup = [
            capped(player_spread(rng.choice(SHAPE), rng.uniform(0.5, 25)))
            for _ in range(rng.randint(1, 8))
        ]
        position = rng.choice([*Position])
        # Down to a tenth of a point, where an uncapped spread would break this.
        extra = capped(player_spread(position, rng.choice([0.1, 0.5, 2.0, rng.uniform(0.1, 25)])))
        survival = Survival(rivals)
        without, with_him = survival.chance(total(lineup)), survival.chance(total([*lineup, extra]))
        assert with_him >= without
        if 1e-6 < without < 1 - 1e-6:
            assert with_him > without


def test_an_empty_starter_is_listed_first_with_what_it_costs() -> None:
    week = league(
        [18.0, 12.0, 0.0, 13.0, 10.0],
        [EVEN, EVEN, EVEN],
        bench=((Position.RB, 9.0),),
    )
    advice = advise(week)
    assert advice.survive is not None
    assert (advice.odds_set, advice.odds_best) == (None, None)
    [hole] = advice.holes
    assert hole.fix is not None
    assert hole.fix.odds is not None
    assert hole.fix.odds > 0
    survive = advice.survive
    assert survive.chance_set is not None
    assert survive.chance_best is not None
    assert survive.chance_best - survive.chance_set == pytest.approx(hole.fix.odds)
    assert survive.teams[0].mine  # the most likely to go out


@pytest.mark.parametrize(
    ("back", "rival", "catcher", "passer", "kind"),
    [
        # Well behind: the quarterback's wider range is the better bet.
        (14.0, 22.0, 9.0, 8.99, "more upside"),
        # Well ahead: the steadier receiver is.
        (30.0, 11.0, 8.99, 9.0, "safer"),
    ],
)
def test_an_upside_swap_is_judged_on_survival(
    back: float, rival: float, catcher: float, passer: float, kind: str
) -> None:
    players = {
        "back": player("back", Position.RB, back),
        "catcher": player("catcher", Position.WR, catcher),
        "passer": player("passer", Position.QB, passer),
        "theirs": player("theirs", Position.RB, rival),
        "catch": player("catch", Position.WR, rival),
    }
    best = "catcher" if catcher > passer else "passer"
    mine = LineupTeam("me", "Mine", ("back", "catcher", "passer"), ("back", best), True)
    them = LineupTeam("r", "Them", ("theirs", "catch"), ("theirs", "catch"))
    seats = (RosterSlot.RB, RosterSlot.SUPER_FLEX)
    advice = advise(LineupWeek(9, seats, players, mine, None, knockout=Knockout((them,))))
    assert advice.upside is not None
    assert advice.upside.kind == kind
    assert advice.upside.swap.odds is not None
    assert advice.upside.swap.odds >= MIN_GAIN


def test_a_rivals_gap_gets_a_second_number_and_unsent_lineups_are_said() -> None:
    week = league(EVEN, [EVEN, EVEN])
    assert week.knockout is not None
    gap, unsent = week.knockout.rivals
    gap = LineupTeam(gap.team_id, gap.label, gap.active, (*gap.active[:4], "0"))
    unsent = LineupTeam(unsent.team_id, unsent.label, unsent.active, None)
    week = LineupWeek(9, SEATS, week.players, week.mine, None, knockout=Knockout((gap, unsent)))
    advice = advise(week)
    survive = advice.survive
    assert survive is not None
    assert survive.chance_best is not None
    assert survive.chance_if_they_fix is not None
    assert survive.chance_if_they_fix < survive.chance_best
    assert survive.teams[0].team == gap.label
    assert "1 team's set lineup wasn't sent: the best lineup is assumed." in advice.notes


def _rival(
    players: dict[str, LivePlayer], tid: str, starters: list[float], bench_receiver: float
) -> LineupTeam:
    """A rival starting ``starters`` seat by seat (0: the seat is left empty) with one
    more receiver on the bench."""
    ids = tuple(f"{tid}-{i}" for i in range(len(starters)))
    for pid, position, value in zip(ids, SHAPE, starters, strict=True):
        players[pid] = player(pid, position, value)
    spare = f"{tid}-spare"
    players[spare] = player(spare, Position.WR, bench_receiver)
    set_to = tuple(pid if value else "0" for pid, value in zip(ids, starters, strict=True))
    return LineupTeam(tid, tid, (*ids, spare), set_to)


def test_a_full_lineup_that_is_not_the_best_is_no_gap() -> None:
    week = league(EVEN, [])
    players = dict(week.players)
    poor = _rival(players, "poor", [18.0, 12.0, 11.0, 13.0, 4.0], 15.0)
    survive = advise(
        LineupWeek(9, SEATS, players, week.mine, None, knockout=Knockout((poor,)))
    ).survive
    assert survive is not None
    assert survive.chance_if_they_fix is None


def test_only_rivals_with_a_gap_are_taken_to_improve() -> None:
    week = league([18.0, 12.0, 0.0, 13.0, 10.0], [], bench=((Position.RB, 9.0),))
    players = dict(week.players)
    gap = _rival(players, "gap", [18.0, 12.0, 11.0, 13.0, 0.0], 8.0)
    poor = _rival(players, "poor", [18.0, 12.0, 11.0, 13.0, 4.0], 15.0)
    survive = advise(
        LineupWeek(9, SEATS, players, week.mine, None, knockout=Knockout((gap, poor)))
    ).survive
    assert survive is not None
    gap_filled = spreads([18.0, 12.0, 11.0, 13.0, 8.0])
    poor_as_set = spreads([18.0, 12.0, 11.0, 13.0, 4.0])
    expected = Survival([gap_filled, poor_as_set]).chance(spreads([18.0, 12.0, 9.0, 13.0, 10.0]))
    assert survive.chance_if_they_fix == pytest.approx(expected, abs=1e-9)


def test_the_same_week_gives_the_same_answer_quickly() -> None:
    seats = (*SEATS, RosterSlot.TE, RosterSlot.FLEX, RosterSlot.K, RosterSlot.DEF)
    positions = [Position.QB, Position.RB, Position.WR, Position.TE, Position.K, Position.DEF]
    rng = random.Random(7)  # noqa: S311
    players: dict[str, LivePlayer] = {}
    teams = []
    for t in range(18):
        ids = []
        for i in range(18):
            pid = f"{t}-{i}"
            players[pid] = player(pid, positions[i % 6], rng.uniform(0, 22))
            ids.append(pid)
        teams.append(LineupTeam(str(t), f"Team {t}", tuple(ids), tuple(ids[:9])))
    week = LineupWeek(9, seats, players, teams[0], None, knockout=Knockout(tuple(teams[1:])))
    advise(week)  # warm the imports
    # This thread's CPU time, so other work on the runner doesn't count (wall-clock time
    # failed at 0.69 s on a busy one, 23 December). It takes about 0.05 s, and several
    # times that under coverage, which CI runs: the limit is for work that grows out of
    # hand, not for a slow runner.
    started = time.thread_time()
    first = advise(week)
    assert time.thread_time() - started < 1.0
    assert advise(week) == first


def _knockout_snapshot(**extra: Any) -> dict[str, Any]:
    return _espn(leagueType=6, **extra)


def test_an_espn_knockout_league_answers_with_survival() -> None:
    route = f"/api/v1/espn/leagues/{ESPN_LEAGUE}"
    with _api() as api:
        posted = api.post(f"{route}/waivers", content=json.dumps(_knockout_snapshot()))
        assert posted.status_code == 200
        body = api.get(f"{route}/lineup").json()
    assert (body["opponent"], body["noOdds"], body["oddsSet"]) == (None, None, None)
    survive = body["survive"]
    assert survive["teamsLeft"] == 2
    assert 0 <= survive["chanceSet"] <= survive["chanceBest"] <= 1
    assert [t["mine"] for t in survive["teams"]].count(True) == 1


def test_espn_knockout_reads_who_is_out() -> None:
    snapshot = _knockout_snapshot()
    snapshot["teams"][0]["eliminatedInWeek"] = 12
    week = _week(snapshot)
    assert (week.out, week.knockout) == (True, None)
    out = lineup_out(week)
    assert out.survive is None
    assert [out.holes, out.changes, out.close_calls, out.best] == [[], [], [], []]
    snapshot = _knockout_snapshot()
    snapshot["teams"][1]["eliminatedInWeek"] = 12
    week = _week(snapshot)
    assert week.knockout is not None
    assert (week.out, week.knockout.rivals, week.opponent) == (False, (), None)


def test_a_league_with_opponents_has_no_survival_key() -> None:
    body = lineup_out(_week(_espn())).model_dump_json(by_alias=True)
    assert "survive" not in body


def test_a_guillotine_league_follows_the_same_limit() -> None:
    week = league(EVEN, [EVEN, EVEN, EVEN], bench=((Position.WR, 10.9),))
    out = lineup_out(week)
    assert out.fine
    assert out.changes == []
    assert [c.points_change for c in out.close_calls][:1] == [0.9]
    assert out.survive is not None
    assert out.survive.chance_best > out.survive.chance_set


def played(
    week: LineupWeek,
    points: dict[str, float],
    pending: tuple[str, ...] = (),
    **live: Any,
) -> LineupWeek:
    """``week`` once games have started: ``points`` scored, ``pending`` still to finish."""
    share = {p: 0.5 if p in pending else 0.0 for p in points}
    said = Live(
        frozenset(points),
        share,
        points,
        scores=True,
        pending=frozenset(pending),
        **live,
    )
    return replace(week, live=said, scored=points)


def everyone(week: LineupWeek, each: dict[str, float]) -> dict[str, float]:
    """``each`` team's score, spread evenly over its starters."""
    assert week.knockout is not None
    return {
        p: each[team.team_id] / len(team.starters or ())
        for team in (week.mine, *week.knockout.rivals)
        for p in team.starters or ()
    }


def standings(week: LineupWeek) -> dict[str, tuple[float | None, int | None]]:
    survive = advise(week).survive
    assert survive is not None
    return {r.team_id: (r.points, r.left) for r in survive.teams}


def test_before_the_games_each_team_has_its_projection_and_no_score() -> None:
    survive = advise(league(EVEN, [EVEN, [1.0, 1.0, 1.0, 1.0, 1.0]])).survive
    assert survive is not None
    assert {r.team_id: (r.points, r.left) for r in survive.teams} == {
        "me": (None, None),
        "r0": (None, None),
        "r1": (None, None),
    }
    assert {r.team_id: r.projected for r in survive.teams} == pytest.approx(
        {"me": 64.0, "r0": 64.0, "r1": 5.0}
    )


def test_with_games_on_each_team_has_its_score_and_who_is_left() -> None:
    week = league(EVEN, [EVEN, EVEN])
    points = everyone(week, {"me": 50.0, "r0": 40.0, "r1": 30.0})
    on = played(week, points, pending=("me-0", "me-1", "r0-4"))
    assert standings(on) == {"me": (50.0, 2), "r0": (40.0, 1), "r1": (30.0, 0)}


def test_once_everyone_is_done_nobody_has_a_player_left() -> None:
    week = league(EVEN, [EVEN])
    done = played(week, everyone(week, {"me": 61.0, "r0": 80.0}))
    assert standings(done) == {"me": (61.0, 0), "r0": (80.0, 0)}
    survive = advise(done).survive
    assert survive is not None
    assert survive.chance_set == 0.0


@pytest.mark.parametrize("field", ["unscored", "ended"])
def test_an_old_read_settles_nothing_for_the_team_it_cuts_short(field: str) -> None:
    week = league(EVEN, [EVEN])
    points = everyone(week, {"me": 61.0, "r0": 80.0})
    cut: dict[str, Any] = {field: frozenset({"r0-0"})}
    old = played(week, points, **cut)
    assert standings(old) == {"me": (61.0, 0), "r0": (80.0, None)}


def test_without_scores_or_a_set_lineup_nothing_is_said() -> None:
    week = league(EVEN, [EVEN])
    unread = replace(week, live=Live(frozenset({"me-0"}), note="no scores"))
    assert standings(unread) == {"me": (None, None), "r0": (None, None)}
    assert week.knockout is not None
    unsent = replace(week, knockout=Knockout((replace(week.knockout.rivals[0], starters=None),)))
    assert standings(unsent)["r0"] == (None, None)


def test_the_last_week_is_the_league_s_to_say() -> None:
    week = league(EVEN, [EVEN])
    assert week.knockout is not None

    def says(of: LineupWeek) -> bool:
        survive = lineup_out(of).survive
        assert survive is not None
        return survive.last_week

    assert not says(week)
    last = replace(week, knockout=Knockout(week.knockout.rivals, last_week=True))
    assert says(last)
    snapshot = _knockout_snapshot()

    def espn() -> bool:
        knockout = _week(snapshot).knockout
        assert knockout is not None
        return bool(knockout.last_week)

    assert not espn()
    snapshot["finalScoringPeriod"] = snapshot["period"]
    assert espn()


def test_the_clock_says_who_is_still_to_play() -> None:
    week = league(EVEN, [EVEN])
    now = datetime(2026, 12, 20, 21, 0, tzinfo=UTC)
    early, late = now - timedelta(hours=8), now + timedelta(hours=3)
    players = {
        p: replace(x, team="KC" if p.endswith("0") else "SF") for p, x in week.players.items()
    }
    games = WeekLines(
        {"KC": Game(None, None, True, late), "SF": Game(None, None, True, early)}, now
    )
    scored = {p: 5.0 for p in players}
    live = live_week(replace(week, players=players, scored=scored), games, now).live
    assert live is not None
    assert live.pending == {"me-0", "r0-0"}


def test_a_starter_nobody_here_rates_leaves_open_who_is_left() -> None:
    week = league(EVEN, [EVEN])
    assert week.knockout is not None
    done = played(week, everyone(week, {"me": 61.0, "r0": 80.0}))
    rival = week.knockout.rivals[0]
    unknown = replace(rival, starters=(*(rival.starters or ())[:-1], "linebacker"))
    assert standings(replace(done, knockout=Knockout((unknown,))))["r0"][1] is None
    # ESPN's are left out of the starters before the advice, so the week says it.
    left_out = replace(done, knockout=Knockout((rival,), all_known=False))
    assert {left for _, left in standings(left_out).values()} == {None}

    snapshot = _knockout_snapshot()
    read = _week(snapshot).knockout
    assert read is not None
    assert read.all_known
    snapshot["teams"][0]["starters"] = [*(snapshot["teams"][0]["starters"] or []), 999999]
    read = _week(snapshot).knockout
    assert read is not None
    assert not read.all_known


def test_a_defender_starter_scores_but_leaves_open_who_is_left() -> None:
    week = league(EVEN, [EVEN])
    assert week.knockout is not None
    rival = week.knockout.rivals[0]
    with_lb = replace(
        rival,
        starters=(*(rival.starters or ())[:-1], "linebacker"),
        active=(*rival.active, "linebacker"),
    )
    now = datetime(2026, 12, 20, 21, 0, tzinfo=UTC)
    games = WeekLines({"KC": Game(None, None, True, now - timedelta(hours=8))}, now)
    players = {p: replace(x, team="KC") for p, x in week.players.items()}
    scored = {p: 5.0 for p in (*players, "linebacker")}
    over = live_week(
        replace(week, players=players, scored=scored, knockout=Knockout((with_lb,))), games, now
    )
    # His 5 points are in the score; the count isn't guessed.
    assert standings(over)["r0"] == (25.0, None)
    assert standings(over)["me"] == (25.0, 0)
