"""Score corrections (#2220): the Tuesday copy and what is read against it. Made-up week."""

from __future__ import annotations

import asyncio
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from ontheclock.lineups.corrections import CENTRAL, Corrections
from ontheclock.lineups.nfl_games import NflGame, State

TUESDAY = datetime(2026, 12, 15, 9, 5, tzinfo=CENTRAL)
SUNDAY = datetime(2026, 12, 13, 12, 0, tzinfo=CENTRAL)


def row(player_id: str, team: str, **stats: float) -> dict[str, Any]:
    return {
        "player_id": player_id,
        "team": team,
        "player": {"first_name": "Made", "last_name": f"Up {player_id}", "position": "WR"},
        "stats": stats,
    }


def pts(value: float, **stats: float) -> dict[str, float]:
    return {"pts_std": value, "pts_half_ppr": value, "pts_ppr": value, **stats}


def week() -> list[dict[str, Any]]:
    return [
        row("1", "KC", **pts(10.0, rec_yd=100, rank_ppr=4)),
        row("KC", "KC", **pts(8.0, sack=4)),
        row("2", "BUF", **pts(6.0, rec_td=1)),
        row("3", "BUF", **pts(2.0, rec_yd=20)),
        row("4", "PHI", **pts(3.0, rec_yd=30)),
    ] + [row(str(n), "SEA", **pts(1.0, rec_yd=10)) for n in range(10, 30)]


class World:
    def __init__(self, directory: Path) -> None:
        self.now = TUESDAY
        self.rows = week()
        self.state: dict[str, Any] = {"season": "2026", "season_type": "regular", "week": 15}
        self.over = True
        self.asked: list[tuple[int, int]] = []
        self.keeper = Corrections(
            directory, self._state, self._stats, self._games, lambda: self.now
        )

    async def _state(self) -> object:
        return self.state

    async def _stats(self, season: int, week_: int) -> object:
        self.asked.append((season, week_))
        return self.rows

    async def _games(self, season: int, week_: int) -> tuple[datetime, list[NflGame]] | None:
        kickoff = SUNDAY + timedelta(weeks=week_ - 14)
        late: State = "over" if self.over else "on"
        return self.now, [
            NflGame(away="KC", home="BUF", kickoff=kickoff, state="over"),
            NflGame(away="PHI", home="SEA", kickoff=kickoff, state=late),
        ]

    def look(self, at: datetime) -> None:
        self.now = at
        asyncio.run(self.keeper.tick())

    def week14(self) -> dict[str, Any] | None:
        found: dict[str, Any] | None = self.keeper.season(2026)["weeks"].get("14")
        return found


def test_a_yard_a_sack_and_a_touchdown_given_to_another(tmp_path: Path) -> None:
    world = World(tmp_path)
    world.look(TUESDAY)
    assert (tmp_path / "copy-2026-14.json.gz").exists()
    world.rows = week()
    world.rows[0] = row("1", "KC", **pts(10.1, rec_yd=101, rank_ppr=3))
    world.rows[1] = row("KC", "KC", **pts(7.0, sack=3))
    world.rows[2] = row("2", "BUF", **pts(0.0))
    world.rows.append(row("5", "BUF", **pts(6.0, rec_td=1)))
    world.look(TUESDAY + timedelta(days=2))
    entry = world.week14()
    assert entry is not None
    changes = {c["playerId"]: c for c in entry["changes"]}
    assert sorted(changes) == ["1", "2", "5", "KC"]
    assert changes["1"]["before"] == {"rec_yd": 100.0}
    assert changes["1"]["after"] == {"rec_yd": 101.0}
    assert changes["KC"]["points"]["pts_ppr"] == [8.0, 7.0]
    assert changes["5"]["before"] == {"rec_td": 0.0}
    assert changes["2"]["name"] == "Made Up 2"


def test_stats_that_move_no_points_are_not_corrections(tmp_path: Path) -> None:
    world = World(tmp_path)
    world.look(TUESDAY)
    world.rows[0] = row("1", "KC", **pts(10.0, rec_yd=100, rank_ppr=1, off_snp=50))
    world.look(TUESDAY + timedelta(days=1))
    entry = world.week14()
    assert entry is not None
    assert entry["changes"] == []
    assert entry["comparedAt"]


def test_a_game_not_over_at_the_copy_is_left_out(tmp_path: Path) -> None:
    world = World(tmp_path)
    world.over = False
    world.look(TUESDAY)
    world.rows[4] = row("4", "PHI", **pts(9.0, rec_yd=90))
    world.look(TUESDAY + timedelta(days=1))
    entry = world.week14()
    assert entry is not None
    assert entry["unfinished"] == ["PHI", "SEA"]
    assert entry["changes"] == []


def test_a_server_down_on_tuesday_keeps_nothing(tmp_path: Path) -> None:
    world = World(tmp_path)
    world.look(TUESDAY + timedelta(days=1))
    assert world.week14() is None
    assert world.asked == []


def test_nothing_before_nine_and_one_copy_only(tmp_path: Path) -> None:
    world = World(tmp_path)
    world.look(TUESDAY.replace(hour=8))
    assert world.asked == []
    world.look(TUESDAY)
    world.look(TUESDAY.replace(hour=13))
    assert world.asked == [(2026, 14)]


def test_compares_every_six_hours_and_drops_the_copy_after_a_week(tmp_path: Path) -> None:
    world = World(tmp_path)
    world.look(TUESDAY)
    thursday = TUESDAY + timedelta(days=2)
    world.look(thursday)
    world.look(thursday + timedelta(hours=1))
    assert len(world.asked) == 2
    world.look(thursday + timedelta(hours=7))
    assert len(world.asked) == 3
    world.look(TUESDAY + timedelta(days=7))
    assert not (tmp_path / "copy-2026-14.json.gz").exists()
    assert (tmp_path / "copy-2026-15.json.gz").exists()
    assert world.week14() is not None


def test_a_half_answer_is_not_a_week_of_corrections(tmp_path: Path) -> None:
    world = World(tmp_path)
    world.look(TUESDAY)
    world.rows = world.rows[:3]
    world.look(TUESDAY + timedelta(days=1))
    entry = world.week14()
    assert entry is not None
    assert entry["changes"] == []
    assert entry["comparedAt"] is None


def test_after_the_last_week_it_is_week_18(tmp_path: Path) -> None:
    world = World(tmp_path)
    world.state = {"season": "2026", "season_type": "post", "week": 1}
    world.look(datetime(2027, 1, 12, 10, 0, tzinfo=CENTRAL))
    assert world.asked == [(2026, 18)]


def test_off_season_reads_nothing(tmp_path: Path) -> None:
    world = World(tmp_path)
    world.state = {"season": "2027", "season_type": "off", "week": 0}
    world.look(TUESDAY)
    assert world.asked == []


def test_last_season_is_kept_and_the_one_before_it_goes(tmp_path: Path) -> None:
    for season in (2024, 2025):
        (tmp_path / f"{season}.json").write_text('{"weeks": {}}')
    World(tmp_path).look(TUESDAY)
    assert sorted(p.name for p in tmp_path.glob("[0-9]*.json")) == ["2025.json", "2026.json"]
