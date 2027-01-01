"""Writes ``career.json``: every listed player's regular seasons, from Sleeper.

    uv run python -m ontheclock.lineups.career_build 2025

Run once after a season's last week, with that season. Sleeper's stats are whole from
:data:`FIRST_SEASON`; a player who began before it has no career number on the page.
It reads every week (not the season's totals) because a week's row names the club he
played for that day.
"""

from __future__ import annotations

import asyncio
import json
import sys
from pathlib import Path
from typing import Any

from ontheclock.adapters.sleeper.client import SleeperClient
from ontheclock.lineups.milestone_stats import FIRST_SEASON, NOTHING, Game, add, parse_week

POSITIONS = frozenset({"QB", "RB", "WR", "TE", "FB"})


def _last_week(season: int) -> int:
    return 18 if season >= 2021 else 17


def listed(players: object) -> set[str]:
    """Who the file is for: everyone on a club now or marked active."""
    found: set[str] = set()
    for player_id, player in players.items() if isinstance(players, dict) else ():
        if not isinstance(player, dict) or player.get("position") not in POSITIONS:
            continue
        if player.get("team") or player.get("active"):
            found.add(player_id)
    return found


def built(through: int, weeks: list[tuple[int, dict[str, Game]]], wanted: set[str]) -> Any:
    """The file's contents, from every week's games."""
    players: dict[str, tuple[dict[str, list[int]], set[str]]] = {}
    for season, games in weeks:
        for player_id, game in games.items():
            if player_id not in wanted:
                continue
            seasons, clubs = players.setdefault(player_id, ({}, set()))
            held = tuple(seasons.get(str(season), NOTHING))
            seasons[str(season)] = list(add(held, game.counts))
            if game.team:
                clubs.add(game.team)
    return {
        "through": through,
        "players": {
            player_id: [seasons, sorted(clubs)]
            for player_id, (seasons, clubs) in sorted(players.items())
        },
    }


async def build(client: SleeperClient, through: int) -> Any:
    wanted = listed(await client.get_raw_players())
    gate = asyncio.Semaphore(4)

    async def week(season: int, number: int) -> tuple[int, dict[str, Game]]:
        async with gate:
            games = parse_week(await client.get_raw_week_stats(str(season), number))
        if not games:
            raise ValueError(f"no games in {season} week {number}")
        return season, games

    weeks = await asyncio.gather(
        *(
            week(season, number)
            for season in range(FIRST_SEASON, through + 1)
            for number in range(1, _last_week(season) + 1)
        )
    )
    return built(through, list(weeks), wanted)


async def _main(through: int) -> None:
    async with SleeperClient() as client:
        kept = await build(client, through)
    path = Path(__file__).with_name("career.json")
    path.write_text(json.dumps(kept, separators=(",", ":")) + "\n", "utf-8")
    print(f"{path.name}: {len(kept['players'])} players")


if __name__ == "__main__":
    asyncio.run(_main(int(sys.argv[1])))
