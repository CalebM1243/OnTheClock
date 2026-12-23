"""The reported-only row of issue #795: the ESPN waiver package under ESPN's stock rules,
against today's ESPN advice and against the managers' real rosters. It decides nothing.

Rows, in points a week over the competitive managers' seats in question 7's leagues that
fit ESPN's stock league (:func:`~.espn_replay.fits`):

1. the package minus today's advice, every seat;
2. today's advice and the package, each minus the manager's real roster played with our
   lineup rule, only in leagues that really play a kicker and a defense;
3. the dummy (the package with the rostered shares dealt among the week's players) minus
   today's advice.

The module is read-only over the run's other rows and never raises into them."""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from typing import Any

from ontheclock.backtest.in_season import ranges
from ontheclock.backtest.in_season.version import espn_replay as er
from ontheclock.backtest.in_season.version import league as lg
from ontheclock.backtest.in_season.version import report
from ontheclock.backtest.in_season.version.tables import WEEKS, Table
from ontheclock.inseason.seasons import LeagueSeason
from ontheclock.waivers.replay import ReplayError, ReplayLeague

TODAY, PACKAGE, DUMMY, MANAGER = "ESPN today", "ESPN package", "dummy", "manager"
PRICE = 4.0
"""Points a swap's gain is lowered by for a player every league rosters."""
LEG_OFFSET = lg.LEG_OFFSET


def regular_of(league: LeagueSeason) -> int:
    return int(league.settings.get("playoff_week_start") or 15) - 1


def count_row(league: LeagueSeason, table: Table) -> dict[str, Any] | None:
    """The league's counts for the crowd, or ``None`` when it isn't one of the season's
    redraft leagues."""
    if lg.unfit(league, league.season) is not None:
        return None
    return er.count_league(league, table, regular_of(league))


def versions(found: lg.Scoring, crowd: er.Crowd, *, own_numbers: bool = False) -> list[er.Package]:
    """Today's advice, the package and the dummy. ``own_numbers``: no Sleeper number at
    the Sunday look, on any of them."""
    sun = found.own if own_numbers else found.sun
    package = er.EspnHelper(
        min_gain=2.0, max_moves=4, price=PRICE, share=lambda p, w: crowd.share(w, p)
    )
    dealt = er.EspnHelper(
        min_gain=2.0, max_moves=4, price=PRICE, share=lambda p, w: crowd.dealt(w, p)
    )
    return [
        er.Package(TODAY, er.EspnHelper(min_gain=6.0, max_moves=2), found.wed, sun),
        er.Package(PACKAGE, package, found.new, sun, backup=True),
        er.Package(DUMMY, dealt, found.new, sun, backup=True),
    ]


def league_rows(
    league: LeagueSeason,
    season: lg.Season,
    scorings: lg.Scorings,
    crowd: er.Crowd,
    *,
    own_numbers: bool = False,
) -> dict[str, Any]:
    """``{"seats": [...]}`` for a league that fits ESPN's stock rules and has competitive
    seats, else ``{"skipped": why}``. A seat holds, for each arm, each starter's points a
    week and number of starts, and whether the league really plays a kicker and a defense."""
    if (why := lg.unfit(league, season.year)) is not None:
        return {"skipped": why}
    if not er.fits(league):
        return {"skipped": "not ESPN's shape"}
    regular = regular_of(league)
    off = lg._points_off(league, season.table, regular)
    if off is None or off > lg.POINTS_OFF:
        return {"skipped": "points don't match"}
    espn = er.as_espn(league)
    found = scorings(espn)
    try:
        replay = ReplayLeague.build(espn, found.stats, leg_offset=LEG_OFFSET)
    except (ReplayError, ValueError):
        return {"skipped": "season can't be read"}
    seats = lg.competitive(league, season, found.stats, replay.initial)
    if not seats:
        return {"skipped": "no competitive seat"}
    weeks = tuple(range(1, min(regular, WEEKS) + 1))
    world = er.EspnWorld(espn, season.table)
    held = {(t.roster_id, w.week): t for w in league.weeks for t in w.teams}
    scored: dict[tuple[int, str], float] = {}

    def points(week: int, player: str) -> float:
        if (value := scored.get((week, player))) is None:
            value = scored[week, player] = found.stats.week_points(week).get(player, 0.0)
        return value

    both = er.has_kicker_and_defense(league)
    arms_of = versions(found, crowd, own_numbers=own_numbers)
    out = []
    for seat in seats:
        team = er.EspnSeat(
            season.table, world, replay, seat, weeks, crowd=crowd,
            reports=season.reports, lines=season.lines, number=found.number,
        )  # fmt: skip
        real = {
            w: {p for p in t.starters if p != "0"}
            if (t := held.get((seat, w))) and t.starters
            else set()
            for w in weeks
        }
        played = [w for w in weeks if real[w]]
        if not played:
            continue
        arms: dict[str, dict[str, float]] = {}
        starts: dict[str, dict[str, int]] = {}
        moves: dict[str, int] = {}
        for version in arms_of:
            started = team.play(version)
            arms[version.name], starts[version.name] = lg._season(started, played, points)
            moves[version.name] = sum(
                n
                for k, n in team.counts.items()
                if k.split()[0] in ("WED", "SUN") and "lost" not in k
            )
        arms[MANAGER], starts[MANAGER] = lg._season(team.manager(), played, points)
        players = sorted({p for a in starts.values() for p in a})
        out.append(
            {
                "seat": seat,
                "weeks": len(played),
                "arms": arms,
                "starts": starts,
                "positions": {
                    p: q.value for p in players if (q := found.stats.positions.get(p)) is not None
                },
                "moves": moves,
                "kicker_and_defense": both,
            }
        )
    return {"seats": out}


def _only(
    rows: Sequence[Mapping[str, Any]], keep: Callable[[Mapping[str, Any]], bool]
) -> list[dict[str, Any]]:
    return [
        {"league": row["league"], "seats": [s for s in row.get("seats", ()) if keep(s)]}
        for row in rows
    ]


def text(rows: Sequence[Mapping[str, Any]], *, sealed: bool, own_numbers: bool = False) -> str:
    everyone = report.seats(rows)
    if not everyone.results:
        raise SystemExit("#795: no league had a competitive seat: no row")
    both = report.seats(_only(rows, lambda s: bool(s.get("kicker_and_defense"))))
    kind = "sealed" if sealed else "tune"
    leagues = len({r.league for r in everyone.results})
    gain = report.difference(everyone, PACKAGE, TODAY)
    today = report.difference(both, TODAY, MANAGER)
    package = report.difference(both, PACKAGE, MANAGER)
    dummy = report.difference(everyone, DUMMY, TODAY)
    shares = report.difference(everyone, PACKAGE, DUMMY)
    seats_both = len(both.results)
    leagues_both = len({r.league for r in both.results})
    own = "; no Sleeper number at the Sunday look, on either side" if own_numbers else ""
    out = [
        "Reported only (#795): the ESPN waiver package on ESPN's stock rules (decides nothing)",
        f"   {len(everyone.results)} competitive seats in {leagues} {kind} leagues"
        f" that fit ESPN's league{own}; points a week",
        f"   1. package minus today's advice: {_text(gain)}",
        f"   2. over the leagues with a kicker and a defense ({seats_both} seats in"
        f" {leagues_both} leagues), each minus the manager's real roster played with our lineup:",
        f"      today's advice {_text(today)}",
        f"      the package {_text(package)}",
        f"   3. dummy minus today's advice: {_text(dummy)}",
        "      the dummy keeps the floor of 2, the new forecast and the backup claims and deals"
        " only the rostered shares among the week's players, so it is not a zero check:"
        " it asks whether the shares matter",
        f"   4. package minus dummy (what the real shares add): {_text(shares)}",
        f"   moves a season: today {_moves(rows, TODAY)}, the package {_moves(rows, PACKAGE)}",
        "   no 2026 result builds or reopens the package by itself; it counts only pooled with"
        " 2027, under a rule written before 2027 is read\n",
    ]
    return "\n".join(out)


def _text(found: ranges.Estimate) -> str:
    if found is ranges.NOTHING:
        return "no range"
    return f"{found.text()}; smallest effect seen four times in five {found.smallest_effect:.2f}"


def _moves(rows: Sequence[Mapping[str, Any]], arm: str) -> str:
    found = [s["moves"][arm] for row in rows for s in row.get("seats", ()) if arm in s["moves"]]
    return f"{sum(found) / len(found):.1f}" if found else "none"
