"""A made-up NFL season and league for question 7's replay: 32 teams all playing each
Sunday (no byes unless asked), an 8-team fantasy league and a few free agents."""

from __future__ import annotations

import csv
import json
from collections.abc import Mapping, Sequence
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

from ontheclock.backtest.in_season.version import league as lg
from ontheclock.backtest.in_season.version import tables
from ontheclock.domain.nfl import NFL_TEAMS
from ontheclock.inseason.seasons import (
    DraftPickRecord,
    DraftRecord,
    LeagueSeason,
    TeamRecord,
    TeamWeek,
    Transaction,
    TransactionStatus,
    TransactionType,
    Week,
)
from ontheclock.waivers.cli import _payload
from ontheclock.waivers.matchup import parse_week
from ontheclock.waivers.reports import SeasonReports

YEAR = "2025"
FIRST_SUNDAY = date(2025, 9, 7)
TEAMS = sorted(NFL_TEAMS)
SEATS = 8
ROUNDS = 10
SLOTS = ("QB", "RB", "RB", "WR", "WR", "TE", "K", "DEF")
ROSTER = (*SLOTS, "BN", "BN")
LEAGUE_HASH = "00000000000000aa"
_SHAPE = ("QB", "RB", "RB", "WR", "WR", "TE", "RB", "WR", "K", "DEF")
"""A team's picks in draft order: kicker and defense last."""
_POINTS = {"QB": 18.0, "RB": 11.0, "WR": 11.0, "TE": 8.0, "K": 8.0, "DEF": 7.0}
STAR = "star"
"""An undrafted back who plays far better than anyone drafted."""


def players() -> dict[str, tuple[str, str, float]]:
    """id -> (position, NFL team, points a game)."""
    out: dict[str, tuple[str, str, float]] = {}
    n = 0
    for seat in range(1, SEATS + 1):
        for i, position in enumerate(_SHAPE):
            name = TEAMS[seat] if position == "DEF" else f"{position}{seat}_{i}"
            team = name if position == "DEF" else TEAMS[n % len(TEAMS)]
            out[name] = (position, team, _POINTS[position] - 0.3 * seat)
            n += 1
    out[STAR] = ("RB", TEAMS[-1], 24.0)
    for position in ("QB", "RB", "WR", "TE", "K"):
        for k in range(3):
            out[f"free{position}_{k}"] = (position, TEAMS[-2 - k], _POINTS[position] * 0.5)
    for team in TEAMS:
        out.setdefault(team, ("DEF", team, 5.0))
    return out


def team_drafted(seat: int) -> list[str]:
    return [
        TEAMS[seat] if position == "DEF" else f"{position}{seat}_{i}"
        for i, position in enumerate(_SHAPE)
    ]


def _stats(position: str, points: float) -> dict[str, float]:
    key = {"QB": "pass_yd", "K": "xpm", "DEF": "sack"}.get(position, "rec_yd")
    per = {"pass_yd": 0.04, "xpm": 1.0, "sack": 1.0, "rec_yd": 0.1}[key]
    return {key: round(points / per, 2), "gp": 1.0, "off_snp": 50.0, "tm_off_snp": 60.0}


SCORING = {"pass_yd": 0.04, "xpm": 1.0, "sack": 1.0, "rec_yd": 0.1, "rec": 1.0}


def _projected(position: str, points: float) -> dict[str, float]:
    """A projection row: Sleeper's standard total beside the stats."""
    return _stats(position, points) | {"pts_std": points, "pts_ppr": points}


def _row(
    player: str, week: int | None, category: str, stats: Mapping[str, float]
) -> dict[str, Any]:
    position, team, _ = players()[player]
    return {
        "player_id": player,
        "player": {"position": position, "fantasy_positions": [position], "team": team},
        "team": team,
        "stats": dict(stats),
        "season": YEAR,
        "week": week,
        "category": category,
    }


def schedule_rows() -> list[dict[str, str]]:
    rows = []
    for week in range(1, 18):
        sunday = FIRST_SUNDAY + timedelta(weeks=week - 1)
        for i in range(16):
            rows.append(
                {
                    "season": YEAR,
                    "game_type": "REG",
                    "week": str(week),
                    "home_team": TEAMS[2 * i],
                    "away_team": TEAMS[2 * i + 1],
                    "gameday": sunday.isoformat(),
                    "gametime": "13:00",
                    "weekday": "Sunday",
                    "spread_line": "3",
                    "total_line": "44",
                }
            )
    return rows


def _write_csv(path: Path, rows: Sequence[Mapping[str, str]], fields: Sequence[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fields, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)


def write_season(
    root: Path,
    *,
    statuses: Mapping[tuple[str, int], str] | None = None,
    injuries: Mapping[tuple[str, int], str] | None = None,
    projected: Mapping[tuple[str, int], float] | None = None,
    missed: frozenset[tuple[str, int]] = frozenset(),
) -> None:
    """Weekly stats, weekly projections, nflverse files and the schedule under ``root``."""
    for folder in ("stats", "projections"):
        (root / folder).mkdir(parents=True, exist_ok=True)
    everyone = players()
    for week in range(1, 18):
        real = [
            _row(p, week, "stat", _stats(pos, pts))
            for p, (pos, _, pts) in everyone.items()
            if (p, week) not in missed
        ]
        proj = [
            _row(p, week, "proj", _projected(pos, (projected or {}).get((p, week), pts)))
            for p, (pos, _, pts) in everyone.items()
        ]
        (root / "stats" / f"{YEAR}-w{week:02d}.json").write_text(json.dumps(real))
        (root / "projections" / f"{YEAR}-w{week:02d}.json").write_text(json.dumps(proj))
    preseason = [
        _row(p, None, "proj", {k: v * 17 for k, v in _stats(pos, pts).items()})
        for p, (pos, _, pts) in everyone.items()
    ]
    (root / "preseason.json").write_text(json.dumps(preseason))
    rosters = [
        {
            "game_type": "REG",
            "week": str(week),
            "team": team,
            "sleeper_id": p,
            "gsis_id": f"g-{p}",
            "status": (statuses or {}).get((p, week), "ACT"),
        }
        for week in range(1, 18)
        for p, (pos, team, _) in everyone.items()
        if pos != "DEF"
    ]
    _write_csv(
        root / "nflverse" / "weekly_rosters" / f"roster_weekly_{YEAR}.csv",
        rosters,
        ["game_type", "week", "team", "sleeper_id", "gsis_id", "status"],
    )
    _write_csv(
        root / "nflverse" / "injuries" / f"injuries_{YEAR}.csv",
        [
            {"game_type": "REG", "week": str(week), "gsis_id": f"g-{p}", "report_status": s}
            for (p, week), s in (injuries or {}).items()
        ],
        ["game_type", "week", "gsis_id", "report_status"],
    )
    fields = list(schedule_rows()[0])
    _write_csv(root / "games.csv", schedule_rows(), fields)


def reports() -> SeasonReports:
    playing = tuple(frozenset(TEAMS) for _ in range(17))
    rows = tuple({p: team for p, (_, team, _) in players().items()} for _ in range(17))
    return SeasonReports(
        reports=tuple({} for _ in range(17)),
        status=tuple({} for _ in range(17)),
        teams=rows,
        playing=playing,
        late_teams=playing,
    )


def lines_file(path: Path) -> Path:
    weeks = {
        str(w): {
            look: [r for r in schedule_rows() if r["week"] == str(w)] for look in ("wed", "sun")
        }
        for w in range(1, 18)
    }
    path.write_text(json.dumps({"season": YEAR, "weeks": weeks}))
    return path


def forecast_file(path: Path) -> Path:
    rows = ["player,week,ahead,app,new"]
    for week in range(2, 18):
        for p, (_, _, pts) in players().items():
            rows += [f"{p},{week},{h},{pts},{pts}" for h in range(4) if week + h <= 17]
    path.write_text("\n".join(rows) + "\n")
    return path


def season(root: Path) -> lg.Season:
    """What :func:`~ontheclock.backtest.in_season.version.inputs.load_version` would
    build from the files of :func:`write_season`."""
    table = tables.build(
        YEAR, root / "stats", root / "projections", root / "nflverse", root / "games.csv"
    )
    weekly = [_payload(root / "stats" / f"{YEAR}-w{w:02d}.json") for w in range(1, 18)]
    projections = {
        w: _payload(root / "projections" / f"{YEAR}-w{w:02d}.json") for w in range(1, 18)
    }
    games = {}
    for week in range(1, 18):
        found = parse_week(schedule_rows(), int(YEAR), week)
        games[week, "wed"] = games[week, "sun"] = found
    points = {
        (p, w, h): pts
        for p, (_, _, pts) in players().items()
        for w in range(2, 18)
        for h in range(4)
        if w + h <= 17
    }
    return lg.Season(
        YEAR,
        table,
        weekly,
        _payload(root / "preseason.json"),
        projections,
        reports(),
        games,
        lg.Forecasts(points, points),
        lg.Forecasts(points, points),
    )


def minute(day: date, hour: int) -> int:
    return tables.minutes(datetime(day.year, day.month, day.day, hour, tzinfo=tables.EASTERN))


def league(league_hash: str = LEAGUE_HASH, **overrides: Any) -> LeagueSeason:
    """Eight teams that start their first eight picks and do something every week."""
    everyone = players()
    picks: list[DraftPickRecord] = []
    rosters = {t: team_drafted(t) for t in range(1, SEATS + 1)}
    for r in range(ROUNDS):
        for t in range(1, SEATS + 1):
            picks.append(
                DraftPickRecord(
                    pick_no=len(picks) + 1,
                    round=r + 1,
                    roster_id=t,
                    player_id=rosters[t][r],
                )
            )
    weeks = []
    for w in range(1, 15):
        sunday = FIRST_SUNDAY + timedelta(weeks=w - 1)
        teams = []
        for t, held in rosters.items():
            starters = (*held[:6], held[8], held[9])
            teams.append(
                TeamWeek(
                    roster_id=t,
                    matchup_id=(t + 1) // 2,
                    points=0.0,
                    starters=starters,
                    players=tuple(held),
                    player_points={p: everyone[p][2] for p in held},
                )
            )
        moves = tuple(
            Transaction(
                type=TransactionType.FREE_AGENT,
                status=TransactionStatus.COMPLETE,
                week=w,
                roster_ids=(t,),
                processed_min=minute(sunday - timedelta(days=3), 1) + t,
            )
            for t in rosters
        )
        weeks.append(Week(week=w, teams=tuple(teams), transactions=moves))
    fields: dict[str, Any] = {
        "league_hash": league_hash,
        "season": YEAR,
        "kind": "redraft",
        "teams": SEATS,
        "roster_positions": ROSTER,
        "scoring": SCORING,
        "settings": {"playoff_week_start": 15.0},
        "draft": DraftRecord(type="snake", rounds=ROUNDS, picks=tuple(picks)),
        "rosters": tuple(TeamRecord(roster_id=t, owner_hash=f"{t:016x}") for t in rosters),
        "weeks": tuple(weeks),
    }
    return LeagueSeason(**(fields | overrides))
