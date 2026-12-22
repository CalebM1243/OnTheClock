"""A made-up league for the weekly stand-in: two teams, a few players, two seasons."""

from __future__ import annotations

from dataclasses import replace
from datetime import date, timedelta

from ontheclock.waivers.own_week.data import Game, Injury, Inputs, Line, Roster, Season, Snap

YEAR = 2025
PLAYERS = {
    # gsis: (team, position, preseason rank)
    "q1": ("AAA", "QB", 3.0),
    "q2": ("AAA", "QB", 30.0),
    "r1": ("AAA", "RB", 5.0),
    "w1": ("AAA", "WR", 8.0),
    "w2": ("AAA", "WR", 40.0),
    "q3": ("BBB", "QB", 10.0),
    "r2": ("BBB", "RB", 20.0),
    "t1": ("BBB", "TE", 4.0),
}
WEEKS = 8


def sleeper(player: str) -> str:
    return "s-" + player


def _line(player: str, week: int, scale: float = 1.0) -> Line:
    team, position, _ = PLAYERS[player]
    opponent = "BBB" if team == "AAA" else "AAA"
    base = (len(player) + week % 3 + int(player[1:]) * 2) * scale
    return Line(
        week,
        player,
        team,
        opponent,
        position,
        ppr=base,
        interceptions=1.0 if position == "QB" else 0.0,
        attempts=30.0 if position == "QB" and player != "q2" else 0.0,
        carries=12.0 if position == "RB" else 1.0,
        targets=7.0 if position in ("WR", "TE") else 2.0,
        sacks=2.0 if position == "QB" else 0.0,
        epa=(week % 4) - 1.0 if position == "QB" else 0.0,
    )


def _season(year: int, weeks: int) -> Season:
    lines = [_line(p, w) for w in range(1, weeks + 1) for p in PLAYERS if p != "q2"]
    return Season(
        year,
        lines,
        {(x.week, x.player): (x.ppr * 0.9, x.team) for x in lines},
        [
            Snap(x.week, "pfr-" + x.player, x.team, x.position, 40.0, 0.5 + 0.03 * x.week)
            for x in lines
        ],
    )


def games(weeks: int = WEEKS) -> list[Game]:
    out = []
    for week in range(1, weeks + 1):
        day = date(YEAR, 9, 7) + timedelta(weeks=week - 1)
        for team, other, sign, qb in (("AAA", "BBB", 1, "q1"), ("BBB", "AAA", -1, "q3")):
            out.append(
                Game(
                    week,
                    team,
                    other,
                    day,
                    home=sign == 1,
                    spread=sign * 3.0,
                    total=44.0 + week,
                    wind=12.0,
                    temp=40.0,
                    qb=qb,
                )
            )
    return out


def rosters(weeks: int = WEEKS) -> list[Roster]:
    return [
        Roster(
            week,
            player,
            team,
            position,
            "ACT",
            pfr_id="pfr-" + player,
            sleeper_id=sleeper(player),
            birth_date=date(1998, 1, 1),
            entry_year=2021,
            draft_number=50.0,
        )
        for week in range(1, weeks + 1)
        for player, (team, position, _) in PLAYERS.items()
    ]


def inputs(weeks: int = WEEKS) -> Inputs:
    return Inputs(
        season=_season(YEAR, weeks),
        earlier=[_season(YEAR - 1, 6)],
        games=games(weeks),
        rosters=rosters(weeks),
        injuries=[Injury(w, "w2", "", "Full Participation") for w in range(1, weeks + 1)],
        ranks={p: rank for p, (_, _, rank) in PLAYERS.items()},
        sleeper_ids={p: sleeper(p) for p in PLAYERS},
        positions={p: position for p, (_, position, _) in PLAYERS.items()},
        pfr_ids={p: "pfr-" + p for p in PLAYERS},
    )


def scrambled(before: Inputs, week: int) -> Inputs:
    """Every row of ``week`` and later changed, except line, injury report and roster of
    ``week`` itself."""
    season = before.season
    lines = [_line(x.player, x.week, 9.0) if x.week >= week else x for x in season.lines]
    return replace(
        before,
        season=Season(
            season.year,
            lines,
            {k: ((99.0, v[1]) if k[0] >= week else v) for k, v in season.expected.items()},
            [replace(s, share=1.0, snaps=99.0) if s.week >= week else s for s in season.snaps],
        ),
        games=[
            replace(g, qb="q2", wind=40.0, temp=-5.0)
            if g.week == week
            else replace(g, qb="q2", wind=40.0, temp=-5.0, spread=20.0, total=70.0)
            if g.week > week
            else g
            for g in before.games
        ],
        rosters=[
            replace(r, team="BBB", status="RES") if r.week > week else r for r in before.rosters
        ],
        injuries=[
            Injury(i.week, i.player, "Out", "") if i.week > week else i for i in before.injuries
        ],
    )
