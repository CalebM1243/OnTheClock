"""The made-up guillotine leagues that test the bid rule, on a made-up NFL season."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import numpy as np
import pytest

from ontheclock.adapters.sleeper.projections import SleeperStatRow
from ontheclock.waivers import guillotine_backtest as bt
from ontheclock.waivers.replay import Claim

COUNTS = {"QB": 30, "RB": 72, "WR": 84, "TE": 30}
TOPS = {"QB": 320.0, "RB": 260.0, "WR": 250.0, "TE": 180.0}
NFL = ("ATL", "BUF", "CHI", "CIN", "DAL", "DEN", "DET", "GB")


def _row(position: str, i: int, stats: dict[str, float], week: int | None) -> dict[str, Any]:
    team = NFL[i % len(NFL)]
    return {
        "player_id": f"{position}{i}",
        "stats": stats,
        "week": week,
        "team": team,
        "player": {"first_name": position, "last_name": str(i), "position": position, "team": team},
    }


def _season_rows() -> tuple[list[list[dict[str, Any]]], list[dict[str, Any]]]:
    rng = np.random.default_rng(5)
    preseason = []
    weekly: list[list[dict[str, Any]]] = [[] for _ in range(15)]
    for position, count in COUNTS.items():
        for i in range(count):
            total = TOPS[position] * (1 - i / (count + 5))
            preseason.append(_row(position, i, {"pts_std": total, "gp": 17.0}, None))
            for week in range(1, 16):
                if rng.random() < 0.9:
                    points = max(0.0, rng.normal(total / 17, 4))
                    stats = {"pts_std": float(points), "gp": 1.0, "gms_active": 1.0}
                    weekly[week - 1].append(_row(position, i, stats, week))
    return weekly, preseason


def _parsed(rows: list[dict[str, Any]]) -> list[SleeperStatRow]:
    return [SleeperStatRow.model_validate(r) for r in rows]


@pytest.fixture(scope="module")
def season() -> bt.Season:
    weekly, preseason = _season_rows()
    return bt.Season.build([_parsed(w) for w in weekly], _parsed(preseason))


@pytest.fixture
def quick(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(bt, "LAST_WEEK", 11)  # a shorter season: the same code, faster


def test_a_deal_moves_whole_seasons_between_near_players_only() -> None:
    weekly, preseason = _season_rows()
    before = [_parsed(w) for w in weekly]
    after, projections = bt.deal(before, _parsed(preseason), np.random.default_rng(1))
    assert [sorted(r.player_id for r in w) != [] for w in after] == [True] * 15
    assert sum(len(w) for w in after) == sum(len(w) for w in before)
    moved = 0
    for old, new in zip(before[0], after[0], strict=True):
        assert old.stats == new.stats
        a, b = int(old.player_id[2:]), int(new.player_id[2:])
        assert old.player_id[:2] == new.player_id[:2]
        assert a // bt.DEAL == b // bt.DEAL
        moved += a != b
    assert moved > len(before[0]) / 2
    assert [r.stats for r in projections] == [r["stats"] for r in preseason]


def test_the_draft_fills_twelve_rosters(season: bt.Season) -> None:
    rosters = bt.draft(season, np.random.default_rng(2))
    everyone = [p for r in rosters for p in r]
    assert [len(r) for r in rosters] == [bt.CAP] * bt.TEAMS
    assert len(set(everyone)) == len(everyone)
    for roster in rosters:
        assert {"QB", "TE"} <= {p[:2] for p in roster}


def test_the_run_takes_the_higher_bid_then_the_waiver_order() -> None:
    state = bt.State(5, [["a"], ["b"], ["c"]] + [[] for _ in range(9)], [10] * 12,
                     list(range(12)), [True] * 12)  # fmt: skip
    bt.settle(state, {0: [Claim("x", "a", 3)], 1: [Claim("x", "b", 5)], 2: [Claim("y", "c", 50)]})
    assert state.rosters[:3] == [["a"], ["x"], ["c"]]
    assert state.cash[:3] == [10, 5, 10]
    assert state.order[-1] == 1
    bt.settle(state, {0: [Claim("y", "a", 4)], 2: [Claim("y", "c", 4)]})
    assert state.rosters[0] == ["y"]
    bt.settle(state, {2: [Claim("z", "gone", 1), Claim("w", None, 1)]})
    assert state.rosters[2] == ["c", "w"]


@pytest.mark.usefixtures("quick")
@pytest.mark.parametrize("phase", ["late", "early"])
def test_arms_play_a_league_and_repeat_themselves(season: bt.Season, phase: str) -> None:
    one = bt.league(season, (2021, 0, 0, 0), phase, bt.ARMS)
    won: dict[str, int] = one["won"]  # type: ignore[assignment]
    assert set(won) == set(bt.ARMS)
    assert set(won.values()) <= {0, 1}
    assert one == bt.league(season, (2021, 0, 0, 0), phase, bt.ARMS)


@pytest.mark.usefixtures("quick")
def test_the_command_writes_each_league_once(tmp_path: Path) -> None:
    weekly, preseason = _season_rows()
    for week, rows in enumerate(weekly, start=1):
        (tmp_path / f"2021-w{week:02d}.json").write_text(json.dumps(rows))
    (tmp_path / "pre-2021.json").write_text(json.dumps(preseason))
    out = tmp_path / "out.jsonl"
    command = f"--data {tmp_path} --season 2021 --phase late --deals 1 --leagues 2".split()
    command += f"--arms none,today --jobs 1 --out {out}".split()
    assert bt.main(command) == 0
    assert bt.main(command) == 0
    rows = [json.loads(line) for line in out.read_text().splitlines()]
    assert sorted(r["league"] for r in rows) == [0, 1]
    with pytest.raises(SystemExit):
        bt.main([*command, "--arms", "nonsense"])
