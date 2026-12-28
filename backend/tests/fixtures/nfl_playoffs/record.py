"""Writes this folder's saved answers from last season's real playoffs:
``python tests/fixtures/nfl_playoffs/record.py`` from ``backend/``."""

from __future__ import annotations

import csv
import io
import json
import urllib.request
from pathlib import Path
from typing import Any

SEASON = 2025
HERE = Path(__file__).parent
SLEEPER = "https://api.sleeper.com"
GAMES = "https://github.com/nflverse/nflverse-data/releases/download/schedules/games.csv"
GAME_KEYS = (
    "away_team", "home_team", "date_time", "channel", "is_over", "is_in_progress",
    "away_score", "home_score", "canceled",
)  # fmt: skip
ROW_KEYS = (
    "season", "week", "game_type", "home_team", "away_team", "home_score", "away_score",
    "spread_line", "location",
)  # fmt: skip
POSITIONS = ("QB", "RB", "WR", "TE", "K", "DEF")


def get(url: str) -> bytes:
    asked = urllib.request.Request(url, headers={"User-Agent": "test-fixtures"})  # noqa: S310
    with urllib.request.urlopen(asked, timeout=60) as answer:  # noqa: S310 - fixed https
        return bytes(answer.read())


def save(name: str, value: Any) -> None:
    (HERE / name).write_text(json.dumps(value, separators=(",", ":")) + "\n", "utf-8")


def main() -> None:
    asked = "&".join(f"position[]={p}" for p in POSITIONS)
    for week in range(1, 5):
        games = json.loads(get(f"{SLEEPER}/scores/nfl/post/{SEASON}/{week}"))
        save(
            f"scores-{week}.json",
            [
                {
                    "status": g.get("status"),
                    "metadata": {k: g["metadata"][k] for k in GAME_KEYS if k in g["metadata"]},
                }
                for g in games
            ],
        )
        stats = json.loads(get(f"{SLEEPER}/stats/nfl/{SEASON}/{week}?season_type=post&{asked}"))
        save(
            f"stats-{week}.json",
            [
                {
                    "player_id": row["player_id"],
                    "team": row["team"],
                    "player": {
                        k: row["player"][k] for k in ("first_name", "last_name", "position")
                    },
                    "stats": {
                        k: row["stats"][k]
                        for k in ("pts_ppr", "pts_half_ppr", "pts_std", "gp", "gms_active")
                        if k in row["stats"]
                    },
                }
                for row in stats
                if row["stats"].get("pts_ppr", 0) >= 5
            ],
        )
    rows = csv.DictReader(io.StringIO(get(GAMES).decode()))
    save(
        "schedule.json",
        [
            {k: row[k] for k in ROW_KEYS}
            for row in rows
            if row["season"] == str(SEASON) and row["game_type"] in ("REG", "WC")
        ],
    )


if __name__ == "__main__":
    main()
