"""What a player missed in earlier seasons and why (issue #2718), on made-up seasons."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import ClassVar

import pytest
from fastapi.testclient import TestClient

from ontheclock.api import injury_history as api_module
from ontheclock.config import Settings
from ontheclock.main import create_app
from ontheclock.time_out import history
from tests.conftest import FakeSleeperAPI

WEEKS = 18


class Season:
    """Clubs AAA (week 6 off) and BBB (week 9 off) over 18 weeks, so 17 games each."""

    OFF: ClassVar[dict[str, int]] = {"AAA": 6, "BBB": 9}

    def __init__(self) -> None:
        self.rosters: list[dict[str, str]] = []
        self.snaps: list[dict[str, str]] = []
        self.injuries: list[dict[str, str]] = []
        for club in self.OFF:
            self.add(f"line-{club}", club)

    def add(
        self,
        name: str,
        club: str | Callable[[int], str] = "AAA",
        *,
        out: tuple[int, ...] = (),
        hurt: dict[int, str] | None = None,
        status: dict[int, tuple[str, str]] | None = None,
        pfr: bool = True,
        weeks: range = range(1, WEEKS + 1),
    ) -> None:
        for week in weeks:
            on = club if isinstance(club, str) else club(week)
            state, code = (status or {}).get(week, ("INA" if week in out else "ACT", ""))
            self.rosters.append(
                {
                    "game_type": "REG",
                    "position": "WR",
                    "gsis_id": name,
                    "sleeper_id": name,
                    "espn_id": f"9{len(name)}{name[:1]}",
                    "pfr_id": f"pfr-{name}" if pfr else "",
                    "week": str(week),
                    "team": on,
                    "status": state,
                    "status_description_abbr": code,
                }
            )
            if week != self.OFF[on] and week not in out:
                self.snaps.append(
                    {
                        "game_type": "REG",
                        "pfr_player_id": f"pfr-{name}",
                        "team": on,
                        "week": str(week),
                        "offense_snaps": "40",
                    }
                )
        for week, words in (hurt or {}).items():
            self.injuries.append(
                {
                    "gsis_id": name,
                    "week": str(week),
                    "report_primary_injury": words,
                    "practice_primary_injury": "",
                    "report_status": "Out",
                }
            )

    def of(self, name: str) -> history.Season | None:
        return history.season_history(self.rosters, self.snaps, self.injuries)[name]


def test_an_injury_and_the_week_off_inside_it() -> None:
    made = Season()
    made.add("a", out=(5, 7), hurt={5: "Hamstring", 7: "Hamstring"})
    found = made.of("a")
    assert found is not None
    assert found.weeks == "PPPPHBHPPPPPPPPPPP"
    assert found.injuries == (("hamstring", 5, 7),)


def test_two_injuries_and_one_that_ends_the_season_on_reserve() -> None:
    made = Season()
    reserve = {week: ("RES", "R01") for week in range(12, 19)}
    made.add("a", out=(2, *range(11, 19)), hurt={2: "Ankle", 11: "Knee"}, status=reserve)
    found = made.of("a")
    assert found is not None
    assert found.injuries == (("ankle", 2, 2), ("knee", 11, 18))
    assert found.weeks.count("H") == 9


def test_suspension_rest_and_the_bench_are_not_injuries() -> None:
    made = Season()
    suspended = {week: ("RES", "R30") for week in (1, 2, 3)}
    made.add("a", out=(1, 2, 3, 18), status=suspended, hurt={18: "Not injury related - resting"})
    backup = made
    backup.add("b", out=(4,), status={4: ("ACT", "")})
    found = made.of("a")
    assert found is not None
    assert found.weeks == "OOOPPBPPPPPPPPPPPO"
    assert found.injuries == ()
    assert backup.of("b").weeks[3] == "D"  # type: ignore[union-attr]


def test_a_trade_keeps_one_season_on_each_clubs_games() -> None:
    made = Season()
    made.add("a", lambda week: "AAA" if week < 8 else "BBB")
    found = made.of("a")
    assert found is not None
    assert found.weeks == "PPPPPBPPBPPPPPPPPP"


def test_practice_squad_weeks_are_no_games() -> None:
    made = Season()
    made.add("a", out=(1, 2), status={1: ("DEV", "P01"), 2: ("DEV", "P01")})
    found = made.of("a")
    assert found is not None
    assert found.weeks.startswith("--P")


def test_a_player_whose_snaps_cannot_be_told_has_no_history() -> None:
    made = Season()
    made.add("a", pfr=False)
    rows = history.season_history(made.rosters, made.snaps, made.injuries)
    assert rows["a"] is None
    assert "a" not in history.table({2025: rows})


def _file(tmp_path: Path) -> Path:
    made = Season()
    made.add("a", out=(3,), hurt={3: "Calf"})
    rows = history.season_history(made.rosters, made.snaps, made.injuries)
    path = tmp_path / "history.json.gz"
    espn = history.espn_ids(made.rosters)
    path.write_bytes(history.packed(history.table({2025: rows}), espn, [2024, 2025]))
    return path


def test_the_file_reads_back_and_a_bad_one_reads_as_none(tmp_path: Path) -> None:
    held = history.read(_file(tmp_path))
    assert held is not None
    assert held.last == 2025
    assert held.players["a"][2025].injuries == (("calf", 3, 3),)
    assert held.espn["91a"] == "a"
    assert history.read(tmp_path / "gone") is None
    (tmp_path / "bad").write_bytes(b"not packed")
    assert history.read(tmp_path / "bad") is None


def test_the_shipped_file_reads_and_is_small() -> None:
    assert api_module.FILE.stat().st_size < 300_000
    held = history.read(api_module.FILE)
    assert held is not None
    assert len(held.players) > 1000


def test_what_the_view_is_told(tmp_path: Path) -> None:
    held = history.read(_file(tmp_path))
    told = api_module.injury_history_of(held, "a", "a", None)
    [season] = told.seasons
    assert (season.year, season.games, season.hurt, season.other) == (2025, 17, 1, 0)
    assert season.injuries[0].injury == "Calf"
    assert api_module.injury_history_of(held, "new", "new", 2026).new_player
    assert not api_module.injury_history_of(held, "old", "old", 2019).new_player
    nothing = api_module.injury_history_of(None, "a", "a", 2026)
    assert (nothing.seasons, nothing.new_player) == ([], False)


@pytest.mark.parametrize(
    ("path", "seasons"),
    [
        ("/api/v1/players/a/injury-history", 1),
        ("/api/v1/players/91a/injury-history?platform=espn", 1),
        ("/api/v1/players/5/injury-history?platform=espn", 0),
        ("/api/v1/players/zz/injury-history", 0),
    ],
)
def test_the_route(
    path: str,
    seasons: int,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    fake_sleeper: FakeSleeperAPI,
) -> None:
    monkeypatch.setattr(api_module, "FILE", _file(tmp_path))
    app = create_app(Settings(environment="test", api_requests_per_minute=100_000))
    with TestClient(app) as api:
        answer = api.get(path)
    assert answer.status_code == 200
    assert len(answer.json()["seasons"]) == seasons
