"""A made-up league for the weekly stand-in: two teams, a few players, two seasons."""

from __future__ import annotations

from dataclasses import replace
from datetime import date, timedelta

import pytest

from ontheclock.waivers.own_week import forecast, model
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


def rich_inputs() -> Inputs:
    """Ten weeks with a change of quarterback, a player who misses weeks and returns, a
    trade, a zero-point game, and more than 24 earlier games."""
    weeks = 10

    def lines(year: int, count: int) -> list[Line]:
        out = []
        for week in range(1, count + 1):
            for player in PLAYERS:
                # q1 is hurt in weeks 3-4; q2 starts then, and again from week 7
                qb_out = year == YEAR and (
                    (player == "q1" and (week in (3, 4) or week >= 7))
                    or (player == "q2" and week not in (3, 4) and week < 7)
                )
                if qb_out or (player == "q2" and year < YEAR):
                    continue
                if year == YEAR and player == "w1" and week in (4, 5):
                    continue
                x = _line(player, week, 1.0 + (week % 5) * 0.17 + (year - YEAR) * 0.05)
                if player == "q2":
                    x = replace(x, attempts=28.0, epa=4.0)
                if year == YEAR and player == "r2" and week >= 6:  # traded
                    x = replace(x, team="AAA", opponent="BBB")
                if year == YEAR and player == "t1" and week == 3:  # on the field, no stat
                    x = replace(x, ppr=0.0, carries=0.0, targets=0.0)
                out.append(x)
        return out

    def season(year: int, count: int) -> Season:
        held = lines(year, count)
        stats = [x for x in held if x.ppr or x.targets]
        return Season(
            year,
            stats,
            {(x.week, x.player): (x.ppr * 0.8 + x.week % 4, x.team) for x in stats},
            [
                Snap(x.week, "pfr-" + x.player, x.team, x.position, 40.0, 0.3 + 0.04 * x.week)
                for x in held
            ],
        )

    schedule = [
        replace(
            g,
            qb=("q2" if g.week in (3, 4) or g.week >= 7 else "q1") if g.team == "AAA" else "q3",
            dome=g.week == 8,
        )
        for g in games(weeks)
    ]
    squad = [
        replace(r, team="AAA") if r.player == "r2" and r.week >= 6 else r for r in rosters(weeks)
    ]
    squad = [replace(r, entry_year=YEAR) if r.player == "w2" else r for r in squad]
    injured = [
        Injury(1, "r1", "Out", ""),
        Injury(3, "q1", "Out", ""),
        Injury(4, "q1", "Out", ""),
        Injury(4, "w1", "Out", ""),
        Injury(5, "w1", "Doubtful", ""),
        Injury(6, "w1", "Questionable", "Limited Participation"),
        Injury(9, "r1", "Questionable", "Did Not Participate"),
        Injury(9, "t1", "", "Full Participation"),
    ]
    return replace(
        inputs(weeks),
        season=season(YEAR, weeks),
        earlier=[season(YEAR - 1, 17), season(YEAR - 2, 12)],
        games=schedule,
        rosters=squad,
        injuries=injured,
    )


GOLDEN_WEEKS = (1, 3, 5, 6, 8, 9, 10)


def all_features(data: Inputs, week: int) -> dict[str, dict[str, float | None]]:
    """Every formula input and the outputs, by Sleeper id."""
    seen: list[dict[str, float | None]] = []
    real = model.predict

    def spy(position: str, r: dict[str, float | None]) -> float:
        seen.append(dict(r))
        return real(position, r)

    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(model, "predict", spy)
        made = forecast(data, week)
    return {
        sid: {**f, "points": p.points, "chance": p.chance}
        for (sid, p), f in zip(made.players.items(), seen, strict=True)
    }
