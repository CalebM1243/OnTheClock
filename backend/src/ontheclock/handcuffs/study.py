"""How often the backup matters: the handcuffs page's numbers (``docs/CLAIMS.md``).

Every team's Week 1 starting running back by the depth chart, 2015 to 2024, over the
fantasy season's regular weeks: how often he missed weeks, and what the named backup
scored then. "Missed" means no carries and no targets that week; only the named backup is
counted. Reads nflverse's weekly player stats (``st_<year>.csv``) and depth charts
(``dc_<year>.csv``) from one folder::

    uv run python -m ontheclock.handcuffs.study <folder>
"""

from __future__ import annotations

import csv
import sys
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from pathlib import Path

SEASONS = range(2015, 2025)
TEAM_CODES = {
    "LA": "LAR",
    "STL": "LAR",
    "SL": "LAR",
    "SD": "LAC",
    "OAK": "LV",
    "JAC": "JAX",
    "ARZ": "ARI",
    "BLT": "BAL",
    "CLV": "CLE",
    "HST": "HOU",
}


@dataclass(frozen=True)
class TeamSeason:
    missed: int
    starter_points: list[float]
    """In the weeks he played."""
    backup_out: list[float | None]
    """The backup's points in the weeks the starter missed; ``None``: no touches."""
    backup_in: list[float]


def _code(team: str) -> str:
    return TEAM_CODES.get(team, team)


def _number(text: str | None) -> float:
    return float(text or 0)


def team_seasons(
    season: int,
    stats: Iterable[Mapping[str, str]],
    depth: Iterable[Mapping[str, str]],
) -> list[TeamSeason]:
    """One entry per team with a clear starter and backup in Week 1."""
    last = 17 if season >= 2021 else 16
    scored: dict[tuple[str, int], float] = {}
    weeks: dict[str, set[int]] = {}
    for row in stats:
        week = int(row["week"])
        if row["season_type"] != "REG" or week > last:
            continue
        weeks.setdefault(_code(row["team"]), set()).add(week)
        if _number(row["carries"]) + _number(row["targets"]) > 0:
            scored[row["player_id"], week] = _number(row["fantasy_points_ppr"])
    charts: dict[str, dict[int, list[str]]] = {}
    for row in depth:
        if (row["week"], row["game_type"], row["position"]) != ("1", "REG", "RB"):
            continue
        if row["depth_position"] not in ("RB", "HB"):
            continue
        rank = charts.setdefault(_code(row["club_code"]), {})
        rank.setdefault(int(row["depth_team"]), []).append(row["gsis_id"])
    found = []
    for team, ranks in charts.items():
        if 1 not in ranks or 2 not in ranks:
            continue
        starter = ranks[1][0]
        backup = next((player for player in ranks[2] if player != starter), None)
        if backup is None:
            continue
        played = sorted(weeks.get(team, ()))
        out = [week for week in played if (starter, week) not in scored]
        with_him = [week for week in played if (starter, week) in scored]
        found.append(
            TeamSeason(
                missed=len(out),
                starter_points=[scored[starter, week] for week in with_him],
                backup_out=[scored.get((backup, week)) for week in out],
                backup_in=[scored.get((backup, week), 0.0) for week in with_him],
            )
        )
    return found


def _mean(values: list[float]) -> float:
    return sum(values) / len(values) if values else 0.0


def measured(teams: list[TeamSeason]) -> dict[str, float]:
    """The page's numbers; shares are out of 1."""
    out = [points for team in teams for points in team.backup_out]
    scored = [points or 0.0 for points in out]

    def share(hits: int, of: int) -> float:
        return hits / of if of else 0.0

    return {
        "team_seasons": len(teams),
        "missed_1": share(sum(t.missed >= 1 for t in teams), len(teams)),
        "missed_4": share(sum(t.missed >= 4 for t in teams), len(teams)),
        "missed_8": share(sum(t.missed >= 8 for t in teams), len(teams)),
        "missed_mean": _mean([float(t.missed) for t in teams]),
        "backup_out": _mean(scored),
        "backup_in": _mean([p for t in teams for p in t.backup_in]),
        "starter": _mean([p for t in teams for p in t.starter_points]),
        "out_12": share(sum(p >= 12 for p in scored), len(scored)),
        "out_20": share(sum(p >= 20 for p in scored), len(scored)),
        "out_no_touches": share(sum(p is None for p in out), len(out)),
    }


def main(folder: Path) -> None:
    teams: list[TeamSeason] = []
    for season in SEASONS:
        with (
            (folder / f"st_{season}.csv").open(encoding="utf-8") as stats,
            (folder / f"dc_{season}.csv").open(encoding="utf-8") as depth,
        ):
            teams += team_seasons(season, csv.DictReader(stats), csv.DictReader(depth))
    for name, value in measured(teams).items():
        print(f"{name}: {value:.3f}")


if __name__ == "__main__":  # pragma: no cover
    main(Path(sys.argv[1]))
